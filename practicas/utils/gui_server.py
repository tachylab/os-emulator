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
            if self.path == '/api/clock/pause':
                if _kernel and hasattr(_kernel, 'simulation'):
                    _kernel.simulation.pause()
                self.send_response(204)
                self.end_headers()
            elif self.path == '/api/clock/resume':
                if _kernel and hasattr(_kernel, 'simulation'):
                    _kernel.simulation.unpause()
                self.send_response(204)
                self.end_headers()
            elif self.path == '/api/clock/step':
                if _kernel and hasattr(_kernel, 'simulation'):
                    _kernel.simulation.step()
                self.send_response(204)
                self.end_headers()
            elif self.path == '/api/console/command':
                content_length = int(self.headers['Content-Length'])
                post_data = self.rfile.read(content_length)
                data = json.loads(post_data)
                command = data.get('command', '')
                if _kernel and hasattr(_kernel, 'shell'):
                    _kernel.shell.execute(command)
                self.send_response(204)
                self.end_headers()
            elif self.path == '/api/kernel/scheduler':
                content_length = int(self.headers['Content-Length'])
                post_data = self.rfile.read(content_length)
                data = json.loads(post_data)
                scheduler_type = data.get('type', '')
                quantum = data.get('quantum', None)
                if _kernel and hasattr(_kernel, 'change_scheduler'):
                    _kernel.change_scheduler(scheduler_type, quantum)
                self.send_response(204)
                self.end_headers()
            else:
                self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def get_system_state(self):
        # Serializa el hardware
        memory_cells = getattr(HARDWARE.memory, '_cells', [])
        cpu_pc = getattr(HARDWARE.cpu, 'pc', -1)
        
        physical_pc = cpu_pc
        if cpu_pc > -1 and hasattr(HARDWARE, 'mmu'):
            physical_pc += getattr(HARDWARE.mmu, 'baseDir', 0)
        
        device_idle = True
        device_id = "-"
        if hasattr(HARDWARE, 'ioDevice'):
            device_idle = HARDWARE.ioDevice.is_idle
            device_id = HARDWARE.ioDevice.deviceId
            
        tick = getattr(HARDWARE.clock, 'currentTick', 0)
        
        mmu_base = 0
        if hasattr(HARDWARE, 'mmu'):
            mmu_base = getattr(HARDWARE.mmu, 'baseDir', 0)

        # Serializa el kernel
        running_pcb = None
        ready_queue = []
        waiting_queue = []
        pcb_table = []
        
        scheduler_type = "Unknown"
        clock_paused = False
        memory_map = {}
        cpu_pid = -1
        kernel_version = 1
        input_mode = False
        current_file = ""
        
        if _kernel:
            kernel_version = getattr(_kernel, 'version', 1)
            if hasattr(_kernel, 'shell'):
                input_mode = getattr(_kernel.shell, '_input_mode', False)
                current_file = getattr(_kernel.shell, '_current_file', "")

            if hasattr(_kernel, 'simulation'):
                clock_paused = getattr(_kernel.simulation, 'clock_paused', False)
                
            if hasattr(_kernel, 'scheduler') and _kernel.scheduler:
                scheduler_type = type(_kernel.scheduler).__name__
                if hasattr(_kernel.scheduler, 'ready_queue_for_frontend'):
                    ready_queue = [self.serialize_pcb(pcb) for pcb in _kernel.scheduler.ready_queue_for_frontend()]
                elif hasattr(_kernel.scheduler, 'ready_queue'):
                    ready_queue = [self.serialize_pcb(pcb) for pcb in _kernel.scheduler.ready_queue]
            
            if hasattr(_kernel, 'running_pcb') and _kernel.running_pcb:
                running_pcb = self.serialize_pcb(_kernel.running_pcb)
                cpu_pid = _kernel.running_pcb.pid
            
            if hasattr(_kernel, 'io_device_controller'):
                if hasattr(_kernel.io_device_controller, 'current_pcb') and _kernel.io_device_controller.current_pcb:
                    waiting_queue.append({
                        "pcb": self.serialize_pcb(_kernel.io_device_controller.current_pcb),
                        "instruction": "IO (In Device)"
                    })
                if hasattr(_kernel.io_device_controller, 'waiting_queue'):
                    for pair in _kernel.io_device_controller.waiting_queue: # Modificado, antes decía current_pcb
                        waiting_queue.append({
                            "pcb": self.serialize_pcb(pair['pcb']),
                            "instruction": pair['instruction']
                        })
                
            if hasattr(_kernel, 'pcb_table') and hasattr(_kernel.pcb_table, 'pcbs'):
                pcb_table = [self.serialize_pcb(pcb) for pid, pcb in _kernel.pcb_table.pcbs.items()]
                
            if hasattr(_kernel, 'loader') and hasattr(_kernel.loader, 'memory_map'):
                memory_map = getattr(_kernel.loader, 'memory_map', {})
            
            gantt_history = getattr(_kernel, 'gantt_history', [])
            console_output = getattr(_kernel, 'console_output', [])
            system_logs = getattr(_kernel, 'system_logs', [])
            
        quantum = 0
        if hasattr(HARDWARE, 'timer') and hasattr(HARDWARE.timer, 'quantum'):
            quantum = HARDWARE.timer.quantum

        return {
            "hardware": {
                "cpu_pc": cpu_pc,
                "physical_pc": physical_pc,
                "memory": memory_cells,
                "memory_map": memory_map,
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
            },
            "kernel": {
                "running_pcb": running_pcb,
                "ready_queue": ready_queue,
                "waiting_queue": waiting_queue,
                "pcb_table": pcb_table,
                "scheduler_type": scheduler_type,
                "clock_paused": clock_paused,
                "console_output": console_output,
                "system_logs": system_logs,
                "version": kernel_version,
                "input_mode": input_mode,
                "current_file": current_file
            },
            "gantt_history": gantt_history
        }

    @staticmethod
    def serialize_pcb(pcb):
        return {
            "pid": pcb.pid,
            "base_dir": pcb.base_dir,
            "pc": pcb.pc,
            "state": pcb.state.name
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
