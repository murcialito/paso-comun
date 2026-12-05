"""Trazado histórico vectorizado de una planimetría del IGN, del MTN50, de una
minuta del MTN50 o de un documento paginado del Real Sitio de Aranjuez — historia #19,
ADR 0026 (minutas: historia #221, ADR 0066; Loup y Aguirre: historia #536, ADR 0110).

Un `HistoricTrail` es un camino digitalizado a mano sobre un documento
georreferenciado. Nace `proposed` y solo `approve`/`reject` lo revisan; solo
los aprobados se publican. No sabe nada de fincas: ningún campo de
titularidad, referencia catastral ni parcela. Se *convierte* al trazado común
(#22) cuando haga falta, no lo compone (ADR 0026, decisión 3).
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from types import MappingProxyType
from typing import Literal, TypeGuard, get_args

from parcel_intel.domain.geometry import LineGeometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.trail import SourceKind

ReviewStatus = Literal["proposed", "approved", "rejected"]
# "year": la fecha es genérica de la serie y solo vale como año (Chinchón,
# `1870-01-01`, REGISTRY.md "Planimetrías del IGN por municipio").
DatePrecision = Literal["day", "year"]
# "minuta_mtn50": minutas del MTN50 («catastrones») del IGN, 1:25.000, 1943-1964
# en el ámbito (historia #221, ADR 0066).
SheetDocumentKind = Literal["planimetria", "mtn50", "minuta_mtn50"]
"""Documentos que se sirven por hojas en un WMS del IGN (ADR 0043 y 0066)."""
# "plano_real_sitio": Planos del Real Sitio de Aranjuez de Santiago Loup (1810);
# "topografia_grabada": Topografía del Real Sitio de Aranjuez de Domingo de Aguirre (1775).
# Sin WMS: la imagen es una página de un PDF (historia #536, ADR 0110).
PagedDocumentKind = Literal["plano_real_sitio", "topografia_grabada"]
"""Documentos que se georreferencian página a página desde un PDF (ADR 0110)."""
HistoricDocumentKind = Literal[SheetDocumentKind, PagedDocumentKind]
"""Los cinco tipos (`get_args` los da aplanados)."""

HISTORIC_SOURCE_KIND: Mapping[HistoricDocumentKind, SourceKind] = MappingProxyType(
    {
        "planimetria": "planimetria_historica",
        "mtn50": "mtn50_historico",
        "minuta_mtn50": "minuta_mtn50_historica",
        "plano_real_sitio": "plano_real_sitio_historico",
        "topografia_grabada": "topografia_grabada_historica",
    }
)
"""Correspondencia única tipo de documento -> fuente de trazado (#22). La conversión
`HistoricTrail` -> `Trail` (ADR 0026, decisión 3), cuando llegue, la usa; nadie más
la reescribe (ADR 0066)."""



@dataclass(frozen=True)
class PagedHistoricDocument:
    """Documento histórico que se georreferencia página a página desde un PDF (ADR 0110).
    Sus datos fijos, iguales para todas sus unidades."""

    slug: str  # prefijo del `document_id` y del `unit_id`
    year: int  # año del documento (precisión `year`)
    pages: int  # páginas del PDF cacheado
    catalog_url: str  # URL canónica de la ficha del catálogo (la `image_url` de la unidad)
    provenance_source: str  # plantilla con `{page}` (número de página sin ceros)
    license: str  # `provenance.license` de la imagen y de los trazados
    layer_attribution: str  # atribución por capa (ficha, evidencia, NOTICE)
    scale_denominator: int | None  # escala nominal del catálogo; None = «escala indeterminada»


PAGED_DOCUMENTS: Mapping[PagedDocumentKind, PagedHistoricDocument] = MappingProxyType(
    {
        "plano_real_sitio": PagedHistoricDocument(
            slug="loup1810",
            year=1810,
            pages=11,
            catalog_url="https://www.ign.es/web/catalogo-cartoteca/resources/html/009572.html",
            provenance_source=(
                "Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, "
                "signatura G-10-1, página {page}"
            ),
            license="CC-BY 4.0 ign.es",
            layer_attribution=(
                "Obra derivada de Biblioteca del Instituto Geográfico Nacional CC-BY 4.0 ign.es"
            ),
            scale_denominator=None,
        ),
        "topografia_grabada": PagedHistoricDocument(
            slug="aguirre1775",
            year=1775,
            pages=16,
            catalog_url=(
                "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/"
                "consulta/registro.do?id=23827"
            ),
            provenance_source=(
                "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional "
                "de Madrid, signatura Mp.VI/31, página {page}"
            ),
            license="Public Domain Mark 1.0",
            layer_attribution=(
                "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez (1775), Biblioteca "
                "Regional de Madrid, Public Domain Mark 1.0"
            ),
            scale_denominator=4100,
        ),
    }
)
"""Tabla cerrada de los documentos paginados (ADR 0110, decisión 1). Licencia de Loup
`asumido` en REGISTRY.md; la de Aguirre, `confirmado`."""

UNIT_ID_PATTERN: str = r"(?:c?[0-9]{4,6}-[wh]|(?:loup1810|aguirre1775)-p[0-9]{2}-h)[0-9]+"
"""Patrón único del `unit_id` de una unidad histórica (ADR 0043, 0066 y 0110). Lo usan el
dominio, el lector de `curated/historico/` y la cobertura; la base lo repite en un CHECK."""

_PAGED_DOCUMENT_ID_RE = re.compile(r"(?P<slug>[a-z]+[0-9]{4})-p(?P<page>[0-9]{2})")


def is_paged(kind: HistoricDocumentKind) -> TypeGuard[PagedDocumentKind]:
    """¿Es un tipo paginado (imagen de una página de PDF, ADR 0110)?"""
    return kind in PAGED_DOCUMENTS


def paged_document_id(kind: PagedDocumentKind, page: int) -> str:
    """`<slug>-p<NN>` (`loup1810-p03`). `ValueError` si la página no está en el PDF."""
    document = PAGED_DOCUMENTS[kind]
    if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= document.pages:
        raise ValueError(f"página de {kind} fuera de 1..{document.pages}")
    return f"{document.slug}-p{page:02d}"


def paged_page(document_id: str) -> int:
    """Número de página de un `document_id` paginado (`loup1810-p03` → 3). `ValueError` si
    no tiene la forma `<slug>-p<NN>` de un documento de `PAGED_DOCUMENTS`."""
    match = _PAGED_DOCUMENT_ID_RE.fullmatch(document_id) if isinstance(document_id, str) else None
    if match is None or match["slug"] not in {d.slug for d in PAGED_DOCUMENTS.values()}:
        raise ValueError("document_id no tiene la forma <slug>-p<NN> de un documento paginado")
    return int(match["page"])


METRIC_SRID = 25830

_MUNICIPALITY_CODE_RE = re.compile(r"\d{5}")


class InvalidHistoricTrailError(ValueError):
    """Un `HistoricTrail` no cumple sus invariantes; el mensaje nombra el campo."""


class HistoricTrailAlreadyReviewedError(Exception):
    """Se intentó revisar (o volver a proponer) un trazado que ya no está `proposed`."""

    def __init__(self, identifier: str, status: str) -> None:
        super().__init__(f"El trazado histórico {identifier!r} ya está revisado ({status})")
        self.identifier = identifier
        self.status = status


@dataclass(frozen=True)
class HistoricTrail:
    """Trazado histórico con su documento fuente, fecha, procedencia, error
    de georreferenciación y estado de revisión.

    `georeferencing_error_m` es el error del *documento* georreferenciado del
    que sale el trazado (incertidumbre posicional que el visor mostrará como
    indicio), no de cada vértice. `reviewer` identifica a quien mantiene el
    mapa (p. ej. su usuario de GitHub), nunca a un tercero."""

    identifier: str
    municipality_code: str
    document_kind: HistoricDocumentKind
    document_id: str
    document_date: date
    document_date_precision: DatePrecision
    geometry: LineGeometry
    georeferencing_error_m: float
    provenance: Provenance
    status: ReviewStatus = "proposed"
    reviewer: str | None = None
    reviewed_at: datetime | None = None

    def __post_init__(self) -> None:
        _require_text(self.identifier, "identifier")
        if not (
            isinstance(self.municipality_code, str)
            and _MUNICIPALITY_CODE_RE.fullmatch(self.municipality_code)
        ):
            raise InvalidHistoricTrailError(
                f"municipality_code debe ser un código INE de 5 dígitos: {self.municipality_code!r}"
            )
        if self.document_kind not in get_args(HistoricDocumentKind):
            raise InvalidHistoricTrailError(f"document_kind no reconocido: {self.document_kind!r}")
        _require_text(self.document_id, "document_id")
        # `datetime` es subclase de `date`: se excluye para no mezclar hora.
        if not isinstance(self.document_date, date) or isinstance(self.document_date, datetime):
            raise InvalidHistoricTrailError(
                f"document_date es obligatoria y debe ser una fecha: {self.document_date!r}"
            )
        if self.document_date_precision not in get_args(DatePrecision):
            raise InvalidHistoricTrailError(
                f"document_date_precision no reconocida: {self.document_date_precision!r}"
            )
        _validate_geometry(self.geometry)
        error = self.georeferencing_error_m
        if (
            isinstance(error, bool)
            or not isinstance(error, int | float)
            or not math.isfinite(error)
            or error < 0
        ):
            raise InvalidHistoricTrailError(
                f"georeferencing_error_m debe ser finito y >= 0: {error!r}"
            )
        if not isinstance(self.provenance, Provenance):
            raise InvalidHistoricTrailError("provenance es obligatoria")
        license_ = self.provenance.license
        if not isinstance(license_, str) or not license_.strip():
            raise InvalidHistoricTrailError("provenance.license es obligatoria")
        _validate_review(self)


def _require_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidHistoricTrailError(f"{field} no puede estar vacío")


def _validate_geometry(geometry: object) -> None:
    if not isinstance(geometry, LineGeometry):
        raise InvalidHistoricTrailError("geometry debe ser una LineGeometry")
    if geometry.srid != METRIC_SRID:
        raise InvalidHistoricTrailError(
            f"geometry.srid debe ser {METRIC_SRID}, no {geometry.srid!r}"
        )
    for point in geometry.points:
        if not all(math.isfinite(coordinate) for coordinate in point):
            raise InvalidHistoricTrailError(f"geometry tiene una coordenada no finita: {point!r}")
    if len(set(geometry.points)) < 2:
        raise InvalidHistoricTrailError("geometry necesita al menos dos puntos distintos")


def _validate_review(trail: HistoricTrail) -> None:
    if trail.status not in get_args(ReviewStatus):
        raise InvalidHistoricTrailError(f"status no reconocido: {trail.status!r}")
    if trail.status == "proposed":
        if trail.reviewer is not None or trail.reviewed_at is not None:
            raise InvalidHistoricTrailError(
                "un trazado proposed no puede tener reviewer ni reviewed_at"
            )
        return
    if trail.reviewer is None or trail.reviewed_at is None:
        raise InvalidHistoricTrailError(
            f"un trazado {trail.status} necesita reviewer y reviewed_at"
        )
    _require_text(trail.reviewer, "reviewer")
    if not isinstance(trail.reviewed_at, datetime) or trail.reviewed_at.tzinfo is None:
        raise InvalidHistoricTrailError("reviewed_at debe ser un datetime con zona horaria")


def _review(
    trail: HistoricTrail, status: ReviewStatus, reviewer: str, reviewed_at: datetime
) -> HistoricTrail:
    if trail.status != "proposed":
        raise HistoricTrailAlreadyReviewedError(trail.identifier, trail.status)
    return replace(trail, status=status, reviewer=reviewer, reviewed_at=reviewed_at)


def approve(trail: HistoricTrail, reviewer: str, reviewed_at: datetime) -> HistoricTrail:
    """Devuelve una copia `approved` de un trazado `proposed`; el original no cambia."""
    return _review(trail, "approved", reviewer, reviewed_at)


def reject(trail: HistoricTrail, reviewer: str, reviewed_at: datetime) -> HistoricTrail:
    """Devuelve una copia `rejected` de un trazado `proposed`; el original no cambia."""
    return _review(trail, "rejected", reviewer, reviewed_at)


def derived_work_attribution(trail: HistoricTrail) -> str:
    """Atribución CC BY del IGN: "Obra derivada de <producto> <fecha> <licencia>".
    Usa solo el año del documento, que vale también para fechas genéricas de
    serie (`document_date_precision == "year"`)."""
    return (
        f"Obra derivada de {trail.provenance.source} "
        f"{trail.document_date.year} {trail.provenance.license}"
    )
