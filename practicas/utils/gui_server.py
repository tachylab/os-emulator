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

class GanttTracker:
    def __init__(self):
        self.history = []
        self.idle_count = 0
        self.stopped = False

    def tick(self, tickNbr):
        if self.stopped:
            return

        global _kernel
        running_pid = "Idle"
        ready_pids = []
        waiting_pids = []

        if _kernel:
            if hasattr(_kernel, 'running_pcb') and _kernel.running_pcb:
                running_pid = str(_kernel.running_pcb.pid)
            
            if hasattr(_kernel, '_ready_queue'):
                ready_pids = [str(pcb.pid) for pcb in _kernel._ready_queue]
                
            if hasattr(_kernel, 'ioDeviceController') and hasattr(_kernel.ioDeviceController, '_waiting_queue'):
                waiting_pids = [str(pair['pcb'].pid) for pair in _kernel.ioDeviceController._waiting_queue]

            elif hasattr(_kernel, '_programs') and not hasattr(_kernel, 'pcb_table'):
                # Compatibilidad con practica_1
                if _kernel._programs and getattr(HARDWARE.cpu, 'pc', -1) > -1:
                    for i, prog in enumerate(_kernel._programs):
                        pid = getattr(prog, 'name', f'Prog-{i}')
                        if i == 0:
                            running_pid = pid
                        else:
                            ready_pids.append(pid)

        if running_pid == "Idle" and not ready_pids and not waiting_pids:
            self.idle_count += 1
        else:
            self.idle_count = 0

        if self.idle_count > 4:
            self.stopped = True
            return

        self.history.append({
            "tick": tickNbr,
            "running": running_pid,
            "ready": ready_pids,
            "waiting": waiting_pids
        })

gantt_tracker = GanttTracker()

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
        
        if _kernel:
            if hasattr(_kernel, 'scheduler'):
                scheduler_type = type(_kernel.scheduler).__name__
                
            if hasattr(_kernel, 'running_pcb') and _kernel.running_pcb:
                running_pcb = self.serialize_pcb(_kernel.running_pcb)
            
            if hasattr(_kernel, '_ready_queue'):
                ready_queue = [self.serialize_pcb(pcb) for pcb in _kernel._ready_queue]
            
            if hasattr(_kernel, 'ioDeviceController') and hasattr(_kernel.ioDeviceController, '_waiting_queue'):
                for pair in _kernel.ioDeviceController._waiting_queue:
                    waiting_queue.append({
                        "pcb": self.serialize_pcb(pair['pcb']),
                        "instruction": pair['instruction']
                    })
                
            if hasattr(_kernel, 'pcb_table') and hasattr(_kernel.pcb_table, '_pcbs'):
                pcb_table = [self.serialize_pcb(pcb) for pid, pcb in _kernel.pcb_table._pcbs.items()]
            
            # Compatibilidad con practica_1
            if hasattr(_kernel, '_programs') and not hasattr(_kernel, 'pcb_table'):
                programs = _kernel._programs
                for idx, prog in enumerate(programs):
                    fake_pcb = {
                        "pid": getattr(prog, 'name', f'Prog-{idx}'),
                        "base_dir": 0,
                        "pc": cpu_pc if idx == 0 else 0,
                        "state": "RUNNING" if idx == 0 else "READY"
                    }
                    if idx == 0:
                        running_pcb = fake_pcb
                    else:
                        ready_queue.append(fake_pcb)
                    pcb_table.append(fake_pcb)
            
        return {
            "hardware": {
                "cpu_pc": cpu_pc,
                "physical_pc": physical_pc,
                "memory": memory_cells,
                "device": {
                    "id": device_id,
                    "idle": device_idle
                },
                "tick": tick
            },
            "kernel": {
                "running_pcb": running_pcb,
                "ready_queue": ready_queue,
                "waiting_queue": waiting_queue,
                "pcb_table": pcb_table,
                "scheduler_type": scheduler_type
            },
            "gantt_history": gantt_tracker.history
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
    
    if hasattr(HARDWARE, 'clock'):
        HARDWARE.clock.addSubscriber(gantt_tracker)
    
    socketserver.TCPServer.allow_reuse_address = True
    handler = GUIHandler
    httpd = socketserver.TCPServer(("", port), handler)
    print(f"Servidor corriendo en http://localhost:{port}")
    
    webbrowser.open(f"http://localhost:{port}")
    
    httpd.serve_forever()

def run_in_background(kernel, port=8000):
    thread = threading.Thread(target=start_server, args=(kernel, port), daemon=True)
    thread.start()
