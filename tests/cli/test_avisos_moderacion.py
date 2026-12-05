"""Comandos `avisos` (historia #428): negativa de entorno, credenciales y flujo completo."""

import re
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.notice_store_r2 import R2Config
from parcel_intel.cli import main
from parcel_intel.domain.notice_moderation import decision_key
from parcel_intel.ports.notice_store import NoticeBucket, NoticeStore
from tests.application.moderation_support import (
    CODE,
    EMAIL,
    POINT_TEXT,
    PUBLIC_URL,
    TODAY,
    put_notice,
)
from tests.application.notice_store_memory import InMemoryNoticeStore

ACCOUNT = "0123456789abcdef0123456789abcdef"
SECRET = "secreto-sintetico-de-prueba"
GUARDS = ("CI", "GITHUB_ACTIONS", "CLAUDECODE")
COMMANDS: dict[str, list[str]] = {
    "listar": ["listar"],
    "revisar": ["revisar", CODE],
    "tapar": ["tapar", CODE],
    "aprobar": ["aprobar", CODE, "--moderador", "murcialito"],
    "rechazar": ["rechazar", CODE, "--moderador", "murcialito", "--motivo", "con_metadatos"],
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        *GUARDS,
        "PASO_COMUN_R2_ACCOUNT_ID",
        "PASO_COMUN_R2_ACCESS_KEY_ID",
        "PASO_COMUN_R2_SECRET_ACCESS_KEY",
        "PASO_COMUN_AVISOS_URL_PUBLICA",
        "PASO_COMUN_AVISOS_BUCKET_PENDIENTES",
        "PASO_COMUN_AVISOS_BUCKET_PUBLICADAS",
    ):
        monkeypatch.delenv(name, raising=False)


def _credentials(monkeypatch: pytest.MonkeyPatch, with_url: bool = True) -> None:
    monkeypatch.setenv("PASO_COMUN_R2_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("PASO_COMUN_R2_ACCESS_KEY_ID", "clave-sintetica")
    monkeypatch.setenv("PASO_COMUN_R2_SECRET_ACCESS_KEY", SECRET)
    if with_url:
        monkeypatch.setenv("PASO_COMUN_AVISOS_URL_PUBLICA", PUBLIC_URL)


def _run(
    argv: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    parser = main._build_parser()
    args = parser.parse_args(
        [
            "avisos",
            "--datos",
            str(tmp_path / "avisos"),
            "--curated",
            "curated/avisos",
            "--sitio",
            "site/datos",
            *argv,
        ]
    )
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def memory_store(monkeypatch: pytest.MonkeyPatch) -> InMemoryNoticeStore:
    store = InMemoryNoticeStore()

    def build(config: R2Config) -> NoticeStore:
        return store

    monkeypatch.setattr(main, "_build_notice_store", build)
    monkeypatch.setattr(main, "_notices_today", lambda: TODAY)
    return store


@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("guard", GUARDS)
def test_cada_variable_de_entorno_niega_cada_comando_sin_leer_credenciales(
    guard: str,
    command: str,
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _credentials(monkeypatch)
    monkeypatch.setenv(guard, "")  # definida pero vacía
    read: list[str] = []

    def spy(env: object) -> R2Config:
        read.append("leído")
        raise AssertionError("no debe leer credenciales")

    monkeypatch.setattr(R2Config, "from_env", staticmethod(spy))
    code, out, err = _run(COMMANDS[command], tmp_path, capsys)
    assert code == 1 and read == []
    assert out == ""
    assert "solo los lanza una moderadora desde su equipo" in err
    assert SECRET not in err and ACCOUNT not in err


@pytest.mark.parametrize("command", COMMANDS)
def test_sin_variables_de_r2_sale_con_1_nombrando_solo_las_variables(
    command: str,
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("PASO_COMUN_R2_SECRET_ACCESS_KEY", SECRET)
    code, out, err = _run(COMMANDS[command], tmp_path, capsys)
    assert code == 1 and out == ""
    assert "PASO_COMUN_R2_ACCOUNT_ID" in err and "PASO_COMUN_R2_ACCESS_KEY_ID" in err
    assert "PASO_COMUN_R2_SECRET_ACCESS_KEY" not in err  # esa sí está
    assert SECRET not in err


def test_aprobar_sin_url_publica_pide_esa_variable(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _credentials(monkeypatch, with_url=False)
    code, _, err = _run(COMMANDS["aprobar"], tmp_path, capsys)
    assert code == 1 and "PASO_COMUN_AVISOS_URL_PUBLICA" in err


def test_flujo_completo_por_los_comandos(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _credentials(monkeypatch)
    put_notice(memory_store)
    seen: list[str] = []

    code, out, err = _run(["listar"], tmp_path, capsys)
    assert code == 0 and CODE in out
    seen += [out, err]

    code, out, err = _run(["revisar", CODE], tmp_path, capsys)
    assert code == 0 and "punto marcado: sí" in out and "tramo publicado: sí" in out
    seen += [out, err]

    folder = tmp_path / "avisos" / CODE
    text = (folder / "comprobacion.txt").read_text(encoding="utf-8").replace("[ ] ", "[x] ")
    (folder / "comprobacion.txt").write_text(text, encoding="utf-8")
    (folder / "foto-1.zonas.txt").write_text("10,10,200,150\n", encoding="utf-8")

    code, out, err = _run(["tapar", CODE], tmp_path, capsys)
    assert code == 0 and (folder / "foto-1.publicar.jpg").exists()
    seen += [out, err]

    code, out, err = _run(["aprobar", CODE, "--moderador", "murcialito"], tmp_path, capsys)
    assert code == 0, err
    assert re.search(r"propuesta de registro: .*av-[0-9a-f]{16}\.json", out)
    seen += [out, err]
    assert (NoticeBucket.PENDIENTES, decision_key(CODE)) in memory_store.objects

    code, out, err = _run(["listar"], tmp_path, capsys)
    assert code == 0 and CODE not in out
    seen += [out, err]

    everything = "\n".join(seen)
    assert EMAIL not in everything and SECRET not in everything
    assert not any(t in everything for t in POINT_TEXT)


def test_rechazar_por_el_comando_y_motivo_fuera_de_la_lista_no_se_acepta(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _credentials(monkeypatch, with_url=False)
    put_notice(memory_store)
    code, out, err = _run(COMMANDS["rechazar"], tmp_path, capsys)
    assert code == 0, err
    assert str(date(2026, 12, 9)) in out
    parser = main._build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["avisos", "rechazar", CODE, "--moderador", "x", "--motivo", "otro"])
