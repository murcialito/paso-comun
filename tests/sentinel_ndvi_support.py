"""Dobles y fábricas sintéticas de la señal de NDVI de Sentinel-2 (historia #954, ADR 0165).

Todo es sintético. Geometría base: franja x ∈ [0, 500], y ∈ [0, 20] (20 m de ancho, 10 000 m²,
100 píxeles puros: i 0..49, j 0..1) con un tramo recto de 500 m en y = 10; una parcela rústica
`ordinaria` x ∈ [0, 500], y ∈ [-100, 0] que toca la franja. Colindantes con ella:
x ∈ [0, 500] e y ∈ [-100, -10] (la franja ampliada 10 m deja fuera lo de y > -10): 50 × 9 = 450
píxeles puros (i 0..49, j -10..-2).
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta

from parcel_intel.domain.geometry import BBox
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    IndicioStretchFile,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sentinel_ndvi_signal import (
    Campaign,
    MunicipalNdviReport,
    NdviCampaignIndex,
    NdviSceneRef,
    PixelKey,
)
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError
from tests.cut_signal_support import parcel, rect
from tests.parcel_strip_support import clipped, layer_of

INE = "28043"
CAMPAIGN = Campaign(2026)
STRETCH_A = "ti-00000000000000a1"
STRETCH_B = "ti-00000000000000b2"
ROUTE = "vp-2804301"
OTHER_ROUTE = "vp-2804302"
TRAIL_CODE = "2804301"
OTHER_TRAIL_CODE = "2804302"
SEARCH = Provenance(
    "sentinel-2-l2a (sintético)", "https://example.invalid/search", date(2026, 12, 24)
)
SCENES_PROVENANCE = "https://example.invalid/cog/"
ORDINARY = "28043A99100001"  # rústica de número < 9000: no camino (sintética)
ROAD = "28043A99109001"  # número >= 9000: camino (sintética)

# NDVI de las colindantes por escena (12 escenas de la campaña): p10 = 0,2, p90 = 0,695,
# amplitud = 0,495 (comprobado a mano con `quantiles(n=10, method="inclusive")`).
NEIGHBOUR_CURVE = (0.2, 0.25, 0.35, 0.5, 0.65, 0.75, 0.7, 0.5, 0.3, 0.25, 0.2, 0.2)


def stretch(stretch_id: str, dx: float = 0.0, length_m: float = 500.0) -> IndicioStretch:
    return IndicioStretch(
        stretch_id=stretch_id,
        km_start=0.0,
        km_end=length_m,
        length_m=length_m,
        too_short=False,
        municipality_code=INE,
        route_municipalities=(INE,),
        line=((dx, 10.0), (dx + length_m, 10.0)),
    )


def indicio(record_id: str, route_id: str | None, *stretches: IndicioStretch) -> IndicioStretches:
    return IndicioStretches(
        record_id=record_id,
        kind="AUSENTE_EN_FUENTE",
        counterpart_source="catastro_vt",
        route_id=route_id,
        no_axis_reason=None if stretches else "sin_eje_sin_geometria",
        no_axis_detail=None,
        stretches=tuple(stretches),
        pieces=(),
    )


class StretchFile:
    """`IndicioStretchSource` falso: un fichero (o `None`) por municipio."""

    def __init__(self, *indicios: IndicioStretches, missing: bool = False) -> None:
        self._indicios = indicios
        self._missing = missing

    def get_stretches(self, municipality_code: str) -> IndicioStretchFile | None:
        if self._missing:
            return None
        return IndicioStretchFile(
            municipality_code=municipality_code,
            discrepancy_criterion_id="sintetico",
            method="tramos_indicio@4",
            axis_method="eje_franja@1",
            thresholds=(),
            indicios=self._indicios,
        )


class Layers:
    """`MunicipalLivestockTrailLayerPort` falso (o que lanza el error dado)."""

    def __init__(self, layer: MunicipalLivestockTrailLayer | Exception) -> None:
        self._layer = layer
        self.requests: list[str] = []

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        self.requests.append(municipality_code)
        if isinstance(self._layer, Exception):
            raise self._layer
        return self._layer


def strip_layer(*codes: str) -> MunicipalLivestockTrailLayer:
    """Capa con una franja x ∈ [0, 500], y ∈ [0, 20] por código, la k-ésima desplazada 2000·k m
    en x (lejos de las demás: ninguna recorta a otra)."""
    pieces = [
        clipped(code, rect(2000.0 * k, 0.0, 2000.0 * k + 500.0, 20.0))
        for k, code in enumerate(codes)
    ]
    return layer_of(*pieces, bbox=(-300.0, -300.0, 4900.0, 400.0))


def ordinary_parcel(reference: str = ORDINARY, dx: float = 0.0) -> Parcel:
    """Parcela rústica no camino bajo la franja (y ∈ [-100, 0])."""
    return parcel(reference, rect(dx, -100.0, dx + 500.0, 0.0))


def scene_ref(k: int) -> NdviSceneRef:
    return NdviSceneRef(
        scene_id=f"S2_SINTETICA_{k:02d}",
        scene_date=date(2025, 10, 5) + timedelta(days=k * 30),
        municipality_code=INE,
        provenance=Provenance(
            "sentinel-2-l2a (sintético)",
            f"{SCENES_PROVENANCE}{k:02d}/red.tif",
            date(2026, 12, 24),
            "CC BY 4.0 (sintética)",
        ),
    )


def campaign_index(count: int = len(NEIGHBOUR_CURVE), failed: int = 0) -> NdviCampaignIndex:
    return NdviCampaignIndex(
        municipality_code=INE,
        campaign=CAMPAIGN,
        window=(-300.0, -300.0, 4900.0, 400.0),
        scenes=tuple(scene_ref(k) for k in range(count)),
        searched=count + failed,
        failed=failed,
        search_provenance=SEARCH,
    )


class FakeScenes:
    """`SentinelNdviScenesPort` falso. `strip_value(k)` y `neighbour_value(k)` dan el NDVI de
    cada grupo (franja: j >= 0; colindantes: j < 0) en la escena `k`; `cloud(k)` es la
    fracción de píxeles que quedan sin valor (por la ordenada, de abajo arriba)."""

    def __init__(
        self,
        index: NdviCampaignIndex | SentinelNdviUnavailableError,
        strip_value: Callable[[int], float] = lambda k: NEIGHBOUR_CURVE[k % 12] + 0.02,
        neighbour_value: Callable[[int], float] = lambda k: NEIGHBOUR_CURVE[k % 12],
        cloud: Callable[[int], float] = lambda k: 0.0,
    ) -> None:
        self._index = index
        self._strip = strip_value
        self._neighbour = neighbour_value
        self._cloud = cloud
        self.calls: list[tuple[str, frozenset[PixelKey]]] = []
        self.campaign_calls = 0
        self._busy = False

    def campaign_scenes(self, municipality_code: str, campaign: Campaign) -> NdviCampaignIndex:
        self.campaign_calls += 1
        if isinstance(self._index, SentinelNdviUnavailableError):
            raise self._index
        return self._index

    def scene_values(
        self, scene: NdviSceneRef, pixels: frozenset[PixelKey]
    ) -> Mapping[PixelKey, float]:
        assert not self._busy, "dos escenas a la vez"
        self._busy = True
        try:
            self.calls.append((scene.scene_id, pixels))
            k = int(scene.scene_id.rsplit("_", 1)[1])
            keep = 1.0 - self._cloud(k)
            groups: dict[bool, list[PixelKey]] = {True: [], False: []}
            for pixel in sorted(pixels):
                groups[pixel[1] >= 0].append(pixel)
            values: dict[PixelKey, float] = {}
            for is_strip, members in groups.items():
                value = self._strip(k) if is_strip else self._neighbour(k)
                for pixel in members[: round(len(members) * keep)]:
                    values[pixel] = value
            return values
        finally:
            self._busy = False


class Sink:
    def __init__(self) -> None:
        self.written: list[MunicipalNdviReport] = []

    def write(self, report: MunicipalNdviReport) -> None:
        self.written.append(report)


class Parcels:
    """`ParcelsInAreaPort` falso: devuelve las parcelas que tocan la tesela."""

    def __init__(self, parcels: Sequence[Parcel], fail: Exception | None = None) -> None:
        self._parcels = list(parcels)
        self._fail = fail
        self.requests: list[BBox] = []

    def get_parcels_in_bbox(self, bbox: BBox) -> list[Parcel]:
        self.requests.append(bbox)
        if self._fail is not None:
            raise self._fail
        return list(self._parcels)
