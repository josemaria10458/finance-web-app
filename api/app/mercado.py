"""Datos de mercado con respaldo: Yahoo primero y, si no trae datos, otras fuentes.

El resto de la API llama a este módulo en vez de a `yahoo` directamente. Cada
dato devuelto lleva `fuente` (quién lo dio) y, si hubo que recurrir a un
respaldo, `avisos` con lo que falló antes, para que la app pueda decirle al
usuario de dónde sale lo que está viendo.

Orden de fuentes:

- **Cotización**: Yahoo → Börse Frankfurt (por ISIN) → Twelve Data (con clave)
  → CoinGecko (si es una cripto).
- **Histórico**: Yahoo → BCE (si es un par de divisas) → CoinGecko (cripto)
  → Twelve Data (con clave).
- **Tipo de cambio**: Yahoo → BCE.
- **ISIN → símbolo**: Yahoo → OpenFIGI.
- **Búsqueda**: Yahoo → OpenFIGI (si buscas un ISIN) → Twelve Data (con clave).

Dentro de Yahoo ya se reintenta por otro host y por `yfinance` (ver `yahoo.py`),
así que aquí «Yahoo falló» quiere decir que no hubo forma de obtenerlo de él.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from . import yahoo
from .cache import cache
from .config import FUENTES_RESPALDO, TTL_FX
from .fuentes import boerse_frankfurt, coingecko, frankfurter, openfigi, twelvedata
from .fuentes.base import FuenteError, es_isin
from .yahoo import YahooError

log = logging.getLogger(__name__)

YAHOO = "Yahoo Finance"

#: Par de divisas de Yahoo: `EURUSD=X`.
_PAR_DIVISAS = re.compile(r"^([A-Z]{3})([A-Z]{3})=X$")

#: Símbolos del OpenFIGI que se prueban, además del mejor, cuando Yahoo no
#: conocía el ISIN. Más allá de dos o tres no merece la pena: cada uno es una
#: consulta más.
MAX_ALTERNATIVAS = 2


class MercadoError(YahooError):
    """Ninguna fuente dio el dato. El mensaje enumera qué respondió cada una.

    Hereda de `YahooError` para que los `except YahooError` que ya había (en
    `main`, `cartera`, `valoracion`) sigan cubriendo también este caso.
    """


@dataclass
class Resolucion:
    """A qué símbolo corresponde un ISIN, y quién lo dijo."""

    isin: str
    simbolo: str | None = None
    nombre: str | None = None
    tipo: str | None = None
    fuente: str | None = None
    #: Otros símbolos probables del mismo ISIN (solo cuando lo resolvió OpenFIGI).
    alternativas: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# ISIN → símbolo
# --------------------------------------------------------------------------- #


async def resolver(isin: str) -> Resolucion:
    isin = isin.strip().upper()
    resolucion = Resolucion(isin=isin)

    try:
        encontrado = await yahoo.resolver_isin(isin)
    except YahooError as exc:
        resolucion.avisos.append(str(exc))
    else:
        if encontrado is not None:
            resolucion.simbolo = str(encontrado["simbolo"])
            resolucion.nombre = encontrado.get("nombre")
            resolucion.tipo = encontrado.get("tipo")
            resolucion.fuente = YAHOO
            return resolucion
        resolucion.avisos.append(f"{YAHOO} no reconoce el ISIN {isin}")

    if not FUENTES_RESPALDO:
        return resolucion

    try:
        candidatos = await openfigi.candidatos(isin)
    except FuenteError as exc:
        resolucion.avisos.append(str(exc))
        return resolucion

    ordenados = sorted(
        candidatos,
        key=lambda c: yahoo.puntuar_simbolo(c["simbolo"], c.get("tipo")),
        reverse=True,
    )
    if ordenados:
        mejor = ordenados[0]
        resolucion.simbolo = mejor["simbolo"]
        resolucion.nombre = mejor.get("nombre")
        resolucion.tipo = mejor.get("tipo")
        resolucion.fuente = openfigi.NOMBRE
        resolucion.alternativas = [c["simbolo"] for c in ordenados[1 : 1 + MAX_ALTERNATIVAS]]
    return resolucion


async def resolver_simbolo(identificador: str) -> str | None:
    """Símbolo de Yahoo de un ISIN o símbolo; `None` si no se pudo resolver."""
    identificador = identificador.strip()
    if es_isin(identificador):
        return (await resolver(identificador)).simbolo
    return identificador or None


# --------------------------------------------------------------------------- #
# Motor de respaldo
# --------------------------------------------------------------------------- #

Intento = tuple[str, Callable[[], Awaitable[dict[str, Any]]]]


async def _primero(
    intentos: list[Intento], avisos: list[str], vacio: str
) -> dict[str, Any]:
    """Prueba las fuentes en orden y devuelve la primera que responda."""
    fallos = list(avisos)
    # Si todas contestan «no lo conozco», el activo no existe (404); si alguna
    # falló por otra causa, el problema es de las fuentes y no del activo.
    no_existe = True
    for fuente, llamada in intentos:
        try:
            datos = await llamada()
        except (YahooError, FuenteError) as exc:
            no_existe = no_existe and exc.estado == 404
            fallos.append(f"{fuente}: {exc}" if fuente not in str(exc) else str(exc))
            continue
        # Probar varios símbolos repite el mismo motivo: se cuenta una sola vez.
        fallos = list(dict.fromkeys(fallos))
        if fuente != YAHOO:
            log.info("Se usó %s porque no hubo datos de Yahoo (%s)", fuente, "; ".join(fallos))
        resultado = {**datos, "fuente": fuente}
        if fallos:
            resultado["avisos"] = fallos
        return resultado
    raise MercadoError("; ".join(dict.fromkeys(fallos)) or vacio, 404 if no_existe else None)


def _intentos_respaldo(
    *,
    simbolos: list[str],
    isin: str | None,
    cotizacion_td: bool,
) -> list[Intento]:
    """Fuentes de cotización que siguen a Yahoo."""
    if not FUENTES_RESPALDO:
        return []
    intentos: list[Intento] = []
    if isin and boerse_frankfurt.disponible():
        intentos.append((boerse_frankfurt.NOMBRE, lambda: boerse_frankfurt.cotizacion(isin)))
    if cotizacion_td and twelvedata.disponible():
        for simbolo in simbolos:
            intentos.append((twelvedata.NOMBRE, lambda s=simbolo: twelvedata.cotizacion(s)))
    for simbolo in simbolos:
        if coingecko.es_par_cripto(simbolo):
            intentos.append((coingecko.NOMBRE, lambda s=simbolo: coingecko.cotizacion(s)))
    return intentos


# --------------------------------------------------------------------------- #
# Cotización
# --------------------------------------------------------------------------- #


async def cotizacion(identificador: str) -> dict[str, Any]:
    """Cotización de un ISIN o símbolo. Lanza `MercadoError` si ninguna fuente responde."""
    identificador = identificador.strip()
    isin = identificador.upper() if es_isin(identificador) else None

    resolucion: Resolucion | None = None
    if isin:
        resolucion = await resolver(isin)
        simbolo = resolucion.simbolo
        # Si Yahoo no conocía el ISIN, el ticker de OpenFIGI no está comprobado:
        # se prueban también sus alternativas antes de pasar a otra fuente.
        yahoo_simbolos = [simbolo, *resolucion.alternativas] if simbolo else []
        avisos = [] if simbolo else list(resolucion.avisos)
    else:
        simbolo = identificador or None
        yahoo_simbolos = [simbolo] if simbolo else []
        avisos = []

    intentos: list[Intento] = [
        (YAHOO, lambda s=s: yahoo.cotizacion(s)) for s in yahoo_simbolos
    ]
    intentos += _intentos_respaldo(
        simbolos=yahoo_simbolos[:1],
        isin=isin,
        cotizacion_td=True,
    )

    datos = await _primero(intentos, avisos, f"Sin cotización para {identificador}")

    # Con un ISIN, el símbolo que importa es el de Yahoo (lo usa la ficha y el
    # histórico), aunque el precio haya salido de otra fuente.
    if isin and simbolo:
        datos["simbolo"] = simbolo if datos["fuente"] != YAHOO else datos.get("simbolo", simbolo)
    elif isin:
        datos["simbolo"] = None

    if resolucion is not None:
        datos.setdefault("nombre", None)
        datos["nombre"] = datos["nombre"] or resolucion.nombre
        datos["tipo"] = datos.get("tipo") or resolucion.tipo
    return datos


# --------------------------------------------------------------------------- #
# Tipos de cambio
# --------------------------------------------------------------------------- #


async def tipo_cambio(desde: str, hasta: str) -> float | None:
    """Tipo de cambio `desde`→`hasta`: Yahoo y, si falla, el BCE."""
    desde, hasta = desde.upper(), hasta.upper()
    if not desde or not hasta or desde == hasta:
        return 1.0

    async def cargar() -> float | None:
        try:
            precio = (await yahoo.cotizacion(f"{desde}{hasta}=X")).get("precio")
            if precio:
                return precio
        except YahooError:
            pass
        if FUENTES_RESPALDO:
            try:
                return await frankfurter.tipo_cambio(desde, hasta)
            except FuenteError:
                pass
        return None

    # Un cambio que no se pudo obtener no se recuerda: se reintenta a la próxima.
    return await cache.get_or_set(
        f"fx:{desde}{hasta}", TTL_FX, cargar, guardar_si=lambda v: v is not None
    )


async def convertir(importe: float | None, desde: str | None, hasta: str) -> float | None:
    if importe is None or not desde:
        return None
    desde = desde.upper()
    if desde == hasta.upper():
        return importe
    # Algunas plazas cotizan en subunidades (peniques, céntimos).
    if desde in ("GBP0", "GBX", "GBP PENCE"):
        desde = "GBP"
        importe = importe / 100
    tasa = await tipo_cambio(desde, hasta)
    if tasa is None:
        return None
    return importe * tasa


# --------------------------------------------------------------------------- #
# Histórico
# --------------------------------------------------------------------------- #


async def _historico(
    identificador: str,
    *,
    rango: str | None = None,
    desde: str | None = None,
) -> dict[str, Any]:
    """Serie de cierres. Con `rango` usa ventanas de Yahoo; con `desde`, fechas exactas."""
    identificador = identificador.strip()
    isin = identificador.upper() if es_isin(identificador) else None

    avisos: list[str] = []
    if isin:
        resolucion = await resolver(isin)
        simbolos = [resolucion.simbolo, *resolucion.alternativas] if resolucion.simbolo else []
        if not simbolos:
            avisos = list(resolucion.avisos)
    else:
        simbolos = [identificador] if identificador else []

    def _yahoo(simbolo: str) -> Callable[[], Awaitable[dict[str, Any]]]:
        if desde is not None:
            return lambda: yahoo.historico_desde(simbolo, desde)
        return lambda: yahoo.historico(simbolo, rango or "1y")

    intentos: list[Intento] = [(YAHOO, _yahoo(s)) for s in simbolos]

    if FUENTES_RESPALDO:
        for simbolo in simbolos[:1]:
            par = _PAR_DIVISAS.match(simbolo.upper())
            if par:
                origen, destino = par.groups()
                if desde is not None:
                    intentos.append(
                        (frankfurter.NOMBRE, lambda o=origen, d=destino: frankfurter.serie_desde(o, d, desde))
                    )
                else:
                    intentos.append(
                        (frankfurter.NOMBRE, lambda o=origen, d=destino: frankfurter.serie(o, d, rango or "1y"))
                    )
            if coingecko.es_par_cripto(simbolo):
                if desde is not None:
                    intentos.append((coingecko.NOMBRE, lambda s=simbolo: coingecko.historico_desde(s, desde)))
                else:
                    intentos.append((coingecko.NOMBRE, lambda s=simbolo: coingecko.historico(s, rango or "1y")))
            if twelvedata.disponible():
                if desde is not None:
                    intentos.append((twelvedata.NOMBRE, lambda s=simbolo: twelvedata.historico_desde(s, desde)))
                else:
                    intentos.append((twelvedata.NOMBRE, lambda s=simbolo: twelvedata.historico(s, rango or "1y")))

    return await _primero(intentos, avisos, f"Sin histórico para {identificador}")


async def historico(identificador: str, rango: str = "1y") -> dict[str, Any]:
    return await _historico(identificador, rango=rango)


async def historico_desde(identificador: str, desde: str) -> dict[str, Any]:
    return await _historico(identificador, desde=desde)


# --------------------------------------------------------------------------- #
# Búsqueda
# --------------------------------------------------------------------------- #


def _resultado_de_figi(candidato: dict[str, Any]) -> dict[str, Any]:
    return {
        "simbolo": candidato["simbolo"],
        "nombre": candidato.get("nombre") or candidato["simbolo"],
        "tipo": candidato.get("tipo"),
        "tipoTexto": candidato.get("tipo"),
        "mercado": candidato.get("mercado"),
        "moneda": None,
    }


async def buscar(termino: str, limite: int = 15) -> tuple[list[dict[str, Any]], str]:
    """Búsqueda por ISIN, ticker o nombre. Devuelve (resultados, fuente)."""
    termino = termino.strip()
    avisos: list[str] = []
    yahoo_cayo = False

    try:
        resultados = await yahoo.buscar(termino, limite)
        if resultados:
            return resultados, YAHOO
        avisos.append(f"{YAHOO} no encontró resultados")
    except YahooError as exc:
        yahoo_cayo = True
        avisos.append(str(exc))

    if FUENTES_RESPALDO:
        if es_isin(termino):
            try:
                candidatos = await openfigi.candidatos(termino)
            except FuenteError as exc:
                avisos.append(str(exc))
            else:
                candidatos = [c for c in candidatos if c.get("tipo")]
                candidatos.sort(
                    key=lambda c: yahoo.puntuar_simbolo(c["simbolo"], c.get("tipo")),
                    reverse=True,
                )
                if candidatos:
                    return [_resultado_de_figi(c) for c in candidatos[:limite]], openfigi.NOMBRE
        if twelvedata.disponible():
            try:
                resultados = await twelvedata.buscar(termino, limite)
            except FuenteError as exc:
                avisos.append(str(exc))
            else:
                if resultados:
                    return resultados, twelvedata.NOMBRE

    if yahoo_cayo:
        raise MercadoError("; ".join(avisos))
    return [], YAHOO
