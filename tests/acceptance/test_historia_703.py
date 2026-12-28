"""Historia #703: en vías pecuarias anchas, un camino sin asfaltar del IGN que recorre la franja
por dentro cuenta como coincidente (criterio `discrepancia_trazados@3`, ADR 0126). Los
docstrings copian el criterio literal.

Ajustes, explicados también en la PR:

- **CA7** se prueba con el caso de uso de `candidatos-corte` (`DetectCutCandidatesUseCase`, la
  señal de Catastro sobre una parcela ordinaria sintética) y con `reconcile`, la función de
  dominio de `revision-candidatos`, sobre un informe @3 sintético y su equivalente @2. Una
  revisión cuyo tramo cambia sale **no vigente**: como el `candidate_id` lleva el tramo, queda
  huérfana (el candidato ya no existe con ese id), que `revision-candidatos` cuenta igual que una
  caducada (`StaleCandidateApprovalError`). Nada escribe en `curated/`: el test compara los
  bytes del `curated/candidatos/` temporal antes y después.
- **CA9** (pasada real) se hace en local con `nice -n 19`, un municipio cada vez; el test
  `fuera_de_ci` solo comprueba el resumen agregado que deja la pasada.
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import dataclasses
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    DiscrepancyFileFormatError,
    read_report,
)
from parcel_intel.adapters.discrepancy_files.geojson_writer import report_to_geojson_text
from parcel_intel.application.cut_signals import CadastralParcelSignalProvider
from parcel_intel.application.detect_cut_candidates import DetectCutCandidatesUseCase
from parcel_intel.domain import discrepancy_detection as detection
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    SourceRef,
    TrailComparison,
    TrailRef,
    compare_trail_versions,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    STRIP_COVER_MAX_ANGLE_DEG,
    STRIP_COVER_MIN_ALIGNED_M,
    STRIP_COVER_UNPAVED_SUBJECTS,
)
from parcel_intel.domain.discrepancy_criterion import CRITERION as CURRENT_CRITERION
from parcel_intel.domain.discrepancy_detection import criterion_label, previous_criterion_label
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import (
    DiscrepancyRecord,
    LayerSummary,
    MunicipalDiscrepancyReport,
    TrailLayer,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, Point
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_discrepancy import (
    PREDECESSOR_SHARED,
    build_discrepancy_layer,
)
from parcel_intel.domain.published_stretches import StretchNotPublishableError
from parcel_intel.domain.trail import SourceKind, Trail
from tests.convergence_support import indicio_images, indicio_tables, no_axis_stretches
from tests.cut_signal_support import ORDINARY, Boundaries, ParcelsPort, Sink, parcel, rect

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
INE = "28043"
NAME = "Municipio sintético"


# --- Ayudantes ---------------------------------------------------------------------------


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(
        kind,
        Provenance(
            "SINTÉTICO",
            "https://example.invalid/703",
            date(2026, 12, 8),
            "SINTÉTICA",
            Redistribution.PUBLIC,
        ),
        None,
    )


VIA = _source("via_pecuaria_oficial")
IGN = _source("ign_red_transporte")
CAT = _source("catastro_vt")
HIST = _source("planimetria_historica")

# Cañada de 400 m × 75 m. Pseudo-eje a h = 30000 / 950 = 31,58 m de cada borde.
CANADA = ((0.0, 0.0), (400.0, 0.0), (400.0, 75.0), (0.0, 75.0))
HEADER_XS = (round(30000 / 950, 1), round(400 - 30000 / 950, 1))
# Camino a 14 m del centro de la franja (y = 51,5), dentro del polígono: a 19,9 m del
# pseudo-eje del borde largo cercano, más que la tolerancia del par (11,18 m).
INSIDE_Y = 51.5
FULL = ((-10.0, INSIDE_Y), (410.0, INSIDE_Y))  # la recorre entera y sale por los dos extremos
CENTRAL = ((100.0, INSIDE_Y), (300.0, INSIDE_Y))  # solo los 200 m centrales


def _strip(ring: tuple[Point, ...] = CANADA) -> Geometry:
    return Geometry(rings=(ring,), srid=25830)


def _lines(*parts: tuple[Point, ...]) -> MultiLineGeometry:
    return MultiLineGeometry(lines=tuple(parts), srid=25830)


# Desde #1033 (ADR 0176) el criterio actual es @5 y el anterior @4: @3, el de esta historia, es
# `ancestors[0]`, @2 es `ancestors[1]` y @1 `ancestors[2]` (desde #846, @3 era `previous`). Aquí
# `CRITERION` es @3 y `PREVIOUS_CRITERION` es @2, y `_compare` devuelve la vista @3 frente a @2
# (`_v3_view`). Las franjas de estos tests no tienen piezas movidas ni DESPLAZAMIENTO: @5 = @4 =
# @3 salvo el criterio.
CRITERION, PREVIOUS_CRITERION = ANCESTOR_CRITERIA[:2]


def _v3_view(comparison: TrailComparison) -> TrailComparison:
    return TrailComparison(
        current=comparison.ancestors[0] if comparison.ancestors else None,
        previous=comparison.ancestors[1] if comparison.ancestors else None,
        unpaved_strip_m=comparison.unpaved_strip_m,
        ancestors=comparison.ancestors[2:],
    )


def _raw_compare(
    road: MultiLineGeometry,
    *,
    paved: bool = False,
    a: SourceRef = VIA,
    b: SourceRef = IGN,
    subject: Geometry | None = None,
) -> TrailComparison:
    counterpart = ComparableTrail(TrailRef("R", b), road, paved_road=paved)
    shape = subject if subject is not None else _strip()
    return compare_trail_versions(ComparableTrail(TrailRef("S", a), shape), b, [counterpart])


def _compare(
    road: MultiLineGeometry,
    *,
    paved: bool = False,
    a: SourceRef = VIA,
    b: SourceRef = IGN,
    subject: Geometry | None = None,
) -> TrailComparison:
    return _v3_view(_raw_compare(road, paved=paved, a=a, b=b, subject=subject))


def _relabelled(discrepancy: Discrepancy | None) -> Discrepancy | None:
    """El resultado @2 con la etiqueta de @3 («idéntico salvo el criterio»)."""
    if discrepancy is None:
        return None
    return dataclasses.replace(discrepancy, criterion=CRITERION)


def _zone_points(discrepancy: Discrepancy) -> set[tuple[float, float]]:
    zone = discrepancy.zone
    assert isinstance(zone, MultiLineGeometry)
    return {(round(x, 1), round(y, 1)) for line in zone.lines for x, y in line}


def _only_headers(discrepancy: Discrepancy) -> bool:
    return all(x in HEADER_XS for x, _ in _zone_points(discrepancy))


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_camino_que_recorre_la_franja_entera_deja_solo_las_cabeceras() -> None:
    """CA1. Dados una vía pecuaria (rectángulo de 400 m × 75 m) y un camino sin asfaltar del IGN paralelo al lado largo, a 14 m del centro de la franja (dentro del polígono), que la recorre entera y sale por los dos extremos, cuando se compara con `discrepancia_trazados@3`, entonces sale un `SOLAPE` cuya zona son **solo las cabeceras** (las piezas del pseudo-eje de los dos lados cortos), ningún trozo del lado largo; `longitud_no_coincidente_m` = 50 y `longitud_cubierta_por_franja_m` = 200. Con `@2`, el mismo caso sale como `SOLAPE` con 250 m no coincidentes, que incluyen el lado largo entero; en `cambio_criterio` cuenta como «cambia de zona», con 200 m perdidos."""
    comparison = _compare(_lines(FULL))
    current, previous = comparison.current, comparison.previous
    assert current is not None and previous is not None
    assert current.criterion == CRITERION == dataclasses.replace(CRITERION, version=3)
    assert current.kind == "SOLAPE"
    assert _only_headers(current)
    assert current.measurement("longitud_no_coincidente_m") == pytest.approx(50.0)
    assert current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(200.0)
    assert [ref.trail_id for ref in current.counterpart_trails] == ["R"]

    assert previous.criterion == PREVIOUS_CRITERION
    assert previous.kind == "SOLAPE"
    assert previous.measurement("longitud_no_coincidente_m") == pytest.approx(250.0)
    # El lado largo sur entero está en la zona (el norte ya lo cubre la distancia: el camino
    # va a 8,1 m de su pseudo-eje).
    assert not _only_headers(previous)
    assert 31.6 in {y for _, y in _zone_points(previous)}

    # «Cambia de zona», con 200 m perdidos, de @2 a @3 (la vista de arriba). Desde #1033 el bloque
    # `cambio_criterio` compara @4 con @5, y en esta franja (un SOLAPE) no cambia nada.
    report = detection.detect_municipal_discrepancies(INE, *_layers(_lines(FULL)))
    change = report.criterion_change
    assert change is not None and change.previous_criterion == previous_criterion_label()
    [row] = [r for r in change.rows if r.source_a == "via_pecuaria_oficial"]
    assert (row.previous_count, row.unchanged, row.disappeared) == (1, 1, 0)
    assert row.lost_m == pytest.approx(0.0)


# --- CA2 -----------------------------------------------------------------------------------


def test_ca2_camino_en_los_200_m_centrales_deja_cabeceras_y_extremos() -> None:
    """CA2. Dado el caso de CA1 con el camino cubriendo solo los 200 m centrales, cuando se compara con @3, entonces sale un `SOLAPE` cuya zona son las cabeceras y los dos extremos del lado largo (los 100 m de cada lado). `longitud_no_coincidente_m` baja de 365 (@2) a 265 y `longitud_cubierta_por_franja_m` = 100. El camino figura entre los implicados."""
    comparison = _compare(_lines(CENTRAL))
    current, previous = comparison.current, comparison.previous
    assert current is not None and previous is not None
    assert current.kind == "SOLAPE" and previous.kind == "SOLAPE"
    assert previous.measurement("longitud_no_coincidente_m") == pytest.approx(365.0)
    assert current.measurement("longitud_no_coincidente_m") == pytest.approx(265.0)
    assert current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(100.0)
    assert [ref.trail_id for ref in current.counterpart_trails] == ["R"]
    # Zona: cabeceras y, del lado largo, solo x ≤ 100 o x ≥ 300.
    for x, _ in _zone_points(current):
        assert x in HEADER_XS or x <= 100.0 or x >= 300.0
    xs = {x for x, _ in _zone_points(current)}
    assert min(xs) == 0.0 and max(xs) == 400.0


# --- CA3 -----------------------------------------------------------------------------------


def test_ca3_camino_por_fuera_del_borde_mas_alla_del_margen_no_cubre() -> None:
    """CA3. Dado un camino sin asfaltar que corre a 8 m por fuera del borde del polígono (más que el margen de 5 m), paralelo, cuando se compara con @3, entonces no cubre nada por franja y el resultado es idéntico al de @2 salvo el criterio. Lo mismo si va a 4 m por fuera: entonces sí cubre, igual que una carretera con el ADR 0102 §2."""
    outside = _compare(_lines(((-10.0, 83.0), (410.0, 83.0))))
    assert outside.previous is not None
    assert outside.current == _relabelled(outside.previous)

    near = _compare(_lines(((-10.0, 79.0), (410.0, 79.0))))
    paved = _compare(_lines(((-10.0, 79.0), (410.0, 79.0))), paved=True)
    assert near.current is not None and near.previous is not None
    assert near.current.measurement("longitud_cubierta_por_franja_m") > 0.0
    assert near.current.measurement("longitud_no_coincidente_m") < near.previous.measurement(
        "longitud_no_coincidente_m"
    )
    # Igual que una carretera asfaltada con @2.
    assert paved.previous is not None
    assert near.current == _relabelled(dataclasses.replace(paved.previous))


# --- CA4 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "road",
    [
        ((100.0, -60.0), (300.0, 140.0)),  # cruce a 45°
        ((200.0, -20.0), (200.0, 95.0)),  # cruce a 90°
        ((190.0, INSIDE_Y), (210.0, INSIDE_Y)),  # dentro y alineado, 20 m (< 25 m)
    ],
    ids=["cruce_45", "cruce_90", "alineado_20m"],
)
def test_ca4_cruces_y_tramos_cortos_no_cubren(road: tuple[Point, ...]) -> None:
    """CA4. Dado un camino sin asfaltar dentro del polígono que lo cruza a más de 30° del borde, o que va alineado menos de 25 m seguidos, cuando se compara con @3, entonces no cubre por franja (mismos umbrales que el ADR 0102)."""
    assert STRIP_COVER_MAX_ANGLE_DEG == 30.0 and STRIP_COVER_MIN_ALIGNED_M == 25.0
    comparison = _compare(_lines(road))
    assert comparison.previous is not None
    assert comparison.current == _relabelled(comparison.previous)


# --- CA5 -----------------------------------------------------------------------------------


def test_ca5_otros_sujetos_y_fuentes_historicas_no_cambian() -> None:
    """CA5. Dado un sujeto que no es vía pecuaria (parcela `VT` de Catastro como sujeto) con un camino sin asfaltar dentro y paralelo, y dado un par con una fuente histórica como contraparte, cuando se compara con @3, entonces el resultado es idéntico al de @2 salvo el criterio. Las carreteras asfaltadas siguen cubriendo como en @2."""
    assert STRIP_COVER_UNPAVED_SUBJECTS == frozenset({"via_pecuaria_oficial"})
    vt = _compare(_lines(FULL), a=CAT)
    assert vt.previous is not None
    assert vt.current == _relabelled(vt.previous)
    # Se sigue contando aparte (los dos lados largos: con el par Catastro/IGN, 7,07 m, el
    # camino tampoco cubre el norte por distancia).
    assert vt.unpaved_strip_m == pytest.approx(400.0)

    historical = _compare(_lines(CENTRAL), b=HIST)
    assert historical.previous is not None
    assert historical.current == _relabelled(historical.previous)

    for subject in (VIA, CAT):
        paved = _compare(_lines(FULL), paved=True, a=subject)
        assert paved.previous is not None and paved.current is not None
        assert paved.previous.measurement("longitud_cubierta_por_franja_m") > 0.0
        assert paved.current == _relabelled(paved.previous)


# --- CA6 -----------------------------------------------------------------------------------


def _trail(
    identifier: str, source: SourceKind, shape: Geometry | MultiLineGeometry, paved: bool = False
) -> Trail:
    return Trail(
        identifier=identifier,
        source=source,
        role="via",
        name=None,
        trail_type=None,
        municipality_code=INE,
        geometry=shape,
        provenance=VIA.provenance,
        data_date=None,
        character="sintético",
        counterpart_only=paved,
    )


def _layers(
    road: MultiLineGeometry, *, vias: tuple[Trail, ...] | None = None, cat: bool = False
) -> tuple[list[TrailLayer], list[LayerSummary]]:
    prov = VIA.provenance
    subjects = vias if vias is not None else (_trail("VP-1", "via_pecuaria_oficial", _strip()),)
    layers = [
        TrailLayer("via_pecuaria_oficial", INE, prov, subjects, NAME),
        TrailLayer(
            "ign_red_transporte", INE, prov, (_trail("IGN-1", "ign_red_transporte", road),), NAME
        ),
    ]
    if cat:
        layers.append(
            TrailLayer("catastro_vt", INE, prov, (_trail("VT-1", "catastro_vt", _strip()),), NAME)
        )
    return layers, []


def _vias(report: MunicipalDiscrepancyReport) -> list[DiscrepancyRecord]:
    return [
        r
        for r in report.records
        if r.discrepancy.subject.source.kind == "via_pecuaria_oficial"
        and r.discrepancy.counterpart_source.kind == "ign_red_transporte"
    ]


def _publish(report: MunicipalDiscrepancyReport) -> list[tuple[str, ...]]:
    images, notes = indicio_images(report)
    build = build_discrepancy_layer(
        report,
        indicio_tables(report),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(report),
    )
    assert build.publication is not None
    return [item.previous_ids for item in build.publication.content.items]


def test_ca6_informe_v3_predecesores_y_cadena_de_ids(tmp_path: Path) -> None:
    """CA6. Dado un informe de `discrepancias` generado con @3, entonces se cumple todo esto:
    - cada registro lleva `discrepancia_trazados@3`;
    - `predecesor` apunta al id público base del registro @2 de la misma clave, con las mismas reglas que el ADR 0102 §5;
    - `predecesores_anteriores` lleva el id público base del registro @1 de la misma clave, con las mismas reglas (publicable y sin colisión entre los @1 del municipio), si es distinto de `predecesor`;
    - en la capa publicada, `ids_anteriores` encadena el id del indicio, su predecesor @2 y su predecesor @1, sin repetidos. Si el @2 no era publicable pero el @1 sí, lleva solo el @1. Un id @1 en los `ids_anteriores` de dos indicios hace fallar el municipio (`PREDECESSOR_SHARED`);
    - el bloque agregado `cambio_criterio` compara @2 con @3, sin ids;
    - `camino_sin_asfaltar_en_franja` solo cuenta los sujetos que no son vía pecuaria.

    Un informe @2 no se lee: el error pide regenerar."""
    road = _lines(CENTRAL)
    report = detection.detect_municipal_discrepancies(INE, *_layers(road, cat=True))
    # Desde #1033 el informe es @5: `predecesor` es el @4 y `predecesores_anteriores` los @3, @2 y
    # @1.
    assert report.criterion_id == criterion_label()
    assert all(r.discrepancy.criterion == CURRENT_CRITERION for r in report.records)

    [record] = _vias(report)
    comparison = _compare(road)
    assert comparison.current is not None and comparison.previous is not None
    assert comparison.ancestors[0] is not None
    assert ANCESTOR_CRITERIA[2:] == (dataclasses.replace(CRITERION, version=1),)
    v4 = _raw_compare(road).previous
    assert v4 is not None
    v4_id = detection.indicio_public_base_id(v4)
    v3_id = detection.indicio_public_base_id(comparison.current)
    v2_id = detection.indicio_public_base_id(comparison.previous)
    v1_id = detection.indicio_public_base_id(comparison.ancestors[0])
    assert record.predecessor_public_id == v4_id
    assert record.earlier_public_ids == (v3_id, v2_id, v1_id) and v1_id != v2_id

    # Escribir y leer conserva la cadena; el informe lleva `predecesores_anteriores`.
    path = tmp_path / f"{INE}.geojson"
    path.write_text(report_to_geojson_text(report), encoding="utf-8")
    document = json.loads(path.read_text(encoding="utf-8"))
    by_subject = {
        f["properties"]["trazados"][0]["id"]: f["properties"] for f in document["features"]
    }
    assert by_subject["VP-1"]["predecesor"] == v4_id
    assert by_subject["VP-1"]["predecesores_anteriores"] == [v3_id, v2_id, v1_id]
    assert report_to_geojson_text(read_report(path)) == path.read_text(encoding="utf-8")

    # `cambio_criterio`: @4 → @5, sin ids; el camino de tierra solo se cuenta en Catastro VT.
    change = report.criterion_change
    assert change is not None and change.previous_criterion == previous_criterion_label()
    block = json.dumps(document["properties"]["cambio_criterio"])
    assert (
        v4_id not in block
        and v3_id not in block
        and v2_id not in block
        and v1_id not in block
        and "VP-1" not in block
    )
    assert [(u.source_a, u.count) for u in change.unpaved_inside] == [("catastro_vt", 1)]

    # Capa publicada: (predecesor @4, @3, @2, @1), sin repetidos (desde #1033).
    public = redact_for_publication(report)
    only_via = dataclasses.replace(public, records=tuple(_vias(public)))
    assert _publish(only_via) == [(v4_id, v3_id, v2_id, v1_id)]
    # Si el predecesor no era publicable, solo los anteriores.
    no_v3 = dataclasses.replace(
        only_via,
        records=tuple(dataclasses.replace(r, predecessor_public_id=None) for r in only_via.records),
    )
    assert _publish(no_v3) == [(v3_id, v2_id, v1_id)]
    # Sin repetidos aunque un anterior coincidiera con el predecesor.
    same = dataclasses.replace(
        only_via,
        records=tuple(
            dataclasses.replace(r, earlier_public_ids=(v4_id,)) for r in only_via.records
        ),
    )
    assert _publish(same) == [(v4_id,)]

    # Un id @1 en los ids anteriores de dos indicios hace fallar el municipio.
    twins = detection.detect_municipal_discrepancies(
        INE,
        *_layers(
            _lines(CENTRAL, ((100.0, 1000.0 + INSIDE_Y), (300.0, 1000.0 + INSIDE_Y))),
            vias=(
                _trail("VP-1", "via_pecuaria_oficial", _strip()),
                _trail(
                    "VP-2",
                    "via_pecuaria_oficial",
                    _strip(tuple((x, y + 1000.0) for x, y in CANADA)),
                ),
            ),
        ),
    )
    twin_public = redact_for_publication(twins)
    shared = dataclasses.replace(
        twin_public,
        records=tuple(
            dataclasses.replace(
                r, predecessor_public_id=None, earlier_public_ids=("0123456789abcdef",)
            )
            for r in _vias(twin_public)
        ),
    )
    assert len(shared.records) == 2
    with pytest.raises(StretchNotPublishableError) as caught:
        _publish(shared)
    assert caught.value.args[0] == PREDECESSOR_SHARED

    # Colisión de los @1 entre los del municipio: no se heredan (copia exacta del sujeto).
    collided = detection.detect_municipal_discrepancies(
        INE,
        *_layers(
            road,
            vias=(
                _trail("VP-1", "via_pecuaria_oficial", _strip()),
                _trail("VP-1-COPIA", "via_pecuaria_oficial", _strip()),
            ),
        ),
    )
    assert [(r.predecessor_public_id, r.earlier_public_ids) for r in _vias(collided)] == [
        (None, ()),
        (None, ()),
    ]

    # Un informe @2 no se lee: el error pide regenerar.
    document["properties"]["criterio"] = "discrepancia_trazados@2"
    for feature in document["features"]:
        feature["properties"]["criterio"] = "discrepancia_trazados@2"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(DiscrepancyFileFormatError, match="regenéralo"):
        read_report(path)
    # Ni uno sin `predecesores_anteriores`.
    stale = tmp_path / "sin_clave.geojson"
    document = json.loads(report_to_geojson_text(report))
    for feature in document["features"]:
        del feature["properties"]["predecesores_anteriores"]
    stale.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(DiscrepancyFileFormatError):
        read_report(stale)


# --- CA7 -----------------------------------------------------------------------------------


class _Fixed:
    def __init__(self, report: MunicipalDiscrepancyReport) -> None:
        self._report = report

    def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
        return self._report


def _candidates(report: MunicipalDiscrepancyReport) -> MunicipalCutCandidateReport:
    port = ParcelsPort([parcel(ORDINARY, rect(-100, -100, 500, 2300))])
    provider = CadastralParcelSignalProvider(
        lambda _code: port, Boundaries((-100, -100, 500, 2300)), 900.0
    )
    return DetectCutCandidatesUseCase(_Fixed(report), [provider], Sink()).execute(INE)


def test_ca7_candidatos_y_revisiones(tmp_path: Path) -> None:
    """CA7. Dados un informe @3 sintético y revisiones de candidatos en un `curated/candidatos/` temporal, cuando se ejecutan `candidatos-corte` y `revision-candidatos`, entonces pasa todo esto:
    - en el caso de CA1 desaparece el candidato del lado largo (solo pueden quedar los de las cabeceras); en el de CA2 se acorta a los extremos;
    - `CUT_METHOD` sigue en `candidato_corte@2`;
    - las revisiones de los candidatos cuyo tramo cambia salen como caducadas, y las de los que no cambian siguen vigentes (la huella del candidato no lleva el criterio de discrepancia ni los `discrepancy_ids`);
    - nada se migra ni se borra en `curated/`.

    Decisión del fundador del 2026-12-08 (pregunta 2)."""
    assert (CUT_METHOD.identifier, CUT_METHOD.version) == ("candidato_corte", 2)
    full_strip = _strip()
    central_strip = _strip(tuple((x, y + 1000.0) for x, y in CANADA))
    far_strip = _strip(tuple((x, y + 2000.0) for x, y in CANADA))  # sin camino: no cambia
    roads = {
        "VP-1": _lines(FULL),
        "VP-2": _lines(((100.0, 1000.0 + INSIDE_Y), (300.0, 1000.0 + INSIDE_Y))),
        "VP-3": _lines(((-10.0, 2200.0), (410.0, 2200.0))),
    }
    vias = (
        _trail("VP-1", "via_pecuaria_oficial", full_strip),
        _trail("VP-2", "via_pecuaria_oficial", central_strip),
        _trail("VP-3", "via_pecuaria_oficial", far_strip),
    )
    all_roads = _lines(FULL, roads["VP-2"].lines[0], roads["VP-3"].lines[0])
    report = detection.detect_municipal_discrepancies(INE, *_layers(all_roads, vias=vias))
    # Cada camino queda lejos de las otras vías: el @2 de cada una es el de su comparación.
    v2_shapes = {"VP-1": full_strip, "VP-2": central_strip, "VP-3": far_strip}
    v2_records = []
    for record in report.records:
        subject = record.discrepancy.subject.trail_id
        if record.discrepancy.subject.source.kind != "via_pecuaria_oficial":
            continue
        previous = _compare(roads[subject], subject=v2_shapes[subject]).previous
        assert previous is not None
        v2_records.append(
            dataclasses.replace(
                record,
                discrepancy=dataclasses.replace(
                    previous, subject=record.discrepancy.subject, criterion=CRITERION
                ),
            )
        )
    v2_report = dataclasses.replace(report, records=tuple(v2_records))
    v3_report = dataclasses.replace(report, records=tuple(_vias(report)))

    before = _candidates(v2_report).candidates
    after = _candidates(v3_report).candidates

    def of(candidates: tuple[CutCandidate, ...], subject: str) -> list[CutCandidate]:
        return [c for c in candidates if c.subject.trail_id == subject]

    def xs(candidate: CutCandidate) -> set[float]:
        return {round(x, 1) for line in candidate.stretch.lines for x, _ in line}

    def crosses_middle(candidate: CutCandidate) -> bool:
        """Algún segmento del tramo pasa por el tramo central del lado largo (100 < x < 300)."""
        return any(
            min(a[0], b[0]) < 300.0 and max(a[0], b[0]) > 100.0
            for line in candidate.stretch.lines
            for a, b in zip(line, line[1:], strict=False)
        )

    # Antes, VP-1 y VP-2 tienen candidatos con trozos del lado largo.
    assert any(not xs(c) <= set(HEADER_XS) for c in of(before, "VP-1"))
    assert any(crosses_middle(c) for c in of(before, "VP-2"))
    # CA1: el lado largo desaparece; solo pueden quedar las cabeceras.
    for candidate in of(after, "VP-1"):
        assert xs(candidate) <= set(HEADER_XS)
    # CA2: se acorta a los extremos (nada del lado largo entre 100 y 300).
    assert of(after, "VP-2")
    for candidate in of(after, "VP-2"):
        assert not crosses_middle(candidate)
    # VP-3 (sin camino dentro) no cambia.
    [unchanged_candidate] = of(before, "VP-3")
    assert [c.candidate_id for c in of(after, "VP-3")] == [unchanged_candidate.candidate_id]

    # Revisiones aprobadas de los candidatos @2 en un curated temporal.
    curated = tmp_path / "curated" / "candidatos" / INE
    curated.mkdir(parents=True)
    reviews = [
        CandidateReview(
            candidate_id=c.candidate_id,
            status="approved",
            reviewed_by="revisora-sintetica",
            reviewed_at=datetime(2026, 11, 27, tzinfo=UTC),
            review_note="de prueba",
            candidate_sha256=candidate_fingerprint(c),
        )
        for c in before
    ]
    (curated / "revision.json").write_text(
        json.dumps([r.candidate_id for r in reviews]), encoding="utf-8"
    )
    snapshot = {p: p.read_bytes() for p in curated.rglob("*") if p.is_file()}

    state = reconcile(_candidates(v3_report), reviews)
    not_current = set(state.stale_ids()) | {r.candidate_id for r in state.orphans}
    unchanged = unchanged_candidate.candidate_id
    assert unchanged not in not_current
    assert {c.candidate.candidate_id: c.status for c in state.candidates}[unchanged] == "approved"
    changed = {c.candidate_id for c in before if c.subject.trail_id in {"VP-1", "VP-2"}}
    assert changed and changed <= not_current
    # La huella no lleva el criterio de discrepancia ni los discrepancy_ids.
    renamed = dataclasses.replace(unchanged_candidate, discrepancy_ids=("ffffffffffffffff",))
    assert candidate_fingerprint(renamed) == candidate_fingerprint(unchanged_candidate)
    # Nada se migra ni se borra en curated/.
    assert {p: p.read_bytes() for p in curated.rglob("*") if p.is_file()} == snapshot


# --- CA8 -----------------------------------------------------------------------------------


def test_ca8_la_medicion_de_la_ocupacion_no_cambia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. Dados los mismos insumos, cuando se regeneran `parcelas-franja` y el estrechamiento con el informe @2 y con el @3, entonces sus salidas son byte a byte idénticas: esta historia no toca la medición de la ocupación."""
    from parcel_intel.adapters.shapely_geometry import ShapelyPolygonClipper
    from parcel_intel.adapters.width_signal_files import GeoJsonWidthSignalWriter
    from parcel_intel.application.detect_width_narrowing import DetectWidthNarrowingUseCase
    from parcel_intel.cli import main
    from tests.cut_signal_support import INFRASTRUCTURE_VT
    from tests.width_signal_support import TILE_SIDE_M, Layers, layer_of, piece

    # Ningún módulo de las dos señales (caso de uso, dominio, port y ficheros) nombra el informe
    # de discrepancias: el informe @2 o @3 no puede cambiar su salida.
    src = ROOT / "src" / "parcel_intel"
    for path in (
        src / "application" / "detect_width_narrowing.py",
        src / "application" / "detect_parcel_in_strip.py",
        src / "domain" / "width_signal.py",
        src / "domain" / "parcel_strip.py",
        src / "ports" / "width_signal.py",
        src / "ports" / "parcel_strip.py",
        *sorted((src / "adapters" / "width_signal_files").glob("*.py")),
        *sorted((src / "adapters" / "parcel_strip_files").glob("*.py")),
    ):
        assert "discrepan" not in path.read_text(encoding="utf-8").lower(), path

    # Y la misma salida byte a byte con un informe @2 o @3 en el directorio de discrepancias.
    outputs: list[bytes] = []
    for label in ("discrepancia_trazados@2", "discrepancia_trazados@3"):
        base = tmp_path / label
        (base / "discrepancias" / "interno").mkdir(parents=True)
        (base / "discrepancias" / "interno" / f"{INE}.geojson").write_text(
            json.dumps({"properties": {"criterio": label}}), encoding="utf-8"
        )
        port = ParcelsPort([parcel(INFRASTRUCTURE_VT, rect(0, 0, 1000, 3))])

        def parcels(_code: str, port: ParcelsPort = port) -> ParcelsPort:
            return port

        use_case = DetectWidthNarrowingUseCase(
            Layers(layer_of(piece())),
            parcels,
            ShapelyPolygonClipper(),
            GeoJsonWidthSignalWriter(base / "salida"),
            TILE_SIDE_M,
        )
        monkeypatch.setattr(main, "build_width_narrowing_use_case", lambda *a, u=use_case, **k: u)
        args = main._build_parser().parse_args(["estrechamiento-via-pecuaria", "--municipio", INE])
        assert main._estrechamiento_via_pecuaria(args) == 0
        outputs.append((base / "salida" / f"{INE}.geojson").read_bytes())
    assert outputs[0] == outputs[1]


# --- CA9 -----------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_pasada_real_de_los_7_municipios() -> None:
    """CA9 [integración, local en el portátil del fundador; IDEM, IGN y caché de `data/`]. Se regeneran los 7 municipios del piloto en el orden del ADR 0102 (`discrepancias` → `tramos-indicio` → `imagenes-comparacion-indicios` → `publicar-discrepancias`; `candidatos-corte` → `medir-candidatos` → `revision-candidatos`), **un municipio cada vez, en secuencia y con `nice -n 19`** (el portátil se colgó por carga el 2026-12-08). Entonces la PR recoge, por municipio y solo en agregado:
    - candidatos, metros de candidato, indicios y el bloque `cambio_criterio`, antes y después, en el orden de la tabla de arriba;
    - la medición de `validacion-v1` y, si ya existen, la de los casos de campo de #547. Ningún caso evaluable que antes salía señalado deja de salir;
    - los enlaces: de los ids de indicio publicados hoy en `site/datos/discrepancias/` (que siguen en @1, ver Diseño), cuántos resuelven en la capa nueva (como id actual o en `ids_anteriores`) y cuántos no, porque su indicio desaparece.

    `site/datos/discrepancias/` se regenera. No entra ningún id, coordenada ni geometría de candidato."""
    summary = ROOT / "data" / "derived" / "validacion" / "historia_703_pasada.json"
    if not summary.is_file():
        pytest.skip("la pasada real se hace en local, un municipio cada vez (pendiente-local)")
    data = json.loads(summary.read_text(encoding="utf-8"))
    text = json.dumps(data)
    assert "candidate_id" not in text and "coordinates" not in text
    for row in data["municipios"].values():
        # Ningún caso evaluable que antes salía señalado deja de salir.
        assert row["validacion_despues"]["senalados"] >= row["validacion_antes"]["senalados"]


# --- CA10 ----------------------------------------------------------------------------------


def test_ca10_racha_mixta_y_cubrimiento_v3_contiene_v2() -> None:
    """CA10. Dado un sujeto vía pecuaria con una carretera asfaltada y un camino sin asfaltar, los dos dentro de la franja y alineados, que se tocan en una misma racha de muestras de unos 15 m cada uno (ninguno llega a 25 m por su cuenta), cuando se compara, entonces con @2 no hay cubrimiento por franja y con @3 la racha cubre (≥ 25 m alineados entre los dos). El cubrimiento de @3 contiene siempre el de @2: un test con contrapartes mezcladas lo comprueba muestra a muestra."""

    def run(*trails: tuple[tuple[Point, ...], bool]) -> TrailComparison:
        counterparts = [
            ComparableTrail(TrailRef(f"R{k}", IGN), _lines(line), paved_road=paved)
            for k, (line, paved) in enumerate(trails)
        ]
        return _v3_view(
            compare_trail_versions(ComparableTrail(TrailRef("S", VIA), _strip()), IGN, counterparts)
        )

    mixed = run(
        (((185.0, INSIDE_Y), (200.0, INSIDE_Y)), True),
        (((200.0, INSIDE_Y), (215.0, INSIDE_Y)), False),
    )
    assert mixed.previous is not None and mixed.current is not None
    assert mixed.previous == _ancestor_as_v2(mixed)  # @2 = @1: no hay cubrimiento por franja
    # 30 m de borde sur alineados entre los dos (≥ 25 m), con peso 0,5: 15 m. El borde norte
    # ya lo cubre la distancia.
    assert mixed.current.measurement("longitud_cubierta_por_franja_m") == pytest.approx(15.0)
    assert {ref.trail_id for ref in mixed.current.counterpart_trails} == {"R0", "R1"}

    # @3 contiene a @2 muestra a muestra, con contrapartes mezcladas.
    cases = [
        (
            (((-10.0, INSIDE_Y), (150.0, INSIDE_Y)), True),
            (((150.0, INSIDE_Y), (410.0, INSIDE_Y)), False),
        ),
        ((((-10.0, 20.0), (410.0, 20.0)), True), (((100.0, INSIDE_Y), (300.0, INSIDE_Y)), False)),
        ((((50.0, 60.0), (120.0, 60.0)), True), (((200.0, -20.0), (200.0, 95.0)), False)),
        ((((50.0, 60.0), (70.0, 60.0)), False), (((70.0, 60.0), (90.0, 60.0)), True)),
    ]
    for case in cases:
        comparison = run(*case)
        previous, current = comparison.previous, comparison.current
        assert previous is not None
        if previous.kind != "SOLAPE":
            continue  # con @2 no hay nada cubierto: @3 lo contiene sin más
        assert current is None or current.kind == "SOLAPE"
        # Todo lo no cubierto con @3 ya estaba sin cubrir con @2.
        assert _uncovered(current) <= _uncovered(previous)


def _ancestor_as_v2(comparison: TrailComparison) -> Discrepancy | None:
    [ancestor] = comparison.ancestors  # vista @3 (`_v3_view`): solo @1
    if ancestor is None:
        return None
    return dataclasses.replace(ancestor, criterion=PREVIOUS_CRITERION)


def _uncovered(discrepancy: Discrepancy | None) -> set[tuple[float, float, float, float]]:
    """Piezas no cubiertas como (x0, y0, x1, y1) redondeadas."""
    if discrepancy is None:
        return set()
    zone = discrepancy.zone
    assert isinstance(zone, MultiLineGeometry)
    return {
        (round(a[0], 1), round(a[1], 1), round(b[0], 1), round(b[1], 1))
        for line in zone.lines
        for a, b in zip(line, line[1:], strict=False)
    }
