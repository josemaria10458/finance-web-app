"""Traducción de ISIN a tickers con OpenFIGI (Bloomberg).

Es una API oficial y gratuita. Sin clave admite 25 consultas por minuto, de sobra
aquí porque cada ISIN se cachea una semana; con `OPENFIGI_API_KEY` el límite sube.

Sirve para dos cosas cuando Yahoo no reconoce un ISIN: saber qué ticker tiene en
cada bolsa (para probarlo en otras fuentes) y, al menos, el nombre y el tipo del
activo.
"""

from typing import Any

from ..cache import cache
from ..config import OPENFIGI_API_KEY, TTL_RESOLVE
from .base import FuenteError, es_isin, pedir_json
from .bolsas import POR_FIGI

NOMBRE = "OpenFIGI"
URL = "https://api.openfigi.com/v3/mapping"

#: `securityType` de OpenFIGI → tipo de Yahoo (`quoteType`).
TIPOS = {
    "Common Stock": "EQUITY",
    "ADR": "EQUITY",
    "Depositary Receipt": "EQUITY",
    "ETP": "ETF",
    "Open-End Fund": "MUTUALFUND",
    "Closed-End Fund": "MUTUALFUND",
}


def _mapear(fila: dict[str, Any]) -> dict[str, Any] | None:
    bolsa = POR_FIGI.get(str(fila.get("exchCode") or ""))
    ticker = str(fila.get("ticker") or "").strip()
    # Fuera de las bolsas conocidas OpenFIGI devuelve plazas internas de
    # Bloomberg (B2, B3...) cuyos tickers no existen en ninguna otra fuente.
    if bolsa is None or not ticker:
        return None
    return {
        "simbolo": f"{ticker}{bolsa.sufijo}",
        "ticker": ticker,
        "mic": bolsa.mic,
        "mercado": bolsa.nombre,
        "nombre": fila.get("name"),
        "tipo": TIPOS.get(str(fila.get("securityType") or "")),
    }


async def candidatos(isin: str) -> list[dict[str, Any]]:
    """Listados de un ISIN en las bolsas conocidas, sin ordenar y sin repetir."""
    isin = isin.strip().upper()
    if not es_isin(isin):
        raise FuenteError(f"{NOMBRE}: «{isin}» no es un ISIN")

    async def cargar() -> list[dict[str, Any]]:
        cabeceras = {"Content-Type": "application/json"}
        if OPENFIGI_API_KEY:
            cabeceras["X-OPENFIGI-APIKEY"] = OPENFIGI_API_KEY
        respuesta = await pedir_json(
            NOMBRE,
            "POST",
            URL,
            json=[{"idType": "ID_ISIN", "idValue": isin}],
            headers=cabeceras,
        )
        filas = (respuesta[0].get("data") or []) if respuesta else []

        vistos: set[str] = set()
        salida: list[dict[str, Any]] = []
        for fila in filas:
            candidato = _mapear(fila)
            if candidato is None or candidato["simbolo"] in vistos:
                continue
            vistos.add(candidato["simbolo"])
            salida.append(candidato)
        return salida

    # Un ISIN sin resultado puede ser un fallo pasajero: no se cachea el vacío.
    return await cache.get_or_set(f"figi:{isin}", TTL_RESOLVE, cargar, guardar_si=bool)
