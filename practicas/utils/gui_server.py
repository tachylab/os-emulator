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



class GUIHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        current_dir = os.path.dirname(os.path.abspath(__file__)) if __file__ else "."
        super().__init__(*args, directory=os.path.join(current_dir, 'gui'), **kwargs)

    def do_GET(self):
        if self.path == '/api/state':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            state = self.get_system_state()
            self.wfile.write(json.dumps(state).encode('utf-8'))
        else:
            super().do_GET()

    def do_POST(self):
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
            if _kernel and hasattr(_kernel, 'change_scheduler'):
                _kernel.change_scheduler(scheduler_type)
            self.send_response(204)
            self.end_headers()
        else:
            self.send_error(404)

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
        
        if _kernel:
            kernel_version = getattr(_kernel, 'version', 1)
            if hasattr(_kernel, 'simulation'):
                clock_paused = getattr(_kernel.simulation, 'clock_paused', False)
                
            if hasattr(_kernel, 'scheduler'):
                scheduler_type = type(_kernel.scheduler).__name__
                if hasattr(_kernel.scheduler, '_ready_queue'):
                    ready_queue = [self.serialize_pcb(pcb) for pcb in _kernel.scheduler._ready_queue]
            elif hasattr(_kernel, '_ready_queue'):
                ready_queue = [self.serialize_pcb(pcb) for pcb in _kernel._ready_queue]
            elif hasattr(_kernel, '_programs') and len(_kernel._programs) > 0:
                for i in range(1, len(_kernel._programs)):
                    ready_queue.append({"pid": f"Prg{i}", "base_dir": 0, "pc": 0, "state": "READY"})
                
            if hasattr(_kernel, 'running_pcb') and _kernel.running_pcb:
                running_pcb = self.serialize_pcb(_kernel.running_pcb)
                cpu_pid = _kernel.running_pcb.pid
            elif hasattr(_kernel, '_programs') and len(_kernel._programs) > 0 and cpu_pc > -1:
                cpu_pid = "Prg0"
                running_pcb = {"pid": cpu_pid, "base_dir": 0, "pc": cpu_pc, "state": "RUNNING"}
            
            if hasattr(_kernel, 'ioDeviceController'):
                if hasattr(_kernel.ioDeviceController, '_currentPCB') and _kernel.ioDeviceController._currentPCB:
                    waiting_queue.append({
                        "pcb": self.serialize_pcb(_kernel.ioDeviceController._currentPCB),
                        "instruction": "IO (In Device)"
                    })
                if hasattr(_kernel.ioDeviceController, '_waiting_queue'):
                    for pair in _kernel.ioDeviceController._waiting_queue:
                        waiting_queue.append({
                            "pcb": self.serialize_pcb(pair['pcb']),
                            "instruction": pair['instruction']
                        })
                
            if hasattr(_kernel, 'pcb_table') and hasattr(_kernel.pcb_table, '_pcbs'):
                pcb_table = [self.serialize_pcb(pcb) for pid, pcb in _kernel.pcb_table._pcbs.items()]
            elif hasattr(_kernel, '_programs') and cpu_pc > -1:
                if running_pcb: pcb_table.append(running_pcb)
                for q in ready_queue: pcb_table.append(q)
                
            if hasattr(_kernel, 'loader') and hasattr(_kernel.loader, '_memory_map'):
                memory_map = getattr(_kernel.loader, '_memory_map', {})
            
            gantt_history = getattr(_kernel, 'gantt_history', [])
            console_output = getattr(_kernel, 'console_output', [])
            system_logs = getattr(_kernel, 'system_logs', [])
            
        return {
            "hardware": {
                "cpu_pc": cpu_pc,
                "physical_pc": physical_pc,
                "memory": memory_cells,
                "memory_map": memory_map,
                "device": {
                    "id": device_id,
                    "idle": device_idle
                },
                "cpu": {
                    "pid": cpu_pid
                },
                "tick": tick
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
                "version": kernel_version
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
    
    socketserver.TCPServer.allow_reuse_address = True
    handler = GUIHandler
    httpd = socketserver.TCPServer(("", port), handler)
    print(f"Servidor corriendo en http://localhost:{port}")
    
    webbrowser.open(f"http://localhost:{port}")
    
    httpd.serve_forever()

def run_in_background(kernel, port=8000):
    thread = threading.Thread(target=start_server, args=(kernel, port), daemon=True)
    thread.start()
