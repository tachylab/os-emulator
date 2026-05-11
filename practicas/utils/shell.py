import logging

class ConsoleHandler(logging.Handler):
    def __init__(self, kernel):
        super().__init__()
        self.kernel = kernel
        self.output_list = kernel._console_output

    def emit(self, record):
        msg = self.format(record)
        
        # Filter out hardware noise when the system is fully idle
        is_noise = "tick:" in msg or "cpu - NOOP" in msg or "#STAT irq" in msg
        if is_noise:
            has_cpu = self.kernel.running_pcb is not None
            has_ready = len(self.kernel.scheduler.ready_queue_for_frontend()) > 0
            has_waiting = (len(self.kernel.ioDeviceController._waiting_queue) > 0 or 
                           self.kernel.ioDeviceController._currentPCB is not None)
            
            if not (has_cpu or has_ready or has_waiting):
                return # Silence the console if nothing is happening
        
        self.output_list.append(msg)
        if len(self.output_list) > 100:
            self.output_list.pop(0)

class Shell:
    def __init__(self, kernel):
        self.kernel = kernel
        self._programs = {}
        self._batches = {}
        self.kernel._console_output = []
        
        handler = ConsoleHandler(self.kernel)
        handler.setFormatter(logging.Formatter('%(message)s'))
        logging.getLogger().addHandler(handler)

    def register_program(self, program):
        self._programs[program.name] = program

    def register_batch(self, batch):
        self._batches[batch.name] = batch

    def execute(self, command_str):
        from hardware import log
        log.logger.info(f"grupo01@os:~$ {command_str}")
        parts = command_str.split()
        if not parts:
            return
        
        cmd = parts[0].lower()
        args = parts[1:]

        if cmd == "help":
            log.logger.info("Available commands: help, run <name> <priority>, ps, ls, kill <pid>, clear, reset, pause, resume, step, scheduler <FCFS|Priority|PreemptivePriority>")
        elif cmd == "ls":
            log.logger.info("Available programs: " + ", ".join(self._programs.keys()) + " | Batches: " + ", ".join(self._batches.keys()))
        elif cmd == "ps":
            log.logger.info("PID | State | PC")
            for pid, pcb in self.kernel.pcb_table._pcbs.items():
                log.logger.info(f"{pid} | {pcb.state.name} | {pcb.pc}")
        elif cmd == "scheduler":
            if len(args) < 1:
                log.logger.error("Usage: scheduler <FCFS|Priority|PreemptivePriority>")
                return
            sched_type = args[0]
            self.kernel.change_scheduler(sched_type)
        elif cmd == "clear":
            self.kernel._console_output.clear()
        elif cmd == "reset":
            self.kernel.loader._next_dir_to_load = 0
            self.kernel.loader._memory_map.clear()
            self.kernel.pcb_table._pcbs.clear()
            self.kernel.pcb_table._new_pid = 0
            self.kernel._gantt_history.clear()
            log.logger.info("System Reset: Memory and PCB table cleared.")
        elif cmd == "run":
            if len(args) < 1:
                log.logger.error("Usage: run <program_or_batch_name> [priority]")
                return
            name = args[0]
            if name in self._batches:
                self.kernel.run_batch(self._batches[name])
            elif name in self._programs:
                priority = int(args[1]) if len(args) > 1 else 1
                self.kernel.run(self._programs[name], priority)
            else:
                log.logger.error(f"Program or Batch not found: {name}")
        elif cmd == "kill":
            if len(args) < 1:
                log.logger.error("Usage: kill <pid>")
                return
            pid = int(args[0])
            try:
                pcb = self.kernel.pcb_table.get(pid)
                if pcb == self.kernel.running_pcb:
                    from hardware import HARDWARE, IRQ, KILL_INTERRUPTION_TYPE
                    killIRQ = IRQ(KILL_INTERRUPTION_TYPE)
                    HARDWARE.interruptVector.handle(killIRQ)
                else:
                    from so import StatePCB
                    pcb.state = StatePCB.TERMINATED
                    log.logger.info(f"Process {pid} terminated.")
            except:
                log.logger.error(f"Process {pid} not found")
        elif cmd == "pause":
            self.kernel.simulation.pause()
            log.logger.info("Simulation Paused.")
        elif cmd == "resume":
            self.kernel.simulation.unpause()
            log.logger.info("Simulation Resumed.")
        elif cmd == "step":
            if self.kernel.simulation.clock_paused:
                self.kernel.simulation.step()
            else:
                log.logger.error("System must be paused to step.")
