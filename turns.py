"""Turnos para los trabajos pesados: uno a la vez y primero lo que alguien espera ahora mismo.

Quien está mirando repite la pregunta cada pocos segundos; esa repetición es lo que da prioridad.
Lo que se adelanta para la canción siguiente, o lo que ya nadie mira, va después.
"""
import asyncio
import time
from typing import Any, Callable, Dict, Optional

WATCHING = 20  # segundos sin volver a preguntar para darlo por abandonado


class Turns:
    def __init__(self) -> None:
        self._asked: Dict[Any, float] = {}
        self._running: Optional[Any] = None

    def ask(self, key: Any, now: bool = True) -> None:
        self._asked[key] = time.time() if now else self._asked.get(key, 0.0)

    def busy(self) -> bool:
        return self._running is not None

    def _first(self) -> Any:
        limit = time.time() - WATCHING
        return max(self._asked, key=lambda key: self._asked[key] if self._asked[key] > limit else 0.0)

    async def wait(self, key: Any, hold: Callable[[], bool] = lambda: False) -> None:
        """Vuelve cuando le toca. `hold`: mientras sea cierto, no empieza nada."""
        self._asked.setdefault(key, 0.0)
        while self._running is not None or self._first() != key or hold():
            await asyncio.sleep(0.2)
        self._running = key

    def done(self, key: Any) -> None:
        self._asked.pop(key, None)
        if self._running == key:
            self._running = None
