"""Sección «Fotogramas históricos (1977, 1984)» del dossier (historia #628, hija C de #621;
ADR de #621 §5).

Lleva, por vuelo (Interministerial y Nacional), la imagen de evidencia ya encajada de #627
(trazado y banda de ± margen sobre el fotograma, sin ortorrectificar), con su pie, el aviso de
encaje aproximado, la atribución y la procedencia. Un vuelo sin encaje sale «sin dato».

Los textos nuevos se entregan a terceros dentro del dossier: llevan su propia marca de visto
bueno del fundador (`HISTORIC_FRAMES_TEXT_VALIDATION`, lección de #567), dada el
2026-12-07; sin marca vigente el dossier se genera sin la sección.

Solo stdlib y `domain`. La procedencia de un recorte es de uso interno (deriva de candidatos
que salen de Catastro): no pasa por la puerta de imágenes publicables de `DossierImage`.
"""

import hashlib
from dataclasses import dataclass
from datetime import date

from parcel_intel.domain.dossier_validation import (
    MAX_SHORT_TEXT,
    InvalidDossierError,
    check_int,
    check_text,
    check_tuple,
)
from parcel_intel.domain.historic_frame import FRAME_FLIGHT_ORDER, FRAME_FLIGHTS
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import TextValidation

SECTION_HISTORIC_FRAMES = "Fotogramas históricos (1977, 1984)"
FRAME_CAPTION = "Vuelo {vuelo} ({fecha}), fotograma {codigo}."
FRAME_WARNING = (
    "Fotograma sin ortorrectificar, encaje aproximado: el trazado dibujado puede "
    "apartarse unos {metros} m de su posición real; la banda marca ese margen."
)
FRAME_NO_ORTHO = (
    "El CNIG no ortorrectifica estos fotogramas; aquí se han encajado a mano con "
    "puntos de control sobre la ortofoto PNOA."
)
FRAME_FLIGHT_NONE = "Vuelo {vuelo}: sin dato en las fuentes consultadas."
FRAME_SECTION_NONE = "Fotogramas históricos: sin dato en las fuentes consultadas."

HISTORIC_FRAMES_TEXTS: tuple[str, ...] = (
    SECTION_HISTORIC_FRAMES,
    FRAME_CAPTION,
    FRAME_WARNING,
    FRAME_NO_ORTHO,
    FRAME_FLIGHT_NONE,
    FRAME_SECTION_NONE,
)

HISTORIC_FRAMES_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 7),
    validation_url="https://github.com/murcialito/paso-comun/issues/628#issuecomment-7475136432",
    text_hash="4d5c3cd283a3f024b3450d36111a442baf83f35539f947050d00185caee356fe",
)
"""Marca del visto bueno del fundador (2026-12-07): fecha, URL y sha256 de
`historic_frames_text_fingerprint()`. Si cambia un texto, la huella deja de casar y el dossier
sale sin la sección hasta un nuevo visto bueno."""

FRAMES_TEXTS_NOT_APPROVED = "fotogramas históricos sin textos aprobados; sección omitida"

_TEXT_NAMES = (
    "TITULO",
    "PIE",
    "AVISO",
    "SIN_ORTORRECTIFICAR",
    "VUELO_SIN_DATO",
    "SECCION_SIN_DATO",
)


def historic_frames_text_fingerprint() -> str:
    """Texto canónico de lo que aprueba el fundador: los seis textos, en orden."""
    return "\n".join(
        f"{name}|{text}" for name, text in zip(_TEXT_NAMES, HISTORIC_FRAMES_TEXTS, strict=True)
    )


def compute_historic_frames_text_hash() -> str:
    return hashlib.sha256(historic_frames_text_fingerprint().encode("utf-8")).hexdigest()


def historic_frames_texts_approved(validation: TextValidation | None) -> bool:
    """La marca existe y su huella es la de los textos de hoy."""
    return validation is not None and validation.text_hash == compute_historic_frames_text_hash()


_JPEG_SIGNATURE = b"\xff\xd8\xff"
_FLIGHT_LABELS = tuple(FRAME_FLIGHTS[f].label for f in FRAME_FLIGHT_ORDER)


@dataclass(frozen=True)
class DossierHistoricFrame:
    """Un vuelo con encaje: imagen de evidencia (JPEG ya comprobada contra su sha256) y la
    procedencia del recorte (uso interno)."""

    flight_label: str
    frame_code: str
    date_text: str
    content: bytes
    alt_text: str
    margin_m: int
    attribution: str
    provenance: Provenance
    download_url: str

    def __post_init__(self) -> None:
        if self.flight_label not in _FLIGHT_LABELS:
            raise InvalidDossierError("fotograma: vuelo", "no es un vuelo conocido")
        check_text(self.frame_code, "fotograma: código", max_length=MAX_SHORT_TEXT)
        check_text(self.date_text, "fotograma: fecha", max_length=MAX_SHORT_TEXT)
        if not isinstance(self.content, bytes) or not self.content:
            raise InvalidDossierError("fotograma: contenido", "vacío")
        if not self.content.startswith(_JPEG_SIGNATURE):
            raise InvalidDossierError("fotograma: contenido", "no empieza por la firma JPEG")
        check_text(self.alt_text, "fotograma: texto alternativo", max_length=MAX_SHORT_TEXT)
        check_int(self.margin_m, "fotograma: margen", minimum=1)
        check_text(self.attribution, "fotograma: atribución")
        check_text(self.download_url, "fotograma: URL de descarga")
        provenance = self.provenance
        if not isinstance(provenance, Provenance):
            raise InvalidDossierError("fotograma: procedencia", "no es una Provenance")
        check_text(provenance.source, "fotograma: procedencia: fuente")
        check_text(provenance.url, "fotograma: procedencia: URL")
        if provenance.license is None or not provenance.license.strip():
            raise InvalidDossierError("fotograma: procedencia: licencia", "sin licencia")
        if provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise InvalidDossierError(
                "fotograma: procedencia", "debe estar marcada como solo uso interno"
            )


@dataclass(frozen=True)
class DossierHistoricFrames:
    frames: tuple[DossierHistoricFrame, ...]  # 0-2, en FRAME_FLIGHT_ORDER
    missing_flights: tuple[str, ...]  # etiquetas de los vuelos sin dato

    def __post_init__(self) -> None:
        check_tuple(self.frames, "fotogramas", non_empty=False)
        check_tuple(self.missing_flights, "fotogramas: vuelos sin dato", non_empty=False)
        shown = [f.flight_label for f in self.frames if isinstance(f, DossierHistoricFrame)]
        if len(shown) != len(self.frames):
            raise InvalidDossierError("fotogramas", "no es un DossierHistoricFrame")
        everything = [*shown, *self.missing_flights]
        if sorted(everything) != sorted(_FLIGHT_LABELS):
            raise InvalidDossierError("fotogramas", "cada vuelo sale una vez, con o sin dato")
        if shown != [label for label in _FLIGHT_LABELS if label in shown]:
            raise InvalidDossierError("fotogramas", "fuera del orden de los vuelos")
