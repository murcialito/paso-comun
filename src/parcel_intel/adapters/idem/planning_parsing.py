import xml.etree.ElementTree as ET
from datetime import date
from typing import TypedDict

from parcel_intel.domain.geometry import Ring

_GML_NS = "http://www.opengis.net/gml/3.2"
_FEATURE_LOCAL_NAME = "VPLA_V_CLASIFICACION"

ALLOWED_FIELDS = (
    "CDID",
    "CD_MUNICIPIO",
    "DS_CLASIF_GEN",
    "DS_CLASIF_DET",
    "DS_DOCU",
    "FC_AC",
    "FC_BOCM",
)
"""Lista blanca de campos que se leen (más la geometría). Cualquier otro campo de la capa
(`DS_NOTAS`, `DS_LEY`, `NM_AREA`...) no se lee: `_child_text` rechaza lo que no esté aquí."""


RawParts = tuple[tuple[Ring, tuple[Ring, ...]], ...]


class RawPlanningPolygon(TypedDict):
    record_id: str
    municipality_code: str
    general_classification: str
    detailed_classification: str
    instrument: str
    approval_date: date | None
    bocm_date: date | None
    parts: RawParts


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(feature: ET.Element, local_name: str) -> str:
    if local_name not in ALLOWED_FIELDS:
        raise ValueError(f"campo fuera de la lista blanca: {local_name}")
    child = next((c for c in feature if _local_name(c.tag) == local_name), None)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _parse_date(raw: str) -> date | None:
    # Las fechas llegan con sufijo `Z` de huso («1985-01-30Z»); vacío = sin dato.
    if not raw:
        return None
    return date.fromisoformat(raw.rstrip("Z"))


def _ring_from(boundary: ET.Element) -> Ring | None:
    pos_list = boundary.find(f".//{{{_GML_NS}}}posList")
    if pos_list is None or pos_list.text is None:
        return None
    values = [float(v) for v in pos_list.text.split()]
    return tuple(zip(values[0::2], values[1::2], strict=True))


def _parts_from_feature(feature: ET.Element) -> RawParts:
    # Cada `gml:Polygon` es una parte con su `gml:exterior` y sus `gml:interior` (huecos,
    # historia #494). Un `gml:interior` fuera de un `gml:Polygon` no se sabe a qué parte
    # pertenece: falla el parseo.
    parts: list[tuple[Ring, tuple[Ring, ...]]] = []
    interiors_seen = 0
    for polygon in feature.iter(f"{{{_GML_NS}}}Polygon"):
        interior_elements = polygon.findall(f"{{{_GML_NS}}}interior")
        interiors_seen += len(interior_elements)
        exterior_element = polygon.find(f"{{{_GML_NS}}}exterior")
        exterior = _ring_from(exterior_element) if exterior_element is not None else None
        if exterior is None:
            continue
        holes = tuple(ring for el in interior_elements if (ring := _ring_from(el)) is not None)
        parts.append((exterior, holes))
    if interiors_seen != sum(1 for _ in feature.iter(f"{{{_GML_NS}}}interior")):
        raise ValueError("anillo interior fuera de un gml:Polygon")
    return tuple(parts)


def parse_number_matched(xml_bytes: bytes) -> int | None:
    """`numberMatched` de la `FeatureCollection`, o `None` si falta o no es numérico."""
    raw = ET.fromstring(xml_bytes).get("numberMatched")
    return int(raw) if raw is not None and raw.isdigit() else None


def parse_wfs_planning_polygons(xml_bytes: bytes) -> list[RawPlanningPolygon]:
    """Parsea un `GetFeature` de `UsoDelSuelo:VPLA_V_CLASIFICACION`. Una colección vacía
    produce una lista vacía."""
    root = ET.fromstring(xml_bytes)
    polygons: list[RawPlanningPolygon] = []
    for feature in root.iter():
        if _local_name(feature.tag) != _FEATURE_LOCAL_NAME:
            continue
        polygons.append(
            {
                "record_id": _child_text(feature, "CDID"),
                "municipality_code": _child_text(feature, "CD_MUNICIPIO"),
                "general_classification": _child_text(feature, "DS_CLASIF_GEN"),
                "detailed_classification": _child_text(feature, "DS_CLASIF_DET"),
                "instrument": _child_text(feature, "DS_DOCU"),
                "approval_date": _parse_date(_child_text(feature, "FC_AC")),
                "bocm_date": _parse_date(_child_text(feature, "FC_BOCM")),
                "parts": _parts_from_feature(feature),
            }
        )
    return polygons
