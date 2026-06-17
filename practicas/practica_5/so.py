#!/usr/bin/env python
from typing import override

from hardware import *
import log
from enum import Enum, auto
from abc import ABC, abstractmethod
import sys

from hardware import IRQ

sys.path.append('../utils')
from shell import Shell
from simulation import SimulationControls
import threading



class StatePCB(Enum): # Son los diferentes estados de un proceso. Se utiliza en el atributo 'state' del PCB.
    NEW = auto()
    READY = auto()
    RUNNING = auto()
    WAITING = auto()
    TERMINATED = auto()



class PCB: # Es el PCB de un proceso.

    def __init__(self, pid, page_table, priority, path):
        # Se valida que la prioridad dada para instanciar el PCB se encuentra dentro del rango válido definido.
        if priority < 0 or priority > 4:
            raise ValueError("La prioridad debe ser un valor entre 0 y 4.")

        # Se asignan los valores necesarios a los atributos del PCB para su instanciación.
        self._pid = pid                     # Es el identificador único del proceso.
        self._pc = 0                        # Es la dirección lógica de memoria de la próxima instrucción a ejecutar que tiene el proceso.
        self._priority = priority           # Es la prioridad que tiene el proceso (usado principalmente en los Schedulers con prioridad).
        self._state = StatePCB.NEW          # Es el estado en el que se encuentra el proceso.
        self._rq_entry_tick = None          # Es el tick en el que el proceso entró en la Ready Queue.
        self._page_table = page_table       # Es la page table del proceso.
        self._path = path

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
    def page_table(self): # Describe la page table del PCB.
        return self._page_table

    @property
    def path(self):
        return self._path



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

    def get_new_pid(self): # Describe el PID para ser asignado a un nuevo PCB.
        pid = self._new_pid
        self._new_pid += 1
        return pid

    def add(self, pcb): # Añade al diccionario de PCBs el PCB dado por parámetro, asociándolo a su mismo PID.
        self._pcbs[pcb.pid] = pcb

    def remove(self, pid): # Elimina el PID dado por parámetro y su respectivo PCB del diccionario de PCBs.
        self._pcbs.pop(pid)



class Dispatcher: # Es el encargado de hacer el context switch, guardando el estado del proceso actual y cargando el del próximo a ejecutarse en la CPU.

    def load(self, pcb): # Carga el contexto del proceso asociado al PCB dado por parámetro para poder continuar su ejecución.
        HARDWARE.cpu.pc = pcb.pc
        self.update_tlb_entry(pcb)
        page_id = pcb.pc // HARDWARE.mmu.frameSize
        pcb.page_table[page_id]['Reference Bit'] = True
        print("Save: El proceso " + str(pcb.pid) + " en la página " + str(page_id) + " tiene el Reference Bit " + str(pcb.page_table[page_id]['Reference Bit']))

    def update_tlb_entry(self, pcb):
        HARDWARE.mmu.resetTLB()
        self.load_tlb_with(pcb)

    def load_tlb_with(self, pcb):
        for page_id in pcb.page_table:
            frame_id = pcb.page_table[page_id]['Frame ID']
            HARDWARE.mmu.setPageFrame(page_id, frame_id)

    def save(self, pcb): # Guarda el contexto del proceso asociado al PCB dado por parámetro y libera la CPU.
        pcb.pc = HARDWARE.cpu.pc
        HARDWARE.cpu.pc = -1
        page_id = pcb.pc // HARDWARE.mmu.frameSize

        if pcb.state != StatePCB.TERMINATED:
            pcb.page_table[page_id]['Reference Counter'] += 1
            pcb.page_table[page_id]['Last Reference'] = HARDWARE.clock.currentTick



class Loader: # Es el encargado de cargar programas en memoria y definir la próxima dirección física disponible de memoria.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del Loader para su instanciación.
        self._next_dir_to_load = 0      # Es la próxima dirección física disponible en memoria para cargar un programa.
        self._memory_map = {}           # Diccionario que almacena direcciones físicas de memoria asociadas al PCB del proceso perteneciente de la instrucción almacenada.
        self._kernel = kernel           # Es el Kernel al que pertenece el Loader.

    @property
    def memory_map(self): # Describe el diccionario que contiene las diferentes direcciones físicas de la memoria asociadas al PCB del proceso perteneciente de la instrucción almacenada.
        return self._memory_map

    @property
    def next_dir_to_load(self): # Describe la próxima dirección física disponible en memoria.
        return self._next_dir_to_load

    @next_dir_to_load.setter
    def next_dir_to_load(self, value): # Asigna la próxima dirección física disponible en memoria al Loader mediante el valor dado por parámetro.
        self._next_dir_to_load = value

    def create_page_table(self, prog_size): # Carga todas las instrucciones del programa dado de forma secuencial en memoria.
        needed_frames = self._kernel.memory_manager.needed_frames(prog_size)
        page_table = {}
        for page_id in range(0, needed_frames):
            page_table[page_id] = {'Frame ID': None,
                                   'Valid Invalid Bit': False,
                                   'Last Reference': None,
                                   'Reference Bit': False,
                                   'Reference Counter': 0,
                                   'Dirty Bit': False}
        return page_table

    def load(self, pcb, id_page_to_load):
        instructions = self._kernel.file_system.read(pcb.path).instructions
        frame = self._kernel.memory_manager.alloc_frame(pcb, id_page_to_load)
        print("Loader load: El proceso " + str(pcb.pid) + " recibió el Frame ID " + str(frame['Frame ID']) + " para cargar en memoria.")
        frame_size = HARDWARE.mmu.frameSize
        start_in = frame_size * id_page_to_load
        final_in = min ((start_in + frame_size), len(instructions))

        for logical_addr in range(start_in, final_in):
            instruction = instructions[logical_addr]
            offset = logical_addr % frame_size                              # Calcula el offset de cada instrucción dentro de la página.
            physical_addr = (frame['Frame ID'] * frame_size) + offset       # Calcula la dirección física destino haciendo: (número de frame * tamaño de frame) + offset.
            HARDWARE.memory.write(physical_addr, instruction)
            self.memory_map[physical_addr] = pcb.pid



class FileSystem: # Es el sistema de archivos del sistema operativo.

    def __init__(self): #
        # Se asignan los valores necesarios a los atributos del FileSystem para su instanciación.
        self._programs = {}        # Diccionario que almacena los programas y el path en el que se encuentran almacenados.

    def contains_program(self, path): # Describe si el path dado por parámetro existe dentro del file system.
        return path in self._programs

    def write(self, path, program): # Escribe el programa en el path dado por parámetro.
        self._programs[path] = program

    def read(self, path): # Describe el programa que está en el path dado por parámetro.
        return self._programs[path]



class MemoryManager: # Es el componente del sistema operativo encargado de administrar la memoria principal.

    def __init__(self, algorithm):
        # Se asignan los valores necesarios a los atributos del MemoryManager para su instanciación.
        self._free_frames = []                              # Es la lista de los frames disponibles de la memoria principal.
        self._used_frames = []                              # Es la lista de los frames usados de la memoria principal.
        self._algorithm  = algorithm
        self.initialize_free_frames()

    def initialize_free_frames(self): # Inicializa la lista de frames disponibles en la memoria principal.
        frame_amount = HARDWARE.memory.size // HARDWARE.mmu.frameSize
        for frame_id in range(0, frame_amount):
            new_frame = {'Frame ID': frame_id, 'Used by PCB': None, 'Used by Page ID': None}
            self._free_frames.append(new_frame)

    def alloc_frame(self, pcb, page_id):
        if self._free_frames:
            frame = self._free_frames.pop(0)
            print("MM Alloc Frame: Hay frame libre")
        else:
            print("MM Alloc Frame: No hay frame libre")
            frame = self._algorithm.select_victim(self)
            victim_pcb = frame['Used by PCB']
            victim_page_id = frame['Used by Page ID']
            victim_pcb.page_table[victim_page_id]['Frame ID'] = None
            victim_pcb.page_table[victim_page_id]['Valid Invalid Bit'] = False
            victim_pcb.page_table[victim_page_id]['Last Reference'] = None
            victim_pcb.page_table[victim_page_id]['Reference Bit'] = False
            victim_pcb.page_table[victim_page_id]['Reference Counter'] = 0
            victim_pcb.page_table[victim_page_id]['Dirty Bit'] = False

        frame['Used by PCB'] = pcb
        frame['Used by Page ID'] = page_id
        pcb.page_table[page_id]['Valid Invalid Bit'] = True
        pcb.page_table[page_id]['Frame ID'] = frame['Frame ID']
        print("MM Alloc Frame: El proceso " + str(pcb.pid) + " cargó en su página " + str(page_id) + " el Frame ID " + str(pcb.page_table[page_id]['Frame ID']))
        self._used_frames.append(frame)

        return frame

    def select_victim(self, index_victim):
        return self._used_frames.pop(index_victim)

    def free_frames_of(self, running_pcb): # Añade la lista de frames dada por parámetro en la lista de frames disponibles.
        for page_id in running_pcb.page_table:
            page = running_pcb.page_table[page_id]
            if page['Valid Invalid Bit']:
                frame = self.used_frame_of_id_page(running_pcb, page_id)
                self._used_frames.remove(frame)
                page['Frame ID'] = None
                page['Valid Invalid Bit'] = False
                page['Last Reference'] = None
                page['Reference Bit'] = False
                page['Reference Counter'] = 0
                page['Dirty Bit'] = False
                frame['Used by PCB'] = None
                frame['Used by Page ID'] = None
                self._free_frames.append(frame)

    def used_frame_of_id_page(self, running_pcb, page_id):
        used_frame = None
        for frame in self._used_frames:
            if frame['Used by PCB'] == running_pcb and frame['Used by Page ID'] == page_id:
                used_frame = frame
        return used_frame

    def needed_frames(self, amount): # Describe la cantidad de frames que se necesitan para la cantidad de instrucciones dada por parámetro.
        needed_amount = amount / HARDWARE.mmu.frameSize
        if not needed_amount.is_integer():
            needed_amount = int(needed_amount) + 1
        return int(needed_amount)

    @property
    def used_frames(self):
        return self._used_frames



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



class Batch: # Es la estructura que contiene todos los programas de forma secuencial que lo conforman.

    def __init__(self, name, kernel):
        # Se asignan los valores necesarios a los atributos del Batch para su instanciación.
        self._kernel = kernel       # Es el Kernel al que pertenece el Batch.
        self.name = name            # Es el nombre que tiene el Batch.
        self.programs = []          # Es la lista de programas que tiene el Batch.

    def add_program(self, path, tick, priority = 1): # Añade a la lista de programas del Batch el programa dado por parámetro.
        self.programs.append({'program': path, 'tick': tick, 'priority': priority})



class IoDeviceController: # Es el encargado de representar al controlador de un dispositivo de Entrada/Salida.

    def __init__(self, device):
        # Se asignan los valores necesarios a los atributos del IoDeviceController para su instanciación.
        self._device = device           # Es el dispositivo del controlador.
        self._waiting_queue = []        # Es la lista de espera de quienes quieren acceder al dispositivo del controlador.
        self._current_pcb = None        # Es el PCB del proceso que el dispositivo está procesando su instrucción.

    @property
    def waiting_queue(self): # Describe la Waiting Queue del controlador del dispositivo.
        return self._waiting_queue

    @property
    def current_pcb(self): # Describe el PCB del proceso que el dispositivo está procesando su instrucción.
        return self._current_pcb

    def run_operation(self, pcb, instruction): # # Corre la instrucción del PCB asociado al respectivo proceso dado por parámetro.
        pair = {'pcb': pcb, 'instruction': instruction}
        self._waiting_queue.append(pair)            # Añade el elemento al final de la Waiting Queue.
        self.load_from_waiting_queue_if_apply()     # Trata de envíar la instrucción al dispositivo si es que está ocioso.

    def load_from_waiting_queue_if_apply(self): # Hace que el dispositivo ejecute la instrucción del primero en la Waiting Queue si es que hay uno.
        if (len(self._waiting_queue) > 0) and self._device.is_idle:
            pair = self._waiting_queue.pop(0)       # Devuelve y elimina el primero de la Waiting Queue.
            pcb = pair['pcb']
            instruction = pair['instruction']
            self._current_pcb = pcb
            self._device.execute(instruction)

    def get_finished_pcb(self): # Describe el proceso asociado a su PCB que el dispositivo terminó de procesar su instrucción.
        finished_pcb = self._current_pcb
        self._current_pcb = None
        self.load_from_waiting_queue_if_apply()
        return finished_pcb

    def device_is_idle(self): # Describe si el dispositivo está ocioso.
        return self._device.is_idle

    def __repr__(self):
        return "IoDeviceController for {deviceID} running: {currentPCB} waiting: {waiting_queue}".format(deviceID=self._device.deviceId, currentPCB=self._current_pcb, waiting_queue=self._waiting_queue)



class AbstractAlgorithm:

    def select_victim(self, memory_manager):
        pass



class FirstInFirstOut(AbstractAlgorithm):

    def select_victim(self, memory_manager):
        return memory_manager.select_victim(0)



class LeastRecentlyUsed(AbstractAlgorithm):

    def select_victim(self, memory_manager):
        used_frames = memory_manager.used_frames
        victim = None

        for frame in used_frames:
            if victim is None:
                victim = frame
            else:
                actual_victim_pcb = victim['Used by PCB']
                actual_victim_page_id = victim['Used by Page ID']
                actual_victim_last_reference = actual_victim_pcb.page_table[actual_victim_page_id]['Last Reference']

                possible_victim_pcb = frame['Used by PCB']
                possible_victim_page_id = frame['Used by Page ID']
                possible_victim_last_reference = possible_victim_pcb.page_table[possible_victim_page_id]['Last Reference']

                if possible_victim_last_reference < actual_victim_last_reference:
                    victim = frame

        index_victim = used_frames.index(victim)
        return memory_manager.select_victim(index_victim)



class LeastFrequentlyUsed(AbstractAlgorithm):

    def select_victim(self, memory_manager):
        used_frames = memory_manager.used_frames
        victim = None

        for frame in used_frames:
            if victim is None:
                victim = frame
            else:
                actual_victim_pcb = victim['Used by PCB']
                actual_victim_page_id = victim['Used by Page ID']
                actual_victim_reference_counter = actual_victim_pcb.page_table[actual_victim_page_id]['Reference Counter']

                possible_victim_pcb = frame['Used by PCB']
                possible_victim_page_id = frame['Used by Page ID']
                possible_victim_reference_counter = possible_victim_pcb.page_table[possible_victim_page_id]['Reference Counter']

                if possible_victim_reference_counter < actual_victim_reference_counter:
                    victim = frame

        index_victim = used_frames.index(victim)
        return memory_manager.select_victim(index_victim)



class MostFrequentlyUsed(AbstractAlgorithm):

    def select_victim(self, memory_manager):
        used_frames = memory_manager.used_frames
        victim = None

        for frame in used_frames:
            if victim is None:
                victim = frame
            else:
                actual_victim_pcb = victim['Used by PCB']
                actual_victim_page_id = victim['Used by Page ID']
                actual_victim_reference_counter = actual_victim_pcb.page_table[actual_victim_page_id]['Reference Counter']

                possible_victim_pcb = frame['Used by PCB']
                possible_victim_page_id = frame['Used by Page ID']
                possible_victim_reference_counter = possible_victim_pcb.page_table[possible_victim_page_id]['Reference Counter']

                if possible_victim_reference_counter > actual_victim_reference_counter:
                    victim = frame

        index_victim = used_frames.index(victim)
        return memory_manager.select_victim(index_victim)



class SecondChance(AbstractAlgorithm):

    def select_victim(self, memory_manager):
        used_frames = memory_manager.used_frames
        victim = self.find_first_invalid_reference_frame(used_frames)

        if victim is None:
            victim = self.find_first_invalid_reference_frame(used_frames)

        index_victim = used_frames.index(victim)
        return memory_manager.select_victim(index_victim)

    def find_first_invalid_reference_frame(self, used_frames):
        victim = None

        for frame in used_frames:
            actual_pcb = frame['Used by PCB']
            actual_page_id = frame['Used by Page ID']
            actual_reference_bit = actual_pcb.page_table[actual_page_id]['Reference Bit']

            if not actual_reference_bit:
                victim = frame
                break
            else:
                actual_pcb.page_table[actual_page_id]['Reference Bit'] = False

        return victim



class AbstractInterruptionHandler: # Es el protocolo común de cada Handlers asociado a cada Interrupción.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del AbstractInterruptionHandler.
        self._kernel = kernel       # Es el Kernel al que pertenece el Handler.

    @property
    def kernel(self): # Describe el Kernel al que pertenece el Handler.
        return self._kernel

    def execute(self, irq): # Es el comportamiento que tiene el Handler.
        log.logger.error("-- EXECUTE MUST BE OVERRIDDEN in class {classname}".format(classname=self.__class__.__name__))



class KillInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#KILL'.

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#KILL'.
        log.logger.info(" Program Finished ")
        running_pcb = self.kernel.running_pcb
        running_pcb.state = StatePCB.TERMINATED
        self.kernel.memory_manager.free_frames_of(running_pcb)
        self.kernel.try_load_next_pcb()



class IoInInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#IO_IN'.

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#IO_IN'.
        operation = irq.parameters
        running_pcb = self.kernel.running_pcb
        self.kernel.io_device_controller.run_operation(running_pcb, operation)
        running_pcb.state = StatePCB.WAITING
        self.kernel.try_load_next_pcb()
        log.logger.info(self.kernel.io_device_controller)



class IoOutInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#IO_OUT'.

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#IO_OUT'.
        pcb_waiting = self.kernel.io_device_controller.get_finished_pcb()
        self.kernel.add_to_running_if_idle(pcb_waiting)
        log.logger.info(self.kernel.io_device_controller)



class NewInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#NEW'.

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#NEW'.
        parameters = irq.parameters
        path = parameters['path']
        priority = parameters['priority']

        pid = self.kernel.pcb_table.get_new_pid()
        prog_size = len(self.kernel.file_system.read(path).instructions)
        page_table = self.kernel.loader.create_page_table(prog_size)

        pcb = PCB(pid, page_table, priority, path)

        self.kernel.pcb_table.add(pcb)
        self.kernel.add_to_running_if_idle(pcb)

        msg = f"Program '{path}' started with priority {priority}."
        log.logger.info(msg)
        self.kernel.shell._print(msg)



class TimeoutInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#TIMEOUT'.

    def execute(self, irq):  # Es el comportamiento que tiene el Handler de la interrupción '#TIMEOUT'.
        self.kernel.timeout()



class PageFaultInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#PAGEFAULT'.

    def execute(self, irq):
        running_pcb = self.kernel.running_pcb
        id_page_to_load = irq.parameters
        self.update_state_of(running_pcb, id_page_to_load)
        self.kernel.loader.load(running_pcb, id_page_to_load)
        self.kernel.dispatcher.update_tlb_entry(running_pcb)

    def update_state_of(self, pcb, page_id):
        pcb.page_table[page_id]['Reference Bit'] = True
        print("Page Fault: El proceso " + str(pcb.pid) + " en la página " + str(page_id) + " tiene el Reference Bit " + str(pcb.page_table[page_id]['Reference Bit']))
        if page_id != 0:
            previous_page_id = page_id - 1
            pcb.page_table[previous_page_id]['Reference Counter'] += 1
            pcb.page_table[previous_page_id]['Last Reference'] = HARDWARE.clock.currentTick - 1



class StatInterruptionHandler(AbstractInterruptionHandler): # Es el Handler encargado de manejar la interrupción de '#STAT'.

    def execute(self, irq): # Es el comportamiento que tiene el Handler de la interrupción '#STAT'.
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



class FCFSScheduler(AbstractScheduler): # Representa el First-Come First-Served Scheduler.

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



class RoundRobin(FCFSScheduler): # Representa el Round Robin Scheduler.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del RoundRobin para su instanciación.
        super().__init__(kernel)     # Es el Kernel al que pertenece el Scheduler.
        HARDWARE.timer.quantum = 3   # Número de ticks de cada cuánto ocurre el context switch con el proceso en Running.

    @override
    def must_expropiate(self, pcb_in_cpu, pcb_to_add): # Describe si el Scheduler tiene que expropiar el proceso en la CPU con el proceso a añadir dado por parámetro.
        # Se quiere evitar el caso de que un proceso recién cargado o uno que vuelve del IOdevice expropie.
        return pcb_to_add.state != StatePCB.NEW and pcb_to_add.state != StatePCB.WAITING

    @override
    def timeout(self): # Carga el próximo proceso de la Ready Queue en CPU.
        if not self.is_empty_ready_queue():
            next_pcb = self.get_next()
            self._kernel.add_to_running_if_idle(next_pcb)



class NonPreemptivePriorityScheduler(AbstractScheduler): # Representa el Non-Preemptive Priority Queue Scheduler.

    def __init__(self, kernel):
        # Se asignan los valores necesarios a los atributos del NonPreemptivePriorityScheduler para su instanciación.
        super().__init__(kernel)                                 # Es el Kernel al que pertenece el Scheduler.
        self._ready_queues = {0: [], 1: [], 2: [], 3: [], 4: []} # Es el diccionario que asocia las diferentes prioridades con su respectiva Ready Queue.
        self._limite = 3                                         # Límite de ticks desde la entrada del proceso a la RQ para realizar aging.
        HARDWARE.timer.quantum = 0                               # El chequeo del aging se realiza en todos los ticks.

    @property
    def ready_queues(self): # Describe el diccionario que asocia las diferentes prioridades con su respectiva Ready Queue.
        return self._ready_queues

    @override
    def add(self, pcb): # Añade a la Ready Queue el PCB dado por parámetro en base a su prioridad.
        pcb.rq_entry_tick = HARDWARE.clock.currentTick
        rq_to_use = self._ready_queues[pcb.priority]
        rq_to_use.append(pcb)

    @override
    def get_next(self): # Describe el próximo PCB en la Ready Queue si es que hay. En caso contrario, describe None.
        for ready_queue in self._ready_queues.values():
            if ready_queue:
                return ready_queue.pop(0)
        return None

    @override
    def is_empty_ready_queue(self): # Devuelve si la Ready Queue se encuentra vacía. En este caso, si todas las Ready Queue del diccionario se encuentran vacías.
        return all(not ready_queue for ready_queue in self._ready_queues.values())

    def timeout(self): # Realiza el aging sobre todos los procesos en la Ready Queue que lo necesitan.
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
    def ready_queue_for_frontend(self): # Describe la Ready Queue que necesita el Front-End, la cual son todas las Ready Queue aplanadas en una lista.
        return [pcb for ready_queue in self._ready_queues.values() for pcb in ready_queue]



class PreemptivePriorityScheduler(NonPreemptivePriorityScheduler): # Representa el Preemptive Priority Queue Scheduler.

    @override
    def must_expropiate(self, pcb_in_cpu, pcb_to_add): # Describe si el Scheduler tiene que expropiar el proceso en la CPU con el proceso a añadir dado por parámetro.
        return pcb_to_add.priority < pcb_in_cpu.priority



class Kernel: # Simula el núcleo de un sistema operativo.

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

        page_fault_handler = PageFaultInterruptionHandler(self)
        HARDWARE.interruptVector.register(PAGE_FAULT_INTERRUPTION_TYPE, page_fault_handler)

        # Se instancian y/o configuran los componentes que utiliza el Kernel.
        HARDWARE.mmu.frameSize = 4
        self._io_device_controller = IoDeviceController(HARDWARE.ioDevice)
        self._loader = Loader(self)
        self._pcb_table = PCBTable()
        self._dispatcher = Dispatcher()
        self._memory_manager = MemoryManager(SecondChance())
        self._scheduler = PreemptivePriorityScheduler(self)
        self._running_pcb = None

        # Se instancian los componentes necesarios para el Front-End.
        self._gantt_history = []
        self._idle_count = 0
        self._console_output = []
        self._system_logs = []
        self._pending_runs = []
        self._version = 5
        self._simulation = SimulationControls(self)
        self._shell = Shell(self)
        self._file_system = FileSystem()
        self._all_schedulers = {"FCFS" : FCFSScheduler,
                               "Priority" : NonPreemptivePriorityScheduler,
                               "PreemptivePriority" : PreemptivePriorityScheduler,
                               "RoundRobin": RoundRobin}
        HARDWARE.cpu.enable_stats = True

    @property
    def io_device_controller(self): # Describe el controlador del dispositivo de Entrada/Salida del Kernel.
        return self._io_device_controller

    @property
    def loader(self): # Describe el controlador del Kernel.
        return self._loader

    @property
    def pcb_table(self): # Describe la PCB table del Kernel.
        return self._pcb_table

    @property
    def dispatcher(self): # Describe el Dispatcher del Kernel.
        return self._dispatcher

    @property
    def memory_manager(self): # Describe el Memory Manager del Kernel.
        return self._memory_manager

    @property
    def running_pcb(self): # Describe el PCB del proceso que se encuentra ejecutando en la CPU.
        return self._running_pcb

    @running_pcb.setter
    def running_pcb(self, new_pcb): # Agrega el PCB en ejecución por el PCB dado por parámetro.
        self._running_pcb = new_pcb

    @property
    def scheduler(self): # Describe el Scheduler que tiene el Kernel.
        return self._scheduler

    @property
    def clock_paused(self): # Describe si la simulación que utiliza el Front-End tiene pausado el reloj.
        return self._simulation.clock_paused

    @property
    def console_output(self): # Describe la salida de la consola que utiliza el Front-End.
        return self._console_output

    @console_output.setter
    def console_output(self, value): # Modifica la salida de la consola que utiliza el Front-End por lo dado por parámetro.
        self._console_output = value

    @property
    def system_logs(self): # Describe los logs del sistema que utiliza el Front-End.
        return self._system_logs

    @system_logs.setter
    def system_logs(self, value): # Modifica los logs del sistema utiliza el Front-End por lo dado por parámetro.
        self._system_logs = value

    @property
    def shell(self): # Describe la consola que utiliza el Front-End.
        return self._shell

    @property
    def file_system(self): # Describe el file system del Kernel.
        return self._file_system

    @property
    def gantt_history(self): # Describe el historial del diagrama de gantt que utiliza el Front-End.
        return self._gantt_history

    @property
    def simulation(self): # Describe la referencia del simulador del Front-End.
        return self._simulation

    @property
    def pending_runs(self): # Describe la lista de programas en el Kernel para correr en CPU.
        return self._pending_runs

    @property
    def version(self): # Describe la versión de la práctica que utiliza el Front-End.
        return self._version

    @property
    def idle_count(self): # Describe el contador de ticks en ocio de la CPU que almacena el Kernel. Lo utiliza el Front-End.
        return self._idle_count

    @idle_count.setter
    def idle_count(self, value): # Agrega el valor dado por parámetro al contador de ticks en ocio de la CPU que almacena el Kernel. Lo utiliza el Front-End.
        self._idle_count = value

    def change_scheduler(self, scheduler_type, quantum = None): # Cambia el Scheduler del Kernel en base al tipo del kernel dado por parámetro.
        old_ready_queue = self._scheduler.ready_queue_for_frontend() if self._scheduler else []
        self._scheduler = self._all_schedulers[scheduler_type](self)

        if scheduler_type == "RoundRobin" and quantum is not None:
            HARDWARE.timer.quantum = quantum

        for pcb in old_ready_queue: # Migra la Ready Queue.
            self._scheduler.add(pcb)

        log.logger.info(f"Scheduler changed to: {scheduler_type} (Quantum: {HARDWARE.timer.quantum})")

    def add_gantt_entry(self, entry): # Añade una entrada el historial del diagrama de gantt. Únicamente utilizado por el Front-End.
        self._gantt_history.append(entry)

    def run_batch(self, batch): # Ejecuta el lote dado por parámetro.
        log.logger.info("\n Executing batch: {name}".format(name = batch.name))
        for item in batch.programs:
            target_tick = HARDWARE.clock.currentTick + item['tick']
            self.pending_runs.append({'target_tick': target_tick, 'program': item['program'], 'priority': item['priority']})

    def run(self, path, priority): # Ejecuta el programa dado por parámetro, lanzando la interrupción de '#NEW'.
        log.logger.info("\n Executing program: {name}".format(name = self.file_system.read(path).name))
        log.logger.info(HARDWARE)
        parameters = {'path': path, 'priority': priority}
        new_irq = IRQ(NEW_INTERRUPTION_TYPE, parameters)
        HARDWARE.interruptVector.handle(new_irq)

    def timeout(self): # Delega en el Scheduler el comportamiento del Kernel en caso de la excepción '#TIMEOUT'.
        self._scheduler.timeout()

    def add_to_running_if_idle(self, pcb): # Trata de correr el PCB dado por parámetro si es que la CPU está ociosa o si el Scheduler puede expropiar.
        if HARDWARE.cpu.pc == -1:
            self.context_switch(pcb)
        else:
            self.add_if_can_expropiate(pcb)

    def add_if_can_expropiate(self, pcb_to_add): # Trata de correr el PCB dado por parámetro si el Scheduler puede expropiar el proceso en CPU.
        old_pcb = self.running_pcb

        if self._scheduler.must_expropiate(old_pcb, pcb_to_add): # Si se puede expropiar tiempo de CPU, se expropia.
            self.dispatcher.save(old_pcb)
            old_pcb.state = StatePCB.READY
            self.context_switch(pcb_to_add)
            self._scheduler.add(old_pcb)
        else:                                                    # Si no, entonces se carga el PCB en la Ready Queue.
            pcb_to_add.state = StatePCB.READY
            self._scheduler.add(pcb_to_add)

    def context_switch(self, pcb_to_add): # Realiza el context switch con el PCB dado por parámetro.
        HARDWARE.timer.reset()
        self.dispatcher.load(pcb_to_add)
        pcb_to_add.state = StatePCB.RUNNING
        self._running_pcb = pcb_to_add

    def try_load_next_pcb(self): # Trata de cargar el próximo PCB en la Ready Queue si es que hay uno en la misma.
        old_pcb = self.running_pcb
        self.dispatcher.save(old_pcb)

        if not self.scheduler.is_empty_ready_queue():
            next_pcb = self.scheduler.get_next()
            self.context_switch(next_pcb)
        else:
            self._running_pcb = None

    def __repr__(self):
        return "Kernel "