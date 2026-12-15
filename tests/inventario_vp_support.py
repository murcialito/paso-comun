"""Lectura stdlib de la hoja del inventario de vías pecuarias de la Comunidad de Madrid
(«Datos a mayo de 2026», fixture de #604) para el test de contraste de #618 (ADR 0113).

Sin dependencias: `zipfile` y `xml.etree.ElementTree`. Localiza la hoja `TABLACOMPLETA` por
`xl/workbook.xml` y sus relaciones, lee `xl/sharedStrings.xml` y devuelve una fila por vía,
con las columnas localizadas por el texto de su cabecera **normalizado** (sin tildes, en
minúsculas y con los espacios plegados), nunca por la letra de la columna.

Cabeceras reales usadas (tal como salen normalizadas; ver `HEADERS`): el código de la vía
(`COD_VP`, sin el sufijo `,n` de tramo que lleva el `CD_VP` de la IDEM), el código INE del
municipio, las fechas de aprobación y de publicación de la clasificación y su boletín, el
deslinde (fecha y si es total o parcial) y el amojonamiento (fecha).

Las fechas de la hoja son números de serie de Excel (días desde 1899-12-30) o texto
`dd/mm/aaaa`; `cell_date` las convierte a `date` y devuelve None si la celda está vacía o
no es una fecha.
"""

import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.application.associate_legal_statuses import AssociateLegalStatusesUseCase
from parcel_intel.domain.legal_status import LegalAct, MunicipalLegalStatusReport, TrailLegalStatus
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "inventario_vp_2023"
    / "inventario_vp_mayo_2026.xlsx"
)
SHEET_NAME = "TABLACOMPLETA"

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS = {"m": _MAIN}
_CELL_RE = re.compile(r"([A-Z]+)([0-9]+)")
_EXCEL_EPOCH = date(1899, 12, 30)


def normalize_header(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    folded = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(folded.split())


def _column_index(letters: str) -> int:
    index = 0
    for letter in letters:
        index = index * 26 + (ord(letter) - ord("A") + 1)
    return index - 1


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    return [
        "".join(t.text or "" for t in item.iter(f"{{{_MAIN}}}t"))
        for item in root.findall("m:si", _NS)
    ]


def _sheet_path(archive: zipfile.ZipFile, name: str) -> str:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rel_id = None
    for sheet in workbook.iter(f"{{{_MAIN}}}sheet"):
        if sheet.get("name") == name:
            rel_id = sheet.get(f"{{{_REL}}}id")
    if rel_id is None:
        raise LookupError(f"el libro no tiene la hoja {name}")
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.iter(f"{{{_PKG_REL}}}Relationship"):
        if rel.get("Id") == rel_id:
            target = rel.get("Target") or ""
            return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    raise LookupError("relación de la hoja no encontrada")


def read_rows(path: Path = FIXTURE, sheet: str = SHEET_NAME) -> list[list[str]]:
    """Filas de la hoja como listas de cadenas (vacía = "")."""
    with zipfile.ZipFile(path) as archive:
        strings = _shared_strings(archive)
        root = ET.fromstring(archive.read(_sheet_path(archive, sheet)))
    rows: list[list[str]] = []
    for row in root.iter(f"{{{_MAIN}}}row"):
        values: dict[int, str] = {}
        for cell in row.findall("m:c", _NS):
            match = _CELL_RE.fullmatch(cell.get("r") or "")
            if match is None:
                continue
            kind = cell.get("t")
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{{{_MAIN}}}t"))
            else:
                node = cell.find("m:v", _NS)
                raw = node.text if node is not None and node.text is not None else ""
                text = strings[int(raw)] if kind == "s" and raw else raw
            values[_column_index(match.group(1))] = text
        if values:
            width = max(values) + 1
            rows.append([values.get(i, "") for i in range(width)])
    return rows


def cell_dates(value: str) -> set[date]:
    """Fechas de una celda: `dd/mm/aaaa`, `dd/mm/aa` (siglo XX: la hoja usa dos cifras en
    las aprobaciones de clasificación, todas anteriores a 2000) o número de serie de Excel.
    Una celda con texto («Resol. ICONA 20/04/1972», «OM 20/05/1974») da las fechas que
    contiene."""
    value = value.strip()
    if not value:
        return set()
    found = {
        date(
            int(year) if len(year) == 4 else 1900 + int(year),
            int(month),
            int(day),
        )
        for day, month, year in _DATE_RE.findall(value)
    }
    if found:
        return found
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", value) and float(value) >= 1000:
        return {_EXCEL_EPOCH + timedelta(days=int(float(value)))}
    return set()


_DATE_RE = re.compile(r"(?<![0-9])([0-9]{1,2})/([0-9]{1,2})/([0-9]{4}|[0-9]{2})(?![0-9])")

# Cabeceras normalizadas de la fila de títulos (fila 4 de la hoja). «BOLETÍN» se repite: el
# de cada publicación es la columna siguiente a la suya (`_after`).
HEADERS = {
    "codigo": "cod_vp",
    "clasificacion_aprobacion": "clasificacion norma aprobacion",
    "clasificacion_publicacion": "clasificacion publicacion",
    "clasificacion_otra_publicacion": "clasificacion publicacion otro boletin",
    "clasificacion_otro_boletin": "boletin publicacion",
    "modificaciones": "modificaciones clasificacion",
    "modificaciones_publicacion": "publicacion modificaciones clasificacion",
    "deslindada": "deslindada",
    "deslinde_total": "deslinde total aprobacion",
    "deslinde_total_publicacion": "deslinde total publicacion",
    "deslinde_parcial": "deslinde parcial aprobacion",
    "deslinde_parcial_publicacion": "deslinde parcial publicacion",
    "amojonamiento_total": "amojonamiento total aprobacion",
    "amojonamiento_total_publicacion": "amojonamiento total publicacion",
    "amojonamiento_parcial": "amojonamiento parcial aprobacion",
    "amojonamiento_parcial_publicacion": "amojonamiento parcial publicacion",
}
BOLETIN = "boletin"


@dataclass(frozen=True)
class InventoryRow:
    """Una fila de la hoja (una vía o un tramo, por `COD_VP`), con sus celdas por campo."""

    code: str
    cells: dict[str, str]

    @property
    def ine(self) -> str:
        return self.code[:5]

    def dates(self, *fields: str) -> set[date]:
        result: set[date] = set()
        for field in fields:
            result |= cell_dates(self.cells[field])
        return result

    def bulletins(self) -> dict[str, set[date]]:
        """Publicaciones de la clasificación por boletín (`BOE`, `BOP`...)."""
        result: dict[str, set[date]] = {}
        for bulletin, published in (
            ("clasificacion_boletin", "clasificacion_publicacion"),
            ("clasificacion_otro_boletin", "clasificacion_otra_publicacion"),
        ):
            name = self.cells[bulletin].strip().upper()
            if name:
                result.setdefault(name, set()).update(self.dates(published))
        return result


def _header_row(rows: list[list[str]]) -> int:
    for position, row in enumerate(rows):
        if any(normalize_header(cell) == HEADERS["codigo"] for cell in row):
            return position
    raise LookupError("la hoja no tiene la fila de cabeceras")


def read_inventory(path: Path = FIXTURE) -> dict[str, InventoryRow]:
    """Filas de la hoja por `COD_VP` (con el sufijo `,n` de tramo, como el `CD_VP` de la
    IDEM)."""
    rows = read_rows(path)
    header_at = _header_row(rows)
    headers = [normalize_header(cell) for cell in rows[header_at]]
    columns: dict[str, int] = {}
    for field, header in HEADERS.items():
        if headers.count(header) != 1:
            raise LookupError(f"cabecera ausente o repetida: {header}")
        columns[field] = headers.index(header)
    after = columns["clasificacion_publicacion"] + 1
    if headers[after] != BOLETIN:
        raise LookupError("tras la publicación de la clasificación no viene su boletín")
    columns["clasificacion_boletin"] = after
    result: dict[str, InventoryRow] = {}
    for row in rows[header_at + 2 :]:
        padded = row + [""] * (len(headers) - len(row))
        code = padded[columns["codigo"]].strip()
        if not re.fullmatch(r"28[0-9]{3}[0-9A-Z]{2}(,[0-9]+)?", code):
            continue
        if code in result:
            raise LookupError("COD_VP repetido en la hoja")
        result[code] = InventoryRow(code, {f: padded[c] for f, c in columns.items()})
    return result


# --- Contraste de lo curado con la hoja (CA8 de #618) --------------------------------------
#
# Por acto curado de una vía que casa con la IDEM (las huérfanas no se contrastan), sobre las
# filas de la hoja de los `CD_VP` de sus tramos casados que alcanza el acto:
# - `clasificacion` de boletín: la fecha de aprobación de la hoja (o una fecha de su columna
#   de modificaciones de la clasificación, si la orden modificó una anterior) = `order_date`
#   de la orden; si la hoja da la publicación en el BOE, su fecha = la de `/boe/dias/` del
#   PDF de la orden. Si la hoja solo da otro boletín (BOP), no hay boletín que contrastar.
# - `clasificacion` de inventario: fecha de aprobación = `act_date`, y la hoja no da boletín
#   (si lo da, hay que curar la orden: un acto de boletín manda).
# - `deslinde_aprobado` (cualquier origen): `via_completa`, todas las filas con deslinde
#   total de esa fecha; lista de tramos, esas filas con deslinde total de esa fecha;
#   `sin_tramo_asignado`, alguna fila con deslinde (total o parcial) de esa fecha. La fecha
#   de aprobación de la hoja debe ser `act_date` o, en uno de boletín, `published_on` de su
#   disposición (la columna de publicación de la hoja no se usa).
# - `amojonamiento`: alguna fila alcanzada con amojonamiento (total o parcial) de esa fecha
#   de aprobación, con la misma regla.
# - `deslinde_inicio`, `deslinde_informacion_publica`, `antecedente_acuerdo_municipal` y lo
#   que solo da el BOPM: no se contrastan (la hoja no los recoge).
#
# Un desacuerdo da `<ine> <COD_VP>: <campo> no coincide con el inventario`, sin valores.

_BOE_DAY_RE = re.compile(r"/boe/dias/([0-9]{4})/([0-9]{2})/([0-9]{2})/")


def _problem(ine: str, code: str, field: str) -> str:
    return f"{ine} {code}: {field} no coincide con el inventario"


def _boe_day(pdf_url: str) -> date:
    match = _BOE_DAY_RE.search(pdf_url)
    assert match is not None
    return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def contrast_municipality(
    ine: str,
    statuses: tuple[TrailLegalStatus, ...],
    matched: dict[str, dict[int | None, str]],
    pdf_urls: dict[str, str],
    inventory: dict[str, InventoryRow],
) -> list[str]:
    """Problemas del contraste de un municipio. `matched`: por nombre de vía curada, el
    `CD_VP` de cada tramo casado (None = vía de un solo tramo); `pdf_urls`: PDF de cada orden
    del BOE de `anchuras.json`."""
    problems: list[str] = []
    for status in statuses:
        sections = matched.get(status.name)
        if not sections:
            continue  # huérfana: no se contrasta
        for act in status.acts:
            if act.origin == "bocm_historico":
                continue  # (#810) lo da el BOCM histórico, no la hoja del inventario
            if act.scope.kind == "tramos":
                codes = [sections[s] for s in act.scope.sections if s in sections]
            else:
                codes = [sections[s] for s in sorted(sections, key=lambda s: s or 0)]
            rows: list[tuple[str, InventoryRow]] = []
            for code in codes:
                row = inventory.get(code)
                if row is None:
                    problems.append(_problem(ine, code, "código"))
                else:
                    rows.append((code, row))
            problems += _contrast_act(ine, act, rows, pdf_urls)
    return problems


def _accepted(act: LegalAct) -> set[date]:
    return {act.act_date} | ({act.published_on} if act.published_on else set())


def _contrast_classification(
    ine: str, act: LegalAct, rows: list[tuple[str, InventoryRow]], pdf_urls: dict[str, str]
) -> list[str]:
    problems: list[str] = []
    for code, row in rows:
        approval = row.dates("clasificacion_aprobacion")
        if act.origin == "inventario_comunidad":
            if act.act_date not in approval:
                problems.append(_problem(ine, code, "fecha de clasificación"))
            if row.bulletins():
                problems.append(_problem(ine, code, "boletín de la clasificación"))
            continue
        boe: set[date] | None
        if act.act_date in approval:
            boe = row.bulletins().get("BOE")
        elif act.act_date in row.dates("modificaciones"):
            text = row.cells["modificaciones_publicacion"]
            boe = cell_dates(text.split("BOE", 1)[1]) if "BOE" in text else None
        else:
            problems.append(_problem(ine, code, "fecha de clasificación"))
            continue
        if boe is not None and _boe_day(pdf_urls[act.identifier]) not in boe:
            problems.append(_problem(ine, code, "publicación en el BOE"))
    return problems


def _surveyed(row: InventoryRow, accepted: set[date], *, total_only: bool) -> bool:
    fields = ["deslinde_total"]
    if not total_only:
        fields.append("deslinde_parcial")
    return row.cells["deslindada"].strip() == "1" and bool(row.dates(*fields) & accepted)


def _contrast_act(
    ine: str, act: LegalAct, rows: list[tuple[str, InventoryRow]], pdf_urls: dict[str, str]
) -> list[str]:
    first = rows[0][0] if rows else "-"
    if act.kind == "clasificacion":
        return _contrast_classification(ine, act, rows, pdf_urls)
    if act.kind == "deslinde_aprobado":
        accepted = _accepted(act)
        if act.scope.kind == "sin_tramo_asignado":
            if any(_surveyed(row, accepted, total_only=False) for _, row in rows):
                return []
            return [_problem(ine, first, "deslinde")]
        return [
            _problem(ine, code, "deslinde")
            for code, row in rows
            if not _surveyed(row, accepted, total_only=True)
        ]
    if act.kind == "amojonamiento":
        fields = ("amojonamiento_total", "amojonamiento_parcial")
        if not any(row.dates(*fields) & _accepted(act) for _, row in rows):
            return [_problem(ine, first, "amojonamiento")]
    return []


def contrast(
    curated: Path,
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    inventory: dict[str, InventoryRow],
) -> list[str]:
    """Contraste de todos los `estado_juridico.json` de `curated` con la hoja: asocia cada
    fichero con la capa de la IDEM (como `estado-juridico-vias`) y compara cada acto de
    cada vía casada (ver arriba). Lista vacía = coinciden."""
    # Los hallazgos del BOCM histórico viven en la carpeta hermana (#810).
    historic = curated.parent / "bocm_historico"
    use_case = AssociateLegalStatusesUseCase(
        CuratedLegalStatusCatalog(curated, historic if historic.is_dir() else None),
        CuratedLegalWidthCatalog(curated),
    )
    widths = CuratedLegalWidthCatalog(curated)
    problems: list[str] = []
    for path in sorted(curated.glob("*/estado_juridico.json")):
        ine = path.parent.name
        [report] = use_case.execute(layers, [ine])
        assert isinstance(report, MunicipalLegalStatusReport), report
        statuses = use_case.load_statuses(ine)
        assert isinstance(statuses, tuple)
        matched: dict[str, dict[int | None, str]] = {}
        for match in report.matches:
            if match.unit is not None:
                matched.setdefault(match.unit.name, {})[match.unit.section] = match.trail_code
        catalog = widths.get_catalog(ine)
        pdf_urls = {} if catalog is None else {o.identifier: o.pdf_url for o in catalog.orders}
        problems += contrast_municipality(ine, statuses, matched, pdf_urls, inventory)
    return problems
