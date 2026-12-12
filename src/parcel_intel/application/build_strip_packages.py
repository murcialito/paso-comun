"""Paquetes de evidencia de los indicios de franja pendientes de revisar (historia #771, ADR A
de #769).

Por municipio: `ListStripReviewsUseCase` (solo con las señales de `queue_signals()`) da los
indicios con su estado de revisión; `strip_queue` deja los de confianza alta o media sin
resolver; se compone un `paquete_franja@1` por indicio y el `indice_paquetes_franjas@1` en el
orden de la cola, y se los da al sink, que los valida y los escribe todo o nada. Lee ficheros
internos (nunca lo publicado). Sin red, sin LLM y sin reloj. Un municipio que falla no frena
los demás; ningún motivo lleva ids, rutas ni valores leídos.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from parcel_intel.application.list_strip_reviews import ListStripReviewsUseCase
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_package import (
    build_strip_index,
    build_strip_package,
    queue_signals,
    strip_evidence,
    strip_queue,
)
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_signals import STRIP_SIGNALS
from parcel_intel.ports.errors import (
    StripPackageRejectedError,
    StripPackageWriteError,
    StripSignalFileError,
    StripSignalUnavailableError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from parcel_intel.ports.evidence_package_sink import WrittenPackages
from parcel_intel.ports.strip_package_sink import StripPackageSink
from parcel_intel.ports.strip_signal_source import StripSignalSource
from parcel_intel.ports.trail_layer import MunicipalTrailLayerPort

NO_SIGNAL_FILES = (
    "sin ficheros de señal de franja; regenera con estrechamiento-via-pecuaria y parcela-en-franja"
)
WRITE_FAILED = "no se pudieron escribir los paquetes de franjas"
SIGNAL_UNREADABLE = "fichero de señal de franja no válido; regenera las señales de franja"
LAYER_UNREADABLE = "capa de vías pecuarias no legible"


@dataclass(frozen=True)
class StripPackagesResult:
    municipality_code: str
    outcome: Literal["escrito", "sin_vias", "sin_senales", "fallo"]
    packages: int = 0
    high: int = 0
    medium: int = 0
    written: WrittenPackages | None = None
    reason: str | None = None


class BuildStripPackagesUseCase:
    def __init__(
        self,
        listing: ListStripReviewsUseCase,
        signals: Mapping[StripSignalName, StripSignalSource],
        layers: MunicipalTrailLayerPort,
        sink: StripPackageSink,
    ) -> None:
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
            provenance = self._signal_provenance(code, {q.indicio.signal for q in queue})
            layer = self._layers.get_layer("via_pecuaria_oficial", code).provenance
        except (StripSignalUnavailableError, StripSignalFileError):
            return StripPackagesResult(code, "fallo", reason=SIGNAL_UNREADABLE)
        except (TrailLayerUnavailableError, TrailLayerFileError):
            return StripPackagesResult(code, "fallo", reason=LAYER_UNREADABLE)
        packages = [
            build_strip_package(
                item,
                strip_evidence(item.indicio, STRIP_SIGNALS),
                provenance[item.indicio.signal],
                layer,
            )
            for item in queue
        ]
        written = self._sink.write(code, packages, build_strip_index(code, packages))
        return StripPackagesResult(
            code,
            "escrito",
            packages=len(packages),
            high=sum(1 for p in packages if p.confidence == "alta"),
            medium=sum(1 for p in packages if p.confidence == "media"),
            written=written,
        )

    def _signal_provenance(
        self, code: str, signals: set[StripSignalName]
    ) -> dict[StripSignalName, tuple[Provenance, ...]]:
        return {name: self._signals[name].read(code).provenance for name in sorted(signals)}
