#!/usr/bin/env python

from hardware import *
import log
from enum import Enum, auto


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
        HARDWARE.cpu.pc = -1


class PCB():

    def __init__(self, pid, base_dir, pc, state):
        self._pid = pid
        self._base_dir = base_dir
        self._pc = pc
        self._state = state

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

    def load(self, program): # Loads the program in main memory
        base_dir = self._next_dir_to_load
        prog_size = len(program.instructions)

        for index in range(0, prog_size):
            instruction = program.instructions[index]
            HARDWARE.memory.write(self._next_dir_to_load, instruction)
            self._next_dir_to_load += 1

        return base_dir

    def can_load_program(self, program):
        return True # Programs can always load, no memory restrictions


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

        self.kernel.dispatcher.save(running_pcb)
        running_pcb.state = StatePCB.TERMINATED
        # Aca se debería quitar el proceso de la PCB Table pero en este trabajo no se hace por los tests.

        if not self.kernel.is_empty_ready_queue():
            next_pcb = self.kernel.ready_queue_pop()
            self.kernel.dispatcher.load(next_pcb)
            next_pcb.state = StatePCB.RUNNING
            self.kernel.running_pcb = next_pcb
        else:
            self.kernel.running_pcb = None
            HARDWARE.cpu.pc = -1

        self.kernel.check_end()


class IoInInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        operation = irq.parameters
        running_pcb = self.kernel.running_pcb

        self.kernel.dispatcher.save(running_pcb)
        self.kernel.ioDeviceController.runOperation(running_pcb, operation)
        running_pcb.state = StatePCB.WAITING

        if not self.kernel.is_empty_ready_queue():
            next_pcb = self.kernel.ready_queue_pop()
            self.kernel.dispatcher.load(next_pcb)
            next_pcb.state = StatePCB.RUNNING
            self.kernel.running_pcb = next_pcb
        else:
            self.kernel.running_pcb = None
            HARDWARE.cpu.pc = -1

        log.logger.info(self.kernel.ioDeviceController)


class IoOutInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        pcb_waiting = self.kernel.ioDeviceController.getFinishedPCB()

        if HARDWARE.cpu.pc == -1:  # If CPU is idle
            self.kernel.dispatcher.load(pcb_waiting)
            pcb_waiting.state = StatePCB.RUNNING
            self.kernel.running_pcb = pcb_waiting
        else:
            pcb_waiting.state = StatePCB.READY
            self.kernel.append_ready_queue(pcb_waiting)

        self.kernel.check_end()
        log.logger.info(self.kernel.ioDeviceController)


class NewInterruptionHandler(AbstractInterruptionHandler):

    def execute(self, irq):
        loader = self.kernel.loader
        program = irq.parameters

        if loader.can_load_program(program):
            pcb_table = self.kernel.pcb_table
            base_dir = loader.load(program)

            pcb = PCB(pcb_table.getNewPID(), base_dir, 0, StatePCB.NEW)
            pcb_table.add(pcb)

            if HARDWARE.cpu.pc == -1: # If CPU is idle
                self.kernel.dispatcher.load(pcb)
                pcb.state = StatePCB.RUNNING
                self.kernel.running_pcb = pcb
            else:
                pcb.state = StatePCB.READY
                self.kernel.append_ready_queue(pcb)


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

        # Controls the Hardware's I/O Device
        self._ioDeviceController = IoDeviceController(HARDWARE.ioDevice)
        self._loader = Loader()
        self._pcb_table = PCBTable()
        self._dispatcher = Dispatcher()
        self._ready_queue = []
        self._running_pcb = None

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

    def append_ready_queue(self, pcb):
        self._ready_queue.append(pcb)

    def is_empty_ready_queue(self):
        return len(self._ready_queue) == 0

    def ready_queue_pop(self):
        return self._ready_queue.pop(0)

    def run(self, program): # Emulates a "system call" for programs execution
        log.logger.info("\n Executing program: {name}".format(name=program.name))
        log.logger.info(HARDWARE)
        newIRQ = IRQ(NEW_INTERRUPTION_TYPE, program)
        HARDWARE.interruptVector.handle(newIRQ)

    def check_end(self):
        if self.is_empty_ready_queue() and self.running_pcb is None and self.ioDeviceController.device_is_idle():
            HARDWARE.switchOff()

    def __repr__(self):
        return "Kernel "