"""Caso de uso de los paquetes de indicios (historia #563)."""

import json
from pathlib import Path

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.application.build_indicio_packages import (
    CROSSINGS_OTHER_PUBLICATION,
    BuildIndicioPackagesUseCase,
)
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.infrastructure_crossing import (
    StoredInfrastructureCrossings,
    publication_fingerprint,
)
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_C,
    INE,
    discrepancias_document,
    mutated,
    write_published,
)


def _use_case(published: Path, out: Path) -> BuildIndicioPackagesUseCase:
    return BuildIndicioPackagesUseCase(
        PublishedIndicioFileReader(published),
        PublishedLayerFileReader(published),
        JsonIndicioPackageSink(out),
    )


def _load(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_escribe_un_paquete_por_feature_con_su_entorno(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "escrito" and result.packages == 4
    package = _load(tmp_path / "out" / INE / f"{ID_A}.json")
    entorno = package["entorno"]
    assert isinstance(entorno, dict)
    vias = entorno["vias_pecuarias"]
    assert vias["estado"] == "con_datos"
    assert [f["propiedades"]["nombre"] for f in vias["features"]] == ["Cañada de ejemplo"]
    assert entorno["camino_actual"] == {
        "estado": "sin_datos",
        "motivo": "capa camino_actual no publicada para el municipio",
    }
    assert package["tramo_id"] == ID_A
    assert (tmp_path / "out" / INE / f"{ID_C}.json").is_file()


def test_sin_fichero_o_sin_features_no_escribe(tmp_path: Path) -> None:
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "sin_indicios"
    write_published(tmp_path / "pub", mutated(["features"], []), with_vias=False)
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "sin_indicios"
    assert not (tmp_path / "out").exists()


def test_formato_anterior_y_fallo_aislado(tmp_path: Path) -> None:
    old = mutated(["properties", "formato"], "indicios@0")
    write_published(tmp_path / "pub", old, with_vias=False)
    results = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE, "28001"])
    assert results[0].outcome == "fallo"
    assert results[0].reason is not None
    assert "vuelve a publicar con publicar-discrepancias" in results[0].reason
    assert results[1].outcome == "sin_indicios"


def test_feature_no_valida_falla_el_municipio(tmp_path: Path) -> None:
    write_published(tmp_path / "pub", mutated(["features", 0, "id"], "NO-ES-UN-ID"))
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out").execute([INE])
    assert result.outcome == "fallo"
    assert result.reason is not None and "NO-ES-UN-ID" not in result.reason
    assert not (tmp_path / "out").exists()


# --- Historia #760: imágenes de revisión y centro del índice ---------------------------------


def _with_planner(published: Path, out: Path) -> BuildIndicioPackagesUseCase:
    from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner

    return BuildIndicioPackagesUseCase(
        PublishedIndicioFileReader(published),
        PublishedLayerFileReader(published),
        JsonIndicioPackageSink(out),
        imagery=WmsReviewImageryPlanner(),
    )


def test_con_ventanas_publicadas_el_paquete_sale_igual_que_sin_planner(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    _use_case(tmp_path / "pub", tmp_path / "a").execute([INE])
    _with_planner(tmp_path / "pub", tmp_path / "b").execute([INE])
    for path in sorted((tmp_path / "a" / INE).glob("*.json")):
        if path.name != "indice.json":
            assert path.read_bytes() == (tmp_path / "b" / INE / path.name).read_bytes()


def test_sin_ventanas_lleva_imagenes_revision_fuera_de_la_huella(tmp_path: Path) -> None:
    from tests.fixtures.backoffice_indicios.generar import published_without_windows

    write_published(tmp_path / "pub", published_without_windows(ID_C))
    _use_case(tmp_path / "pub", tmp_path / "a").execute([INE])
    (result,) = _with_planner(tmp_path / "pub", tmp_path / "b").execute([INE])
    assert result.outcome == "escrito"
    before = _load(tmp_path / "a" / INE / f"{ID_C}.json")
    after = _load(tmp_path / "b" / INE / f"{ID_C}.json")
    block = after.pop("imagenes_revision")
    assert after == before  # misma huella, mismas propiedades
    assert isinstance(block, dict) and block["metodo"] == "imagenes_revision@1"
    assert block["recortado"] is False and len(block["ventanas"]) == 1
    assert "imagenes_revision" not in _load(tmp_path / "b" / INE / f"{ID_A}.json")


def test_el_indice_lleva_centro_sin_cambiar_huellas_ni_ids(tmp_path: Path) -> None:
    write_published(tmp_path / "pub")
    _with_planner(tmp_path / "pub", tmp_path / "b").execute([INE])
    _use_case(tmp_path / "pub", tmp_path / "a").execute([INE])
    index = _load(tmp_path / "b" / INE / "indice.json")
    entries = index["indicios"]
    assert isinstance(entries, list)
    for entry in entries:
        lon, lat = entry["centro"]
        assert -3.4 < lon < -3.3 and 40.0 < lat < 40.2
        assert round(lon, 5) == lon and round(lat, 5) == lat
    old = _load(tmp_path / "a" / INE / "indice.json")["indicios"]
    assert isinstance(old, list)
    assert [(e["tramo_id"], e["tramo_sha256"]) for e in entries] == [
        (e["tramo_id"], e["tramo_sha256"]) for e in old
    ]


# --- #870: tramos retirados por revisión (ADR 0153) ----------------------------------


class _Crossings:
    def __init__(self, fingerprint: str) -> None:
        self._fingerprint = fingerprint

    def read(self, municipality_code: str) -> StoredInfrastructureCrossings:
        return StoredInfrastructureCrossings(
            municipality_code, "retirada_trozos@1", self._fingerprint, 0, ()
        )


def _with_retired(tmp_path: Path) -> tuple[Path, Path]:
    document = discrepancias_document()
    features = document["features"]
    assert isinstance(features, list)
    write_published(
        tmp_path / "pub",
        {**document, "features": [f for f in features if f["id"] != ID_A]},
        with_vias=False,
    )
    revisables = tmp_path / "revisables"
    revisables.mkdir()
    (revisables / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    sidecar = tmp_path / "pub" / "discrepancias" / f"{INE}.geojson.procedencia.json"
    sidecar.write_text(
        json.dumps({"revision_indicios": {"recuento": {"retirados_por_revision": 1}}}),
        encoding="utf-8",
    )
    return tmp_path / "pub", revisables


def test_870_el_paquete_del_retirado_sale_al_final_del_indice(tmp_path: Path) -> None:
    pub, revisables = _with_retired(tmp_path)
    use_case = BuildIndicioPackagesUseCase(
        RevisableIndicioFileReader(pub, revisables),
        PublishedLayerFileReader(pub),
        JsonIndicioPackageSink(tmp_path / "out"),
    )
    (result,) = use_case.execute([INE])
    assert result.outcome == "escrito" and result.packages == 4
    index = _load(tmp_path / "out" / INE / "indice.json")
    entries = index["indicios"]
    assert isinstance(entries, list)
    assert [e["tramo_id"] for e in entries][-1] == ID_A and len(entries) == 4
    assert (tmp_path / "out" / INE / f"{ID_A}.json").is_file()


def test_870_la_casacion_de_cruces_solo_cuenta_lo_publicado(tmp_path: Path) -> None:
    pub, revisables = _with_retired(tmp_path)
    reader = RevisableIndicioFileReader(pub, revisables)
    published = PublishedIndicioFileReader(pub).read(INE)
    assert published is not None
    fingerprint = publication_fingerprint(reviewable_indicios(published))
    for stored, warning in ((fingerprint, "casa"), ("0" * 64, "otra")):
        use_case = BuildIndicioPackagesUseCase(
            reader,
            PublishedLayerFileReader(pub),
            JsonIndicioPackageSink(tmp_path / f"out_{warning}"),
            crossings=_Crossings(stored),
        )
        (result,) = use_case.execute([INE])
        assert result.outcome == "escrito"
        if warning == "otra":
            assert result.crossings_warning == CROSSINGS_OTHER_PUBLICATION
        else:
            assert result.crossings_warning is None
