"""Caché, Yahoo (rutas alternativas) y Morningstar (consulta no bloqueante)."""

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app import morningstar, yahoo
from app.cache import TtlCache, cache
from app.yahoo import YahooError


class CacheTest(unittest.IsolatedAsyncioTestCase):
    async def test_guardar_si_evita_fijar_un_fallo(self):
        c, n = TtlCache(), 0

        async def cargar():
            nonlocal n
            n += 1
            return {} if n == 1 else {"ok": 1}

        self.assertEqual(await c.get_or_set("k", 60, cargar, guardar_si=bool), {})
        self.assertEqual(await c.get_or_set("k", 60, cargar, guardar_si=bool), {"ok": 1})
        self.assertEqual(await c.get_or_set("k", 60, cargar, guardar_si=bool), {"ok": 1})
        self.assertEqual(n, 2)

    async def test_ttl_vacio_caduca_antes_que_el_normal(self):
        c = TtlCache()
        ahora = [0.0]
        llamadas = {"vacio": 0, "lleno": 0}

        async def vacio():
            llamadas["vacio"] += 1
            return {}

        async def lleno():
            llamadas["lleno"] += 1
            return {"ok": 1}

        # Reloj propio solo para `app.cache`: parchear `time.monotonic` a secas
        # también lo cambiaría para el bucle de asyncio.
        class Reloj:
            @staticmethod
            def monotonic():
                return ahora[0]

        with patch("app.cache.time", Reloj):
            await c.get_or_set("v", 3600, vacio, ttl_vacio=300)
            await c.get_or_set("l", 3600, lleno, ttl_vacio=300)
            ahora[0] = 10
            await c.get_or_set("v", 3600, vacio, ttl_vacio=300)  # aún cacheado
            ahora[0] = 400
            await c.get_or_set("v", 3600, vacio, ttl_vacio=300)  # el vacío caducó
            await c.get_or_set("l", 3600, lleno, ttl_vacio=300)  # el lleno sigue
        self.assertEqual(llamadas, {"vacio": 2, "lleno": 1})


class YahooTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache.clear()

    def test_prueba_el_otro_host(self):
        self.assertEqual(
            yahoo._anfitriones("https://query1.finance.yahoo.com/v8/finance/chart/X"),
            ["https://query1.finance.yahoo.com/v8/finance/chart/X", "https://query2.finance.yahoo.com/v8/finance/chart/X"],
        )
        self.assertEqual(len(yahoo._anfitriones("https://otro.com/x")), 1)

    async def test_429_reintenta_por_yfinance(self):
        esperado = {"simbolo": "EUNL.DE", "precio": 130.0}
        with patch.object(yahoo, "_get_json", AsyncMock(side_effect=YahooError("respondió 429", 429))), \
             patch.object(yahoo, "_cotizacion_yfinance", AsyncMock(return_value=esperado)) as yf:
            self.assertEqual(await yahoo.cotizacion("EUNL.DE"), esperado)
        yf.assert_awaited_once()

    async def test_404_no_reintenta(self):
        with patch.object(yahoo, "_get_json", AsyncMock(side_effect=YahooError("respondió 404", 404))), \
             patch.object(yahoo, "_cotizacion_yfinance", AsyncMock()) as yf:
            with self.assertRaises(YahooError) as cm:
                await yahoo.cotizacion("NOEXISTE")
        self.assertTrue(cm.exception.sin_datos)
        yf.assert_not_called()

    async def test_historico_cae_a_yfinance_con_los_mismos_parametros(self):
        esperado = {"simbolo": "X", "moneda": "EUR", "rango": "1y", "puntos": [{"t": 1, "c": 2.0}]}
        with patch.object(yahoo, "_get_json", AsyncMock(side_effect=YahooError("caído"))), \
             patch.object(yahoo, "_historico_yfinance", AsyncMock(return_value=esperado)) as yf:
            await yahoo.historico("X", "1y")
        yf.assert_awaited_once_with("X", "1y", period="1y", interval="1d")

    async def test_una_ficha_vacia_no_se_cachea(self):
        vacia = yahoo.ficha_vacia()
        con_datos = {**vacia, "nombre": "iShares"}
        sync = [vacia, con_datos]
        with patch.object(yahoo, "_ficha_sincrona", side_effect=lambda s: sync.pop(0)):
            self.assertEqual((await yahoo.ficha("X"))["nombre"], None)
            self.assertEqual((await yahoo.ficha("X"))["nombre"], "iShares")
            self.assertEqual((await yahoo.ficha("X"))["nombre"], "iShares")  # ya cacheada
        self.assertEqual(sync, [])

    async def test_isin_no_encontrado_no_se_cachea_una_semana(self):
        busca = AsyncMock(side_effect=[[], [{"simbolo": "EUNL.DE", "tipo": "ETF"}]])
        with patch.object(yahoo, "buscar", busca):
            self.assertIsNone(await yahoo.resolver_isin("IE00B4L5Y983"))
            self.assertEqual((await yahoo.resolver_isin("IE00B4L5Y983"))["simbolo"], "EUNL.DE")

    def test_ficha_sincrona_devuelve_siempre_todos_los_campos(self):
        class Falso:
            info = {}
            funds_data = None

            def __init__(self, _):
                pass

        with patch("yfinance.Ticker", Falso):
            ficha = yahoo._ficha_sincrona("X")
        self.assertEqual(set(ficha), set(yahoo.CAMPOS_FICHA))


class MorningstarTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache.clear()
        morningstar._en_curso.clear()

    def test_exige_que_el_nombre_confirme_el_fondo(self):
        d = {"nombre": "iShares Core MSCI World UCITS ETF USD (Acc)"}
        self.assertTrue(morningstar.es_el_mismo_fondo(d, "iShares Core MSCI World UCITS ETF USD (Acc)"))
        self.assertTrue(morningstar.es_el_mismo_fondo({"nombre": "Vanguard FTSE All-World UCITS ETF USD Acc"}, "Vanguard FTSE All-World UCITS ETF USD Accumulation"))
        self.assertFalse(morningstar.es_el_mismo_fondo(d, "iShares Core S&P 500 UCITS ETF USD (Acc)"))
        self.assertFalse(morningstar.es_el_mismo_fondo(d, None))
        self.assertFalse(morningstar.es_el_mismo_fondo({}, "algo"))

    async def test_sin_isin_ni_nombre_no_consulta(self):
        with patch.object(morningstar, "_cargar_mstarpy") as m:
            self.assertEqual(await morningstar.datos_fondo(None, ticker="EUNL"), {})
            self.assertEqual(await morningstar.datos_fondo(None, nombre="x"), {})
        m.assert_not_called()

    async def test_por_ticker_acepta_solo_si_coincide_el_nombre(self):
        hallazgos = {
            "EUNL": {"nombre": "iShares Core MSCI World UCITS ETF USD (Acc)", "isin": "IE00B4L5Y983", "terPct": 0.2},
        }
        with patch.object(morningstar, "_cargar_mstarpy", return_value=object()), \
             patch.object(morningstar, "_datos_sincronos", side_effect=lambda m, t: hallazgos[t]):
            ok = await morningstar.datos_fondo(None, ticker="EUNL", nombre="iShares Core MSCI World UCITS ETF USD (Acc)")
            cache.clear()
            otro = await morningstar.datos_fondo(None, ticker="EUNL", nombre="Fondo Distinto SA")
        self.assertEqual(ok["isin"], "IE00B4L5Y983")
        self.assertEqual(otro, {})

    async def test_si_tarda_devuelve_none_y_el_resultado_queda_en_cache(self):
        liberar = asyncio.Event()

        async def lenta(isin, ticker, nombre):
            await liberar.wait()
            return {"terPct": 0.2}

        with patch.object(morningstar, "_consultar", lenta):
            self.assertIsNone(await morningstar.datos_fondo("IE00B4L5Y983", esperar=0.05))
            # La consulta sigue viva: una segunda petición comparte la tarea.
            self.assertEqual(len(morningstar._en_curso), 1)
            liberar.set()
            self.assertEqual(await morningstar.datos_fondo("IE00B4L5Y983", esperar=1), {"terPct": 0.2})
        await asyncio.sleep(0)
        self.assertEqual(morningstar._en_curso, {})


if __name__ == "__main__":
    unittest.main()
