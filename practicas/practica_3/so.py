#!/usr/bin/env python
from typing import override

from hardware import *
import log
from enum import Enum, auto
from abc import ABC, abstractmethod
import sys
sys.path.append('../utils')
from shell import Shell
from simulation import SimulationControls
import threading



class StatePCB(Enum):
    NEW = auto()
    READY = auto()
    RUNNING = auto()
    WAITING = auto()
    TERMINATED = auto()


class Dispatcher():

    def load(self, pcb):
        HARDWARE.cpu.pc = pcb.pc
        HARDWARE.mmu.baseDir = pcb.base_dir

    def save(self, pcb):
        pcb.pc = HARDWARE.cpu.pc
        pcb.temporary_priority = pcb.priority #Al sacarle tiempo de cpu, su prioridad vuelve a ser la que era originalmente
        HARDWARE.cpu.pc = -1


class PCB():

    def __init__(self, pid, base_dir, priority):
        if priority < 0 or priority > 4:
            raise ValueError("La prioridad debe estar entre 0 y 4.")

        self._pid = pid
        self._base_dir = base_dir
        self._pc = 0
        self._state = StatePCB.NEW
        self._priority = priority
        self._temporary_priority = priority
        self._tick_entrada_rq = None

    @property
    def pid(self):
        return self._pid

    @property
    def base_dir(self):
        return self._base_dir

    @property
    def pc(self):
        return self._pc

    @pc.setter
    def pc(self, new_pc):
        self._pc = new_pc

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, new_state):
        self._state = new_state

    @property
    def priority(self):
        return self._priority

    @property
    def tick_entrada_rq(self):
        return self._tick_entrada_rq

    @tick_entrada_rq.setter
    def tick_entrada_rq(self, value):
        self._tick_entrada_rq = value

    @property
    def temporary_priority(self):
        return self._temporary_priority

    @temporary_priority.setter
    def temporary_priority(self, value):
        self._temporary_priority = value


class PCBTable():

    def __init__(self):
        self._pcbs = dict()
        self._new_pid = 0

    def get(self, pid):
        return self._pcbs[pid]

    def add(self, pcb):
        self._pcbs[pcb.pid] = pcb

    def remove(self, pid):
        self._pcbs.pop(pid)

    def getNewPID(self):
        pid = self._new_pid
        self._new_pid += 1
        return pid


class Loader():

    def __init__(self):
        self._next_dir_to_load = 0
        self._memory_map = {} # addr -> pid

    def load(self, program, pid): # Loads the program in main memory
        base_dir = self._next_dir_to_load
        prog_size = len(program.instructions)

        for index in range(0, prog_size):
            instruction = program.instructions[index]
            HARDWARE.memory.write(self._next_dir_to_load, instruction)
            self._memory_map[self._next_dir_to_load] = pid
            self._next_dir_to_load += 1

        return base_dir

    def can_load_program(self, program):
        return (self._next_dir_to_load + len(program.instructions)) <= HARDWARE.memory.size


class Program(): # Emulates a compiled program

    def __init__(self, name, instructions):
        self._name = name
        self._instructions = self.expand(instructions)

    @property
    def name(self):
        return self._name

    @property
    def instructions(self):
        return self._instructions

    def addInstr(self, instruction):
        self._instructions.append(instruction)

    def expand(self, instructions):
        expanded = []
        for i in instructions:
            if isinstance(i, list):
                expanded.extend(i) # Is a list of instructions
            else:
                expanded.append(i) # A single instr (a String)

        ## now test if last instruction is EXIT
        ## if not... add an EXIT as final instruction
        last = expanded[-1]
        if not ASM.isEXIT(last):
            expanded.append(INSTRUCTION_EXIT)

        return expanded

    def __repr__(self):
        return "Program({name}, {instructions})".format(name=self._name, instructions=self._instructions)

class Batch():
    def __init__(self, name):
        self.name = name
        self.programs = []
    
    def add_program(self, program, tick, priority=1):
        self.programs.append({'program': program, 'tick': tick, 'priority': priority})


## emulates an Input/Output device controller (driver)
class IoDeviceController():

    def __init__(self, device):
        self._device = device
        self._waiting_queue = []
        self._currentPCB = None

    def runOperation(self, pcb, instruction):
        pair = {'pcb': pcb, 'instruction': instruction}
        self._waiting_queue.append(pair) # append: adds the element at the end of the queue
        self.__load_from_waiting_queue_if_apply() # try to send the instruction to hardware's device (if is idle)

    def __load_from_waiting_queue_if_apply(self):
        if (len(self._waiting_queue) > 0) and self._device.is_idle:
            pair = self._waiting_queue.pop(0) # pop(): extracts (deletes and return) the first element in queue
            pcb = pair['pcb']
            instruction = pair['instruction']
            self._currentPCB = pcb
            self._device.execute(instruction)

    def getFinishedPCB(self):
        finishedPCB = self._currentPCB
        self._currentPCB = None
        self.__load_from_waiting_queue_if_apply()
        return finishedPCB

    def device_is_idle(self):
        return self._device.is_idle

    def __repr__(self):
        return "IoDeviceController for {deviceID} running: {currentPCB} waiting: {waiting_queue}".format(deviceID=self._device.deviceId, currentPCB=self._currentPCB, waiting_queue=self._waiting_queue)

    @property
    def waiting_queue(self):
        return self._waiting_queue

    @property
    def currentPCB(self):
        return self._currentPCB


## emulates the  Interruptions Handlers
class AbstractInterruptionHandler():
    def __init__(self, kernel):
        self._kernel = kernel

    @property
    def kernel(self):
        return self._kernel

    def execute(self, irq):
        log.logger.error("-- EXECUTE MUST BE OVERRIDEN in class {classname}".format(classname=self.__class__.__name__))


class KillInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        log.logger.info(" Program Finished ")
        running_pcb = self.kernel.running_pcb
        running_pcb.state = StatePCB.TERMINATED
        self.kernel.try_load_next_pcb()
        # self.kernel.check_end() # Lo comentamos porque en una máquina verdadera la ejecución continúa a pesar de terminarse los programas.


class IoInInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        operation = irq.parameters
        running_pcb = self.kernel.running_pcb
        self.kernel.ioDeviceController.runOperation(running_pcb, operation)
        running_pcb.state = StatePCB.WAITING
        self.kernel.try_load_next_pcb()
        log.logger.info(self.kernel.ioDeviceController)


class IoOutInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        pcb_waiting = self.kernel.ioDeviceController.getFinishedPCB()
        self.kernel.add_to_running_if_idle(pcb_waiting)
        log.logger.info(self.kernel.ioDeviceController)


class NewInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        parameters = irq.parameters
        program = parameters['program']
        priority = parameters['priority']
        loader = self.kernel.loader

        if loader.can_load_program(program):
            pcb_table = self.kernel.pcb_table
            pid = pcb_table.getNewPID()
            pcb = PCB(pid, loader.load(program, pid), priority)
            pcb_table.add(pcb)
            self.kernel.add_to_running_if_idle(pcb)
        else:
            log.logger.error(f"Cannot load program {program.name}: Memory Full!")

class TimeoutInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        self.kernel.timeout()

class StatInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        # Si el simulador está pausado, este método se queda "esperando" acá, bloqueando el thread del hardware.
        self.kernel.simulation.wait_if_paused()
        
        tick = HARDWARE.clock.currentTick
        
        if hasattr(self.kernel, '_pending_runs'):
            runs_to_execute = [r for r in self.kernel._pending_runs if tick >= r['target_tick']]
            for r in runs_to_execute:
                threading.Thread(target=self.kernel.run, args=(r['program'], r['priority'])).start()
                self.kernel._pending_runs.remove(r)
        
        running_pid = "Idle"
        if self.kernel.running_pcb:
            running_pid = str(self.kernel.running_pcb.pid)
            
        ready_pids = [str(pcb.pid) for pcb in self.kernel.scheduler.ready_queue_for_frontend()]
        
        waiting_pids = [str(pair['pcb'].pid) for pair in self.kernel.ioDeviceController._waiting_queue]
        if self.kernel.ioDeviceController._currentPCB:
            waiting_pids.append(str(self.kernel.ioDeviceController._currentPCB.pid))
        
        has_activity = (running_pid != "Idle") or ready_pids or waiting_pids
        if has_activity:
            self.kernel.add_gantt_entry({
                "tick": tick,
                "running": running_pid,
                "ready": ready_pids,
                "waiting": waiting_pids
            })

        if self.kernel.simulation.is_stepping:
            self.kernel.simulation.pause()
            self.kernel.simulation.is_stepping = False

        if running_pid == "Idle" and not ready_pids and self.kernel.ioDeviceController.device_is_idle():
            self.kernel.idle_count += 1
        else:
            self.kernel.idle_count = 0

        # if self.kernel.idle_count >= 4:
        #     HARDWARE.switchOff()

#Esto realmente funciona más como una interfaz
class AbastractScheduler(ABC):

    def __init__(self, kernel):
        self._kernel = kernel

    @abstractmethod
    def add(self, pcb):
        pass

    @abstractmethod
    def getNext(self):
        pass

    def mustExpropiate(self, PCBInCpu, PCBToAdd):
        return False

    @abstractmethod
    def is_empty_ready_queue(self):
        pass

    @abstractmethod
    def timeout(self):
        pass

    @abstractmethod
    def ready_queue_for_frontend(self):
        pass

class FCFSScheduler(AbastractScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)
        self._ready_queue = []

    @override
    def add(self, pcb):
        self._ready_queue.append(pcb)

    @override
    def getNext(self):
        return self._ready_queue.pop(0)

    @override
    def is_empty_ready_queue(self):
        return len(self._ready_queue) == 0

    @override
    def timeout(self):
        pass

    @override
    def ready_queue_for_frontend(self):
        return self._ready_queue

class RoundRobin(FCFSScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)
        HARDWARE.timer.quantum = 3 #cada cuántos ticks se va a switchear el proceso en running

    @override
    def mustExpropiate(self, PCBInCpu, PCBToAdd):
        #Queremos evitar el caso de que un proceso recién cargado o uno que vuelve del IOdevice expropie
        #La otra opción es usar un timeoutEnabled que se activa solo en el handler de timeout, y, tras la operación, se desactiva.
        return PCBToAdd.state != StatePCB.NEW and PCBToAdd.state != StatePCB.WAITING

    @override
    def timeout(self):
        if (not self.is_empty_ready_queue()):
            next_pcb = self.getNext()
            self._kernel.add_to_running_if_idle(next_pcb)


class NonPreemptivePriorityScheduler(AbastractScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)

        HARDWARE.timer.quantum = 0 #queremos que se realice en todos los ticks el chequeo de aging

        self._ready_queues = dict()
        self._ready_queues[0] = []
        self._ready_queues[1] = []
        self._ready_queues[2] = []
        self._ready_queues[3] = []
        self._ready_queues[4] = []

        self._limite = 3 #cuántos ticks tienen que haber pasado desde la entrada a la RQ para que el pcb sea apto para recibir aging

    @property
    def ready_queues(self):
        return self._ready_queues

    @override
    def add(self, pcb):
        pcb.tick_entrada_rq = HARDWARE.clock.currentTick

        rq_a_usar = self._ready_queues[pcb.priority]

        rq_a_usar.append(pcb)

    #Poppea y nos retorna al siguiente de la RQ si hay uno. Esto PUEDE ser None
    @override
    def getNext(self):
        toReturn = None

        num_rq = 0

        while(num_rq < len(self._ready_queues)):
            if len(self._ready_queues[num_rq]) > 0:
                toReturn = self._ready_queues[num_rq].pop(0)
                break

            num_rq += 1

        return toReturn

    #Nos retorna al siguiente de la RQ si hay uno. Esto PUEDE ser None
    def getNextInfo(self):
        toReturn = None

        num_rq = 0

        while (num_rq < len(self.ready_queues)):
            if len(self.ready_queues[num_rq]) > 0:
                toReturn = self.ready_queues[num_rq][0]
                break

            num_rq += 1

        return toReturn

    @override
    def is_empty_ready_queue(self):
        return (len(self._ready_queues[0]) == 0 and len(self._ready_queues[1]) == 0 and len(self._ready_queues[2]) == 0 and
                len(self._ready_queues[3]) == 0 and len(self._ready_queues[4]) == 0)

    def timeout(self):
        num_rq = 1 #la SEGUNDA rq del SO (porque no arrancamos con la primera, ya que ya es la de mayor prioridad y esos procesos no pueden envejecer más)

        while(num_rq < len(self._ready_queues)):
            pos_rq = 0

            #estos son los pcbs que queremos envejecer en 1
            a_eliminar = []

            while (pos_rq < len(self._ready_queues[num_rq])):
                pcb_actual = self._ready_queues[num_rq][pos_rq]

                diferencia = HARDWARE.clock.currentTick - pcb_actual.tick_entrada_rq

                if (diferencia >= self._limite):
                    a_eliminar.append(pcb_actual)

                pos_rq += 1

            #borramos a los elementos a envejecer de su vieja RQ y los agregamos a su nueva RQ
            while (len(a_eliminar) != 0):
                pcb = a_eliminar.pop(0)
                self._ready_queues[num_rq].remove(pcb)
                self._ready_queues[num_rq - 1].append(pcb)
                pcb.temporary_priority = pcb.temporary_priority - 1
                pcb.tick_entrada_rq = HARDWARE.clock.currentTick

            num_rq += 1

    @override
    def ready_queue_for_frontend(self):
        lista_de_rqs = list(self._ready_queues.values())
        aplanada = []
        for sublista in lista_de_rqs:
            aplanada.extend(sublista)
        return aplanada

class PreemptivePriorityScheduler(NonPreemptivePriorityScheduler):

    @override
    def mustExpropiate(self, PCBInCpu, PCBToAdd):
        return (self.getNextInfo() != None) and (PCBToAdd.priority < PCBInCpu.temporary_priority and PCBToAdd.priority < self.getNextInfo().temporary_priority)

# Emulates the core of an Operative System
class Kernel():

    def __init__(self):
        # Setup interruption handlers
        killHandler = KillInterruptionHandler(self)
        HARDWARE.interruptVector.register(KILL_INTERRUPTION_TYPE, killHandler)

        ioInHandler = IoInInterruptionHandler(self)
        HARDWARE.interruptVector.register(IO_IN_INTERRUPTION_TYPE, ioInHandler)

        ioOutHandler = IoOutInterruptionHandler(self)
        HARDWARE.interruptVector.register(IO_OUT_INTERRUPTION_TYPE, ioOutHandler)

        newHandler = NewInterruptionHandler(self)
        HARDWARE.interruptVector.register(NEW_INTERRUPTION_TYPE, newHandler)

        timeoutHandler = TimeoutInterruptionHandler(self)
        HARDWARE.interruptVector.register(TIMEOUT_INTERRUPTION_TYPE, timeoutHandler)

        statHandler = StatInterruptionHandler(self)
        HARDWARE.interruptVector.register(STAT_INTERRUPTION_TYPE, statHandler)

        # Controls the Hardware's I/O Device
        self._ioDeviceController = IoDeviceController(HARDWARE.ioDevice)
        self._loader = Loader()
        self._pcb_table = PCBTable()
        self._dispatcher = Dispatcher()
        self._scheduler = RoundRobin(self)
        self.running_pcb = None
        self._gantt_history = []
        self._idle_count = 0
        self._console_output = []
        self._system_logs = []
        self._pending_runs = []
        self.version = 3
        HARDWARE.cpu.enable_stats = True

        self.simulation = SimulationControls(self)
        self.shell = Shell(self)

    def change_scheduler(self, scheduler_type):
        old_ready_queue = self._scheduler.ready_queue_for_frontend() if self._scheduler else []
        
        if scheduler_type == "FCFS":
            self._scheduler = FCFSScheduler()
        elif scheduler_type == "Priority":
            self._scheduler = NonPreemptivePriorityScheduler()
        elif scheduler_type == "PreemptivePriority":
            self._scheduler = PreemptivePriorityScheduler()
        elif scheduler_type == "RoundRobin":
            self._scheduler = RoundRobin()
        
        # Migrate ready queue
        for pcb in old_ready_queue:
            self._scheduler.add(pcb)
        
        log.logger.info(f"Scheduler changed to: {scheduler_type}")

    @property
    def clock_paused(self):
        return self.simulation.clock_paused

    @property
    def console_output(self):
        return self._console_output

    @property
    def system_logs(self):
        return self._system_logs

    @property
    def ioDeviceController(self):
        return self._ioDeviceController

    @property
    def loader(self):
        return self._loader

    @property
    def pcb_table(self):
        return self._pcb_table

    @property
    def dispatcher(self):
        return self._dispatcher

    @property
    def running_pcb(self):
        return self._running_pcb

    @running_pcb.setter
    def running_pcb(self, new_pcb):
        self._running_pcb = new_pcb

    @property
    def scheduler(self):
        return self._scheduler

    @property
    def gantt_history(self):
        return self._gantt_history

    def add_gantt_entry(self, entry):
        self._gantt_history.append(entry)

    @property
    def idle_count(self):
        return self._idle_count

    @idle_count.setter
    def idle_count(self, value):
        self._idle_count = value


    def run_batch(self, batch):
        log.logger.info("\n Executing batch: {name}".format(name=batch.name))
        for item in batch.programs:
            target_tick = HARDWARE.clock.currentTick + item['tick']
            self._pending_runs.append({'target_tick': target_tick, 'program': item['program'], 'priority': item['priority']})

    def run(self, program, priority): # Emulates a "system call" for programs execution
        log.logger.info("\n Executing program: {name}".format(name=program.name))
        log.logger.info(HARDWARE)
        parameters = {'program': program, 'priority': priority}
        newIRQ = IRQ(NEW_INTERRUPTION_TYPE, parameters)
        HARDWARE.interruptVector.handle(newIRQ)

    def timeout(self):
        self._scheduler.timeout()

    def add_to_running_if_idle(self, pcb):
        if HARDWARE.cpu.pc == -1:  # If CPU is idle
            self.context_switch(pcb)
        else:
            self.add_if_can_expropiate(pcb)

    def add_if_can_expropiate(self, pcb_to_add):
        old_pcb = self.running_pcb
        if self._scheduler.mustExpropiate(old_pcb, pcb_to_add): #si se puede expropiar tiempo de cpu, se expropia
            self.dispatcher.save(old_pcb)
            old_pcb.state = StatePCB.READY 
            self.context_switch(pcb_to_add)
            self._scheduler.add(old_pcb)
        else: #si no, entonces se carga el pcb en la ready queue
            pcb_to_add.state = StatePCB.READY
            self._scheduler.add(pcb_to_add)

    def context_switch(self, pcb_to_add):
        HARDWARE.timer.reset()
        self.dispatcher.load(pcb_to_add)
        pcb_to_add.state = StatePCB.RUNNING
        self.running_pcb = pcb_to_add

    def try_load_next_pcb(self):
        old_pcb = self.running_pcb
        self.dispatcher.save(old_pcb)

        if not self._scheduler.is_empty_ready_queue():
            next_pcb = self._scheduler.getNext()
            self.context_switch(next_pcb)
        else:
            self.running_pcb = None

    def check_end(self): # En una máquina verdadera la ejecución continúa a pesar de terminarse los programas.
        pass
        # if self._scheduler.is_empty_ready_queue() and self.running_pcb is None and self.ioDeviceController.device_is_idle():
        #     HARDWARE.switchOff()

    def __repr__(self):
        return "Kernel "