"""API de mercado para la app de finanzas.

Expone datos de Yahoo Finance y Morningstar (y, opcionalmente, la cartera real de
Trade Republic) para que el frontend Angular —que es estático y está publicado en
GitHub Pages— pueda consultarlos sin chocar con CORS.
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import analisis_ia, cartera, morningstar, trade_republic, valoracion, yahoo
from .analisis_ia import AnalisisError
from .cartera import CarteraError
from .config import BASE_CURRENCY, CORS_ORIGINS, TR_ENABLED
from .trade_republic import TradeRepublicError
from .valoracion import ValoracionError
from .yahoo import YahooError


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await yahoo.close_client()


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
        return {"resultados": await yahoo.buscar(q, limite)}
    except YahooError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


async def _cotizacion_en_base(identificador: str) -> dict[str, Any]:
    """Cotización de un ISIN o símbolo, con el precio también en la divisa base."""
    identificador = identificador.strip()
    simbolo = identificador
    nombre_resuelto: str | None = None

    # Un ISIN tiene 12 caracteres alfanuméricos y no sirve como símbolo de Yahoo.
    if len(identificador) == 12 and identificador[:2].isalpha():
        resuelto = await yahoo.resolver_isin(identificador)
        if resuelto is None:
            return {
                "id": identificador,
                "isin": identificador,
                "simbolo": None,
                "precio": None,
                "precioBase": None,
                "moneda": None,
                "divisaBase": BASE_CURRENCY,
                "variacionDiaPct": None,
                "error": "No se encontró el activo en Yahoo Finance",
            }
        simbolo = str(resuelto["simbolo"])
        nombre_resuelto = resuelto.get("nombre")

    try:
        quote = await yahoo.cotizacion(simbolo)
    except YahooError as exc:
        return {
            "id": identificador,
            "isin": identificador if identificador != simbolo else None,
            "simbolo": simbolo,
            "precio": None,
            "precioBase": None,
            "moneda": None,
            "divisaBase": BASE_CURRENCY,
            "variacionDiaPct": None,
            "error": str(exc),
        }

    precio_base = await yahoo.convertir(
        quote.get("precio"), quote.get("moneda"), BASE_CURRENCY
    )

    return {
        "id": identificador,
        "isin": identificador if identificador != simbolo else None,
        "simbolo": quote.get("simbolo"),
        "nombre": quote.get("nombre") or nombre_resuelto,
        "precio": quote.get("precio"),
        "precioBase": precio_base,
        "moneda": quote.get("moneda"),
        "divisaBase": BASE_CURRENCY,
        "cierreAnterior": quote.get("cierreAnterior"),
        "variacionDiaPct": quote.get("variacionDiaPct"),
        "mercado": quote.get("mercado"),
        "tipo": quote.get("tipo"),
        "actualizado": quote.get("actualizado"),
    }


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
    simbolo = identificador
    if len(identificador) == 12 and identificador[:2].isalpha():
        resuelto = await yahoo.resolver_isin(identificador)
        if resuelto is None:
            raise HTTPException(status_code=404, detail="Activo no encontrado")
        simbolo = str(resuelto["simbolo"])

    try:
        return await yahoo.historico(simbolo, rango)
    except YahooError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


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
        return await yahoo.historico(f"{desde}{hasta}=X", rango)
    except YahooError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/instrument/{identificador}")
async def instrument(identificador: str) -> dict[str, Any]:
    """Ficha completa: cotización + datos de Yahoo + datos de Morningstar."""
    identificador = identificador.strip()
    isin: str | None = None
    simbolo = identificador

    if len(identificador) == 12 and identificador[:2].isalpha():
        isin = identificador.upper()
        resuelto = await yahoo.resolver_isin(isin)
        if resuelto is None:
            raise HTTPException(status_code=404, detail="Activo no encontrado")
        simbolo = str(resuelto["simbolo"])

    cotizacion, ficha_yahoo, datos_ms = await asyncio.gather(
        _cotizacion_en_base(simbolo),
        yahoo.ficha(simbolo),
        morningstar.datos_fondo(isin) if isin else _vacio(),
    )

    if isin is None:
        # Con un símbolo suelto, Morningstar se consulta por el ISIN que devuelva Yahoo.
        isin = ficha_yahoo.get("isin")

    return {
        "simbolo": simbolo,
        "isin": isin,
        "cotizacion": cotizacion,
        "yahoo": ficha_yahoo,
        "morningstar": datos_ms,
    }


async def _vacio() -> dict[str, Any]:
    return {}


@app.get("/valuation/{identificador}")
async def valuation(identificador: str) -> dict[str, Any]:
    """Cuentas, ratios y supuestos para valorar una acción por múltiplos."""
    identificador = identificador.strip()
    simbolo = identificador
    if len(identificador) == 12 and identificador[:2].isalpha():
        resuelto = await yahoo.resolver_isin(identificador.upper())
        if resuelto is None:
            raise HTTPException(status_code=404, detail="Activo no encontrado")
        simbolo = str(resuelto["simbolo"])

    try:
        return await valoracion.analisis(simbolo)
    except ValoracionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except YahooError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/analysis/{identificador}")
async def analysis(identificador: str) -> dict[str, Any]:
    """Análisis de una acción con ChatGPT.

    Es POST porque cada llamada nueva cuesta dinero: así ningún navegador ni
    proxy la repite por su cuenta. El prompt lo arma el servidor; aquí solo
    llega el activo.
    """
    try:
        analisis_ia.exigir_configuracion()
        identificador = identificador.strip()
        simbolo = identificador
        if len(identificador) == 12 and identificador[:2].isalpha():
            resuelto = await yahoo.resolver_isin(identificador.upper())
            if resuelto is None:
                raise HTTPException(status_code=404, detail="Activo no encontrado")
            simbolo = str(resuelto["simbolo"])

        return await analisis_ia.analizar(simbolo)
    except AnalisisError as exc:
        raise HTTPException(status_code=exc.estado, detail=str(exc)) from exc
    except YahooError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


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
        raise HTTPException(status_code=502, detail=str(exc)) from exc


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
        cambio = await yahoo.tipo_cambio(divisa_cuenta, BASE_CURRENCY) or 1.0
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
