"""Endpoints: forma de la respuesta y qué cuentan `fuentes` y `avisos`."""

import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app import main, mercado, morningstar, yahoo
from app.cache import cache
from app.mercado import MercadoError, Resolucion

ETF = {
    "simbolo": "EUNL.DE", "nombre": "iShares Core MSCI World UCITS ETF USD (Acc)", "precio": 130.2,
    "moneda": "EUR", "tipo": "ETF", "fuente": "Yahoo Finance", "variacionDiaPct": 1.9,
}


class ApiTest(unittest.TestCase):
    def setUp(self):
        cache.clear()
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def parchear(self, objetivos):
        for (modulo, nombre), valor in objetivos.items():
            p = patch.object(modulo, nombre, valor)
            p.start()
            self.addCleanup(p.stop)


class HealthTest(ApiTest):
    def test_informa_de_las_fuentes_de_respaldo(self):
        r = self.client.get("/health").json()
        self.assertTrue(r["ok"])
        self.assertEqual(set(r["respaldo"]), {"activo", "boerseFrankfurt", "twelveData", "openFigi", "bce", "coinGecko"})
        self.assertFalse(r["respaldo"]["twelveData"])  # sin clave


class InstrumentTest(ApiTest):
    def ficha(self, identificador, *, cot, ficha=None, ms=None):
        self.parchear({
            (main.mercado, "cotizacion"): AsyncMock(return_value=cot),
            (main.mercado, "convertir"): AsyncMock(return_value=cot.get("precio")),
            (main.yahoo, "ficha"): AsyncMock(return_value=ficha or yahoo.ficha_vacia()),
            (main.morningstar, "datos_fondo"): AsyncMock(return_value=ms if ms is not None else {}),
        })
        return self.client.get(f"/instrument/{identificador}")

    def test_todo_de_yahoo_y_morningstar(self):
        ficha = {**yahoo.ficha_vacia(), "nombre": ETF["nombre"], "tipo": "ETF"}
        r = self.ficha("EUNL.DE", cot=ETF, ficha=ficha, ms={"terPct": 0.2, "isin": "IE00B4L5Y983"})
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertEqual(j["fuentes"], {"cotizacion": "Yahoo Finance", "ficha": "Yahoo Finance", "morningstar": "ok"})
        self.assertEqual(j["avisos"], [])
        self.assertEqual(j["isin"], "IE00B4L5Y983")  # lo trajo Morningstar al buscar por ticker
        self.assertEqual(set(j["yahoo"]), set(yahoo.CAMPOS_FICHA))

    def test_morningstar_se_consulta_por_ticker_y_nombre_en_un_etf_abierto_por_simbolo(self):
        self.ficha("EUNL.DE", cot=ETF, ficha={**yahoo.ficha_vacia(), "nombre": ETF["nombre"]})
        main.morningstar.datos_fondo.assert_awaited_once_with(
            None, ticker="EUNL", nombre=ETF["nombre"], esperar=main.MORNINGSTAR_ESPERA
        )

    def test_una_accion_no_consulta_morningstar(self):
        accion = {**ETF, "simbolo": "ORCL", "nombre": "Oracle", "tipo": "EQUITY"}
        j = self.ficha("ORCL", cot=accion).json()
        main.morningstar.datos_fondo.assert_not_called()
        self.assertEqual(j["fuentes"]["morningstar"], "no aplica")
        self.assertNotIn("Morningstar", " ".join(j["avisos"]))

    def test_yahoo_sin_cotizacion_ni_ficha_se_explica(self):
        cot = {**ETF, "fuente": "Börse Frankfurt", "nombre": None}
        j = self.ficha("EUNL.DE", cot=cot, ms={}).json()
        self.assertEqual(j["fuentes"], {"cotizacion": "Börse Frankfurt", "ficha": None, "morningstar": "sin datos"})
        avisos = " ".join(j["avisos"])
        self.assertIn("el precio viene de Börse Frankfurt", avisos)
        self.assertIn("no devolvió la ficha", avisos)
        self.assertIn("Morningstar no tiene datos", avisos)
        self.assertEqual(j["cotizacion"]["fuente"], "Börse Frankfurt")

    def test_morningstar_lento_se_marca_pendiente(self):
        self.parchear({
            (main.mercado, "cotizacion"): AsyncMock(return_value=ETF),
            (main.mercado, "convertir"): AsyncMock(return_value=130.2),
            (main.yahoo, "ficha"): AsyncMock(return_value=yahoo.ficha_vacia()),
            (main.morningstar, "datos_fondo"): AsyncMock(return_value=None),
        })
        j = self.client.get("/instrument/EUNL.DE").json()
        self.assertEqual(j["fuentes"]["morningstar"], "pendiente")
        self.assertEqual(j["morningstar"], {})
        self.assertIn("aparecer en unos segundos", " ".join(j["avisos"]))

    def test_isin_se_resuelve_y_se_consulta_morningstar_con_el_isin(self):
        self.parchear({
            (main.mercado, "resolver"): AsyncMock(return_value=Resolucion(isin="IE00B4L5Y983", simbolo="EUNL.DE")),
        })
        j = self.ficha("IE00B4L5Y983", cot=ETF, ms={"terPct": 0.2}).json()
        self.assertEqual(j["simbolo"], "EUNL.DE")
        self.assertEqual(j["isin"], "IE00B4L5Y983")
        self.assertEqual(main.morningstar.datos_fondo.await_args.args[0], "IE00B4L5Y983")

    def test_isin_desconocido_para_todas_las_fuentes_es_404(self):
        self.parchear({
            (main.mercado, "resolver"): AsyncMock(return_value=Resolucion(isin="IE00B4L5Y983")),
            (main.mercado, "cotizacion"): AsyncMock(side_effect=MercadoError("nada", 404)),
        })
        self.assertEqual(self.client.get("/instrument/IE00B4L5Y983").status_code, 404)

    def test_isin_sin_simbolo_pero_con_cotizacion_de_respaldo_sirve_la_ficha(self):
        cot = {**ETF, "simbolo": None, "fuente": "Börse Frankfurt"}
        self.parchear({
            (main.mercado, "resolver"): AsyncMock(return_value=Resolucion(isin="IE00B4L5Y983")),
        })
        r = self.ficha("IE00B4L5Y983", cot=cot)
        self.assertEqual(r.status_code, 200)
        main.yahoo.ficha.assert_not_called()  # sin símbolo no hay a quién pedirle la ficha


class MercadoEndpointsTest(ApiTest):
    def test_historico_404_si_nadie_conoce_el_activo_y_502_si_fallaron_las_fuentes(self):
        with patch.object(main.mercado, "historico", AsyncMock(side_effect=MercadoError("nada", 404))):
            self.assertEqual(self.client.get("/history/IE00B4L5Y983").status_code, 404)
        with patch.object(main.mercado, "historico", AsyncMock(side_effect=MercadoError("caídas"))):
            r = self.client.get("/history/EUNL.DE")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["detail"], "caídas")

    def test_busqueda_indica_la_fuente(self):
        with patch.object(main.mercado, "buscar", AsyncMock(return_value=([{"simbolo": "EUNL.DE"}], "OpenFIGI"))):
            j = self.client.get("/search", params={"q": "IE00B4L5Y983"}).json()
        self.assertEqual(j, {"resultados": [{"simbolo": "EUNL.DE"}], "fuente": "OpenFIGI"})

    def test_quotes_mantiene_el_contrato_y_anade_la_fuente(self):
        self.parchear_cot = patch.object(main.mercado, "cotizacion", AsyncMock(return_value={**ETF, "fuente": "Börse Frankfurt", "avisos": ["Yahoo Finance respondió 429"]}))
        self.parchear_cot.start()
        self.addCleanup(self.parchear_cot.stop)
        with patch.object(main.mercado, "convertir", AsyncMock(return_value=140.0)):
            c = self.client.get("/quotes", params={"ids": "IE00B4L5Y983"}).json()["cotizaciones"][0]
        for clave in ("id", "isin", "simbolo", "precio", "precioBase", "moneda", "divisaBase", "cierreAnterior", "variacionDiaPct", "mercado", "tipo", "actualizado"):
            self.assertIn(clave, c)
        self.assertEqual((c["id"], c["isin"], c["precioBase"], c["fuente"]), ("IE00B4L5Y983", "IE00B4L5Y983", 140.0, "Börse Frankfurt"))
        self.assertEqual(c["avisos"], ["Yahoo Finance respondió 429"])

    def test_quotes_con_error_conserva_el_formato_anterior(self):
        with patch.object(main.mercado, "cotizacion", AsyncMock(side_effect=MercadoError("todo caído"))):
            c = self.client.get("/quotes", params={"ids": "IE00B4L5Y983,EUNL.DE"}).json()["cotizaciones"]
        self.assertIsNone(c[0]["simbolo"])  # ISIN sin resolver
        self.assertEqual(c[1]["simbolo"], "EUNL.DE")
        self.assertEqual(c[0]["error"], "todo caído")
        self.assertIsNone(c[0]["precio"])


if __name__ == "__main__":
    unittest.main()
