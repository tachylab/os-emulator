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

    # setup our hardware and set memory size to 25 "cells"
    HARDWARE.setup(25)

    # Switch on computer
    # HARDWARE.switchOn()

    # "booteamos" el sistema operativo
    kernel = Kernel()

    gui_server.run_in_background(kernel)

    # Ahora vamos a intentar ejecutar 3 programas a la vez
    prg1 = Program("prg1.exe", [ASM.CPU(2), ASM.IO(), ASM.CPU(3), ASM.IO(), ASM.CPU(2)])
    prg2 = Program("prg2.exe", [ASM.CPU(4), ASM.IO(), ASM.CPU(1)])
    prg3 = Program("prg3.exe", [ASM.CPU(3)])

    # Ejecutamos los programas "concurrentemente"
    kernel.run(prg1)
    kernel.run(prg2)
    kernel.run(prg3)

    ## start
    HARDWARE.switchOn()
