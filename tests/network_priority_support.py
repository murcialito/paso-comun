"""Escenarios sintéticos E1–E9 de la prioridad de red (historia #212, Diseño §6).

Todo es sintético: límite cuadrado x, y ∈ [−1000, 1000] en EPSG:25830, una vía
pecuaria en franja `VP-1` y caminos del IGN en línea. Nada es real.
"""

import dataclasses
import hashlib
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateWriter
from parcel_intel.domain.cut_candidate import (
    CutCandidate,
    MunicipalCutCandidateReport,
    SignalRef,
    SignalSupport,
)
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import SourceRef, TrailRef, samples_stretch, trail_samples
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, Point
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.network_priority import MunicipalNetworkPriorityReport
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.errors import MunicipalBoundaryNotFoundError
from tests.trail_factories import line_shape as line_shape
from tests.trail_factories import make_provenance, make_trail
from tests.trail_factories import strip_shape as strip_shape

CODE = "28043"
IGN: SourceKind = "ign_red_transporte"
VIA: SourceKind = "via_pecuaria_oficial"
HISTORIC: SourceKind = "planimetria_historica"
CATASTRO: SourceKind = "catastro_vt"

BOUNDARY_PROVENANCE = Provenance(
    "IGN unidades administrativas (sintético)",
    "https://example.invalid/ign/au",
    date(2026, 11, 26),
    "CC BY 4.0 (sintética)",
    Redistribution.PUBLIC,
)


def boundary(code: str = CODE, half: float = 1000.0) -> MunicipalBoundary:
    ring = ((-half, -half), (half, -half), (half, half), (-half, half), (-half, -half))
    return MunicipalBoundary(
        ine_code=code,
        name="Municipio sintético",
        geometry=Geometry(rings=(ring,), srid=25830),
        provenance=BOUNDARY_PROVENANCE,
    )


def vp1(code: str = CODE) -> Trail:
    """Franja x ∈ [−100, 100], y ∈ [−10, 10], anillo antihorario (h = 9,0909)."""
    return make_trail("VP-1", VIA, strip_shape(-100, -10, 100, 10), municipality_code=code)


def ign(identifier: str, *points: Point, code: str = CODE) -> Trail:
    return make_trail(identifier, IGN, line_shape(*points), municipality_code=code)


def w_road(code: str = CODE) -> Trail:
    return ign("W", (-1000.0, 0.0), (-100.0, 0.0), code=code)


def vp1_stretch(one_side: bool = False) -> MultiLineGeometry:
    """Tramo = piezas de VP-1 con −40 <= x <= 40 y |y| < 5 (o solo y < 0)."""
    samples = trail_samples(vp1().geometry)
    selected = [
        -40.0 <= s.point[0] <= 40.0 and abs(s.point[1]) < 5.0 and (not one_side or s.point[1] < 0)
        for s in samples
    ]
    return on_grid(samples_stretch(samples, selected))


def on_grid(stretch: MultiLineGeometry) -> MultiLineGeometry:
    """El fichero de candidatos guarda el tramo a 0,01 m: el tramo ya va en esa rejilla
    para que leer y escribir no lo cambie (lección de #128)."""
    lines = tuple(
        tuple((round(x, 2) + 0.0, round(y, 2) + 0.0) for x, y in ln) for ln in stretch.lines
    )
    return MultiLineGeometry(lines=lines, srid=stretch.srid)


def candidate(
    stretch: MultiLineGeometry,
    subject_kind: SourceKind = VIA,
    subject_id: str = "VP-1",
    candidate_id: str = "0123456789abcdef",
    code: str = CODE,
) -> CutCandidate:
    support = SignalSupport(
        signal=SignalRef("parcela_no_camino", 1, "no_se_distingue"),
        support_fraction=1.0,
        no_data_fraction=0.0,
        provenance=(),
    )
    return CutCandidate(
        candidate_id=candidate_id,
        municipality_code=code,
        subject=TrailRef(
            trail_id=subject_id,
            source=SourceRef(
                kind=subject_kind, provenance=make_provenance(subject_kind), data_date=None
            ),
        ),
        discrepancy_ids=("r1",),
        stretch=stretch,
        conditions=("no_se_distingue",),
        signals=(support,),
        confidence=0.5,
        evidence=(),
        method=CUT_METHOD,
    )


def e1_trails() -> list[Trail]:
    return [vp1(), w_road(), ign("E", (100.0, 0.0), (600.0, 0.0), (600.0, 1000.0))]


def e2_trails(prolonged: bool = False) -> list[Trail]:
    end = 1000.0 if prolonged else 400.0
    return [vp1(), w_road(), ign("E", (100.0, 0.0), (end, 0.0))]


def e3_trails() -> list[Trail]:
    return [
        vp1(),
        w_road(),
        ign("E", (100.0, 0.0), (1000.0, 0.0)),
        ign("B", (-300.0, 0.0), (-300.0, 200.0), (300.0, 200.0), (300.0, 0.0)),
    ]


def e5_trails() -> list[Trail]:
    return [
        ign("R1", (-1000.0, 500.0), (-20.0, 500.0)),
        ign("R2", (20.0, 500.0), (1000.0, 500.0)),
    ]


def e5_candidate(candidate_id: str = "0123456789abcdef") -> CutCandidate:
    return candidate(
        line_shape((-20.0, 500.0), (20.0, 500.0)),
        subject_kind=HISTORIC,
        subject_id="H-1",
        candidate_id=candidate_id,
    )


def e6_trails() -> list[Trail]:
    return [*e1_trails(), ign("X", (0.0, -1000.0), (0.0, 1000.0))]


def with_code(trails: Sequence[Trail], code: str) -> list[Trail]:
    return [dataclasses.replace(t, municipality_code=code) for t in trails]


def candidate_report(
    candidates: Sequence[CutCandidate], code: str = CODE
) -> MunicipalCutCandidateReport:
    return MunicipalCutCandidateReport(
        municipality_code=code,
        method=CUT_METHOD,
        discrepancy_criterion_id="discrepancia_trazados@2",
        base_record_ids=("r1",),
        signals=(),
        candidates=tuple(candidates),
    )


def write_candidates(directory: Path, candidates: Sequence[CutCandidate], code: str = CODE) -> Path:
    GeoJsonCutCandidateWriter(directory).write(candidate_report(candidates, code))
    return directory / f"{code}.geojson"


_DIRECTORIES: dict[tuple[SourceKind, str | None], str] = {
    (VIA, None): "vias_pecuarias",
    (IGN, "unpaved"): "camino_actual",
    (IGN, "paved"): "camino_asfaltado",
}


def _geometry(trail: Trail) -> dict[str, object]:
    if isinstance(trail.geometry, Geometry):
        return {
            "type": "MultiPolygon",
            "coordinates": [[[list(p) for p in ring]] for ring in trail.geometry.rings],
        }
    return {
        "type": "MultiLineString",
        "coordinates": [[list(p) for p in line] for line in trail.geometry.lines],
    }


def write_layer(
    derived: Path,
    source: SourceKind,
    trails: Sequence[Trail],
    code: str = CODE,
    surface: str | None = None,
) -> Path:
    """Capa en el formato común que lee `GeoJsonTrailLayerReader` (sintética)."""
    if source == IGN and surface is None:
        surface = "unpaved"
    directory = derived / _DIRECTORIES[(source, surface)]
    directory.mkdir(parents=True, exist_ok=True)
    provenance = make_provenance(source, surface or "capa")
    properties: dict[str, object] = {
        "fuente": source,
        "municipio": code,
        "procedencia": {
            "fuente": provenance.source,
            "url": provenance.url,
            "fecha_descarga": provenance.retrieved_at.isoformat(),
            "licencia": provenance.license,
            "redistribucion": provenance.redistribution.value,
        },
    }
    if surface is not None:
        properties["superficie"] = surface
    collection = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "properties": properties,
        "features": [
            {
                "type": "Feature",
                "id": trail.identifier,
                "geometry": _geometry(trail),
                "properties": {"papel": trail.role},
            }
            for trail in trails
        ],
    }
    path = directory / f"{code}.geojson"
    path.write_text(json.dumps(collection, ensure_ascii=False), encoding="utf-8")
    return path


def write_network(
    derived: Path,
    trails: Sequence[Trail],
    code: str = CODE,
    paved: Sequence[Trail] = (),
    skip: Sequence[str] = (),
) -> None:
    """Escribe las tres capas de red (vías pecuarias, camino actual y asfaltado) salvo las
    de `skip` (nombres de directorio)."""
    if "vias_pecuarias" not in skip:
        write_layer(derived, VIA, [t for t in trails if t.source == VIA], code)
    if "camino_actual" not in skip:
        write_layer(derived, IGN, [t for t in trails if t.source == IGN], code)
    if "camino_asfaltado" not in skip:
        write_layer(derived, IGN, paved, code, surface="paved")


class Boundaries:
    """`MunicipalBoundaryPort` falso: el cuadrado sintético para cualquier código."""

    def __init__(self, missing: Sequence[str] = ()) -> None:
        self._missing = tuple(missing)
        self.calls: list[tuple[str, ...]] = []

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        self.calls.append(tuple(ine_codes))
        missing = [code for code in ine_codes if code in self._missing]
        if missing:
            raise MunicipalBoundaryNotFoundError(missing)
        return [boundary(code) for code in ine_codes]


class MemorySink:
    def __init__(self) -> None:
        self.written: list[MunicipalNetworkPriorityReport] = []

    def write(self, report: MunicipalNetworkPriorityReport) -> None:
        self.written.append(report)


def tree_snapshot(root: Path) -> dict[str, str]:
    """Ruta relativa → sha256 de cada fichero bajo `root`."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
