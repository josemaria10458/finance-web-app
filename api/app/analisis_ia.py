"""Análisis de una acción con ChatGPT (API de OpenAI).

El navegador solo manda el símbolo. El prompt se construye aquí por dos razones:
la clave de OpenAI no puede salir del servidor, y así el endpoint no sirve de
pasarela para hacer preguntas libres a OpenAI con el crédito de quien despliega
la API.

El prompt pide investigar (informes anuales, consenso, precio reciente), algo que
el modelo solo puede hacer si busca en internet. Por eso se usa la Responses API
con la herramienta `web_search`, que además devuelve las fuentes consultadas.
Cada análisis puede tardar varios minutos.

El prompt vive en `prompts/analisis.md` y se envía a OpenAI como un archivo .md
adjunto. Para cambiar lo que se le pide al modelo basta con editar ese fichero.
"""

import base64
import logging
import re
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from . import mercado
from .cache import cache
from .config import (
    ANALISIS_MAX_HORA,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    OPENAI_PROMPT_COMO_ARCHIVO,
    OPENAI_TIMEOUT,
    OPENAI_WEB_SEARCH,
    TTL_ANALISIS,
)

log = logging.getLogger(__name__)

#: Plantilla del prompt. `[EMPRESA]` y `[TICKER]` se sustituyen por los de la
#: acción que se analiza. Se lee una vez al arrancar el servidor.
RUTA_PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "analisis.md"
PROMPT_ANALISIS = RUTA_PROMPT.read_text(encoding="utf-8").strip()

#: Lo único que se escribe en el mensaje cuando el prompt va como archivo adjunto.
AVISO_ARCHIVO = (
    "Realiza lo que pide el archivo adjunto «{archivo}». Contiene las instrucciones "
    "completas del encargo: síguelas al pie de la letra."
)

_SIMBOLO_VALIDO = re.compile(r"^[A-Za-z0-9.\-=^]{1,20}$")
_MAX_FUENTES = 40


class AnalisisError(RuntimeError):
    """Fallo del análisis, con el código HTTP con el que se debe responder."""

    def __init__(self, mensaje: str, estado: int = 502) -> None:
        super().__init__(mensaje)
        self.estado = estado


def configurado() -> bool:
    return bool(OPENAI_API_KEY and OPENAI_MODEL)


def exigir_configuracion() -> None:
    if not configurado():
        raise AnalisisError(
            "El análisis con ChatGPT no está configurado en el servidor: faltan "
            "las variables de entorno OPENAI_API_KEY y OPENAI_MODEL.",
            503,
        )


# --------------------------------------------------------------------------- #
# Límite de uso
# --------------------------------------------------------------------------- #

_llamadas: deque[float] = deque()


def _reservar_cupo() -> None:
    """Cuenta una llamada a OpenAI o falla si ya se gastó el cupo de la hora.

    Es global y no por IP: detrás del proxy de Render la IP del cliente solo se
    sabe por una cabecera que cualquiera puede falsificar.
    """
    ahora = time.monotonic()
    while _llamadas and ahora - _llamadas[0] > 3600:
        _llamadas.popleft()
    if len(_llamadas) >= ANALISIS_MAX_HORA:
        raise AnalisisError(
            "Se alcanzó el límite de análisis por hora del servidor. "
            "Inténtalo de nuevo en un rato.",
            429,
        )
    _llamadas.append(ahora)


# --------------------------------------------------------------------------- #
# Construcción del prompt
# --------------------------------------------------------------------------- #


def construir_prompt(simbolo: str, cotizacion: dict[str, Any]) -> tuple[str, str]:
    """Devuelve `(nombre, prompt)` con los datos de la acción rellenados."""
    nombre = str(cotizacion.get("nombre") or simbolo.upper())
    ticker = simbolo.upper()

    prompt = PROMPT_ANALISIS.replace("[EMPRESA]", nombre).replace("[TICKER]", ticker)

    # Lo que sabe la aplicación: sirve para identificar sin ambigüedad el valor
    # (un mismo ticker existe en varias bolsas) y como precio de contraste.
    referencia = [
        f"- Empresa: {nombre}",
        f"- Ticker en Yahoo Finance: {ticker}",
    ]
    if cotizacion.get("mercado"):
        referencia.append(f"- Mercado: {cotizacion['mercado']}")
    precio = cotizacion.get("precio")
    if precio is not None:
        fecha = ""
        if cotizacion.get("actualizado"):
            dia = datetime.fromtimestamp(cotizacion["actualizado"], tz=timezone.utc)
            fecha = f" a fecha {dia:%d/%m/%Y}"
        moneda = cotizacion.get("moneda") or ""
        referencia.append(
            f"- Última cotización según Yahoo Finance: {precio:.2f} {moneda}{fecha} "
            "(puede llevar retraso; contrástala con la que encuentres)"
        )

    return nombre, prompt + "\n\n## DATOS DE REFERENCIA DE LA APLICACIÓN\n\n" + "\n".join(referencia)


def nombre_archivo(simbolo: str) -> str:
    """Nombre del `.md` adjunto, con el ticker limpio de caracteres raros."""
    return f"analisis-{re.sub(r'[^A-Za-z0-9._-]', '_', simbolo.upper())}.md"


def construir_entrada(simbolo: str, prompt: str) -> str | list[dict[str, Any]]:
    """Valor del campo `input`: el prompt como archivo .md, o como texto si se desactiva."""
    if not OPENAI_PROMPT_COMO_ARCHIVO:
        return prompt

    archivo = nombre_archivo(simbolo)
    contenido = base64.b64encode(prompt.encode("utf-8")).decode("ascii")
    return [
        {
            "role": "user",
            "content": [
                {
                    "type": "input_file",
                    "filename": archivo,
                    "file_data": f"data:text/markdown;base64,{contenido}",
                },
                {"type": "input_text", "text": AVISO_ARCHIVO.format(archivo=archivo)},
            ],
        }
    ]


# --------------------------------------------------------------------------- #
# Llamada a OpenAI
# --------------------------------------------------------------------------- #


def _motivo_http(respuesta: httpx.Response) -> AnalisisError:
    """Traduce un error de OpenAI a un mensaje que no exponga la clave."""
    estado = respuesta.status_code
    try:
        detalle = str(respuesta.json().get("error", {}).get("message", ""))[:300]
    except ValueError:
        detalle = respuesta.text[:300]
    detalle = detalle.replace(OPENAI_API_KEY, "***") if OPENAI_API_KEY else detalle
    # En un 401 OpenAI cita parte de la clave en el mensaje: ni al cliente ni al log.
    if estado in (401, 403):
        log.warning("OpenAI respondió %s (clave rechazada)", estado)
    else:
        log.warning("OpenAI respondió %s: %s", estado, detalle)

    if estado in (401, 403):
        return AnalisisError(
            "OpenAI rechazó la clave configurada en el servidor (OPENAI_API_KEY): "
            "no es válida o no tiene permisos."
        )
    if estado == 404:
        return AnalisisError(
            f"OpenAI no encuentra el modelo «{OPENAI_MODEL}». Revisa OPENAI_MODEL "
            "en el servidor."
        )
    if estado == 429:
        return AnalisisError(
            "OpenAI rechazó la petición por límite de uso o por falta de saldo "
            "en la cuenta.",
            429,
        )
    if estado == 400:
        # Aquí cae, entre otros, un modelo que no admite la búsqueda web.
        return AnalisisError(
            f"OpenAI rechazó la petición: {detalle or 'solicitud no válida'}"
        )
    return AnalisisError(f"OpenAI no está disponible ahora mismo (error {estado}).")


def _leer_respuesta(datos: dict[str, Any]) -> tuple[str, list[dict[str, str]], bool]:
    """Texto, fuentes y si quedó cortado, a partir de una respuesta de la API."""
    if datos.get("status") == "failed":
        log.warning("OpenAI no completó la respuesta: %s", datos.get("error"))
        raise AnalisisError("OpenAI no pudo completar el análisis.")

    textos: list[str] = []
    fuentes: dict[str, str] = {}
    for item in datos.get("output") or []:
        if item.get("type") != "message":
            continue
        for parte in item.get("content") or []:
            if parte.get("type") != "output_text":
                continue
            textos.append(str(parte.get("text") or ""))
            for nota in parte.get("annotations") or []:
                url = str(nota.get("url") or "")
                # Solo enlaces http(s): se muestran como enlaces en la página.
                if nota.get("type") == "url_citation" and url.startswith(("http://", "https://")):
                    fuentes.setdefault(url, str(nota.get("title") or url))

    texto = "\n\n".join(t for t in textos if t.strip()).strip()
    if not texto:
        raise AnalisisError("OpenAI no devolvió ningún texto para este análisis.")

    lista = [{"titulo": t, "url": u} for u, t in list(fuentes.items())[:_MAX_FUENTES]]
    return texto, lista, datos.get("status") == "incomplete"


async def _preguntar(
    entrada: str | list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]], bool]:
    cuerpo: dict[str, Any] = {
        "model": OPENAI_MODEL,
        "input": entrada,
        # El resultado se guarda en la caché de esta API; OpenAI no necesita conservarlo.
        "store": False,
    }
    if OPENAI_WEB_SEARCH:
        cuerpo["tools"] = [{"type": "web_search"}]

    # Cliente propio: el de Yahoo lleva cabeceras de navegador y la clave no debe
    # viajar por él.
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(OPENAI_TIMEOUT, connect=10.0)
        ) as cliente:
            respuesta = await cliente.post(
                f"{OPENAI_BASE_URL.rstrip('/')}/responses",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                json=cuerpo,
            )
    except httpx.TimeoutException as exc:
        raise AnalisisError(
            "OpenAI tardó demasiado en responder. Inténtalo de nuevo.", 504
        ) from exc
    except httpx.HTTPError as exc:
        raise AnalisisError("No se pudo contactar con OpenAI.") from exc

    if respuesta.status_code != 200:
        raise _motivo_http(respuesta)

    try:
        return _leer_respuesta(respuesta.json())
    except (AttributeError, TypeError, ValueError) as exc:
        raise AnalisisError("OpenAI devolvió una respuesta que no se pudo leer.") from exc


# --------------------------------------------------------------------------- #
# Punto de entrada
# --------------------------------------------------------------------------- #


async def analizar(simbolo: str) -> dict[str, Any]:
    exigir_configuracion()
    simbolo = simbolo.strip()
    if not _SIMBOLO_VALIDO.match(simbolo):
        raise AnalisisError("Símbolo no válido.", 400)

    async def cargar() -> dict[str, Any]:
        cotizacion = await mercado.cotizacion(simbolo)
        if cotizacion.get("tipo") not in (None, "EQUITY"):
            raise AnalisisError("El análisis solo está disponible para acciones.", 422)

        nombre, prompt = construir_prompt(simbolo, cotizacion)
        # El cupo se gasta solo cuando de verdad se va a llamar a OpenAI.
        _reservar_cupo()
        texto, fuentes, incompleto = await _preguntar(construir_entrada(simbolo, prompt))
        if incompleto:
            texto += "\n\nLa respuesta se cortó antes de terminar: es posible que falte contenido."
        return {
            "simbolo": simbolo.upper(),
            "nombre": nombre,
            "modelo": OPENAI_MODEL,
            "texto": texto,
            "fuentes": fuentes,
            "generadoEn": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    clave = f"analisis-ia:{OPENAI_MODEL}:{int(OPENAI_WEB_SEARCH)}:{simbolo.upper()}"
    return await cache.get_or_set(clave, TTL_ANALISIS, cargar)
