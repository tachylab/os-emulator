from hardware import *
from so import *
import log
import sys
sys.path.append('../utils')
import gui_server


##
##  MAIN 
##
if __name__ == '__main__':
    log.setupLogger()
    log.logger.info('Starting emulator')

    ## setup our hardware and set memory size to 25 "cells"
    HARDWARE.setup(25)

    ## Switch on computer
    HARDWARE.switchOn()

    ## new create the Operative System Kernel
    # "booteamos" el sistema operativo
    kernel = Kernel()

    # Start the GUI server
    gui_server.run_in_background(kernel)

    # Ahora vamos a intentar ejecutar 3 programas a la vez
    ##################
    prg1 = Program("prg1.exe", [ASM.CPU(2), ASM.IO(), ASM.CPU(3), ASM.IO(), ASM.CPU(2)])
    prg2 = Program("prg2.exe", [ASM.CPU(7)])
    prg3 = Program("prg3.exe", [ASM.CPU(4), ASM.IO(), ASM.CPU(1)])

    # Register programs for console use

    kernel.shell.register_program(prg1) # Renombrar a disk.write()
    kernel.shell.register_program(prg2)
    kernel.shell.register_program(prg3)

    # execute all programs "concurrently"
    # kernel.run(prg1, 3)
    # kernel.run(prg2, 2)
    # kernel.run(prg3, 1)

    batch1 = Batch("practica3")
    batch1.add_program(prg1, 0, 1)
    batch1.add_program(prg2, 0, 2)
    batch1.add_program(prg3, 0, 3)
    kernel.shell.register_batch(batch1)




