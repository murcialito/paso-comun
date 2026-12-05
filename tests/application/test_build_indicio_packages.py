"""Caso de uso de los paquetes de indicios (historia #563)."""

import json
from pathlib import Path

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase
from tests.fixtures.backoffice_indicios.generar import ID_A, ID_C, INE, mutated, write_published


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
