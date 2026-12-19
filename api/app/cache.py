import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any


class TtlCache:
    """Caché en memoria con expiración y una sola carga concurrente por clave.

    Las cotizaciones se piden en lote y la pantalla se refresca a menudo, así que
    sin esto una recarga de la cartera dispararía una petición a Yahoo por cada
    posición y por cada pestaña abierta.
    """

    def __init__(self) -> None:
        self._values: dict[str, tuple[float, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def get_or_set(
        self,
        key: str,
        ttl: int,
        factory: Callable[[], Awaitable[Any]],
        guardar_si: Callable[[Any], bool] | None = None,
        ttl_vacio: int | None = None,
    ) -> Any:
        """Devuelve el valor cacheado o lo calcula con `factory`.

        Un resultado vacío suele ser un fallo pasajero de la fuente (Yahoo
        rechazando una petición, Morningstar sin responder) y no conviene fijarlo
        durante una hora:

        - `guardar_si` decide si el resultado se cachea en absoluto.
        - `ttl_vacio` lo cachea solo ese tiempo, más corto, cuando es «falsy».
          Evita repetir a cada visita una consulta lenta que casi seguro vuelve
          a salir vacía (Morningstar con una acción), sin cegarse una hora.
        """
        hit = self._values.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            # Otra corrutina pudo resolverlo mientras esperábamos el lock.
            hit = self._values.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]

            value = await factory()
            if guardar_si is None or guardar_si(value):
                vida = ttl_vacio if (ttl_vacio is not None and not value) else ttl
                self._values[key] = (time.monotonic() + vida, value)
            return value

    def clear(self) -> None:
        self._values.clear()
        self._locks.clear()


cache = TtlCache()
