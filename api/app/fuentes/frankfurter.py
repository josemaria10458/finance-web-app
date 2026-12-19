"""Tipos de cambio del Banco Central Europeo vía Frankfurter.

API gratuita y sin clave. Cubre las ~30 divisas que publica el BCE (EUR, USD,
GBP, CHF, JPY...), con un dato por día hábil desde 1999.
"""

from datetime import date, datetime, timezone
from typing import Any

from ..cache import cache
from ..config import TTL_FX, TTL_HISTORY
from .base import DIAS_POR_RANGO, FuenteError, epoch, inicio_de_rango, num, pedir_json

NOMBRE = "Frankfurter (BCE)"
URL = "https://api.frankfurter.dev/v1"


def _hoy() -> date:
    return datetime.now(tz=timezone.utc).date()


async def tipo_cambio(desde: str, hasta: str) -> float:
    desde, hasta = desde.upper(), hasta.upper()
    if desde == hasta:
        return 1.0

    async def cargar() -> float:
        data = await pedir_json(
            NOMBRE, "GET", f"{URL}/latest", params={"base": desde, "symbols": hasta}
        )
        tasa = num(((data or {}).get("rates") or {}).get(hasta))
        if tasa is None:
            raise FuenteError(f"{NOMBRE} no tiene el cambio {desde}/{hasta}", 404)
        return tasa

    return await cache.get_or_set(f"fx-ecb:{desde}{hasta}", TTL_FX, cargar)


async def serie_desde(desde: str, hasta: str, inicio: str) -> dict[str, Any]:
    """Cierres diarios del par `desde`→`hasta` a partir de `inicio` (yyyy-mm-dd)."""
    desde, hasta = desde.upper(), hasta.upper()
    if desde == hasta:
        return {"simbolo": f"{desde}{hasta}", "moneda": hasta, "rango": f"desde {inicio}", "puntos": []}

    async def cargar() -> dict[str, Any]:
        data = await pedir_json(
            NOMBRE,
            "GET",
            f"{URL}/{inicio}..{_hoy().isoformat()}",
            params={"base": desde, "symbols": hasta},
        )
        tasas = (data or {}).get("rates") or {}
        puntos = [
            {"t": epoch(dia), "c": cambio}
            for dia in sorted(tasas)
            if (cambio := num((tasas[dia] or {}).get(hasta))) is not None
        ]
        if not puntos:
            raise FuenteError(f"{NOMBRE} no tiene histórico de {desde}/{hasta}", 404)
        return {
            "simbolo": f"{desde}{hasta}=X",
            "moneda": hasta,
            "rango": f"desde {inicio}",
            "puntos": puntos,
        }

    return await cache.get_or_set(
        f"fx-ecb-serie:{desde}{hasta}:{inicio}", TTL_HISTORY, cargar
    )


async def serie(desde: str, hasta: str, rango: str) -> dict[str, Any]:
    inicio = inicio_de_rango(rango, DIAS_POR_RANGO, _hoy())
    # El BCE publica una vez al día: los rangos intradía se sirven con la
    # última semana para que el gráfico tenga algún punto que dibujar.
    datos = await serie_desde(desde, hasta, inicio.isoformat())
    return {**datos, "rango": rango}
