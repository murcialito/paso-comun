"""Tests del sink de los paquetes de evidencia (historia #393, ADR 0080)."""

import os
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages import json_sink
from parcel_intel.adapters.evidence_packages.json_sink import (
    JsonEvidencePackageSink,
    index_document,
    is_under_site,
    package_document,
    serialize,
)
from parcel_intel.domain.evidence_package import (
    PACKAGE_LAYER_KEYS,
    MunicipalEvidencePackages,
    NoData,
    build_evidence_index,
    build_evidence_package,
    package_document_problems,
)
from parcel_intel.domain.network_priority import NetworkPriority
from parcel_intel.ports.errors import EvidencePackageRejectedError, EvidencePackageWriteError
from tests.fixtures.backoffice import generar


def _packages(roles: tuple[str, ...] = ("simple", "catastro")) -> MunicipalEvidencePackages:
    found = generar.candidates()
    packages = sorted(
        (
            build_evidence_package(
                found[role],
                discrepancies=NoData("d"),
                layers={key: NoData("c") for key in PACKAGE_LAYER_KEYS},
                images=NoData("i"),
                measurement=NoData("m"),
                convergence=NoData("v"),
                strip_parcels=NoData("f"),
                priority=NoData("p"),
                disappearance=NoData("x"),
                connections=NoData("n"),
            )
            for role in roles
        ),
        key=lambda p: p.candidate_id,
    )
    priorities: dict[str, NetworkPriority | NoData] = {
        p.candidate_id: NoData("sin prioridad") for p in packages
    }
    return MunicipalEvidencePackages(
        generar.INE,
        packages[0].method,
        tuple(packages),
        build_evidence_index(packages, priorities),
    )


def test_documentos_pasan_la_lista_blanca() -> None:
    packages = _packages()
    for package in packages.packages:
        assert package_document_problems(package_document(package), "paquete") == ()
    assert package_document_problems(index_document(packages), "indice") == ()


def test_escribe_y_sustituye_el_directorio_entero(tmp_path: Path) -> None:
    sink = JsonEvidencePackageSink(tmp_path)
    written = sink.write(_packages(("simple", "catastro")))
    directory = tmp_path / generar.INE
    assert written.files == 3 and written.directory == generar.INE
    assert written.size_bytes == sum(p.stat().st_size for p in directory.iterdir())
    (directory / "resto.json").write_text("{}", encoding="utf-8")
    sink.write(_packages(("simple",)))
    names = sorted(p.name for p in directory.iterdir())
    assert names == sorted([f"{generar.candidates()['simple'].candidate_id}.json", "indice.json"])
    assert not (tmp_path / ".preparacion").exists()


def test_rechazo_no_escribe_nada_y_no_repite_valores(tmp_path: Path) -> None:
    sink = JsonEvidencePackageSink(tmp_path)
    sink.write(_packages())
    before = {p.name: p.read_bytes() for p in (tmp_path / generar.INE).iterdir()}
    packages = _packages()
    hostile = replace(packages.packages[0], subject_label="el titular sintético 12345678Z")
    bad = replace(packages, packages=(hostile, *packages.packages[1:]))
    with pytest.raises(EvidencePackageRejectedError) as raised:
        sink.write(bad)
    message = str(raised.value)
    assert "tramo.fuente: lleva una palabra vetada" in message
    assert "tramo.fuente: tiene la forma de un DNI, NIE o NIF" in message
    assert "12345678Z" not in message and "titular sintético" not in message
    assert {p.name: p.read_bytes() for p in (tmp_path / generar.INE).iterdir()} == before


def test_tope_de_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(json_sink, "PACKAGE_MAX_BYTES", 100)
    with pytest.raises(EvidencePackageRejectedError, match="por encima del tope de 100"):
        serialize(_packages())


def test_error_de_escritura_deja_el_anterior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = JsonEvidencePackageSink(tmp_path)
    sink.write(_packages())
    before = {p.name: p.read_bytes() for p in (tmp_path / generar.INE).iterdir()}
    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src: str | Path, dst: str | Path) -> None:
        calls["n"] += 1
        if calls["n"] == 2:  # el segundo: mover la preparación a su sitio
            raise PermissionError("sin permiso")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(EvidencePackageWriteError) as raised:
        sink.write(_packages(("simple",)))
    assert raised.value.detail == "PermissionError"
    assert str(tmp_path) not in str(raised.value)
    monkeypatch.setattr(os, "replace", real_replace)
    assert {p.name: p.read_bytes() for p in (tmp_path / generar.INE).iterdir()} == before


def test_nunca_bajo_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    for target in (Path("site"), Path("site/datos"), tmp_path / "site" / "x" / "y"):
        assert is_under_site(target)
        with pytest.raises(ValueError, match="nunca bajo site/"):
            JsonEvidencePackageSink(target)
    assert not is_under_site(tmp_path / "sitio")
    assert not is_under_site(tmp_path / "data" / "site")


# --- #840 (ADR 0158): nota_propuesta ---------------------------------------------------------


def _document_with(block: object) -> dict[str, object]:
    document = package_document(_packages(("simple",)).packages[0])
    document["nota_propuesta"] = block
    return document


def test_840_serializa_nota_propuesta_y_la_omite_sin_ella() -> None:
    package = _packages(("simple",)).packages[0]
    proposal = package.note_proposal
    assert proposal is not None
    document = package_document(package)
    assert document["nota_propuesta"] == {
        "metodo": "nota_propuesta@1",
        "aprobado": proposal.approved,
        "rechazado": proposal.rejected,
        "dudoso": proposal.doubtful,
    }
    assert "nota_propuesta" not in package_document(replace(package, note_proposal=None))


def test_840_lista_blanca_de_nota_propuesta() -> None:
    document = package_document(_packages(("simple",)).packages[0])
    assert package_document_problems(document, "paquete") == ()
    del document["nota_propuesta"]
    assert package_document_problems(document, "paquete") == ()  # opcional
    ok = {"metodo": "nota_propuesta@1", "aprobado": "a", "rechazado": "r", "dudoso": "d"}
    referencia = _document_with({**ok, "rechazado": "Ver 28043A00100001."})
    assert package_document_problems(referencia, "paquete") == (
        "nota_propuesta.rechazado: tiene la forma de una referencia catastral",
    )
    localizador = _document_with({**ok, "aprobado": "https://x/?parcela=1"})
    assert package_document_problems(localizador, "paquete") == (
        "nota_propuesta.aprobado: lleva un localizador de parcela",
    )
    extra = _document_with({**ok, "autor": "x"})
    assert package_document_problems(extra, "paquete") == (
        "nota_propuesta.autor: clave fuera de la lista blanca",
    )
