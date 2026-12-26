"""`grupos.json` en los paquetes de indicios (historia #1024, ADR 0170)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.application.assess_indicio_containment import AssessIndicioContainmentUseCase
from parcel_intel.application.build_indicio_packages import (
    GROUPS_UNAVAILABLE,
    BuildIndicioPackagesUseCase,
)
from parcel_intel.domain.indicio_groups_document import indicio_groups_problems
from tests.fixtures.backoffice_indicios.generar import INE, write_published
from tests.indicio_containment_support import contained_document, tramo_id


def _use_case(
    published: Path, out: Path, containment: AssessIndicioContainmentUseCase | None
) -> BuildIndicioPackagesUseCase:
    return BuildIndicioPackagesUseCase(
        PublishedIndicioFileReader(published),
        PublishedLayerFileReader(published),
        JsonIndicioPackageSink(out),
        containment=containment,
    )


def _containment() -> AssessIndicioContainmentUseCase:
    return AssessIndicioContainmentUseCase(PyprojMetricProjection())


def _files(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(root.glob("*.json"))}


def test_con_un_par_escribe_grupos_json_junto_al_indice(tmp_path: Path) -> None:
    write_published(tmp_path / "pub", contained_document())
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out", _containment()).execute([INE])
    assert result.outcome == "escrito" and result.groups == 1 and result.ambiguous_groups == 0
    assert result.groups_warning is None
    document = json.loads((tmp_path / "out" / INE / "grupos.json").read_text(encoding="utf-8"))
    assert (document["grupos"][0]["largo"], document["grupos"][0]["corto"]) == (
        tramo_id(1),
        tramo_id(2),
    )
    assert indicio_groups_problems(document) == []


def test_paquetes_e_indice_son_los_de_antes_con_o_sin_la_regla(tmp_path: Path) -> None:
    write_published(tmp_path / "pub", contained_document())
    _use_case(tmp_path / "pub", tmp_path / "con", _containment()).execute([INE])
    _use_case(tmp_path / "pub", tmp_path / "sin", None).execute([INE])
    con, sin = _files(tmp_path / "con" / INE), _files(tmp_path / "sin" / INE)
    assert set(con) - set(sin) == {"grupos.json"}
    assert {name: con[name] for name in sin} == sin


def test_sin_pares_no_hay_grupos_json(tmp_path: Path) -> None:
    write_published(tmp_path / "pub", contained_document(counterpart_short="IGN"))
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out", _containment()).execute([INE])
    assert result.outcome == "escrito" and result.groups == 0
    assert not (tmp_path / "out" / INE / "grupos.json").exists()


def test_un_tramo_con_dos_pares_se_cuenta_como_ambiguo(tmp_path: Path) -> None:
    document = contained_document()
    third = json.loads(json.dumps(document["features"][1]))  # type: ignore[index]
    third["id"] = tramo_id(7)
    third["properties"]["indicio"] = tramo_id(907)
    third["properties"]["evidencia"][1]["origen"] = "Otra"
    document["features"].append(third)  # type: ignore[attr-defined]
    write_published(tmp_path / "pub", document)
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out", _containment()).execute([INE])
    assert result.groups == 0 and result.ambiguous_groups == 3
    assert not (tmp_path / "out" / INE / "grupos.json").exists()


def test_no_poder_calcular_los_grupos_no_es_un_fallo_del_municipio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_published(tmp_path / "pub", contained_document())
    containment = _containment()

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("secreto")

    monkeypatch.setattr(containment, "assess", broken)
    (result,) = _use_case(tmp_path / "pub", tmp_path / "out", containment).execute([INE])
    assert result.outcome == "escrito" and result.groups == 0
    assert result.groups_warning == GROUPS_UNAVAILABLE
    assert "secreto" not in GROUPS_UNAVAILABLE
    assert (tmp_path / "out" / INE / "indice.json").is_file()
