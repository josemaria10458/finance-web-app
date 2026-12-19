"""Piezas comunes a todas las fuentes de respaldo."""

import re
from datetime import date, datetime, timezone
from typing import Any

import httpx


class FuenteError(RuntimeError):
    """Una fuente no pudo dar el dato. El mensaje es legible para el usuario.

    `estado` es el código HTTP cuando lo hubo; 404 significa que la fuente
    contestó pero no conoce el activo.
    """

    def __init__(self, mensaje: str, estado: int | None = None) -> None:
        super().__init__(mensaje)
        self.estado = estado


#: Un ISIN son 2 letras de país, 9 alfanuméricos y un dígito de control.
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")

#: Identifica a la app sin hacerse pasar por un navegador.
USER_AGENT = "finanzas-market-api/1.0"

#: Cada fuente es una web distinta y alguna tarda; un tiempo corto evita que una
#: caída encadene esperas largas cuando se prueban varias seguidas.
TIMEOUT = httpx.Timeout(10.0)

_client: httpx.AsyncClient | None = None


def es_isin(valor: str | None) -> bool:
    return bool(valor) and bool(_ISIN.match(valor.strip().upper()))


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=TIMEOUT,
            follow_redirects=True,
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def pedir_json(
    fuente: str,
    metodo: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    json: Any = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """Llama a una fuente y devuelve su JSON, o lanza `FuenteError` con el motivo."""
    try:
        respuesta = await get_client().request(
            metodo, url, params=params, json=json, headers=headers
        )
    except httpx.HTTPError as exc:
        raise FuenteError(f"No se pudo contactar con {fuente}") from exc

    if respuesta.status_code == 429:
        raise FuenteError(f"{fuente} ha limitado las peticiones (429)", 429)
    if respuesta.status_code >= 400:
        raise FuenteError(f"{fuente} respondió {respuesta.status_code}", respuesta.status_code)
    try:
        return respuesta.json()
    except ValueError as exc:
        raise FuenteError(f"{fuente} devolvió una respuesta que no es JSON") from exc


def num(valor: Any) -> float | None:
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    try:
        return float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return None


def epoch(dia: str) -> int:
    """Epoch (segundos) de las 00:00 UTC de un día `yyyy-mm-dd`."""
    return int(datetime.fromisoformat(dia[:10]).replace(tzinfo=timezone.utc).timestamp())


def inicio_de_rango(rango: str, dias_por_rango: dict[str, int], hoy: date | None = None) -> date:
    """Primer día que cubre un rango de Yahoo (`1y`, `ytd`...)."""
    hoy = hoy or datetime.now(tz=timezone.utc).date()
    if rango == "ytd":
        return date(hoy.year, 1, 1)
    dias = dias_por_rango.get(rango, dias_por_rango["1y"])
    return date.fromordinal(hoy.toordinal() - dias)


#: Días que abarca cada rango que acepta el gráfico.
DIAS_POR_RANGO = {
    "1d": 4,
    "5d": 8,
    "1mo": 31,
    "3mo": 93,
    "6mo": 186,
    "1y": 366,
    "2y": 731,
    "5y": 1827,
    "10y": 3653,
    "max": 9000,
}
