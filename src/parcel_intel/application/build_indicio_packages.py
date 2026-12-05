"""Paquetes de evidencia de los indicios publicados (historia #563, ADR de #513 §3).

Por municipio: lee solo lo publicado (`discrepancias` y, para el entorno, `vias_pecuarias` y
`camino_actual`), parsea cada feature, calcula su huella, compone un `paquete_indicio@1` por
feature y el `indice_paquetes_indicios@1` en el orden del fichero publicado, y se los da al sink,
que los valida y los escribe todo o nada. Sin red, sin LLM y sin reloj. Un fallo de un municipio
no frena los demás."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from parcel_intel.domain.indicio_package import (
    ENTORNO_LAYERS,
    INDICIO_INDEX_FILE_NAME,
    InvalidIndicioError,
    build_indicio_index,
    build_indicio_package,
    entorno_block,
    reviewable_indicios,
)
from parcel_intel.domain.published_stretches import PUBLISHED_FORMAT
from parcel_intel.ports.errors import (
    IndicioPackageRejectedError,
    IndicioPackageWriteError,
    PublishedIndicioFileError,
)
from parcel_intel.ports.evidence_package_sink import WrittenPackages
from parcel_intel.ports.indicio_package_sink import IndicioPackageSink
from parcel_intel.ports.kit_campo import PublishedLayerFileError, PublishedLayerSource
from parcel_intel.ports.published_indicio_source import PublishedIndicioSource

REPUBLISH_HINT = "vuelve a publicar con publicar-discrepancias"


@dataclass(frozen=True)
class IndicioPackagesResult:
    municipality_code: str
    outcome: Literal["escrito", "sin_indicios", "fallo"]
    packages: int = 0
    written: WrittenPackages | None = None
    reason: str | None = None


class BuildIndicioPackagesUseCase:
    def __init__(
        self,
        source: PublishedIndicioSource,
        layers: PublishedLayerSource,
        sink: IndicioPackageSink,
    ) -> None:
        self._source = source
        self._layers = layers
        self._sink = sink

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
            documents[f"{item.tramo_id}.json"] = build_indicio_package(file, item, entorno)
        documents[INDICIO_INDEX_FILE_NAME] = build_indicio_index(file, items)
        written = self._sink.write(code, documents)
        return IndicioPackagesResult(code, "escrito", packages=len(items), written=written)
