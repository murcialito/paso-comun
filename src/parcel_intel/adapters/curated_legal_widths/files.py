"""Lectura estricta de la anchura legal curada de las vías pecuarias — historia #283,
ADR 0073.

`<root>/<ine>/anchuras.json` (por defecto `curated/vias_pecuarias/`) es la transcripción
humana de las órdenes de clasificación del BOE, versionada en un repo **público**.
Formato cerrado y sin texto libre:

    {"municipio": "28180",
     "ordenes": [{"id": "BOE-A-1969-49149", "tipo": "clasificacion",
                  "fecha_orden": "1969-10-08", "url_ficha": "...", "url_pdf": "...",
                  "fecha_descarga": "2026-11-27", "licencia": "...", "atribucion": "...",
                  "frase_deslinde": true}],
     "vias": [{"nombre": "Vereda del Cañuelo", "clase": "vereda",
               "orden": "BOE-A-1969-49149", "cd_vp_idem": "opcional",
               "anchuras": [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": 20.89}]}]}

Desde #794 (ADR 0139) una orden puede ser `"tipo": "cumplimiento_de_sentencia"` con
`"anula": "<id de otra orden del fichero, de fecha anterior>"` (obligatorio en ese tipo y
prohibido en los demás) y `frase_deslinde: false`; nunca es la `orden` de una vía. Las vías
cuya clasificación anula llevan en todos sus tramos
`{"tramo": n, "estado": "clasificacion_anulada", "anulada_por": "<id>"}`, sin cifra.

Un fichero ausente es «sin orden localizada» (`None`); uno que existe y no vale lanza
`LegalWidthCatalogFileError`. Con stdlib `json`, no pydantic (lección de #168): los
mensajes nombran campo y posición («orden 2», «vía 3, anchura 1») y cuentan las claves
desconocidas sin nombrarlas; nunca repiten un valor del fichero.
"""

import json
import math
import re
from datetime import date
from pathlib import Path

from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_IDENTIFIER_RE,
    BOE_PDF_URL_RE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    CLASSIFYING_ORDER_KINDS,
    IDEM_TRAIL_CODE_RE,
    LEGAL_WIDTH_STATUSES,
    LIVESTOCK_TRAIL_CLASSES,
    ORDER_KINDS,
    ClassificationOrder,
    ClassifiedLivestockTrail,
    InvalidLegalWidthError,
    LegalWidth,
    LegalWidthCatalog,
    LegalWidthStatus,
    LivestockTrailClass,
    OrderKind,
    boe_record_url,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import LegalWidthCatalogFileError

FILE_NAME = "anchuras.json"

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_TOP_KEYS = frozenset({"municipio", "ordenes", "vias"})
_ORDER_KEYS = frozenset(
    {
        "id",
        "tipo",
        "fecha_orden",
        "url_ficha",
        "url_pdf",
        "fecha_descarga",
        "licencia",
        "atribucion",
        "frase_deslinde",
    }
)
_ORDER_OPTIONAL = frozenset({"anula"})
_TRAIL_REQUIRED = frozenset({"nombre", "clase", "orden", "anchuras"})
_TRAIL_OPTIONAL = frozenset({"cd_vp_idem"})
_WIDTH_BASE = frozenset({"tramo", "estado"})
_WIDTH_FIGURES: dict[LegalWidthStatus, frozenset[str]] = {
    "fijada_en_orden": frozenset({"metros"}),
    "pendiente_de_deslinde": frozenset({"metros"}),
    "variable_con_minimo": frozenset({"minimo_metros"}),
    "sin_anchura_en_orden": frozenset(),
    "clasificacion_anulada": frozenset({"anulada_por"}),
}


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `LegalWidthCatalogFileError`."""


def _object(value: object, what: str) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise _Invalid(f"{what} debe ser un objeto JSON")
    return {str(k): v for k, v in value.items()}


def _check_keys(
    data: dict[str, object], required: frozenset[str], allowed: frozenset[str], what: str
) -> None:
    missing = sorted(required - set(data))
    unknown = len(set(data) - allowed)
    if missing or unknown:
        parts = []
        if missing:
            parts.append(f"falta {', '.join(missing)}")
        if unknown:
            parts.append(f"{unknown} claves desconocidas")
        raise _Invalid(f"{what}: {'; '.join(parts)}")


def _list(value: object, what: str) -> list[object]:
    if not isinstance(value, list) or not value:
        raise _Invalid(f"{what} debe ser una lista no vacía")
    return value


def _text(data: dict[str, object], key: str, where: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise _Invalid(f"{where}: {key} debe ser texto no vacío")
    return value


def _iso_date(data: dict[str, object], key: str, where: str) -> date:
    value = data[key]
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError as exc:
        raise _Invalid(f"{where}: {key} no es una fecha ISO (AAAA-MM-DD)") from exc


def _number(data: dict[str, object], key: str, where: str) -> float:
    value = data[key]
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value <= 0
    ):
        raise _Invalid(f"{where}: {key} debe ser un número mayor que 0")
    return float(value)


def _parse_order(raw: object, position: int) -> ClassificationOrder:
    where = f"orden {position}"
    data = _object(raw, where)
    _check_keys(data, _ORDER_KEYS, _ORDER_KEYS | _ORDER_OPTIONAL, where)
    identifier = _text(data, "id", where)
    if not BOE_IDENTIFIER_RE.fullmatch(identifier):
        raise _Invalid(f"{where}: id no cumple ^BOE-A-AAAA-N$")
    order_kind = _order_kind(data["tipo"])
    if order_kind is None:
        raise _Invalid(f"{where}: tipo no reconocido (válidos: {', '.join(ORDER_KINDS)})")
    annuls = data.get("anula")
    if order_kind == "cumplimiento_de_sentencia":
        if "anula" not in data:
            raise _Invalid(f"{where}: falta anula en una orden de cumplimiento de sentencia")
        if not isinstance(annuls, str) or not BOE_IDENTIFIER_RE.fullmatch(annuls):
            raise _Invalid(f"{where}: anula no cumple ^BOE-A-AAAA-N$")
        if annuls == identifier:
            raise _Invalid(f"{where}: anula no puede ser la propia orden")
    elif "anula" in data:
        raise _Invalid(f"{where}: anula solo vale en cumplimiento_de_sentencia")
    order_date = _iso_date(data, "fecha_orden", where)
    retrieved_at = _iso_date(data, "fecha_descarga", where)
    if retrieved_at < order_date:
        raise _Invalid(f"{where}: fecha_descarga es anterior a fecha_orden")
    if data["url_ficha"] != boe_record_url(identifier):
        raise _Invalid(f"{where}: url_ficha no es la ficha del BOE de la orden")
    pdf_url = data["url_pdf"]
    if not isinstance(pdf_url, str) or not BOE_PDF_URL_RE.fullmatch(pdf_url):
        raise _Invalid(f"{where}: url_pdf no es un PDF de la sede del BOE")
    if data["licencia"] != BOE_REUSE_LICENSE:
        raise _Invalid(f"{where}: licencia no es la de reutilización del BOE")
    if data["atribucion"] != BOE_ATTRIBUTION:
        raise _Invalid(f"{where}: atribucion no es la del BOE")
    survey_clause = data["frase_deslinde"]
    if not isinstance(survey_clause, bool):
        raise _Invalid(f"{where}: frase_deslinde debe ser true o false")
    try:
        return ClassificationOrder(
            identifier=identifier,
            kind=order_kind,
            order_date=order_date,
            record_url=boe_record_url(identifier),
            pdf_url=pdf_url,
            attribution=BOE_ATTRIBUTION,
            survey_clause=survey_clause,
            provenance=Provenance(
                source=BOE_SOURCE,
                url=pdf_url,
                retrieved_at=retrieved_at,
                license=BOE_REUSE_LICENSE,
                redistribution=Redistribution.INTERNAL_ONLY,
            ),
            annuls=annuls if isinstance(annuls, str) else None,
        )
    except InvalidLegalWidthError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _order_kind(value: object) -> OrderKind | None:
    for kind in ORDER_KINDS:
        if value == kind:
            return kind
    return None


def _parse_width(raw: object, where: str, orders: dict[str, ClassificationOrder]) -> LegalWidth:
    data = _object(raw, where)
    status = _status(data.get("estado"))
    if status is None:
        _check_keys(
            data, _WIDTH_BASE, _WIDTH_BASE | {"metros", "minimo_metros", "anulada_por"}, where
        )
        raise _Invalid(
            f"{where}: estado no reconocido (válidos: {', '.join(LEGAL_WIDTH_STATUSES)})"
        )
    figures = _WIDTH_FIGURES[status]
    if status != "clasificacion_anulada" and "anulada_por" in data:
        raise _Invalid(f"{where}: anulada_por solo vale en clasificacion_anulada")
    if status == "clasificacion_anulada" and ("metros" in data or "minimo_metros" in data):
        raise _Invalid(f"{where}: clasificacion_anulada no lleva cifra")
    _check_keys(data, _WIDTH_BASE | figures, _WIDTH_BASE | figures, where)
    section = data["tramo"]
    if isinstance(section, bool) or not isinstance(section, int) or section < 1:
        raise _Invalid(f"{where}: tramo debe ser un entero mayor o igual que 1")
    metres = _number(data, "metros", where) if "metros" in figures else None
    minimum = _number(data, "minimo_metros", where) if "minimo_metros" in figures else None
    annulled_by: ClassificationOrder | None = None
    if "anulada_por" in figures:
        annulling_id = data["anulada_por"]
        if not isinstance(annulling_id, str) or annulling_id not in orders:
            raise _Invalid(f"{where}: anulada_por no está declarada en ordenes")
        annulled_by = orders[annulling_id]
        if annulled_by.kind != "cumplimiento_de_sentencia":
            raise _Invalid(f"{where}: anulada_por no es una orden de cumplimiento de sentencia")
    try:
        return LegalWidth(
            section=section,
            status=status,
            metres=metres,
            minimum_m=minimum,
            annulled_by=annulled_by,
        )
    except InvalidLegalWidthError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _status(value: object) -> LegalWidthStatus | None:
    for status in LEGAL_WIDTH_STATUSES:
        if value == status:
            return status
    return None


def _trail_class(value: object, where: str) -> LivestockTrailClass:
    for trail_class in LIVESTOCK_TRAIL_CLASSES:
        if value == trail_class:
            return trail_class
    raise _Invalid(f"{where}: clase no reconocida (válidas: {', '.join(LIVESTOCK_TRAIL_CLASSES)})")


def _parse_trail(
    raw: object,
    position: int,
    municipality_code: str,
    orders: dict[str, ClassificationOrder],
) -> ClassifiedLivestockTrail:
    where = f"vía {position}"
    data = _object(raw, where)
    _check_keys(data, _TRAIL_REQUIRED, _TRAIL_REQUIRED | _TRAIL_OPTIONAL, where)
    name = _text(data, "nombre", where)
    trail_class = _trail_class(data["clase"], where)
    order_id = data["orden"]
    if not isinstance(order_id, str) or order_id not in orders:
        raise _Invalid(f"{where}: orden no está declarada en ordenes")
    if orders[order_id].kind not in CLASSIFYING_ORDER_KINDS:
        raise _Invalid(f"{where}: orden no es de clasificación ni de modificación")
    idem_code = data.get("cd_vp_idem")
    if idem_code is not None and (
        not isinstance(idem_code, str) or not IDEM_TRAIL_CODE_RE.fullmatch(idem_code)
    ):
        raise _Invalid(f"{where}: cd_vp_idem no tiene la forma de un CD_VP")
    widths = tuple(
        _parse_width(item, f"{where}, anchura {k}", orders)
        for k, item in enumerate(_list(data["anchuras"], f"{where}: anchuras"), start=1)
    )
    if any(
        width.annulled_by is not None and width.annulled_by.annuls != order_id for width in widths
    ):
        raise _Invalid(f"{where}: anulada_por no anula la orden de la vía")
    try:
        return ClassifiedLivestockTrail(
            name=name,
            trail_class=trail_class,
            municipality_code=municipality_code,
            widths=widths,
            order=orders[order_id],
            idem_trail_code=idem_code,
        )
    except InvalidLegalWidthError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _load(text: str) -> object:
    """Comprobación previa sobre el texto entero y `json.loads`, sin repetir valores."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc


def parse_legal_widths(text: str, municipality_code: str) -> LegalWidthCatalog:
    """Valida el texto completo de un `anchuras.json`; lanza `_Invalid` con el motivo."""
    top = _object(_load(text), "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise _Invalid("municipio no coincide con el directorio")
    orders: dict[str, ClassificationOrder] = {}
    for position, raw in enumerate(_list(top["ordenes"], "ordenes"), start=1):
        order = _parse_order(raw, position)
        if order.identifier in orders:
            raise _Invalid(f"orden {position}: id repetido")
        orders[order.identifier] = order
    for position, order in enumerate(orders.values(), start=1):
        if order.annuls is None:
            continue
        annulled = orders.get(order.annuls)
        if annulled is None:
            raise _Invalid(f"orden {position}: anula no está declarada en ordenes")
        if annulled.order_date >= order.order_date:
            raise _Invalid(f"orden {position}: anula una orden de fecha igual o posterior")
    trails = tuple(
        _parse_trail(raw, position, municipality_code, orders)
        for position, raw in enumerate(_list(top["vias"], "vias"), start=1)
    )
    cited = {trail.order.identifier for trail in trails} | {
        width.annulled_by.identifier
        for trail in trails
        for width in trail.widths
        if width.annulled_by is not None
    }
    for position, identifier in enumerate(orders, start=1):
        if identifier not in cited:
            raise _Invalid(f"orden {position}: ninguna vía la cita")
    try:
        return LegalWidthCatalog(municipality_code, tuple(orders.values()), trails)
    except InvalidLegalWidthError as exc:
        raise _Invalid(str(exc)) from exc


class CuratedLegalWidthCatalog:
    """Implementa `LegalWidthCatalogPort` sobre `<root>/<ine>/anchuras.json`."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self.path(municipality_code)
        if not path.is_file():
            return None
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise LegalWidthCatalogFileError(str(path), "no es UTF-8") from exc
        except OSError as exc:
            raise LegalWidthCatalogFileError(str(path), "no se puede leer") from exc
        try:
            return parse_legal_widths(text, municipality_code)
        except _Invalid as exc:
            raise LegalWidthCatalogFileError(str(path), str(exc)) from exc
