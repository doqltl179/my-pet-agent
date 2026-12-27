"""Run GPU work in its own process, so ending it gives all of its graphics memory back."""

import multiprocessing
import queue
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal


class Worker(QObject):
    """Runs `target(commands, events, *args)` and repeats its `(name, value)` events as a Qt signal."""

    event = Signal(str, object)
    _arrived = Signal(object, str, object)

    def __init__(self) -> None:
        super().__init__()
        self._process = None
        self._commands = None
        self._arrived.connect(self._on_arrived)

    @property
    def running(self) -> bool:
        return self._process is not None

    def start(self, target: Callable, *args) -> None:
        self.stop()
        context = multiprocessing.get_context("spawn")
        self._commands, events = context.Queue(), context.Queue()
        self._process = context.Process(target=target, args=(self._commands, events, *args), daemon=True)
        self._process.start()
        threading.Thread(target=self._repeat, args=(self._process, events), daemon=True).start()

    def send(self, command: object) -> None:
        self._commands.put(command)

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.kill()

    def _repeat(self, process, events) -> None:
        while True:
            try:
                self._arrived.emit(process, *events.get(timeout=1))
            except queue.Empty:
                if not process.is_alive():
                    self._arrived.emit(process, "failed", "목소리 프로그램이 갑자기 꺼졌습니다.")
                    return

    def _on_arrived(self, process, name: str, value: object) -> None:
        if process is not self._process:
            return
        if name in ("failed", "done"):
            self._process = None
        self.event.emit(name, value)
