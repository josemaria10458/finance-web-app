"""Equivalencias entre las distintas formas de nombrar una bolsa.

Yahoo usa un sufijo en el símbolo (`EUNL.DE`), OpenFIGI un código de Bloomberg
(`GR`) y Twelve Data el código MIC (`XETR`). Para reutilizar un símbolo entre
fuentes hace falta traducir entre ellos.
"""

from typing import NamedTuple


class Bolsa(NamedTuple):
    figi: str
    sufijo: str  # sufijo de Yahoo, con el punto; vacío en EE. UU.
    mic: str | None
    nombre: str


BOLSAS: tuple[Bolsa, ...] = (
    Bolsa("GR", ".DE", "XETR", "Xetra"),
    Bolsa("GY", ".DE", "XETR", "Xetra"),
    Bolsa("GF", ".F", "XFRA", "Fráncfort"),
    Bolsa("GS", ".SG", "XSTU", "Stuttgart"),
    Bolsa("GM", ".MU", "XMUN", "Múnich"),
    Bolsa("GB", ".BE", "XBER", "Berlín"),
    Bolsa("GH", ".HM", "XHAM", "Hamburgo"),
    Bolsa("GD", ".DU", "XDUS", "Düsseldorf"),
    Bolsa("LN", ".L", "XLON", "Londres"),
    Bolsa("NA", ".AS", "XAMS", "Ámsterdam"),
    Bolsa("FP", ".PA", "XPAR", "París"),
    Bolsa("IM", ".MI", "XMIL", "Milán"),
    Bolsa("SM", ".MC", "XMAD", "Madrid"),
    Bolsa("SE", ".SW", "XSWX", "Suiza"),
    Bolsa("SS", ".ST", "XSTO", "Estocolmo"),
    Bolsa("DC", ".CO", "XCSE", "Copenhague"),
    Bolsa("NO", ".OL", "XOSL", "Oslo"),
    Bolsa("FH", ".HE", "XHEL", "Helsinki"),
    Bolsa("BB", ".BR", "XBRU", "Bruselas"),
    Bolsa("PL", ".LS", "XLIS", "Lisboa"),
    Bolsa("AV", ".VI", "XWBO", "Viena"),
    Bolsa("ID", ".IR", "XDUB", "Dublín"),
    Bolsa("US", "", None, "EE. UU."),
    Bolsa("UN", "", None, "NYSE"),
    Bolsa("UW", "", None, "Nasdaq"),
    Bolsa("UQ", "", None, "Nasdaq"),
    Bolsa("UA", "", None, "NYSE American"),
    Bolsa("UP", "", None, "NYSE Arca"),
)

POR_FIGI = {b.figi: b for b in BOLSAS}

#: Un sufijo puede repetirse (Xetra tiene dos códigos); gana la primera entrada.
POR_SUFIJO: dict[str, Bolsa] = {}
for _bolsa in BOLSAS:
    if _bolsa.sufijo:
        POR_SUFIJO.setdefault(_bolsa.sufijo, _bolsa)

POR_MIC: dict[str, Bolsa] = {}
for _bolsa in BOLSAS:
    if _bolsa.mic:
        POR_MIC.setdefault(_bolsa.mic, _bolsa)


def separar_simbolo(simbolo: str) -> tuple[str, Bolsa | None]:
    """Parte `EUNL.DE` en (`EUNL`, bolsa de Xetra). Sin sufijo conocido, no hay bolsa."""
    simbolo = simbolo.strip().upper()
    if "." in simbolo:
        base, _, resto = simbolo.rpartition(".")
        bolsa = POR_SUFIJO.get("." + resto)
        if bolsa is not None:
            return base, bolsa
    return simbolo, None


def simbolo_de_yahoo(ticker: str, mic: str | None) -> str:
    """Símbolo estilo Yahoo a partir de un ticker y el MIC de su bolsa."""
    bolsa = POR_MIC.get((mic or "").upper())
    return f"{ticker}{bolsa.sufijo}" if bolsa else ticker
