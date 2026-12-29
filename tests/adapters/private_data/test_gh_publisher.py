"""Tests del publicador sobre `gh` (historia #652) con ejecutor falso. Ninguno lanza `gh`."""

import base64
import json
import subprocess
from pathlib import Path

import pytest

from parcel_intel.adapters.private_data import CommandResult
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.ports.errors import PrivateDataStoreError, PrivateDataUnavailable
from tests.fixtures.backoffice.subir import RecordingRunner, gh_publisher

REPO = "propietario-sintetico/repo-sintetico"


def test_lee_el_blob_y_el_contenido_del_catalogo() -> None:
    body = json.dumps({"sha": "abc123", "content": base64.b64encode(b"{}\n").decode()})
    runner = RecordingRunner({"api --method": CommandResult(0, body.encode(), b"")})
    assert gh_publisher(runner, REPO).catalog_blob("backoffice_paquetes") == (b"{}\n", "abc123")
    assert runner.calls[0][-1] == f"repos/{REPO}/contents/catalogo/backoffice_paquetes.json"


def test_catalogo_inexistente_es_none_solo_si_el_repo_es_accesible() -> None:
    not_found = CommandResult(1, b"", b"HTTP 404")
    seen: list[tuple[str, ...]] = []

    def runner(args, *, timeout, stdout):  # type: ignore[no-untyped-def]
        seen.append(tuple(args))
        if args[-1].endswith("backoffice_paquetes.json") or reachable is False:
            return not_found
        return CommandResult(0, b"{}", b"")

    reachable = True
    publisher = GhCliPrivateDataPublisher(REPO, runner=runner, which=lambda n: "/gh")
    assert publisher.catalog_blob("backoffice_paquetes") is None
    reachable = False
    seen.clear()
    with pytest.raises(PrivateDataUnavailable):
        publisher.catalog_blob("backoffice_paquetes")


def test_sin_gh_o_con_oserror_es_sin_acceso(tmp_path: Path) -> None:
    runner = RecordingRunner()
    with pytest.raises(PrivateDataUnavailable):
        GhCliPrivateDataPublisher(REPO, runner=runner, which=lambda n: None).catalog_blob("x")

    def raising(args, *, timeout, stdout):  # type: ignore[no-untyped-def]
        raise OSError("sin gh")

    with pytest.raises(PrivateDataUnavailable):
        GhCliPrivateDataPublisher(REPO, runner=raising, which=lambda n: "/gh").catalog_blob("x")


def test_tiempo_agotado_y_texto_fijo(tmp_path: Path) -> None:
    def slow(args, *, timeout, stdout):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(["gh"], 1)

    publisher = GhCliPrivateDataPublisher(REPO, runner=slow, which=lambda n: "/gh")
    with pytest.raises(PrivateDataStoreError) as raised:
        publisher.commit_file("catalogo/x.json", b"{}", None, "m")
    assert REPO not in str(raised.value)


def test_commit_file_envia_base64_y_el_blob_esperado() -> None:
    runner = RecordingRunner()
    gh_publisher(runner, REPO).commit_file("catalogo/a b.json", b"hola", "blob9", "mensaje")
    (call,) = runner.calls
    assert call[:5] == ("gh", "api", "-X", "PUT", f"repos/{REPO}/contents/catalogo/a%20b.json")
    assert f"content={base64.b64encode(b'hola').decode()}" in call
    assert "sha=blob9" in call and "message=mensaje" in call and "branch=main" in call
    runner = RecordingRunner()
    gh_publisher(runner, REPO).commit_file("x.json", b"hola", None, "m")
    assert not any(arg.startswith("sha=") for arg in runner.calls[0])


def test_commit_file_falla_con_texto_fijo() -> None:
    runner = RecordingRunner({"api -X": CommandResult(1, b"", f"HTTP 409 {REPO}".encode())})
    with pytest.raises(PrivateDataStoreError) as raised:
        gh_publisher(runner, REPO).commit_file("x.json", b"1", "blob", "m")
    assert REPO not in str(raised.value) and "409" not in str(raised.value)


def test_el_adjunto_debe_llamarse_como_se_indica(tmp_path: Path) -> None:
    payload = tmp_path / "otro.tar.gz"
    payload.write_bytes(b"x")
    runner = RecordingRunner()
    with pytest.raises(PrivateDataStoreError):
        gh_publisher(runner, REPO).publish_release_asset("t", "t.tar.gz", payload)
    assert runner.calls == []


def test_commit_file_sin_blob_da_por_bueno_el_fichero_identico() -> None:
    body = json.dumps({"sha": "a", "content": base64.b64encode(b"hola").decode()})
    runner = RecordingRunner(
        {
            "api -X": CommandResult(1, b"", b"HTTP 422"),
            "api --method": CommandResult(0, body.encode(), b""),
        }
    )
    gh_publisher(runner, REPO).commit_file("x.json", b"hola", None, "m")
    with pytest.raises(PrivateDataStoreError):
        gh_publisher(runner, REPO).commit_file("x.json", b"otra", None, "m")
