"""Imágenes «antes y ahora» de un indicio publicado (historia #456, ADR 0092).

Un indicio no lo ha revisado ninguna persona (#94), así que su fichero publicado no lleva
todas las ventanas y franjas del manifiesto de #314, como un tramo a verificar (ADR 0049),
sino UNA ventana y DOS épocas: la franja `1956-1957` (AMS) y la `reciente` (PNOA 2023), con
un aviso aprobado por el fundador (#447) y protegido por su huella.

Selección (criterio `ventana_antes_ahora v2`, historia #459, ADR 0097): una ventana por
tramo publicado; entre las ventanas que contienen el tramo, la de mayor longitud del tramo
dentro de ella entre las que tienen las dos épocas; si ninguna las tiene, la de mayor
longitud con lo que haya, y las franjas que faltan se declaran «sin cobertura de ese
vuelo»; en empate, la primera del manifiesto. Un tramo fuera de toda ventana sale sin
ventana. La longitud es la de la línea del tramo (o, sin tramos, la de `image_axis` del
registro interno) en metros (EPSG:25830) recortada al rectángulo, a 0,01 m.

Antes de elegir se comprueba el manifiesto entero del indicio con las funciones de los
tramos a verificar (`check_comparison_coherent` y `publish_window`): una sola imagen mala
en cualquier ventana hace fallar el indicio, aunque no se publique. No importa
`published_discrepancy` (lo importa él; lección de #316). Solo stdlib.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final

from parcel_intel.domain.comparison_image import (
    COMPARISON_SLOTS,
    FLIGHTS,
    StretchComparison,
)
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_public_review_texts import (
    INDICIO_IMAGES_WARNING_REVIEWED,
    indicio_public_review_texts_approved,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_comparison import (
    NOT_AVAILABLE_TEXT,
    NOT_IN_MANIFEST,
    OMISSION_TEXT,
    SERVED_BY_TEXT,
    ComparisonNotes,
    ComparisonNotPublishableError,
    PublishedImage,
    PublishedOmission,
    PublishedWindow,
    check_comparison_coherent,
    publish_window,
)

INDICIO_IMAGES_SELECTION: Final = CriterionRef("ventana_antes_ahora", 2)
"""v2 (historia #459, ADR 0097): la ventana se elige por tramo publicado, no por indicio."""
INDICIO_IMAGE_SLOTS: Final[tuple[str, str]] = ("1956-1957", "reciente")
"""Nombres de franjas de `COMPARISON_SLOTS`, en su orden (un test lo comprueba)."""

INDICIO_IMAGES_WARNING: Final = (
    "Este indicio no ha sido revisado por una persona. Las imágenes muestran el terreno en "
    "cada vuelo disponible; no prueban por sí solas un corte del camino."
)
INDICIO_IMAGES_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {"INDICIO_IMAGES_WARNING": INDICIO_IMAGES_WARNING}
)
"""Textos aprobados por el fundador, por nombre de constante. Huella propia."""

INDICIO_IMAGES_TEXT_VALIDATION: Final = TextValidation(
    validated_by_founder=date(2026, 12, 21),
    validation_url="https://github.com/murcialito/paso-comun/issues/861#issuecomment-7912241745",
    text_hash="e115c0eff0244e1aa806101d9ecd0d2b77a34d5854bd46e0ec18258ac7623385",
)
"""Marca de aprobación del fundador de `INDICIO_IMAGES_TEXTS` (fecha, URL de su comentario y
huella de `compute_indicio_images_text_hash()`). Si no coincide, no se publica nada (CA10)."""

INDICIO_IMAGE_ALT_TEXT: Final = "Ortofoto de {periodo} con el indicio marcado"
"""Texto alternativo de cada imagen (en los tramos a verificar dice «tramo a verificar»). No
entra en la huella del aviso; a revisar con el fundador (ADR 0092)."""

SELECTION_TEXT: Final = (
    "Una ventana por tramo: la de mayor longitud del tramo dentro de ella entre las que lo "
    "contienen y tienen las dos épocas; si ninguna las tiene, la de mayor longitud con las "
    "que haya. En empate, la primera del manifiesto. Un tramo que no cae en ninguna ventana "
    "sale sin imagen."
)
"""Solo en el `.procedencia.json`: texto técnico, no es ficha."""

IMAGES_WARNING_NOT_APPROVED: Final = "el aviso de las imágenes no tiene el visto bueno del fundador"
INVALID_IMAGES: Final = "bloque de imágenes no válido"

_SLOT_NAMES = tuple(slot.name for slot in COMPARISON_SLOTS)
_LENGTH_DECIMALS = 2


def indicio_images_text_fingerprint() -> str:
    """Texto canónico de los textos aprobados: líneas `CLAVE|texto` ordenadas por clave."""
    return "\n".join(f"{key}|{INDICIO_IMAGES_TEXTS[key]}" for key in sorted(INDICIO_IMAGES_TEXTS))


def compute_indicio_images_text_hash() -> str:
    return hashlib.sha256(indicio_images_text_fingerprint().encode("utf-8")).hexdigest()


def indicio_images_texts_approved() -> bool:
    """La huella de la marca es la de los textos actuales."""
    return INDICIO_IMAGES_TEXT_VALIDATION.text_hash == compute_indicio_images_text_hash()


def _clipped_segment_length(
    a: tuple[float, float], b: tuple[float, float], window: OrthophotoWindow
) -> float:
    """Longitud del segmento `a`–`b` dentro del rectángulo cerrado de `window`
    (Liang–Barsky)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, a[0] - window.min_x),
        (dx, window.max_x - a[0]),
        (-dy, a[1] - window.min_y),
        (dy, window.max_y - a[1]),
    ):
        if p == 0:
            if q < 0:
                return 0.0  # paralelo al borde y fuera
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return 0.0
    return float((t1 - t0) * (dx * dx + dy * dy) ** 0.5)


def stretch_length_in_window(stretch: MultiLineGeometry, window: OrthophotoWindow) -> float:
    """Longitud en metros (EPSG:25830) del trazo recortado al rectángulo cerrado
    [min_x, max_x] × [min_y, max_y] de la ventana (Liang–Barsky por segmento, sobre las
    partes con al menos dos puntos), redondeada a 0,01 m para que el empate sea
    determinista."""
    total = 0.0
    for line in stretch.lines:
        for a, b in zip(line, line[1:], strict=False):
            total += _clipped_segment_length(a, b, window)
    return round(total, _LENGTH_DECIMALS)


@dataclass(frozen=True)
class IndicioImages:
    """Bloque `imagenes_comparacion` de un indicio publicado."""

    # None si el indicio es `tramo_demasiado_largo` o el tramo publicado no cae en ninguna ventana
    window: PublishedWindow | None
    warning: str  # INDICIO_IMAGES_WARNING, siempre
    not_available: str | None  # NOT_AVAILABLE_TEXT si window es None; si no, None

    def __post_init__(self) -> None:
        check_indicio_images(self)

    def images(self) -> tuple[PublishedImage, ...]:
        return self.window.images if self.window is not None else ()


def check_indicio_images(images: IndicioImages) -> None:
    """Invariantes del bloque; `ComparisonNotPublishableError` con motivo fijo si no se
    cumplen. La usan la entidad y la última barrera del sink."""
    if not indicio_images_texts_approved():
        raise ComparisonNotPublishableError(IMAGES_WARNING_NOT_APPROVED)
    if images.warning == INDICIO_IMAGES_WARNING_REVIEWED:
        # El aviso de un tramo revisado (#735, ADR 0129) solo con la marca de sus textos vigente.
        if not indicio_public_review_texts_approved():
            raise ComparisonNotPublishableError(IMAGES_WARNING_NOT_APPROVED)
    elif images.warning != INDICIO_IMAGES_WARNING:
        raise ComparisonNotPublishableError(IMAGES_WARNING_NOT_APPROVED)
    window = images.window
    if window is None:
        if images.not_available != NOT_AVAILABLE_TEXT:
            raise ComparisonNotPublishableError(INVALID_IMAGES)
        return
    if images.not_available is not None:
        raise ComparisonNotPublishableError(INVALID_IMAGES)
    image_slots = [image.slot for image in window.images]
    omitted_slots = [omission.slot for omission in window.omitted]
    in_order = [slot for slot in INDICIO_IMAGE_SLOTS if slot in image_slots]
    omitted_in_order = [slot for slot in INDICIO_IMAGE_SLOTS if slot in omitted_slots]
    if (
        image_slots != in_order
        or omitted_slots != omitted_in_order
        or sorted(image_slots + omitted_slots) != sorted(INDICIO_IMAGE_SLOTS)
        or any(omission.text != OMISSION_TEXT for omission in window.omitted)
    ):
        raise ComparisonNotPublishableError(INVALID_IMAGES)


@dataclass(frozen=True)
class IndicioImagesNotes:
    """Bloque `imagenes_comparacion` del .procedencia.json y `comparacion` de la colección."""

    selection: str  # "ventana_antes_ahora v1"
    criterion: str  # SELECTION_TEXT
    slots: tuple[str, ...]  # INDICIO_IMAGE_SLOTS
    periods: tuple[str, ...]  # ("1956-1957", "2023")
    policy: str  # ComparisonNotes.policy ("imagenes_comparacion v2")
    warning: str  # INDICIO_IMAGES_WARNING
    served_by: str  # SERVED_BY_TEXT
    not_available: str  # NOT_AVAILABLE_TEXT


def _slot_period(slot_name: str) -> str:
    (slot,) = (slot for slot in COMPARISON_SLOTS if slot.name == slot_name)
    (vintage,) = slot.vintages
    return FLIGHTS[vintage].period


def indicio_images_notes(manifest_notes: ComparisonNotes) -> IndicioImagesNotes:
    return IndicioImagesNotes(
        selection=f"{INDICIO_IMAGES_SELECTION.identifier} v{INDICIO_IMAGES_SELECTION.version}",
        criterion=SELECTION_TEXT,
        slots=INDICIO_IMAGE_SLOTS,
        periods=tuple(_slot_period(slot) for slot in INDICIO_IMAGE_SLOTS),
        policy=manifest_notes.policy,
        warning=INDICIO_IMAGES_WARNING,
        served_by=SERVED_BY_TEXT,
        not_available=NOT_AVAILABLE_TEXT,
    )


def _has_both(window: PublishedWindow) -> bool:
    slots = {image.slot for image in window.images}
    return all(slot in slots for slot in INDICIO_IMAGE_SLOTS)


def _reduced(window: PublishedWindow) -> PublishedWindow:
    images = tuple(image for image in window.images if image.slot in INDICIO_IMAGE_SLOTS)
    present = {image.slot for image in images}
    return PublishedWindow(
        width_px=window.width_px,
        height_px=window.height_px,
        stretch_px=window.stretch_px,
        images=images,
        omitted=tuple(
            PublishedOmission(slot, OMISSION_TEXT)
            for slot in INDICIO_IMAGE_SLOTS
            if slot not in present
        ),
    )


def _choose_window(
    stretch: MultiLineGeometry,
    comparison: StretchComparison,
    selection: MultiLineGeometry | None,
) -> tuple[int, PublishedWindow] | None:
    """Índice y ventana publicada elegidos, o `None` si ninguna contiene el tramo. Comprueba
    antes el manifiesto entero (`check_comparison_coherent` y `publish_window`)."""
    check_comparison_coherent(stretch, comparison)
    published = [publish_window(window, INDICIO_IMAGE_ALT_TEXT) for window in comparison.windows]
    trace = stretch if selection is None else selection
    candidates = [
        (index, window, stretch_length_in_window(trace, comparison.windows[index].window))
        for index, window in enumerate(published)
    ]
    inside = [candidate for candidate in candidates if candidate[2] > 0]
    if not inside:
        return None
    pool = [candidate for candidate in inside if _has_both(candidate[1])] or inside
    # Mayor longitud; en empate, el menor índice del manifiesto.
    index, chosen, _ = min(pool, key=lambda c: (-c[2], c[0]))
    return index, chosen


def indicio_window_choice(
    stretch: MultiLineGeometry,
    comparison: StretchComparison,
    selection: MultiLineGeometry | None = None,
) -> int | None:
    """Índice en `comparison.windows` de la ventana que `build_indicio_images` publica, o
    `None` si el tramo no tiene (un `tramo_demasiado_largo` o fuera de toda ventana). Pura; la
    usan «antes y ahora» y el recorrido, para que enseñen el mismo encuadre (ADR 0155 §3).
    Lanza lo mismo que `build_indicio_images` ante un manifiesto incoherente o con una imagen
    mala."""
    if comparison.status == "tramo_demasiado_largo":
        return None
    chosen = _choose_window(stretch, comparison, selection)
    return chosen[0] if chosen is not None else None


def build_indicio_images(
    stretch: MultiLineGeometry,
    comparison: StretchComparison | None,
    selection: MultiLineGeometry | None = None,
) -> IndicioImages:
    """Bloque de imágenes de un indicio o de uno de sus tramos, o
    `ComparisonNotPublishableError` con un motivo fijo (sin ids ni valores): aviso sin visto
    bueno, tramo ausente del manifiesto, incoherente con `stretch` (= `image_axis` del indicio;
    el manifiesto no cambia), franjas mal cubiertas o con `fallo`, o una imagen fuera de su
    vuelo, licencia o redistribución (en cualquier ventana). Un `tramo_demasiado_largo` sale
    sin ventana y con «Imagen no disponible»; una ventana sin ninguna de las dos imágenes NO
    es fallo: se publica con las dos omisiones declaradas.

    La ventana se elige por la longitud de `selection` dentro de ella (la línea de un tramo
    publicado, #459) o, sin `selection`, por la de `stretch`. Solo cuentan las ventanas que
    lo contienen (longitud > 0): si no hay ninguna, sale sin ventana y con «Imagen no
    disponible»."""
    if not indicio_images_texts_approved():
        raise ComparisonNotPublishableError(IMAGES_WARNING_NOT_APPROVED)
    if comparison is None:
        raise ComparisonNotPublishableError(NOT_IN_MANIFEST)
    if comparison.status == "tramo_demasiado_largo":
        return IndicioImages(None, INDICIO_IMAGES_WARNING, NOT_AVAILABLE_TEXT)
    chosen = _choose_window(stretch, comparison, selection)
    if chosen is None:
        return IndicioImages(None, INDICIO_IMAGES_WARNING, NOT_AVAILABLE_TEXT)
    return IndicioImages(_reduced(chosen[1]), INDICIO_IMAGES_WARNING, None)


__all__ = [
    "IMAGES_WARNING_NOT_APPROVED",
    "INDICIO_IMAGES_SELECTION",
    "INDICIO_IMAGES_TEXTS",
    "INDICIO_IMAGES_TEXT_VALIDATION",
    "INDICIO_IMAGES_WARNING",
    "INDICIO_IMAGE_ALT_TEXT",
    "INDICIO_IMAGE_SLOTS",
    "INVALID_IMAGES",
    "SELECTION_TEXT",
    "IndicioImages",
    "IndicioImagesNotes",
    "build_indicio_images",
    "check_indicio_images",
    "compute_indicio_images_text_hash",
    "indicio_images_notes",
    "indicio_images_text_fingerprint",
    "indicio_images_texts_approved",
    "indicio_window_choice",
    "stretch_length_in_window",
]
