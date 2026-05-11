import threading

class SimulationControls:
    def __init__(self, kernel):
        self.kernel = kernel
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._is_stepping = False

    def wait_if_paused(self):
        self._pause_event.wait()

    def pause(self):
        self._pause_event.clear()

    def unpause(self):
        self._pause_event.set()

    @property
    def clock_paused(self):
        return not self._pause_event.is_set()

    def step(self):
        self._is_stepping = True
        self.unpause()

    @property
    def is_stepping(self):
        return self._is_stepping

    @is_stepping.setter
    def is_stepping(self, value):
        self._is_stepping = value
