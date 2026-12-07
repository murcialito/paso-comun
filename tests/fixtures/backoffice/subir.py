"""Ayudantes de los tests de `datos-privados subir-paquetes` (historia #652): paquetes de
candidatos de fixture SINTÉTICA en `tmp_path`, entorno sin guarda y ejecución del comando con
publicador, commit y fecha falsos. Nada llama a `gh` ni a git."""

import hashlib
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import BinaryIO

import pytest

from parcel_intel.adapters.private_data import CommandResult, CommandRunner
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.adapters.private_data.package_archive import ReproducibleTarArchiver
from parcel_intel.cli import main as cli
from parcel_intel.ports.private_data_publisher import PrivateDataPublisher
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.ayudantes import run as run_candidate_packages
from tests.fixtures.backoffice.generar import INE

COMMIT = "0123456789abcdef0123456789abcdef01234567"
TODAY = date(2026, 12, 7)
ENV_NAMES = ("CI", "GITHUB_ACTIONS", "GITHUB_REPOSITORY")
SENTINEL = "VALOR-SECRETO-652"


def clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def ready(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> Path:
    """Paquetes válidos en `tmp_path/paquetes/<INE>/`; devuelve esa raíz."""
    code, _, err = run_candidate_packages(capsys, tmp_path)
    assert code == 0, err
    capsys.readouterr()
    return tmp_path / "paquetes"


def patch_world(
    monkeypatch: pytest.MonkeyPatch, publisher: PrivateDataPublisher | None = None
) -> PrivateDataPublisher:
    chosen = publisher if publisher is not None else FakePrivateDataPublisher()
    monkeypatch.setattr(cli, "build_package_publisher", lambda: chosen)
    monkeypatch.setattr(cli, "_upload_head_commit", lambda: COMMIT)
    monkeypatch.setattr(cli, "_upload_today", lambda: TODAY)
    return chosen


def upload(
    capsys: pytest.CaptureFixture[str], packages: Path, *municipalities: str
) -> tuple[int, str, str]:
    argv = ["datos-privados", "subir-paquetes", "--paquetes", str(packages)]
    for code in municipalities or (INE,):
        argv += ["--municipio", code]
    args = cli._build_parser().parse_args(argv)
    code_out = int(args.func(args))
    out, err = capsys.readouterr()
    return code_out, out, err


def catalog_of(publisher: FakePrivateDataPublisher) -> dict[str, object]:
    assert publisher.catalog is not None
    document = json.loads(publisher.catalog)
    assert isinstance(document, dict)
    return document


class RecordingRunner:
    """Ejecutor falso de `gh` para `GhCliPrivateDataPublisher`: responde por prefijo de
    argumentos y registra cada llamada (con su orden)."""

    def __init__(self, replies: dict[str, CommandResult] | None = None) -> None:
        self.replies = replies or {}
        self.calls: list[tuple[str, ...]] = []

    def __call__(
        self, args: Sequence[str], *, timeout: float | None, stdout: BinaryIO | None
    ) -> CommandResult:
        argv = tuple(args)
        self.calls.append(argv)
        key = " ".join(argv[1:3])
        return self.replies.get(key, CommandResult(0, b"", b""))


def gh_publisher(runner: CommandRunner, repo: str) -> GhCliPrivateDataPublisher:
    return GhCliPrivateDataPublisher(repo, runner=runner, which=lambda name: "/usr/bin/gh")


class OtherBytesArchiver(ReproducibleTarArchiver):
    """Empaqueta como el real pero declara otro sha256: simula una versión nueva."""

    def archive(self, directory: Path, target: Path) -> tuple[str, int]:
        _, size = super().archive(directory, target)
        return hashlib.sha256(b"otra version").hexdigest(), size
