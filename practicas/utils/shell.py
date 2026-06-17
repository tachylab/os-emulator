import logging
from tabulate import tabulate
from hardware import (
    HARDWARE, IRQ, KILL_INTERRUPTION_TYPE, 
    INSTRUCTION_CPU, INSTRUCTION_IO
)

class ConsoleHandler(logging.Handler):
    def __init__(self, kernel):
        super().__init__()
        self.kernel = kernel
        self.output_list = kernel.system_logs

    def emit(self, record):
        msg = self.format(record)
        
        # Filter out hardware noise when the system is fully idle
        is_noise = "tick:" in msg or "cpu - NOOP" in msg or "#STAT irq" in msg
        if is_noise:
            has_cpu = self.kernel.running_pcb is not None
            has_ready = len(self.kernel.scheduler.ready_queue_for_frontend()) > 0
            has_waiting = (len(self.kernel.io_device_controller.waiting_queue) > 0 or
                           self.kernel.io_device_controller.current_pcb is not None)
            
            if not (has_cpu or has_ready or has_waiting):
                return # Silence the console if nothing is happening
        
        self.output_list.append(msg)
        if len(self.output_list) > 100:
            self.output_list.pop(0)

class Shell:
    def __init__(self, kernel):
        self.kernel = kernel
        self.kernel.console_output = []
        self.kernel.system_logs = []
        self._programs = {}
        self._batches = {}
        self._input_mode = False
        self._input_buffer = []
        self._current_file = None
        
        self._commands = {
            "help": self._handle_help,
            "ls": self._handle_ls,
            "dir": self._handle_ls,
            "ps": self._handle_ps,
            "mem": self._handle_mem,
            "free": self._handle_free,
            "pt": self._handle_pagetable,
            "pagetable": self._handle_pagetable,
            "mmu": self._handle_mmu,
            "scheduler": self._handle_scheduler,
            "clear": self._handle_clear,
            "cls": self._handle_clear,
            "ver": self._handle_ver,
            "time": self._handle_time,
            "date": self._handle_time,
            "reset": self._handle_reset,
            "run": self._handle_run,
            "kill": self._handle_kill,
            "pause": self._handle_pause,
            "resume": self._handle_resume,
            "write": self._handle_write,
            "cat": self._handle_cat,
            "type": self._handle_cat,
            "del": self._handle_del,
            "erase": self._handle_del,
            "ren": self._handle_rename,
            "rename": self._handle_rename,
            "step": self._handle_step
        }

        handler = ConsoleHandler(self.kernel)
        handler.setFormatter(logging.Formatter('%(message)s'))
        logging.getLogger().addHandler(handler)

    @property
    def _use_filesystem(self):
        return getattr(self.kernel, 'version', 3) >= 4

    def register_program(self, program):
        if self._use_filesystem:
            self.kernel.file_system.write(program.name, program)
        else:
            self._programs[program.name] = program

    def register_batch(self, batch):
        self._batches[batch.name] = batch

    def _print(self, msg):
        self.kernel.console_output.append(msg)
        if len(self.kernel.console_output) > 100:
            self.kernel.console_output.pop(0)

    def execute(self, command_str):
        if self._input_mode:
            if command_str.strip().upper() == "END":
                self._input_mode = False
                self._finish_writing()
                return
            self._input_buffer.append(command_str)
            self._print(f"  {len(self._input_buffer)}: {command_str}")
            return

        self._print(f"G01-DOS:\\> {command_str}")
        parts = command_str.split()
        if not parts:
            return
        
        cmd = parts[0].lower()
        args = parts[1:]

        handler = self._commands.get(cmd)
        if handler:
            handler(args)
        else:
            self._print(f"Bad command or file name: {cmd}")

    def _handle_help(self, args):
        self._print("\n" + "="*40)
        self._print("       G01-DOS HELP SYSTEM")
        self._print("="*40)
        self._print("\n[ Process Management ]")
        self._print("  RUN <name> [pri] : Execute a program/batch")
        self._print("  PS               : List active processes")
        self._print("  KILL <pid>       : Terminate a process")
        self._print("  SCHEDULER <type> : Change scheduler (FCFS, Priority, etc)")     
        self._print("  DIR / LS         : List registered programs")
        self._print("  WRITE <name>     : Create a program on the fly")
        self._print("  TYPE <name>      : Show program instructions")
        self._print("  DEL <name>       : Delete a program")
        self._print("  REN <old> <new>  : Rename a program")
        self._print("  PAUSE / RESUME   : Toggle simulation")
        self._print("  STEP             : Execute one tick (if paused)")
        self._print("  CLS / CLEAR      : Clear console output")
        self._print("  VER              : Show OS version")
        self._print("  TIME             : Show current system tick")
        self._print("  RESET            : Wipe memory and PCB table")
        self._print("  MEM              : Show physical memory dump")
        self._print("  FREE             : Show free frames and cells")
        self._print("  PT <pid>         : Show page table mapping for a process")
        self._print("  MMU              : Show current MMU TLB translation entries")
        self._print("\n" + "="*40 + "\n")

    def _handle_ls(self, args):
        if self._use_filesystem:
            programs_list = ", ".join(self.kernel.file_system._programs.keys())
        else:
            programs_list = ", ".join(self._programs.keys())
        batches_list = ", ".join(self._batches.keys())
        self._print(f"Available programs: {programs_list} | Batches: {batches_list}")

    def _handle_ps(self, args):
        self._print("PID | State | PC")
        for pid, pcb in self.kernel.pcb_table.pcbs.items():
            self._print(f"{pid} | {pcb.state.name} | {pcb.pc}")

    def _handle_mem(self, args):
        try:
            memory_size = HARDWARE.memory.size
            memory_map = self.kernel.loader.memory_map
            cells = HARDWARE.memory._cells
            
            table_data = []
            for addr in range(memory_size):
                content = cells[addr] if cells[addr] else "-"
                owner = f"PID {memory_map[addr]}" if addr in memory_map else "FREE"
                table_data.append([addr, content, owner])
            
            self._print("\nPhysical Memory:")
            self._print(tabulate(table_data, headers=["Addr", "Content", "Owner"], tablefmt="psql"))
        except Exception as e:
            self._print(f"Error displaying memory: {str(e)}")

    def _handle_scheduler(self, args):
        if len(args) < 1:
            self._print("Usage: scheduler <FCFS|Priority|PreemptivePriority>")
            return
        sched_type = args[0]
        self.kernel.change_scheduler(sched_type)
        self._print(f"Scheduler changed to: {sched_type}")

    def _handle_clear(self, args):
        self.kernel.console_output.clear()

    def _handle_ver(self, args):
        self._print(r"  ____  ___  _       ____   ___  ____  ")
        self._print(r" / ___|/ _ \/ |     |  _ \ / _ \/ ___| ")
        self._print(r"| |  _| | | | |_____| | | | | | \___ \ ")
        self._print(r"| |_| | |_| | |_____| |_| | |_| |___) |")
        self._print(r" \____|\___/|_|     |____/ \___/|____/ ")
        self._print(f"\nG01-DOS [Version 01.0{self.kernel.version}]")
        self._print("(c) 2026 Grupo 01 - UNQ.")

    def _handle_time(self, args):
        self._print(f"Current System Tick: {HARDWARE.clock.currentTick}")

    def _handle_reset(self, args):
        self.kernel.loader.next_dir_to_load = 0
        self.kernel.loader.memory_map.clear()
        self.kernel.pcb_table.pcbs.clear()
        self.kernel.pcb_table.new_pid = 0
        self.kernel.gantt_history.clear()
        self._print("System Reset: Memory and PCB table cleared.")

    def _handle_run(self, args):
        if len(args) < 1:
            self._print("Usage: run <program_or_batch_name> [priority]")
            return
        name = args[0]
        if name in self._batches:
            self.kernel.run_batch(self._batches[name])
            self._print(f"Batch '{name}' started.")
        elif self._use_filesystem:
            if self.kernel.file_system.contains_program(name):
                priority = int(args[1]) if len(args) > 1 else 1
                self.kernel.run(name, priority)
            else:
                self._print(f"Program or Batch not found: {name}")
        else:
            if name in self._programs:
                priority = int(args[1]) if len(args) > 1 else 1
                program = self._programs[name]
                if self.kernel.loader.can_load_program(program):
                    self._print(f"Program '{name}' started with priority {priority}.")
                    self.kernel.run(program, priority)
                else:
                    self._print(f"Cannot load program {program.name}: Memory Full!")
            else:
                self._print(f"Program or Batch not found: {name}")

    def _handle_kill(self, args):
        if len(args) < 1:
            self._print("Usage: kill <pid>")
            return
        pid = int(args[0])
        try:
            pcb = self.kernel.pcb_table.get(pid)
            if pcb == self.kernel.running_pcb:
                killIRQ = IRQ(KILL_INTERRUPTION_TYPE)
                HARDWARE.interruptVector.handle(killIRQ)
            else:
                from so import StatePCB
                pcb.state = StatePCB.TERMINATED
                self._print(f"Process {pid} terminated.")
        except:
            self._print(f"Process {pid} not found")

    def _handle_pause(self, args):
        self.kernel.simulation.pause()
        self._print("Simulation Paused.")

    def _handle_resume(self, args):
        self.kernel.simulation.unpause()
        self._print("Simulation Resumed.")

    def _handle_write(self, args):
        if len(args) < 1:
            self._print("Usage: write <filename>")
            return
        
        filename = args[0]
        if self._use_filesystem:
            exists = self.kernel.file_system.contains_program(filename)
        else:
            exists = filename in self._programs
            
        if not filename.endswith(".exe") and not exists:
            filename += ".exe"

        self._current_file = filename
        self._input_mode = True
        self._input_buffer = []
        self._print(f"Creating {self._current_file}. Type instructions (CPU n, IO) and finish with 'END'.")

    def _handle_cat(self, args):
        if len(args) < 1:
            self._print("Usage: cat <filename>")
            return
        
        filename = args[0]
        if self._use_filesystem:
            exists = self.kernel.file_system.contains_program(filename)
        else:
            exists = filename in self._programs
            
        if not filename.endswith(".exe") and not exists:
            filename += ".exe"
        
        if self._use_filesystem:
            if self.kernel.file_system.contains_program(filename):
                prog = self.kernel.file_system.read(filename)
                self._print(f"Reading {filename}...")
                for idx, instr in enumerate(prog.instructions):
                    self._print(f"  {idx}: {instr}")
            else:
                self._print(f"File not found: {filename}")
        else:
            if filename in self._programs:
                prog = self._programs[filename]
                self._print(f"Reading {filename}...")
                for idx, instr in enumerate(prog.instructions):
                    self._print(f"  {idx}: {instr}")
            else:
                self._print(f"File not found: {filename}")

    def _handle_del(self, args):
        if len(args) < 1:
            self._print("Usage: del <filename>")
            return
        filename = args[0]
        if self._use_filesystem:
            exists = self.kernel.file_system.contains_program(filename)
        else:
            exists = filename in self._programs
            
        if not filename.endswith(".exe") and not exists:
            filename += ".exe"
            
        if self._use_filesystem:
            if self.kernel.file_system.contains_program(filename):
                self.kernel.file_system._programs.pop(filename)
                self._print(f"Deleted {filename}.")
            else:
                self._print(f"File not found: {filename}")
        else:
            if filename in self._programs:
                self._programs.pop(filename)
                self._print(f"Deleted {filename}.")
            else:
                self._print(f"File not found: {filename}")

    def _handle_rename(self, args):
        if len(args) < 2:
            self._print("Usage: ren <oldname> <newname>")
            return
        old, new = args[0], args[1]
        
        if self._use_filesystem:
            exists = self.kernel.file_system.contains_program(old)
        else:
            exists = old in self._programs
            
        if not old.endswith(".exe") and not exists: old += ".exe"
        if not new.endswith(".exe"): new += ".exe"
        
        if self._use_filesystem:
            if self.kernel.file_system.contains_program(old):
                prog = self.kernel.file_system._programs.pop(old)
                prog.name = new
                self.kernel.file_system.write(new, prog)
                self._print(f"Renamed {old} to {new}.")
            else:
                self._print(f"File not found: {old}")
        else:
            if old in self._programs:
                prog = self._programs.pop(old)
                prog.name = new
                self._programs[new] = prog
                self._print(f"Renamed {old} to {new}.")
            else:
                self._print(f"File not found: {old}")

    def _handle_free(self, args):
        try:
            if self.kernel.version < 4:
                self._print("Command 'free' only available in version 4+.")
                return
            
            free_frames = self.kernel.memory_manager._free_frames
            frame_size = HARDWARE.mmu.frameSize
            total_free_cells = len(free_frames) * frame_size
            
            self._print("\n--- Memory Status (Paging) ---")
            self._print(f"Frame Size : {frame_size} cells")
            self._print(f"Free Frames: {len(free_frames)} ({free_frames})")
            self._print(f"Free Memory: {total_free_cells} cells / {HARDWARE.memory.size} cells")
            self._print("------------------------------\n")
        except Exception as e:
            self._print(f"Error checking free memory: {str(e)}")

    def _handle_pagetable(self, args):
        if len(args) < 1:
            self._print("Usage: pt <pid> or pagetable <pid>")
            return
        
        if self.kernel.version < 4:
            self._print("Command 'pt' only available in version 4+.")
            return
            
        pid_str = args[0]
        if not pid_str.isdigit():
            self._print("Error: PID must be a number.")
            return
        
        pid = int(pid_str)
        try:
            pcb = self.kernel.pcb_table.get(pid)
            page_table = getattr(pcb, 'page_table', None)
            if page_table is None:
                self._print(f"Error: PCB for PID {pid} has no page table.")
                return
                
            frame_size = HARDWARE.mmu.frameSize
            table_data = []
            for page_id, frame_id in page_table.items():
                physical_base = frame_id * frame_size
                table_data.append([page_id, frame_id, physical_base])
            
            self._print(f"\nPage Table for PID {pid}:")
            self._print(tabulate(table_data, headers=["Page ID", "Frame ID", "Physical Base"], tablefmt="psql"))
        except KeyError:
            self._print(f"Error: Process with PID {pid} not found.")
        except Exception as e:
            self._print(f"Error showing page table: {str(e)}")

    def _handle_mmu(self, args):
        if self.kernel.version < 4:
            self._print("Command 'mmu' only available in version 4+ (Paging).")
            return
            
        try:
            frame_size = HARDWARE.mmu.frameSize
            tlb = getattr(HARDWARE.mmu, '_tlb', {})
            
            self._print("\n--- MMU Configuration ---")
            self._print(f"Frame Size: {frame_size} cells")
            self._print(f"TLB Entries (Page -> Frame):")
            if tlb:
                tlb_data = [[page, frame] for page, frame in tlb.items()]
                self._print(tabulate(tlb_data, headers=["Page ID", "Frame ID"], tablefmt="psql"))
            else:
                self._print("  TLB is empty (no running process).")
            self._print("-------------------------\n")
        except Exception as e:
            self._print(f"Error displaying MMU info: {str(e)}")

    def _handle_step(self, args):
        if self.kernel.simulation.clock_paused:
            self.kernel.simulation.step()
        else:
            self._print("Error: System must be paused to step.")

    def _finish_writing(self):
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
