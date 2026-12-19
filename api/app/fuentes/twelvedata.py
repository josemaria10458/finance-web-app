"""Cotización, histórico y búsqueda con Twelve Data.

Necesita clave (`TWELVEDATA_API_KEY`), gratuita en https://twelvedata.com. El plan
gratuito cubre sobre todo EE. UU., divisas y cripto, con 8 peticiones por minuto y
800 al día; las bolsas europeas suelen requerir un plan de pago. Si el plan no
cubre un activo, Twelve Data responde con un error y simplemente se pasa a la
siguiente fuente.
"""

from datetime import date, datetime, timezone
from typing import Any

from ..cache import cache
from ..config import TTL_HISTORY, TTL_QUOTE, TTL_SEARCH, TWELVEDATA_API_KEY
from .base import DIAS_POR_RANGO, FuenteError, epoch, inicio_de_rango, num, pedir_json
from .bolsas import separar_simbolo, simbolo_de_yahoo

NOMBRE = "Twelve Data"
URL = "https://api.twelvedata.com"

#: `instrument_type` de Twelve Data → tipo de Yahoo (`quoteType`).
TIPOS = {
    "Common Stock": "EQUITY",
    "ETF": "ETF",
    "Mutual Fund": "MUTUALFUND",
    "Digital Currency": "CRYPTOCURRENCY",
    "Index": "INDEX",
}

#: Intervalo y máximo de velas para cada rango, con el mismo criterio que Yahoo.
RANGOS = {
    "1d": ("5min", 100),
    "5d": ("30min", 80),
    "1mo": ("1day", 31),
    "3mo": ("1day", 93),
    "6mo": ("1day", 186),
    "1y": ("1day", 366),
    "2y": ("1week", 105),
    "5y": ("1week", 262),
    "10y": ("1month", 121),
    "max": ("1month", 400),
}


def disponible() -> bool:
    return bool(TWELVEDATA_API_KEY)


def _params(simbolo: str, **extra: Any) -> dict[str, Any]:
    """Parámetros comunes: un símbolo de Yahoo (`EUNL.DE`) se parte en ticker + MIC."""
    base, bolsa = separar_simbolo(simbolo)
    params: dict[str, Any] = {"symbol": base, **extra}
    if bolsa is not None and bolsa.mic:
        params["mic_code"] = bolsa.mic
    return params


async def _pedir(ruta: str, params: dict[str, Any]) -> Any:
    if not disponible():
        raise FuenteError(f"{NOMBRE} no está configurado")
    # La clave va en una cabecera y no en la URL, que acabaría en los logs.
    data = await pedir_json(
        NOMBRE,
        "GET",
        f"{URL}/{ruta}",
        params=params,
        headers={"Authorization": f"apikey {TWELVEDATA_API_KEY}"},
    )
    # Twelve Data responde 200 con el fallo dentro del cuerpo.
    if isinstance(data, dict) and data.get("status") == "error":
        mensaje = str(data.get("message") or "error desconocido")
        raise FuenteError(f"{NOMBRE}: {mensaje[:140]}")
    return data


async def cotizacion(simbolo: str) -> dict[str, Any]:
    async def cargar() -> dict[str, Any]:
        data = await _pedir("quote", _params(simbolo))
        precio = num(data.get("close"))
        if precio is None:
            raise FuenteError(f"{NOMBRE} no tiene precio de {simbolo}", 404)
        return {
            "simbolo": simbolo.upper(),
            "nombre": data.get("name"),
            "precio": precio,
            "moneda": (data.get("currency") or "").upper() or None,
            "cierreAnterior": num(data.get("previous_close")),
            "variacionDiaPct": num(data.get("percent_change")),
            "mercado": data.get("exchange"),
            "tipo": TIPOS.get(str(data.get("type") or "")),
            "actualizado": int(data["timestamp"]) if data.get("timestamp") else None,
        }

    return await cache.get_or_set(f"td-quote:{simbolo.upper()}", TTL_QUOTE, cargar)


def _puntos(data: dict[str, Any]) -> list[dict[str, Any]]:
    puntos = []
    for vela in data.get("values") or []:
        cierre = num(vela.get("close"))
        marca = str(vela.get("datetime") or "")
        if cierre is None or not marca:
            continue
        # Las velas intradía traen hora; las diarias solo la fecha.
        t = (
            int(datetime.fromisoformat(marca).replace(tzinfo=timezone.utc).timestamp())
            if " " in marca
            else epoch(marca)
        )
        puntos.append({"t": t, "c": cierre})
    puntos.sort(key=lambda p: p["t"])
    return puntos


async def _serie(simbolo: str, etiqueta: str, clave: str, **extra: Any) -> dict[str, Any]:
    async def cargar() -> dict[str, Any]:
        data = await _pedir("time_series", _params(simbolo, order="ASC", **extra))
        puntos = _puntos(data)
        if not puntos:
            raise FuenteError(f"{NOMBRE} no tiene histórico de {simbolo}", 404)
        meta = data.get("meta") or {}
        return {
            "simbolo": simbolo.upper(),
            "moneda": (meta.get("currency") or "").upper() or None,
            "rango": etiqueta,
            "puntos": puntos,
        }

    return await cache.get_or_set(clave, TTL_HISTORY, cargar)


async def historico(simbolo: str, rango: str) -> dict[str, Any]:
    rango = rango if rango in RANGOS or rango == "ytd" else "1y"
    if rango == "ytd":
        hoy = datetime.now(tz=timezone.utc).date()
        intervalo, velas = "1day", max(2, (hoy - date(hoy.year, 1, 1)).days + 1)
    else:
        intervalo, velas = RANGOS[rango]
    return await _serie(
        simbolo,
        rango,
        f"td-hist:{simbolo.upper()}:{rango}",
        interval=intervalo,
        outputsize=velas,
    )


async def historico_desde(simbolo: str, inicio: str) -> dict[str, Any]:
    return await _serie(
        simbolo,
        f"desde {inicio}",
        f"td-hist-desde:{simbolo.upper()}:{inicio}",
        interval="1day",
        start_date=inicio,
        outputsize=5000,
    )


async def buscar(termino: str, limite: int = 15) -> list[dict[str, Any]]:
    async def cargar() -> list[dict[str, Any]]:
        data = await _pedir(
            "symbol_search",
            {"symbol": termino, "outputsize": limite},
        )
        salida = []
        for fila in (data or {}).get("data") or []:
            ticker = fila.get("symbol")
            tipo = TIPOS.get(str(fila.get("instrument_type") or ""))
            if not ticker or tipo is None:
                continue
            salida.append(
                {
                    "simbolo": simbolo_de_yahoo(str(ticker), fila.get("mic_code")),
                    "nombre": fila.get("instrument_name") or ticker,
                    "tipo": tipo,
                    "tipoTexto": fila.get("instrument_type"),
                    "mercado": fila.get("exchange"),
                    "moneda": (fila.get("currency") or "").upper() or None,
                }
            )
        return salida

    return await cache.get_or_set(f"td-search:{termino.lower()}:{limite}", TTL_SEARCH, cargar, guardar_si=bool)
