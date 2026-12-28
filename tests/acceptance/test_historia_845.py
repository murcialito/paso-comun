"""Historia #845: una carretera asfaltada del IGN cubre el tramo frente a Catastro (ADR 0151).
Los docstrings copian el criterio literal.

Ajuste del diseño, explicado también en la PR y en el ADR 0151: **la cobertura se pliega en
`discrepancia_trazados@5`** en lugar de subir a `@5`. Ni `@4` (#846) ni `prioridad_red@2` se
llegaron a publicar y todo entra en la misma regeneración única, así que donde los criterios
dicen «`@5`» se lee «`@4` con la cobertura», donde dicen «`@4`» se lee «`@4` sin la cobertura» (el
de `main` antes de esta historia) y donde dicen «`@3`» sigue siendo el publicado:

- **CA4**: el registro con la cobertura descartada es idéntico al de sin cobertura.
- **CA5**: el `predecesor` es el id `@3` publicado (calculado con el código de `main`, copiado
  aquí) y `predecesores_anteriores` los `@2` y `@1`.
- **CA6**: el criterio no sube, así que lo que se rechaza es un informe `@3` (y los anteriores),
  como ya hacía #846.
- **CA7** es la pasada local: el test `fuera_de_ci` mide el directorio de `PASO_COMUN_845_ANTES`
  (informe sin la carretera) frente al de `PASO_COMUN_845_DESPUES` y se salta si no existen.
- **CA11**: `tramo_no_significativo` (#843) gana sobre `cubierto_por_red_ign` (se comprueba
  antes en `match_elements`).
"""

# ruff: noqa: E501
# Los docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

import dataclasses
import functools
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    DiscrepancyFileFormatError,
)
from parcel_intel.adapters.discrepancy_files.geojson_reader import (
    read_report as read_discrepancies,
)
from parcel_intel.adapters.discrepancy_files.geojson_writer import report_to_geojson_text
from parcel_intel.domain import convergence
from parcel_intel.domain import discrepancy as discrepancy_module
from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    NonMetricCrsError,
    SourceRef,
    TrailComparison,
    TrailRef,
    compare_trail,
    compare_trail_versions,
)
from parcel_intel.domain.discrepancy_criterion import (
    CRITERION,
    STRIP_SECTION_MAX_M,
    pair_tolerance_m,
    third_party_cover_margin_m,
)
from parcel_intel.domain.discrepancy_detection import (
    criterion_label,
    detect_municipal_discrepancies,
    record_id,
)
from parcel_intel.domain.discrepancy_policy import redact_for_publication
from parcel_intel.domain.discrepancy_report import (
    CriterionChange,
    MunicipalDiscrepancyReport,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.review_transfer import TransferElement, match_elements
from parcel_intel.domain.trail import SourceKind, Trail
from tests.trail_factories import (
    MUNICIPALITY,
    line_shape,
    make_layer,
    make_provenance,
    make_trail,
    strip_shape,
)

pytestmark = pytest.mark.acceptance

WIDTH = 19.0
LENGTH = 120.0
AXIS_Y = WIDTH / 2
# Ids públicos del escenario parcial (CA5) calculados con el código de `main` antes de esta
# historia: el `@3` (predecesor publicado) y los `@2` y `@1`.
# Ids @4 de `_partial_report` (con la carretera) y de `_detect(None)` (sin ella), calculados con el
# código de `main` (f7385b0c) antes de #1033 (ADR 0176): son los predecesores del @5.
OLD_V4_ID = "fb46f2ff810b1623"
OLD_V4_ID_SIN_CARRETERA = "c8f9ae255410024e"
OLD_V3_ID = "5a170276f8f61f80"
OLD_V2_ID = "fd10b4bf827587c6"
OLD_V1_ID = "506ec6af8ea83423"


def _source(kind: SourceKind) -> SourceRef:
    return SourceRef(kind=kind, provenance=make_provenance(kind, "capa"), data_date=None)


VIA = _source("via_pecuaria_oficial")
CATASTRO = _source("catastro_vt")
IGN = _source("ign_red_transporte")


def _strip() -> Geometry:
    return strip_shape(0.0, 0.0, LENGTH, WIDTH)


def _subject(shape: Geometry | MultiLineGeometry | None = None) -> ComparableTrail:
    return ComparableTrail(TrailRef("VP-1", VIA), shape if shape is not None else _strip())


def _catastro_first_half() -> list[ComparableTrail]:
    return [ComparableTrail(TrailRef("9001", CATASTRO), line_shape((0.0, AXIS_Y), (60.0, AXIS_Y)))]


def _road(
    *points: tuple[float, float], paved: bool = True, ident: str = "IGN-R"
) -> ComparableTrail:
    return ComparableTrail(TrailRef(ident, IGN), line_shape(*points), paved_road=paved)


def _compare(cover: Sequence[ComparableTrail] = ()) -> TrailComparison:
    return compare_trail_versions(_subject(), CATASTRO, _catastro_first_half(), cover_trails=cover)


def _compare_v4(cover: Sequence[ComparableTrail] = ()) -> TrailComparison:
    """El cálculo @4, donde entra la carretera (#845). Desde #1033 (ADR 0176) el @5 no cambia la
    cobertura y deja `road_covered_m` a 0: los metros de la carretera se miran aquí."""
    return discrepancy_module._compare_v4(_subject(), CATASTRO, _catastro_first_half(), cover)


def _second_half_uncovered(discrepancy: Discrepancy | None) -> bool:
    if discrepancy is None or discrepancy.kind != "SOLAPE":
        return False
    zone = discrepancy.zone
    assert isinstance(zone, MultiLineGeometry)
    return any(x > LENGTH / 2 + 15.0 for line in zone.lines for x, _ in line)


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_carretera_dentro_cubre_la_segunda_mitad() -> None:
    """CA1. Dada una franja sintética de vía pecuaria de 19 m × 120 m, una contraparte Catastro que cubre solo la primera mitad y una carretera asfaltada del IGN que recorre la segunda por dentro, cuando se compara el par IDEM ↔ Catastro pasando la carretera como cobertura, entonces ninguna zona `SOLAPE` queda en la segunda mitad. Lo único que puede quedar sin cubrir es la cabecera lejana, cuya sección no existe porque es más larga que `STRIP_SECTION_MAX_M`. Su peso es de unos 9,5 m, por debajo de la tolerancia del par (unos 11,2 m), así que el resultado esperado es «sin indicio» (lección de #542: se ha dibujado el caso). Sin la carretera sale como hoy."""
    without = _compare()
    assert without.current is not None and without.current.kind == "SOLAPE"
    assert _second_half_uncovered(without.current)
    assert without.road_covered_m == 0.0

    with_road = _compare([_road((60.0, AXIS_Y), (LENGTH, AXIS_Y))])
    assert with_road.current is None  # sin indicio
    assert not _second_half_uncovered(with_road.current)
    # Lo que queda sin cubrir (la cabecera lejana, 0,5 × 19 m) pesa menos que la tolerancia.
    assert 0.5 * WIDTH < pair_tolerance_m("via_pecuaria_oficial", "catastro_vt")
    assert STRIP_SECTION_MAX_M == 150.0
    assert with_road.road_covered_m == 0.0  # #1033: el @5 no cubre nada que no cubra el @4
    road_v4 = _compare_v4([_road((60.0, AXIS_Y), (LENGTH, AXIS_Y))])
    assert road_v4.road_covered_m > 0.0
    assert road_v4.road_from_kind == "SOLAPE"
    # Los anteriores a @4 no cambian: la carretera solo entra desde @4 (desde #1033, el @4 es
    # `previous` y la ve; el @3 es `ancestors[0]`).
    assert with_road.previous is None
    assert with_road.ancestors == without.ancestors


# --- CA2 -----------------------------------------------------------------------------------


def test_ca2_carretera_en_diagonal_cubre_y_a_20_m_no() -> None:
    """CA2. Dada la carretera en diagonal (de 12 m del eje al principio de la segunda mitad a 1 m al final, en la franja de 19 m; unos 10° de ángulo con el borde), cuando se compara, entonces el tramo queda cubierto entero, que es el caso del fundador: a 12 m del eje la carretera está 2,5 m fuera del borde, dentro del margen de 5 m. Con la carretera paralela a 20 m del eje (10,5 m fuera del borde) no se cubre nada."""
    assert third_party_cover_margin_m() == 5.0
    diagonal = _compare([_road((60.0, AXIS_Y + 12.0), (LENGTH, AXIS_Y + 1.0))])
    assert diagonal.current is None
    assert _compare_v4([_road((60.0, AXIS_Y + 12.0), (LENGTH, AXIS_Y + 1.0))]).road_covered_m > 0.0

    far = _compare([_road((60.0, AXIS_Y + 20.0), (LENGTH, AXIS_Y + 20.0))])
    assert far == _compare()
    assert far.road_covered_m == 0.0


# --- CA3 -----------------------------------------------------------------------------------


def _via_trail(shape: Geometry | None = None) -> Trail:
    return make_trail("VP-1", "via_pecuaria_oficial", shape if shape is not None else _strip())


def _detect(
    ign: Sequence[Trail] | None,
    catastro: Sequence[Trail] | None = None,
    via: Geometry | None = None,
) -> MunicipalDiscrepancyReport:
    layers = [make_layer("via_pecuaria_oficial", [_via_trail(via)])]
    layers.append(
        make_layer(
            "catastro_vt",
            list(catastro)
            if catastro is not None
            else [make_trail("9001", "catastro_vt", line_shape((0.0, AXIS_Y), (60.0, AXIS_Y)))],
        )
    )
    if ign is not None:
        layers.append(make_layer("ign_red_transporte", list(ign)))
    return detect_municipal_discrepancies(MUNICIPALITY, layers, [])


def _ign(points: Sequence[tuple[float, float]], paved: bool = True, ident: str = "IGN-R") -> Trail:
    trail = make_trail(ident, "ign_red_transporte", line_shape(*points))
    return dataclasses.replace(trail, counterpart_only=paved)


def _vs_catastro(report: MunicipalDiscrepancyReport) -> list[Any]:
    return [
        r
        for r in report.records
        if r.discrepancy.subject.source.kind == "via_pecuaria_oficial"
        and r.discrepancy.counterpart_source.kind == "catastro_vt"
    ]


def test_ca3_camino_sin_asfaltar_no_cubre() -> None:
    """CA3. Dado un camino del IGN sin asfaltar (`counterpart_only` falso) dentro de la franja, cuando se compara el par IDEM ↔ Catastro, entonces no cubre. Si se le pasa a `compare_trail_versions` como cobertura, lanza `ValueError`."""
    dirt = [_ign([(60.0, AXIS_Y), (LENGTH, AXIS_Y)], paved=False)]
    with_dirt = _vs_catastro(_detect(dirt))
    without_ign = _vs_catastro(_detect(None))
    assert [r.discrepancy for r in with_dirt] == [r.discrepancy for r in without_ign]
    assert with_dirt and with_dirt[0].discrepancy.kind == "SOLAPE"
    assert with_dirt[0].cover_trails == ()

    with pytest.raises(ValueError):
        _compare([_road((60.0, AXIS_Y), (LENGTH, AXIS_Y), paved=False)])


# --- CA4 -----------------------------------------------------------------------------------


def test_ca4_fuera_del_par_o_sin_capa_ign_no_cambia_nada() -> None:
    """CA4. Dado un sujeto línea (no franja), una contraparte que no sea Catastro `VT` o un sujeto que no sea vía pecuaria, cuando se compara, entonces el registro `@5` es el `@4` salvo el criterio: mismas zonas, tipos, confianza y evidencia, y `trazados_cobertura` vacío. Lo mismo sin capa IGN en el municipio."""
    road = [_road((60.0, AXIS_Y), (LENGTH, AXIS_Y))]
    line_subject = _subject(line_shape((0.0, AXIS_Y), (LENGTH, AXIS_Y)))
    cases: list[tuple[ComparableTrail, SourceRef, list[ComparableTrail]]] = [
        (line_subject, CATASTRO, _catastro_first_half()),
        (_subject(), _source("planimetria_historica"), []),
        (
            ComparableTrail(TrailRef("9002", CATASTRO), _strip()),
            _source("planimetria_historica"),
            [],
        ),
    ]
    for subject, source, counterparts in cases:
        counterparts = [
            dataclasses.replace(c, ref=dataclasses.replace(c.ref, source=source))
            for c in counterparts
        ]
        plain = compare_trail_versions(subject, source, counterparts)
        covered = compare_trail_versions(subject, source, counterparts, cover_trails=road)
        assert covered == plain
        if covered.current is not None:
            assert covered.current.cover_trails == ()

    # Sin capa IGN en el municipio: el registro es el de sin cobertura y su id no lleva
    # `cobertura_ids`.
    [record] = _vs_catastro(_detect(None))
    expected = _compare().current
    assert expected is not None
    assert record.cover_trails == ()
    assert record.discrepancy.cover_trails == ()
    assert (record.discrepancy.kind, record.discrepancy.zone, record.discrepancy.confidence) == (
        expected.kind,
        expected.zone,
        expected.confidence,
    )
    assert record.discrepancy.evidence == expected.evidence
    assert record.record_id == record_id(record.discrepancy)


# --- CA5 -----------------------------------------------------------------------------------


def _partial_report() -> MunicipalDiscrepancyReport:
    return _detect([_ign([(60.0, AXIS_Y), (90.0, AXIS_Y)])])


def test_ca5_cobertura_parcial_deja_solo_lo_no_cubierto() -> None:
    """CA5. Dado un indicio que la carretera deja a medias (cubre una parte del tramo), cuando se corre `discrepancias`, entonces el indicio queda solo con la parte no cubierta. Su `predecesor` es el id `@4`, y `predecesores_anteriores` contiene el id `@3` publicado (test con el id `@3` calculado con el código anterior, como el CA8 de #846). La evidencia deja rastro de la red del IGN:
    - `longitud_cubierta_por_red_ign_m` y `margen_borde_red_ign_m` en la evidencia;
    - los tramos del IGN que cubren, en `trazados_cobertura` del informe interno.

    `fraccion_solapada` cuenta solo lo que cubre Catastro. No hay texto público nuevo."""
    [before] = _vs_catastro(_detect(None))
    [after] = _vs_catastro(_partial_report())
    d_before, d_after = before.discrepancy, after.discrepancy
    assert d_after.kind == "SOLAPE"
    assert d_after.measurement("longitud_no_coincidente_m") < d_before.measurement(
        "longitud_no_coincidente_m"
    )
    assert d_after.measurement("fraccion_solapada") == d_before.measurement("fraccion_solapada")
    assert d_after.measurement("margen_borde_red_ign_m") == 5.0
    assert d_after.measurement("longitud_cubierta_por_red_ign_m") > 0.0
    assert [m.name for m in d_after.evidence][-2:] == [
        "margen_borde_red_ign_m",
        "longitud_cubierta_por_red_ign_m",
    ]
    assert [ref.trail_id for ref in d_after.cover_trails] == ["IGN-R"]
    assert [e.trail_id for e in after.cover_trails] == ["IGN-R"]
    assert [ref.trail_id for ref in d_after.counterpart_trails] == ["9001"]  # solo Catastro
    # Plegado en @4: el predecesor era el @3 publicado. Desde #1033 (@5) es el @4 publicado y
    # el @3 pasa a `predecesores_anteriores`; todos calculados con el código anterior.
    assert d_after.criterion == CRITERION
    assert after.predecessor_public_id == OLD_V4_ID
    assert after.earlier_public_ids == (OLD_V3_ID, OLD_V2_ID, OLD_V1_ID)
    assert before.predecessor_public_id == OLD_V4_ID_SIN_CARRETERA
    assert before.earlier_public_ids[0] == OLD_V3_ID

    text = report_to_geojson_text(_partial_report())
    assert '"trazados_cobertura"' in text
    assert '"longitud_cubierta_por_red_ign_m"' in text


# --- CA6 -----------------------------------------------------------------------------------


def test_ca6_informe_de_otro_criterio_rechazado(tmp_path: Path) -> None:
    """CA6. Dado un informe de discrepancias `@4` (o `@3`), cuando lo leen `publicar-discrepancias` o `candidatos-corte` (por `criterio_discrepancias`), o cuando una entrada de publicación (ADR 0146) lo lleva, entonces se rechaza con el mensaje fijo de #846 que pide regenerar, o el municipio no se republica con su motivo. Cuidado con los tests que usan `@4` como valor «distinto» (lección de #542)."""
    assert CRITERION.version == 5  # #1033: lo que se rechaza es el @4 y anteriores
    text = report_to_geojson_text(_partial_report())
    for version in (4, 3, 2, 1):
        path = tmp_path / f"v{version}.geojson"
        path.write_text(
            text.replace("discrepancia_trazados@5", f"discrepancia_trazados@{version}"),
            encoding="utf-8",
        )
        with pytest.raises(DiscrepancyFileFormatError, match="criterio distinto de"):
            read_discrepancies(path)
    current = tmp_path / "v5.geojson"
    current.write_text(text, encoding="utf-8")
    assert read_discrepancies(current).criterion_id == criterion_label()


# --- CA7 -----------------------------------------------------------------------------------


def _load(directory: Path, code: str) -> dict[str, Any] | None:
    path = directory / "interno" / f"{code}.geojson"
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_medida_en_los_datos_del_piloto() -> None:
    """CA7. [integración, datos locales] Con los datos del piloto, cuando se regenera, entonces el informe del desarrollador da por municipio, antes y después, sin identificadores ni nombres de vías:
    - tramos y metros que dejan de ser indicio solo por la red del IGN, del bloque `cubierto_por_red_ign` de `cambio_criterio` (esperable del orden de la tabla de arriba);
    - tramos que cambian de zona;
    - ids de indicio, de tramo y de candidato que cambian;
    - cuántas revisiones de `curated/` quedan sin trasladar, y cuántas con el motivo `cubierto_por_red_ign`.

    Los dos casos del fundador (el de unos 400 m y el diagonal de unos 60 m) deben salir cubiertos. Si no, se dice por qué y se ajusta el margen en la PR con la medida. Sin enlazar el `data/` real dentro de un worktree."""
    before_dir = Path(os.environ.get("PASO_COMUN_845_ANTES", ""))
    after_dir = Path(os.environ.get("PASO_COMUN_845_DESPUES", ""))
    if not (before_dir.is_dir() and after_dir.is_dir()):
        pytest.skip("sin PASO_COMUN_845_ANTES y PASO_COMUN_845_DESPUES (pasada local)")
    measured = 0
    for code in ("28013", "28019", "28043", "28052", "28157", "28170", "28180"):
        before, after = _load(before_dir, code), _load(after_dir, code)
        if before is None or after is None:
            continue
        measured += 1
        change = after["properties"]["cambio_criterio"] or {}
        rows = change.get("cubierto_por_red_ign", [])

        def keys(doc: dict[str, Any]) -> dict[tuple[str, str, str], Any]:
            return {
                (
                    f["properties"]["fuente_a"],
                    f["properties"]["trazados"][0]["id"],
                    f["properties"]["fuente_b"],
                ): f
                for f in doc["features"]
            }

        kb, ka = keys(before), keys(after)
        pair = ("via_pecuaria_oficial", "catastro_vt")
        vc_before = {k for k in kb if (k[0], k[2]) == pair}
        vc_after = {k for k in ka if (k[0], k[2]) == pair}
        zone_changed = sum(
            1 for k in vc_before & vc_after if kb[k]["geometry"] != ka[k]["geometry"]
        )
        ids_changed = sum(1 for k in kb.keys() & ka.keys() if kb[k]["id"] != ka[k]["id"])
        print(
            f"{code}: VP↔Catastro {len(vc_before)} → {len(vc_after)} indicios; "
            f"cubiertos por la red IGN {sum(r['indicios'] for r in rows)} "
            f"({sum(r['metros'] for r in rows):.0f} m); cambian de zona {zone_changed}; "
            f"ids de registro que cambian {ids_changed}; desaparecen {len(vc_before - vc_after)}"
        )
        # La red del IGN solo quita: lo que aparece viene de otros cambios del criterio (pasada
        # @3 → @4) y no puede superar las «aparecen» del bloque `cambio_criterio`; ninguna
        # aparece entre los pares VP↔Catastro cubiertos por la red.
        appeared = ka.keys() - kb.keys()
        declared = sum(r["indicios"] for r in change.get("aparecen", []))
        print(f"{code}: aparecen {len(appeared)} (declaradas en cambio_criterio: {declared})")
        assert len(appeared) <= declared
    assert measured > 0


# --- CA8 -----------------------------------------------------------------------------------


def test_ca8_compare_trail_y_convergencia_sin_cobertura() -> None:
    """CA8. Dado `compare_trail` o `convergence.appears` (columna «¿aparece en Catastro?»), cuando se llaman como hoy (sin cobertura), entonces dan exactamente lo mismo que con el `@4`: la carretera no hace que Catastro «muestre» un trazado."""
    import inspect

    assert "cover_trails" not in inspect.signature(compare_trail).parameters
    assert "cover_trails" not in inspect.signature(convergence.appears).parameters
    assert compare_trail(_subject(), CATASTRO, _catastro_first_half()) == _compare().current
    # Aunque la carretera esté en la lista de candidatos, compare_trail la rechaza por fuente:
    # nunca cuenta como Catastro.
    with pytest.raises(ValueError):
        compare_trail(
            _subject(),
            CATASTRO,
            [*_catastro_first_half(), _road((60.0, AXIS_Y), (LENGTH, AXIS_Y))],
        )


# --- CA9 -----------------------------------------------------------------------------------


def test_ca9_ausencia_solo_desaparece_si_la_carretera_cubre_todo() -> None:
    """CA9. Dado un sujeto franja sin ninguna muestra cubierta por Catastro (`AUSENTE_EN_FUENTE` o `DESPLAZAMIENTO`), cuando la carretera cubre una parte, entonces el resultado es idéntico al de sin carretera: no pasa a `SOLAPE` ni cambia de zona. Cuando la cubre entera (lo que queda sin cubrir ≤ tolerancia), el indicio desaparece y se cuenta en `cubierto_por_red_ign`."""
    far_catastro = [
        ComparableTrail(TrailRef("9009", CATASTRO), line_shape((0.0, 400.0), (120.0, 400.0)))
    ]
    near_catastro = [
        ComparableTrail(TrailRef("9008", CATASTRO), line_shape((0.0, 40.0), (120.0, 40.0)))
    ]
    partial = [_road((0.0, AXIS_Y), (60.0, AXIS_Y))]
    for counterparts, kind in (
        (far_catastro, "AUSENTE_EN_FUENTE"),
        (near_catastro, "DESPLAZAMIENTO"),
    ):
        plain = compare_trail_versions(_subject(), CATASTRO, counterparts)
        assert plain.current is not None and plain.current.kind == kind
        with_part = compare_trail_versions(_subject(), CATASTRO, counterparts, cover_trails=partial)
        assert with_part == plain

    # La carretera de punta a punta cubre las dos orillas, pero nunca las cabeceras (su sección
    # va a lo largo de la franja, paralela a la carretera): en 19 m quedan 2 × 9,5 m sin cubrir,
    # más que la tolerancia, y el resultado es el de sin carretera.
    full = [_road((0.0, AXIS_Y), (LENGTH, AXIS_Y))]
    wide = compare_trail_versions(_subject(), CATASTRO, far_catastro, cover_trails=full)
    assert wide == compare_trail_versions(_subject(), CATASTRO, far_catastro)
    # En una franja de 10 m las cabeceras pesan 2 × 5 m ≤ tolerancia: el indicio desaparece.
    narrow = strip_shape(0.0, 0.0, LENGTH, 10.0)
    full_narrow = [_road((0.0, 5.0), (LENGTH, 5.0))]
    with_full = compare_trail_versions(
        _subject(narrow), CATASTRO, far_catastro, cover_trails=full_narrow
    )
    assert compare_trail_versions(_subject(narrow), CATASTRO, far_catastro).current is not None
    assert with_full.current is None
    full_v4 = discrepancy_module._compare_v4(_subject(narrow), CATASTRO, far_catastro, full_narrow)
    assert full_v4.current is None and full_v4.road_from_kind == "AUSENTE_EN_FUENTE"
    assert with_full.road_from_kind is None  # #1033: el @5 no cubre nada que no cubra el @4

    report = _detect([_ign([(0.0, 5.0), (LENGTH, 5.0)])], catastro=[], via=narrow)
    assert _vs_catastro(report) == []
    change = report.criterion_change
    assert change is not None
    # Con #845 el bloque (@3 → @4) contaba aquí 1 AUSENTE_EN_FUENTE cubierto por la red del IGN y
    # su id @3. Desde #1033 compara @4 con @5, que ya llevan la carretera: no cuenta nada.
    assert change.road_covered == ()
    assert change.road_covered_previous_ids == ()


# --- CA10 ----------------------------------------------------------------------------------


def test_ca10_ida_y_vuelta_y_redaccion_conservan_la_cobertura(tmp_path: Path) -> None:
    """CA10. Dado un informe interno con `trazados_cobertura`, cuando se escribe, se lee y se pasa por `redact_for_publication`, entonces la cobertura se conserva entera (ida y vuelta idéntica), con las mismas reglas de redacción que los trazados del lado B. Y el payload de `record_id` de un registro sin cobertura no lleva `cobertura_ids`."""
    report = _partial_report()
    text = report_to_geojson_text(report)
    path = tmp_path / f"{MUNICIPALITY}.geojson"
    path.write_text(text, encoding="utf-8")
    read = read_discrepancies(path)
    assert [r.cover_trails for r in read.records] == [r.cover_trails for r in report.records]
    assert [r.discrepancy.cover_trails for r in read.records] == [
        r.discrepancy.cover_trails for r in report.records
    ]
    assert any(r.cover_trails for r in read.records)
    assert read.criterion_change is not None and report.criterion_change is not None
    assert read.criterion_change.road_covered == report.criterion_change.road_covered
    assert (
        read.criterion_change.road_covered_previous_ids
        == report.criterion_change.road_covered_previous_ids
    )
    assert report_to_geojson_text(read) == text

    redacted = redact_for_publication(report)
    [record] = _vs_catastro(redacted)
    [original] = _vs_catastro(report)
    # El IGN es redistribuible: su geometría se conserva, como la de un lado B del IGN.
    assert record.cover_trails == original.cover_trails
    # Catastro (lado B) no lo es: su geometría se quita.
    assert all(e.geometry is None for e in record.trails[1:])
    pub = tmp_path / "pub.geojson"
    pub.write_text(report_to_geojson_text(redacted), encoding="utf-8")
    assert [r.cover_trails for r in read_discrepancies(pub).records] == [
        r.cover_trails for r in redacted.records
    ]

    # Payload sin cobertura: el de antes de la historia (sin `cobertura_ids`).
    [plain] = _vs_catastro(_detect(None))
    without = dataclasses.replace(original.discrepancy, cover_trails=())
    assert record_id(without) != original.record_id
    assert plain.record_id == record_id(plain.discrepancy)

    # Un `trazados_cobertura` fuera de los pares de la cobertura de un tercero se rechaza.
    document = json.loads(text)
    other = next(
        f
        for f in document["features"]
        if f["properties"]["fuente_b"] != "catastro_vt"
        or f["properties"]["fuente_a"] != "via_pecuaria_oficial"
    )
    cover_feature = next(f for f in document["features"] if "trazados_cobertura" in f["properties"])
    other["properties"]["trazados_cobertura"] = cover_feature["properties"]["trazados_cobertura"]
    bad = tmp_path / "bad.geojson"
    bad.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(DiscrepancyFileFormatError, match="cobertura"):
        read_discrepancies(bad)


# --- CA11 ----------------------------------------------------------------------------------


def _element(element_id: str, indicio: str, previous: tuple[str, ...] = ()) -> TransferElement:
    return TransferElement(
        element_id=element_id,
        indicio=indicio,
        previous_ids=previous,
        kind="solape",
        route="VP-1",
        interval_km=(0.0, 1.0),
        lines=(),
        fingerprint="f" * 64,
    )


def test_ca11_revision_huerfana_por_la_red_ign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA11. Dada una revisión vigente de un tramo publicado cuyo indicio desaparece o pierde el tramo por la red del IGN (su id `@3` publicado está en `ids_anteriores_cubiertos_por_red_ign` del informe nuevo), cuando se corre `trasladar-revisiones` (#847) y no tiene pareja, entonces queda en `sin_traslado` con el motivo `cubierto_por_red_ign`, en lugar de `sin_pareja` o `solape_insuficiente`, y sale en el listado por stdout. Si el tramo es además de menos de 10 m, gana `tramo_no_significativo` (#843). El fichero de revisiones original no cambia ni un byte."""
    # Dominio: solo sin pareja y solo en indicios.
    old = [_element("a" * 16, "c" * 16), _element("b" * 16, "e" * 16)]
    new = [_element("d" * 16, "9" * 16, previous=("e" * 16,))]
    _, no_transfers = match_elements(
        "indicios", old, new, {"a" * 16, "b" * 16}, road_covered={"c" * 16, "e" * 16}
    )
    reasons = {n.origin_id: n.reason for n in no_transfers}
    assert reasons == {"a" * 16: "cubierto_por_red_ign"}  # el otro sí se traslada
    # Un tramo de menos de 10 m: gana `tramo_no_significativo` (#843, ADR 0149).
    short = [dataclasses.replace(old[0], length_m=5.0)]
    _, short_missing = match_elements("indicios", short, new, {"a" * 16}, road_covered={"c" * 16})
    assert [n.reason for n in short_missing] == ["tramo_no_significativo"]
    _, plain = match_elements("indicios", old, new, {"a" * 16})
    assert [n.reason for n in plain] == ["sin_pareja"]

    # Pasada completa de `trasladar-revisiones` con el informe nuevo de discrepancias.
    from parcel_intel.adapters.discrepancy_files.geojson_writer import (
        GeoJsonDiscrepancyWriter,
    )
    from parcel_intel.cli import main as cli
    from tests.acceptance import test_historia_847 as t847
    from tests.fixtures import traslados as tr
    from tests.fixtures.traslados import Spec

    orphan_tramo, orphan_indicio = t847.A4, t847.I4
    report = MunicipalDiscrepancyReport(
        municipality_code=tr.INE,
        criterion_id=f"{CRITERION.identifier}@{CRITERION.version}",
        layers=(),
        records=(),
        redacted=False,
        criterion_change=CriterionChange(
            previous_criterion="discrepancia_trazados@3",
            rows=(),
            appeared=(),
            road_covered_previous_ids=(orphan_indicio,),
        ),
    )
    discrepancies = tmp_path / "disc"
    GeoJsonDiscrepancyWriter(discrepancies, publishable=False).write(report)
    monkeypatch.setattr(
        t847,
        "build_transfer_reviews_use_case",
        functools.partial(cli.build_transfer_reviews_use_case, discrepancies=discrepancies),
    )
    old_specs = [Spec(orphan_tramo, orphan_indicio, (0.0, 1.0)), Spec(t847.A5, t847.I5, (0.0, 1.0))]
    new_specs = [Spec(t847.B5, t847.J5, (0.8, 2.0), previous=(t847.I5,))]
    reviews = [tr.review(i) for i in tr.items(old_specs)]
    run = t847._Pass(tmp_path / "pasada", old_specs, new_specs, reviews)
    assert run.reasons() == {
        orphan_tramo: ("cubierto_por_red_ign", []),
        t847.A5: ("solape_insuficiente", []),
    }
    assert run.review_file.read_bytes() == run.review_bytes
    cli._print_transfer_result(run.result, list_pending=True)


def test_ca11_sin_informe_de_discrepancias_falla_el_municipio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA11. Dada una revisión vigente de un tramo publicado cuyo indicio desaparece o pierde el tramo por la red del IGN (su id `@3` publicado está en `ids_anteriores_cubiertos_por_red_ign` del informe nuevo), cuando se corre `trasladar-revisiones` (#847) y no tiene pareja, entonces queda en `sin_traslado` con el motivo `cubierto_por_red_ign`, en lugar de `sin_pareja` o `solape_insuficiente`, y sale en el listado por stdout. Si el tramo es además de menos de 10 m, gana `tramo_no_significativo` (#843). El fichero de revisiones original no cambia ni un byte."""
    from parcel_intel.application.transfer_reviews import NO_DISCREPANCY_REPORT
    from parcel_intel.cli import main as cli
    from tests.acceptance import test_historia_847 as t847
    from tests.fixtures import traslados as tr
    from tests.fixtures.traslados import Spec

    use_case = cli.build_transfer_reviews_use_case(
        curated_dir=tmp_path / "curated",
        previous_published=tmp_path / "antes",
        previous_revisables=None,
        new_published=tmp_path / "nuevo",
        new_revisables=None,
        previous_candidates=None,
        new_candidates=None,
        date="2026-12-22",
        commit=None,
        discrepancies=tmp_path / "no_existe",
    )
    specs = [Spec(t847.A4, t847.I4, (0.0, 1.0))]
    t847._write_layer(tmp_path / "antes", tr.document(specs, tr.OLD_CRITERION))
    t847._write_layer(tmp_path / "nuevo", tr.document([], tr.NEW_CRITERION))
    (tmp_path / "curated").mkdir()
    t847._write_indicio_reviews(tmp_path / "curated", [tr.review(i) for i in tr.items(specs)])
    (result,) = use_case.execute([tr.INE])
    assert result.outcome == "fallo"
    assert result.error == NO_DISCREPANCY_REPORT


# --- CA12 ----------------------------------------------------------------------------------


def test_ca12_cobertura_no_valida_se_rechaza_sin_calcular() -> None:
    """CA12. Dada una cobertura con un trazado que no es de `ign_red_transporte`, que no es `paved_road` o que no está en EPSG:25830, cuando se llama a `compare_trail_versions`, entonces lanza `ValueError` o `NonMetricCrsError`, sin calcular nada."""
    other_source = ComparableTrail(
        TrailRef("9001", CATASTRO), line_shape((0.0, 1.0), (1.0, 1.0)), paved_road=True
    )
    unpaved = _road((60.0, AXIS_Y), (LENGTH, AXIS_Y), paved=False)
    geographic = ComparableTrail(
        TrailRef("IGN-G", IGN),
        MultiLineGeometry(lines=(((-3.5, 40.1), (-3.4, 40.1)),), srid=4326),
        paved_road=True,
    )
    for bad in (other_source, unpaved):
        with pytest.raises(ValueError):
            _compare([bad])
    with pytest.raises(NonMetricCrsError):
        _compare([geographic])
    # Se valida aunque el par no admita cobertura (sujeto línea): sin calcular nada.
    with pytest.raises(ValueError):
        compare_trail_versions(
            _subject(line_shape((0.0, 0.0), (1.0, 0.0))), CATASTRO, [], cover_trails=[unpaved]
        )
