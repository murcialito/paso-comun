"""Historia #416: no publicar como indicio los trozos en zona edificada, urbana o urbanizable
(ADR 0128).

Fixtures sintéticas en EPSG:25830, salvo CA9. Las pasadas por la CLI reutilizan el escenario
de #459 (geometría real de la IDEM, camino sintético) con señales por trozo SINTÉTICAS
escritas con los escritores reales de #414 y #415: cada test elige qué trozos se retiran.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import contextlib
import io
import json
import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.built_zone_files import JsonBuiltZoneWriter
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.indicio_stretch_files.json_reader import JsonIndicioStretchReader
from parcel_intel.adapters.planning_stretch_files import JsonPlanningStretchWriter
from parcel_intel.adapters.planning_stretch_files.layer_digest import FilePlanningLayerDigest
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    WITHDRAWAL_COUNT_KEYS,
    WITHDRAWAL_SIDECAR_KEYS,
)
from parcel_intel.application import publish_discrepancies
from parcel_intel.domain.built_zone import BuiltZoneAssessment, StretchBuiltZone
from parcel_intel.domain.comparison_image import COMPARISON_SLOTS
from parcel_intel.domain.convergence import (
    CONVERGENCE_ROW_SOURCES,
    ConvergenceStretch,
    build_convergence_table,
)
from parcel_intel.domain.indicio_images import build_indicio_images
from parcel_intel.domain.indicio_stretches import (
    STRETCH_MIN_LENGTH_M,
    IndicioStretch,
    IndicioStretches,
    PieceMapping,
    stretch_id,
)
from parcel_intel.domain.piece_withdrawal import (
    WITHDRAWAL_SLIVER_M,
    IndicioWithdrawal,
    PieceWithdrawal,
    piece_withdrawal,
    remaining_shape,
    remaining_stretches,
)
from parcel_intel.domain.planning_stretch import (
    PlanningContextCategory,
    StretchPlanning,
    stretch_planning,
    stretch_planning_unavailable,
)
from parcel_intel.domain.published_stretches import public_stretch_id
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _publish_argv,
    _run,
    _snapshot,
    pipeline,
    published,
)
from tests.convergence_support import (
    comparison_for,
    empty_coverages,
    line,
    stretch,
)
from tests.indicio_publication_support import no_withdrawal_signal_reports
from tests.km_support import k0, pairs
from tests.site.paginas import problemas_validacion

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
C = PlanningContextCategory
RETIRAN = (
    C.PARCELACION_CATALOGADA,
    C.SUELO_URBANO,
    C.SUELO_URBANIZABLE_SECTORIZADO,
    C.SUELO_URBANIZABLE_SIN_PRECISAR,
)
NO_RETIRAN = (C.SUELO_URBANIZABLE_NO_SECTORIZADO, C.NO_URBANIZABLE, C.SIN_CLASIFICAR)

# Del escenario de #459 (tramos de la Vereda de la Mesa y de las vías de Colmenar). Prefijos de
# `record_id` con el criterio `discrepancia_trazados@5` (#1033; con `@4` eran a2b8d4, 33f20c y
# 5c05b6): el criterio entra en el hash, así que cambian con cada versión.
SOLAPE = "ff3c2c"  # con eje, dos tramos y cuatro trozos; el trozo 1 cubre el final del primero
SIN_EJE = "2f6515"  # SINTÉTICO (escenario de #459, #792): sin eje (vía no pecuaria), tres trozos
UN_TROZO = "ca87c2"  # con eje, un trozo y un tramo

Change = tuple[str, int, str]  # (prefijo del record_id, trozo, señal)


# --- Utilidades -----------------------------------------------------------------------------


def _record(pipeline: dict[str, Path], prefix: str) -> str:  # noqa: F811
    file = JsonIndicioStretchReader(pipeline["tramos"]).get_stretches(INE)
    assert file is not None
    found = [i.record_id for i in file.indicios if i.record_id.startswith(prefix)]
    assert len(found) == 1, prefix
    return found[0]


def _entry(pipeline: dict[str, Path], prefix: str) -> IndicioStretches:  # noqa: F811
    file = JsonIndicioStretchReader(pipeline["tramos"]).get_stretches(INE)
    assert file is not None
    return next(i for i in file.indicios if i.record_id.startswith(prefix))


def _signals(
    pipeline: dict[str, Path],  # noqa: F811
    dest: Path,
    changes: list[Change],
    every: str | None = None,
) -> Path:
    """Señales sintéticas de todos los indicios en `dest`, con `changes`: la señal `si`
    (zona edificada), `sin_datos_ze`, `sin_datos_pl` o el valor de una categoría de planeamiento
    (predominante en todo el trozo). `every` aplica la señal a todos los trozos."""
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    sha = FilePlanningLayerDigest(pipeline["derived"] / "planeamiento").sha256(INE)
    built, planning = no_withdrawal_signal_reports(internal, sha)
    wanted = {(prefix, k): signal for prefix, k, signal in changes}

    def signal_of(record_id: str, k: int) -> str | None:
        if every is not None:
            return every
        return next((s for (p, j), s in wanted.items() if record_id.startswith(p) and j == k), None)

    built_items: list[StretchBuiltZone] = []
    for item in built.stretches:
        signal = signal_of(item.record_id, item.piece_index)
        length = item.assessment.length_m
        if signal == "si":
            item = replace(item, assessment=BuiltZoneAssessment("si", length, 150.0, None))
        elif signal == "sin_datos_ze":
            item = replace(
                item, assessment=BuiltZoneAssessment("sin_datos", length, None, "tesela sin datos")
            )
        built_items.append(item)
    planning_items: list[StretchPlanning] = []
    for piece in planning.stretches:
        signal = signal_of(piece.record_id, piece.piece_index)
        if signal == "sin_datos_pl":
            piece = stretch_planning_unavailable(
                piece.record_id, piece.piece_index, piece.length_m, "sin capa"
            )
        elif signal is not None and signal in {c.value for c in C} and signal != "sin_clasificar":
            piece = stretch_planning(
                piece.record_id, piece.piece_index, piece.length_m, {C(signal): piece.length_m}
            )
        planning_items.append(piece)
    JsonBuiltZoneWriter(dest / "zona_edificada").write(replace(built, stretches=tuple(built_items)))
    JsonPlanningStretchWriter(dest / "planeamiento_trozos").write(
        replace(planning, stretches=tuple(planning_items))
    )
    return dest


def _publish(
    pipeline: dict[str, Path],  # noqa: F811
    site: Path,
    signals: Path,
    **changes: Path,
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    argv = _publish_argv(
        pipeline,
        site,
        zona_edificada=signals / "zona_edificada",
        planeamiento_trozos=signals / "planeamiento_trozos",
        **changes,
    )
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = _run(argv)
    return code, out.getvalue(), err.getvalue()


def _features(site: Path) -> list[dict[str, Any]]:
    document = _load(site / "discrepancias" / f"{INE}.geojson")
    features: list[dict[str, Any]] = document["features"]
    return features


def _sidecar(site: Path) -> dict[str, Any]:
    sidecar: dict[str, Any] = _load(site / "discrepancias" / f"{INE}.geojson.procedencia.json")
    return sidecar


def _of(features: list[dict[str, Any]], public_id: str) -> list[dict[str, Any]]:
    return [f for f in features if f["properties"]["indicio"] == public_id]


def _km_m(feature: dict[str, Any]) -> tuple[float, float]:
    tramo = feature["properties"]["tramo"]
    return tramo["km_inicio"] * 1000, tramo["km_fin"] * 1000


@pytest.fixture(scope="module")
def cut(pipeline: dict[str, Path], tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:  # noqa: F811
    """Publicación con el trozo 1 de SOLAPE en suelo urbano, el trozo 0 de SIN_EJE en zona
    edificada y el único trozo de UN_TROZO en parcelación catalogada."""
    base = tmp_path_factory.mktemp("h416-cut")
    signals = _signals(
        pipeline,
        base / "senales",
        [
            (SOLAPE, 1, "suelo_urbano"),
            (SIN_EJE, 0, "si"),
            (UN_TROZO, 0, "parcelacion_catalogada"),
        ],
    )
    before = {
        name: _snapshot(path)
        for name, path in (
            ("interno", pipeline["interno"]),
            ("tramos", pipeline["tramos"]),
            ("senales", signals),
        )
    }
    code, out, err = _publish(pipeline, base / "site", signals)
    assert code == 0, err
    return {"site": base / "site", "out": out, "err": err, "before": before, "signals": signals}


# --- Criterios ------------------------------------------------------------------------------


def test_ca1_trozo_urbano_o_edificado_no_sale(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA1. Dado un trozo con `zona_edificada = si`, o cuya categoría predominante de planeamiento es `parcelacion_catalogada`, `suelo_urbano`, `suelo_urbanizable_sectorizado` o `suelo_urbanizable_sin_precisar`, cuando se ejecuta `publicar-discrepancias`, entonces ese trozo no sale en la geometría del indicio publicado. Si la categoría predominante es `suelo_urbanizable_no_sectorizado`, `no_urbanizable` o `sin_clasificar`, el trozo sí sale."""
    record = "0" * 16

    def decide(mark: str, category: C) -> PieceWithdrawal:
        run = 150.0 if mark == "si" else 0.0
        built = StretchBuiltZone(record, 0, BuiltZoneAssessment(mark, 200.0, run, None))  # type: ignore[arg-type]
        return piece_withdrawal(built, stretch_planning(record, 0, 200.0, {category: 200.0}))

    for category in RETIRAN:
        assert decide("no", category).reason is not None, category
    for category in NO_RETIRAN:
        if category is C.SIN_CLASIFICAR:  # es el resto: ningún metro dentro de un polígono
            built = StretchBuiltZone(record, 0, BuiltZoneAssessment("no", 200.0, 0.0, None))
            assert piece_withdrawal(built, stretch_planning(record, 0, 200.0, {})).reason is None
            continue
        assert decide("no", category).reason is None, category
        assert decide("si", category).reason == "zona_edificada", category
    assert decide("si", C.PARCELACION_CATALOGADA).reason == "parcelacion_catalogada"
    assert decide("si", C.SUELO_URBANO).reason == "zona_edificada"  # orden de motivos

    # Por la CLI: el trozo retirado no sale; el resto sí.
    ids = published["ids"]
    features = _features(cut["site"])
    assert _of(features, ids[_record(pipeline, UN_TROZO)]) == []
    entry = _entry(pipeline, SOLAPE)
    (r0, r1) = pairs(entry.pieces[1].km_intervals)[0]
    solape = _of(features, ids[entry.record_id])
    assert solape
    for feature in solape:
        start, end = _km_m(feature)
        assert end <= r0 + 1 or start >= r1 - 1, (start, end)
    # Una señal que no retira (no sectorizado, no urbanizable) deja el indicio como estaba.
    signals = _signals(
        pipeline,
        cut["site"].parent / "no_retiran",
        [(SOLAPE, 1, "suelo_urbanizable_no_sectorizado"), (UN_TROZO, 0, "no_urbanizable")],
    )
    code, _, err = _publish(pipeline, cut["site"].parent / "site_no", signals)
    assert code == 0, err
    assert _features(cut["site"].parent / "site_no") == published["document"]["features"]


def test_ca2_recortado_solo_con_lo_que_queda(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA2. Dado un indicio con trozos retirados y otros que quedan, entonces el indicio publicado conserva solo los que quedan, con su longitud recalculada y su ficha coherente (sin contar lo retirado). `convergencia` (#316) y las imágenes «antes y ahora» se calculan sobre lo publicado: ninguna ventana que solo cubre lo retirado sale en la tabla ni en la ficha."""
    ids = published["ids"]
    entry = _entry(pipeline, SOLAPE)
    after = _of(_features(cut["site"]), ids[entry.record_id])
    before = _of(published["document"]["features"], ids[entry.record_id])
    total = sum(f["properties"]["tramo"]["longitud_m"] for f in after)
    assert total < sum(f["properties"]["tramo"]["longitud_m"] for f in before)
    for feature in after:
        tramo = feature["properties"]["tramo"]
        start, end = _km_m(feature)
        assert tramo["longitud_m"] == round(end - start)
        assert tramo["muy_corto"] == (tramo["longitud_m"] < STRETCH_MIN_LENGTH_M)
        assert feature["properties"]["texto"] == before[0]["properties"]["texto"]

    # Sintético: la tabla y la ventana de un tramo recortado solo miran lo que queda.
    axis = line((0, 0), (1200, 0))
    comparison = comparison_for(axis)
    assert len(comparison.windows) > 1
    kept = line((0, 0), (300, 0))
    full = build_convergence_table(
        stretch(axis), CONVERGENCE_ROW_SOURCES, {}, empty_coverages(), comparison
    )
    measured = build_convergence_table(
        ConvergenceStretch("0123456789abcdef", INE, stretch(axis).origin, axis, selection=kept),
        CONVERGENCE_ROW_SOURCES,
        {},
        empty_coverages(),
        comparison,
    )
    slots = {slot.name for slot in COMPARISON_SLOTS}

    def links(table: Any) -> set[str]:
        return {
            link
            for row in table.rows
            if row.source_key.removeprefix("ortofoto:") in slots
            for link in row.links
        }

    touching = {
        image.url
        for index, window in enumerate(comparison.windows)
        if index == 0
        for image in (i.provenance for i in window.images)
    }
    assert links(measured) and links(measured) <= links(full)
    assert links(measured) == touching
    images = build_indicio_images(axis, comparison, kept)
    assert images.window is not None
    assert {i.url for i in images.window.images} <= touching


def test_ca3_todo_retirado_coleccion_vacia(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA3. Dado un indicio cuyos trozos se retiran todos, entonces no se publica ninguna feature de él. El resumen cuenta cuántos indicios y trozos se retiraron y por qué motivo (zona edificada, parcelación catalogada, urbano, urbanizable), sin ids de Catastro. Si se retiran todos los indicios de un municipio, se publica una colección vacía con su `.procedencia.json`. No cuenta como municipio «sin indicios publicables», que dejaría publicado el fichero anterior."""
    site = tmp_path / "site"
    shutil.copytree(published["site"], site)  # el fichero anterior ya publicado
    signals = _signals(pipeline, tmp_path / "senales", [], every="suelo_urbano")
    code, out, err = _publish(pipeline, site, signals)
    assert code == 0, err
    assert _features(site) == []
    sidecar = _sidecar(site)
    count = sidecar["retirada"]["recuento"]
    assert count["indicios_retirados"] == len(published["ids"])
    assert count["trozos_por_motivo"]["suelo_urbano"] > 0
    assert "sin indicios publicables" not in out
    line_ = next(x for x in out.splitlines() if ": retirada:" in x)
    assert f"{len(published['ids'])} indicios enteros" in line_
    for reason in ("zona_edificada", "parcelacion_catalogada", "suelo_urbano", "suelo_urbanizable"):
        assert reason in line_
    # Sin entrada en el índice, y el índice sigue leyéndose (otros publicadores).
    index = _load(site / "indice.json")
    assert "discrepancias" not in json.dumps(index) or INE not in json.dumps(index)
    # Un indicio retirado entero desaparece y los demás se quedan (sufijos estables).
    one = _signals(pipeline, tmp_path / "uno", [(UN_TROZO, 0, "si")])
    code, out, err = _publish(pipeline, tmp_path / "site_uno", one)
    assert code == 0, err
    features = _features(tmp_path / "site_uno")
    gone = published["ids"][_record(pipeline, UN_TROZO)]
    assert _of(features, gone) == []
    assert {f["id"] for f in features} == {
        f["id"] for f in published["document"]["features"] if f["properties"]["indicio"] != gone
    }
    assert "1 indicios enteros" in out and "zona_edificada 1" in out


def test_ca4_sin_datos_no_retira_y_avisa(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA4. Dado un trozo con `sin_datos` en la marca de zona edificada o en el planeamiento, entonces esa señal no lo retira (la otra sí puede retirarlo). El resumen lo cuenta aparte y avisa en stderr. No falla."""
    signals = _signals(
        pipeline,
        tmp_path / "senales",
        [(SOLAPE, 0, "sin_datos_ze"), (SOLAPE, 2, "sin_datos_pl"), (UN_TROZO, 0, "sin_datos_ze")],
    )
    # UN_TROZO: zona edificada sin datos, pero el planeamiento lo retira.
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    record = _record(pipeline, UN_TROZO)
    planning_path = signals / "planeamiento_trozos" / f"{INE}.json"
    document = _load(planning_path)
    assert internal.municipality_code == INE
    code, out, err = _publish(pipeline, tmp_path / "site", signals)
    assert code == 0, err
    assert _features(tmp_path / "site") == published["document"]["features"]
    assert "sin datos: zona edificada 2, planeamiento 1" in out
    assert f"AVISO {INE}:" in err
    count = _sidecar(tmp_path / "site")["retirada"]["recuento"]
    assert count["trozos_sin_datos"] == {"zona_edificada": 2, "planeamiento": 1}
    # La otra señal sí retira.
    for piece in document["trozos"]:
        if piece["indicio"] == record:
            piece["metros"] = {
                **piece["metros"],
                "sin_clasificar": 0.0,
                "suelo_urbano": piece["longitud_m"],
            }
            piece["predominante"] = "suelo_urbano"
    planning_path.write_text(json.dumps(document), encoding="utf-8")
    code, out, err = _publish(pipeline, tmp_path / "site2", signals)
    assert code == 0, err
    assert _of(_features(tmp_path / "site2"), published["ids"][record]) == []


def test_ca5_nada_en_el_lugar_de_lo_retirado(
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA5. (Movido a #730: el texto de qué comprobar, en la ficha de la vía pecuaria.) Esta historia no publica ninguna geometría ni texto en el lugar de lo retirado."""
    features = _features(cut["site"])
    before_keys = {k for f in published["document"]["features"] for k in f["properties"]}
    assert {k for f in features for k in f["properties"]} <= before_keys
    document = _load(cut["site"] / "discrepancias" / f"{INE}.geojson")
    # #730: con la marca de sus textos vigente, la colección gana `contexto_retirado` (textos por
    # vía, sin km, metros ni ids: lo comprueba #730 CA1). Nada más cambia en las propiedades.
    extra = set(document["properties"]) - set(published["document"]["properties"])
    assert extra <= {"contexto_retirado"}
    assert set(published["document"]["properties"]) <= set(document["properties"])
    assert len(features) <= len(published["document"]["features"]) + 1
    for feature in features:
        assert feature["geometry"]["type"] in (
            "LineString",
            "MultiLineString",
            "Polygon",
            "MultiPolygon",
        )


def test_ca6_bloque_retirada_en_la_procedencia(
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA6. Dado el `.procedencia.json`, entonces lleva el bloque `retirada`. Contiene la política, los umbrales con su nota «valores iniciales no validados» (zona edificada a 25 m con 100 m seguidos, ADR 0084 §6, que corrige los 10 m del texto anterior; residuo de 25 m), los métodos de las dos señales, la procedencia de la capa de planeamiento con su sha256, el origen y la licencia de las construcciones (sin URLs de teselas) y los recuentos de retirados. Ninguna geometría de Catastro ni de la zona de planeamiento sale en `site/`."""
    block = _sidecar(cut["site"])["retirada"]
    assert set(block) == set(WITHDRAWAL_SIDECAR_KEYS)
    assert set(block["recuento"]) == set(WITHDRAWAL_COUNT_KEYS)
    assert block["metodo"] == "retirada_trozos@4"  # #706, #844, #1007
    assert "zona edificada" in block["politica"] and "suelo urbano" in block["politica"]
    umbrales = block["umbrales"]
    assert umbrales["zona_edificada_distancia_m"] == 25.0
    assert umbrales["zona_edificada_longitud_minima_m"] == 100.0
    assert umbrales["residuo_m"] == WITHDRAWAL_SLIVER_M == 25.0
    assert umbrales["nota"] == "valores iniciales no validados"
    assert block["metodos_senales"]["zona_edificada"] == "zona_edificada@2"
    assert block["metodos_senales"]["planeamiento"] == "planeamiento_trozo@2"  # #706
    construcciones = block["construcciones"]
    assert construcciones["fuentes"] == [
        {"origen": "catastro_inspire_bu", "licencia": "Catastro INSPIRE (sintética)"}
    ]
    text = json.dumps(block)
    assert "example.invalid/wfsBU" not in text and "http" not in json.dumps(construcciones)
    count = block["recuento"]
    assert count["indicios_retirados"] == 1 and count["indicios_recortados"] == 2
    assert count["trozos_por_motivo"] == {
        "parcelacion_catalogada": 1,
        "zona_edificada": 1,
        "suelo_urbano": 1,
        "suelo_urbanizable": 0,
    }
    # Sin ids internos ni geometría de las señales en site/.
    for content in _snapshot(cut["site"]).values():
        assert b"Catastro INSPIRE (sint" not in content or b"retirada" in content
        assert b"metros_continuos_max_m" not in content and b"predominante" not in content


def test_ca7_interno_intacto(pipeline: dict[str, Path], cut: dict[str, Any]) -> None:  # noqa: F811
    """CA7. Dado el informe interno, entonces conserva el indicio completo con todos los trozos y sus marcas. Ni `discrepancias`, ni `zona-edificada`, ni `planeamiento-trozos`, ni `tramos-indicio` cambian sus ficheros."""
    assert _snapshot(pipeline["interno"]) == cut["before"]["interno"]
    assert _snapshot(pipeline["tramos"]) == cut["before"]["tramos"]
    assert _snapshot(cut["signals"]) == cut["before"]["senales"]
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    assert any(r.record_id.startswith(UN_TROZO) for r in internal.records)
    marks = _load(cut["signals"] / "zona_edificada" / f"{INE}.json")["trozos"]
    assert any(m["indicio"].startswith(SIN_EJE) and m["zona_edificada"] == "si" for m in marks)


def test_ca8_kit_solo_lo_publicado(
    pipeline: dict[str, Path],  # noqa: F811
    cut: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA8. Dado el kit de campo (`publicar-kit-campo` y `publicar-kit-campo-qfield`), entonces exporta solo lo publicado: los trozos retirados no salen, y una colección vacía no lo hace fallar."""
    for name, site in (("recortado", cut["site"]), ("vacio", None)):
        if site is None:
            site = tmp_path / "vacio_site"
            signals = _signals(pipeline, tmp_path / "vacio", [], every="si")
            code, _, err = _publish(pipeline, site, signals)
            assert code == 0, err
            assert _features(site) == []
        salida = tmp_path / f"kit_{name}"
        common = ["--municipio", INE, "--entrada", str(site), "--salida", str(salida)]
        capsys.readouterr()
        assert _run(["publicar-kit-campo", *common]) == 0, capsys.readouterr().err
        assert _run(["publicar-kit-campo-qfield", *common]) == 0, capsys.readouterr().err
        kit = _snapshot(salida / "kit" / INE)
        gpx = b"".join(content for path, content in kit.items() if path.endswith(".gpx"))
        assert gpx.count(b"<trk>") == len(_features(site))


@pytest.mark.integration
def test_ca9_datos_reales_colmenar_y_aranjuez() -> None:
    """CA9. [integración, pendiente-local] Con los datos reales de Colmenar, `b51a5678a4bb1b67` ya no cruza ninguna construcción de la caché en lo publicado, y de `70c67d8a76453f80` solo quedan los trozos rurales. Con Aranjuez se anota en la PR, sin que bloquee, cuántos metros de lo publicado caen todavía dentro de `suelo_urbano` y de urbanizable sectorizado o sin precisar (la regla de CA1 es por categoría predominante del trozo). Las cifras van en `REGISTRY.md`, agregadas y sin ids."""
    registry = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    assert "Retirada de trozos (#416" in registry
    block = registry.split("Retirada de trozos (#416", 1)[1][:3000]
    assert "Colmenar" in block and "Aranjuez" in block
    assert "b51a5678a4bb1b67" not in block and "70c67d8a76453f80" not in block


def _synthetic_entry() -> IndicioStretches:
    """Un indicio con eje de un tramo [0, 1000] y tres trozos: [0, 400], [400, 600] y
    [600, 1000] (km del eje)."""
    line_ = ((0.0, 0.0), (1000.0, 0.0))
    original = IndicioStretch(
        stretch_id("a" * 16, "vp-2804399", 0.0, 1000.0),
        0.0,
        1000.0,
        1000.0,
        False,
        INE,
        (INE,),
        line_,
    )
    pieces = tuple(
        PieceMapping(k, b - a, original.stretch_id, (), None, k0((a, b)))
        for k, (a, b) in enumerate(((0.0, 400.0), (400.0, 600.0), (600.0, 1000.0)))
    )
    return IndicioStretches(
        "a" * 16, "SOLAPE", "ign_red_transporte", "vp-2804399", None, None, (original,), pieces
    )


def _withdrawal(*withdrawn: int, n: int = 3) -> IndicioWithdrawal:
    return IndicioWithdrawal(
        "a" * 16,
        tuple(
            PieceWithdrawal(k, 100.0, "suelo_urbano" if k in withdrawn else None, False, False)
            for k in range(n)
        ),
    )


def test_ca10_tramo_partido_con_ids_nuevos(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA10. Dado un tramo con eje (ADR 0097) sobre cuyo km central proyecta un trozo retirado, entonces se publica partido en las partes que no se solapan con lo retirado. Cada parte lleva su km, su longitud, `muy_corto` y su id público (`tramo_publico@1` con los km nuevos), y su línea es el trozo de la línea del tramo original. `ids_anteriores` añade el id público del tramo original, así que un enlace antiguo abre la primera parte."""
    entry = _synthetic_entry()
    parts = remaining_stretches(entry, _withdrawal(1))
    assert [(p.stretch.km_start, p.stretch.km_end) for p in parts] == [
        (0.0, 400.0),
        (600.0, 1000.0),
    ]
    for part in parts:
        assert part.original is entry.stretches[0]
        assert part.stretch.length_m == part.stretch.km_end - part.stretch.km_start
        assert part.stretch.too_short is False
        assert part.stretch.line == ((part.stretch.km_start, 0.0), (part.stretch.km_end, 0.0))
        assert part.stretch.stretch_id == stretch_id(
            "a" * 16, "vp-2804399", part.stretch.km_start, part.stretch.km_end
        )
    # Por la CLI: el primer tramo de SOLAPE se recorta y su id antiguo queda en ids_anteriores.
    ids = published["ids"]
    record = _record(pipeline, SOLAPE)
    public = ids[record]
    before = _of(published["document"]["features"], public)
    after = _of(_features(cut["site"]), public)
    old_ids = {f["id"] for f in before}
    new_ids = {f["id"] for f in after}
    changed = new_ids - old_ids
    assert len(changed) == 1
    feature = next(f for f in after if f["id"] in changed)
    start, end = _km_m(feature)
    assert feature["id"] == public_stretch_id(public, "vp-2804303", round(start), round(end))
    original = next(f for f in before if f["id"] not in new_ids)
    assert original["id"] in feature["properties"]["ids_anteriores"]
    assert feature["properties"]["ids_anteriores"][0] == public


def test_ca11_sin_eje_multilinea_de_lo_que_queda(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    cut: dict[str, Any],
) -> None:
    """CA11. Dado un indicio sin eje (ADR 0097 §1) con algún trozo retirado, entonces su geometría publicada es la MultiLineString de los trozos que quedan (el pseudo-eje si era una franja), no su zona."""
    public = published["ids"][_record(pipeline, SIN_EJE)]
    [feature] = _of(_features(cut["site"]), public)
    assert feature["geometry"]["type"] == "MultiLineString"
    assert len(feature["geometry"]["coordinates"]) == 2  # trozos 1 y 2 de 3
    [before] = _of(published["document"]["features"], public)
    assert (
        before["geometry"]["type"] != "MultiLineString"
        or len(before["geometry"]["coordinates"]) == 3
    )
    # Sintético: una franja da su pseudo-eje sin los trozos retirados; nada retirado, la zona.
    zone = line((0, 0), (100, 0))
    assert remaining_shape(zone, _withdrawal(n=1)) is zone
    assert remaining_shape(zone, _withdrawal(0, n=1)) is None


def test_ca12_residuo_menor_de_25_m(cut: dict[str, Any]) -> None:
    """CA12. Dada una parte de tramo que queda de menos de 25 m y toca lo retirado, entonces se retira también y se cuenta como `residuos_retirados`."""
    entry = _synthetic_entry()
    narrow = replace(
        entry,
        pieces=(
            replace(
                entry.pieces[0],
                km_intervals=k0(
                    (0.0, 980.0),
                ),
            ),
            replace(
                entry.pieces[1],
                km_intervals=k0(
                    (980.0, 1000.0),
                ),
            ),
            replace(
                entry.pieces[2],
                km_intervals=k0(
                    (0.0, 990.0),
                ),
            ),
        ),
    )
    # Lo que queda tras quitar [0, 980]: [980, 1000] de 20 m, que toca lo retirado.
    assert remaining_stretches(narrow, _withdrawal(0, 2)) == ()
    parts = remaining_stretches(narrow, _withdrawal(1))
    assert [(p.stretch.km_start, p.stretch.km_end) for p in parts] == [(0.0, 980.0)]
    # Una parte de 25 m exactos se queda (estricto).
    exact = replace(
        narrow,
        pieces=(
            replace(
                narrow.pieces[0],
                km_intervals=k0(
                    (0.0, 975.0),
                ),
            ),
            replace(
                narrow.pieces[1],
                km_intervals=k0(
                    (975.0, 1000.0),
                ),
            ),
            replace(
                narrow.pieces[2],
                km_intervals=k0(
                    (0.0, 970.0),
                ),
            ),
        ),
    )
    kept = remaining_stretches(exact, _withdrawal(0, 2))
    assert [(p.stretch.km_start, p.stretch.km_end) for p in kept] == [(975.0, 1000.0)]
    # Por la CLI: el final de 0,99 m del primer tramo de SOLAPE es un residuo.
    assert _sidecar(cut["site"])["retirada"]["recuento"]["residuos_retirados"] >= 1


def test_ca13_sin_retirada_byte_a_byte(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    cut: dict[str, Any],
    tmp_path: Path,
) -> None:
    """CA13. Dado un indicio sin ningún trozo retirado, entonces su feature o sus tramos salen byte a byte iguales que sin esta historia (mismo id, geometría, tabla e imágenes)."""
    touched = {
        published["ids"][_record(pipeline, prefix)] for prefix in (SOLAPE, SIN_EJE, UN_TROZO)
    }
    before = {
        f["id"]: json.dumps(f, sort_keys=True)
        for f in published["document"]["features"]
        if f["properties"]["indicio"] not in touched
    }
    after = {
        f["id"]: json.dumps(f, sort_keys=True)
        for f in _features(cut["site"])
        if f["properties"]["indicio"] not in touched
    }
    assert before and after == before
    # El segundo tramo de SOLAPE no toca lo retirado: sale igual.
    public = published["ids"][_record(pipeline, SOLAPE)]
    second = {
        f["id"]: json.dumps(f, sort_keys=True)
        for f in _of(published["document"]["features"], public)
    }
    assert any(
        second.get(f["id"]) == json.dumps(f, sort_keys=True)
        for f in _of(_features(cut["site"]), public)
    )
    # Sin el caso de uso de #416 (como antes de esta historia), la misma capa sin `retirada`.
    real = publish_discrepancies.PublishDiscrepanciesUseCase.__init__
    site = tmp_path / "sin_416"

    def without(self: Any, *args: Any, **kwargs: Any) -> None:
        kwargs["withdrawals"] = None
        real(self, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(publish_discrepancies.PublishDiscrepanciesUseCase, "__init__", without)
        code, _, err = _publish(pipeline, site, _signals(pipeline, tmp_path / "s", []))
    assert code == 0, err
    assert _load(site / "discrepancias" / f"{INE}.geojson") == published["document"]
    assert "retirada" not in _sidecar(site) and "retirada" in published["sidecar"]


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("sin_zona", "sin fichero de zona edificada; ejecuta zona-edificada"),
        ("zona_ilegible", "fichero de zona edificada no válido; vuelve a ejecutar zona-edificada"),
        ("zona_metodo", "fichero de zona edificada de otro método"),
        ("zona_municipio", "el fichero de zona edificada no corresponde al informe"),
        ("zona_criterio", "el fichero de zona edificada no corresponde al informe"),
        ("zona_falta_indicio", "el fichero de zona edificada no corresponde al informe"),
        ("zona_trozos", "el fichero de zona edificada no corresponde al informe"),
        ("zona_longitud", "el fichero de zona edificada no corresponde al informe"),
        ("sin_planeamiento", "sin fichero de planeamiento por trozo; ejecuta planeamiento-trozos"),
        ("planeamiento_metodo", "fichero de planeamiento por trozo de otro método"),
        ("planeamiento_longitud", "el fichero de planeamiento por trozo no corresponde al informe"),
        ("planeamiento_sha", "la capa de planeamiento ha cambiado desde planeamiento-trozos"),
        ("los_dos", "zona edificada"),
    ],
)
def test_ca14_ficheros_de_senal_todo_o_nada(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    case: str,
    expected: str,
) -> None:
    """CA14. Dado el fichero de zona edificada o el de planeamiento por trozo ausente, de otro método, de otro municipio o criterio, sin algún indicio publicado, con otro número de trozos o con otra longitud de trozo (a 0,01 m), o, en el de planeamiento, con un sha256 de capa distinto del de la capa derivada de hoy, entonces el municipio falla todo o nada. El motivo es fijo, sin ids, y manda a `zona-edificada` o a `planeamiento-trozos`. Orden de los fallos: #94 → interno → tramos → zona edificada → planeamiento por trozo → tabla → imágenes → estado jurídico → callejero → planeamiento."""
    signals = _signals(pipeline, tmp_path / "senales", [])
    zona = signals / "zona_edificada" / f"{INE}.json"
    plan = signals / "planeamiento_trozos" / f"{INE}.json"

    def edit(path: Path, change: Any) -> None:
        document = _load(path)
        change(document)
        path.write_text(json.dumps(document), encoding="utf-8")

    first = _record(pipeline, SOLAPE)
    if case in ("sin_zona", "los_dos"):
        zona.unlink()
    if case == "los_dos":
        plan.unlink()
    edits: Mapping[str, tuple[Path, Any]] = {
        "zona_metodo": (zona, lambda d: d.update(metodo="zona_edificada@1")),
        "zona_municipio": (zona, lambda d: d.update(municipio="28045")),
        "zona_criterio": (zona, lambda d: d["informe_discrepancias"].update(criterio="otro@1")),
        "zona_falta_indicio": (
            zona,
            lambda d: d.update(trozos=[t for t in d["trozos"] if t["indicio"] != first]),
        ),
        "zona_trozos": (
            zona,
            lambda d: d.update(
                trozos=[t for t in d["trozos"] if not (t["indicio"] == first and t["trozo"] == 3)]
            ),
        ),
        "zona_longitud": (
            zona,
            lambda d: next(t for t in d["trozos"] if t["indicio"] == first).update(
                longitud_m=next(t for t in d["trozos"] if t["indicio"] == first)["longitud_m"]
                + 0.02
            ),
        ),
        "planeamiento_metodo": (plan, lambda d: d.update(metodo="planeamiento_trozo@0")),
        "planeamiento_longitud": (
            plan,
            lambda d: next(t for t in d["trozos"] if t["indicio"] == first).update(
                longitud_m=next(t for t in d["trozos"] if t["indicio"] == first)["longitud_m"]
                - 0.02
            ),
        ),
        "planeamiento_sha": (
            plan,
            lambda d: d["capa_planeamiento"].update(
                estado="disponible",
                motivo=None,
                sha256="f" * 64,
                procedencia={
                    "fuente": "x",
                    "url": "https://example.invalid/x",
                    "fecha_descarga": "2026-12-01",
                    "licencia": None,
                    "redistribucion": "publicable",
                },
            ),
        ),
    }
    if case in edits:
        path, change = edits[case]
        edit(path, change)
    if case == "zona_ilegible":
        zona.write_text("{no es json", encoding="utf-8")
    if case == "sin_planeamiento":
        plan.unlink()
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, signals)
    assert code == 1
    assert f"ERROR {INE}: retirada de trozos: " in err
    assert expected in err
    assert ("zona-edificada" in err) or ("planeamiento-trozos" in err)
    assert first not in err and "ti-" not in err
    assert _snapshot(site) == {}
    # Orden: un fallo de tramos sale antes que el de la zona edificada.
    if case == "los_dos":
        code, _, err = _publish(pipeline, tmp_path / "site2", signals, tramos=tmp_path / "nada")
        assert code == 1 and "tramos de indicio" in err and "zona edificada" not in err
        source = Path(publish_discrepancies.__file__).read_text(encoding="utf-8")
        assert "tramos → zona edificada → planeamiento por trozo →" in source


def test_ca15_viñeta_en_metodologia_y_marca() -> None:
    """CA15. (Fundador, 2026-12-08.) La PR añade la viñeta «Los trozos en suelo urbano, urbanizable o edificado.» al apartado «Qué no señalamos» de `site/metodologia/`, con el texto aprobado en https://github.com/murcialito/paso-comun/issues/703#issuecomment-7529207684, y renueva la marca de `metodologia` en `curated/paginas/validaciones.json`. Esta PR la fusiona el fundador (toca `curated/`)."""
    html = (ROOT / "site" / "metodologia" / "index.html").read_text(encoding="utf-8")
    section = html.split("Qué no señalamos", 1)[1].split("</ul>", 1)[0]
    assert "<li>Los trozos en suelo urbano, urbanizable o edificado.</li>" in section
    marks = json.loads(
        (ROOT / "curated" / "paginas" / "validaciones.json").read_text(encoding="utf-8")
    )
    mark = marks["paginas"]["metodologia"]
    # #819 renovó la marca de la página entera con la aprobación del párrafo del SOLAPE, y #1076
    # con la de las viñetas del cruce y del desplazamiento corto (criterio @5).
    assert mark["comentario"].endswith(
        (
            "/issues/703#issuecomment-7529207684",
            "/issues/819#issuecomment-7783163821",
            "/issues/1076#issuecomment-8146045976",
        )
    )
    assert mark["fecha"] >= "2026-12-09"
    assert (
        problemas_validacion(ROOT / "site", ROOT / "curated" / "paginas" / "validaciones.json")
        == []
    )
