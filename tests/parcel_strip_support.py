"""Dobles y fábricas sintéticas de la señal «parcela en la franja» (historia #443, ADR 0087).

Todo es sintético: ninguna geometría ni referencia catastral es real. Los casos del oráculo
son los de la tabla «Oráculo» del ADR 0087: franja x ∈ [0, 500], y ∈ [0, 20] (10 000 m²),
parcelas en x ∈ [−100, 600] salvo nota, t = 3 m; cada caso se puede desplazar `dx` para que
varias piezas no compartan parcelas.
"""

from datetime import date

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.parcel_strip import MunicipalParcelStripReport
from parcel_intel.domain.provenance import Provenance
from tests.cut_signal_support import CADASTRE, URBAN, parcel, rect

IDEM = Provenance("IDEM (sintético)", "https://example.invalid/idem", date(2026, 11, 30))
TILE_SIDE_M = 5000.0
STRIP_LENGTH_M = 500.0
STRIP_WIDTH_M = 20.0
CASE_SPACING_M = 2000.0


def _road_ref(k: int) -> str:
    """Rústica de número >= 9000 (camino o dominio público), sintética."""
    return f"28043A991{9000 + k:05d}"


def _ordinary_ref(k: int) -> str:
    """Rústica de número < 9000 (no camino), sintética."""
    return f"28043A991{k:05d}"


def strip_piece(
    code: str = "VP-1",
    dx: float = 0.0,
    length_m: float = STRIP_LENGTH_M,
    width_m: float = STRIP_WIDTH_M,
    trail_type: str = "Vereda",
) -> ClippedLivestockTrail:
    geometry = rect(dx, 0.0, dx + length_m, width_m)
    return clipped(code, geometry, trail_type)


def clipped(code: str, geometry: Geometry, trail_type: str = "Vereda") -> ClippedLivestockTrail:
    source = LivestockTrail(
        trail_type=trail_type,
        name="Vía sintética",
        municipality_code="28043",
        municipality_name="Sintético",
        trail_code=code,
        length_m=1.0,
        area_m2=1.0,
        geometry=geometry,
        provenance=IDEM,
    )
    return ClippedLivestockTrail(source=source, geometry=geometry, area_m2=1.0, share_of_source=1.0)


def layer_of(
    *pieces: ClippedLivestockTrail,
    bbox: tuple[float, float, float, float] = (-200.0, -200.0, 20000.0, 300.0),
) -> MunicipalLivestockTrailLayer:
    boundary = MunicipalBoundary("28043", "Sintético", rect(*bbox), CADASTRE)
    return MunicipalLivestockTrailLayer(municipality=boundary, trails=tuple(pieces))


def oracle_parcels(case: str, dx: float = 0.0) -> list[Parcel]:
    """Parcelas de un caso de la tabla «Oráculo» del ADR 0087, desplazadas `dx`. Las
    referencias cambian con `dx` para que dos casos no compartan parcela al deduplicar."""
    n = round(dx / CASE_SPACING_M) * 10

    def road_ref(k: int) -> str:
        return _road_ref(n + k)

    def ordinary_ref(k: int) -> str:
        return _ordinary_ref(n + k)

    def r(x0: float, y0: float, x1: float, y1: float) -> Geometry:
        return rect(x0 + dx, y0, x1 + dx, y1)

    def road(y: float) -> Parcel:
        return parcel(road_ref(1), r(-100, y, 600, 120))

    def farm(y: float) -> Parcel:
        return parcel(ordinary_ref(1), r(-100, -100, 600, y))

    match case:
        case "baja":
            return [farm(8), road(8)]
        case "media":
            return [farm(10), road(10)]
        case "alta":
            return [
                parcel(ordinary_ref(1), r(-100, -100, 250, 120)),
                parcel(ordinary_ref(2), r(250, -100, 600, 120)),
            ]
        case "borde":
            return [farm(2), road(2)]
        case "solape":
            return [farm(10), road(8)]
        case "vacia":
            return []
        case "otra":
            return [parcel(URBAN, r(-100, -100, 600, 12)), road(12)]
        case "local":
            return [
                parcel(ordinary_ref(1), r(200, -100, 300, 15)),
                parcel(road_ref(1), r(-100, -100, 200, 120)),
                parcel(road_ref(2), r(300, -100, 600, 120)),
                parcel(road_ref(3), r(200, 15, 300, 120)),
            ]
    raise ValueError(case)


road_ref = _road_ref
ordinary_ref = _ordinary_ref

# Tabla «Oráculo» del ADR 0087, literal (calculada a mano):
# caso: (camino, no camino, otra, sin parcela, núcleo, mancha m², parcelas, resultado, confianza)
ORACLE: dict[str, tuple[float, float, float, float, float, float, int, str, str | None]] = {
    "baja": (0.60, 0.40, 0.0, 0.0, 0.25, 2500.0, 1, "indicio", "baja"),
    "media": (0.50, 0.50, 0.0, 0.0, 0.35, 3500.0, 1, "indicio", "media"),
    "alta": (0.0, 1.0, 0.0, 0.0, 1.0, 10000.0, 2, "indicio", "alta"),
    "borde": (0.90, 0.10, 0.0, 0.0, 0.0, 0.0, 0, "sin_indicio", None),
    "solape": (0.60, 0.40, 0.0, 0.0, 0.25, 2500.0, 1, "indicio", "baja"),
    "vacia": (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0, "sin_indicio", None),
    "otra": (0.40, 0.0, 0.60, 0.0, 0.0, 0.0, 0, "sin_indicio", None),
    "local": (0.85, 0.15, 0.0, 0.0, 0.1128, 1128.0, 1, "sin_indicio", None),
}


class Layers:
    def __init__(self, layer: MunicipalLivestockTrailLayer) -> None:
        self._layer = layer
        self.requests: list[str] = []

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        self.requests.append(municipality_code)
        return self._layer


class ParcelStripSink:
    def __init__(self) -> None:
        self.written: list[MunicipalParcelStripReport] = []

    def write(self, report: MunicipalParcelStripReport) -> None:
        self.written.append(report)
