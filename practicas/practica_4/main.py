from hardware import *
from so import *
import log
import sys
sys.path.append('../utils')
import gui_server


if __name__ == '__main__':
    log.setupLogger()
    log.logger.info('Starting G01-DOS')

    # Setup our hardware and set memory size to 25 "cells"
    HARDWARE.setup(32)
    HARDWARE.mmu.frameSize = 4

    # Switch on computer
    HARDWARE.switchOn()

    # new create the Operative System Kernel
    # "booteamos" el sistema operativo
    kernel = Kernel()

    # Start the GUI server
    gui_server.run_in_background(kernel)

    # Ahora vamos a intentar ejecutar 3 programas a la vez

    prg1 = Program("prg1.exe", [ASM.CPU(2), ASM.IO(), ASM.CPU(3), ASM.IO(), ASM.CPU(2)])
    prg2 = Program("prg2.exe", [ASM.CPU(7)])
    prg3 = Program("prg3.exe", [ASM.CPU(4), ASM.IO(), ASM.CPU(1)])

    # Register programs for console use

    kernel.file_system.write("c:/prg1.exe", prg1) # Renombrar a disk.write()?
    kernel.file_system.write("c:/prg2.exe", prg2)
    kernel.file_system.write("c:/prg3.exe", prg3)

    batch1 = Batch("c:/practica3.bat", kernel)
    batch1.add_program("c:/prg1.exe", 0, 1)
    batch1.add_program("c:/prg2.exe", 0, 2)
    batch1.add_program("c:/prg3.exe", 0, 3)
    kernel.shell.register_batch(batch1)