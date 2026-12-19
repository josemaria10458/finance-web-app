"""Cotización por ISIN desde Börse Frankfurt.

No hay API pública documentada: se usa el endpoint de precios que consulta la
propia web de la bolsa. Responde sin clave ni cabeceras especiales, pero al no
estar documentado puede cambiar sin aviso (por eso es un respaldo, y se puede
apagar con `BOERSE_FRANKFURT=false`).

Solo da la cotización actual. El histórico y los datos maestros de ETF del mismo
servicio exigen cabeceras firmadas, y no se intenta eludirlas.
"""

from datetime import datetime
from typing import Any

from ..cache import cache
from ..config import BOERSE_FRANKFURT, TTL_QUOTE
from .base import FuenteError, es_isin, num, pedir_json

NOMBRE = "Börse Frankfurt"
URL = "https://api.boerse-frankfurt.de/v1/data/price_information/single"

#: Plazas que se prueban por orden: Xetra es la más líquida, y Fráncfort cotiza
#: casi todo lo que Xetra no tiene.
MERCADOS = ("XETR", "XFRA")


def disponible() -> bool:
    return BOERSE_FRANKFURT


def _a_epoch(marca: Any) -> int | None:
    try:
        return int(datetime.fromisoformat(str(marca)).timestamp())
    except ValueError:
        return None


def _mapear(data: dict[str, Any], isin: str, mic: str) -> dict[str, Any] | None:
    precio = num(data.get("lastPrice"))
    if precio is None or precio <= 0:
        return None
    # Los bonos cotizan en % del nominal: ese «precio» no es un precio por título.
    if data.get("tradedInPercent"):
        return None

    cierre_anterior = num(data.get("closingPricePrevTradingDay"))
    variacion = num(data.get("changeToPrevDayInPercent"))
    if variacion is None and cierre_anterior:
        variacion = (precio / cierre_anterior - 1) * 100

    moneda = ((data.get("currency") or {}).get("originalValue") or "").upper() or None
    return {
        "simbolo": isin,
        "nombre": None,
        "precio": precio,
        "moneda": moneda,
        "cierreAnterior": cierre_anterior,
        "variacionDiaPct": variacion,
        "mercado": f"{NOMBRE} ({mic})",
        "tipo": None,
        "actualizado": _a_epoch(data.get("timestampLastPrice")),
    }


async def cotizacion(isin: str) -> dict[str, Any]:
    isin = isin.strip().upper()
    if not es_isin(isin):
        raise FuenteError(f"{NOMBRE}: «{isin}» no es un ISIN")

    async def cargar() -> dict[str, Any]:
        ultimo: FuenteError | None = None
        for mic in MERCADOS:
            try:
                data = await pedir_json(
                    NOMBRE, "GET", URL, params={"isin": isin, "mic": mic}
                )
            except FuenteError as exc:
                # 400 es «ISIN no válido» y 404 «no cotiza aquí»: en ambos casos la
                # plaza no conoce el activo, que es lo que importa a quien llama.
                ultimo = FuenteError(f"{NOMBRE} no cotiza {isin}", 404) if exc.estado in (400, 404) else exc
                continue
            quote = _mapear(data, isin, mic) if isinstance(data, dict) else None
            if quote is not None:
                return quote
        raise ultimo or FuenteError(f"{NOMBRE} no cotiza {isin}", 404)

    return await cache.get_or_set(f"bf:{isin}", TTL_QUOTE, cargar)
