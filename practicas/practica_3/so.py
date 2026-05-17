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

####################################################################################################################################################

class StatePCB(Enum):
    NEW = auto()
    READY = auto()
    RUNNING = auto()
    WAITING = auto()
    TERMINATED = auto()

####################################################################################################################################################

class PCB:

    def __init__(self, pid, base_dir, priority):
        self._priority = priority
        self.verify_priority()
        self._pid = pid
        self._pc = 0
        self._base_dir = base_dir
        self._state = StatePCB.NEW
        self._rq_entry_tick = None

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
    def rq_entry_tick(self):
        return self._rq_entry_tick

    @rq_entry_tick.setter
    def rq_entry_tick(self, tick):
        self._rq_entry_tick = tick

    def verify_priority(self):
        if self._priority < 0 or self._priority > 4:
            raise ValueError("La prioridad debe ser un valor entre 0 y 4.")

####################################################################################################################################################

class PCBTable:

    def __init__(self):
        self._pcbs = {}
        self._new_pid = 0

    @property
    def pcbs(self):
        return self._pcbs

    @property
    def new_pid(self):
        pass # Existe para poder definir el setter.

    @new_pid.setter
    def new_pid(self, value):
        self._new_pid = value

    def get(self, pid):
        return self._pcbs[pid]

    def get_new_pid(self):
        pid = self._new_pid
        self._new_pid += 1
        return pid

    def add(self, pcb):
        self._pcbs[pcb.pid] = pcb

    def remove(self, pid):
        self._pcbs.pop(pid)

####################################################################################################################################################

class Dispatcher:

    def load(self, pcb):
        HARDWARE.cpu.pc = pcb.pc
        HARDWARE.mmu.baseDir = pcb.base_dir

    def save(self, pcb):
        pcb.pc = HARDWARE.cpu.pc
        HARDWARE.cpu.pc = -1

####################################################################################################################################################

class Loader:

    def __init__(self):
        self._next_dir_to_load = 0
        self._memory_map = {}

    @property
    def memory_map(self):
        return self._memory_map

    @property
    def next_dir_to_load(self):
        return self._next_dir_to_load

    @next_dir_to_load.setter
    def next_dir_to_load(self, value):
        self._next_dir_to_load = value

    def load(self, program, pid):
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

####################################################################################################################################################

class Program:

    def __init__(self, name, instructions):
        self._name = name
        self._instructions = self.expand(instructions)

    @property
    def name(self):
        return self._name

    @name.setter
    def name(self, value):
        self._name = value

    @property
    def instructions(self):
        return self._instructions

    def add_instruction(self, instruction):
        self._instructions.append(instruction)

    def expand(self, instructions):
        expanded = []

        for i in instructions:
            if isinstance(i, list):
                expanded.extend(i) # Is a list of instructions
            else:
                expanded.append(i) # A single instr (a String)

        last = expanded[-1]

        if not ASM.isEXIT(last):
            expanded.append(INSTRUCTION_EXIT)

        return expanded

    def __repr__(self):
        return "Program({name}, {instructions})".format(name=self._name, instructions=self._instructions)

####################################################################################################################################################

class Batch:
    def __init__(self, name):
        self.name = name
        self.programs = []
    
    def add_program(self, program, tick, priority = 1):
        self.programs.append({'program': program, 'tick': tick, 'priority': priority})

####################################################################################################################################################

class IoDeviceController: # Emulates an Input/Output device controller (driver)

    def __init__(self, device):
        self._device = device
        self._waiting_queue = []
        self._current_pcb = None

    @property
    def waiting_queue(self):
        return self._waiting_queue

    @property
    def current_pcb(self):
        return self._current_pcb

    def run_operation(self, pcb, instruction):
        pair = {'pcb': pcb, 'instruction': instruction}
        self._waiting_queue.append(pair) # append: adds the element at the end of the queue
        self.load_from_waiting_queue_if_apply() # try to send the instruction to hardware's device (if is idle)

    def load_from_waiting_queue_if_apply(self):
        if (len(self._waiting_queue) > 0) and self._device.is_idle:
            pair = self._waiting_queue.pop(0) # pop(): extracts (deletes and return) the first element in queue
            pcb = pair['pcb']
            instruction = pair['instruction']
            self._current_pcb = pcb
            self._device.execute(instruction)

    def get_finished_pcb(self):
        finished_pcb = self._current_pcb
        self._current_pcb = None
        self.load_from_waiting_queue_if_apply()
        return finished_pcb

    def device_is_idle(self):
        return self._device.is_idle

    def __repr__(self):
        return "IoDeviceController for {deviceID} running: {currentPCB} waiting: {waiting_queue}".format(deviceID=self._device.deviceId, currentPCB=self._current_pcb, waiting_queue=self._waiting_queue)

####################################################################################################################################################

class AbstractInterruptionHandler: # Representa a los Handlers de las Interrupciones.

    def __init__(self, kernel):
        self._kernel = kernel

    @property
    def kernel(self):
        return self._kernel

    def execute(self, irq):
        log.logger.error("-- EXECUTE MUST BE OVERRIDDEN in class {classname}".format(classname=self.__class__.__name__))

####################################################################################################################################################

class KillInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        log.logger.info(" Program Finished ")
        running_pcb = self.kernel.running_pcb
        running_pcb.state = StatePCB.TERMINATED
        self.kernel.try_load_next_pcb()

####################################################################################################################################################

class IoInInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        operation = irq.parameters
        running_pcb = self.kernel.running_pcb
        self.kernel.io_device_controller.run_operation(running_pcb, operation)
        running_pcb.state = StatePCB.WAITING
        self.kernel.try_load_next_pcb()
        log.logger.info(self.kernel.io_device_controller)

####################################################################################################################################################

class IoOutInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        pcb_waiting = self.kernel.io_device_controller.get_finished_pcb()
        self.kernel.add_to_running_if_idle(pcb_waiting)
        log.logger.info(self.kernel.io_device_controller)

####################################################################################################################################################

class NewInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        parameters = irq.parameters
        program = parameters['program']
        priority = parameters['priority']
        loader = self.kernel.loader

        if loader.can_load_program(program):
            pcb_table = self.kernel.pcb_table
            pid = pcb_table.get_new_pid()
            pcb = PCB(pid, loader.load(program, pid), priority)
            pcb_table.add(pcb)
            self.kernel.add_to_running_if_idle(pcb)
        else:
            log.logger.error(f"Cannot load program {program.name}: Memory Full!")

####################################################################################################################################################

class TimeoutInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        self.kernel.timeout()

####################################################################################################################################################

class StatInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        self.kernel.simulation.wait_if_paused()  # Si el simulador está pausado, este método se queda "esperando" acá, bloqueando el thread del hardware.
        tick = HARDWARE.clock.currentTick

        if hasattr(self.kernel, 'pending_runs'):
            runs_to_execute = [r for r in self.kernel.pending_runs if tick >= r['target_tick']]
            for r in runs_to_execute:
                threading.Thread(target=self.kernel.run, args=(r['program'], r['priority'])).start()
                self.kernel.pending_runs.remove(r)
        
        running_pid = "Idle"
        if self.kernel.running_pcb:
            running_pid = str(self.kernel.running_pcb.pid)
            
        ready_pids = [str(pcb.pid) for pcb in self.kernel.scheduler.ready_queue_for_frontend()]
        
        waiting_pids = []
        if self.kernel.io_device_controller.current_pcb:
            waiting_pids.append(str(self.kernel.io_device_controller.current_pcb.pid))

        waiting_pids.extend([str(pair['pcb'].pid) for pair in self.kernel.io_device_controller.waiting_queue])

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

        if running_pid == "Idle" and not ready_pids and self.kernel.io_device_controller.device_is_idle():
            self.kernel.idle_count += 1
        else:
            self.kernel.idle_count = 0

####################################################################################################################################################

class AbstractScheduler(ABC): # Es la interfaz que define el protocolo para todos los Schedulers.

    def __init__(self, kernel):
        self._kernel = kernel

    @abstractmethod
    def add(self, pcb): # Agrega el PCB dado a la Ready Queue.
        pass

    @abstractmethod
    def get_next(self): # Describe el próximo PCB de la Ready Queue.
        pass

    def must_expropiate(self, pcb_in_cpu, pcb_to_add): # Describe si debe expropiar el PCB en CPU en comparación con el PCB a agregar o no.
        return False

    @abstractmethod
    def is_empty_ready_queue(self): # Describe si la Ready Queue se encuentra vacía.
        pass

    @abstractmethod
    def timeout(self): # Comportamiento que realiza el Scheduler en caso de una excepción de Timeout.
        pass

    @abstractmethod
    def ready_queue_for_frontend(self): # Describe la Ready Queue que necesita el Front-End para poder funcionar.
        pass

####################################################################################################################################################

class FCFSScheduler(AbstractScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)
        self._ready_queue = []

    @override
    def add(self, pcb): # Agrega el PCB dado al final de la Ready Queue.
        self._ready_queue.append(pcb)

    @override
    def get_next(self): # Describe y elimina el primer PCB de la Ready Queue.
        return self._ready_queue.pop(0)

    @override
    def is_empty_ready_queue(self): # Describe si la cantidad de PCBs de la Ready Queue es cero.
        return len(self._ready_queue) == 0

    def timeout(self): # Comportamiento que realiza el Scheduler en caso de una excepción de Timeout. En este caso, no hace nada.
        pass

    @override
    def ready_queue_for_frontend(self): # Describe la referencia de la Ready Queue.
        return self._ready_queue

####################################################################################################################################################

class RoundRobin(FCFSScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)
        HARDWARE.timer.quantum = 3   # Número de ticks de cada cuánto ocurre el context switch con el proceso en Running.

    @override
    def must_expropiate(self, pcb_in_cpu, pcb_to_add):
        return pcb_to_add.state != StatePCB.NEW and pcb_to_add.state != StatePCB.WAITING # Se quiere evitar el caso de que un proceso recién cargado o uno que vuelve del IOdevice expropie.

    @override
    def timeout(self):
        if not self.is_empty_ready_queue():
            next_pcb = self.get_next()
            self._kernel.add_to_running_if_idle(next_pcb)

####################################################################################################################################################

class NonPreemptivePriorityScheduler(AbstractScheduler):

    def __init__(self, kernel):
        super().__init__(kernel)
        self._ready_queues = {0: [], 1: [], 2: [], 3: [], 4: []}
        self._limite = 3             # Límite de ticks desde la entrada del proceso a la RQ para realizar aging.
        HARDWARE.timer.quantum = 0   # El chequeo del aging se realiza en todos los ticks.

    @property
    def ready_queues(self):
        return self._ready_queues

    @override
    def add(self, pcb):
        pcb.rq_entry_tick = HARDWARE.clock.currentTick
        rq_to_use = self._ready_queues[pcb.priority]
        rq_to_use.append(pcb)

    @override
    def get_next(self):
        for ready_queue in self._ready_queues.values():
            if ready_queue:
                return ready_queue.pop(0)
        return None

    @override
    def is_empty_ready_queue(self): # Devuelve si la Ready Queue se encuentra vacía. En este caso, si todas las Ready Queue del diccionario se encuentran vacías.
        return all(not ready_queue for ready_queue in self._ready_queues.values())

    def timeout(self):
        current_tick = HARDWARE.clock.currentTick
        num_ready_queues = len(self._ready_queues)

        # Se itera sobre las claves del diccionario desde la prioridad 1 en adelante.
        for priority in range(1, num_ready_queues):
            current_queue = self._ready_queues[priority]
            next_queue = self._ready_queues[priority - 1]

            # Se filtran los PCBs que cumplieron el tiempo límite para envejecer
            to_promote = [pcb for pcb in current_queue if current_tick - pcb.rq_entry_tick >= self._limite]

            for pcb in to_promote:
                current_queue.remove(pcb)         # Se saca de la cola actual
                pcb.rq_entry_tick = current_tick  # Se actualiza su tick de entrada.
                next_queue.append(pcb)            # Se pasa a la cola de mayor prioridad.

    @override
    def ready_queue_for_frontend(self):
        return [pcb for ready_queue in self._ready_queues.values() for pcb in ready_queue]

####################################################################################################################################################

class PreemptivePriorityScheduler(NonPreemptivePriorityScheduler):

    @override
    def must_expropiate(self, pcb_in_cpu, pcb_to_add):
        return pcb_to_add.priority < pcb_in_cpu.priority

####################################################################################################################################################

class Kernel: # Emulates the core of an Operative System

    def __init__(self):
        # Se instancian y registran los diferentes Handlers al Hardware.
        kill_handler = KillInterruptionHandler(self)
        HARDWARE.interruptVector.register(KILL_INTERRUPTION_TYPE, kill_handler)

        io_in_handler = IoInInterruptionHandler(self)
        HARDWARE.interruptVector.register(IO_IN_INTERRUPTION_TYPE, io_in_handler)

        io_out_handler = IoOutInterruptionHandler(self)
        HARDWARE.interruptVector.register(IO_OUT_INTERRUPTION_TYPE, io_out_handler)

        new_handler = NewInterruptionHandler(self)
        HARDWARE.interruptVector.register(NEW_INTERRUPTION_TYPE, new_handler)

        timeout_handler = TimeoutInterruptionHandler(self)
        HARDWARE.interruptVector.register(TIMEOUT_INTERRUPTION_TYPE, timeout_handler)

        stat_handler = StatInterruptionHandler(self)
        HARDWARE.interruptVector.register(STAT_INTERRUPTION_TYPE, stat_handler)

        # Se instancian los componentes que utiliza el Kernel.
        self._io_device_controller = IoDeviceController(HARDWARE.ioDevice)
        self._loader = Loader()
        self._pcb_table = PCBTable()
        self._dispatcher = Dispatcher()
        self._scheduler = PreemptivePriorityScheduler(self)
        self._running_pcb = None

        # Se instancian los componentes necesarios para el Front-End.
        self._gantt_history = []
        self._idle_count = 0
        self._console_output = []
        self._system_logs = []
        self._pending_runs = []
        self._version = 3
        self._simulation = SimulationControls(self)
        self._shell = Shell(self)
        self._all_schedulers = {"FCFS" : FCFSScheduler,
                               "Priority" : NonPreemptivePriorityScheduler,
                               "PreemptivePriority" : PreemptivePriorityScheduler,
                               "RoundRobin": RoundRobin}
        HARDWARE.cpu.enable_stats = True

    @property
    def io_device_controller(self):
        return self._io_device_controller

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
    def clock_paused(self):
        return self._simulation.clock_paused

    @property
    def console_output(self):
        return self._console_output

    @console_output.setter
    def console_output(self, value):
        self._console_output = value

    @property
    def system_logs(self):
        return self._system_logs

    @system_logs.setter
    def system_logs(self, value):
        self._system_logs = value

    @property
    def shell(self):
        return self._shell

    @property
    def gantt_history(self):
        return self._gantt_history

    @property
    def simulation(self):
        return self._simulation

    @property
    def pending_runs(self):
        return self._pending_runs

    @property
    def version(self):
        return self._version

    @property
    def idle_count(self):
        return self._idle_count

    @idle_count.setter
    def idle_count(self, value):
        self._idle_count = value

    def change_scheduler(self, scheduler_type):
        old_ready_queue = self._scheduler.ready_queue_for_frontend() if self._scheduler else []
        self._scheduler = self._all_schedulers[scheduler_type](self)

        for pcb in old_ready_queue: # Migrate Ready Queue.
            self._scheduler.add(pcb)

        log.logger.info(f"Scheduler changed to: {scheduler_type}")

    def add_gantt_entry(self, entry):
        self._gantt_history.append(entry)

    def run_batch(self, batch):
        log.logger.info("\n Executing batch: {name}".format(name = batch.name))
        for item in batch.programs:
            target_tick = HARDWARE.clock.currentTick + item['tick']
            self.pending_runs.append({'target_tick': target_tick, 'program': item['program'], 'priority': item['priority']})

    def run(self, program, priority): # Emulates a "system call" for programs execution
        log.logger.info("\n Executing program: {name}".format(name = program.name))
        log.logger.info(HARDWARE)
        parameters = {'program': program, 'priority': priority}
        new_irq = IRQ(NEW_INTERRUPTION_TYPE, parameters)
        HARDWARE.interruptVector.handle(new_irq)

    def timeout(self):
        self._scheduler.timeout()

    def add_to_running_if_idle(self, pcb):
        if HARDWARE.cpu.pc == -1:
            self.context_switch(pcb)
        else:
            self.add_if_can_expropiate(pcb)

    def add_if_can_expropiate(self, pcb_to_add):
        old_pcb = self.running_pcb

        if self._scheduler.must_expropiate(old_pcb, pcb_to_add): # Si se puede expropiar tiempo de cpu, se expropia.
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
        self._running_pcb = pcb_to_add

    def try_load_next_pcb(self):
        old_pcb = self.running_pcb
        self.dispatcher.save(old_pcb)

        if not self.scheduler.is_empty_ready_queue():
            next_pcb = self.scheduler.get_next()
            self.context_switch(next_pcb)
        else:
            self._running_pcb = None

    def __repr__(self):
        return "Kernel "