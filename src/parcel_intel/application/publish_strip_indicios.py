"""Publicar los indicios de franja aprobados: capa `franjas` — historia #538, ADR 0104.

Orden: (1) la marca de los textos (si falla, no se lee ningún municipio); (2) por municipio,
el estado de revisión de #534 **solo con las señales publicables** (puerta abierta y texto
aprobado): capa, fichero de cada señal, correspondencia con la capa, revisiones, tabla de
resolución; las revisiones de señales cerradas (SIGPAC hoy) no se reconcilian, solo se
cuentan, y su fichero no se lee; (3) aprobaciones caducadas o revisiones huérfanas fallan el
municipio; (4) los aprobados se arman con la geometría de la pieza, que debe pasar la puerta
`PublishableLayer`; (5) si algún municipio falla, no se llama al sink. Un municipio sin
aprobados retira su fichero anterior. Sin red, LLM ni reloj. Los motivos de fallo son fijos
o nombran solo `<señal>/<pieza>` (ya públicos).

Recorte (#772, ADR 0136): con el fichero interno `trozos_retirados@1` (`withdrawn`), cada
municipio con aprobados comprueba que es de `WITHDRAWAL_METHOD` y que su huella es la de
la colección `discrepancias` publicada de ese municipio (`published`), y recorta cada
pieza con el pasillo de los trozos retirados por #416 (`cutter`) antes de armar la capa.
Una pieza sin resto no se publica y su aprobación sigue vigente. Sin fichero, de otro
método o de otra publicación, falla el municipio (todo o nada). Sin `withdrawn` (solo tests
anteriores a #772) no se recorta.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from parcel_intel.application.build_indicio_legal_statuses import (
    REASON_LAYER_INVALID,
    REASON_LAYER_MISSING,
)
from parcel_intel.application.list_strip_reviews import ListStripReviewsUseCase
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.indicio_package import InvalidIndicioError, reviewable_indicios
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.publication import NotRedistributableError, PublishableLayer
from parcel_intel.domain.published_layers import PublishedFile
from parcel_intel.domain.published_strip import (
    StripLayerPublication,
    StripPublicationError,
    build_strip_layer,
    strip_indicio_texts_approved,
)
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import (
    StaleStripApprovalError,
    StripReviewSet,
    check_strip_approvals_current,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS, StripSignalSpec
from parcel_intel.domain.strip_withdrawal_cut import (
    STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
    StripCutNotes,
    lines_near,
    strip_cut,
)
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces
from parcel_intel.ports.corridor_subtraction import CorridorSubtractionPort
from parcel_intel.ports.errors import (
    PublishedIndicioFileError,
    StripSignalFileError,
    StripSignalUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
    WithdrawnPiecesFileError,
)
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.published_strip_sink import PublishedStripSink
from parcel_intel.ports.strip_review_source import StripReviewSource
from parcel_intel.ports.strip_signal_source import StripSignalSource
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort
from parcel_intel.ports.withdrawn_pieces_store import WithdrawnPiecesSource

_LIVESTOCK_SOURCE: SourceKind = "via_pecuaria_oficial"

TEXTS_NOT_APPROVED = (
    "los textos de la capa franjas no tienen el visto bueno del fundador "
    "(STRIP_INDICIO_TEXT_VALIDATION); no se lee ningún municipio"
)
REASON_NOT_REDISTRIBUTABLE = "la capa de vías pecuarias no es publicable"
REASON_NO_NAME = "capa de vías pecuarias sin nombre de municipio; regenérala"
REASON_ORPHANS_WITHOUT_TRAILS = "revisiones de franja sin vías pecuarias en el municipio"
_RERUN = "vuelve a ejecutar publicar-discrepancias"
REASON_WITHDRAWN_MISSING = f"sin fichero de trozos retirados; {_RERUN}"
REASON_WITHDRAWN_INVALID = f"fichero de trozos retirados no válido; {_RERUN}"
REASON_WITHDRAWN_OTHER_METHOD = f"fichero de trozos retirados de otro método; {_RERUN}"
REASON_WITHDRAWN_STALE = f"el fichero de trozos retirados no corresponde a lo publicado; {_RERUN}"
REASON_DISCREPANCIES_MISSING = "sin discrepancias publicadas; ejecuta publicar-discrepancias"
REASON_DISCREPANCIES_INVALID = f"discrepancias publicadas no legibles; {_RERUN}"
REASON_PIECE_CRS = "pieza aprobada fuera de EPSG:25830; no se puede recortar"
_METRIC_SRID = 25830


@dataclass(frozen=True)
class MunicipalStripPublication:
    municipality_code: str
    publication: StripLayerPublication | None = None  # None = sin indicios aprobados
    counts: Mapping[StripSignalName, int] = field(default_factory=dict)  # aprobados por señal
    error: str | None = None
    cut_notes: StripCutNotes | None = None  # #772: recuentos del recorte (también sin capa)


@dataclass(frozen=True)
class StripPublicationResult:
    texts_error: str | None = None
    municipalities: tuple[MunicipalStripPublication, ...] = ()
    closed_signals: Mapping[StripSignalName, int] = field(default_factory=dict)
    """Señales sin publicar y cuántas revisiones suyas quedaron sin usar."""
    published: tuple[PublishedFile, ...] = ()
    retired: tuple[str, ...] = ()

    @property
    def failed(self) -> bool:
        return self.texts_error is not None or any(m.error for m in self.municipalities)


class _Failure(Exception):
    """Motivo fijo de un fallo de municipio."""


class _PublishableReviews:
    """Deja pasar solo las revisiones de las señales publicables y cuenta las demás."""

    def __init__(self, source: StripReviewSource, publishable: frozenset[str]) -> None:
        self._source = source
        self._publishable = publishable
        self.unused: dict[StripSignalName, int] = {}
        self.kept: dict[str, StripReviewSet] = {}

    def reviews(self, municipality_code: str) -> StripReviewSet:
        full = self._source.reviews(municipality_code)
        kept = tuple(r for r in full.reviews if r.signal in self._publishable)
        for review in full.reviews:
            if review.signal not in self._publishable:
                self.unused[review.signal] = self.unused.get(review.signal, 0) + 1
        result = StripReviewSet(kept, full.roster)
        self.kept[municipality_code] = result
        return result


class PublishStripIndiciosUseCase:
    def __init__(
        self,
        pieces: LivestockTrailPiecesPort,
        layers: MunicipalTrailLayerPort,
        signals: Mapping[StripSignalName, StripSignalSource],
        reviews: StripReviewSource,
        sink: PublishedStripSink,
        specs: Mapping[StripSignalName, StripSignalSpec] = STRIP_SIGNALS,
        withdrawn: WithdrawnPiecesSource | None = None,
        published: PublishedIndicioSource | None = None,
        cutter: CorridorSubtractionPort | None = None,
    ) -> None:
        if withdrawn is not None and (published is None or cutter is None):
            raise ValueError("el recorte necesita `published` y `cutter`")
        self._withdrawn = withdrawn
        self._published = published
        self._cutter = cutter
        self._pieces = pieces
        self._layers = layers
        self._specs = specs
        self._publishable = {
            name: source
            for name, source in signals.items()
            if name in specs and specs[name].publishable
        }
        self._reviews = reviews
        self._sink = sink

    def execute(self, municipality_codes: Sequence[str]) -> StripPublicationResult:
        if not strip_indicio_texts_approved():
            return StripPublicationResult(texts_error=TEXTS_NOT_APPROVED)
        reviews = _PublishableReviews(self._reviews, frozenset(self._publishable))
        listing = ListStripReviewsUseCase(self._pieces, self._layers, self._publishable, reviews)
        outcomes = tuple(self._one(code, listing, reviews) for code in municipality_codes)
        closed = {
            name: reviews.unused.get(name, 0)
            for name in sorted(self._specs)
            if name not in self._publishable
        }
        if any(outcome.error for outcome in outcomes):
            return StripPublicationResult(municipalities=outcomes, closed_signals=closed)
        publications = [o.publication for o in outcomes if o.publication is not None]
        retire = [o.municipality_code for o in outcomes if o.publication is None]
        published, retired = self._sink.publish(publications, retire)
        return StripPublicationResult(
            municipalities=outcomes,
            closed_signals=closed,
            published=published,
            retired=retired,
        )

    def _one(
        self, code: str, listing: ListStripReviewsUseCase, reviews: _PublishableReviews
    ) -> MunicipalStripPublication:
        try:
            return self._publication(code, listing, reviews)
        except _Failure as failure:
            return MunicipalStripPublication(code, error=str(failure))
        except StaleStripApprovalError as error:
            return MunicipalStripPublication(code, error=str(error))
        except StripPublicationError as error:
            return MunicipalStripPublication(code, error=str(error))

    def _publication(
        self, code: str, listing: ListStripReviewsUseCase, reviews: _PublishableReviews
    ) -> MunicipalStripPublication:
        result = listing.execute([code])[0]
        if result.outcome == "fallo":
            raise _Failure(result.error or "fallo del municipio")
        kept = reviews.kept.get(code, StripReviewSet())
        if result.outcome == "sin_vias":
            if kept.reviews:
                raise _Failure(REASON_ORPHANS_WITHOUT_TRAILS)
            return MunicipalStripPublication(code)
        state = result.state
        assert state is not None  # garantizado con "listado"
        for signal in result.missing_signals:
            if any(review.signal == signal for review in kept.reviews):
                raise _Failure(f"sin fichero de {signal}; {self._specs[signal].regenerate_hint}")
        check_strip_approvals_current(state)
        approved = [item for item in state.indicios if item.status == "approved"]
        counts: dict[StripSignalName, int] = {}
        for item in approved:
            counts[item.indicio.signal] = counts.get(item.indicio.signal, 0) + 1
        if not approved:
            return MunicipalStripPublication(code)
        trails, layer_provenance, name = self._layer(code, {i.indicio.piece_id for i in approved})
        provenance = {signal: self._signal_provenance(code, signal) for signal in sorted(counts)}
        geometries, cut_notes = self._cut(code, trails)
        publication = build_strip_layer(
            code,
            name,
            approved,
            trails,
            layer_provenance,
            provenance,
            self._specs,
            geometries=geometries,
            cut_notes=cut_notes,
        )
        return MunicipalStripPublication(
            code, publication=publication, counts=counts, cut_notes=cut_notes
        )

    def _cut(
        self, code: str, trails: Mapping[str, Trail]
    ) -> tuple[dict[str, Geometry | None] | None, StripCutNotes | None]:
        """La geometría recortada de las piezas que tocan un pasillo de trozo retirado (las demás
        no figuran: salen enteras) y los recuentos. `(None, None)` sin recorte configurado."""
        if self._withdrawn is None or self._cutter is None:
            return None, None
        stored = self._stored_pieces(code)
        lines = tuple(piece.line for piece in stored.pieces)
        geometries: dict[str, Geometry | None] = {}
        cut = removed = holed = 0
        for piece_id in sorted(trails):
            geometry = trails[piece_id].geometry
            if not isinstance(geometry, Geometry):
                continue
            near = lines_near(geometry, lines)
            if not near:
                continue
            if geometry.srid != _METRIC_SRID:
                raise _Failure(REASON_PIECE_CRS)
            parts = self._cutter.subtract_corridors(
                geometry, near, STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M
            )
            result = strip_cut(geometry, parts)
            holed += result.holed_parts
            if result.geometry is geometry:
                continue
            geometries[piece_id] = result.geometry
            if result.geometry is None:
                removed += 1
            else:
                cut += 1
        notes = StripCutNotes(
            file_method=stored.method,
            file_fingerprint=stored.publication_fingerprint,
            withdrawn_pieces=len(stored.pieces),
            cut=cut,
            removed=removed,
            holed_parts=holed,
        )
        return geometries, notes

    def _stored_pieces(self, code: str) -> StoredWithdrawnPieces:
        """El fichero interno de trozos retirados, comprobado contra lo publicado (ADR 0136
        §2). Los motivos son fijos y piden volver a ejecutar `publicar-discrepancias`."""
        assert self._withdrawn is not None and self._published is not None
        try:
            stored = self._withdrawn.read(code)
        except WithdrawnPiecesFileError as error:
            raise _Failure(REASON_WITHDRAWN_INVALID) from error
        if stored is None:
            raise _Failure(REASON_WITHDRAWN_MISSING)
        if stored.method != WITHDRAWAL_METHOD:
            raise _Failure(REASON_WITHDRAWN_OTHER_METHOD)
        try:
            file = self._published.read(code)
            if file is None:
                raise _Failure(REASON_DISCREPANCIES_MISSING)
            fingerprint = publication_fingerprint(reviewable_indicios(file))
        except (PublishedIndicioFileError, InvalidIndicioError) as error:
            raise _Failure(REASON_DISCREPANCIES_INVALID) from error
        if fingerprint != stored.publication_fingerprint:
            raise _Failure(REASON_WITHDRAWN_STALE)
        return stored

    def _layer(self, code: str, piece_ids: set[str]) -> tuple[dict[str, Trail], Provenance, str]:
        try:
            layer = self._layers.get_layer(_LIVESTOCK_SOURCE, code)
        except TrailLayerUnavailableError as error:
            raise _Failure(REASON_LAYER_MISSING) from error
        except TrailLayerFileError as error:
            raise _Failure(REASON_LAYER_INVALID) from error
        trails = tuple(t for t in layer.trails if t.identifier in piece_ids)
        try:
            PublishableLayer[Trail](
                name=f"franjas/{code}", items=trails, layer_provenance=layer.provenance
            )
        except NotRedistributableError as error:
            raise _Failure(REASON_NOT_REDISTRIBUTABLE) from error
        if not layer.municipality_name:
            raise _Failure(REASON_NO_NAME)
        return {t.identifier: t for t in trails}, layer.provenance, layer.municipality_name

    def _signal_provenance(self, code: str, signal: StripSignalName) -> tuple[Provenance, ...]:
        """La procedencia del fichero de la señal (ya validado por el listado)."""
        try:
            return self._publishable[signal].read(code).provenance
        except (StripSignalUnavailableError, StripSignalFileError) as error:
            raise _Failure(
                f"fichero de {signal} no válido; {self._specs[signal].regenerate_hint}"
            ) from error
