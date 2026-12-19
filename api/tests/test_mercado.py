"""Orden y decisiones del respaldo: qué fuente se usa y cuándo."""

import unittest
from unittest.mock import AsyncMock, patch

from app import mercado
from app.cache import cache
from app.fuentes.base import FuenteError
from app.mercado import MercadoError
from app.yahoo import YahooError

ISIN = "IE00B4L5Y983"
QUOTE_YAHOO = {"simbolo": "EUNL.DE", "nombre": "iShares Core MSCI World", "precio": 130.2, "moneda": "EUR", "tipo": "ETF"}
QUOTE_BF = {"simbolo": ISIN, "nombre": None, "precio": 130.21, "moneda": "EUR", "cierreAnterior": 130.1, "variacionDiaPct": 0.1, "tipo": None}
FIGI = [
    {"simbolo": "IWDA.AS", "ticker": "IWDA", "mic": "XAMS", "mercado": "Ámsterdam", "nombre": "ISHARES CORE MSCI WORLD", "tipo": "ETF"},
    {"simbolo": "EUNL.DE", "ticker": "EUNL", "mic": "XETR", "mercado": "Xetra", "nombre": "ISHARES CORE MSCI WORLD", "tipo": "ETF"},
]


def yahoo_cae(estado=None):
    return AsyncMock(side_effect=YahooError("Yahoo Finance respondió 429", estado))


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache.clear()
        self.resp = patch.object(mercado, "FUENTES_RESPALDO", True)
        self.bf_on = patch("app.fuentes.boerse_frankfurt.BOERSE_FRANKFURT", True)
        self.td_off = patch("app.fuentes.twelvedata.TWELVEDATA_API_KEY", "")
        for p in (self.resp, self.bf_on, self.td_off):
            p.start()
            self.addCleanup(p.stop)


class CotizacionTest(Base):
    async def test_yahoo_responde_y_no_se_toca_nada_mas(self):
        with patch.object(mercado.yahoo, "cotizacion", AsyncMock(return_value=QUOTE_YAHOO)), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock()) as bf:
            q = await mercado.cotizacion("EUNL.DE")
        self.assertEqual(q["fuente"], "Yahoo Finance")
        self.assertNotIn("avisos", q)
        bf.assert_not_called()

    async def test_no_muta_lo_que_hay_en_cache(self):
        original = dict(QUOTE_YAHOO)
        with patch.object(mercado.yahoo, "cotizacion", AsyncMock(return_value=original)):
            await mercado.cotizacion("EUNL.DE")
        self.assertNotIn("fuente", original)

    async def test_isin_cae_a_borse_frankfurt_y_conserva_el_simbolo_de_yahoo(self):
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value={"simbolo": "EUNL.DE", "nombre": "iShares", "tipo": "ETF"})), \
             patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock(return_value=QUOTE_BF)):
            q = await mercado.cotizacion(ISIN)
        self.assertEqual(q["fuente"], "Börse Frankfurt")
        self.assertEqual(q["simbolo"], "EUNL.DE")  # no el ISIN
        self.assertEqual(q["nombre"], "iShares")
        self.assertEqual(q["tipo"], "ETF")
        self.assertIn("Yahoo Finance: Yahoo Finance respondió 429".replace("Yahoo Finance: ", ""), q["avisos"][0])

    async def test_yahoo_no_conoce_el_isin_y_openfigi_da_un_ticker_que_si_vale(self):
        llamadas = []

        async def cotiza(simbolo):
            llamadas.append(simbolo)
            return {**QUOTE_YAHOO, "simbolo": simbolo}

        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=FIGI)), \
             patch.object(mercado.yahoo, "cotizacion", cotiza):
            q = await mercado.cotizacion(ISIN)
        # Xetra (.DE) puntúa más que Ámsterdam: se prueba primero.
        self.assertEqual(llamadas, ["EUNL.DE"])
        self.assertEqual(q["fuente"], "Yahoo Finance")
        self.assertEqual(q["simbolo"], "EUNL.DE")

    async def test_si_el_mejor_ticker_de_openfigi_no_existe_en_yahoo_prueba_el_siguiente(self):
        async def cotiza(simbolo):
            if simbolo == "EUNL.DE":
                raise YahooError("Sin datos de mercado para EUNL.DE", 404)
            return {**QUOTE_YAHOO, "simbolo": simbolo}

        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=FIGI)), \
             patch.object(mercado.yahoo, "cotizacion", cotiza):
            q = await mercado.cotizacion(ISIN)
        self.assertEqual(q["simbolo"], "IWDA.AS")

    async def test_sin_ninguna_fuente_lanza_404_si_todas_dicen_que_no_existe(self):
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=[])), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock(side_effect=FuenteError("Börse Frankfurt respondió 404", 404))):
            with self.assertRaises(MercadoError) as cm:
                await mercado.cotizacion(ISIN)
        self.assertEqual(cm.exception.estado, 404)
        self.assertIn("Börse Frankfurt", str(cm.exception))

    async def test_los_avisos_no_se_repiten_al_probar_varios_simbolos(self):
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=FIGI)), \
             patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock(return_value=QUOTE_BF)):
            q = await mercado.cotizacion(ISIN)
        self.assertEqual(q["avisos"], ["Yahoo Finance respondió 429"])

    async def test_si_una_fuente_fallo_por_otra_causa_no_es_404(self):
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=[])), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock(side_effect=FuenteError("No se pudo contactar con Börse Frankfurt"))):
            with self.assertRaises(MercadoError) as cm:
                await mercado.cotizacion(ISIN)
        self.assertIsNone(cm.exception.estado)

    async def test_respaldo_desactivado_solo_usa_yahoo(self):
        with patch.object(mercado, "FUENTES_RESPALDO", False), \
             patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value={"simbolo": "EUNL.DE"})), \
             patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.boerse_frankfurt, "cotizacion", AsyncMock(return_value=QUOTE_BF)) as bf, \
             patch.object(mercado.openfigi, "candidatos", AsyncMock()) as figi:
            with self.assertRaises(MercadoError):
                await mercado.cotizacion(ISIN)
        bf.assert_not_called()
        figi.assert_not_called()

    async def test_cripto_cae_a_coingecko(self):
        q = {"simbolo": "BTC-EUR", "precio": 44112, "moneda": "EUR", "tipo": "CRYPTOCURRENCY"}
        with patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.coingecko, "cotizacion", AsyncMock(return_value=q)):
            r = await mercado.cotizacion("BTC-EUR")
        self.assertEqual(r["fuente"], "CoinGecko")

    async def test_twelve_data_solo_si_hay_clave(self):
        td = AsyncMock(return_value={"simbolo": "AAPL", "precio": 337.7, "moneda": "USD"})
        with patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.twelvedata, "cotizacion", td):
            with self.assertRaises(MercadoError):
                await mercado.cotizacion("AAPL")
            td.assert_not_called()
            with patch("app.fuentes.twelvedata.TWELVEDATA_API_KEY", "k"):
                r = await mercado.cotizacion("AAPL")
        self.assertEqual(r["fuente"], "Twelve Data")


class CambioTest(Base):
    async def test_cae_al_bce_si_yahoo_falla(self):
        with patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.frankfurter, "tipo_cambio", AsyncMock(return_value=0.934)):
            self.assertEqual(await mercado.tipo_cambio("USD", "EUR"), 0.934)

    async def test_un_fallo_total_no_se_cachea(self):
        bce = AsyncMock(side_effect=[FuenteError("caído"), 0.934])
        with patch.object(mercado.yahoo, "cotizacion", yahoo_cae(429)), \
             patch.object(mercado.frankfurter, "tipo_cambio", bce):
            self.assertIsNone(await mercado.tipo_cambio("USD", "EUR"))
            self.assertEqual(await mercado.tipo_cambio("USD", "EUR"), 0.934)

    async def test_misma_divisa_y_subunidades(self):
        self.assertEqual(await mercado.tipo_cambio("EUR", "EUR"), 1.0)
        with patch.object(mercado, "tipo_cambio", AsyncMock(return_value=1.17)):
            self.assertAlmostEqual(await mercado.convertir(1000, "GBX", "EUR"), 11.7)
        self.assertIsNone(await mercado.convertir(None, "USD", "EUR"))


class HistoricoTest(Base):
    async def test_par_de_divisas_cae_al_bce(self):
        serie = {"simbolo": "USDEUR=X", "moneda": "EUR", "rango": "1y", "puntos": [{"t": 1, "c": 0.9}]}
        with patch.object(mercado.yahoo, "historico", yahoo_cae(429)), \
             patch.object(mercado.frankfurter, "serie", AsyncMock(return_value=serie)):
            r = await mercado.historico("USDEUR=X", "1y")
        self.assertEqual(r["fuente"], "Frankfurter (BCE)")

    async def test_historico_desde_usa_la_variante_con_fecha(self):
        serie = {"simbolo": "USDEUR=X", "moneda": "EUR", "rango": "x", "puntos": [{"t": 1, "c": 0.9}]}
        bce = AsyncMock(return_value=serie)
        with patch.object(mercado.yahoo, "historico_desde", yahoo_cae(429)), \
             patch.object(mercado.frankfurter, "serie_desde", bce):
            await mercado.historico_desde("USDEUR=X", "2024-01-01")
        bce.assert_awaited_once_with("USD", "EUR", "2024-01-01")

    async def test_isin_resuelve_por_openfigi_y_pide_el_historico_a_yahoo(self):
        yh = AsyncMock(return_value={"simbolo": "EUNL.DE", "puntos": [{"t": 1, "c": 1}]})
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=FIGI)), \
             patch.object(mercado.yahoo, "historico", yh):
            r = await mercado.historico(ISIN, "1y")
        yh.assert_awaited_once_with("EUNL.DE", "1y")
        self.assertEqual(r["fuente"], "Yahoo Finance")

    async def test_isin_irresoluble_es_404(self):
        with patch.object(mercado.yahoo, "resolver_isin", AsyncMock(return_value=None)), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=[])):
            with self.assertRaises(MercadoError) as cm:
                await mercado.historico(ISIN, "1y")
        self.assertEqual(cm.exception.estado, 404)


class BuscarTest(Base):
    async def test_yahoo_manda(self):
        res = [{"simbolo": "EUNL.DE"}]
        with patch.object(mercado.yahoo, "buscar", AsyncMock(return_value=res)):
            self.assertEqual(await mercado.buscar("eunl"), (res, "Yahoo Finance"))

    async def test_isin_sin_resultados_en_yahoo_busca_en_openfigi(self):
        with patch.object(mercado.yahoo, "buscar", AsyncMock(return_value=[])), \
             patch.object(mercado.openfigi, "candidatos", AsyncMock(return_value=FIGI)):
            res, fuente = await mercado.buscar(ISIN)
        self.assertEqual(fuente, "OpenFIGI")
        self.assertEqual(res[0]["simbolo"], "EUNL.DE")
        self.assertEqual(set(res[0]), {"simbolo", "nombre", "tipo", "tipoTexto", "mercado", "moneda"})

    async def test_busqueda_vacia_de_verdad_no_es_un_error(self):
        with patch.object(mercado.yahoo, "buscar", AsyncMock(return_value=[])):
            self.assertEqual(await mercado.buscar("zzzz"), ([], "Yahoo Finance"))

    async def test_yahoo_caido_y_nada_mas_es_error(self):
        with patch.object(mercado.yahoo, "buscar", yahoo_cae(503)):
            with self.assertRaises(MercadoError):
                await mercado.buscar("eunl")


if __name__ == "__main__":
    unittest.main()
