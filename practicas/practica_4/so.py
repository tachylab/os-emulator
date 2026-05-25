#!/usr/bin/env python
from typing import override

from hardware import *
import log
from enum import Enum, auto
from abc import ABC, abstractmethod
import sys

from practicas.practica_4.hardware import Hardware

sys.path.append('../utils')
from shell import Shell
from simulation import SimulationControls
import threading

####################################################################################################################################################

class StatePCB(Enum): # Son los diferentes estados de un proceso. Se utiliza en el atributo 'state' del PCB.
    NEW = auto()
    READY = auto()
    RUNNING = auto()
    WAITING = auto()
    TERMINATED = auto()

####################################################################################################################################################

class PCB: # Es el PCB de un proceso.

    def __init__(self, pid, page_table, priority):
        # Se valida que la prioridad dada para instanciar el PCB se encuentra dentro del rango válido definido.
        if priority < 0 or priority > 4:
            raise ValueError("La prioridad debe ser un valor entre 0 y 4.")

        # Se asignan los valores necesarios a los atributos del PCB para su instanciación.
        self._pid = pid                     # Es el identificador único del proceso.
        self._pc = 0                        # Es la dirección lógica de memoria de la próxima instrucción a ejecutar que tiene el PCB.
        self._priority = priority           # Es la prioridad que tiene el PCB (usado principalmente en los Schedulers con prioridad).
        self._state = StatePCB.NEW          # Es el estado en el que se encuentra el PCB.
        self._rq_entry_tick = None          # Es el tick en el que el PCB entró en la Ready Queue.
        self._page_table = page_table

    @property
    def pid(self): # Describe el número de PID que tiene el PCB.
        return self._pid

    @property
    def pc(self): # Describe el PC que tiene el PCB.
        return self._pc

    @pc.setter
    def pc(self, new_pc): # Asigna un nuevo PC al PCB mediante el valor dado por parámetro.
        self._pc = new_pc

    @property
    def state(self): # Describe el estado en el que se encuentra el PCB.
        return self._state

    @state.setter
    def state(self, new_state): # Asigna un nuevo estado al PCB mediante el valor dado por parámetro.
        self._state = new_state

    @property
    def priority(self): # Describe la prioridad que tiene el PCB.
        return self._priority

    @property
    def rq_entry_tick(self): # Describe el número de tick en el que el PCB ingresó a la Ready Queue. Fundamental para el aging.
        return self._rq_entry_tick

    @rq_entry_tick.setter
    def rq_entry_tick(self, tick): # Asigna el número de tick en el que el PCB ingresó a la Ready Queue mediante el valor dado por parámetro.
        self._rq_entry_tick = tick

    @property
    def page_table(self):
        return self._page_table

####################################################################################################################################################

class PCBTable: # Es la estructura que almacena todos los PCBs existentes del Kernel.

    def __init__(self):
        # Se asignan los valores necesarios a los atributos de la PCBTable para su instanciación.
        self._pcbs = {}    # Diccionario que almacena los diferentes PCBs existentes, asociando PIDs (claves) con PCBs (valores).
        self._new_pid = 0  # Es el PID disponible para un nuevo PCB.

    @property
    def pcbs(self): # Describe el diccionario que contiene los diferentes PCBs existentes.
        return self._pcbs

    @property
    def new_pid(self): # No tiene funcionalidad. Existe únicamente para poder definir el setter.
        return None

    @new_pid.setter
    def new_pid(self, value): # Asigna el valor del nuevo PID a la PCBTable mediante el valor dado por parámetro.
        self._new_pid = value

    def get(self, pid): # Describe el PCB asociado al PID dado por parámetro.
        return self._pcbs[pid]

    def get_new_pid(self): # Describe el PID para un nuevo PCB.
        pid = self._new_pid
        self._new_pid += 1
        return pid

    def add(self, pcb): # Añade al diccionario de PCBs el PCB dado por parámetro, asociándolo a su mismo PID.
        self._pcbs[pcb.pid] = pcb

    def remove(self, pid): # Elimina el PID dado por parámetro y su respectivo PCB del diccionario de PCBs.
        self._pcbs.pop(pid)

####################################################################################################################################################

class Dispatcher: # Es el encargado de hacer el context switch, guardando el estado del proceso actual y cargando el del próximo a ejecutarse en la CPU.

    def load(self, pcb): # Carga el contexto del proceso asociado al PCB dado por parámetro para poder continuar su ejecución.
        HARDWARE.cpu.pc = pcb.pc

        HARDWARE.mmu.resetTLB()
        for index in pcb.page_table:
            HARDWARE.mmu.setPageFrame(index, pcb.page_table[index])

    def save(self, pcb): # Guarda el contexto del proceso asociado al PCB dado por parámetro y libera la CPU.
        pcb.pc = HARDWARE.cpu.pc
        HARDWARE.cpu.pc = -1

####################################################################################################################################################

class Loader: # Es el encargado de cargar programas en memoria y definir la próxima dirección física disponible de memoria.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del Loader para su instanciación.
        self._next_dir_to_load = 0      # Es la próxima dirección física disponible en memoria para cargar un programa.
        self._memory_map = {} # Diccionario que almacena direcciones físicas de memoria asociadas al PCB del proceso perteneciente de la instrucción almacenada.
        self._kernel = kernel

    @property
    def memory_map(self): # Describe el diccionario que contiene las diferentes direcciones físicas de la memoria asociadas al PCB del proceso perteneciente de la instrucción almacenada.
        return self._memory_map

    @property
    def next_dir_to_load(self): # Describe la próxima dirección física disponible en memoria.
        return self._next_dir_to_load

    @next_dir_to_load.setter
    def next_dir_to_load(self, value): # Asigna la próxima dirección física disponible en memoria al Loader mediante el valor dado por parámetro.
        self._next_dir_to_load = value

    def load(self, program, pid): # Carga todas las instrucciones del programa dado de forma secuencial en memoria.
        page_table = {}
        frame_size = HARDWARE.mmu.frameSize
        prog_size = len(program.instructions)
        needed_frames = self._kernel.memory_manager.needed_frames(prog_size)
        frames = self._kernel.memory_manager.alloc_frames(needed_frames)

        for logical_addr in range(0, prog_size):
            page_id = logical_addr // frame_size # Calcula a qué página pertenece cada instrucción.
            offset = logical_addr % frame_size # Calcula el offset de cada instrucción dentro de la página

            frame_id = frames[page_id] # Busca el frame físico asignado a esta página
            page_table[page_id] = frame_id # Guardamos la asignación el la page table.

            physical_addr = (frame_id * frame_size) + offset #Calcula la dirección física destino haciendo: (número de frame * tamaño de frame) + offset

            instruction = program.instructions[logical_addr]
            HARDWARE.memory.write(physical_addr, instruction)

            self.memory_map[physical_addr] = pid

        return page_table

    def can_load_program(self, program): # Describe si puede cargar el programa dado por parámetro en la memoria.
        return self._kernel.memory_manager.can_load(len(program.instructions))

####################################################################################################################################################

class Program: # Es la entidad pasiva que contiene todas las instrucciones que lo conforman.

    def __init__(self, name, instructions):
        # Se asignan los valores necesarios a los atributos del Program para su instanciación.
        self._name = name                                   # Es el nombre del programa.
        self._instructions = self.expand(instructions)      # Es la lista de las instrucciones del programa.

    @property
    def name(self): # Describe el nombre del programa.
        return self._name

    @name.setter
    def name(self, value): # Asigna un nuevo nombre al programa mediante el valor dado.
        self._name = value

    @property
    def instructions(self): # Describe las instrucciones del programa.
        return self._instructions

    def add_instruction(self, instruction): # Añade a las instrucciones del programa la instrucción dada por parámetro.
        self._instructions.append(instruction)

    def expand(self, instructions): # Describe la lista de instrucciones dada después de ser aplanada.
        expanded = []

        for i in instructions:
            if isinstance(i, list): # Si el elemento actual es una lista, añade todas sus instrucciones a la lista temporal. Si no, lo añade sin más.
                expanded.extend(i)
            else:
                expanded.append(i)

        last = expanded[-1]

        if not ASM.isEXIT(last): # Si la última instrucción de la lista temporal no es 'EXIT' la agrega.
            expanded.append(INSTRUCTION_EXIT)

        return expanded

    def __repr__(self):
        return "Program({name}, {instructions})".format(name=self._name, instructions=self._instructions)

####################################################################################################################################################

class Batch: # Es la estructura que contiene todos los programas de forma secuencial que lo conforman.

    def __init__(self, name, kernel):
        # Se asignan los valores necesarios a los atributos del Batch para su instanciación.
        self._kernel = kernel
        self.name = name            # Es el nombre que tiene el Batch.
        self.programs = []       # Es la lista de programas que tiene el Batch.

    def add_program(self, path, tick, priority = 1): # Añade a la lista de programas del Batch el programa dado por parámetro.
        self.programs.append({'program': self._kernel.file_system.read(path), 'tick': tick, 'priority': priority})

####################################################################################################################################################

class IoDeviceController: # Es el encargado de representar al controlador de un dispositivo de Entrada/Salida.

    def __init__(self, device):
        # Se asignan los valores necesarios a los atributos del IoDeviceController para su instanciación.
        self._device = device           # Es el dispositivo del controlador.
        self._waiting_queue = []        # Es la lista de espera de quienes quieren acceder al dispositivo del controlador.
        self._current_pcb = None        # Es el PCB del proceso que

    @property
    def waiting_queue(self): #
        return self._waiting_queue

    @property
    def current_pcb(self): #
        return self._current_pcb

    def run_operation(self, pcb, instruction): #
        pair = {'pcb': pcb, 'instruction': instruction}
        self._waiting_queue.append(pair) # append: adds the element at the end of the queue
        self.load_from_waiting_queue_if_apply() # try to send the instruction to hardware's device (if is idle)

    def load_from_waiting_queue_if_apply(self): #
        if (len(self._waiting_queue) > 0) and self._device.is_idle:
            pair = self._waiting_queue.pop(0) # pop(): extracts (deletes and return) the first element in queue
            pcb = pair['pcb']
            instruction = pair['instruction']
            self._current_pcb = pcb
            self._device.execute(instruction)

    def get_finished_pcb(self): #
        finished_pcb = self._current_pcb
        self._current_pcb = None
        self.load_from_waiting_queue_if_apply()
        return finished_pcb

    def device_is_idle(self): #
        return self._device.is_idle

    def __repr__(self):
        return "IoDeviceController for {deviceID} running: {currentPCB} waiting: {waiting_queue}".format(deviceID=self._device.deviceId, currentPCB=self._current_pcb, waiting_queue=self._waiting_queue)

####################################################################################################################################################

class AbstractInterruptionHandler: # Es el protocolo común de cada Handlers asociado a cada Interrupción.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del AbstractInterruptionHandler.
        self._kernel = kernel       # Es el Kernel al que pertenece el Handler.

    @property
    def kernel(self): # Describe el Kernel al que pertenece el Handler.
        return self._kernel

    def execute(self, irq): # Es el comportamiento que tiene el Handler.
        log.logger.error("-- EXECUTE MUST BE OVERRIDDEN in class {classname}".format(classname=self.__class__.__name__))

####################################################################################################################################################

class KillInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#KILL'.
        log.logger.info(" Program Finished ")
        running_pcb = self.kernel.running_pcb
        running_pcb.state = StatePCB.TERMINATED
        self._kernel.memory_manager.free_frames(self.extract_frames())
        self.kernel.try_load_next_pcb()

    def extract_frames(self):
        running_pcb = self.kernel.running_pcb
        frames = []

        for index in running_pcb.page_table:
            frames.append(running_pcb.page_table[index])

        return frames

####################################################################################################################################################

class IoInInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#IO_IN'.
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
        path = parameters['path']
        program = self.kernel.file_system.read(path)
        priority = parameters['priority']
        loader = self.kernel.loader

        if loader.can_load_program(program):
            pcb_table = self.kernel.pcb_table
            pid = pcb_table.get_new_pid()
            pcb = PCB(pid, loader.load(program, pid), priority)
            pcb_table.add(pcb)
            self.kernel.add_to_running_if_idle(pcb)
            msg = f"Program '{path}' started with priority {priority}."
            log.logger.info(msg)
            self.kernel.shell._print(msg)
        else:
            msg = f"Cannot load program {program.name}: Memory Full!"
            log.logger.error(msg)
            self.kernel.shell._print(msg)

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
        # Se asignan los valores necesarios a los atributos del AbstractScheduler.
        self._kernel = kernel       # Es el Kernel al que pertenece el Scheduler.

    @abstractmethod
    def add(self, pcb): # Agrega el PCB dado a la Ready Queue del Scheduler.
        pass

    @abstractmethod
    def get_next(self): # Describe el próximo PCB de la Ready Queue del Scheduler.
        pass

    def must_expropiate(self, pcb_in_cpu, pcb_to_add): # Describe si el Scheduler debe expropiar el proceso en CPU comparando el proceso a agregar mediante sus PCBs.
        return False

    @abstractmethod
    def is_empty_ready_queue(self): # Describe si la Ready Queue del Scheduler se encuentra vacía.
        pass

    @abstractmethod
    def timeout(self): # Comportamiento que realiza el Scheduler en caso de una excepción de '#TIMEOUT'.
        pass

    @abstractmethod
    def ready_queue_for_frontend(self): # Describe la Ready Queue del Scheduler que necesita el Front-End para poder funcionar.
        pass

####################################################################################################################################################

class FCFSScheduler(AbstractScheduler):

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del FCFSScheduler para su instanciación.
        super().__init__(kernel)    # Es el Kernel al que pertenece el Scheduler.
        self._ready_queue = []      # Es la Ready Queue que administra el Scheduler.

    @override
    def add(self, pcb): # Agrega el PCB dado al final de la Ready Queue del Scheduler.
        self._ready_queue.append(pcb)

    @override
    def get_next(self): # Describe y elimina el primer PCB de la Ready Queue del Scheduler.
        return self._ready_queue.pop(0)

    @override
    def is_empty_ready_queue(self): # Describe si la Ready Queue del Scheduler se encuentra vacía.
        return len(self._ready_queue) == 0

    def timeout(self): # Comportamiento que realiza el Scheduler en caso de una excepción de '#TIMEOUT'. En este caso, no hace nada.
        pass

    @override
    def ready_queue_for_frontend(self): # Describe la Ready Queue que posee el Scheduler.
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

class FileSystem:
    def __init__(self):
        self._programs = {}

    def contains_program(self, path):
        return path in self._programs

    def write(self, path, program):
        self._programs[path] = program

    def read(self, path):
        return self._programs[path]

class MemoryManager:
    def __init__(self):
        self._frames = []
        self.initialize_memory()

    def initialize_memory(self):
        frame_amount = HARDWARE.memory.size // HARDWARE.mmu.frameSize
        self._frames = list(range(0, frame_amount))

    def alloc_frames(self, amount):
        allocated_frames = self._frames[:amount]
        del self._frames[:amount]

        return allocated_frames

    def free_frames(self, frames_list):
        self._frames.extend(frames_list)

    def needed_frames(self, amount):
        needed_amount = amount / HARDWARE.mmu.frameSize
        if not needed_amount.is_integer():
            needed_amount = int(needed_amount) + 1
        return int(needed_amount)

    def can_load(self, amount):
        return self.needed_frames(amount) <= len(self._frames)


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
        self._loader = Loader(self)
        self._pcb_table = PCBTable()
        self._dispatcher = Dispatcher()
        self._memory_manager = MemoryManager()
        self._scheduler = PreemptivePriorityScheduler(self)
        self._running_pcb = None

        # Se instancian los componentes necesarios para el Front-End.
        self._gantt_history = []
        self._idle_count = 0
        self._console_output = []
        self._system_logs = []
        self._pending_runs = []
        self._version = 4
        self._simulation = SimulationControls(self)
        self._shell = Shell(self)
        self._file_system = FileSystem()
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
    def memory_manager(self):
        return self._memory_manager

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
    def file_system(self):
        return self._file_system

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

    def change_scheduler(self, scheduler_type, quantum=None):
        old_ready_queue = self._scheduler.ready_queue_for_frontend() if self._scheduler else []
        self._scheduler = self._all_schedulers[scheduler_type](self)

        if scheduler_type == "RoundRobin" and quantum is not None:
            HARDWARE.timer.quantum = quantum

        for pcb in old_ready_queue: # Migrate Ready Queue.
            self._scheduler.add(pcb)

        log.logger.info(f"Scheduler changed to: {scheduler_type} (Quantum: {HARDWARE.timer.quantum})")

    def add_gantt_entry(self, entry):
        self._gantt_history.append(entry)

    def run_batch(self, batch):
        log.logger.info("\n Executing batch: {name}".format(name = batch.name))
        for item in batch.programs:
            target_tick = HARDWARE.clock.currentTick + item['tick']
            self.pending_runs.append({'target_tick': target_tick, 'program': item['program'], 'priority': item['priority']})

    def run(self, path, priority): # Emulates a "system call" for programs execution
        log.logger.info("\n Executing program: {name}".format(name = self.file_system.read(path).name))
        log.logger.info(HARDWARE)
        parameters = {'path': path, 'priority': priority}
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