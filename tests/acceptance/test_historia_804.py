"""Historia #804: unir los indicios casi duplicados (mismo tramo frente a Catastro y frente al
IGN). ADR 0140. Datos SINTÉTICOS salvo CA10 y CA12, que leen lo publicado en `site/datos`."""

import dataclasses
import json
import math
import time
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    UNION_COUNT_KEYS,
    UNION_COUNT_KEYS_V2,
    UNION_COUNT_KEYS_V3,
    GeoJsonPublishedDiscrepancySink,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_union
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.indicio_package import indicio_fingerprint, reviewable_indicios
from parcel_intel.domain.indicio_union import contrast_groups, merge_contrast_sources
from parcel_intel.domain.indicio_union_types import (
    NEAR_MAX_HAUSDORFF_M,
    NEAR_MIN_OVERLAP,
    NEAR_STEP_M,
    NEAR_TOLERANCE_M,
    UNION_NEAR_METHOD,
    UnionNotes,
)
from parcel_intel.domain.line_similarity import hausdorff_m, mutual_overlap
from parcel_intel.domain.published_stretches import PublishedStretch
from tests.acceptance.test_historia_759 import (
    _import,
    _state,
    _worker_export,
    published_file_from,
)
from tests.application.test_publish_discrepancies import _pair, _Setup
from tests.convergence_support import FakeStretchSource, no_axis_stretch_file
from tests.fixtures.backoffice_indicios.generar import ID_D
from tests.union_support import (
    ABSORBED_ORIGIN_SHA,
    ABSORBED_TRAMO,
    INE,
    KEPT_ORIGIN_SHA,
    ROUTE,
    approve_union_texts,
    fingerprints,
    near_pair,
    on_axis,
    polyline,
    publication,
    record,
    straight,
    with_route,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "site" / "datos" / "discrepancias"
REPO = "https://example.invalid/repo"

# El caso del fundador, sintético y a escala (las ventanas de imágenes limitan la longitud): dos
# recortes de la misma vía con las puntas desplazadas unas decenas de metros (solape mutuo ~0,93,
# Hausdorff ~40 m).
CATASTRO_CUT = polyline((0, 0), (450, 10), (900, 0))
IGN_CUT = polyline((40, 3), (450, 13), (860, 4))
TIP = polyline((0, 0), (450, 10), (900, 0), (1020, 0))  # sobresale 120 m: Hausdorff ~160 m
LONG_TIP = polyline((0, 0), (450, 10), (900, 0), (1300, 0))  # sobresale 400 m: solape < 0,8


@pytest.fixture(autouse=True)
def _sin_guarda_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """`importar-decisiones-indicios` se niega con `CI` o `GITHUB_ACTIONS` definidas (solo lo
    lanza el fundador en local); el CI de GitHub las define, así que CA6 las quita (como #759)."""
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> Any:
    return approve_union_texts(monkeypatch)


def _with_route_file(internal: MunicipalDiscrepancyReport) -> FakeStretchSource:
    """Fichero de tramos SINTÉTICO sin eje, con la vía conocida en cada indicio."""
    base = no_axis_stretch_file(internal)
    file = dataclasses.replace(
        base, indicios=tuple(dataclasses.replace(i, route_id=ROUTE) for i in base.indicios)
    )
    return FakeStretchSource({internal.municipality_code: file})


def _publish(
    tmp_path: Path, *records: DiscrepancyRecord
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Publica con el caso de uso y el sink real en `tmp_path`: (documento, procedencia, bytes)."""
    pair = _pair(INE, *records)
    setup = _Setup([pair], stretches=_with_route_file(pair[1]))
    result = setup.use_case.execute([INE])
    assert result.failures == (), result.failures
    (published,) = setup.sink.calls[0]
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([published])
    path = tmp_path / "discrepancias" / f"{INE}.geojson"
    text = path.read_text(encoding="utf-8")
    sidecar = json.loads(
        (tmp_path / "discrepancias" / f"{INE}.geojson.procedencia.json").read_text("utf-8")
    )
    return json.loads(text), sidecar, text


def _near_records(ign_zone: MultiLineGeometry = IGN_CUT) -> tuple[DiscrepancyRecord, ...]:
    return (record("ign_red_transporte", zone=ign_zone), record("catastro_vt", zone=CATASTRO_CUT))


# --- CA1 -----------------------------------------------------------------------------------


def test_ca1_un_par_casi_igual_sale_unido(tmp_path: Path, marked: Any) -> None:
    """CA1. Dado un par de indicios con el mismo criterio, tipo, etiqueta, vía y procedencia,
    contrapartes distintas del orden de contraste (`CONTRAST_ORDER`), las dos zonas de línea,
    solape mutuo ≥ 0,8 con tolerancia de 10 m y Hausdorff ≤ 100 m (medidos en EPSG:25830), cuando
    se publican las discrepancias, entonces salen unidos en una sola feature con bloque `union`
    (ADR 0133 §5) de método `union_casi_igual@1`, aunque sus geometrías y sus km no sean
    idénticos."""
    overlap = mutual_overlap(CATASTRO_CUT, IGN_CUT, NEAR_TOLERANCE_M, NEAR_STEP_M)
    assert NEAR_MIN_OVERLAP <= overlap < 0.99
    assert 30 < hausdorff_m(CATASTRO_CUT, IGN_CUT, NEAR_STEP_M) <= NEAR_MAX_HAUSDORFF_M
    document, sidecar, _ = _publish(tmp_path, *_near_records())
    (feature,) = document["features"]
    assert feature["properties"]["union"]["metodo"] == UNION_NEAR_METHOD
    assert len(feature["properties"]["union"]["origenes"]) == 2
    assert sidecar["union_fuentes_contraste"]["recuento"]["tramos_unidos_casi_iguales"] == 1


# --- CA2 -----------------------------------------------------------------------------------


def test_ca2_hausdorff_grande_no_se_une_y_cuenta(tmp_path: Path, marked: Any) -> None:
    """CA2. Dado un par con la clave común y solape mutuo ≥ 0,8 pero Hausdorff > 100 m, entonces
    no se une y cuenta en `pares_casi_iguales_no_unidos`. Un par con solape < 0,8 no es
    candidato y no se cuenta (son tramos distintos de una vía larga)."""
    assert mutual_overlap(LONG_TIP, IGN_CUT, NEAR_TOLERANCE_M, NEAR_STEP_M) < NEAR_MIN_OVERLAP
    tip = TIP
    assert mutual_overlap(CATASTRO_CUT, tip, NEAR_TOLERANCE_M, NEAR_STEP_M) >= NEAR_MIN_OVERLAP
    assert hausdorff_m(CATASTRO_CUT, tip, NEAR_STEP_M) > NEAR_MAX_HAUSDORFF_M
    document, sidecar, _ = _publish(tmp_path / "a", *_near_records(tip))
    assert len(document["features"]) == 2
    count = sidecar["union_fuentes_contraste"]["recuento"]
    assert count["pares_casi_iguales_no_unidos"] == 1 and count["tramos_unidos"] == 0
    # Solape < 0,8: tramos distintos, ni se une ni se cuenta.
    document, sidecar, _ = _publish(tmp_path / "b", *_near_records(straight(0, 700)))
    assert len(document["features"]) == 2
    assert "union_fuentes_contraste" not in sidecar


# --- CA3 -----------------------------------------------------------------------------------


def test_ca3_campos_distintos_no_se_unen_y_cuentan(marked: Any) -> None:
    """CA3. Dado un par casi igual cuyos campos de la ficha distintos de geometría y tramo
    (estado jurídico, cita del callejero, planeamiento, textos fijos, filas de capa de
    convergencia) difieren, entonces no se une, igual que hoy, y cuenta en
    `pares_casi_iguales_no_unidos`."""
    pub = near_pair(CATASTRO_CUT, IGN_CUT)
    items = list(pub.content.items)
    items[0] = dataclasses.replace(items[0], card=dataclasses.replace(items[0].card, label="x"))
    pub = dataclasses.replace(pub, content=dataclasses.replace(pub.content, items=tuple(items)))
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert len(result.content.items) == 2
    assert result.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)


# --- CA4 -----------------------------------------------------------------------------------


def test_ca4_id_indicio_ids_anteriores_y_huellas(tmp_path: Path, marked: Any) -> None:
    """CA4. Dada una feature unida por casi igualdad, entonces conserva el id de tramo y el
    `indicio` del origen cuya contraparte va primero (ADR 0133 §3), `ids_anteriores` incluye los
    de los otros orígenes (con la regla de ADR 0102 §6, también si el indicio absorbido está
    partido en varios tramos), y el bloque `union.origenes` lleva la huella `huella_indicio@1` de
    cada origen tal como se habría publicado sin unir."""
    pub = near_pair(CATASTRO_CUT, IGN_CUT)
    by_kind = {i.counterpart_kind: i for i in pub.content.items}
    catastro, ign = by_kind["catastro_vt"], by_kind["ign_red_transporte"]
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert (merged.public_id, merged.indicio_id) == (catastro.public_id, catastro.indicio_id)
    assert ign.public_id in merged.previous_ids
    # Huellas: las de la colección sin unir, tal como la escribe el sink.
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    expected = {i.tramo_id: indicio_fingerprint(i) for i in reviewable_indicios(sink.render(pub))}
    result = merge_contrast_sources(pub, expected).publication
    (merged,) = result.content.items
    assert merged.union is not None
    assert [(o.tramo_id, o.fingerprint) for o in merged.union.origins] == [
        (catastro.public_id, expected[catastro.public_id]),
        (ign.public_id, expected[ign.public_id]),
    ]
    # Indicio del IGN partido en dos tramos sobre el eje: uno casi igual al del Catastro y otro
    # lejos que sigue publicándose. El absorbido pasa a `ids_anteriores`; el id del indicio del
    # IGN no (su indicio conserva otra feature), y no hay ids repetidos.
    axis = on_axis(publication(*_near_records()))
    items = list(axis.content.items)
    ign_stretch = next(i for i in items if i.counterpart_kind == "ign_red_transporte")
    assert isinstance(ign_stretch.placement, PublishedStretch)
    extra = dataclasses.replace(
        ign_stretch,
        public_id="0123456789abcdef",
        zone=straight(5000, 5600),
        placement=dataclasses.replace(ign_stretch.placement, km_start_m=5000, km_end_m=5600),
    )
    axis = dataclasses.replace(
        axis, content=dataclasses.replace(axis.content, items=(*items, extra))
    )
    result = merge_contrast_sources(axis, fingerprints(axis)).publication
    merged = next(i for i in result.content.items if i.union is not None)
    assert ign_stretch.public_id in merged.previous_ids
    assert ign_stretch.indicio_id not in merged.previous_ids
    assert len(set(merged.previous_ids)) == len(merged.previous_ids)
    assert extra in result.content.items
    # Sin el tramo que sobrevive, el indicio del IGN entero pasa a `ids_anteriores`.
    alone = on_axis(publication(*_near_records()))
    (merged,) = merge_contrast_sources(alone, fingerprints(alone)).publication.content.items
    ign_alone = next(i for i in alone.content.items if i.counterpart_kind == "ign_red_transporte")
    assert ign_alone.indicio_id in merged.previous_ids


# --- CA5 -----------------------------------------------------------------------------------


def test_ca5_geometria_y_tramo_del_primero_y_bytes_estables(tmp_path: Path, marked: Any) -> None:
    """CA5. Dada una feature unida por casi igualdad, entonces su geometría (`zone`) y su tramo
    (`placement`, km) son los del origen que conserva el id, deterministas e independientes del
    orden de lectura; el mismo conjunto de entrada (también permutado) produce siempre los
    mismos bytes."""
    axis = on_axis(
        publication(*_near_records()),
    )
    km = {
        i.indicio_id: (0, 900) if i.counterpart_kind == "catastro_vt" else (40, 860)
        for i in axis.content.items
    }
    axis = on_axis(publication(*_near_records()), km)
    catastro = next(i for i in axis.content.items if i.counterpart_kind == "catastro_vt")
    (merged,) = merge_contrast_sources(axis, fingerprints(axis)).publication.content.items
    assert merged.zone == catastro.zone and merged.placement == catastro.placement
    reversed_axis = dataclasses.replace(
        axis, content=dataclasses.replace(axis.content, items=axis.content.items[::-1])
    )
    (again,) = merge_contrast_sources(
        reversed_axis, fingerprints(reversed_axis)
    ).publication.content.items
    assert again == merged
    one = _publish(tmp_path / "a", *_near_records())[2]
    two = _publish(tmp_path / "b", *_near_records())[2]
    permuted = _publish(tmp_path / "c", *reversed(_near_records()))[2]
    assert one == two == permuted


# --- CA6 -----------------------------------------------------------------------------------


def test_ca6_rechazo_se_traslada_aprobacion_nunca(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dado que un origen tiene un rechazo (ADR 0133 §6) o una aprobación (§7), entonces la
    unión por casi igualdad se comporta igual que la exacta: el rechazo se traslada, la
    aprobación nunca."""
    import tests.acceptance.test_historia_759 as h759
    from tests import union_support

    original = union_support.united_document

    def near_document() -> dict[str, Any]:
        document: dict[str, Any] = original()
        for feature in document["features"]:
            if feature["id"] == ID_D:
                feature["properties"]["union"]["metodo"] = UNION_NEAR_METHOD
        return document

    monkeypatch.setattr(h759, "united_document", near_document)
    for tramo, sha in ((ABSORBED_TRAMO, ABSORBED_ORIGIN_SHA), (ID_D, KEPT_ORIGIN_SHA)):
        for decision, status in (("rechazado", "rejected"), ("aprobado", "proposed")):
            case = tmp_path / f"{tramo}-{decision}"
            assert _import(case, _worker_export(tramo, sha, decision), "informar") == 0
            state = _state(case)
            (united,) = (i for i in state.indicios if i.tramo_id == ID_D)
            assert united.status == status, (tramo, decision)
            if decision == "rechazado":
                assert state.orphans == ()


# --- CA7 -----------------------------------------------------------------------------------


def test_ca7_grupo_transitivo(marked: Any) -> None:
    """CA7. Dada la unión transitiva (A casi igual a B y B casi igual a C), entonces solo se une
    un grupo si todos sus pares cumplen solape y Hausdorff y no hay dos miembros con la misma
    contraparte; si no, no se une ninguno y el grupo cuenta en `pares_casi_iguales_no_unidos`."""
    a = record("catastro_vt", zone=straight(0, 1000))
    # #930 (ADR 0163 §6): sin eje, B no puede dejar 50 m o más fuera de A, o no se une.
    b = record("ign_red_transporte", zone=straight(40, 1040, 2.0))
    c = record("catastro_vt", zone=straight(80, 1080, 4.0))
    pub = with_route(publication(a, b, c))
    (group,) = contrast_groups(pub)
    assert len(group.members) == 3 and not group.exact
    result = merge_contrast_sources(pub, fingerprints(pub)).publication
    assert len(result.content.items) == 3
    assert result.union_notes == UnionNotes(0, 0, 0, merged_near=0, near_not_merged=1)
    # Si el grupo pierde un miembro (lo quita #792 o #793), se vuelve a evaluar entero.
    pub = with_route(publication(a, b))
    (merged,) = merge_contrast_sources(pub, fingerprints(pub)).publication.content.items
    assert merged.union is not None and merged.union.near


# --- CA8 -----------------------------------------------------------------------------------


def test_ca8_sin_candidatos_ni_un_byte_y_con_candidatos_procedencia_2(
    tmp_path: Path, marked: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. Dado un municipio sin pares candidatos a casi igualdad (solo grupos exactos o
    ninguno), entonces su publicación no cambia ni un byte (sigue `union_contraste@1` en la
    feature y en el `.procedencia.json`, con los tres recuentos de hoy). Con algún candidato,
    `union_fuentes_contraste` pasa a `metodo: "union_contraste@2"`, `regla` nueva y `recuento`
    con `tramos_unidos`, `tramos_unidos_casi_iguales`, `tramos_absorbidos`, `pares_no_unidos`,
    `pares_casi_iguales_no_unidos`, sin ids."""
    exact = (
        record("ign_red_transporte"),
        record("catastro_vt"),
        record("catastro_vt", zone=straight(0, 50)),
    )
    document, sidecar, new_bytes = _publish(tmp_path / "nuevo", *exact)
    block = sidecar["union_fuentes_contraste"]
    assert block["metodo"] == "union_contraste@1"
    assert set(block["recuento"]) == set(UNION_COUNT_KEYS)
    assert [
        f["properties"]["union"]["metodo"]
        for f in document["features"]
        if "union" in f["properties"]
    ] == ["union_contraste@1"]
    # La regla de antes (sin casi igualdad) da los mismos bytes.
    monkeypatch.setattr(indicio_union, "NEAR_MIN_OVERLAP", math.inf)
    _, old_sidecar, old_bytes = _publish(tmp_path / "antes", *exact)
    assert new_bytes == old_bytes and sidecar == old_sidecar
    monkeypatch.undo()
    approve_union_texts(monkeypatch)
    _, sidecar, _ = _publish(tmp_path / "casi", *_near_records())
    block = sidecar["union_fuentes_contraste"]
    # #930 (ADR 0163 §7): con alguna unión casi igual, @3 = @2 más los recuentos de restos.
    assert block["metodo"] == "union_contraste@3"
    assert "Casi igualdad" in block["regla"]
    assert set(UNION_COUNT_KEYS_V2) < set(block["recuento"])
    assert all(isinstance(v, int) for v in block["recuento"].values())


# --- CA9 -----------------------------------------------------------------------------------


def test_ca9_el_adr_fija_los_umbrales_medidos() -> None:
    """CA9. Informe de diferencias en la PR (sin ids, nombres de vías ni coordenadas): por
    municipio, tramos unidos por casi igualdad y candidatos no unidos, comparados con lo
    esperado en el diseño; la diferencia entre el commit que solo regenera con `main` (efecto de
    #793) y el que aplica la regla nueva.

    El informe va en la PR; aquí se fija que el ADR recoge la decisión y sus tres números."""
    adr = next((ROOT / "docs" / "adr").glob("0140-*.md")).read_text("utf-8")
    for text in ("0,8", "10 m", "100 m", "union_casi_igual@1", "union_contraste@2", "#804"):
        assert text in adr, text
    assert (NEAR_MIN_OVERLAP, NEAR_TOLERANCE_M, NEAR_MAX_HAUSDORFF_M) == (0.8, 10.0, 100.0)


# --- CA10 ----------------------------------------------------------------------------------


@pytest.mark.integration
def test_ca10_lo_publicado_es_coherente_con_la_regla() -> None:
    """CA10. [integración] Regenerar los cinco municipios con la regla nueva y que
    `lint-imports`, mypy y el test de aceptación pasen sobre los ficheros publicados.

    Sobre `site/datos`: cada feature unida lleva un método conocido; el recuento del
    `.procedencia.json` casa con las features unidas por casi igualdad, y un municipio con
    procedencia @1 no tiene ninguna feature `union_casi_igual@1`."""
    files = sorted(REAL.glob("*.geojson"))
    assert files
    for path in files:
        document = json.loads(path.read_text("utf-8"))
        methods = [
            f["properties"]["union"]["metodo"]
            for f in document["features"]
            if "union" in f["properties"]
        ]
        assert set(methods) <= {"union_contraste@1", UNION_NEAR_METHOD}, path.name
        sidecar = json.loads(path.with_name(path.name + ".procedencia.json").read_text("utf-8"))
        block = sidecar.get("union_fuentes_contraste")
        if block is None:
            assert methods == [], path.name
            continue
        count = block["recuento"]
        # La unión va antes de la marca de revisión (ADR 0129): un tramo unido con un rechazo
        # vigente entra en el recuento de la unión y no sale en la capa (28170 en la pasada @4,
        # PR #924). Solo esos pueden faltar, y cada uno cuenta en `retirados_por_revision`.
        retired = sidecar.get("revision_indicios", {}).get("recuento", {})
        retired_by_review = retired.get("retirados_por_revision", 0)
        assert len(methods) <= count["tramos_unidos"] <= len(methods) + retired_by_review, path.name
        if block["metodo"] in ("union_contraste@2", "union_contraste@3"):
            # #930 (ADR 0163): @3 añade los recuentos de restos al de @2.
            v2 = block["metodo"] == "union_contraste@2"
            keys = UNION_COUNT_KEYS_V2 if v2 else UNION_COUNT_KEYS_V3
            assert set(count) == set(keys)
            near = methods.count(UNION_NEAR_METHOD)
            assert near <= count["tramos_unidos_casi_iguales"] <= near + retired_by_review
            missing = count["tramos_unidos"] - len(methods)
            assert count["tramos_unidos_casi_iguales"] - near <= missing, path.name
        else:
            assert set(count) == set(UNION_COUNT_KEYS)
            assert UNION_NEAR_METHOD not in methods, path.name


# --- CA11 ----------------------------------------------------------------------------------


def test_ca11_poligonos_y_via_desconocida_solo_por_igualdad_exacta(marked: Any) -> None:
    """CA11. Dado un par con zona poligonal (sin eje, `AUSENTE_EN_FUENTE` con zona del lado A) o
    con `route_id` nulo, entonces solo se une por igualdad exacta, como hoy."""
    pub = with_route(publication(*_near_records()), None)
    assert contrast_groups(pub) == ()
    assert merge_contrast_sources(pub, fingerprints(pub)).publication is pub
    near = near_pair(CATASTRO_CUT, IGN_CUT)
    square = Geometry(
        rings=(
            (
                (470000.0, 4445000.0),
                (470100.0, 4445000.0),
                (470100.0, 4445100.0),
                (470000.0, 4445000.0),
            ),
        ),
        srid=25830,
    )
    shifted = Geometry(rings=(tuple((x + 1.0, y) for x, y in square.rings[0]),), srid=25830)
    items = [
        dataclasses.replace(i, zone=square if i.counterpart_kind == "catastro_vt" else shifted)
        for i in near.content.items
    ]
    polygons = dataclasses.replace(
        near, content=dataclasses.replace(near.content, items=tuple(items))
    )
    assert contrast_groups(polygons) == ()
    same = [dataclasses.replace(i, zone=square) for i in near.content.items]
    exact = dataclasses.replace(near, content=dataclasses.replace(near.content, items=tuple(same)))
    (group,) = contrast_groups(exact)
    assert group.exact


# --- CA12 ----------------------------------------------------------------------------------


def _metric(coords: list[list[float]]) -> tuple[tuple[float, float], ...]:
    """Proyección local aproximada (equirectangular) a metros: basta para medir el tiempo."""
    lat0 = math.radians(40.1)
    return tuple(
        (math.radians(lon) * 6378137.0 * math.cos(lat0), math.radians(lat) * 6378137.0)
        for lon, lat in coords
    )


def _published_lines(path: Path) -> list[tuple[tuple[object, ...], str, MultiLineGeometry]]:
    out: list[tuple[tuple[object, ...], str, MultiLineGeometry]] = []
    for feature in json.loads(path.read_text("utf-8"))["features"]:
        props, geometry = feature["properties"], feature["geometry"]
        if len(props.get("evidencia", [])) != 2 or props["tipo"] == "DESPLAZAMIENTO":
            continue
        if geometry["type"] == "LineString":
            parts = [geometry["coordinates"]]
        elif geometry["type"] == "MultiLineString":
            parts = geometry["coordinates"]
        else:
            continue
        key = (props["tipo"], props["criterio"], json.dumps(props["tramo"].get("via")))
        lines = tuple(_metric(p) for p in parts)
        out.append((key, props["evidencia"][1]["origen"], MultiLineGeometry(lines, 25830)))
    return out


def test_ca12_medidas_sinteticas_y_tiempo_sobre_cinco_municipios() -> None:
    """CA12. Dadas dos líneas sintéticas conocidas (paralelas a 5 m, una que sobresale 150 m por
    un extremo, multilínea de dos partes), entonces `mutual_overlap` y `hausdorff_m` dan el valor
    esperado con error ≤ 1 m (o ≤ 0,01 en fracción), y el cálculo de los cinco municipios tarda
    menos de 30 s en total."""
    a = straight(0, 1000)
    assert mutual_overlap(a, straight(0, 1000, 5), 10, 1) == pytest.approx(1.0, abs=0.01)
    assert hausdorff_m(a, straight(0, 1000, 5), 1) == pytest.approx(5.0, abs=1.0)
    assert mutual_overlap(a, straight(0, 1150), 10, 1) == pytest.approx(1010 / 1150, abs=0.01)
    assert hausdorff_m(a, straight(0, 1150), 1) == pytest.approx(150.0, abs=1.0)
    two = MultiLineGeometry(straight(0, 100).lines + straight(200, 300).lines, 25830)
    assert mutual_overlap(two, straight(0, 300), 10, 1) == pytest.approx(220 / 300, abs=0.01)
    assert hausdorff_m(two, straight(0, 300), 1) == pytest.approx(50.0, abs=1.0)
    # Tiempo: todos los pares con la misma vía, tipo y criterio y distinta contraparte de lo
    # publicado en los cinco municipios, con el mismo orden de cálculo que la unión (Hausdorff
    # solo si el solape pasa).
    started = time.perf_counter()
    pairs = 0
    for path in sorted(REAL.glob("*.geojson")):
        lines = _published_lines(path)
        for i, (key_a, source_a, line_a) in enumerate(lines):
            for key_b, source_b, line_b in lines[i + 1 :]:
                if key_a != key_b or source_a == source_b:
                    continue
                pairs += 1
                if (
                    mutual_overlap(line_a, line_b, NEAR_TOLERANCE_M, NEAR_STEP_M)
                    >= NEAR_MIN_OVERLAP
                ):
                    hausdorff_m(line_a, line_b, NEAR_STEP_M)
    assert pairs > 0
    assert time.perf_counter() - started < 30.0


def test_ca5_bytes_reproducibles_con_published_file(tmp_path: Path, marked: Any) -> None:
    """Precisión de CA5: las huellas de lo publicado no dependen del orden de lectura."""
    _publish(tmp_path / "a", *_near_records())
    _publish(tmp_path / "c", *reversed(_near_records()))
    first = reviewable_indicios(published_file_from(tmp_path / "a"))
    again = reviewable_indicios(published_file_from(tmp_path / "c"))
    assert [indicio_fingerprint(i) for i in first] == [indicio_fingerprint(i) for i in again]
