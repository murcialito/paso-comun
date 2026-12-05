"""Comandos `avisos caducidad|borrar|verificar` (historia #373): entorno, credenciales y flujo."""

from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.notice_store_r2 import R2Config
from parcel_intel.cli import main
from parcel_intel.domain.notice_moderation import contact_key, decision_key, pending_notice_key
from parcel_intel.domain.notice_withdrawal import withdrawal_key
from parcel_intel.ports.notice_store import NoticeBucket, NoticeStore
from tests.application.moderation_support import CODE, EMAIL, POINT_TEXT, TODAY, put_notice
from tests.application.notice_store_memory import InMemoryNoticeStore

ACCOUNT = "0123456789abcdef0123456789abcdef"
SECRET = "secreto-sintetico-de-prueba"
GUARDS = ("CI", "GITHUB_ACTIONS", "CLAUDECODE")
COMMANDS: dict[str, list[str]] = {
    "caducidad": ["caducidad"],
    "caducidad --aplicar": ["caducidad", "--aplicar"],
    "borrar": ["borrar", CODE],
    "verificar": ["verificar"],
}
PENDING = NoticeBucket.PENDIENTES


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        *GUARDS,
        "PASO_COMUN_R2_ACCOUNT_ID",
        "PASO_COMUN_R2_ACCESS_KEY_ID",
        "PASO_COMUN_R2_SECRET_ACCESS_KEY",
        "PASO_COMUN_AVISOS_URL_PUBLICA",
    ):
        monkeypatch.delenv(name, raising=False)


def credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PASO_COMUN_R2_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("PASO_COMUN_R2_ACCESS_KEY_ID", "clave-sintetica")
    monkeypatch.setenv("PASO_COMUN_R2_SECRET_ACCESS_KEY", SECRET)


def run(
    argv: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], sitio: str = "site/datos"
) -> tuple[int, str, str]:
    parser = main._build_parser()
    args = parser.parse_args(
        ["avisos", "--datos", str(tmp_path / "avisos"), "--sitio", sitio, *argv]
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
def test_cada_variable_de_entorno_niega_cada_comando(
    guard: str,
    command: str,
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    credentials(monkeypatch)
    monkeypatch.setenv(guard, "")
    read: list[str] = []

    def spy(env: object) -> R2Config:
        read.append("leído")
        raise AssertionError("no debe leer credenciales")

    monkeypatch.setattr(R2Config, "from_env", staticmethod(spy))
    code, out, err = run(COMMANDS[command], tmp_path, capsys)
    assert code == 1 and read == [] and out == ""
    assert "solo los lanza una moderadora desde su equipo" in err


@pytest.mark.parametrize("command", COMMANDS)
def test_sin_credenciales_sale_con_1_nombrando_solo_las_variables(
    command: str,
    clean_env: None,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = run(COMMANDS[command], tmp_path, capsys)
    assert code == 1 and out == ""
    assert "PASO_COMUN_R2_ACCOUNT_ID" in err


def test_no_pide_la_url_publica(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    credentials(monkeypatch)
    code, _, err = run(["verificar"], tmp_path, capsys)
    assert code == 0 and err == ""


def test_flujo_caducidad_simulada_aplicada_y_verificada(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    credentials(monkeypatch)
    put_notice(memory_store, received="2026-08-01T10:00:00Z")
    code, out, err = run(["verificar"], tmp_path, capsys)
    assert code == 1 and f"INCUMPLE {CODE}" in err
    before = dict(memory_store.objects)
    code, out, err = run(["caducidad"], tmp_path, capsys)
    assert code == 0 and memory_store.objects == before
    assert CODE in out and "simulación" in out
    assert EMAIL not in out + err and not any(t in out + err for t in POINT_TEXT)
    code, out, _ = run(["caducidad", "--aplicar"], tmp_path, capsys)
    assert code == 0 and out.count("borrado ") == 4
    assert (PENDING, pending_notice_key(CODE)) not in memory_store.objects
    assert (PENDING, contact_key(CODE)) not in memory_store.objects
    code, _, _ = run(["verificar"], tmp_path, capsys)
    assert code == 0


def test_borrar_y_codigo_desconocido(
    clean_env: None,
    monkeypatch: pytest.MonkeyPatch,
    memory_store: InMemoryNoticeStore,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    credentials(monkeypatch)
    put_notice(memory_store)
    code, out, _ = run(["borrar", "2345-6789-ABCD"], tmp_path, capsys)
    assert code == 1 and out == ""
    code, out, _ = run(["borrar", CODE], tmp_path, capsys)
    assert code == 0 and "retirado" in out
    assert {key for (_, key) in memory_store.objects} == {withdrawal_key(CODE)}
    assert decision_key(CODE) not in {key for (_, key) in memory_store.objects}


def test_hoy_lo_pone_solo_la_cli() -> None:
    assert isinstance(main._notices_today(), date)
