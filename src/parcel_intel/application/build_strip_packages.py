"""Paquetes de evidencia de los indicios de franja pendientes de revisar (historia #771, ADR A
de #769).

Por municipio: `ListStripReviewsUseCase` (solo con las señales de `queue_signals()`) da los
indicios con su estado de revisión; `strip_queue` deja los de confianza alta o media sin
resolver; se compone un `paquete_franja@1` por indicio y el `indice_paquetes_franjas@1` en el
orden de la cola, y se los da al sink, que los valida y los escribe todo o nada. Lee ficheros
internos (nunca lo publicado). Sin red, sin LLM y sin reloj. Un municipio que falla no frena
los demás; ningún motivo lleva ids, rutas ni valores leídos.

Trozos retirados (#783, ADR 0138): con `withdrawn`, `published`, `pieces` y `withdrawn_reviews`
(todos o ninguno), cada municipio comprueba que el fichero `trozos_retirados@1` casa con lo
publicado (la misma comprobación que `publicar-franja`; si no casa, falla el municipio entero),
asocia cada trozo a la pieza que contiene su punto medio, reconcilia con las decisiones de
`curated/franjas/<ine>/retirados/` y mezcla los `paquete_trozo_retirado@1` con los de franja en
el índice. Sin los cuatro, la salida es idéntica a la de antes. Si no existe ni el fichero de
trozos ni lo publicado, el municipio se arma solo con franjas y lo dice.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from parcel_intel.application.list_strip_reviews import ListStripReviewsUseCase
from parcel_intel.application.withdrawn_pieces_check import (
    WithdrawnCheckError,
    checked_withdrawn_pieces,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError, livestock_trail_role
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_package import (
    StripPackage,
    WithdrawnStripPackage,
    build_strip_index,
    build_strip_package,
    queue_order_key,
    queue_signals,
    strip_evidence,
    strip_queue,
)
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import StripReviewState
from parcel_intel.domain.strip_signals import STRIP_SIGNALS
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces
from parcel_intel.domain.withdrawn_strip_review import (
    InvalidWithdrawnStripReviewError,
    QueuedWithdrawnStrip,
    TrailPieceRef,
    associate_withdrawn_strips,
    build_withdrawn_strip_package,
    reconcile_withdrawn_strips,
    withdrawn_strip_queue,
)
from parcel_intel.ports.errors import (
    LivestockTrailLayerOutdatedError,
    StripPackageRejectedError,
    StripPackageWriteError,
    StripReviewFileError,
    StripSignalFileError,
    StripSignalUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.evidence_package_sink import WrittenPackages
from parcel_intel.ports.livestock_trail_pieces import LivestockTrailPiecesPort
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.strip_package_sink import StripPackageSink
from parcel_intel.ports.strip_signal_source import StripSignalSource
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort
from parcel_intel.ports.withdrawn_pieces_store import WithdrawnPiecesSource
from parcel_intel.ports.withdrawn_strip_review_source import WithdrawnStripReviewSource

NO_SIGNAL_FILES = (
    "sin ficheros de señal de franja; regenera con estrechamiento-via-pecuaria y parcela-en-franja"
)
WRITE_FAILED = "no se pudieron escribir los paquetes de franjas"
SIGNAL_UNREADABLE = "fichero de señal de franja no válido; regenera las señales de franja"
LAYER_UNREADABLE = "capa de vías pecuarias no legible"
_LIVESTOCK_SOURCE: SourceKind = "via_pecuaria_oficial"


@dataclass(frozen=True)
class WithdrawnStripCounts:
    """Recuento de los trozos retirados de un municipio (ADR 0138). `without_publication`:
    no hay ni fichero de trozos ni discrepancias publicadas; el municipio va solo con franjas."""

    queued: int = 0
    resolved: int = 0
    without_signal: int = 0
    without_piece: int = 0
    without_route: int = 0
    without_publication: bool = False


@dataclass(frozen=True)
class StripPackagesResult:
    municipality_code: str
    outcome: Literal["escrito", "sin_vias", "sin_senales", "fallo"]
    packages: int = 0
    high: int = 0
    medium: int = 0
    written: WrittenPackages | None = None
    reason: str | None = None
    withdrawn: WithdrawnStripCounts | None = None  # solo con trozos retirados configurados


class BuildStripPackagesUseCase:
    def __init__(
        self,
        listing: ListStripReviewsUseCase,
        signals: Mapping[StripSignalName, StripSignalSource],
        layers: MunicipalTrailLayerPort,
        sink: StripPackageSink,
        withdrawn: WithdrawnPiecesSource | None = None,
        published: PublishedIndicioSource | None = None,
        pieces: LivestockTrailPiecesPort | None = None,
        withdrawn_reviews: WithdrawnStripReviewSource | None = None,
    ) -> None:
        extras = (withdrawn, published, pieces, withdrawn_reviews)
        if any(e is not None for e in extras) and any(e is None for e in extras):
            raise ValueError("los trozos retirados necesitan los cuatro puertos o ninguno")
        self._withdrawn = withdrawn
        self._published = published
        self._pieces = pieces
        self._withdrawn_reviews = withdrawn_reviews
        self._listing = listing
        self._signals = signals
        self._layers = layers
        self._sink = sink

    def execute(self, municipality_codes: Iterable[str]) -> tuple[StripPackagesResult, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> StripPackagesResult:
        try:
            return self._build(code)
        except StripPackageRejectedError as error:
            return StripPackagesResult(
                code, "fallo", reason="; ".join(error.problems[:20]) or str(error)
            )
        except StripPackageWriteError:
            return StripPackagesResult(code, "fallo", reason=WRITE_FAILED)
        except WithdrawnCheckError as error:
            return StripPackagesResult(code, "fallo", reason=error.reason)
        except StripReviewFileError as error:
            return StripPackagesResult(code, "fallo", reason=error.detail)
        except InvalidWithdrawnStripReviewError as error:
            return StripPackagesResult(code, "fallo", reason=str(error))

    def _build(self, code: str) -> StripPackagesResult:
        listing = self._listing.execute([code])[0]
        if listing.outcome == "fallo":
            return StripPackagesResult(code, "fallo", reason=listing.error)
        if listing.outcome == "sin_vias" or listing.state is None:
            return StripPackagesResult(code, "sin_vias")
        if len(listing.missing_signals) == len(queue_signals()):
            return StripPackagesResult(code, "sin_senales", reason=NO_SIGNAL_FILES)
        queue = strip_queue(listing.state)
        try:
            withdrawn_queue, counts, stored = self._withdrawn_queue(code, listing.state)
        except (TrailLayerUnavailableError, TrailLayerFileError, LivestockTrailLayerOutdatedError):
            return StripPackagesResult(code, "fallo", reason=LAYER_UNREADABLE)
        needed = {q.indicio.signal for q in queue}
        for withdrawn_item in withdrawn_queue:
            needed.update(i.signal for i in withdrawn_item.strip.signals)
        try:
            provenance = self._signal_provenance(code, needed)
            layer = self._layers.get_layer("via_pecuaria_oficial", code).provenance
        except (StripSignalUnavailableError, StripSignalFileError):
            return StripPackagesResult(code, "fallo", reason=SIGNAL_UNREADABLE)
        except (TrailLayerUnavailableError, TrailLayerFileError):
            return StripPackagesResult(code, "fallo", reason=LAYER_UNREADABLE)
        packages: list[StripPackage | WithdrawnStripPackage] = [
            build_strip_package(
                item,
                strip_evidence(item.indicio, STRIP_SIGNALS),
                provenance[item.indicio.signal],
                layer,
            )
            for item in queue
        ]
        if counts is not None:
            packages += [
                build_withdrawn_strip_package(
                    item,
                    provenance,
                    layer,
                    stored.method if stored else "",
                    stored.publication_fingerprint if stored else "",
                )
                for item in withdrawn_queue
            ]
            packages.sort(key=queue_order_key)
        written = self._sink.write(code, packages, build_strip_index(code, packages))
        return StripPackagesResult(
            code,
            "escrito",
            packages=len(packages),
            high=sum(1 for p in packages if p.confidence == "alta"),
            medium=sum(1 for p in packages if p.confidence == "media"),
            written=written,
            withdrawn=counts,
        )

    def _withdrawn_queue(
        self, code: str, state: StripReviewState
    ) -> tuple[
        tuple[QueuedWithdrawnStrip, ...], WithdrawnStripCounts | None, StoredWithdrawnPieces | None
    ]:
        """La cola de trozos retirados, su recuento y el fichero comprobado; `((), None, None)`
        sin trozos configurados."""
        if (
            self._withdrawn is None
            or self._published is None
            or self._pieces is None
            or self._withdrawn_reviews is None
        ):
            return (), None, None
        stored = checked_withdrawn_pieces(code, self._withdrawn, self._published)
        if stored is None:
            return (), WithdrawnStripCounts(without_publication=True), None
        refs = self._piece_refs(code)
        association = associate_withdrawn_strips(
            code, stored, refs, [item.indicio for item in state.indicios]
        )
        reconciled = reconcile_withdrawn_strips(
            code, association.strips, self._withdrawn_reviews.reviews(code)
        )
        queue = withdrawn_strip_queue(reconciled)
        counts = WithdrawnStripCounts(
            queued=len(queue),
            resolved=reconciled.resolved(),
            without_signal=association.without_signal,
            without_piece=association.without_piece,
            without_route=association.without_route,
        )
        return queue, counts, stored

    def _piece_refs(self, code: str) -> list[TrailPieceRef]:
        """Las piezas `via` de la capa con su geometría (EPSG:25830)."""
        assert self._pieces is not None
        trails = {t.identifier: t for t in self._layers.get_layer(_LIVESTOCK_SOURCE, code).trails}
        refs: list[TrailPieceRef] = []
        for piece in self._pieces.get_pieces(code):
            try:
                role = livestock_trail_role(piece.trail_type, piece.trail_code)
            except UnknownLivestockTrailTypeError:  # el listado ya lo habría rechazado
                continue
            trail = trails.get(piece.piece_id)
            if role == "via" and trail is not None:
                refs.append(
                    TrailPieceRef(
                        piece.piece_id,
                        piece.trail_code,
                        piece.name,
                        piece.trail_type,
                        trail.geometry,
                    )
                )
        return refs

    def _signal_provenance(
        self, code: str, signals: set[StripSignalName]
    ) -> dict[StripSignalName, tuple[Provenance, ...]]:
        return {name: self._signals[name].read(code).provenance for name in sorted(signals)}
