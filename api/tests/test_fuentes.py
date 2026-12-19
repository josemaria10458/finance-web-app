"""Parsers de las fuentes de respaldo, con respuestas reales capturadas."""

import unittest
from unittest.mock import AsyncMock, patch

from app.cache import cache
from app.fuentes import boerse_frankfurt, coingecko, frankfurter, openfigi, twelvedata
from app.fuentes.base import FuenteError, es_isin
from app.fuentes.bolsas import separar_simbolo, simbolo_de_yahoo

# Respuesta real de api.boerse-frankfurt.de (IE00B4L5Y983 en Xetra).
BF_ETF = {
    "changeToPrevDayInPercent": 1.92,
    "closingPricePrevTradingDay": 130.155,
    "currency": {"originalValue": "EUR"},
    "lastPrice": 130.21,
    "timestampLastPrice": "2026-12-18T21:51:36+01:00",
    "tradedInPercent": False,
}


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        cache.clear()


class IsinTest(unittest.TestCase):
    def test_reconoce_isin(self):
        self.assertTrue(es_isin("IE00B4L5Y983"))
        self.assertTrue(es_isin("ie00b4l5y983"))
        for no in ("EUNL.DE", "BTC-EUR", "XX", "IE00B4L5Y98", "", None, "IE00B4L5Y98A"):
            self.assertFalse(es_isin(no), no)


class BolsasTest(unittest.TestCase):
    def test_separa_simbolo_y_traduce_mic(self):
        base, bolsa = separar_simbolo("EUNL.DE")
        self.assertEqual((base, bolsa.mic), ("EUNL", "XETR"))
        self.assertEqual(separar_simbolo("AAPL")[1], None)
        # BRK.B es un símbolo de EE. UU. con punto, no una bolsa.
        self.assertEqual(separar_simbolo("BRK.B"), ("BRK.B", None))
        self.assertEqual(simbolo_de_yahoo("IWDA", "XLON"), "IWDA.L")
        self.assertEqual(simbolo_de_yahoo("AAPL", "XNGS"), "AAPL")


class BoerseFrankfurtTest(Base):
    def test_mapea_cotizacion(self):
        q = boerse_frankfurt._mapear(BF_ETF, "IE00B4L5Y983", "XETR")
        self.assertEqual(q["precio"], 130.21)
        self.assertEqual(q["moneda"], "EUR")
        self.assertEqual(q["cierreAnterior"], 130.155)
        self.assertEqual(q["variacionDiaPct"], 1.92)
        self.assertEqual(q["mercado"], "Börse Frankfurt (XETR)")
        self.assertIsInstance(q["actualizado"], int)

    def test_ignora_bonos_y_precios_vacios(self):
        self.assertIsNone(boerse_frankfurt._mapear({**BF_ETF, "tradedInPercent": True}, "X", "XETR"))
        self.assertIsNone(boerse_frankfurt._mapear({**BF_ETF, "lastPrice": None}, "X", "XETR"))
        self.assertIsNone(boerse_frankfurt._mapear({**BF_ETF, "lastPrice": 0}, "X", "XETR"))

    async def test_prueba_xfra_si_xetra_no_cotiza(self):
        async def falso(fuente, metodo, url, params=None, **kw):
            if params["mic"] == "XETR":
                raise FuenteError("Börse Frankfurt respondió 404", 404)
            return BF_ETF

        with patch.object(boerse_frankfurt, "pedir_json", falso):
            q = await boerse_frankfurt.cotizacion("IE00B4L5Y983")
        self.assertEqual(q["mercado"], "Börse Frankfurt (XFRA)")

    async def test_isin_con_digito_de_control_malo_cuenta_como_no_encontrado(self):
        # Börse Frankfurt contesta 400 «ISIN is not valid» a un ISIN bien formado pero inexistente.
        with patch.object(boerse_frankfurt, "pedir_json", AsyncMock(side_effect=FuenteError("Börse Frankfurt respondió 400", 400))):
            with self.assertRaises(FuenteError) as cm:
                await boerse_frankfurt.cotizacion("XX0000000000")
        self.assertEqual(cm.exception.estado, 404)

    async def test_isin_invalido_no_sale_a_la_red(self):
        with patch.object(boerse_frankfurt, "pedir_json", AsyncMock()) as red:
            with self.assertRaises(FuenteError):
                await boerse_frankfurt.cotizacion("EUNL.DE")
        red.assert_not_called()

    async def test_sin_mercado_con_precio_es_404(self):
        with patch.object(boerse_frankfurt, "pedir_json", AsyncMock(return_value={})):
            with self.assertRaises(FuenteError) as cm:
                await boerse_frankfurt.cotizacion("IE00B4L5Y983")
        self.assertEqual(cm.exception.estado, 404)


class OpenFigiTest(Base):
    async def test_solo_bolsas_conocidas_sin_repetidos(self):
        filas = [
            {"ticker": "EUNL", "exchCode": "GR", "name": "ISHARES CORE MSCI WORLD", "securityType": "ETP"},
            {"ticker": "EUNL", "exchCode": "GR", "name": "ISHARES CORE MSCI WORLD", "securityType": "ETP"},
            {"ticker": "IWDA", "exchCode": "NA", "name": "ISHARES CORE MSCI WORLD", "securityType": "ETP"},
            {"ticker": "EUNLD", "exchCode": "B3", "name": "x", "securityType": "ETP"},  # plaza interna
            {"ticker": "", "exchCode": "LN", "name": "x", "securityType": "ETP"},
        ]
        with patch.object(openfigi, "pedir_json", AsyncMock(return_value=[{"data": filas}])):
            r = await openfigi.candidatos("IE00B4L5Y983")
        self.assertEqual([c["simbolo"] for c in r], ["EUNL.DE", "IWDA.AS"])
        self.assertEqual(r[0]["tipo"], "ETF")
        self.assertEqual(r[0]["mic"], "XETR")

    async def test_isin_desconocido_devuelve_vacio_y_no_se_cachea(self):
        red = AsyncMock(return_value=[{"warning": "No identifier found."}])
        with patch.object(openfigi, "pedir_json", red):
            self.assertEqual(await openfigi.candidatos("IE00B4L5Y983"), [])
            await openfigi.candidatos("IE00B4L5Y983")
        self.assertEqual(red.await_count, 2)


class FrankfurterTest(Base):
    async def test_serie_ordenada_en_epoch(self):
        datos = {"rates": {"2026-12-02": {"EUR": 0.92115}, "2026-12-01": {"EUR": 0.91684}}}
        with patch.object(frankfurter, "pedir_json", AsyncMock(return_value=datos)):
            s = await frankfurter.serie_desde("USD", "EUR", "2026-12-01")
        self.assertEqual(s["simbolo"], "USDEUR=X")
        self.assertEqual([p["c"] for p in s["puntos"]], [0.91684, 0.92115])
        self.assertEqual(s["puntos"][0]["t"], 1796083200)  # 2026-12-01 00:00 UTC

    async def test_misma_divisa_no_consulta(self):
        with patch.object(frankfurter, "pedir_json", AsyncMock()) as red:
            self.assertEqual(await frankfurter.tipo_cambio("EUR", "eur"), 1.0)
        red.assert_not_called()

    async def test_divisa_no_soportada(self):
        with patch.object(frankfurter, "pedir_json", AsyncMock(return_value={"rates": {}})):
            with self.assertRaises(FuenteError):
                await frankfurter.tipo_cambio("USD", "XYZ")


class CoinGeckoTest(Base):
    def test_detecta_pares_de_cripto(self):
        for si in ("BTC-EUR", "eth-usd", "SOL-USD"):
            self.assertTrue(coingecko.es_par_cripto(si), si)
        for no in ("EUNL.DE", "AAPL", "EURUSD=X", "IE00B4L5Y983"):
            self.assertFalse(coingecko.es_par_cripto(no), no)

    async def test_cotizacion_y_cierre_deducido(self):
        datos = {"bitcoin": {"eur": 44112, "eur_24h_change": 4.26, "last_updated_at": 1797700130}}
        with patch.object(coingecko, "pedir_json", AsyncMock(return_value=datos)):
            q = await coingecko.cotizacion("BTC-EUR")
        self.assertEqual(q["precio"], 44112)
        self.assertEqual(q["moneda"], "EUR")
        self.assertEqual(q["tipo"], "CRYPTOCURRENCY")
        self.assertAlmostEqual(q["cierreAnterior"], 44112 / 1.0426, places=2)

    async def test_historico_avisa_si_se_pide_mas_de_un_ano(self):
        datos = {"prices": [[1797292800000, 42549.2], [1797379200000, 41128.0], [1797379300000, 41130.0]]}
        red = AsyncMock(return_value=datos)
        with patch.object(coingecko, "pedir_json", red):
            h = await coingecko.historico_desde("BTC-EUR", "2015-01-01")
        self.assertEqual(red.await_args.kwargs["params"]["days"], 365)
        self.assertIn("último año", h["aviso"])
        # Dos puntos el mismo día: se queda el último.
        self.assertEqual([p["c"] for p in h["puntos"]], [42549.2, 41130.0])


class TwelveDataTest(Base):
    # Respuesta real con la clave `demo` (AAPL).
    QUOTE = {
        "symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "currency": "USD",
        "timestamp": 1797604200, "close": "337.76001", "previous_close": "328.73001",
        "percent_change": "2.74693",
    }  # el endpoint /quote no informa del tipo de instrumento

    async def test_sin_clave_no_esta_disponible(self):
        with patch.object(twelvedata, "TWELVEDATA_API_KEY", ""):
            self.assertFalse(twelvedata.disponible())
            with self.assertRaises(FuenteError):
                await twelvedata.cotizacion("AAPL")

    async def test_cotizacion_con_clave_en_cabecera_no_en_url(self):
        red = AsyncMock(return_value=self.QUOTE)
        with patch.object(twelvedata, "TWELVEDATA_API_KEY", "secreta"), patch.object(twelvedata, "pedir_json", red):
            q = await twelvedata.cotizacion("EUNL.DE")
        self.assertEqual(q["precio"], 337.76001)
        self.assertIsNone(q["tipo"])
        kw = red.await_args.kwargs
        self.assertEqual(kw["params"], {"symbol": "EUNL", "mic_code": "XETR"})
        self.assertNotIn("apikey", kw["params"])
        self.assertEqual(kw["headers"], {"Authorization": "apikey secreta"})

    async def test_error_en_cuerpo_con_status_200(self):
        err = {"code": 401, "message": "plan no incluye este mercado", "status": "error"}
        with patch.object(twelvedata, "TWELVEDATA_API_KEY", "k"), patch.object(twelvedata, "pedir_json", AsyncMock(return_value=err)):
            with self.assertRaisesRegex(FuenteError, "plan no incluye"):
                await twelvedata.cotizacion("EUNL.DE")

    async def test_historico_ordena_y_lee_moneda(self):
        datos = {
            "meta": {"currency": "USD"},
            "values": [{"datetime": "2026-12-17", "close": "328.73"}, {"datetime": "2026-12-16", "close": "326.57"}],
        }
        with patch.object(twelvedata, "TWELVEDATA_API_KEY", "k"), patch.object(twelvedata, "pedir_json", AsyncMock(return_value=datos)):
            h = await twelvedata.historico("AAPL", "1mo")
        self.assertEqual([p["c"] for p in h["puntos"]], [326.57, 328.73])
        self.assertEqual(h["moneda"], "USD")

    async def test_busqueda_traduce_mic_a_sufijo_de_yahoo(self):
        datos = {"data": [
            {"symbol": "EUNL", "instrument_name": "iShares Core MSCI World", "mic_code": "XETR", "instrument_type": "ETF", "currency": "EUR", "exchange": "XETR"},
            {"symbol": "X", "instrument_name": "raro", "mic_code": "XETR", "instrument_type": "Bond"},
        ]}
        with patch.object(twelvedata, "TWELVEDATA_API_KEY", "k"), patch.object(twelvedata, "pedir_json", AsyncMock(return_value=datos)):
            r = await twelvedata.buscar("IE00B4L5Y983")
        self.assertEqual([x["simbolo"] for x in r], ["EUNL.DE"])
        self.assertEqual(r[0]["tipo"], "ETF")


if __name__ == "__main__":
    unittest.main()
