import os
from pathlib import Path

# En local, las claves (OPENAI_API_KEY...) se leen de `api/.env`, que git ignora.
# No pisa las variables que ya existan, así que en Render mandan las del panel.
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # sin la librería solo cuenta el entorno del proceso
    pass

DEFAULT_ORIGINS = (
    "https://josemaria10458.github.io",
    "http://localhost:4200",
    "http://127.0.0.1:4200",
)


def _csv_env(name: str, default: tuple[str, ...]) -> list[str]:
    raw = os.getenv(name, "")
    if raw.strip():
        return [item.strip() for item in raw.split(",") if item.strip()]
    return list(default)


CORS_ORIGINS = _csv_env("CORS_ORIGINS", DEFAULT_ORIGINS)

#: Divisa en la que se expresan las cotizaciones de fondos y acciones.
BASE_CURRENCY = os.getenv("BASE_CURRENCY", "USD").upper()

TTL_QUOTE = int(os.getenv("TTL_QUOTE", "60"))
TTL_FX = int(os.getenv("TTL_FX", "900"))
TTL_RESOLVE = int(os.getenv("TTL_RESOLVE", "604800"))
TTL_SEARCH = int(os.getenv("TTL_SEARCH", "600"))
TTL_DETAIL = int(os.getenv("TTL_DETAIL", "3600"))
TTL_HISTORY = int(os.getenv("TTL_HISTORY", "1800"))

#: Clave de la API de OpenAI. Solo se lee del entorno del servidor: el frontend
#: es estático y cualquier clave que llevara quedaría a la vista de todos.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

#: Modelo con el que se hace el análisis. No hay valor por defecto porque los
#: nombres cambian a menudo y dependen de lo que tenga habilitada la cuenta.
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "").strip()

OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()

#: Que el modelo pueda buscar en internet. El prompt le pide investigar informes
#: anuales, consenso y precio reciente, así que sin esto solo contaría de memoria.
OPENAI_WEB_SEARCH = os.getenv("OPENAI_WEB_SEARCH", "true").lower() not in ("0", "false", "no")

#: Manda el prompt como un archivo .md adjunto en vez de como texto del mensaje.
#: OpenAI extrae el texto de los adjuntos que no son PDF; si algún modelo rechazara
#: el .md, ponlo en `false` y el prompt viajará como texto normal.
OPENAI_PROMPT_COMO_ARCHIVO = os.getenv("OPENAI_PROMPT_COMO_ARCHIVO", "true").lower() not in (
    "0",
    "false",
    "no",
)

#: Segundos que se espera a OpenAI. Un análisis con búsqueda web puede tardar
#: varios minutos; Render admite respuestas de hasta 100.
OPENAI_TIMEOUT = float(os.getenv("OPENAI_TIMEOUT", "600"))

#: Un análisis ya hecho se reutiliza este tiempo (6 h) en vez de volver a pagarlo.
TTL_ANALISIS = int(os.getenv("TTL_ANALISIS", "21600"))

#: Tope de llamadas a OpenAI por hora en todo el servidor. La API no exige
#: sesión, así que esto acota el gasto aunque alguien conozca su URL. Un análisis
#: con búsqueda web cuesta bastante más que uno sin ella, de ahí un tope bajo.
ANALISIS_MAX_HORA = int(os.getenv("ANALISIS_MAX_HORA", "10"))

#: La conexión real con Trade Republic pide teléfono y PIN, así que se puede
#: desactivar por completo en despliegues donde no se quiera ofrecer.
TR_ENABLED = os.getenv("TR_ENABLED", "true").lower() not in ("0", "false", "no")

#: Minutos que se mantiene viva una sesión de Trade Republic sin usarse.
TR_SESSION_TTL = int(os.getenv("TR_SESSION_TTL", "1800"))
