"""Historia #1033: criterio `discrepancia_trazados@5`, desplazamientos de menos de 50 m sin
indicio y longitud en la confianza (hija A de #1020, ADR 0176). Los docstrings copian el
criterio literal.

Notas, explicadas también en la PR:

- Fixtures sintéticas (#46). Las confianzas `@4` y los ids públicos `@4` de CA1 y CA6 se
  calcularon con el código de `main` (f7385b0c) antes de esta historia sobre los mismos
  escenarios y se copian aquí.
- **CA10** es la medición local, con la caché real y salidas en un directorio temporal: las
  cifras van en la PR, sin ids, coordenadas ni referencias.
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import dataclasses
import itertools
import os
import typing
from pathlib import Path

import pytest

from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateWriter
from parcel_intel.adapters.cut_candidate_files.geojson_reader import OTHER_CRITERION_MESSAGE
from parcel_intel.adapters.cut_candidate_files.geojson_reader import (
    read_report as read_candidates,
)
from parcel_intel.adapters.discrepancy_files.geojson_reader import DiscrepancyFileFormatError
from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    read_report as read_discrepancies,
)
from parcel_intel.adapters.discrepancy_files.geojson_writer import report_to_geojson_text
from parcel_intel.cli.main import criterion_change_line
from parcel_intel.domain.convergence import ConvergenceStretch, appears
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    SourceRef,
    TrailComparison,
    TrailRef,
    compare_trail,
    compare_trail_versions,
    significant_displacement,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CRITERION,
    DISPLACEMENT_MIN_LENGTH_M,
    MIN_SIGNIFICANT_LENGTH_M,
    PREVIOUS_CRITERION,
    CriterionRef,
    SourceKind,
)
from parcel_intel.domain.discrepancy_detection import (
    criterion_label,
    detect_municipal_discrepancies,
    indicio_public_base_id,
    previous_criterion_label,
)
from parcel_intel.domain.discrepancy_policy import kinds_kept
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, TrailShape
from parcel_intel.ports.errors import CutCandidateFileError
from tests.trail_factories import (
    MUNICIPALITY,
    line_shape,
    make_layer,
    make_provenance,
    make_trail,
    strip_shape,
)

pytestmark = pytest.mark.acceptance

V5 = CriterionRef("discrepancia_trazados", 5)
V4 = CriterionRef("discrepancia_trazados", 4)


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(kind=kind, provenance=make_provenance(kind), data_date=None)


VIA = _source("via_pecuaria_oficial")
IGN = _source("ign_red_transporte")
CATASTRO = _source("catastro_vt")


def _strip() -> ComparableTrail:
    """Franja de vía pecuaria de 400 × 30 m (el borde norte en y = 30)."""
    return ComparableTrail(TrailRef("VP-1", VIA), strip_shape(0.0, 0.0, 400.0, 30.0))


def _ign_line(ident: str, *points: tuple[float, float]) -> ComparableTrail:
    return ComparableTrail(TrailRef(ident, IGN), line_shape(*points))


def _vs_strip(subject: ComparableTrail, *, displacement_floor: bool = True) -> TrailComparison:
    return compare_trail_versions(subject, VIA, [_strip()], displacement_floor=displacement_floor)


# --- CA1 -----------------------------------------------------------------------------------

# Confianza `@4` del sujeto de 34 m de CA1 con el código de `main` antes de esta historia.
CA1_V4_CONFIDENCE = 0.691


def test_ca1_sujeto_corto_perpendicular_sin_indicio() -> None:
    """CA1. Dado un sujeto línea de 34 m que sale casi en perpendicular del borde de una franja de vía pecuaria (ninguna muestra en tolerancia, mediana dentro del radio), cuando se compara con `compare_trail_versions`, entonces `current` es `None` y `previous` es un DESPLAZAMIENTO `discrepancia_trazados@4` con la misma confianza que da hoy `@4`."""
    short = _ign_line("IGN-CORTO", (200.0, 42.0), (202.0, 76.0))
    result = _vs_strip(short)
    assert result.current is None
    previous = result.previous
    assert previous is not None
    assert previous.kind == "DESPLAZAMIENTO"
    assert previous.criterion == V4 == PREVIOUS_CRITERION
    assert previous.confidence == CA1_V4_CONFIDENCE
    assert previous.measurement("longitud_sujeto_m") == pytest.approx(34.059)
    tolerance = previous.measurement("tolerancia_par_m")
    assert previous.measurement("desplazamiento_min_m") > tolerance  # ninguna en tolerancia
    assert previous.measurement("desplazamiento_mediano_m") <= previous.measurement(
        "radio_busqueda_m"
    )
    assert result.unpaved_strip_m == 0.0
    assert compare_trail(short, VIA, [_strip()]) is None


# --- CA2 -----------------------------------------------------------------------------------


def _displacement(length: float) -> Discrepancy:
    result = _vs_strip(_ign_line("IGN-L", (0.0, 52.0), (length, 52.0)))
    assert result.previous is not None and result.previous.kind == "DESPLAZAMIENTO"
    return result.previous


def test_ca2_umbral_inclusivo_de_50_m() -> None:
    """CA2. Umbral inclusivo: con `longitud_sujeto_m` = 50,0 el DESPLAZAMIENTO se conserva; con 49,99 no. La comparación usa la `longitud_sujeto_m` de la evidencia (redondeada a 3 decimales)."""
    assert DISPLACEMENT_MIN_LENGTH_M == 50.0
    at_floor = _displacement(50.0)
    assert at_floor.measurement("longitud_sujeto_m") == 50.0
    kept = significant_displacement(at_floor)
    assert kept is not None and kept.criterion == CRITERION
    below = _displacement(49.99)
    assert below.measurement("longitud_sujeto_m") == 49.99
    assert significant_displacement(below) is None
    assert _vs_strip(_ign_line("IGN-L", (0.0, 52.0), (49.99, 52.0))).current is None
    # La evidencia manda, no la geometría: 49,9996 m se redondea a 50,0 y se conserva.
    rounded = _displacement(49.9996)
    assert rounded.measurement("longitud_sujeto_m") == 50.0
    assert significant_displacement(rounded) is not None


# --- CA3 -----------------------------------------------------------------------------------


def test_ca3_longitud_en_la_confianza() -> None:
    """CA3. Dado un DESPLAZAMIENTO de 61 m, su confianza `@5` es `round(confianza@4 × 0,61, 3)`; dado uno de 120 m, es igual a la `@4`. La evidencia es la misma que en `@4` (mismas medidas, mismo orden)."""
    assert MIN_SIGNIFICANT_LENGTH_M == 100.0
    for length, factor in ((61.0, 0.61), (120.0, 1.0)):
        result = _vs_strip(_ign_line("IGN-L", (0.0, 52.0), (length, 52.0)))
        current, previous = result.current, result.previous
        assert current is not None and previous is not None
        assert current.kind == previous.kind == "DESPLAZAMIENTO"
        assert current.confidence == round(previous.confidence * factor, 3)
        assert current.evidence == previous.evidence
        assert dataclasses.replace(current, criterion=V4, confidence=previous.confidence) == (
            previous
        )
    assert _vs_strip(_ign_line("IGN-L", (0.0, 52.0), (61.0, 52.0))).current.confidence == 0.408  # type: ignore[union-attr]


# --- CA4 -----------------------------------------------------------------------------------


def _ca4_cases() -> list[tuple[str, TrailComparison]]:
    """Casos de los tests existentes de `compare_trail_versions` que no son DESPLAZAMIENTO:
    línea con SOLAPE, ausencia, sin discrepancia, franja (#542, #703), cobertura por franja y
    cobertura de un tercero (#845)."""
    ign = IGN
    line = MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830)
    half = [_ign_line("IGN-H", (0.0, 0.0), (50.0, 0.0))]
    canada = strip_shape(0.0, 0.0, 400.0, 75.0)
    dirt = [_ign_line("IGN-T", (-10.0, 51.5), (410.0, 51.5))]
    paved = [dataclasses.replace(_ign_line("IGN-A", (-10.0, 51.5), (410.0, 51.5)), paved_road=True)]
    narrow = strip_shape(0.0, 0.0, 120.0, 19.0)
    catastro_half = [
        ComparableTrail(TrailRef("9001", CATASTRO), line_shape((0.0, 9.5), (60.0, 9.5)))
    ]
    road = [dataclasses.replace(_ign_line("IGN-R", (60.0, 9.5), (90.0, 9.5)), paved_road=True)]

    def via(shape: TrailShape) -> ComparableTrail:
        return ComparableTrail(TrailRef("VP-1", VIA), shape)

    return [
        ("linea_solape", compare_trail_versions(via(line), ign, half)),
        ("linea_ausente", compare_trail_versions(via(line), ign, [])),
        (
            "linea_sin_discrepancia",
            compare_trail_versions(via(line), ign, [_ign_line("I", (0.0, 0.0), (100.0, 0.0))]),
        ),
        ("franja_ausente", compare_trail_versions(via(canada), ign, [])),
        ("franja_cubierta_sin_asfaltar", compare_trail_versions(via(canada), ign, dirt)),
        ("franja_cubierta_asfaltada", compare_trail_versions(via(canada), ign, paved)),
        ("franja_catastro", compare_trail_versions(via(narrow), CATASTRO, catastro_half)),
        (
            "franja_cobertura_tercero",
            compare_trail_versions(via(narrow), CATASTRO, catastro_half, cover_trails=road),
        ),
    ]


def test_ca4_lo_que_no_es_desplazamiento_es_el_v4_con_otra_etiqueta() -> None:
    """CA4. Para todo resultado que no es DESPLAZAMIENTO (SOLAPE, AUSENTE_EN_FUENTE, `None`), `current` es `previous` con `criterion` = `@5` y nada más distinto (zona, contrapartes, cobertura, confianza y evidencia iguales). Se prueba sobre los casos de los tests existentes de `compare_trail_versions`, incluidos los de franja, cobertura por franja y cobertura de un tercero."""
    kinds: set[str] = set()
    for name, result in _ca4_cases():
        previous = result.previous
        if previous is None:
            assert result.current is None, name
            kinds.add("None")
            continue
        assert previous.kind != "DESPLAZAMIENTO", name
        assert previous.criterion == V4, name
        assert result.current == dataclasses.replace(previous, criterion=V5), name
        kinds.add(previous.kind)
        assert result.newly_covered_bbox is None, name
    assert kinds == {"None", "SOLAPE", "AUSENTE_EN_FUENTE"}
    # La cobertura de un tercero se calcula como hasta ahora (está en el @4 y pasa igual al @5).
    cases = dict(_ca4_cases())
    covered = cases["franja_cobertura_tercero"]
    assert covered.current is not None and covered.current.cover_trails
    assert covered.previous is not None and covered.previous.cover_trails


def test_ca4_cobertura_de_la_red_ign_no_se_cuenta_en_el_cambio_v4_v5() -> None:
    """CA4 (revisión de la PR #1050). La carretera del IGN ya cubre en el @4 y el @5 no cambia la cobertura: `road_covered_m` es 0 y `road_from_kind` None en el @5, así que `cambio_criterio` @4 → @5 no lleva `cubierto_por_red_ign` ni sus ids, aunque el @4 sí los midiera frente al @3."""
    from parcel_intel.domain import discrepancy as discrepancy_module

    narrow = ComparableTrail(TrailRef("VP-1", VIA), strip_shape(0.0, 0.0, 120.0, 10.0))
    far = [ComparableTrail(TrailRef("9009", CATASTRO), line_shape((0.0, 400.0), (120.0, 400.0)))]
    road = [dataclasses.replace(_ign_line("IGN-R", (0.0, 5.0), (120.0, 5.0)), paved_road=True)]
    v4 = discrepancy_module._compare_v4(narrow, CATASTRO, far, road)
    assert v4.current is None and v4.road_covered_m > 0.0  # el @4 la mide frente al @3
    v5 = compare_trail_versions(narrow, CATASTRO, far, cover_trails=road)
    assert v5.current is None and v5.previous is None
    assert (v5.road_covered_m, v5.road_from_kind) == (0.0, None)

    via = make_trail("VP-1", "via_pecuaria_oficial", strip_shape(0.0, 0.0, 120.0, 10.0))
    paved = make_trail("IGN-R", "ign_red_transporte", line_shape((0.0, 5.0), (120.0, 5.0)))
    paved = dataclasses.replace(paved, counterpart_only=True)
    change = detect_municipal_discrepancies(
        MUNICIPALITY,
        [
            make_layer("via_pecuaria_oficial", [via]),
            make_layer("catastro_vt", []),
            make_layer("ign_red_transporte", [paved]),
        ],
        [],
    ).criterion_change
    assert change is not None
    assert change.road_covered == () and change.road_covered_previous_ids == ()


# --- CA5 -----------------------------------------------------------------------------------


def test_ca5_convergencia_sin_la_regla() -> None:
    """CA5. Convergencia: un tramo de 30 m desplazado fuera de tolerancia sigue dando «No» en `appears` (`compare_trail(..., displacement_floor=False)`); las tablas de convergencia de los fixtures solo cambian la etiqueta del criterio."""
    stretch = ConvergenceStretch(
        "0123456789abcdef", MUNICIPALITY, IGN, line_shape((0.0, 52.0), (30.0, 52.0))
    )
    subject = ComparableTrail(TrailRef(stretch.stretch_id, IGN), stretch.shape)
    shown = compare_trail(subject, VIA, [_strip()], displacement_floor=False)
    assert shown is not None and shown.kind == "DESPLAZAMIENTO" and shown.criterion == CRITERION
    assert compare_trail(subject, VIA, [_strip()]) is None  # con la regla no sería indicio
    assert appears(stretch, VIA, [_strip()]) is False
    # Sin la regla, el @5 de un DESPLAZAMIENTO corto o largo es el @4 con otra etiqueta.
    for length in (30.0, 61.0):
        result = _vs_strip(
            _ign_line("IGN-L", (0.0, 52.0), (length, 52.0)), displacement_floor=False
        )
        assert result.previous is not None
        assert result.current == dataclasses.replace(result.previous, criterion=V5)


# --- CA6 -----------------------------------------------------------------------------------

# Ids públicos `@4` del escenario `_report` con el código de `main` (f7385b0c) antes de esta
# historia, y sus predecesores `@3`, `@2` y `@1` de entonces.
V4_IDS = {
    "VP-PUNTA": ("d5bd108453925c59", ("dbd7cf6261930f26", "e806fa9f36f3557f", "80f1d761abe606d4")),
    "IGN-LARGO": ("0498503920309fc2", ("90826d4190af5436", "05100bdacbfca3d0", "8c39603cb257b4a0")),
    "IGN-61": ("5e43d0bff32bd1b6", ("4fba8a2834cc2940", "09c31697aa034005", "dea22f1427b57837")),
}
V4_SHORT_ID = "5e5388114672d557"  # el DESPLAZAMIENTO de 34 m, que desaparece con @5


def _report() -> MunicipalDiscrepancyReport:
    ring = ((0.0, 0.0), (400.0, 0.0), (460.0, 15.0), (400.0, 30.0), (0.0, 30.0))
    via = make_trail("VP-PUNTA", "via_pecuaria_oficial", Geometry(rings=(ring,), srid=25830))
    roads = [
        make_trail("IGN-1", "ign_red_transporte", line_shape((0.0, 15.0), (200.0, 15.0))),
        make_trail("IGN-LARGO", "ign_red_transporte", line_shape((0.0, 52.0), (120.0, 52.0))),
        make_trail("IGN-61", "ign_red_transporte", line_shape((250.0, 52.0), (311.0, 52.0))),
        make_trail("IGN-CORTO", "ign_red_transporte", line_shape((200.0, 42.0), (202.0, 76.0))),
    ]
    return detect_municipal_discrepancies(
        MUNICIPALITY,
        [make_layer("via_pecuaria_oficial", [via]), make_layer("ign_red_transporte", roads)],
        [],
    )


def test_ca6_versiones_y_cadena_de_predecesores() -> None:
    """CA6. Versiones y cadena: `CRITERION` = `@5`, `PREVIOUS_CRITERION` = `@4`, `ANCESTOR_CRITERIA` = `(@3, @2, @1)`. `@4` se calcula exactamente como hoy (pseudo-eje con holgura) y `@3`, `@2` y `@1` con `legacy_trail_samples`. En el informe, `predecesor` es el id público base `@4` (el publicado hoy) y `predecesores_anteriores` los de `@3`, `@2` y `@1` sin repetir ni repetir el predecesor. Un test con un fixture `@4` real del piloto (o uno sintético calculado con el código de `main`) fija que el `predecesor` coincide byte a byte con el id `@4` publicado."""
    assert CRITERION == V5
    assert PREVIOUS_CRITERION == V4
    assert ANCESTOR_CRITERIA == tuple(
        CriterionRef("discrepancia_trazados", version) for version in (3, 2, 1)
    )
    report = _report()
    assert report.criterion_id == "discrepancia_trazados@5"
    by_subject = {record.discrepancy.subject.trail_id: record for record in report.records}
    assert set(by_subject) == set(V4_IDS)  # el de 34 m ya no es indicio
    for subject, (v4_id, earlier) in V4_IDS.items():
        record = by_subject[subject]
        assert record.discrepancy.criterion == CRITERION
        assert record.predecessor_public_id == v4_id
        assert record.earlier_public_ids == earlier
        assert indicio_public_base_id(record.discrepancy) != v4_id
        assert v4_id not in record.earlier_public_ids
        assert len(set(record.earlier_public_ids)) == len(record.earlier_public_ids)
    assert all(V4_SHORT_ID != r.predecessor_public_id for r in report.records)


# --- CA7 -----------------------------------------------------------------------------------


def test_ca7_cambio_de_criterio_de_v4_a_v5() -> None:
    """CA7. `cambio_criterio` y la línea del resumen comparan `@4` con `@5` (`cambio de criterio discrepancia_trazados@4 → discrepancia_trazados@5: …`): las filas de SOLAPE y AUSENTE_EN_FUENTE salen todas «sin cambios»; las de DESPLAZAMIENTO cuentan los que desaparecen (con sus metros) y los que cambian de confianza."""
    change = _report().criterion_change
    assert change is not None
    assert change.previous_criterion == previous_criterion_label() == "discrepancia_trazados@4"
    rows = {(row.source_a, row.source_b, row.previous_kind): row for row in change.rows}
    solape = rows[("via_pecuaria_oficial", "ign_red_transporte", "SOLAPE")]
    assert solape.previous_count == solape.unchanged == 1
    displacement = rows[("ign_red_transporte", "via_pecuaria_oficial", "DESPLAZAMIENTO")]
    assert displacement.previous_count == 3
    assert (displacement.unchanged, displacement.confidence_changed) == (1, 1)
    assert (displacement.disappeared, displacement.disappeared_m) == (1, 34.059)
    assert displacement.kind_changed == displacement.zone_changed == 0
    assert displacement.other_changed == 0 and displacement.lost_m == 0.0
    for row in change.rows:
        if row.previous_kind != "DESPLAZAMIENTO":
            assert row.unchanged == row.previous_count
    assert change.appeared == ()
    line = criterion_change_line(change)
    assert line.startswith(
        "cambio de criterio discrepancia_trazados@4 → discrepancia_trazados@5: "
        "2 sin cambios, 1 cambian, 1 desaparecen (34 m), 0 aparecen (0 m)"
    )
    # Una ausencia de la vía pecuaria también sale «sin cambios».
    lonely = detect_municipal_discrepancies(
        MUNICIPALITY,
        [
            make_layer(
                "via_pecuaria_oficial",
                [make_trail("VP-1", "via_pecuaria_oficial", strip_shape(0.0, 0.0, 400.0, 30.0))],
            ),
            make_layer("ign_red_transporte", []),
        ],
        [],
    ).criterion_change
    assert lonely is not None
    [absent] = lonely.rows
    assert absent.previous_kind == "AUSENTE_EN_FUENTE"
    assert absent.unchanged == absent.previous_count == 1


# --- CA8 -----------------------------------------------------------------------------------


def _candidates(criterion_id: str) -> MunicipalCutCandidateReport:
    return MunicipalCutCandidateReport(
        municipality_code=MUNICIPALITY,
        method=CUT_METHOD,
        discrepancy_criterion_id=criterion_id,
        base_record_ids=(),
        signals=(),
        candidates=(),
    )


def test_ca8_lectores_rechazan_el_v4(tmp_path: Path) -> None:
    """CA8. El lector de discrepancias rechaza un informe `@4` con el mensaje de regenerar (cita la historia y el ADR nuevos); el lector de candidatos rechaza un fichero con `criterio_discrepancias` `@4` salvo con `accept_other_criterion` (lado anterior de `trasladar-revisiones`)."""
    text = report_to_geojson_text(_report())
    good = tmp_path / "v5.geojson"
    good.write_text(text, encoding="utf-8")
    assert read_discrepancies(good).criterion_id == "discrepancia_trazados@5"
    old = tmp_path / f"{MUNICIPALITY}.geojson"
    old.write_text(text.replace("discrepancia_trazados@5", "discrepancia_trazados@4"), "utf-8")
    with pytest.raises(DiscrepancyFileFormatError) as error:
        read_discrepancies(old)
    message = str(error.value)
    assert "criterio distinto de discrepancia_trazados@5" in message
    assert "#1033" in message and "0176" in message and "regenéralo" in message

    GeoJsonCutCandidateWriter(tmp_path / "v4").write(_candidates("discrepancia_trazados@4"))
    path = tmp_path / "v4" / f"{MUNICIPALITY}.geojson"
    with pytest.raises(CutCandidateFileError) as candidate_error:
        read_candidates(path)
    assert candidate_error.value.detail == OTHER_CRITERION_MESSAGE
    previous = read_candidates(path, accept_other_criterion=True)
    assert previous.discrepancy_criterion_id == "discrepancia_trazados@4"
    GeoJsonCutCandidateWriter(tmp_path / "v5").write(_candidates(criterion_label()))
    assert read_candidates(tmp_path / "v5" / f"{MUNICIPALITY}.geojson").candidates == ()


# --- CA9 -----------------------------------------------------------------------------------


def test_ca9_ningun_desplazamiento_conservado_tiene_sujeto_via_pecuaria() -> None:
    """CA9. Invariante «sin eje»: para todo par `(a, b)` de `SourceKind`, si `DESPLAZAMIENTO` está en `kinds_kept(a, b)` entonces `a != "via_pecuaria_oficial"`."""
    kinds: tuple[SourceKind, ...] = typing.get_args(SourceKind)
    assert "via_pecuaria_oficial" in kinds and len(kinds) >= 8
    for a, b in itertools.product(kinds, repeat=2):
        for anejo in (False, True):
            if "DESPLAZAMIENTO" in kinds_kept(a, b, subject_is_anejo=anejo):
                assert a != "via_pecuaria_oficial", (a, b, anejo)


# --- CA10 ----------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_medicion_local_en_la_pr() -> None:
    """CA10. [medición local, en la PR] Con la caché real, en solo lectura y con salidas en un directorio temporal (`discrepancias` del piloto y `discrepancias --tanda lote-1`), la PR anota por municipio y por fuente sujeto: DESPLAZAMIENTO `@4`, los que desaparecen y los que cambian de etiqueta de confianza, y confirma que ningún SOLAPE ni AUSENTE_EN_FUENTE cambia. Esperado: los 2 del piloto y 7 de los 8 del lote 1 desaparecen; el de 61 m sigue «baja». Sin ids, coordenadas ni referencias."""
    directory = Path(os.environ.get("PASO_COMUN_1033_SALIDA", "")) / "interno"
    if not os.environ.get("PASO_COMUN_1033_SALIDA") or not directory.is_dir():
        pytest.skip("sin salida local de `discrepancias --salida <tmp>` (PASO_COMUN_1033_SALIDA)")
    measured = 0
    for path in sorted(directory.glob("*.geojson")):
        change = read_discrepancies(path).criterion_change
        assert change is not None
        assert change.previous_criterion == "discrepancia_trazados@4"
        assert change.appeared == ()
        for row in change.rows:
            if row.previous_kind != "DESPLAZAMIENTO":
                assert row.unchanged == row.previous_count, (path.name, row)
        measured += 1
    assert measured > 0
