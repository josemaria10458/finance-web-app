"""Datos de fondos y ETFs desde Morningstar vía `mstarpy`.

Es una fuente complementaria a Yahoo: aporta el coste corriente real (TER según
el KIID), la categoría Morningstar y el índice de referencia.

Todo es «mejor esfuerzo»: si Morningstar cambia o tarda, la ficha se sirve
igualmente con lo que haya dado Yahoo.

Cada búsqueda en Morningstar tarda unos 16 s, así que la consulta corre en una
tarea aparte: quien la pide espera como mucho unos segundos y, si no llega, la
tarea sigue sola y deja el resultado en caché para la siguiente petición.
"""

import asyncio
import difflib
import logging
import re
from typing import Any

from .cache import cache
from .config import TTL_DETAIL, TTL_VACIO

log = logging.getLogger(__name__)

#: Tiempo máximo de toda la consulta en segundo plano.
TIMEOUT_CONSULTA = 90

#: Parecido mínimo entre el nombre que da Morningstar y el que dio Yahoo para
#: aceptar que es el mismo fondo cuando se busca por ticker y no por ISIN.
UMBRAL_NOMBRE = 0.85

#: `Funds.dataPoint()` ignora los campos que se le piden y responde siempre con
#: este bloque de identificación, así que se aprovecha solo para eso.
CAMPOS_IDENTIDAD = {
    "ticker": "ticker",
    "exchangeName": "mercado",
    "baseCurrency": "moneda",
    "investmentType": "tipoInversion",
}


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


_mstarpy: Any = None


def _cargar_mstarpy() -> Any:
    """Importa `mstarpy` desde el hilo principal.

    Al importarse registra un handler de SIGTERM, y `signal.signal` lanza
    `ValueError` si se ejecuta fuera del hilo principal. Por eso el import no
    puede hacerse dentro del `asyncio.to_thread` que consulta Morningstar.
    """
    global _mstarpy
    if _mstarpy is None:
        import mstarpy

        _mstarpy = mstarpy
    return _mstarpy


def _datos_sincronos(mstarpy: Any, termino: str) -> dict[str, Any]:
    fondo = mstarpy.Funds(term=termino, pageSize=1)

    salida: dict[str, Any] = {
        "nombre": getattr(fondo, "name", None),
        "isin": getattr(fondo, "isin", None),
        "codigoMorningstar": getattr(fondo, "code", None),
    }

    try:
        identidad = fondo.dataPoint("name")
        if isinstance(identidad, list):
            identidad = identidad[0] if identidad else {}
        if isinstance(identidad, dict):
            for origen, destino in CAMPOS_IDENTIDAD.items():
                if identidad.get(origen):
                    salida[destino] = identidad[origen]
    except Exception:  # noqa: BLE001 - la cobertura varía por país y producto
        pass

    try:
        comisiones = fondo.investmentFee() or {}
        reales = comisiones.get("actualInvestmentFees") or {}
        estimadas = comisiones.get("estimatedInvestmentFees") or {}
        coste = _num(reales.get("ongoingCost"))
        if coste is None:
            coste = _num(estimadas.get("ongoingCost"))
        if coste is not None:
            salida["terPct"] = coste
    except Exception:  # noqa: BLE001
        pass

    try:
        mapa = fondo.allocationMap() or {}
        if mapa.get("categoryName"):
            salida["categoria"] = mapa["categoryName"]
        if mapa.get("indexName"):
            salida["indiceReferencia"] = mapa["indexName"]
    except Exception:  # noqa: BLE001
        pass

    return {k: v for k, v in salida.items() if v is not None}


def _normalizar(texto: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(texto or "").lower())


def es_el_mismo_fondo(datos: dict[str, Any], nombre: str | None) -> bool:
    """¿El fondo que halló Morningstar es el que se está mirando?

    Buscar por ticker puede devolver otro producto con un símbolo parecido; un
    dato de un fondo equivocado es peor que no tener dato, así que se exige que
    los nombres coincidan casi del todo.
    """
    a, b = _normalizar(datos.get("nombre")), _normalizar(nombre)
    if not a or not b:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= UMBRAL_NOMBRE


async def _buscar(
    modulo: Any, isin: str | None, ticker: str | None, nombre: str | None
) -> dict[str, Any]:
    if isin:
        return await asyncio.to_thread(_datos_sincronos, modulo, isin)

    # Sin ISIN se busca por ticker y, si no sirve, por nombre; cada resultado se
    # acepta solo si el nombre confirma que es el mismo fondo.
    for termino in dict.fromkeys(t for t in (ticker, nombre) if t):
        try:
            datos = await asyncio.to_thread(_datos_sincronos, modulo, termino)
        except Exception:  # noqa: BLE001 - «sin resultados» también lanza
            continue
        if datos and es_el_mismo_fondo(datos, nombre):
            return datos
    return {}


async def _consultar(
    isin: str | None, ticker: str | None, nombre: str | None
) -> dict[str, Any]:
    clave = f"morningstar:{(isin or '').upper()}:{(ticker or '').upper()}"

    async def cargar() -> dict[str, Any]:
        try:
            modulo = _cargar_mstarpy()
            return await asyncio.wait_for(
                _buscar(modulo, isin, ticker, nombre), timeout=TIMEOUT_CONSULTA
            )
        except Exception:  # noqa: BLE001 - fuente opcional, nunca debe romper
            log.warning(
                "Morningstar no devolvió datos para %s", isin or ticker, exc_info=True
            )
            return {}

    # Sin datos se reintenta a los pocos minutos y no a la hora: con una acción
    # Morningstar casi siempre sale vacío, pero tras un fallo pasajero no debe
    # quedarse la ficha sin TER ni categoría durante 60 minutos.
    return await cache.get_or_set(clave, TTL_DETAIL, cargar, ttl_vacio=TTL_VACIO)


#: Consultas en curso, para que dos peticiones simultáneas compartan una sola.
_en_curso: dict[str, asyncio.Task[dict[str, Any]]] = {}


async def datos_fondo(
    isin: str | None = None,
    *,
    ticker: str | None = None,
    nombre: str | None = None,
    esperar: float | None = None,
) -> dict[str, Any] | None:
    """Datos de Morningstar de un fondo o ETF.

    Devuelve `{}` si Morningstar no tiene datos y `None` si la consulta sigue en
    curso pasados `esperar` segundos (el resultado quedará en caché). Con un ISIN
    se busca directamente; sin él hacen falta `ticker` y `nombre` para poder
    confirmar que lo hallado es el mismo fondo.
    """
    isin = (isin or "").strip().upper() or None
    ticker = (ticker or "").strip() or None
    if isin is None and not (ticker and nombre):
        return {}

    clave = f"{isin or ''}:{(ticker or '').upper()}"
    tarea = _en_curso.get(clave)
    if tarea is None:
        tarea = asyncio.create_task(_consultar(isin, ticker, nombre))
        _en_curso[clave] = tarea
        tarea.add_done_callback(lambda _t, c=clave: _en_curso.pop(c, None))

    if esperar is None:
        return await tarea
    try:
        return await asyncio.wait_for(asyncio.shield(tarea), timeout=esperar)
    except asyncio.TimeoutError:
        return None
