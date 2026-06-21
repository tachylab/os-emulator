import http.server
import socketserver
import json
import threading
import os
import webbrowser
from hardware import HARDWARE
from typing import Any

# Referencia global al kernel
_kernel: Any = None

def serialize_pcb(pcb):
    if not pcb:
        return None
    pid = getattr(pcb, 'pid', -1)
    base_dir = getattr(pcb, 'base_dir', 0)
    pc = getattr(pcb, 'pc', 0)
    state = getattr(pcb, 'state', None)
    state_str = state.name if state and hasattr(state, 'name') else str(state)
    
    page_table_raw = getattr(pcb, 'page_table', None)
    page_table = {}
    if page_table_raw:
        for page_id, entry in page_table_raw.items():
            if isinstance(entry, dict):
                page_table[str(page_id)] = {
                    "frame_id": entry.get('Frame ID'),
                    "valid": entry.get('Valid Invalid Bit'),
                    "last_ref": entry.get('Last Reference'),
                    "ref_bit": entry.get('Reference Bit'),
                    "ref_counter": entry.get('Reference Counter'),
                    "dirty": entry.get('Dirty Bit')
                }
            else:
                page_table[str(page_id)] = {
                    "frame_id": entry,
                    "valid": entry is not None,
                    "last_ref": None,
                    "ref_bit": False,
                    "ref_counter": 0,
                    "dirty": False
                }
            
    return {
        "pid": pid,
        "base_dir": base_dir,
        "pc": pc,
        "state": state_str,
        "page_table": page_table
    }

class BaseKernelAdapter:
    def __init__(self, kernel):
        self.kernel = kernel

    def get_version(self) -> int:
        return 1

    def get_hardware_info(self) -> dict:
        memory_cells = getattr(HARDWARE.memory, '_cells', [])
        cpu_pc = getattr(HARDWARE.cpu, 'pc', -1)
        
        physical_pc = cpu_pc
        device_idle = True
        device_id = "-"
        mmu_base = 0
        quantum = 0
        cpu_pid = -1

        return {
            "cpu_pc": cpu_pc,
            "physical_pc": physical_pc,
            "memory": memory_cells,
            "memory_map": {},
            "mmu_base": mmu_base,
            "device": {
                "id": device_id,
                "idle": device_idle
            },
            "cpu": {
                "pid": cpu_pid
            },
            "tick": getattr(HARDWARE.clock, 'currentTick', 0) if hasattr(HARDWARE.clock, 'currentTick') else 0,
            "quantum": quantum
        }

    def get_kernel_state(self) -> dict:
        return {
            "running_pcb": None,
            "ready_queue": [],
            "waiting_queue": [],
            "pcb_table": [],
            "scheduler_type": "Unknown",
            "clock_paused": False,
            "console_output": [],
            "system_logs": [],
            "version": self.get_version(),
            "input_mode": False,
            "current_file": ""
        }

    def get_gantt_history(self) -> list:
        return []

    def pause_clock(self):
        pass

    def resume_clock(self):
        pass

    def step_clock(self):
        pass

    def execute_command(self, command: str):
        pass

    def change_scheduler(self, scheduler_type: str, quantum: int | None):
        pass


class NullKernelAdapter(BaseKernelAdapter):
    pass


class KernelAdapterV1(BaseKernelAdapter):
    def get_version(self) -> int:
        return 1


class KernelAdapterV2(BaseKernelAdapter):
    def get_version(self) -> int:
        return 2

    def get_hardware_info(self) -> dict:
        memory_cells = getattr(HARDWARE.memory, '_cells', [])
        cpu_pc = getattr(HARDWARE.cpu, 'pc', -1)
        
        physical_pc = cpu_pc
        mmu_base = 0
        if cpu_pc > -1 and hasattr(HARDWARE, 'mmu'):
            mmu_base = getattr(HARDWARE.mmu, 'baseDir', 0)
            physical_pc += mmu_base
        
        device_idle = True
        device_id = "-"
        if hasattr(HARDWARE, 'ioDevice'):
            device_idle = HARDWARE.ioDevice.is_idle
            device_id = HARDWARE.ioDevice.deviceId
            
        tick = getattr(HARDWARE.clock, 'currentTick', 0)
        if not tick and hasattr(HARDWARE.clock, '_currentTick'):
            tick = HARDWARE.clock._currentTick

        cpu_pid = -1
        if self.kernel and getattr(self.kernel, 'running_pcb', None):
            cpu_pid = self.kernel.running_pcb.pid

        quantum = 0
        if hasattr(HARDWARE, 'timer') and hasattr(HARDWARE.timer, 'quantum'):
            quantum = HARDWARE.timer.quantum

        return {
            "cpu_pc": cpu_pc,
            "physical_pc": physical_pc,
            "memory": memory_cells,
            "memory_map": {},
            "mmu_base": mmu_base,
            "device": {
                "id": device_id,
                "idle": device_idle
            },
            "cpu": {
                "pid": cpu_pid
            },
            "tick": tick,
            "quantum": quantum
        }

    def get_kernel_state(self) -> dict:
        running_pcb = serialize_pcb(self.kernel.running_pcb) if getattr(self.kernel, 'running_pcb', None) else None
        
        ready_queue = []
        if hasattr(self.kernel, '_ready_queue'):
            ready_queue = [serialize_pcb(pcb) for pcb in self.kernel._ready_queue]

        waiting_queue = []
        controller = getattr(self.kernel, 'ioDeviceController', None)
        if controller:
            current_pcb = getattr(controller, '_currentPCB', None)
            if current_pcb:
                waiting_queue.append({
                    "pcb": serialize_pcb(current_pcb),
                    "instruction": "IO (In Device)"
                })
            waiting_q = getattr(controller, '_waiting_queue', [])
            for pair in waiting_q:
                waiting_queue.append({
                    "pcb": serialize_pcb(pair['pcb']),
                    "instruction": pair['instruction']
                })

        pcb_table = []
        p_table = getattr(self.kernel, 'pcb_table', None)
        if p_table:
            pcbs = getattr(p_table, '_pcbs', {})
            pcb_table = [serialize_pcb(pcb) for pcb in pcbs.values()]

        return {
            "running_pcb": running_pcb,
            "ready_queue": ready_queue,
            "waiting_queue": waiting_queue,
            "pcb_table": pcb_table,
            "scheduler_type": "Unknown",
            "clock_paused": False,
            "console_output": [],
            "system_logs": [],
            "version": self.get_version(),
            "input_mode": False,
            "current_file": ""
        }


class KernelAdapterV3(KernelAdapterV2):
    def get_version(self) -> int:
        return 3

    def get_hardware_info(self) -> dict:
        info = super().get_hardware_info()
        memory_map = {}
        loader = getattr(self.kernel, 'loader', None)
        if loader:
            memory_map = getattr(loader, 'memory_map', {})
        info["memory_map"] = memory_map
        return info

    def get_kernel_state(self) -> dict:
        running_pcb = serialize_pcb(self.kernel.running_pcb) if getattr(self.kernel, 'running_pcb', None) else None
        
        ready_queue = []
        scheduler = getattr(self.kernel, 'scheduler', None)
        if scheduler:
            if hasattr(scheduler, 'ready_queue_for_frontend'):
                ready_queue = [serialize_pcb(pcb) for pcb in scheduler.ready_queue_for_frontend()]
            elif hasattr(scheduler, 'ready_queue'):
                ready_queue = [serialize_pcb(pcb) for pcb in scheduler.ready_queue]

        waiting_queue = []
        controller = getattr(self.kernel, 'io_device_controller', None)
        if controller:
            current_pcb = getattr(controller, 'current_pcb', None)
            if current_pcb:
                waiting_queue.append({
                    "pcb": serialize_pcb(current_pcb),
                    "instruction": "IO (In Device)"
                })
            waiting_q = getattr(controller, 'waiting_queue', [])
            for pair in waiting_q:
                waiting_queue.append({
                    "pcb": serialize_pcb(pair['pcb']),
                    "instruction": pair['instruction']
                })

        pcb_table = []
        p_table = getattr(self.kernel, 'pcb_table', None)
        if p_table:
            pcbs = getattr(p_table, 'pcbs', {})
            pcb_table = [serialize_pcb(pcb) for pcb in pcbs.values()]

        scheduler_type = "Unknown"
        if scheduler:
            scheduler_type = type(scheduler).__name__

        clock_paused = False
        simulation = getattr(self.kernel, 'simulation', None)
        if simulation:
            clock_paused = getattr(simulation, 'clock_paused', False)

        console_output = getattr(self.kernel, 'console_output', [])
        system_logs = getattr(self.kernel, 'system_logs', [])

        input_mode = False
        current_file = ""
        shell = getattr(self.kernel, 'shell', None)
        if shell:
            input_mode = getattr(shell, '_input_mode', False)
            current_file = getattr(shell, '_current_file', "")

        return {
            "running_pcb": running_pcb,
            "ready_queue": ready_queue,
            "waiting_queue": waiting_queue,
            "pcb_table": pcb_table,
            "scheduler_type": scheduler_type,
            "clock_paused": clock_paused,
            "console_output": console_output,
            "system_logs": system_logs,
            "version": self.get_version(),
            "input_mode": input_mode,
            "current_file": current_file
        }

    def get_gantt_history(self) -> list:
        return getattr(self.kernel, 'gantt_history', [])

    def pause_clock(self):
        simulation = getattr(self.kernel, 'simulation', None)
        if simulation:
            simulation.pause()

    def resume_clock(self):
        simulation = getattr(self.kernel, 'simulation', None)
        if simulation:
            simulation.unpause()

    def step_clock(self):
        simulation = getattr(self.kernel, 'simulation', None)
        if simulation:
            simulation.step()

    def execute_command(self, command: str):
        shell = getattr(self.kernel, 'shell', None)
        if shell:
            shell.execute(command)

    def change_scheduler(self, scheduler_type: str, quantum: int | None):
        if hasattr(self.kernel, 'change_scheduler'):
            self.kernel.change_scheduler(scheduler_type, quantum)


class KernelAdapterV4(KernelAdapterV3):
    def get_version(self) -> int:
        return 4

    def get_hardware_info(self) -> dict:
        info = super().get_hardware_info()
        cpu_pc = info.get("cpu_pc", -1)
        
        if cpu_pc > -1 and hasattr(HARDWARE, 'mmu') and hasattr(HARDWARE.mmu, '_tlb'):
            frame_size = getattr(HARDWARE.mmu, 'frameSize', 4)
            page_id = cpu_pc // frame_size
            offset = cpu_pc % frame_size
            
            frame_id = HARDWARE.mmu._tlb.get(page_id)
            if frame_id is not None:
                mmu_base = frame_id * frame_size
                physical_pc = mmu_base + offset
                info["mmu_base"] = mmu_base
                info["physical_pc"] = physical_pc
            else:
                info["mmu_base"] = 0
                info["physical_pc"] = -1
        else:
            info["mmu_base"] = 0
            info["physical_pc"] = -1
            
        return info


class KernelAdapterV5(KernelAdapterV4):
    def get_version(self) -> int:
        return 5

    def get_hardware_info(self) -> dict:
        info = super().get_hardware_info()
        cpu_pc = info.get("cpu_pc", -1)
        
        if cpu_pc > -1 and hasattr(HARDWARE, 'mmu') and hasattr(HARDWARE.mmu, '_tlb'):
            frame_size = getattr(HARDWARE.mmu, 'frameSize', 4)
            page_id = cpu_pc // frame_size
            offset = cpu_pc % frame_size
            frame_id = HARDWARE.mmu._tlb.get(page_id)
            
            info["mmu_paging"] = True
            info["mmu_page_id"] = page_id
            info["mmu_offset"] = offset
            info["mmu_frame_id"] = frame_id
            info["frame_size"] = frame_size
        else:
            info["mmu_paging"] = False

        memory_manager = getattr(self.kernel, 'memory_manager', None)
        used_frames = {}
        if memory_manager and hasattr(memory_manager, '_used_frames'):
            for frame in memory_manager._used_frames:
                used_frames[str(frame['Frame ID'])] = {
                    "pid": frame['Used by PCB'].pid,
                    "page_id": frame['Used by Page ID']
                }
        info["used_frames"] = used_frames

        algorithm = None
        if memory_manager and hasattr(memory_manager, '_algorithm'):
            algo_instance = memory_manager._algorithm
            algo_name = type(algo_instance).__name__
            queue = []
            if hasattr(memory_manager, '_used_frames'):
                used_f = list(memory_manager._used_frames)
                if algo_name in ['FirstInFirstOut', 'SecondChance']:
                    queue = [f['Frame ID'] for f in used_f]
                elif algo_name == 'LeastRecentlyUsed':
                    def get_last_ref(f):
                        pcb = f['Used by PCB']
                        page_id = f['Used by Page ID']
                        val = pcb.page_table[page_id].get('Last Reference')
                        return val if val is not None else -1
                    sorted_f = sorted(used_f, key=get_last_ref)
                    queue = [f['Frame ID'] for f in sorted_f]
                elif algo_name == 'LeastFrequentlyUsed':
                    def get_ref_count(f):
                        pcb = f['Used by PCB']
                        page_id = f['Used by Page ID']
                        return pcb.page_table[page_id].get('Reference Counter', 0)
                    sorted_f = sorted(used_f, key=get_ref_count)
                    queue = [f['Frame ID'] for f in sorted_f]
                elif algo_name == 'MostFrequentlyUsed':
                    def get_ref_count(f):
                        pcb = f['Used by PCB']
                        page_id = f['Used by Page ID']
                        return pcb.page_table[page_id].get('Reference Counter', 0)
                    sorted_f = sorted(used_f, key=get_ref_count, reverse=True)
                    queue = [f['Frame ID'] for f in sorted_f]
            algorithm = {
                "name": algo_name,
                "queue": queue
            }
        info["replacement_algorithm"] = algorithm

        return info


def create_adapter(kernel) -> BaseKernelAdapter:
    if not kernel:
        return NullKernelAdapter(None)
    
    version = 1
    ver_val = getattr(kernel, 'version', 1)
    if callable(ver_val):
        try:
            version = ver_val()
        except Exception:
            version = 1
    elif isinstance(ver_val, int):
        version = ver_val

    adapters = {
        1: KernelAdapterV1,
        2: KernelAdapterV2,
        3: KernelAdapterV3,
        4: KernelAdapterV4,
        5: KernelAdapterV5
    }
    adapter_cls = adapters.get(version, BaseKernelAdapter)
    return adapter_cls(kernel)


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class GUIHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        current_dir = os.path.dirname(os.path.abspath(__file__)) if __file__ else "."
        super().__init__(*args, directory=os.path.join(current_dir, 'gui'), **kwargs)

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        try:
            if self.path == '/api/state':
                state = self.get_system_state()
                response_data = json.dumps(state).encode('utf-8')
                
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.send_header('Content-Length', len(response_data))
                self.end_headers()
                
                self.wfile.write(response_data)
            elif self.path == '/api/gantt/export':
                adapter = create_adapter(_kernel)
                gantt_history = adapter.get_gantt_history()
                scheduler_type = adapter.get_kernel_state().get("scheduler_type", "Unknown")
                
                from gantt_reporter import GanttReporter
                report = GanttReporter.generate_report(gantt_history, scheduler_type)
                response_data = report.encode('utf-8')
                
                self.send_response(200)
                self.send_header('Content-type', 'text/plain; charset=utf-8')
                self.send_header('Content-Disposition', 'attachment; filename="gantt.txt"')
                self.send_header('Content-Length', len(response_data))
                self.end_headers()
                
                self.wfile.write(response_data)
            else:
                super().do_GET()
        except Exception as e:
            print(f"Error handling GET {self.path}: {str(e)}")
            try:
                self.send_error(500, str(e))
            except:
                pass

    def do_POST(self):
        try:
            adapter = create_adapter(_kernel)
            
            routes = {
                '/api/clock/pause': lambda: adapter.pause_clock(),
                '/api/clock/resume': lambda: adapter.resume_clock(),
                '/api/clock/step': lambda: adapter.step_clock(),
                '/api/console/command': lambda: self._handle_console_command(adapter),
                '/api/kernel/scheduler': lambda: self._handle_kernel_scheduler(adapter)
            }
            
            handler = routes.get(self.path)
            if handler:
                handler()
                self.send_response(204)
                self.end_headers()
            else:
                self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_console_command(self, adapter):
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length)
        data = json.loads(post_data)
        command = data.get('command', '')
        adapter.execute_command(command)

    def _handle_kernel_scheduler(self, adapter):
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length)
        data = json.loads(post_data)
        scheduler_type = data.get('type', '')
        quantum = data.get('quantum', None)
        adapter.change_scheduler(scheduler_type, quantum)

    def get_system_state(self):
        adapter = create_adapter(_kernel)
        return {
            "hardware": adapter.get_hardware_info(),
            "kernel": adapter.get_kernel_state(),
            "gantt_history": adapter.get_gantt_history()
        }


def start_server(kernel, port=8000):
    global _kernel
    _kernel = kernel
    
    handler = GUIHandler
    httpd = ThreadedTCPServer(("", port), handler)
    print(f"Servidor corriendo en http://localhost:{port}")
    
    # webbrowser.open(f"http://localhost:{port}")
    
    httpd.serve_forever()


def run_in_background(kernel, port=8000):
    thread = threading.Thread(target=start_server, args=(kernel, port), daemon=True)
    thread.start()
