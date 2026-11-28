"""Dossier de un tramo: entidad, textos y validación (historia #190, ADR 0061).

Un dossier junta la ficha ya validada de un tramo (`PublicCandidateCard` de #169 o
`PublicCard` de #16), su identificación pública, la fecha de generación y, opcionalmente,
una serie de imágenes (contrato que rellena #193) y un bloque de normativa ya redactado
(#189). La plantilla HTML vive en `dossier_render`.

Solo stdlib. La entidad **no tiene ningún campo** de titularidad, referencia catastral,
persona, contacto ni firma. Todo se valida al construir: un dato inválido lanza
`InvalidDossierError` y no se llega a producir HTML. Los mensajes nombran el campo y el
motivo, nunca el valor rechazado (lección de #168).

Los textos de la ficha no se copian aquí: se toman de la ficha. Solo viven aquí la
cabecera validada por el fundador (con su marca) y los textos estructurales (títulos y
rótulos), propuestos por el arquitecto y pendientes de revisar con el fundador (ADR 0061).
"""

import hashlib
import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_candidate_card import PublicCandidateCard
from parcel_intel.domain.public_card import WARNING, PublicCard, TextValidation

# --- Cabecera validada por el fundador (#107, 2026-11-27) ---------------------
# El fundador pidió «enlace al sitio»; la URL es la del dominio propio (ADR 0053, que
# pide definirla una sola vez en el código para los dossiers).
DOSSIER_SITE_NAME = "Paso Común"
DOSSIER_SITE_URL = "https://pasocomun.org/"
DOSSIER_SUPPORT_LINE = (
    "Material de apoyo generado por Paso Común; quien lo presente lo hace en su nombre"
)
DOSSIER_HEADER_VALIDATION = TextValidation(
    validated_by_founder=date(2026, 11, 27),
    validation_url="https://github.com/murcialito/paso-comun/issues/107#issuecomment-7222355616",
    text_hash="6eaafb925881a31f2662cd7ae29141981c3bae926f95070ce3ae93bf5788e880",
)


def dossier_header_fingerprint() -> str:
    """Texto canónico de la cabecera que validó el fundador."""
    return "\n".join(
        [
            f"NOMBRE|{DOSSIER_SITE_NAME}",
            f"ENLACE|{DOSSIER_SITE_URL}",
            f"LINEA_FIJA|{DOSSIER_SUPPORT_LINE}",
        ]
    )


def compute_dossier_header_hash() -> str:
    return hashlib.sha256(dossier_header_fingerprint().encode("utf-8")).hexdigest()


# --- Textos estructurales (propuestos por el arquitecto; ADR 0061, «a revisar») --
GENERATED_ON_LABEL = "Fecha de generación"
SECTION_IDENTIFICATION = "Identificación del tramo"
SECTION_EVIDENCE = "Ficha de evidencia"
SECTION_IMAGES = "Serie de imágenes"
SECTION_NORMATIVE = "Normativa aplicable"
SECTION_WARNING = "Aviso"
SECTION_PROVENANCE = "Procedencia y atribuciones"
LABEL_MUNICIPALITY = "Municipio"
LABEL_INDICIO_TYPE = "Tipo de indicio"
LABEL_PUBLIC_ID = "Identificador público"
LABEL_CONFIDENCE = "Confianza"
LABEL_METHOD = "Método"
LABEL_CRITERION = "Criterio"
LABEL_SOURCE = "Fuente"
LABEL_DATA_YEAR = "Año del dato"
LABEL_PERIOD = "Periodo"
LABEL_RESOLUTION = "Resolución"
LABEL_URL = "URL"
LABEL_RETRIEVED = "Fecha de descarga"
LABEL_LICENSE = "Licencia"
LABEL_ATTRIBUTION = "Atribución"
IMAGE_SOURCE_LABEL = "Imagen de comparación {periodo}"
RESOLUTION_TEXT = "{metros} m por píxel"
WINDOW_HEADING = "Vista {n} de {total}"
NO_IMAGE_SERIES_TEXT = "Este documento no incluye serie de imágenes del tramo."
MAP_CAPTION = "Trazado del tramo a verificar"
MAP_SCALE_TEXT = "{metros} m"

DOSSIER_STRUCTURE_TEXTS: tuple[str, ...] = (
    GENERATED_ON_LABEL,
    SECTION_IDENTIFICATION,
    SECTION_EVIDENCE,
    SECTION_IMAGES,
    SECTION_NORMATIVE,
    SECTION_WARNING,
    SECTION_PROVENANCE,
    LABEL_MUNICIPALITY,
    LABEL_INDICIO_TYPE,
    LABEL_PUBLIC_ID,
    LABEL_CONFIDENCE,
    LABEL_METHOD,
    LABEL_CRITERION,
    LABEL_SOURCE,
    LABEL_DATA_YEAR,
    LABEL_PERIOD,
    LABEL_RESOLUTION,
    LABEL_URL,
    LABEL_RETRIEVED,
    LABEL_LICENSE,
    LABEL_ATTRIBUTION,
    IMAGE_SOURCE_LABEL,
    RESOLUTION_TEXT,
    WINDOW_HEADING,
    NO_IMAGE_SERIES_TEXT,
    MAP_CAPTION,
    MAP_SCALE_TEXT,
)

# --- Topes y formas -----------------------------------------------------------
DOSSIER_MAX_BYTES = 8_000_000
"""Tope del HTML en UTF-8, inclusivo; lo aplica `render_dossier` (ADR 0061 §5)."""
PUBLIC_ID_RE = re.compile(r"[0-9a-f]{16}(?:-[1-9][0-9]*)?")
"""Id público de ADR 0044/0048 (con el sufijo `-N` de colisión); se usa con fullmatch."""
MUNICIPALITY_CODE_RE = re.compile(r"[0-9]{5}")
MAX_SHORT_TEXT = 200
MAX_SVG_SIDE_PX = 4096

ImageMime = Literal["image/png", "image/jpeg"]
DossierCard = PublicCandidateCard | PublicCard

IMAGE_SIGNATURES: dict[str, bytes] = {
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


class InvalidDossierError(ValueError):
    """Un dato del dossier no es válido. Mensaje «dossier: <campo>: <motivo>».

    Nunca repite el valor rechazado (CA16): solo el campo, su posición y el motivo."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"dossier: {field}: {reason}")


class DossierTooLargeError(ValueError):
    """El HTML del dossier pasa de `DOSSIER_MAX_BYTES`."""

    def __init__(self, size_bytes: int, max_bytes: int) -> None:
        self.size_bytes = size_bytes
        self.max_bytes = max_bytes
        super().__init__(
            f"dossier: el HTML ocupa {size_bytes} bytes y el tope es {max_bytes} bytes"
        )


# --- Ayudantes de validación (mensajes sin el valor) --------------------------
def _check_text(value: object, field: str, *, max_length: int | None = None) -> None:
    if not isinstance(value, str):
        raise InvalidDossierError(field, "no es un texto")
    if not value.strip():
        raise InvalidDossierError(field, "vacío")
    if max_length is not None and len(value) > max_length:
        raise InvalidDossierError(field, f"pasa de {max_length} caracteres")


def _check_int(value: object, field: str, *, minimum: int, maximum: int | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidDossierError(field, "no es un entero")
    if value < minimum or (maximum is not None and value > maximum):
        limit = f"entre {minimum} y {maximum}" if maximum is not None else f">= {minimum}"
        raise InvalidDossierError(field, f"fuera de rango (debe estar {limit})")


def _check_positive_float(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidDossierError(field, "no es un número")
    if not math.isfinite(value) or value <= 0:
        raise InvalidDossierError(field, "debe ser un número finito mayor que cero")


def _check_lines(value: object, field: str) -> None:
    if not isinstance(value, tuple) or not value:
        raise InvalidDossierError(field, "debe tener al menos una parte")
    for k, part in enumerate(value, start=1):
        where = f"{field}, parte {k}"
        if not isinstance(part, tuple) or len(part) < 2:
            raise InvalidDossierError(where, "debe tener al menos dos puntos")
        for j, point in enumerate(part, start=1):
            if not isinstance(point, tuple) or len(point) != 2:
                raise InvalidDossierError(f"{where}, punto {j}", "no es un par (x, y)")
            for coordinate in point:
                if (
                    isinstance(coordinate, bool)
                    or not isinstance(coordinate, int | float)
                    or not math.isfinite(coordinate)
                ):
                    raise InvalidDossierError(f"{where}, punto {j}", "coordenada no finita")


def _check_tuple(value: object, field: str, *, non_empty: bool) -> None:
    if not isinstance(value, tuple):
        raise InvalidDossierError(field, "debe ser una tupla")
    if non_empty and not value:
        raise InvalidDossierError(field, "vacío")


# --- Entidades ----------------------------------------------------------------
@dataclass(frozen=True)
class DossierMap:
    """Trazado del tramo ya proyectado a píxeles y barra de escala (los calcula #193)."""

    width_px: int
    height_px: int
    lines_px: tuple[tuple[tuple[float, float], ...], ...]
    scale_bar_px: float
    scale_bar_m: int

    def __post_init__(self) -> None:
        _check_int(self.width_px, "mapa: ancho", minimum=1, maximum=MAX_SVG_SIDE_PX)
        _check_int(self.height_px, "mapa: alto", minimum=1, maximum=MAX_SVG_SIDE_PX)
        _check_lines(self.lines_px, "mapa: trazo")
        _check_positive_float(self.scale_bar_px, "mapa: barra de escala en píxeles")
        _check_int(self.scale_bar_m, "mapa: barra de escala en metros", minimum=1)


@dataclass(frozen=True)
class DossierIdentification:
    municipality_code: str
    municipality_name: str
    public_id: str
    map: DossierMap | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.municipality_code, str) or not MUNICIPALITY_CODE_RE.fullmatch(
            self.municipality_code
        ):
            raise InvalidDossierError("código de municipio", "no son 5 dígitos")
        _check_text(self.municipality_name, "nombre del municipio", max_length=MAX_SHORT_TEXT)
        if CADASTRAL_REFERENCE_RE.search(self.municipality_name):
            raise InvalidDossierError(
                "nombre del municipio", "tiene la forma de una referencia catastral"
            )
        if not isinstance(self.public_id, str) or not PUBLIC_ID_RE.fullmatch(self.public_id):
            raise InvalidDossierError("identificador público", "no tiene la forma del id público")
        if self.map is not None and not isinstance(self.map, DossierMap):
            raise InvalidDossierError("mapa", "no es un DossierMap")


@dataclass(frozen=True)
class DossierImage:
    content: bytes
    mime_type: ImageMime
    alt_text: str
    period: str
    period_start: int
    resolution_m: float
    attribution: str
    provenance: Provenance

    def __post_init__(self) -> None:
        if self.mime_type not in IMAGE_SIGNATURES:
            raise InvalidDossierError("imagen: tipo MIME", "solo image/png o image/jpeg")
        if not isinstance(self.content, bytes) or not self.content:
            raise InvalidDossierError("imagen: contenido", "vacío")
        if not self.content.startswith(IMAGE_SIGNATURES[self.mime_type]):
            raise InvalidDossierError("imagen: contenido", "no empieza por la firma de su MIME")
        _check_text(self.alt_text, "imagen: texto alternativo", max_length=MAX_SHORT_TEXT)
        _check_text(self.period, "imagen: periodo", max_length=MAX_SHORT_TEXT)
        _check_int(self.period_start, "imagen: año inicial", minimum=1)
        _check_positive_float(self.resolution_m, "imagen: resolución")
        _check_text(self.attribution, "imagen: atribución")
        provenance = self.provenance
        if not isinstance(provenance, Provenance):
            raise InvalidDossierError("imagen: procedencia", "no es una Provenance")
        _check_text(provenance.source, "imagen: procedencia: fuente")
        _check_text(provenance.url, "imagen: procedencia: URL")
        if type(provenance.retrieved_at) is not date:
            raise InvalidDossierError("imagen: procedencia: fecha de descarga", "no es una fecha")
        if provenance.license is None or not provenance.license.strip():
            raise InvalidDossierError("imagen: procedencia: licencia", "sin licencia")
        if provenance.redistribution is not Redistribution.PUBLIC:
            raise InvalidDossierError("imagen: procedencia", "no está marcada como publicable")


@dataclass(frozen=True)
class DossierImageOmission:
    period: str
    text: str

    def __post_init__(self) -> None:
        _check_text(self.period, "omisión: periodo", max_length=MAX_SHORT_TEXT)
        _check_text(self.text, "omisión: texto")


@dataclass(frozen=True)
class DossierImageWindow:
    width_px: int
    height_px: int
    stretch_px: tuple[tuple[tuple[float, float], ...], ...]
    images: tuple[DossierImage, ...]
    omissions: tuple[DossierImageOmission, ...]

    def __post_init__(self) -> None:
        _check_int(self.width_px, "vista: ancho", minimum=1, maximum=MAX_SVG_SIDE_PX)
        _check_int(self.height_px, "vista: alto", minimum=1, maximum=MAX_SVG_SIDE_PX)
        _check_lines(self.stretch_px, "vista: trazo")
        _check_tuple(self.images, "vista: imágenes", non_empty=False)
        _check_tuple(self.omissions, "vista: omisiones", non_empty=False)
        if not self.images and not self.omissions:
            raise InvalidDossierError("vista", "sin imágenes ni omisiones")
        for k, image in enumerate(self.images, start=1):
            if not isinstance(image, DossierImage):
                raise InvalidDossierError(f"vista: imagen {k}", "no es un DossierImage")
        for k, omission in enumerate(self.omissions, start=1):
            if not isinstance(omission, DossierImageOmission):
                raise InvalidDossierError(f"vista: omisión {k}", "no es un DossierImageOmission")


@dataclass(frozen=True)
class DossierImageSeries:
    windows: tuple[DossierImageWindow, ...]
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_tuple(self.windows, "serie de imágenes: vistas", non_empty=True)
        for k, window in enumerate(self.windows, start=1):
            if not isinstance(window, DossierImageWindow):
                raise InvalidDossierError(f"vista {k}", "no es un DossierImageWindow")
        _check_tuple(self.notes, "serie de imágenes: notas", non_empty=False)
        for k, note in enumerate(self.notes, start=1):
            _check_text(note, f"serie de imágenes: nota {k}")


@dataclass(frozen=True)
class DossierNormativeCitation:
    heading: str
    literal: str
    attribution: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_text(self.heading, "cita: encabezado", max_length=MAX_SHORT_TEXT)
        _check_text(self.literal, "cita: texto literal")
        _check_tuple(self.attribution, "cita: atribución", non_empty=True)
        for k, line in enumerate(self.attribution, start=1):
            _check_text(line, f"cita: atribución, línea {k}")


@dataclass(frozen=True)
class DossierNormativeBlock:
    intro: str
    citations: tuple[DossierNormativeCitation, ...]

    def __post_init__(self) -> None:
        _check_text(self.intro, "normativa: introducción")
        _check_tuple(self.citations, "normativa: citas", non_empty=True)
        for k, citation in enumerate(self.citations, start=1):
            if not isinstance(citation, DossierNormativeCitation):
                raise InvalidDossierError(
                    f"normativa: cita {k}", "no es un DossierNormativeCitation"
                )


def _check_card(card: object) -> None:
    if not isinstance(card, PublicCandidateCard | PublicCard):
        raise InvalidDossierError("ficha", "no es una ficha de tramo ni de indicio")
    _check_text(card.label, "ficha: etiqueta")
    _check_text(card.text, "ficha: texto")
    if not isinstance(card.warning, str) or not card.warning.startswith(WARNING):
        raise InvalidDossierError("ficha: aviso", "no empieza por el aviso validado")
    _check_tuple(card.sources, "ficha: fuentes", non_empty=True)
    for k, item in enumerate(card.sources, start=1):
        _check_text(item.label, f"ficha: fuente {k}: rótulo")
        _check_text(item.source, f"ficha: fuente {k}: fuente")
        _check_text(item.url, f"ficha: fuente {k}: URL")
        _check_text(item.license, f"ficha: fuente {k}: licencia")
        _check_text(item.attribution, f"ficha: fuente {k}: atribución")
        if type(item.retrieved_at) is not date:
            raise InvalidDossierError(f"ficha: fuente {k}: fecha de descarga", "no es una fecha")


@dataclass(frozen=True)
class Dossier:
    identification: DossierIdentification
    card: DossierCard
    generated_on: date
    images: DossierImageSeries | None = None
    normative: DossierNormativeBlock | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.identification, DossierIdentification):
            raise InvalidDossierError("identificación", "no es un DossierIdentification")
        _check_card(self.card)
        # `datetime` es subclase de `date`: se rechaza para que no entre la hora.
        if type(self.generated_on) is not date:
            raise InvalidDossierError("fecha de generación", "no es una fecha (date)")
        if self.images is not None and not isinstance(self.images, DossierImageSeries):
            raise InvalidDossierError("serie de imágenes", "no es un DossierImageSeries")
        if self.normative is not None and not isinstance(self.normative, DossierNormativeBlock):
            raise InvalidDossierError("normativa", "no es un DossierNormativeBlock")
