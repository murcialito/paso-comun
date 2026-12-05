"""Lectura de los dos niveles del feed ATOM del Callejero (historia #624, ADR 0114).

Feed de servicio (`ds.cm_callejero.xml`) → entrada `IDEM_GDIE_G_CALLES` con un único
`link rel="alternate"` al feed del dataset (`callejero.cm.xml`) → un único
`link rel="section"` `type="application/x-shapefile"` al ZIP, con el `<updated>` de su entrada
y el `<rights>` del feed, que debe ser literalmente la licencia. La URL del ZIP sale siempre
de aquí; nunca se construye a mano. Copiado del patrón de SIGPAC (no se importa).
"""

import xml.etree.ElementTree as ET

from parcel_intel.adapters.callejero_madrid.client import ALLOWED_PREFIX, DATASET_CODE
from parcel_intel.domain.street_directory import STREET_DIRECTORY_LICENSE
from parcel_intel.ports.errors import StreetDirectoryFeedError

_ATOM = "{http://www.w3.org/2005/Atom}"
_DLS = "{http://inspire.ec.europa.eu/schemas/inspire_dls/1.0}"
_SHAPEFILE_TYPE = "application/x-shapefile"


def check_atom_feed(body: bytes) -> None:
    """`validate` de la caché: un HTML de error o un XML sin entradas nunca se cachea."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise StreetDirectoryFeedError("el feed no es XML legible") from error
    if root.tag != f"{_ATOM}feed":
        raise StreetDirectoryFeedError("el documento no es un feed ATOM")
    if root.find(f"{_ATOM}entry") is None:
        raise StreetDirectoryFeedError("el feed ATOM no tiene ninguna entrada")


def _root(body: bytes) -> ET.Element:
    check_atom_feed(body)
    return ET.fromstring(body)


def _text(element: ET.Element | None) -> str:
    return (element.text or "").strip() if element is not None else ""


def _allowed(href: str, what: str) -> str:
    if not href.startswith(ALLOWED_PREFIX):
        raise StreetDirectoryFeedError(f"el enlace {what} apunta fuera de {ALLOWED_PREFIX}")
    return href


def parse_service_entry(body: bytes) -> str:
    """URL del feed del dataset de la entrada `IDEM_GDIE_G_CALLES` (código comparado tras
    `strip()`)."""
    root = _root(body)
    entries = [
        entry
        for entry in root.findall(f"{_ATOM}entry")
        if _text(entry.find(f"{_DLS}spatial_dataset_identifier_code")) == DATASET_CODE
    ]
    if len(entries) != 1:
        raise StreetDirectoryFeedError(
            f"el feed de servicio no trae exactamente una entrada {DATASET_CODE} ({len(entries)})"
        )
    links = [
        link.get("href", "").strip()
        for link in entries[0].findall(f"{_ATOM}link")
        if link.get("rel") == "alternate"
    ]
    if len(links) != 1 or not links[0]:
        raise StreetDirectoryFeedError(
            f"la entrada {DATASET_CODE} no trae exactamente un enlace al feed del dataset "
            f"({len(links)})"
        )
    return _allowed(links[0], "al feed del dataset")


def parse_dataset_feed(body: bytes) -> tuple[str, str, str]:
    """`(url del ZIP, <updated> de su entrada, <rights> del feed)` del feed del dataset."""
    root = _root(body)
    rights = _text(root.find(f"{_ATOM}rights"))
    if rights != STREET_DIRECTORY_LICENSE:
        raise StreetDirectoryFeedError(
            "el <rights> del feed del dataset no es el literal de la licencia"
        )
    found: list[tuple[str, str]] = []
    for entry in root.findall(f"{_ATOM}entry"):
        for link in entry.findall(f"{_ATOM}link"):
            if link.get("rel") == "section" and link.get("type") == _SHAPEFILE_TYPE:
                found.append((link.get("href", "").strip(), _text(entry.find(f"{_ATOM}updated"))))
    if len(found) != 1:
        raise StreetDirectoryFeedError(
            f"el feed del dataset no trae exactamente un enlace {_SHAPEFILE_TYPE} ({len(found)})"
        )
    href, updated = found[0]
    if not href:
        raise StreetDirectoryFeedError("el enlace Shapefile no tiene URL")
    if not updated:
        raise StreetDirectoryFeedError(
            "la entrada del ZIP en el feed del dataset no trae <updated>"
        )
    return _allowed(href, "al ZIP"), updated, rights
