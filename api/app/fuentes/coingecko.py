"""Criptomonedas desde CoinGecko.

La API pública es gratuita y sin clave, con un límite bajo de peticiones y solo
365 días de histórico. Para un respaldo es suficiente: el usuario pide `BTC-EUR`
y Yahoo no responde.
"""

import re
from datetime import date, datetime, timezone
from typing import Any

from ..cache import cache
from ..config import TTL_HISTORY, TTL_QUOTE, TTL_RESOLVE
from .base import DIAS_POR_RANGO, FuenteError, epoch, inicio_de_rango, num, pedir_json

NOMBRE = "CoinGecko"
URL = "https://api.coingecko.com/api/v3"

#: El histórico gratuito de CoinGecko no pasa de un año.
MAX_DIAS = 365

#: Símbolos de Yahoo para cripto: `BTC-EUR`, `ETH-USD`.
_PAR_CRIPTO = re.compile(r"^([A-Z0-9]{2,10})-([A-Z]{3,4})$")

#: Las monedas más habituales, para no gastar una búsqueda en cada una.
IDS_CONOCIDOS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "USDT": "tether",
    "BNB": "binancecoin",
    "SOL": "solana",
    "XRP": "ripple",
    "USDC": "usd-coin",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "TRX": "tron",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
    "DOT": "polkadot",
    "LTC": "litecoin",
    "BCH": "bitcoin-cash",
    "XLM": "stellar",
    "ATOM": "cosmos",
    "UNI": "uniswap",
    "SHIB": "shiba-inu",
    "POL": "polygon-ecosystem-token",
}


def es_par_cripto(simbolo: str) -> bool:
    return bool(_PAR_CRIPTO.match(simbolo.strip().upper()))


def _separar(simbolo: str) -> tuple[str, str]:
    partido = _PAR_CRIPTO.match(simbolo.strip().upper())
    if partido is None:
        raise FuenteError(f"{NOMBRE}: «{simbolo}» no es un par de criptomoneda")
    return partido.group(1), partido.group(2).lower()


async def _id_de(base: str) -> str:
    if base in IDS_CONOCIDOS:
        return IDS_CONOCIDOS[base]

    async def cargar() -> str:
        data = await pedir_json(NOMBRE, "GET", f"{URL}/search", params={"query": base})
        monedas = [m for m in (data or {}).get("coins") or [] if str(m.get("symbol", "")).upper() == base]
        if not monedas:
            raise FuenteError(f"{NOMBRE} no conoce la moneda {base}", 404)
        # Varias monedas comparten símbolo: manda la de mayor capitalización.
        monedas.sort(key=lambda m: m.get("market_cap_rank") or 10**9)
        return str(monedas[0]["id"])

    return await cache.get_or_set(f"cg-id:{base}", TTL_RESOLVE, cargar)


async def cotizacion(simbolo: str) -> dict[str, Any]:
    base, divisa = _separar(simbolo)

    async def cargar() -> dict[str, Any]:
        moneda_id = await _id_de(base)
        data = await pedir_json(
            NOMBRE,
            "GET",
            f"{URL}/simple/price",
            params={
                "ids": moneda_id,
                "vs_currencies": divisa,
                "include_24hr_change": "true",
                "include_last_updated_at": "true",
            },
        )
        fila = (data or {}).get(moneda_id) or {}
        precio = num(fila.get(divisa))
        if precio is None:
            raise FuenteError(f"{NOMBRE} no tiene el precio de {simbolo}", 404)
        variacion = num(fila.get(f"{divisa}_24h_change"))
        return {
            "simbolo": simbolo.upper(),
            "nombre": None,
            "precio": precio,
            "moneda": divisa.upper(),
            # CoinGecko da la variación de 24 h, no el cierre de ayer: se deduce.
            "cierreAnterior": precio / (1 + variacion / 100) if variacion is not None else None,
            "variacionDiaPct": variacion,
            "mercado": NOMBRE,
            "tipo": "CRYPTOCURRENCY",
            "actualizado": int(fila["last_updated_at"]) if fila.get("last_updated_at") else None,
        }

    return await cache.get_or_set(f"cg-quote:{simbolo.upper()}", TTL_QUOTE, cargar)


async def historico_desde(simbolo: str, inicio: str) -> dict[str, Any]:
    base, divisa = _separar(simbolo)
    hoy = datetime.now(tz=timezone.utc).date()
    dias = max(1, (hoy - date.fromisoformat(inicio[:10])).days)

    async def cargar() -> dict[str, Any]:
        moneda_id = await _id_de(base)
        data = await pedir_json(
            NOMBRE,
            "GET",
            f"{URL}/coins/{moneda_id}/market_chart",
            params={"vs_currency": divisa, "days": min(dias, MAX_DIAS), "interval": "daily"},
        )
        vistos: dict[str, float] = {}
        for marca, precio in (data or {}).get("prices") or []:
            cierre = num(precio)
            if cierre is not None:
                dia = datetime.fromtimestamp(marca / 1000, tz=timezone.utc).date().isoformat()
                vistos[dia] = cierre  # varios puntos el mismo día: gana el último
        puntos = [{"t": epoch(dia), "c": vistos[dia]} for dia in sorted(vistos)]
        if not puntos:
            raise FuenteError(f"{NOMBRE} no tiene histórico de {simbolo}", 404)
        datos: dict[str, Any] = {
            "simbolo": simbolo.upper(),
            "moneda": divisa.upper(),
            "rango": f"desde {inicio}",
            "puntos": puntos,
        }
        if dias > MAX_DIAS:
            datos["aviso"] = f"{NOMBRE} solo ofrece el último año de histórico."
        return datos

    # El aviso depende de si se pidió más de lo que ofrece la fuente.
    clave = f"cg-hist:{simbolo.upper()}:{min(dias, MAX_DIAS)}:{dias > MAX_DIAS}"
    return await cache.get_or_set(clave, TTL_HISTORY, cargar)


async def historico(simbolo: str, rango: str) -> dict[str, Any]:
    inicio = inicio_de_rango(rango, DIAS_POR_RANGO)
    datos = await historico_desde(simbolo, inicio.isoformat())
    return {**datos, "rango": rango}
