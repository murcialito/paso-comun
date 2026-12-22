"""Paquetes de evidencia de los indicios publicados (historia #563, ADR de #513 §3).

Por municipio: lee solo lo publicado (`discrepancias` y, para el entorno, `vias_pecuarias` y
`camino_actual`), parsea cada feature, calcula su huella, compone un `paquete_indicio@1` por
feature y el `indice_paquetes_indicios@1` en el orden del fichero publicado, y se los da al sink,
que los valida y los escribe todo o nada. Sin red, sin LLM y sin reloj. Un fallo de un municipio
no frena los demás."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_FILE_NAME,
    build_indicio_crossings,
)
from parcel_intel.domain.indicio_package import (
    ENTORNO_LAYERS,
    INDICIO_INDEX_FILE_NAME,
    InvalidIndicioError,
    PublishedIndicioFile,
    ReviewableIndicio,
    build_indicio_index,
    build_indicio_package,
    entorno_block,
    has_published_windows,
    indicio_lines,
    indicio_polygons,
    reviewable_indicios,
)
from parcel_intel.domain.infrastructure_crossing import (
    planning_crossings_only,
    publication_fingerprint,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.domain.review_imagery import ReviewImagery
from parcel_intel.ports.errors import (
    IndicioPackageRejectedError,
    IndicioPackageWriteError,
    InfrastructureCrossingFileError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.evidence_package_sink import WrittenPackages
from parcel_intel.ports.indicio_package_sink import IndicioPackageSink
from parcel_intel.ports.infrastructure_crossing_store import InfrastructureCrossingSource
from parcel_intel.ports.kit_campo import PublishedLayerFileError, PublishedLayerSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource
from parcel_intel.ports.review_imagery import ReviewImageryPlanner

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"
CROSSINGS_MISSING = "sin fichero de cruces"
CROSSINGS_OTHER_PUBLICATION = f"cruces de otra publicación; {REPUBLISH_HINT}"
CROSSINGS_UNREADABLE = f"fichero de cruces no legible; {REPUBLISH_HINT}"


@dataclass(frozen=True)
class IndicioPackagesResult:
    municipality_code: str
    outcome: Literal["escrito", "sin_indicios", "fallo"]
    packages: int = 0
    written: WrittenPackages | None = None
    reason: str | None = None
    crossings: int = 0
    crossings_warning: str | None = None


class BuildIndicioPackagesUseCase:
    def __init__(
        self,
        source: PublishedIndicioSource,
        layers: PublishedLayerSource,
        sink: IndicioPackageSink,
        crossings: InfrastructureCrossingSource | None = None,
        imagery: ReviewImageryPlanner | None = None,
    ) -> None:
        self._source = source
        self._layers = layers
        self._sink = sink
        self._crossings = crossings
        self._imagery = imagery

    def execute(self, municipality_codes: Iterable[str]) -> tuple[IndicioPackagesResult, ...]:
        return tuple(self._one(code) for code in municipality_codes)

    def _one(self, code: str) -> IndicioPackagesResult:
        try:
            return self._build(code)
        except PublishedIndicioFileError as error:
            return IndicioPackagesResult(code, "fallo", reason=f"{error}; {REPUBLISH_HINT}")
        except (InvalidIndicioError, PublishedLayerFileError) as error:
            return IndicioPackagesResult(code, "fallo", reason=str(error))
        except IndicioPackageRejectedError as error:
            return IndicioPackagesResult(
                code, "fallo", reason="; ".join(error.problems[:20]) or str(error)
            )
        except IndicioPackageWriteError as error:
            return IndicioPackagesResult(code, "fallo", reason=str(error))

    def _build(self, code: str) -> IndicioPackagesResult:
        file = self._source.read(code)
        if file is None or not file.features:
            return IndicioPackagesResult(code, "sin_indicios")
        if file.format != PUBLISHED_FORMAT:
            return IndicioPackagesResult(
                code,
                "fallo",
                reason=f"el fichero publicado no está en el formato {PUBLISHED_FORMAT}; "
                f"{REPUBLISH_HINT}",
            )
        items = reviewable_indicios(file)
        layer_files = {layer: self._layers.read(layer, code) for layer in ENTORNO_LAYERS}
        documents: dict[str, dict[str, object]] = {}
        for item in items:
            box = item.bbox()
            entorno: dict[str, Mapping[str, object]] = {
                layer: entorno_block(layer, layer_files[layer], box) for layer in ENTORNO_LAYERS
            }
            documents[f"{item.tramo_id}.json"] = build_indicio_package(
                file, item, entorno, self._review_imagery(item)
            )
        documents[INDICIO_INDEX_FILE_NAME] = build_indicio_index(file, items)
        crossings, warning = self._crossings_document(file, items)
        count = 0
        if crossings is not None:
            documents[INDICIO_CROSSINGS_FILE_NAME] = crossings
            count = len(crossings["cruces"])  # type: ignore[arg-type]
        written = self._sink.write(code, documents)
        return IndicioPackagesResult(
            code,
            "escrito",
            packages=len(items),
            written=written,
            crossings=count,
            crossings_warning=warning,
        )

    def _review_imagery(self, item: ReviewableIndicio) -> ReviewImagery | None:
        """Imágenes de revisión (#760, ADR 0134 §4): solo si la feature publicada no trae
        ninguna ventana y hay planner. `None` si el tramo no tiene nada medible."""
        if self._imagery is None or has_published_windows(item):
            return None
        return self._imagery.plan(indicio_lines(item), indicio_polygons(item))

    def _crossings_document(
        self, file: PublishedIndicioFile, items: Sequence[ReviewableIndicio]
    ) -> tuple[dict[str, object] | None, str | None]:
        """`cruces.json` y, si falta o no casa con lo publicado, un aviso fijo (nunca un fallo:
        el despliegue de cada hora no debe caer por un dato accesorio, ADR 0131 §2)."""
        if self._crossings is None:
            return None, None
        try:
            stored = self._crossings.read(file.municipality_code)
        except InfrastructureCrossingFileError:
            return None, CROSSINGS_UNREADABLE
        if stored is None:
            return None, CROSSINGS_MISSING
        # Solo las features publicadas: las retiradas por revisión (#870) no cuentan.
        published = [item for item in items if item.tramo_id not in file.retired_by_review]
        if stored.publication_fingerprint != publication_fingerprint(published):
            return None, CROSSINGS_OTHER_PUBLICATION
        # Hasta la hija C de #844 la ficha no pinta los cruces de la red del IGN: llevan el
        # texto de planeamiento. Se filtran aquí, de forma explícita.
        return build_indicio_crossings(file, published, planning_crossings_only(stored)), None
