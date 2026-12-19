"""Fuentes de datos de mercado de respaldo.

Se consultan solo cuando Yahoo Finance no trae datos (ver `app/mercado.py`). Cada
módulo habla con una fuente y devuelve los mismos formatos que `yahoo.py`, de
modo que el resto de la API no necesita saber de dónde salió cada dato.

| Módulo              | Aporta                              | Clave        |
| ------------------- | ----------------------------------- | ------------ |
| `boerse_frankfurt`  | Cotización por ISIN (acciones/ETFs) | no           |
| `openfigi`          | ISIN → ticker y tipo de activo      | opcional     |
| `frankfurter`       | Divisas (tipo de cambio del BCE)    | no           |
| `coingecko`         | Criptomonedas (precio e histórico)  | no           |
| `twelvedata`        | Cotización, histórico y búsqueda    | sí (gratuita)|
"""
