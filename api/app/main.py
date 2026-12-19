"""API de mercado para la app de finanzas.

Expone datos de Yahoo Finance y Morningstar (y, opcionalmente, la cartera real de
Trade Republic) para que el frontend Angular —que es estático y está publicado en
GitHub Pages— pueda consultarlos sin chocar con CORS. Cuando Yahoo no trae datos
se recurre a otras fuentes (ver `mercado.py`).
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import analisis_ia, cartera, mercado, morningstar, trade_republic, valoracion, yahoo
from .analisis_ia import AnalisisError
from .cartera import CarteraError
from .config import (
    BASE_CURRENCY,
    CORS_ORIGINS,
    FUENTES_RESPALDO,
    MORNINGSTAR_ESPERA,
    TR_ENABLED,
)
from .fuentes import base as fuentes_base
from .fuentes import boerse_frankfurt, twelvedata
from .fuentes.base import es_isin
from .trade_republic import TradeRepublicError
from .valoracion import ValoracionError
from .yahoo import YahooError


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await yahoo.close_client()
    await fuentes_base.close_client()


def _estado_http(exc: YahooError) -> int:
    """404 si ninguna fuente conoce el activo; 502 si fallaron las fuentes."""
    return 404 if exc.estado == 404 else 502


app = FastAPI(
    title="Finanzas · API de mercado",
    description="Cotizaciones, fichas de fondos/ETFs y cartera de Trade Republic.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "divisaBase": BASE_CURRENCY,
        "tradeRepublic": TR_ENABLED,
        "analisisIa": analisis_ia.configurado(),
        # Fuentes a las que se recurre cuando Yahoo no trae datos.
        "respaldo": {
            "activo": FUENTES_RESPALDO,
            "boerseFrankfurt": FUENTES_RESPALDO and boerse_frankfurt.disponible(),
            "twelveData": FUENTES_RESPALDO and twelvedata.disponible(),
            "openFigi": FUENTES_RESPALDO,
            "bce": FUENTES_RESPALDO,
            "coinGecko": FUENTES_RESPALDO,
        },
    }


# --------------------------------------------------------------------------- #
# Mercado
# --------------------------------------------------------------------------- #


@app.get("/search")
async def search(
    q: str = Query(min_length=2, description="ISIN, ticker o nombre"),
    limite: int = Query(15, ge=1, le=30),
) -> dict[str, Any]:
    try:
        resultados, fuente = await mercado.buscar(q, limite)
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc
    return {"resultados": resultados, "fuente": fuente}


async def _cotizacion_en_base(identificador: str) -> dict[str, Any]:
    """Cotización de un ISIN o símbolo, con el precio también en la divisa base.

    Prueba Yahoo y, si no hay datos, las fuentes de respaldo. `fuente` dice cuál
    respondió y `avisos` lo que falló antes.
    """
    identificador = identificador.strip()
    isin = identificador if es_isin(identificador) else None

    try:
        quote = await mercado.cotizacion(identificador)
    except YahooError as exc:
        return {
            "id": identificador,
            "isin": isin,
            "simbolo": None if isin else identificador,
            "precio": None,
            "precioBase": None,
            "moneda": None,
            "divisaBase": BASE_CURRENCY,
            "variacionDiaPct": None,
            "error": str(exc),
        }

    precio_base = await mercado.convertir(
        quote.get("precio"), quote.get("moneda"), BASE_CURRENCY
    )

    salida = {
        "id": identificador,
        "isin": isin,
        "simbolo": quote.get("simbolo"),
        "nombre": quote.get("nombre"),
        "precio": quote.get("precio"),
        "precioBase": precio_base,
        "moneda": quote.get("moneda"),
        "divisaBase": BASE_CURRENCY,
        "cierreAnterior": quote.get("cierreAnterior"),
        "variacionDiaPct": quote.get("variacionDiaPct"),
        "mercado": quote.get("mercado"),
        "tipo": quote.get("tipo"),
        "actualizado": quote.get("actualizado"),
        "fuente": quote.get("fuente"),
    }
    if quote.get("avisos"):
        salida["avisos"] = quote["avisos"]
    return salida


@app.get("/quotes")
async def quotes(
    ids: str = Query(
        description="ISINs o símbolos separados por coma (máx. 50)",
        examples=["IE00B4L5Y983,US08975B1098"],
    ),
) -> dict[str, Any]:
    identificadores = [i.strip() for i in ids.split(",") if i.strip()][:50]
    if not identificadores:
        raise HTTPException(status_code=400, detail="Sin identificadores")

    resultados = await asyncio.gather(
        *(_cotizacion_en_base(i) for i in identificadores),
        return_exceptions=True,
    )

    salida = []
    for identificador, resultado in zip(identificadores, resultados):
        if isinstance(resultado, BaseException):
            salida.append(
                {
                    "id": identificador,
                    "simbolo": None,
                    "precio": None,
                    "precioBase": None,
                    "divisaBase": BASE_CURRENCY,
                    "error": "No se pudo obtener la cotización",
                }
            )
        else:
            salida.append(resultado)

    return {"divisaBase": BASE_CURRENCY, "cotizaciones": salida}


@app.get("/history/{identificador}")
async def history(
    identificador: str,
    rango: str = Query("1y", description="1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, max"),
) -> dict[str, Any]:
    try:
        return await mercado.historico(identificador.strip(), rango)
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc


@app.get("/fx/series")
async def fx_series(
    desde: str = Query(min_length=3, max_length=3),
    hasta: str = Query(min_length=3, max_length=3),
    rango: str = Query("10y"),
) -> dict[str, Any]:
    """Serie diaria de un par de divisas.

    La usa la cartera para convertir el coste de cada compra con el cambio que
    había en su fecha, en vez de aplicar el de hoy a operaciones antiguas.
    """
    desde = desde.upper()
    hasta = hasta.upper()
    if desde == hasta:
        return {"simbolo": f"{desde}{hasta}", "moneda": hasta, "rango": rango, "puntos": []}

    try:
        return await mercado.historico(f"{desde}{hasta}=X", rango)
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc


@app.get("/instrument/{identificador}")
async def instrument(identificador: str) -> dict[str, Any]:
    """Ficha completa: cotización + datos de Yahoo + datos de Morningstar.

    Si Yahoo no tiene el activo o no devuelve su ficha, se completa con otras
    fuentes. `fuentes` y `avisos` cuentan de dónde sale cada parte, para que la
    pantalla pueda decirlo en lugar de mostrar huecos sin explicación.
    """
    identificador = identificador.strip()
    isin = identificador.upper() if es_isin(identificador) else None

    simbolo: str | None = identificador
    if isin:
        simbolo = (await mercado.resolver(isin)).simbolo

    cotizacion = await _cotizacion_en_base(identificador)
    if cotizacion.get("error") and not cotizacion.get("simbolo") and not simbolo:
        raise HTTPException(status_code=404, detail="Activo no encontrado")
    simbolo = simbolo or cotizacion.get("simbolo")

    # El tipo y el nombre salen de la cotización (que ya los completa con OpenFIGI
    # si Yahoo no los daba), así la ficha de Yahoo y Morningstar, que son lentas
    # e independientes, pueden pedirse a la vez.
    nombre = cotizacion.get("nombre")
    es_fondo = cotizacion.get("tipo") in ("ETF", "MUTUALFUND")

    # Morningstar solo cubre fondos y ETFs. Con un ISIN se consulta siempre (como
    # antes); con un símbolo, solo si es un fondo y hay nombre con el que
    # confirmar que lo hallado es el mismo.
    async def _morningstar() -> dict[str, Any] | None:
        if not (isin or (es_fondo and simbolo)):
            return {}
        ticker = simbolo.rsplit(".", 1)[0] if simbolo else None
        return await morningstar.datos_fondo(
            isin, ticker=ticker, nombre=nombre, esperar=MORNINGSTAR_ESPERA
        )

    ficha_yahoo, datos_ms = await asyncio.gather(
        yahoo.ficha(simbolo) if simbolo else _sin_ficha(),
        _morningstar(),
    )
    es_fondo = es_fondo or ficha_yahoo.get("tipo") in ("ETF", "MUTUALFUND")

    isin = isin or (datos_ms or {}).get("isin")

    ficha_ok = yahoo.ficha_con_datos(ficha_yahoo)
    avisos: list[str] = []
    if cotizacion.get("fuente") not in (None, mercado.YAHOO):
        avisos.append(
            f"Yahoo Finance no tenía cotización de este activo: el precio viene de {cotizacion['fuente']}."
        )
    elif cotizacion.get("error"):
        avisos.append("No se pudo obtener la cotización en ninguna fuente.")
    if not ficha_ok:
        avisos.append(
            "Yahoo Finance no devolvió la ficha del activo (composición, rentabilidades, comisiones)."
        )
    if datos_ms is None:
        estado_ms = "pendiente"
        avisos.append(
            "Morningstar tarda en responder: el TER, la categoría y el índice pueden aparecer en unos segundos."
        )
    elif datos_ms:
        estado_ms = "ok"
    elif isin or es_fondo:
        estado_ms = "sin datos"
        avisos.append("Morningstar no tiene datos de este fondo.")
    else:
        estado_ms = "no aplica"

    return {
        "simbolo": simbolo or identificador,
        "isin": isin,
        "cotizacion": cotizacion,
        "yahoo": ficha_yahoo,
        "morningstar": datos_ms or {},
        "fuentes": {
            "cotizacion": cotizacion.get("fuente"),
            "ficha": mercado.YAHOO if ficha_ok else None,
            "morningstar": estado_ms,
        },
        "avisos": avisos,
    }


async def _sin_ficha() -> dict[str, Any]:
    return yahoo.ficha_vacia()


async def _simbolo_o_404(identificador: str) -> str:
    """Símbolo de Yahoo de un ISIN o símbolo, o 404 si ninguna fuente lo conoce."""
    simbolo = await mercado.resolver_simbolo(identificador)
    if simbolo is None:
        raise HTTPException(status_code=404, detail="Activo no encontrado")
    return simbolo


@app.get("/valuation/{identificador}")
async def valuation(identificador: str) -> dict[str, Any]:
    """Cuentas, ratios y supuestos para valorar una acción por múltiplos."""
    simbolo = await _simbolo_o_404(identificador)

    try:
        return await valoracion.analisis(simbolo)
    except ValoracionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc


@app.post("/analysis/{identificador}")
async def analysis(identificador: str) -> dict[str, Any]:
    """Análisis de una acción con ChatGPT.

    Es POST porque cada llamada nueva cuesta dinero: así ningún navegador ni
    proxy la repite por su cuenta. El prompt lo arma el servidor; aquí solo
    llega el activo.
    """
    try:
        analisis_ia.exigir_configuracion()
        simbolo = await _simbolo_o_404(identificador)
        return await analisis_ia.analizar(simbolo)
    except AnalisisError as exc:
        raise HTTPException(status_code=exc.estado, detail=str(exc)) from exc
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc


class LoteRequest(BaseModel):
    id: str = Field(description="ISIN o símbolo de Yahoo del activo")
    fecha: str = Field(description="Fecha de la compra, yyyy-mm-dd")
    acciones: float


class CarteraHistoryRequest(BaseModel):
    lotes: list[LoteRequest]
    rango: str = "1y"


@app.post("/portfolio/history")
async def portfolio_history(body: CarteraHistoryRequest) -> dict[str, Any]:
    """Evolución de la cartera junto a los índices, todo en base 100.

    Recibe las compras porque el servidor no guarda nada del usuario: la cartera
    vive en el navegador y se manda solo lo necesario para hacer el cálculo.
    """
    try:
        return await cartera.historico_comparado(
            [lote.model_dump() for lote in body.lotes], rango=body.rango
        )
    except CarteraError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except YahooError as exc:
        raise HTTPException(status_code=_estado_http(exc), detail=str(exc)) from exc


# --------------------------------------------------------------------------- #
# Trade Republic (opcional)
# --------------------------------------------------------------------------- #


class LoginRequest(BaseModel):
    telefono: str = Field(description="Con prefijo internacional, p. ej. +34600111222")
    pin: str


class ConfirmRequest(BaseModel):
    sessionId: str
    codigo: str | None = None


class SessionRequest(BaseModel):
    sessionId: str


def _exigir_tr() -> None:
    if not TR_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="La conexión con Trade Republic está desactivada en este servidor.",
        )


@app.post("/tr/login")
async def tr_login(body: LoginRequest) -> dict[str, Any]:
    _exigir_tr()
    try:
        return await trade_republic.iniciar_sesion(body.telefono, body.pin)
    except TradeRepublicError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tr/confirm")
async def tr_confirm(body: ConfirmRequest) -> dict[str, Any]:
    _exigir_tr()
    try:
        return await trade_republic.confirmar_sesion(body.sessionId, body.codigo)
    except TradeRepublicError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tr/status")
async def tr_status(body: SessionRequest) -> dict[str, Any]:
    """Estado del login. El frontend lo consulta mientras se aprueba en el móvil."""
    _exigir_tr()
    try:
        return await trade_republic.estado_sesion(body.sessionId)
    except TradeRepublicError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/tr/logout")
async def tr_logout(body: SessionRequest) -> dict[str, Any]:
    return await trade_republic.cerrar_sesion(body.sessionId)


@app.post("/tr/portfolio")
async def tr_portfolio(body: SessionRequest) -> dict[str, Any]:
    _exigir_tr()
    try:
        datos = await trade_republic.cartera(body.sessionId)
    except TradeRepublicError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Trade Republic da el coste en la divisa de la cuenta (euros) mientras que
    # las cotizaciones llegan en la divisa base, así que hay que igualarlas o la
    # plusvalía saldría de restar dos monedas distintas. Su export no trae la
    # fecha de cada compra, por lo que solo se puede aplicar el cambio de hoy.
    divisa_cuenta = next(
        (c["moneda"] for c in datos["efectivo"] if c.get("moneda")), "EUR"
    )
    cambio = 1.0
    if divisa_cuenta != BASE_CURRENCY:
        cambio = await mercado.tipo_cambio(divisa_cuenta, BASE_CURRENCY) or 1.0
        for posicion in datos["posiciones"]:
            for campo in ("precioMedio", "costeTotal"):
                if posicion.get(campo) is not None:
                    posicion[campo] *= cambio

    isins = [p["isin"] for p in datos["posiciones"] if p.get("isin")]
    cotizaciones: dict[str, Any] = {}
    if isins:
        resultados = await asyncio.gather(
            *(_cotizacion_en_base(i) for i in isins), return_exceptions=True
        )
        for isin, resultado in zip(isins, resultados):
            if not isinstance(resultado, BaseException):
                cotizaciones[isin] = resultado

    for posicion in datos["posiciones"]:
        cotizacion = cotizaciones.get(posicion.get("isin") or "")
        precio = (cotizacion or {}).get("precioBase")
        posicion["precioActual"] = precio
        posicion["simbolo"] = (cotizacion or {}).get("simbolo")
        posicion["variacionDiaPct"] = (cotizacion or {}).get("variacionDiaPct")
        acciones = posicion.get("acciones")
        if precio is not None and acciones is not None:
            posicion["valorMercado"] = precio * acciones
            if posicion.get("costeTotal") is not None:
                posicion["plusvalia"] = posicion["valorMercado"] - posicion["costeTotal"]
        else:
            posicion["valorMercado"] = None
            posicion["plusvalia"] = None

    datos["divisaBase"] = BASE_CURRENCY
    datos["divisaCuenta"] = divisa_cuenta
    datos["cambioAplicado"] = cambio
    return datos
