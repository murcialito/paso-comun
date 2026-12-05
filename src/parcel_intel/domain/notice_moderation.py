"""Dominio de la moderación de avisos ciudadanos (historia #427, hija B de #370; ADR 0058).

Lo que la herramienta local de moderación necesita fijar y probar sin red ni Pillow:

- la lista de comprobación del ADR 0058 «Moderación» §2 (texto literal) y su lectura;
- el `aviso.json` tal como lo escribe `infra/avisos-worker/src/almacen.js`, con las claves de
  los objetos del bucket y los plazos que comparte con `plazos.js` (un test los compara);
- las zonas a tapar (rectángulos en píxeles) y la geometría de la copia reducida;
- los documentos `decision-aviso@1` (bucket privado) y `registro-aviso@1` (`curated/`);
- la lista de moderadoras.

**El código de aviso nunca entra en `registro-aviso@1`**: es la credencial del borrado a
petición (ADR 0058, Contacto §5) y `curated/` es público. **El punto marcado solo vive en
`PendingNoticeDocument`**, sin salir en su `repr`. Ningún mensaje de error repite un valor
recibido. Funciones puras, sin reloj. Solo stdlib.
"""

import json
import math
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Final, Literal

from parcel_intel.domain.dossier import PUBLIC_ID_RE
from parcel_intel.domain.human_review import github_user_key, is_github_user
from parcel_intel.domain.notice import (
    NOTICE_CODE_RE,
    VISIT_MONTH_RE,
    Notice,
    NoticeStance,
    NoticeStatus,
    RejectionReason,
    unmoderated_expiry,
)

# --- Lista de comprobación (ADR 0058 «Moderación» §2) ---------------------------------


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    text: str


MODERATION_CHECKLIST: Final[tuple[ChecklistItem, ...]] = (
    ChecklistItem(
        "sin_metadatos", "La foto no tiene metadatos (comprobado en la copia que se publica)."
    ),
    ChecklistItem(
        "sin_personas_identificables",
        "No se nombra ni se puede identificar a ningún propietario, poseedor o persona "
        "(ni en la foto, ni en el texto libre, ni en carteles).",
    ),
    ChecklistItem(
        "sin_lenguaje_de_acusacion",
        "No hay lenguaje de acusación: el texto es una de las plantillas; no se publica "
        "texto libre de la persona.",
    ),
    ChecklistItem(
        "sin_caras_ni_matriculas",
        "No hay caras ni matrículas visibles: tapadas con rectángulo opaco, o se rechaza.",
    ),
    ChecklistItem(
        "sin_referencia_catastral",
        "No aparece ninguna referencia catastral de finca ni dato de titularidad.",
    ),
    ChecklistItem(
        "corresponde_al_tramo",
        "La foto se corresponde con el tramo declarado y la fecha de visita es verosímil.",
    ),
    ChecklistItem(
        "sin_interiores_ni_menores",
        "No muestra interiores de viviendas, menores ni situaciones privadas.",
    ),
)

REASON_FOR_ITEM: Final[dict[str, RejectionReason]] = {
    "sin_metadatos": RejectionReason.CON_METADATOS,
    "sin_personas_identificables": RejectionReason.IDENTIFICA_PERSONA,
    "sin_lenguaje_de_acusacion": RejectionReason.LENGUAJE_DE_ACUSACION,
    "sin_caras_ni_matriculas": RejectionReason.CARAS_O_MATRICULAS,
    "sin_referencia_catastral": RejectionReason.REFERENCIA_CATASTRAL_O_TITULARIDAD,
    "corresponde_al_tramo": RejectionReason.NO_CORRESPONDE_AL_TRAMO,
    "sin_interiores_ni_menores": RejectionReason.INTERIOR_MENORES_O_PRIVADO,
}

CHECKLIST_HEADER: Final = (
    "# Lista de comprobación del ADR 0058. Marca con [x] cada punto que se cumpla; "
    "para aprobar deben estar los siete."
)
_CHECKLIST_SEPARATOR: Final = " — "


class ChecklistError(ValueError):
    """Lista mal formada; nombra el número de línea, nunca su contenido."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message if line is None else f"línea {line}: {message}")
        self.line = line


def checklist_template() -> str:
    lines = [CHECKLIST_HEADER]
    lines.extend(f"[ ] {i.id}{_CHECKLIST_SEPARATOR}{i.text}" for i in MODERATION_CHECKLIST)
    return "\n".join(lines) + "\n"


def parse_checklist(text: str) -> frozenset[str]:
    """Ids marcados. Cada punto exactamente una vez, en orden y con su texto exacto."""
    marked: set[str] = set()
    expected = iter(MODERATION_CHECKLIST)
    seen = 0
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        item = next(expected, None)
        if item is None:
            raise ChecklistError("hay más puntos de los siete de la lista", number)
        seen += 1
        mark = line[:4]
        if mark not in ("[ ] ", "[x] ", "[X] "):
            raise ChecklistError("la línea no empieza por «[ ] » ni «[x] »", number)
        if line[4:] != f"{item.id}{_CHECKLIST_SEPARATOR}{item.text}":
            raise ChecklistError(
                "el punto no es el que toca o su texto no es el de la lista", number
            )
        if mark != "[ ] ":
            marked.add(item.id)
    if seen != len(MODERATION_CHECKLIST):
        raise ChecklistError(
            f"faltan puntos de la lista (hay {seen} de {len(MODERATION_CHECKLIST)})"
        )
    return frozenset(marked)


# --- Claves del bucket (idénticas a `almacen.js`) ----------------------------------------
PENDING_PREFIX: Final = "pendientes/"
CONTACT_PREFIX: Final = "contacto/"
DECISION_PREFIX: Final = "decisiones/"
PUBLISHED_PREFIX: Final = "fotos/"

NOTICE_PUBLIC_ID_RE: Final = re.compile(r"av-[0-9a-f]{16}")
PHOTO_NAME_RE: Final = re.compile(r"[0-9a-f]{32}")
_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")
_DATE_RE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RECEIVED_RE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_PHOTO_FILE_RE: Final = re.compile(r"foto-([12])\.jpg")
_PUBLISHED_KEY_RE: Final = re.compile(r"fotos/[0-9a-f]{32}\.jpg")

LAYERS: Final = ("discrepancias", "candidatos")
PENDING_NOTICE_CONTRACT: Final = "aviso@1"
DECISION_CONTRACT: Final = "decision-aviso@1"
REGISTRY_CONTRACT: Final = "registro-aviso@1"
LICENSE_CC0: Final = "CC0-1.0"
MAX_PHOTOS: Final = 2
MAX_PHOTO_SIDE_PX: Final = 1600
MAX_PHOTO_BYTES: Final = 1_000_000


def _checked_code(code: str) -> str:
    if not isinstance(code, str) or not NOTICE_CODE_RE.fullmatch(code):
        raise ValueError("Código de aviso con formato no válido.")
    return code


def pending_notice_key(code: str) -> str:
    return f"{PENDING_PREFIX}{_checked_code(code)}/aviso.json"


def pending_photo_key(code: str, n: int) -> str:
    if n not in (1, 2):
        raise ValueError("Un aviso lleva la foto 1 o la 2.")
    return f"{PENDING_PREFIX}{_checked_code(code)}/foto-{n}.jpg"


def contact_key(code: str) -> str:
    return f"{CONTACT_PREFIX}{_checked_code(code)}.json"


def decision_key(code: str) -> str:
    return f"{DECISION_PREFIX}{_checked_code(code)}.json"


def published_photo_key(name: str) -> str:
    if not isinstance(name, str) or not PHOTO_NAME_RE.fullmatch(name):
        raise ValueError("Nombre de foto publicada no válido.")
    return f"{PUBLISHED_PREFIX}{name}.jpg"


def new_notice_public_id() -> str:
    return f"av-{secrets.token_hex(8)}"


def new_photo_name() -> str:
    return secrets.token_hex(16)


# --- Plazos y almacenamiento (= plazos.js) -----------------------------------------------
LIFECYCLE_PENDING_DAYS: Final = 88
FREE_TIER_BYTES: Final = 10 * 10**9
STORAGE_WARNING_RATIO: Final = 0.8


def storage_warning(total_bytes: int) -> bool:
    """Verdadero desde el 80 % de la capa gratuita (ADR 0077 §11)."""
    return total_bytes >= STORAGE_WARNING_RATIO * FREE_TIER_BYTES


# --- Lectura estricta de JSON ---------------------------------------------------------------


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("clave repetida")
        result[key] = value
    return result


def _load_object(raw: bytes, error: type[ValueError], what: str) -> dict[str, Any]:
    try:
        loaded = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise error(f"{what}: no es JSON válido.") from None
    if not isinstance(loaded, dict):
        raise error(f"{what}: debe ser un objeto JSON.")
    return loaded


def _exact_keys(
    obj: dict[str, Any], expected: frozenset[str], error: type[ValueError], what: str
) -> None:
    missing = sorted(expected - obj.keys())
    if missing:
        raise error(f"{what}: faltan las claves {', '.join(missing)}.")
    if obj.keys() - expected:
        raise error(f"{what}: hay claves que no son del contrato.")


def _is_int(value: object) -> bool:
    return type(value) is int


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


# --- aviso.json (pendientes) -------------------------------------------------------------------


class NoticeDocumentError(ValueError):
    """`aviso.json` o `contacto/<código>.json` no válidos; sin repetir valores."""


@dataclass(frozen=True)
class StoredPhoto:
    name: str
    sha256: str
    size: int
    width: int
    height: int


@dataclass(frozen=True)
class PendingNoticeDocument:
    code: str
    received_at: datetime
    municipality: str
    layer: Literal["discrepancias", "candidatos"]
    trail_public_id: str
    stance: NoticeStance
    visit_month: str
    point: tuple[float, float] | None = field(repr=False)
    photos: tuple[StoredPhoto, ...]
    has_contact: bool


_PENDING_KEYS: Final = frozenset(
    {
        "contrato",
        "codigo",
        "recibido",
        "municipio",
        "capa",
        "trail_public_id",
        "sentido",
        "mes_visita",
        "mayor_14",
        "punto",
        "fotos",
        "tiene_contacto",
    }
)
_PENDING_PHOTO_KEYS: Final = frozenset({"nombre", "sha256", "bytes", "ancho", "alto"})
_WHAT_NOTICE: Final = "aviso.json"


def _parse_point(value: object) -> tuple[float, float] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el punto no es válido.")
    coords: list[float] = []
    for c in value:
        if type(c) not in (int, float) or not math.isfinite(c):
            raise NoticeDocumentError(f"{_WHAT_NOTICE}: el punto no es válido.")
        coords.append(float(c))
    return (coords[0], coords[1])


def _parse_pending_photo(item: object, position: int) -> StoredPhoto:
    if not isinstance(item, dict):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: la foto {position} no es válida.")
    _exact_keys(item, _PENDING_PHOTO_KEYS, NoticeDocumentError, f"{_WHAT_NOTICE}, foto {position}")
    name = item["nombre"]
    if name != f"foto-{position}.jpg" or not _PHOTO_FILE_RE.fullmatch(name):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el nombre de la foto {position} no es válido.")
    size, width, height = item["bytes"], item["ancho"], item["alto"]
    if not _is_sha256(item["sha256"]):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el sha256 de la foto {position} no es válido.")
    if not (_is_int(size) and 1 <= size <= MAX_PHOTO_BYTES):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el tamaño de la foto {position} no es válido.")
    for side in (width, height):
        if not (_is_int(side) and 1 <= side <= MAX_PHOTO_SIDE_PX):
            raise NoticeDocumentError(
                f"{_WHAT_NOTICE}: las dimensiones de la foto {position} no son válidas."
            )
    return StoredPhoto(name=name, sha256=item["sha256"], size=size, width=width, height=height)


def parse_pending_notice(raw: bytes) -> PendingNoticeDocument:
    """Lee `pendientes/<código>/aviso.json` con exactamente las claves de `almacen.js`."""
    obj = _load_object(raw, NoticeDocumentError, _WHAT_NOTICE)
    _exact_keys(obj, _PENDING_KEYS, NoticeDocumentError, _WHAT_NOTICE)
    if obj["contrato"] != PENDING_NOTICE_CONTRACT:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el contrato no es {PENDING_NOTICE_CONTRACT}.")
    code, received, municipality = obj["codigo"], obj["recibido"], obj["municipio"]
    if not isinstance(code, str) or not NOTICE_CODE_RE.fullmatch(code):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el código no es válido.")
    try:
        if not isinstance(received, str) or not _RECEIVED_RE.fullmatch(received):
            raise ValueError
        received_at = datetime.strptime(received, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: la fecha de recepción no es válida.") from None
    if not isinstance(municipality, str) or not _MUNICIPALITY_RE.fullmatch(municipality):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el municipio no es válido.")
    layer = obj["capa"]
    if layer not in LAYERS:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: la capa no es válida.")
    trail = obj["trail_public_id"]
    if not isinstance(trail, str) or not PUBLIC_ID_RE.fullmatch(trail):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el identificador del tramo no es válido.")
    try:
        stance = NoticeStance(obj["sentido"])
    except ValueError:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el sentido no es válido.") from None
    month = obj["mes_visita"]
    if not isinstance(month, str) or not VISIT_MONTH_RE.fullmatch(month):
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: el mes de la visita no es válido.")
    if obj["mayor_14"] is not True:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: falta la declaración de mayoría de edad.")
    if type(obj["tiene_contacto"]) is not bool:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: tiene_contacto no es válido.")
    photos_raw = obj["fotos"]
    if not isinstance(photos_raw, list) or not 1 <= len(photos_raw) <= MAX_PHOTOS:
        raise NoticeDocumentError(f"{_WHAT_NOTICE}: debe llevar una o dos fotos.")
    photos = tuple(_parse_pending_photo(p, k) for k, p in enumerate(photos_raw, start=1))
    return PendingNoticeDocument(
        code=code,
        received_at=received_at,
        municipality=municipality,
        layer=layer,
        trail_public_id=trail,
        stance=stance,
        visit_month=month,
        point=_parse_point(obj["punto"]),
        photos=photos,
        has_contact=obj["tiene_contacto"],
    )


def parse_contact(raw: bytes) -> str:
    """Devuelve el correo de `contacto/<código>.json`; solo va a `comunicar.txt`."""
    obj = _load_object(raw, NoticeDocumentError, "contacto")
    _exact_keys(obj, frozenset({"codigo", "correo", "recibido"}), NoticeDocumentError, "contacto")
    email = obj["correo"]
    if not isinstance(email, str) or not email:
        raise NoticeDocumentError("contacto: el correo no es válido.")
    if not isinstance(obj["codigo"], str) or not NOTICE_CODE_RE.fullmatch(obj["codigo"]):
        raise NoticeDocumentError("contacto: el código no es válido.")
    return email


def contact_received_on(raw: bytes) -> date:
    """Día de recepción (UTC) que lleva `contacto/<código>.json`; el correo no sale de aquí."""
    obj = _load_object(raw, NoticeDocumentError, "contacto")
    _exact_keys(obj, frozenset({"codigo", "correo", "recibido"}), NoticeDocumentError, "contacto")
    received = obj["recibido"]
    try:
        if not isinstance(received, str) or not _RECEIVED_RE.fullmatch(received):
            raise ValueError
        return datetime.strptime(received, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).date()
    except ValueError:
        raise NoticeDocumentError("contacto: la fecha de recepción no es válida.") from None


def to_notice(doc: PendingNoticeDocument) -> Notice:
    return Notice(
        notice_code=doc.code,
        trail_public_id=doc.trail_public_id,
        stance=doc.stance,
        visit_month=doc.visit_month,
        received_on=doc.received_at.astimezone(UTC).date(),
    )


def days_to_expiry(doc: PendingNoticeDocument, today: date) -> int:
    """Días que quedan: el menor entre el plazo del dominio (3 meses) y el del ciclo de vida."""
    received_on = doc.received_at.astimezone(UTC).date()
    domain = (unmoderated_expiry(received_on) - today).days
    lifecycle = LIFECYCLE_PENDING_DAYS - (today - received_on).days
    return min(domain, lifecycle)


# --- Zonas a tapar y geometría de la copia ---------------------------------------------------

OPACITY_INSET_PX: Final = 3
OPAQUE_MAX_CHANNEL: Final = 40
REDACTION_FILL: Final = (0, 0, 0)
PUBLISHED_JPEG_QUALITY: Final = 85
PUBLISHED_LONG_SIDE_PX: Final = 1024
MAX_ZONES: Final = 50
MIN_BOX_PX: Final = 2
_ZONE_RE: Final = re.compile(
    r"\s*([0-9]{1,5})\s*,\s*([0-9]{1,5})\s*,\s*([0-9]{1,5})\s*,\s*([0-9]{1,5})\s*"
)


class ZoneError(ValueError):
    """Fichero de zonas no válido; nombra el número de línea, nunca su contenido."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message if line is None else f"línea {line}: {message}")
        self.line = line


@dataclass(frozen=True)
class RedactionZone:
    """Rectángulo semiabierto en píxeles: columnas `x0 ≤ x < x1`, filas `y0 ≤ y < y1`."""

    x0: int
    y0: int
    x1: int
    y1: int

    def __post_init__(self) -> None:
        if self.x0 < 0 or self.y0 < 0 or self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Zona con coordenadas no válidas.")


def parse_zones(text: str, width: int, height: int) -> tuple[RedactionZone, ...]:
    """Una zona por línea `x0,y0,x1,y1`; `#` comenta; vacío = sin zonas; como mucho 50."""
    zones: list[RedactionZone] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _ZONE_RE.fullmatch(line)
        if match is None:
            raise ZoneError("la zona debe ser x0,y0,x1,y1 con enteros", number)
        x0, y0, x1, y1 = (int(g) for g in match.groups())
        if x1 <= x0 or y1 <= y0:
            raise ZoneError("la zona tiene x1 ≤ x0 o y1 ≤ y0", number)
        if x1 > width or y1 > height:
            raise ZoneError("la zona sale de la foto", number)
        if len(zones) >= MAX_ZONES:
            raise ZoneError(f"hay más de {MAX_ZONES} zonas", number)
        zones.append(RedactionZone(x0, y0, x1, y1))
    return tuple(zones)


def output_size(
    width: int, height: int, long_side: int = PUBLISHED_LONG_SIDE_PX
) -> tuple[int, int]:
    """Tamaño de la copia: sin ampliar; si se reduce, lado largo exacto y el otro redondeado."""
    if width < 1 or height < 1:
        raise ValueError("La foto debe tener dimensiones positivas.")
    longest = max(width, height)
    if longest <= long_side:
        return (width, height)

    def scaled(side: int) -> int:
        if side == longest:
            return long_side
        return max(1, (2 * side * long_side + longest) // (2 * longest))  # half-up

    return (scaled(width), scaled(height))


def verification_box(
    zone: RedactionZone, src_size: tuple[int, int], out_size: tuple[int, int]
) -> RedactionZone | None:
    """Caja que debe ser opaca en la copia: la zona escalada hacia dentro (`ceil` en el origen,
    `floor` en el final) y recortada `OPACITY_INSET_PX` por lado. `None` si queda < 2 × 2 px
    o la zona sale de la foto."""
    src_w, src_h = src_size
    out_w, out_h = out_size
    if zone.x1 > src_w or zone.y1 > src_h:
        return None
    x0 = -((-zone.x0 * out_w) // src_w) + OPACITY_INSET_PX
    y0 = -((-zone.y0 * out_h) // src_h) + OPACITY_INSET_PX
    x1 = (zone.x1 * out_w) // src_w - OPACITY_INSET_PX
    y1 = (zone.y1 * out_h) // src_h - OPACITY_INSET_PX
    if x1 - x0 < MIN_BOX_PX or y1 - y0 < MIN_BOX_PX:
        return None
    return RedactionZone(x0, y0, x1, y1)


# --- decision-aviso@1 y registro-aviso@1 -------------------------------------------------------


class NoticeRecordError(ValueError):
    """Decisión o registro no válidos; sin repetir valores."""


class RosterError(ValueError):
    """`moderadoras.json` no válido; sin repetir valores."""


@dataclass(frozen=True)
class PublishedPhoto:
    key: str
    sha256: str
    size: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if not _PUBLISHED_KEY_RE.fullmatch(self.key):
            raise NoticeRecordError("Clave de foto publicada no válida.")
        if not _SHA256_RE.fullmatch(self.sha256):
            raise NoticeRecordError("sha256 de foto publicada no válido.")
        if not (self.size >= 1 and self.width >= 1 and self.height >= 1):
            raise NoticeRecordError("Tamaño o dimensiones de foto publicada no válidos.")


@dataclass(frozen=True)
class RegistryPhoto:
    key: str
    url: str
    sha256: str
    size: int
    width: int
    height: int

    def __post_init__(self) -> None:
        PublishedPhoto(self.key, self.sha256, self.size, self.width, self.height)
        if not (self.url.startswith("https://") and self.url.endswith("/" + self.key)):
            raise NoticeRecordError("URL de foto publicada no válida.")


def _check_decision_fields(
    *,
    public_id: str,
    municipality: str,
    layer: str,
    trail_public_id: str,
    visit_month: str,
    status: NoticeStatus,
    reason: RejectionReason | None,
    moderated_by: str,
    photo_count: int,
) -> None:
    if not NOTICE_PUBLIC_ID_RE.fullmatch(public_id):
        raise NoticeRecordError("Identificador público de aviso no válido.")
    if not _MUNICIPALITY_RE.fullmatch(municipality) or layer not in LAYERS:
        raise NoticeRecordError("Municipio o capa no válidos.")
    if not PUBLIC_ID_RE.fullmatch(trail_public_id) or not VISIT_MONTH_RE.fullmatch(visit_month):
        raise NoticeRecordError("Tramo o mes de visita no válidos.")
    if not is_github_user(moderated_by):
        raise NoticeRecordError("Moderadora no válida.")
    if status is NoticeStatus.RECHAZADO:
        if reason is None or photo_count != 0:
            raise NoticeRecordError("Un aviso rechazado lleva motivo y ninguna foto publicada.")
    elif status is NoticeStatus.APROBADO:
        if reason is not None or not 1 <= photo_count <= MAX_PHOTOS:
            raise NoticeRecordError("Un aviso aprobado no lleva motivo y lleva una o dos fotos.")
    else:
        raise NoticeRecordError("Solo hay decisiones aprobadas o rechazadas.")


@dataclass(frozen=True)
class NoticeDecisionDocument:
    """`decisiones/<código>.json` del bucket privado: enlaza código ↔ id público ↔ fotos."""

    code: str
    public_id: str
    municipality: str
    layer: str
    trail_public_id: str
    stance: NoticeStance
    visit_month: str
    received_on: date
    status: NoticeStatus
    reason: RejectionReason | None
    decided_on: date
    moderated_by: str
    published_photos: tuple[PublishedPhoto, ...]

    def __post_init__(self) -> None:
        if not NOTICE_CODE_RE.fullmatch(self.code):
            raise NoticeRecordError("Código de aviso con formato no válido.")
        _check_decision_fields(
            public_id=self.public_id,
            municipality=self.municipality,
            layer=self.layer,
            trail_public_id=self.trail_public_id,
            visit_month=self.visit_month,
            status=self.status,
            reason=self.reason,
            moderated_by=self.moderated_by,
            photo_count=len(self.published_photos),
        )


@dataclass(frozen=True)
class NoticeRegistryRecord:
    """`curated/avisos/<ine>/<id>.json`. **Sin código de aviso.**"""

    public_id: str
    municipality: str
    layer: str
    trail_public_id: str
    stance: NoticeStance
    visit_month: str
    status: NoticeStatus
    reason: RejectionReason | None
    decided_on: date
    moderated_by: str
    license: str | None
    photos: tuple[RegistryPhoto, ...]

    def __post_init__(self) -> None:
        _check_decision_fields(
            public_id=self.public_id,
            municipality=self.municipality,
            layer=self.layer,
            trail_public_id=self.trail_public_id,
            visit_month=self.visit_month,
            status=self.status,
            reason=self.reason,
            moderated_by=self.moderated_by,
            photo_count=len(self.photos),
        )
        expected = LICENSE_CC0 if self.status is NoticeStatus.APROBADO else None
        if self.license != expected:
            raise NoticeRecordError(
                "Licencia no válida: CC0-1.0 si se aprueba, ninguna si se rechaza."
            )


def _dump(obj: dict[str, Any]) -> bytes:
    return (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def serialize_decision(decision: NoticeDecisionDocument) -> bytes:
    return _dump(
        {
            "contrato": DECISION_CONTRACT,
            "codigo": decision.code,
            "id": decision.public_id,
            "municipio": decision.municipality,
            "capa": decision.layer,
            "trail_public_id": decision.trail_public_id,
            "sentido": decision.stance.value,
            "mes_visita": decision.visit_month,
            "recibido_en": decision.received_on.isoformat(),
            "estado": decision.status.value,
            "motivo": None if decision.reason is None else decision.reason.value,
            "decidido_en": decision.decided_on.isoformat(),
            "moderado_por": decision.moderated_by,
            "fotos_publicadas": [
                {
                    "clave": p.key,
                    "sha256": p.sha256,
                    "bytes": p.size,
                    "ancho": p.width,
                    "alto": p.height,
                }
                for p in decision.published_photos
            ],
        }
    )


_DECISION_KEYS: Final = frozenset(
    {
        "contrato",
        "codigo",
        "id",
        "municipio",
        "capa",
        "trail_public_id",
        "sentido",
        "mes_visita",
        "recibido_en",
        "estado",
        "motivo",
        "decidido_en",
        "moderado_por",
        "fotos_publicadas",
    }
)
_REGISTRY_KEYS: Final = frozenset(
    {
        "contrato",
        "id",
        "municipio",
        "capa",
        "trail_public_id",
        "sentido",
        "mes_visita",
        "estado",
        "motivo",
        "decidido_en",
        "moderado_por",
        "licencia",
        "fotos",
    }
)


def _enum_or_error[E: (NoticeStance, NoticeStatus, RejectionReason)](
    enum: type[E], value: object, what: str
) -> E:
    try:
        if not isinstance(value, str):
            raise ValueError
        return enum(value)
    except ValueError:
        raise NoticeRecordError(f"{what} no es válido.") from None


def _status_of(value: object) -> NoticeStatus:
    status = _enum_or_error(NoticeStatus, value, "El estado")
    if status not in (NoticeStatus.APROBADO, NoticeStatus.RECHAZADO):
        raise NoticeRecordError("El estado no es válido.")
    return status


def _reason_of(value: object) -> RejectionReason | None:
    return None if value is None else _enum_or_error(RejectionReason, value, "El motivo")


def _date_of(value: object, what: str) -> date:
    parsed = _parse_date(value)
    if parsed is None:
        raise NoticeRecordError(f"{what} no es una fecha AAAA-MM-DD válida.")
    return parsed


def _str_of(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise NoticeRecordError(f"{what} no es válido.")
    return value


def _photo_fields(item: object, extra: frozenset[str], what: str) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise NoticeRecordError(f"{what}: una foto no es válida.")
    _exact_keys(
        item,
        frozenset({"clave", "sha256", "bytes", "ancho", "alto"}) | extra,
        NoticeRecordError,
        what,
    )
    for name in ("bytes", "ancho", "alto"):
        if not _is_int(item[name]):
            raise NoticeRecordError(f"{what}: {name} de una foto no es válido.")
    for name in ("clave", "sha256", *extra):
        if not isinstance(item[name], str):
            raise NoticeRecordError(f"{what}: {name} de una foto no es válido.")
    return item


def parse_decision(raw: bytes) -> NoticeDecisionDocument:
    what = DECISION_CONTRACT
    obj = _load_object(raw, NoticeRecordError, what)
    _exact_keys(obj, _DECISION_KEYS, NoticeRecordError, what)
    if obj["contrato"] != DECISION_CONTRACT:
        raise NoticeRecordError(f"{what}: el contrato no es el esperado.")
    photos_raw = obj["fotos_publicadas"]
    if not isinstance(photos_raw, list):
        raise NoticeRecordError(f"{what}: fotos_publicadas no es una lista.")
    photos: list[PublishedPhoto] = []
    for item in photos_raw:
        f = _photo_fields(item, frozenset(), what)
        photos.append(PublishedPhoto(f["clave"], f["sha256"], f["bytes"], f["ancho"], f["alto"]))
    return NoticeDecisionDocument(
        code=_str_of(obj["codigo"], "El código"),
        public_id=_str_of(obj["id"], "El id"),
        municipality=_str_of(obj["municipio"], "El municipio"),
        layer=_str_of(obj["capa"], "La capa"),
        trail_public_id=_str_of(obj["trail_public_id"], "El tramo"),
        stance=_enum_or_error(NoticeStance, obj["sentido"], "El sentido"),
        visit_month=_str_of(obj["mes_visita"], "El mes de la visita"),
        received_on=_date_of(obj["recibido_en"], "recibido_en"),
        status=_status_of(obj["estado"]),
        reason=_reason_of(obj["motivo"]),
        decided_on=_date_of(obj["decidido_en"], "decidido_en"),
        moderated_by=_str_of(obj["moderado_por"], "La moderadora"),
        published_photos=tuple(photos),
    )


def registry_record_from(
    decision: NoticeDecisionDocument, public_base_url: str
) -> NoticeRegistryRecord:
    """Propuesta de registro: la decisión sin el código y con la URL de cada foto."""
    if (
        not public_base_url.startswith("https://")
        or public_base_url.endswith("/")
        or "?" in public_base_url
        or "#" in public_base_url
    ):
        raise NoticeRecordError(
            "La URL pública base debe ser https://…, sin «/» final ni consulta."
        )
    approved = decision.status is NoticeStatus.APROBADO
    return NoticeRegistryRecord(
        public_id=decision.public_id,
        municipality=decision.municipality,
        layer=decision.layer,
        trail_public_id=decision.trail_public_id,
        stance=decision.stance,
        visit_month=decision.visit_month,
        status=decision.status,
        reason=decision.reason,
        decided_on=decision.decided_on,
        moderated_by=decision.moderated_by,
        license=LICENSE_CC0 if approved else None,
        photos=tuple(
            RegistryPhoto(
                key=p.key,
                url=f"{public_base_url}/{p.key}",
                sha256=p.sha256,
                size=p.size,
                width=p.width,
                height=p.height,
            )
            for p in decision.published_photos
        ),
    )


def serialize_registry_record(record: NoticeRegistryRecord) -> bytes:
    return _dump(
        {
            "contrato": REGISTRY_CONTRACT,
            "id": record.public_id,
            "municipio": record.municipality,
            "capa": record.layer,
            "trail_public_id": record.trail_public_id,
            "sentido": record.stance.value,
            "mes_visita": record.visit_month,
            "estado": record.status.value,
            "motivo": None if record.reason is None else record.reason.value,
            "decidido_en": record.decided_on.isoformat(),
            "moderado_por": record.moderated_by,
            "licencia": record.license,
            "fotos": [
                {
                    "clave": p.key,
                    "url": p.url,
                    "sha256": p.sha256,
                    "bytes": p.size,
                    "ancho": p.width,
                    "alto": p.height,
                }
                for p in record.photos
            ],
        }
    )


def parse_registry_record(raw: bytes) -> NoticeRegistryRecord:
    what = REGISTRY_CONTRACT
    obj = _load_object(raw, NoticeRecordError, what)
    _exact_keys(obj, _REGISTRY_KEYS, NoticeRecordError, what)  # ninguna clave `codigo`
    if obj["contrato"] != REGISTRY_CONTRACT:
        raise NoticeRecordError(f"{what}: el contrato no es el esperado.")
    photos_raw = obj["fotos"]
    if not isinstance(photos_raw, list):
        raise NoticeRecordError(f"{what}: fotos no es una lista.")
    photos: list[RegistryPhoto] = []
    for item in photos_raw:
        f = _photo_fields(item, frozenset({"url"}), what)
        photos.append(
            RegistryPhoto(f["clave"], f["url"], f["sha256"], f["bytes"], f["ancho"], f["alto"])
        )
    license_ = obj["licencia"]
    if license_ is not None and not isinstance(license_, str):
        raise NoticeRecordError(f"{what}: la licencia no es válida.")
    return NoticeRegistryRecord(
        public_id=_str_of(obj["id"], "El id"),
        municipality=_str_of(obj["municipio"], "El municipio"),
        layer=_str_of(obj["capa"], "La capa"),
        trail_public_id=_str_of(obj["trail_public_id"], "El tramo"),
        stance=_enum_or_error(NoticeStance, obj["sentido"], "El sentido"),
        visit_month=_str_of(obj["mes_visita"], "El mes de la visita"),
        status=_status_of(obj["estado"]),
        reason=_reason_of(obj["motivo"]),
        decided_on=_date_of(obj["decidido_en"], "decidido_en"),
        moderated_by=_str_of(obj["moderado_por"], "La moderadora"),
        license=license_,
        photos=tuple(photos),
    )


# --- Moderadoras ------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModeratorRoster:
    moderators: tuple[str, ...]


def parse_roster(raw: bytes) -> ModeratorRoster:
    """`curated/avisos/moderadoras.json` = `{"moderadoras": ["usuario", ...]}`."""
    obj = _load_object(raw, RosterError, "moderadoras.json")
    _exact_keys(obj, frozenset({"moderadoras"}), RosterError, "moderadoras.json")
    users = obj["moderadoras"]
    if not isinstance(users, list) or not users:
        raise RosterError("moderadoras.json: la lista no puede estar vacía.")
    seen: set[str] = set()
    for user in users:
        if not is_github_user(user):
            raise RosterError("moderadoras.json: hay un usuario de GitHub no válido.")
        key = github_user_key(user)
        if key in seen:
            raise RosterError("moderadoras.json: hay un usuario repetido.")
        seen.add(key)
    return ModeratorRoster(moderators=tuple(users))


def is_moderator(roster: ModeratorRoster, user: str) -> bool:
    if not is_github_user(user):
        return False
    key = github_user_key(user)
    return any(github_user_key(m) == key for m in roster.moderators)


# --- Textos para quien envió el aviso (no se publican) ----------------------------------------

CONTACT_MESSAGES: Final[dict[str, str]] = {
    "aprobado": (
        "Tu aviso {codigo} se ha revisado y se publicará como aviso ciudadano, "
        "sin tu nombre ni tu correo."
    ),
    "rechazado": (
        "Tu aviso {codigo} se ha revisado y no se publicará. Motivo: no cumple este punto "
        "de la lista de comprobación: «{punto}»."
    ),
}


def contact_message(code: str, status: NoticeStatus, reason: RejectionReason | None = None) -> str:
    """Texto fijo que la moderadora envía a mano a quien dejó contacto."""
    _checked_code(code)
    if status is NoticeStatus.APROBADO and reason is None:
        return CONTACT_MESSAGES["aprobado"].format(codigo=code)
    if status is NoticeStatus.RECHAZADO and reason is not None:
        item_id = next(i for i, r in REASON_FOR_ITEM.items() if r is reason)
        text = next(i.text for i in MODERATION_CHECKLIST if i.id == item_id)
        return CONTACT_MESSAGES["rechazado"].format(codigo=code, punto=text)
    raise ValueError("Un aviso aprobado no lleva motivo y uno rechazado lo lleva siempre.")
