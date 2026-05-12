import logging

class ConsoleHandler(logging.Handler):
    def __init__(self, kernel):
        super().__init__()
        self.kernel = kernel
        self.output_list = kernel._system_logs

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
        self.kernel._system_logs = []
        self._input_mode = False
        self._input_buffer = []
        self._current_file = None
        
        handler = ConsoleHandler(self.kernel)
        handler.setFormatter(logging.Formatter('%(message)s'))
        logging.getLogger().addHandler(handler)

    def register_program(self, program):
        self._programs[program.name] = program

    def register_batch(self, batch):
        self._batches[batch.name] = batch

    def _print(self, msg):
        self.kernel._console_output.append(msg)
        if len(self.kernel._console_output) > 100:
            self.kernel._console_output.pop(0)

    def execute(self, command_str):
        if self._input_mode:
            if command_str.strip().upper() == "END":
                self._input_mode = False
                self._finish_writing()
                return
            self._input_buffer.append(command_str)
            self._print(f"  {len(self._input_buffer)}: {command_str}")
            return

        self._print(f"grupo01@os:~$ {command_str}")
        parts = command_str.split()
        if not parts:
            return
        
        cmd = parts[0].lower()
        args = parts[1:]

        if cmd == "help":
            self._print("Available commands: help, run <name> <priority>, ps, ls, kill <pid>, mem, clear, reset, pause, resume, step, scheduler <FCFS|Priority|PreemptivePriority>, write <name>")
        elif cmd == "ls":
            self._print("Available programs: " + ", ".join(self._programs.keys()) + " | Batches: " + ", ".join(self._batches.keys()))
        elif cmd == "ps":
            self._print("PID | State | PC")
            for pid, pcb in self.kernel.pcb_table._pcbs.items():
                self._print(f"{pid} | {pcb.state.name} | {pcb.pc}")
        elif cmd == "mem":
            try:
                from hardware import HARDWARE
                memory_size = HARDWARE.memory.size
                memory_map = self.kernel.loader._memory_map
                
                blocks = []
                if memory_size > 0:
                    current_start = 0
                    current_owner = memory_map.get(0, None)
                    for addr in range(1, memory_size):
                        owner = memory_map.get(addr, None)
                        if owner != current_owner:
                            blocks.append({'start': current_start, 'end': addr, 'owner': current_owner, 'size': addr - current_start})
                            current_start = addr
                            current_owner = owner
                    blocks.append({'start': current_start, 'end': memory_size, 'owner': current_owner, 'size': memory_size - current_start})

                width = 26
                self._print(f"\n{'Addr':<6} Physical Memory Map")
                self._print(f"{0:<6} ┌{'─' * width}┐")
                for i, b in enumerate(blocks):
                    owner_label = f"PID {b['owner']}" if b['owner'] is not None else f"FREE ({b['size']})"
                    content = owner_label.center(width)
                    self._print(f"{'':<6} │{content}│")
                    if i < len(blocks) - 1:
                        self._print(f"{b['end']:<6} ├{'─' * width}┤")
                    else:
                        self._print(f"{b['end']:<6} └{'─' * width}┘")
            except Exception as e:
                self._print(f"Error displaying memory: {str(e)}")
        elif cmd == "scheduler":
            if len(args) < 1:
                self._print("Usage: scheduler <FCFS|Priority|PreemptivePriority>")
                return
            sched_type = args[0]
            self.kernel.change_scheduler(sched_type)
            self._print(f"Scheduler changed to: {sched_type}")
        elif cmd == "clear":
            self.kernel._console_output.clear()
        elif cmd == "reset":
            self.kernel.loader._next_dir_to_load = 0
            self.kernel.loader._memory_map.clear()
            self.kernel.pcb_table._pcbs.clear()
            self.kernel.pcb_table._new_pid = 0
            self.kernel._gantt_history.clear()
            self._print("System Reset: Memory and PCB table cleared.")
        elif cmd == "run":
            if len(args) < 1:
                self._print("Usage: run <program_or_batch_name> [priority]")
                return
            name = args[0]
            if name in self._batches:
                self.kernel.run_batch(self._batches[name])
                self._print(f"Batch '{name}' started.")
            elif name in self._programs:
                priority = int(args[1]) if len(args) > 1 else 1
                self.kernel.run(self._programs[name], priority)
                self._print(f"Program '{name}' started with priority {priority}.")
            else:
                self._print(f"Program or Batch not found: {name}")
        elif cmd == "kill":
            if len(args) < 1:
                self._print("Usage: kill <pid>")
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
                    self._print(f"Process {pid} terminated.")
            except:
                self._print(f"Process {pid} not found")
        elif cmd == "pause":
            self.kernel.simulation.pause()
            self._print("Simulation Paused.")
        elif cmd == "resume":
            self.kernel.simulation.unpause()
            self._print("Simulation Resumed.")
        elif cmd == "write" or cmd == "cat":
            if len(args) < 1:
                self._print("Usage: write <filename>")
                return
            
            filename = args[0]
            if not filename.endswith(".exe"):
                filename += ".exe"
            
            if cmd == "cat" and filename in self._programs:
                prog = self._programs[filename]
                self._print(f"Content of {filename}:")
                for idx, instr in enumerate(prog.instructions):
                    self._print(f"  {idx}: {instr}")
                return

            self._current_file = filename
            self._input_mode = True
            self._input_buffer = []
            self._print(f"Creating {self._current_file}. Type instructions (CPU n, IO) and finish with 'END'.")
        elif cmd == "step":
            if self.kernel.simulation.clock_paused:
                self.kernel.simulation.step()
            else:
                self._print("Error: System must be paused to step.")

    def _finish_writing(self):
        from hardware import INSTRUCTION_CPU, INSTRUCTION_IO
        from so import Program
        
        instructions = []
        for line in self._input_buffer:
            parts = line.split()
            if not parts: continue
            instr = parts[0].upper()
            if instr == "CPU":
                count = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
                instructions.extend([INSTRUCTION_CPU] * count)
            elif instr == "IO":
                instructions.append(INSTRUCTION_IO)
            else:
                self._print(f"Warning: Ignoring unknown instruction '{instr}'")
        
        if not instructions:
            self._print("Error: Program has no instructions. Aborting.")
            return

        new_prog = Program(self._current_file, instructions)
        self.register_program(new_prog)
        self._print(f"Program '{self._current_file}' registered with {len(instructions)} instructions.")
        self._current_file = None
        self._input_buffer = []
