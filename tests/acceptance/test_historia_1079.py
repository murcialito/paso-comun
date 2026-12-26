"""Historia #1079 — sincronizar las versiones sustituidas de una fuente del repo privado
(`--sustituidas`, hija 2 de #1077). Almacén falso: nada llama a red ni a `gh`."""
# ruff: noqa: E501

from pathlib import Path

import pytest

from parcel_intel.adapters.private_data import LocalPrivateDataArea
from parcel_intel.application.sync_private_data import (
    REASON_NO_MUNICIPALITY,
    SyncPrivateDataUseCase,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.private_catalog import SyncOutcome
from tests.application.fake_private_data_store import FakePrivateDataStore
from tests.fixtures.private_data.generar import (
    AC_ID,
    HISTORICO,
    INSPIRE,
    OLD_AC_ID,
    PAYLOADS,
    catalogs,
)

pytestmark = pytest.mark.acceptance

ROOT = "raw/sustituidas"
OLD_PATH = f"{ROOT}/28043/{OLD_AC_ID}"


def _run(tmp_path: Path, store: FakePrivateDataStore | None = None):  # type: ignore[no-untyped-def]
    use_case = SyncPrivateDataUseCase(
        store or FakePrivateDataStore(), LocalPrivateDataArea(tmp_path)
    )
    return use_case.execute(frozenset({HISTORICO}), ROOT)


def test_ca1_baja_la_sustituida_y_las_vigentes(tmp_path: Path) -> None:
    """CA1. `datos-privados sincronizar --fuente X --sustituidas <dir>` baja cada entrada sustituida de esa fuente en `<dir>/<municipio_ine>/<id_entrada>/`, con las mismas comprobaciones; las vigentes se sincronizan como siempre."""
    summary = _run(tmp_path)
    outcomes = {r.entry_id: r.outcome for r in summary.results}
    assert outcomes[OLD_AC_ID] is SyncOutcome.DOWNLOADED
    assert outcomes[AC_ID] is SyncOutcome.DOWNLOADED
    assert (tmp_path / OLD_PATH).read_bytes() == PAYLOADS[OLD_AC_ID]
    assert (tmp_path / "raw/catastro_historico/28043/AC.7z").read_bytes() == PAYLOADS[AC_ID]


def test_ca1_otra_fuente_no_baja_sustituidas(tmp_path: Path) -> None:
    """CA1 (solo las de esa fuente)."""
    summary = SyncPrivateDataUseCase(
        FakePrivateDataStore(), LocalPrivateDataArea(tmp_path)
    ).execute(frozenset({INSPIRE}), ROOT)
    assert OLD_AC_ID not in {
        r.entry_id for r in summary.results if r.outcome is not SyncOutcome.SKIPPED
    }
    assert not (tmp_path / OLD_PATH).exists()


def test_ca1_sin_sustituidas_se_salta_como_siempre(tmp_path: Path) -> None:
    """CA1 (sin la opción no cambia nada)."""
    summary = SyncPrivateDataUseCase(
        FakePrivateDataStore(), LocalPrivateDataArea(tmp_path)
    ).execute(frozenset({HISTORICO}))
    result = {r.entry_id: r for r in summary.results}[OLD_AC_ID]
    assert result.outcome is SyncOutcome.SKIPPED


def test_ca2_sin_fuente_sale_con_2_sin_gh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. `--sustituidas` sin `--fuente` sale con 2 sin llamar a `gh`."""
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)

    def forbidden(_root: Path) -> None:
        raise AssertionError("no debía construir el almacén")

    monkeypatch.setattr(cli, "build_private_data_sync", forbidden)
    args = cli._build_parser().parse_args(
        ["datos-privados", "sincronizar", "--datos", str(tmp_path), "--sustituidas", ROOT]
    )
    code = args.func(args)
    assert code == 2
    assert "--fuente" in capsys.readouterr().err


def test_ca2_sin_municipio_falla_esa_entrada(tmp_path: Path) -> None:
    """CA2. Una entrada sustituida sin `municipio_ine` falla esa entrada con el motivo fijo de siempre."""
    docs = catalogs()
    for entry in docs[f"{HISTORICO}.json"]["entradas"]:
        if entry["id"] == OLD_AC_ID:
            del entry["municipio_ine"]
    store = FakePrivateDataStore(
        catalog_overrides={
            name: __import__("json").dumps(doc).encode() for name, doc in docs.items()
        }
    )
    summary = _run(tmp_path, store)
    result = {r.entry_id: r for r in summary.results}[OLD_AC_ID]
    assert (result.outcome, result.reason) == (SyncOutcome.FAILED, REASON_NO_MUNICIPALITY)
    assert {r.entry_id: r.outcome for r in summary.results}[AC_ID] is SyncOutcome.DOWNLOADED


def test_ca3_segunda_pasada_no_baja_nada(tmp_path: Path) -> None:
    """CA3. Una segunda pasada no baja nada (`PRESENT`)."""
    _run(tmp_path)
    store = FakePrivateDataStore()
    summary = _run(tmp_path, store)
    outcomes = {r.entry_id: r.outcome for r in summary.results}
    assert outcomes[OLD_AC_ID] is SyncOutcome.PRESENT
    assert summary.downloaded == 0
    assert store.downloads == []


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_ca4_guarda_de_ci_sin_cambios(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    """CA4. Las guardas de `CI`/`GITHUB_ACTIONS` y `GITHUB_REPOSITORY` no cambian."""
    monkeypatch.setenv(variable, "true")
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)

    def forbidden(_root: Path) -> None:
        raise AssertionError("no debía construir el almacén")

    monkeypatch.setattr(cli, "build_private_data_sync", forbidden)
    args = cli._build_parser().parse_args(
        [
            "datos-privados",
            "sincronizar",
            "--datos",
            str(tmp_path),
            "--fuente",
            HISTORICO,
            "--sustituidas",
            ROOT,
        ]
    )
    code = args.func(args)
    assert code == 1
