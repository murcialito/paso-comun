"""Lectura estricta del estado jurídico curado de las vías pecuarias — historia #390,
ADR 0082.

`<root>/<ine>/estado_juridico.json` (por defecto `curated/vias_pecuarias/`) es la
transcripción humana de las disposiciones de los boletines, versionada en un repo
**público**. Formato cerrado; el único texto libre es `tramo_descrito`:

    {"municipio": "28180",
     "disposiciones": [{"id": "BOCM-20130417-22", "boletin": "BOCM", "url": "...",
                        "fecha_descarga": "2026-11-29", "licencia": "..."}],
     "vias": [{"nombre": "Vereda del Cañuelo", "numero_tramos": 1, "actos": [
       {"tipo": "clasificacion", "disposicion": "BOE-A-1969-49149", "alcance": "via_completa"},
       {"tipo": "deslinde_aprobado", "disposicion": "BOCM-20130417-22", "fecha": "2013-03-08",
        "alcance": "via_completa", "tramo_descrito": "opcional"}]}]}

Desde #618 (ADR 0113) una disposición puede ser una edición de la hoja del inventario de vías
pecuarias de la Comunidad de Madrid, sin boletín:

    {"id": "INVENTARIO-VP-CM-2026-05", "origen": "inventario_comunidad",
     "url": "https://www.comunidad.madrid/transparencia/sites/default/files/open-data/downloads/inventario_vp_mayo_2026.xlsx",
     "fecha_extraccion": "2026-12-05", "licencia": "<literal del aviso legal>"}

La citan solo `clasificacion` (que entonces lleva `fecha`), `deslinde_aprobado` y
`amojonamiento`, con fecha de día no posterior a la extracción.

Desde #810 (ADR 0141) una disposición puede ser un hallazgo revisado del BOCM histórico
1983–2008 (`curated/bocm_historico/`); el boletín, la página y la URL salen del hallazgo, no
se copian:

    {"id": "bh-NNN", "origen": "bocm_historico", "fecha_descarga": "2026-12-14",
     "licencia": "<la del BOCM>"}

La citan solo `amojonamiento` (hallazgo de acto `amojonamiento`) y `clasificacion` (hallazgo
`referencia_clasificacion`), sin `fecha` (es la del boletín). Solo se acepta un hallazgo
revisado, de acto admitido, con huella vigente y del INE del fichero; si no, el municipio
falla entero (ADR 0088 §5).

`fecha_publicacion` solo en las disposiciones del BOE (en BOCM y BOPM sale del id). Una
`clasificacion` de boletín no lleva `fecha`, ni tampoco una
`clasificacion_anulada_sentencia` (ADR 0139: cita la orden de cumplimiento de sentencia de
`anchuras.json`). `alcance`: `"via_completa"`, `"sin_tramo_asignado"` o una
lista de tramos. Un fichero ausente es «sin datos» (`None`); uno que existe y no vale lanza
`LegalStatusCatalogFileError`. Con stdlib `json` (lección de #168): los mensajes nombran
campo y posición («disposición 2», «vía 1, acto 3») y cuentan las claves desconocidas sin
nombrarlas; nunca repiten un valor del fichero.
"""

import json
import re
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from parcel_intel.domain.bocm_historic import (
    HistoricFinding,
    InvalidHistoricFindingError,
    InvalidReviewedFindingError,
    admitted_findings,
    parse_bulletin_slug,
    parse_findings,
    parse_reviewed,
)
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BULLETIN_LICENSE,
    BULLETIN_SOURCE,
    BULLETINS,
    HISTORIC_ACT_KINDS,
    HISTORIC_IDENTIFIER_RE,
    HISTORIC_SOURCE,
    INVENTORY_IDENTIFIER_RE,
    INVENTORY_LICENSE,
    INVENTORY_SOURCE,
    LEGAL_ACT_KINDS,
    LEGAL_STATUS_FILE_NAME,
    WIDTH_ORDER_ACT_KINDS,
    ActScope,
    Bulletin,
    BulletinDisposition,
    CuratedLegalAct,
    CuratedTrailLegalStatus,
    DatePrecision,
    Disposition,
    HistoricDisposition,
    InvalidLegalStatusError,
    InventoryDisposition,
    LegalActKind,
    LegalStatusCatalog,
    bulletin_of,
    section_description_problem,
)
from parcel_intel.domain.legal_width import BOE_IDENTIFIER_RE
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import LegalStatusCatalogFileError

FILE_NAME = LEGAL_STATUS_FILE_NAME

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")
_MONTH_RE = re.compile(r"\d{4}-\d{2}")
_TOP_KEYS = frozenset({"municipio", "disposiciones", "vias"})
_DISPOSITION_KEYS = frozenset({"id", "boletin", "url", "fecha_descarga", "licencia"})
_BOE_DISPOSITION_KEYS = _DISPOSITION_KEYS | {"fecha_publicacion"}
_INVENTORY_DISPOSITION_KEYS = frozenset({"id", "origen", "url", "fecha_extraccion", "licencia"})
_INVENTORY_ORIGIN = "inventario_comunidad"
_HISTORIC_DISPOSITION_KEYS = frozenset({"id", "origen", "fecha_descarga", "licencia"})
_HISTORIC_ORIGIN = "bocm_historico"
DEFAULT_HISTORIC_DIR = Path("curated/bocm_historico")
REASON_HISTORIC_FILES = "hallazgos o revisados del BOCM histórico no válidos"
"""Motivo fijo cuando `hallazgos.json` o `revisados.json` no se pueden usar (sin valores)."""
AdmittedFindings = Callable[[], Mapping[str, HistoricFinding]]
_TRAIL_KEYS = frozenset({"nombre", "numero_tramos", "actos"})
_ACT_BASE = frozenset({"tipo", "disposicion", "alcance"})
_ACT_OPTIONAL = frozenset({"tramo_descrito"})


class _Invalid(Exception):
    """Motivo de rechazo, ya sin valores; se convierte en `LegalStatusCatalogFileError`."""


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


def _list(value: object, what: str, *, allow_empty: bool = False) -> list[object]:
    if not isinstance(value, list) or (not value and not allow_empty):
        raise _Invalid(f"{what} debe ser una lista{'' if allow_empty else ' no vacía'}")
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


def _bulletin(value: object) -> Bulletin | None:
    for bulletin in BULLETINS:
        if value == bulletin:
            return bulletin
    return None


def _kind(value: object) -> LegalActKind | None:
    for kind in LEGAL_ACT_KINDS:
        if value == kind:
            return kind
    return None


def _parse_inventory_disposition(data: dict[str, object], where: str) -> InventoryDisposition:
    _check_keys(data, _INVENTORY_DISPOSITION_KEYS, _INVENTORY_DISPOSITION_KEYS, where)
    if data["origen"] != _INVENTORY_ORIGIN:
        raise _Invalid(f"{where}: origen no reconocido (válidos: {_INVENTORY_ORIGIN})")
    identifier = data["id"]
    if not isinstance(identifier, str) or not INVENTORY_IDENTIFIER_RE.fullmatch(identifier):
        raise _Invalid(f"{where}: id no cumple ^INVENTARIO-VP-CM-AAAA-MM$")
    url = _text(data, "url", where)
    extracted_on = _iso_date(data, "fecha_extraccion", where)
    if data["licencia"] != INVENTORY_LICENSE:
        raise _Invalid(f"{where}: licencia no es la del aviso legal del Portal de Transparencia")
    try:
        return InventoryDisposition(
            identifier=identifier,
            url=url,
            extracted_on=extracted_on,
            provenance=Provenance(
                source=INVENTORY_SOURCE,
                url=url,
                retrieved_at=extracted_on,
                license=INVENTORY_LICENSE,
                redistribution=Redistribution.INTERNAL_ONLY,
            ),
        )
    except InvalidLegalStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _parse_historic_disposition(
    data: dict[str, object], where: str, municipality_code: str, admitted: AdmittedFindings | None
) -> HistoricDisposition:
    _check_keys(data, _HISTORIC_DISPOSITION_KEYS, _HISTORIC_DISPOSITION_KEYS, where)
    identifier = data["id"]
    if not isinstance(identifier, str) or not HISTORIC_IDENTIFIER_RE.fullmatch(identifier):
        raise _Invalid(f"{where}: id no cumple ^bh-NNN$")
    retrieved_on = _iso_date(data, "fecha_descarga", where)
    if data["licencia"] != BOCM_LICENSE:
        raise _Invalid(f"{where}: licencia no es la del BOCM")
    finding = None if admitted is None else admitted().get(identifier)
    if finding is None:
        raise _Invalid(
            f"{where}: el hallazgo no está revisado con huella vigente, o no es de un acto admitido"
        )
    if finding.ine != municipality_code:
        raise _Invalid(f"{where}: el INE del hallazgo no es el del fichero")
    try:
        return HistoricDisposition(
            identifier=identifier,
            published_on=parse_bulletin_slug(finding.part_id).published_on,
            page=finding.page,
            url=finding.pdf_url,
            finding_act="amojonamiento"
            if finding.act == "amojonamiento"
            else "referencia_clasificacion",
            provenance=Provenance(
                source=HISTORIC_SOURCE,
                url=finding.pdf_url,
                retrieved_at=retrieved_on,
                license=BOCM_LICENSE,
                redistribution=Redistribution.INTERNAL_ONLY,
            ),
        )
    except InvalidLegalStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _parse_disposition(
    raw: object, position: int, municipality_code: str, admitted: AdmittedFindings | None
) -> Disposition:
    where = f"disposición {position}"
    data = _object(raw, where)
    if data.get("origen") == _HISTORIC_ORIGIN:
        return _parse_historic_disposition(data, where, municipality_code, admitted)
    if "origen" in data:
        return _parse_inventory_disposition(data, where)
    bulletin = _bulletin(data.get("boletin"))
    if bulletin is None:
        _check_keys(data, _DISPOSITION_KEYS, _BOE_DISPOSITION_KEYS, where)
        raise _Invalid(f"{where}: boletin no reconocido (válidos: {', '.join(BULLETINS)})")
    keys = _BOE_DISPOSITION_KEYS if bulletin == "BOE" else _DISPOSITION_KEYS
    _check_keys(data, keys, keys, where)
    identifier = data["id"]
    if not isinstance(identifier, str):
        raise _Invalid(f"{where}: id no cumple el formato de su boletín")
    found = bulletin_of(identifier)
    if found is None:
        raise _Invalid(f"{where}: id no cumple el formato de su boletín")
    if found != bulletin:
        raise _Invalid(f"{where}: boletin no casa con el prefijo del id")
    url = _text(data, "url", where)
    retrieved_at = _iso_date(data, "fecha_descarga", where)
    if data["licencia"] != BULLETIN_LICENSE[bulletin]:
        raise _Invalid(f"{where}: licencia no es la del boletín")
    if bulletin == "BOE":
        published_on = _iso_date(data, "fecha_publicacion", where)
    else:
        match = re.fullmatch(r"BO(?:CM|PM)-(\d{4})(\d{2})(\d{2})-p?\d+", identifier)
        assert match is not None
        try:
            published_on = date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError as exc:
            raise _Invalid(f"{where}: id no lleva una fecha válida") from exc
    try:
        return BulletinDisposition(
            identifier=identifier,
            bulletin=bulletin,
            published_on=published_on,
            url=url,
            provenance=Provenance(
                source=BULLETIN_SOURCE[bulletin],
                url=url,
                retrieved_at=retrieved_at,
                license=BULLETIN_LICENSE[bulletin],
                redistribution=Redistribution.INTERNAL_ONLY,
            ),
        )
    except InvalidLegalStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _scope(value: object, where: str) -> ActScope:
    if value == "via_completa":
        return ActScope("via_completa")
    if value == "sin_tramo_asignado":
        return ActScope("sin_tramo_asignado")
    if isinstance(value, list) and value:
        if any(isinstance(s, bool) or not isinstance(s, int) for s in value):
            raise _Invalid(f"{where}: alcance debe ser una lista de enteros")
        try:
            return ActScope("tramos", tuple(int(s) for s in value))
        except InvalidLegalStatusError as exc:
            raise _Invalid(f"{where}: alcance: {exc}") from exc
    raise _Invalid(
        f"{where}: alcance no reconocido (válidos: via_completa, sin_tramo_asignado o una "
        "lista de tramos)"
    )


def _act_date(
    data: dict[str, object], where: str, bulletin: Bulletin | None
) -> tuple[date, DatePrecision]:
    """`bulletin` None = acto de inventario (solo fecha de día)."""
    value = data["fecha"]
    if isinstance(value, str) and _MONTH_RE.fullmatch(value):
        if bulletin != "BOPM":
            raise _Invalid(f"{where}: fecha con precisión de mes solo vale en el BOPM")
        try:
            return date.fromisoformat(f"{value}-01"), "mes"
        except ValueError as exc:
            raise _Invalid(f"{where}: fecha no es una fecha ISO (AAAA-MM)") from exc
    return _iso_date(data, "fecha", where), "dia"


def _parse_act(raw: object, where: str, dispositions: dict[str, Disposition]) -> CuratedLegalAct:
    data = _object(raw, where)
    kind = _kind(data.get("tipo"))
    if kind is None:
        _check_keys(data, _ACT_BASE, _ACT_BASE | _ACT_OPTIONAL | {"fecha"}, where)
        raise _Invalid(f"{where}: tipo no reconocido (válidos: {', '.join(LEGAL_ACT_KINDS)})")
    raw_id = data.get("disposicion")
    inventory = isinstance(raw_id, str) and INVENTORY_IDENTIFIER_RE.fullmatch(raw_id) is not None
    historic = isinstance(raw_id, str) and HISTORIC_IDENTIFIER_RE.fullmatch(raw_id) is not None
    width_order = kind in WIDTH_ORDER_ACT_KINDS and not inventory and not historic
    required = _ACT_BASE if width_order or historic else _ACT_BASE | {"fecha"}
    _check_keys(data, required, required | _ACT_OPTIONAL, where)
    disposition_id = data["disposicion"]
    if not isinstance(disposition_id, str):
        raise _Invalid(f"{where}: disposicion no cumple el formato de su boletín")
    act_date: date | None
    precision: DatePrecision
    if historic:
        if kind not in HISTORIC_ACT_KINDS:
            raise _Invalid(
                f"{where}: el BOCM histórico solo lo citan clasificacion y amojonamiento"
            )
        if not isinstance(dispositions.get(disposition_id), HistoricDisposition):
            raise _Invalid(f"{where}: disposicion no está declarada en disposiciones")
        act_date = None
        precision = "dia"
    elif inventory:
        if not isinstance(dispositions.get(disposition_id), InventoryDisposition):
            raise _Invalid(f"{where}: disposicion no está declarada en disposiciones")
        act_date, precision = _act_date(data, where, None)
    elif width_order:
        if not BOE_IDENTIFIER_RE.fullmatch(disposition_id):
            what = "clasificación" if kind == "clasificacion" else "anulación"
            raise _Invalid(f"{where}: disposicion de una {what} no cumple ^BOE-A-AAAA-N$")
        act_date = None
        precision = "dia"
    else:
        if bulletin_of(disposition_id) is None:
            raise _Invalid(f"{where}: disposicion no cumple el formato de su boletín")
        declared = dispositions.get(disposition_id)
        if not isinstance(declared, BulletinDisposition):
            raise _Invalid(f"{where}: disposicion no está declarada en disposiciones")
        act_date, precision = _act_date(data, where, declared.bulletin)
    scope = _scope(data["alcance"], where)
    description = data.get("tramo_descrito")
    if "tramo_descrito" in data:
        problem = section_description_problem(description)
        if problem is not None:
            raise _Invalid(f"{where}: tramo_descrito {problem}")
    try:
        return CuratedLegalAct(
            kind=kind,
            disposition_id=disposition_id,
            scope=scope,
            act_date=act_date,
            date_precision=precision,
            section_description=description if isinstance(description, str) else None,
        )
    except InvalidLegalStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _parse_trail(
    raw: object, position: int, dispositions: dict[str, Disposition]
) -> CuratedTrailLegalStatus:
    where = f"vía {position}"
    data = _object(raw, where)
    _check_keys(data, _TRAIL_KEYS, _TRAIL_KEYS, where)
    name = data["nombre"]
    if not isinstance(name, str):
        raise _Invalid(f"{where}: nombre debe ser texto no vacío")
    section_count = data["numero_tramos"]
    if isinstance(section_count, bool) or not isinstance(section_count, int) or section_count < 1:
        raise _Invalid(f"{where}: numero_tramos debe ser un entero mayor que 0")
    acts = tuple(
        _parse_act(item, f"{where}, acto {k}", dispositions)
        for k, item in enumerate(_list(data["actos"], f"{where}: actos"), start=1)
    )
    try:
        return CuratedTrailLegalStatus(name=name, section_count=section_count, acts=acts)
    except InvalidLegalStatusError as exc:
        raise _Invalid(f"{where}: {exc}") from exc


def _load(text: str) -> object:
    """Comprobación previa sobre el texto entero y `json.loads`, sin repetir valores."""
    if CADASTRAL_REFERENCE_RE.search(text) or PARCEL_LOCATOR_RE.search(text):
        raise _Invalid("contiene una referencia catastral o un localizador de parcela")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise _Invalid(f"no es JSON válido (línea {exc.lineno}, columna {exc.colno})") from exc


def parse_legal_statuses(
    text: str, municipality_code: str, admitted: AdmittedFindings | None = None
) -> LegalStatusCatalog:
    """Valida el texto completo de un `estado_juridico.json`; lanza `_Invalid` con el motivo.

    `admitted` da, solo si hace falta, los hallazgos del BOCM histórico que se pueden citar;
    sin él, una disposición `bocm_historico` se rechaza."""
    top = _object(_load(text), "el documento")
    _check_keys(top, _TOP_KEYS, _TOP_KEYS, "el documento")
    if top["municipio"] != municipality_code:
        raise _Invalid("municipio no coincide con el directorio")
    dispositions: dict[str, Disposition] = {}
    raw_dispositions = _list(top["disposiciones"], "disposiciones", allow_empty=True)
    for position, raw in enumerate(raw_dispositions, start=1):
        disposition = _parse_disposition(raw, position, municipality_code, admitted)
        if disposition.identifier in dispositions:
            raise _Invalid(f"disposición {position}: id repetido")
        dispositions[disposition.identifier] = disposition
    trails = tuple(
        _parse_trail(raw, position, dispositions)
        for position, raw in enumerate(_list(top["vias"], "vias"), start=1)
    )
    try:
        return LegalStatusCatalog(municipality_code, tuple(dispositions.values()), trails)
    except InvalidLegalStatusError as exc:
        raise _Invalid(str(exc)) from exc


class CuratedLegalStatusCatalog:
    """Implementa `LegalStatusCatalogPort` sobre `<root>/<ine>/estado_juridico.json`."""

    def __init__(self, root: Path, historic_dir: Path | None = None) -> None:
        self._root = root
        self._historic_dir = historic_dir

    def _admitted(self) -> Mapping[str, HistoricFinding]:
        """Hallazgos citables del BOCM histórico (`hallazgos.json` + `revisados.json` de
        `historic_dir`). Sin carpeta o sin hallazgos, ninguno; si un fichero existe y no vale,
        `_Invalid` con motivo fijo."""
        if self._historic_dir is None:
            return {}
        try:
            findings_path = self._historic_dir / "hallazgos.json"
            if not findings_path.is_file():
                return {}
            findings = parse_findings(json.loads(findings_path.read_text(encoding="utf-8")))
            reviewed_path = self._historic_dir / "revisados.json"
            if not reviewed_path.is_file():
                return {}
            reviewed = parse_reviewed(
                json.loads(reviewed_path.read_text(encoding="utf-8")), findings
            )
        except (
            OSError,
            ValueError,
            InvalidHistoricFindingError,
            InvalidReviewedFindingError,
        ):
            raise _Invalid(REASON_HISTORIC_FILES) from None
        return admitted_findings(findings, reviewed)

    def path(self, municipality_code: str) -> Path:
        return self._root / municipality_code / FILE_NAME

    def location(self, municipality_code: str) -> str:
        return str(self.path(municipality_code))

    def get_catalog(self, municipality_code: str) -> LegalStatusCatalog | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self.path(municipality_code)
        if not path.is_file():
            return None
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise LegalStatusCatalogFileError(str(path), "no es UTF-8") from exc
        except OSError as exc:
            raise LegalStatusCatalogFileError(str(path), "no se puede leer") from exc
        try:
            return parse_legal_statuses(text, municipality_code, self._admitted)
        except _Invalid as exc:
            raise LegalStatusCatalogFileError(str(path), str(exc)) from exc
