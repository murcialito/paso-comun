"""Lectura de los dos niveles del feed ATOM de SIGPAC (historia #239, ADR 0069).

Feed de servicio (`ds.cm_sigpac.xml`) → entrada `sigpac.<ine>` con un `link rel="alternate"`
al feed del municipio (`dataset_feeds/sigpac.tm.<ine>.xml`) → una `entry` con un único
`link rel="section"` `type="application/x-shapefile"` al ZIP y su `<updated>`. La URL del ZIP
sale siempre de aquí; nunca se construye a mano.
"""

import re
import xml.etree.ElementTree as ET

from parcel_intel.adapters.sigpac.client import ALLOWED_PREFIX
from parcel_intel.ports.errors import SigpacMunicipalityNotListedError

_ATOM = "{http://www.w3.org/2005/Atom}"
_DLS = "{http://inspire.ec.europa.eu/schemas/inspire_dls/1.0}"
_TITLE_RE = re.compile(r"^Recintos SIGPAC de (.+) \((\d{5})\)$")
_SHAPEFILE_TYPE = "application/x-shapefile"


class InvalidAtomFeedError(ValueError):
    """El cuerpo no es un feed ATOM con al menos una `entry` (no entra en la caché)."""


def check_atom_feed(body: bytes) -> None:
    """`validate` de la caché: un HTML de error o un XML sin entradas nunca se cachea."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise InvalidAtomFeedError(f"el feed no es XML legible: {error}") from error
    if root.tag != f"{_ATOM}feed":
        raise InvalidAtomFeedError("el documento no es un feed ATOM")
    if root.find(f"{_ATOM}entry") is None:
        raise InvalidAtomFeedError("el feed ATOM no tiene ninguna entrada")


def _root(body: bytes) -> ET.Element:
    check_atom_feed(body)
    return ET.fromstring(body)


def _text(element: ET.Element | None) -> str:
    return (element.text or "").strip() if element is not None else ""


def _allowed(ine_code: str, href: str, what: str) -> str:
    if not href.startswith(ALLOWED_PREFIX):
        raise SigpacMunicipalityNotListedError(
            ine_code, f"el enlace {what} apunta fuera de {ALLOWED_PREFIX}: {href}"
        )
    return href


def parse_service_entry(body: bytes, ine_code: str) -> tuple[str, str]:
    """`(url del feed del municipio, nombre del municipio)` de la entrada `sigpac.<ine>`."""
    root = _root(body)
    wanted = f"sigpac.{ine_code}"
    entries = [
        entry
        for entry in root.findall(f"{_ATOM}entry")
        if _text(entry.find(f"{_DLS}spatial_dataset_identifier_code")) == wanted
    ]
    if not entries:
        raise SigpacMunicipalityNotListedError(ine_code, f"el feed de servicio no lista {wanted}")
    if len(entries) > 1:
        raise SigpacMunicipalityNotListedError(
            ine_code, f"el feed de servicio lista {wanted} {len(entries)} veces"
        )
    entry = entries[0]
    match = _TITLE_RE.match(_text(entry.find(f"{_ATOM}title")))
    if match is None:
        raise SigpacMunicipalityNotListedError(
            ine_code, "el título de la entrada del feed de servicio no tiene la forma esperada"
        )
    name, title_code = match.group(1), match.group(2)
    if title_code != ine_code:
        raise SigpacMunicipalityNotListedError(
            ine_code, f"el título de la entrada {wanted} es de otro código ({title_code})"
        )
    links = [
        link.get("href", "").strip()
        for link in entry.findall(f"{_ATOM}link")
        if link.get("rel") == "alternate"
    ]
    if len(links) != 1 or not links[0]:
        raise SigpacMunicipalityNotListedError(
            ine_code,
            f"la entrada {wanted} del feed de servicio no trae exactamente un enlace al feed "
            f"del municipio ({len(links)})",
        )
    return _allowed(ine_code, links[0], "al feed del municipio"), name


def parse_dataset_feed(body: bytes, ine_code: str) -> tuple[str, str]:
    """`(url del ZIP, <updated> de su entrada)` del feed del municipio."""
    root = _root(body)
    found: list[tuple[str, str]] = []
    for entry in root.findall(f"{_ATOM}entry"):
        for link in entry.findall(f"{_ATOM}link"):
            if link.get("rel") == "section" and link.get("type") == _SHAPEFILE_TYPE:
                found.append((link.get("href", "").strip(), _text(entry.find(f"{_ATOM}updated"))))
    if len(found) != 1:
        raise SigpacMunicipalityNotListedError(
            ine_code,
            f"el feed del municipio no trae exactamente un enlace Shapefile ({len(found)})",
        )
    href, updated = found[0]
    if not href:
        raise SigpacMunicipalityNotListedError(ine_code, "el enlace Shapefile no tiene URL")
    if not updated:
        raise SigpacMunicipalityNotListedError(
            ine_code, "la entrada del ZIP en el feed del municipio no trae <updated>"
        )
    return _allowed(ine_code, href, "al ZIP"), updated
