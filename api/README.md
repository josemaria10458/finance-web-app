# API de mercado

Servicio Python (FastAPI) que alimenta la pantalla **Fondos & ETFs** de la app.
Existe porque el frontend es estático (GitHub Pages) y ni Yahoo Finance ni
Morningstar envían cabeceras CORS, así que el navegador no puede llamarlos.

## Fuentes

| Dato | Fuente |
| --- | --- |
| Cotización, histórico, búsqueda | Yahoo Finance (endpoint `chart`, sin API key) |
| Composición del fondo, TER, rentabilidades | Yahoo Finance vía `yfinance` |
| TER del KIID, categoría e índice Morningstar | Morningstar vía `mstarpy` |
| Posiciones y efectivo reales | Trade Republic vía `pytr` (no oficial) |

Morningstar es complementario: si falla o tarda, la ficha se sirve igualmente
con los datos de Yahoo.

## Cómo se compara la cartera con los índices

Un índice se mueve solo por precio, pero el valor de una cartera también cambia
porque se mete dinero nuevo, así que comparar valores haría que cada aportación
pareciese una subida. `/portfolio/history` devuelve las tres líneas en base 100
y para la cartera encadena sus variaciones diarias descontando lo aportado ese
día, que es la rentabilidad ponderada por tiempo.

Las aportaciones se valoran al precio de mercado del día en lugar de al coste
registrado: así la serie no se descuadra si el coste venía en otra divisa o si
Yahoo devuelve el histórico ajustado por splits. El servidor no guarda nada, de
modo que las compras se envían en cada llamada.

## Valoración por múltiplos

`/valuation/{id}` sustituye a la plantilla de Excel en la que se pegaban a mano
la cuenta de resultados, el balance, los flujos de caja y el precio de cierre de
cada ejercicio. Los descarga de Yahoo Finance (4-5 ejercicios), calcula los
ratios de la hoja «Análisis Ratios» y propone unos supuestos de partida
(crecimiento, margen EBIT, tipo impositivo, recompras y múltiplos) a partir del
histórico. La proyección a cinco años y el precio objetivo por PER, P/FCF,
EV/EBITDA y EV/EBIT se calculan en el navegador para que cambiar un supuesto
se refleje al momento.

La pestaña «Valoración futura» reproduce la hoja «Futuro Valoración»: la
capitalización y el EV al precio de hoy para cada año proyectado (y los
múltiplos implícitos), y el precio objetivo de cada año con cada múltiplo en
los escenarios bajo, medio, alto y media de bolsas de la plantilla, más el
propio del usuario y la mediana histórica de la empresa, con su potencial y su
CAGR a 3 y 5 años.

Si la empresa presenta las cuentas en otra divisa que la de cotización, cada
ejercicio se convierte con el cambio de su fecha de cierre. Bancos y
aseguradoras no tienen resultado operativo, así que solo se valoran por PER y
P/FCF.

## Análisis con ChatGPT

En la ficha de una **acción** (Fondos & ETFs → buscar → «Ver ficha») hay un botón
«Hacer análisis» que llama a `POST /analysis/{id}`. El servidor rellena el prompt
con el nombre y el ticker de la acción, le añade la última cotización de Yahoo
Finance como referencia y lo manda a la API de OpenAI (Responses API); el
navegador solo envía el símbolo.

- **El modelo investiga en internet.** El prompt le pide informes anuales,
  consenso y precio reciente, algo imposible de memoria, así que la llamada
  incluye la herramienta `web_search` y la respuesta trae las fuentes
  consultadas. Con `OPENAI_WEB_SEARCH=false` se desactiva y solo contaría de
  memoria (peor, y con más riesgo de cifras inventadas). El modelo elegido tiene
  que admitir búsqueda web; si no, OpenAI responde 400 y la app muestra el motivo.
- **Tarda minutos**, no segundos. Render admite respuestas de hasta 100 minutos,
  por eso es una llamada síncrona (`OPENAI_TIMEOUT`, 600 s por defecto) y el
  navegador espera con el botón en «Analizando…».
- **La clave de OpenAI vive solo en el servidor** (`OPENAI_API_KEY`). El frontend
  es estático, así que cualquier clave que llevara quedaría pública.
- **No se envía nada del usuario**: ni operaciones ni cartera, solo el nombre, el
  ticker y la cotización pública de la empresa. Se pide a OpenAI que no conserve
  la respuesta (`store: false`).
- **El prompt es el fichero `prompts/analisis.md`** y se edita ahí (`[EMPRESA]` y
  `[TICKER]` se sustituyen). Al servidor se le añade al final un bloque con los
  datos de referencia (`construir_prompt` en `app/analisis_ia.py`) y el resultado
  viaja a OpenAI **como archivo `.md` adjunto** (`analisis-<TICKER>.md`), con un
  mensaje de una línea que remite a él. Se lee al arrancar: reinicia la API tras
  editarlo. OpenAI extrae solo el texto de los adjuntos que no son PDF; si un
  modelo rechazara el `.md`, `OPENAI_PROMPT_COMO_ARCHIVO=false` lo manda como
  texto normal.
- **Coste acotado**: el resultado se guarda 6 h por acción y modelo
  (`TTL_ANALISIS`), de modo que repetir el análisis no vuelve a llamar a OpenAI,
  y hay un tope global de `ANALISIS_MAX_HORA` llamadas por hora. Un análisis con
  búsqueda web cuesta bastante más que una consulta normal. Como la API no pide
  sesión, ese tope es lo que protege el gasto si alguien conoce la URL.
- Solo acepta acciones (`EQUITY`); con un ETF o un fondo responde 422.

`OPENAI_MODEL` no tiene valor por defecto a propósito: los nombres de modelo
cambian a menudo y dependen de lo que tenga habilitada la cuenta. Pon uno de la
lista de <https://platform.openai.com/docs/models>. Si falta alguna de las dos
variables, el endpoint responde 503 con el motivo y `/health` muestra
`"analisisIa": false`.

## Endpoints

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/health` | Estado y divisa configurada |
| GET | `/search?q=&limite=` | Busca por ISIN, ticker o nombre |
| GET | `/quotes?ids=` | Cotizaciones en lote (ISIN o símbolo, separados por coma) |
| GET | `/history/{id}?rango=` | Serie de cierres (`1d`…`max`) |
| GET | `/instrument/{id}` | Ficha completa: cotización + Yahoo + Morningstar |
| GET | `/valuation/{id}` | Cuentas anuales, ratios y supuestos para valorar una acción por múltiplos |
| POST | `/analysis/{id}` | Análisis de una acción redactado por ChatGPT (requiere `OPENAI_API_KEY` y `OPENAI_MODEL`) |
| POST | `/portfolio/history` | Evolución de la cartera y de los índices, en base 100 |
| POST | `/tr/login` | Paso 1 del acceso a Trade Republic (teléfono + PIN) |
| POST | `/tr/status` | Estado del login mientras se aprueba en el móvil |
| POST | `/tr/confirm` | Paso 2, solo si la cuenta usa app de códigos (TOTP) |
| POST | `/tr/portfolio` | Posiciones y efectivo de la cuenta |
| POST | `/tr/logout` | Cierra la sesión |

`/quotes` e `/instrument` aceptan tanto ISIN (`IE00B4L5Y983`) como símbolo de
Yahoo (`EUNL.DE`, `BBAI`, `BTC-EUR`). Cuando el activo cotiza en otra divisa, el
campo `precioBase` lo devuelve convertido a `BASE_CURRENCY`.

## Variables de entorno

| Variable | Por defecto | Para qué |
| --- | --- | --- |
| `CORS_ORIGINS` | GitHub Pages + localhost:4200 | Orígenes permitidos, separados por coma |
| `BASE_CURRENCY` | `USD` | Divisa de `precioBase` |
| `TR_ENABLED` | `true` | Ponlo en `false` para que el servidor no acepte credenciales de Trade Republic |
| `OPENAI_API_KEY` | — | Clave de la API de OpenAI. Sin ella el análisis con ChatGPT queda desactivado |
| `OPENAI_MODEL` | — | Modelo de OpenAI con el que se hace el análisis (obligatorio, sin valor por defecto) |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Cambiar solo para un proxy o un servicio compatible |
| `OPENAI_WEB_SEARCH` | `true` | Deja que el modelo busque en internet al hacer el análisis |
| `OPENAI_PROMPT_COMO_ARCHIVO` | `true` | Manda el prompt como archivo `.md` adjunto; en `false`, como texto del mensaje |
| `OPENAI_TIMEOUT` | `600` | Segundos que se espera a OpenAI antes de rendirse |
| `TTL_ANALISIS` | `21600` | Segundos que se reutiliza un análisis ya hecho de la misma acción |
| `ANALISIS_MAX_HORA` | `10` | Máximo de llamadas a OpenAI por hora en todo el servidor |
| `TTL_QUOTE` | `60` | Segundos de caché de cotizaciones |
| `TR_SESSION_TTL` | `1800` | Segundos que vive una sesión de Trade Republic inactiva |

## Desarrollo

La primera vez hay que crear el entorno e instalar las dependencias:

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # en bash: source .venv/Scripts/activate
pip install -r requirements.txt
```

A partir de ahí, para arrancar basta con:

```powershell
cd api
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Llamar al Python del entorno por su ruta evita tener que activarlo y funciona
aunque `python` no esté en el `PATH`.

Para probar también el análisis con ChatGPT, crea `api/.env` con la clave y el
modelo; la API lo lee al arrancar (reinicia uvicorn si lo cambias):

```
OPENAI_API_KEY=<tu clave>
OPENAI_MODEL=<modelo disponible en tu cuenta>
```

`.env` está en el `.gitignore` de `api/`: no lo subas ni lo copies a ningún otro
sitio. En Render no se usa; ahí las variables se definen en el panel, y si una
existe en el entorno, `.env` no la pisa.

Para comprobar que responde: <http://localhost:8000/health>. Documentación
interactiva en <http://localhost:8000/docs>.

El frontend en modo desarrollo (`npm start`) ya apunta a `http://localhost:8000`,
así que con el backend levantado la pestaña **Bolsa** funciona sin tocar nada.

## Despliegue en Render

`render.yaml` ya describe el servicio. En Render: **New → Blueprint**, apunta al
repositorio y se crea solo. Al terminar, pon la URL pública en
`marketApiBase` dentro de `src/environments/environment.ts`.

Notas del plan gratuito:

- El servicio se duerme tras unos minutos sin tráfico, así que la primera
  consulta tras un rato tarda bastante. Las cotizaciones se cachean para
  amortiguarlo.
- `mstarpy` arrastra `selenium` y `matplotlib`. Si el plan gratuito se queda sin
  memoria, quita `mstarpy` de `requirements.txt`: la app sigue funcionando sin
  los datos de Morningstar.

## Sobre Trade Republic

No hay API oficial. `pytr` habla con la misma API que la web de Trade Republic,
usando el login v2 para no necesitar Playwright ni Chromium en el servidor.

El segundo factor tiene dos variantes y la elige Trade Republic según la cuenta.
`/tr/login` devuelve en `metodo` cuál toca:

- `app`: no hay ningún código. Llega un aviso al móvil y hay que aprobar el
  acceso en la aplicación de Trade Republic. El servidor empieza a sondear el
  proceso de login en cuanto se llama a `/tr/login`, y el frontend consulta
  `/tr/status` hasta que el estado pasa a `confirmada`. La ventana para aprobar
  es la que diga `segundosParaConfirmar` (unos dos minutos).
- `autenticador`: la cuenta tiene una app de códigos TOTP y hay que mandar ese
  código a `/tr/confirm`.

Trade Republic retiró el reenvío de SMS junto con el login v1, así que no hay
endpoint para pedir otro código.

El teléfono y el PIN viajan al servicio, se usan para abrir la sesión y **no se
guardan en disco** (`save_cookies=False`): viven en memoria mientras la sesión
está activa y se descartan al cerrarla o caducar. Aun así, es una integración no
oficial: si prefieres no enviar credenciales, deja `TR_ENABLED=false` y usa la
cartera calculada a partir de los CSV que ya importas.
