"""Sink de tramos a verificar (historias #170, #172 y #315). Publicaciones sintéticas de la
fixture."""

import dataclasses
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.published_layers import (
    GeoJsonPublishedCandidateSink,
    JsonMeasurementReportReader,
    PublishedLayerError,
)
from parcel_intel.domain.candidate_review import reconcile
from parcel_intel.domain.convergence import ConvergenceRow
from parcel_intel.domain.disappearance import (
    DISAPPEARANCE_TEXT,
    PublishedDisappearance,
    PublishedIntervalEnd,
)
from parcel_intel.domain.published_candidate import (
    CandidateLayerPublication,
    build_candidate_layer,
    summarize_measurement,
)
from parcel_intel.domain.published_convergence import PublishedConvergence
from tests.convergence_support import candidate_tables
from tests.fixtures.candidatos_publicar import generar
from tests.fixtures.candidatos_revision import generar as revision

URL = "https://example.invalid/repo"


def _publication() -> CandidateLayerPublication:
    reviews = CuratedCandidateReviewFiles(generar.DIRECTORY / "curated").reviews(generar.INE)
    state = reconcile(revision.report(), reviews)
    measurement = JsonMeasurementReportReader(generar.DIRECTORY / "medicion.json").get_measurement()
    summary = summarize_measurement(measurement, revision.report().method)
    manifest = JsonComparisonManifestReader(generar.DIRECTORY / "comparacion").get_manifest(
        generar.INE
    )
    assert manifest is not None
    tables, failures = candidate_tables(state.approved(), manifest)
    return build_candidate_layer(
        state, summary, "Colmenar de Oreja", manifest, tables, failures
    ).publication


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()
    }


def _with_label(publication: CandidateLayerPublication, label: str) -> CandidateLayerPublication:
    first, *rest = publication.content.items
    item = dataclasses.replace(first, card=dataclasses.replace(first.card, label=label))
    content = dataclasses.replace(publication.content, items=(item, *rest))
    return dataclasses.replace(publication, content=content)


def _with_interval(publication: CandidateLayerPublication) -> CandidateLayerPublication:
    block = PublishedDisappearance(
        policy="intervalo_desaparicion v1",
        from_year=2006,
        to_year=2017,
        text=DISAPPEARANCE_TEXT.format(A="2006", B="2017"),
        visible=PublishedIntervalEnd("2006", "2006-2011", "Obra derivada de A", ("https://a/1",)),
        not_visible=PublishedIntervalEnd(
            "2017", "2014-2020", "Obra derivada de B", ("https://b/1", "https://b/2")
        ),
    )
    first, *rest = publication.content.items
    item = dataclasses.replace(first, disappearance=block)
    content = dataclasses.replace(publication.content, items=(item, *rest))
    return dataclasses.replace(publication, content=content)


def test_revision_va_en_cada_tramo_y_el_recuento_en_la_coleccion_y_el_sidecar(
    tmp_path: Path,
) -> None:
    publication = _publication()
    (published,) = GeoJsonPublishedCandidateSink(tmp_path, URL).publish([publication])
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    sidecar = json.loads(
        (tmp_path / (published.path + ".procedencia.json")).read_text(encoding="utf-8")
    )
    assert {f["properties"]["revision"] for f in document["features"]} == {"simple"}
    total = len(document["features"])
    counts = {"revision_simple": total, "doble_revision": 0, "revision_desempate": 0}
    assert document["properties"]["revision"] == counts
    assert sidecar["revision"] == counts


def test_desaparicion_va_en_la_feature_y_con_su_bloque_en_la_procedencia(
    tmp_path: Path,
) -> None:
    (published,) = GeoJsonPublishedCandidateSink(tmp_path, URL).publish(
        [_with_interval(_publication())]
    )
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    properties = document["features"][0]["properties"]
    assert properties["desaparicion"]["no_visible"] == {
        "periodo": "2017",
        "franja": "2014-2020",
        "atribucion": "Obra derivada de B",
        "urls": ["https://b/1", "https://b/2"],
    }
    assert all("desaparicion" not in f["properties"] for f in document["features"][1:])
    sidecar = json.loads(
        (tmp_path / (published.path + ".procedencia.json")).read_text(encoding="utf-8")
    )
    assert sidecar["desaparicion"] == {
        "politica": "intervalo_desaparicion v1",
        "tramos_con_intervalo": 1,
        "observaciones": "a mano, en curated/candidatos/28043/observaciones.json",
    }


def test_sin_intervalo_ni_feature_ni_procedencia_llevan_el_bloque(tmp_path: Path) -> None:
    (published,) = GeoJsonPublishedCandidateSink(tmp_path, URL).publish([_publication()])
    assert "desaparicion" not in (tmp_path / published.path).read_text(encoding="utf-8")
    sidecar = (tmp_path / (published.path + ".procedencia.json")).read_text(encoding="utf-8")
    assert "desaparicion" not in sidecar


def test_los_ficheros_de_la_fixture_son_los_generados() -> None:
    for relative, text in generar.texts().items():
        assert (generar.DIRECTORY / relative).read_text(encoding="utf-8") == text, relative


def test_escribe_capa_procedencia_e_indice(tmp_path: Path) -> None:
    (published,) = GeoJsonPublishedCandidateSink(tmp_path, URL).publish([_publication()])
    assert published.path == "candidatos/28043.geojson"
    assert published.layer_id == "candidatos"
    assert not published.over_threshold
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    assert document["properties"]["procedencia"]["fuente"] == (
        "Paso Común, tramos por comprobar revisados por una persona"
    )
    assert document["properties"]["procedencia"]["licencia"] == "CC BY 4.0"
    sidecar = json.loads(
        (tmp_path / "candidatos" / "28043.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    assert sidecar["medicion"] == {
        "fecha": "2026-11-27",
        "conjunto": "validacion-v1",
        "metodo": "candidato_corte v1",
    }
    assert [s["origen"] for s in sidecar["fuentes"]] == [
        "catastro_wfs_cp (sintético)",
        "idem_vias_pecuarias (sintético)",
        *["pnoa-historico"] * 4,  # un vuelo publicado por entrada (#172)
    ]
    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    assert index["municipios"][0]["capas"] == {"candidatos": "candidatos/28043.geojson"}


def test_umbral_de_peso(tmp_path: Path) -> None:
    """#172 (ADR 0049 §7): por encima del umbral, falla sin escribir nada."""
    with pytest.raises(PublishedLayerError, match="por encima del umbral de 100"):
        GeoJsonPublishedCandidateSink(tmp_path, URL, 100).publish([_publication()])
    assert _snapshot(tmp_path) == {}


def test_imagenes_y_procedencia_de_los_vuelos(tmp_path: Path) -> None:
    GeoJsonPublishedCandidateSink(tmp_path, URL).publish([_publication()])
    document = json.loads((tmp_path / "candidatos" / "28043.geojson").read_text(encoding="utf-8"))
    for feature in document["features"]:
        for window in feature["properties"]["imagenes_comparacion"]:
            assert [i["franja"] for i in window["imagenes"]] == [
                "1997-2003",
                "2006-2011",
                "2014-2020",
                "reciente",
            ]
    sidecar = json.loads(
        (tmp_path / "candidatos" / "28043.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    assert sidecar["imagenes_comparacion"]["alojadas_en_el_sitio"] is False
    assert [s["origen"] for s in sidecar["fuentes"]].count("pnoa-historico") == 4


def test_sin_publicaciones_no_escribe(tmp_path: Path) -> None:
    assert GeoJsonPublishedCandidateSink(tmp_path, URL).publish([]) == ()
    assert _snapshot(tmp_path) == {}


@pytest.mark.parametrize(
    "leak",
    [revision.CATASTRO_TRAIL_ID, "https://x.invalid/?refcat=1", "parece ilegal", "su propietario"],
)
def test_ultima_barrera_no_escribe_nada(tmp_path: Path, leak: str) -> None:
    with pytest.raises(PublishedLayerError):
        GeoJsonPublishedCandidateSink(tmp_path, URL).publish([_with_label(_publication(), leak)])
    assert _snapshot(tmp_path) == {}


def test_nombre_distinto_del_de_otras_capas_falla_sin_escribir(tmp_path: Path) -> None:
    sink = GeoJsonPublishedCandidateSink(tmp_path, URL)
    sink.publish([_publication()])
    before = _snapshot(tmp_path)
    (tmp_path / "discrepancias").mkdir()
    other = json.loads((tmp_path / "candidatos" / "28043.geojson").read_text(encoding="utf-8"))
    other["properties"]["nombre_municipio"] = "Otro nombre"
    (tmp_path / "discrepancias" / "28043.geojson").write_text(json.dumps(other), encoding="utf-8")
    with pytest.raises(PublishedLayerError):
        sink.publish([_publication()])
    after = _snapshot(tmp_path)
    after.pop("discrepancias/28043.geojson")
    assert after == before


def _with_convergence(
    publication: CandidateLayerPublication, **changes: object
) -> CandidateLayerPublication:
    first, *rest = publication.content.items
    convergence: PublishedConvergence = dataclasses.replace(first.convergence, **changes)  # type: ignore[arg-type]
    item = dataclasses.replace(first, convergence=convergence)
    content = dataclasses.replace(publication.content, items=(item, *rest))
    return dataclasses.replace(publication, content=content)


def test_cada_tramo_lleva_su_tabla_y_la_procedencia_su_bloque(tmp_path: Path) -> None:
    """#315: `convergencia` en cada feature y en el .procedencia.json, sin ids."""
    GeoJsonPublishedCandidateSink(tmp_path, URL).publish([_publication()])
    document = json.loads((tmp_path / "candidatos" / "28043.geojson").read_text(encoding="utf-8"))
    for feature in document["features"]:
        table = feature["properties"]["convergencia"]
        assert set(table) == {"titulo", "filas", "imagenes", "aviso", "metodo", "criterio"}
        assert table["metodo"] == "convergencia_fuentes v2"
        assert table["imagenes"] is None
    sidecar = json.loads(
        (tmp_path / "candidatos" / "28043.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    assert sidecar["convergencia"]["umbral_aparece"] == 0.5
    assert sidecar["convergencia"]["red_ign"] == "sin asfaltar y asfaltada (ADR 0050)"


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "Otro título"},
        {"warning": "Otro aviso"},
        {"images_note": "Otra nota"},
        {"method": "convergencia_fuentes v2 refcat 99999A00109101"},
    ],
)
def test_barrera_de_la_tabla_no_escribe_nada(tmp_path: Path, changes: dict[str, object]) -> None:
    with pytest.raises(PublishedLayerError, match="tabla de convergencia"):
        GeoJsonPublishedCandidateSink(tmp_path, URL).publish(
            [_with_convergence(_publication(), **changes)]
        )
    assert _snapshot(tmp_path) == {}


def test_barrera_de_la_tabla_rechaza_rotulos_y_atribuciones_ajenos(tmp_path: Path) -> None:
    publication = _publication()
    *others, last_row = publication.content.items[0].convergence.rows
    assert last_row.value == "imagen_disponible"
    for row in (
        dataclasses.replace(last_row, label="Rótulo no aprobado"),
        dataclasses.replace(last_row, attributions=("Atribución inventada",)),
    ):
        rows: tuple[ConvergenceRow, ...] = (*others, row)
        with pytest.raises(PublishedLayerError, match="tabla de convergencia"):
            GeoJsonPublishedCandidateSink(tmp_path, URL).publish(
                [_with_convergence(publication, rows=rows)]
            )
        assert _snapshot(tmp_path) == {}
