# ruff: noqa: E501
"""Historia #373: caducidad por lotes y borrado a petición de los avisos.

Un test por criterio; los docstrings copian el criterio (el `noqa` de fichero lo justifica).
Almacén en memoria y fecha inyectada; sin red.
"""

import ast
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.application.expire_notices import ExpireNoticesUseCase
from parcel_intel.domain.notice import NoticeStatus
from parcel_intel.domain.notice_moderation import contact_key, decision_key, pending_notice_key
from parcel_intel.domain.notice_withdrawal import withdrawal_key
from parcel_intel.ports.notice_store import NoticeBucket
from tests.application.moderation_support import (
    CODE,
    EMAIL,
    LAYER,
    MUNICIPALITY,
    OTHER_CODE,
    POINT_TEXT,
    TODAY,
    FakeTrails,
    put_notice,
)
from tests.application.notice_store_memory import InMemoryNoticeStore
from tests.application.test_expire_notices import PHOTO_KEY, PUBLISHED, _decide
from tests.cli.test_avisos_caducidad import (  # noqa: F401
    GUARDS,
    clean_env,
    credentials,
    memory_store,
    run,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("clean_env")]


@pytest.fixture
def store(request: pytest.FixtureRequest) -> InMemoryNoticeStore:
    result: InMemoryNoticeStore = request.getfixturevalue("memory_store")
    return result


PENDING = NoticeBucket.PENDIENTES
ROOT = Path(__file__).resolve().parents[2]


def test_ca1_simulacion_lista_por_plazo_sin_tocar_nada(
    store: InMemoryNoticeStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA1. Dado el almacén y una fecha de referencia, cuando se ejecuta `avisos caducidad` sin `--aplicar`, entonces lista qué se borraría por plazo (foto sin moderar > 3 meses, foto rechazada > 7 días, contacto > 30 días tras la decisión o > 120 desde la recepción, punto de avisos decididos) con código y motivo, sin tocar nada y sin mostrar fotos ni correos."""
    credentials(monkeypatch)
    put_notice(store, received="2026-08-01T10:00:00Z")  # sin moderar
    put_notice(store, code=OTHER_CODE)  # rechazado hace > 7 días
    _decide(
        store,
        code=OTHER_CODE,
        status=NoticeStatus.RECHAZADO,
        received_on=date(2026, 10, 25),
        decided_on=date(2026, 11, 1),
    )
    before = dict(store.objects)
    code, out, err = run(["caducidad"], tmp_path, capsys)
    assert code == 0 and store.objects == before
    assert f"{CODE}: foto — sin moderar" in out
    assert f"{OTHER_CODE}: foto — rechazada" in out
    assert f"{OTHER_CODE}: punto marcado — aviso decidido" in out
    assert f"{CODE}: contacto — " in out and f"{OTHER_CODE}: contacto — " in out
    assert EMAIL not in out + err and not any(t in out + err for t in POINT_TEXT)


def test_ca2_aplicar_borra_lo_listado_y_un_fallo_no_detiene_los_demas(
    store: InMemoryNoticeStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA2. Dado el mismo caso con `--aplicar`, cuando se ejecuta, entonces borra exactamente lo listado, conserva solo el registro de decisión sin datos personales y sale con 0; un fallo de borrado de un objeto no detiene los demás y sale con 1 nombrando el código."""
    credentials(monkeypatch)
    put_notice(store, received="2026-08-01T10:00:00Z")
    put_notice(store, code=OTHER_CODE)
    _decide(
        store,
        code=OTHER_CODE,
        status=NoticeStatus.RECHAZADO,
        received_on=date(2026, 10, 25),
        decided_on=date(2026, 11, 1),
    )
    code, _, _ = run(["caducidad", "--aplicar"], tmp_path, capsys)
    assert code == 0
    assert {key for (_, key) in store.objects} == {decision_key(OTHER_CODE)}

    put_notice(store, received="2026-08-01T10:00:00Z")
    real = store.delete

    def flaky(bucket: NoticeBucket, key: str) -> None:
        if key == pending_notice_key(CODE):
            from parcel_intel.ports.notice_store import NoticeStoreError

            raise NoticeStoreError("fallo sintético")
        real(bucket, key)

    store.delete = flaky  # type: ignore[method-assign]
    code, _, err = run(["caducidad", "--aplicar"], tmp_path, capsys)
    assert code == 1 and CODE in err
    assert (PENDING, contact_key(CODE)) not in store.objects


def test_ca3_borrar_a_peticion_retira_el_aviso(
    store: InMemoryNoticeStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dado un código de aviso, cuando se ejecuta `avisos borrar <código>`, entonces se borran foto, punto, contacto y la copia publicada si existe, el aviso pasa a `retirado` y se informa de que la copia sale del sitio en la siguiente publicación; un código desconocido sale con 1 sin revelar si existió."""
    credentials(monkeypatch)
    put_notice(store)
    _decide(store)
    code, out, _ = run(["borrar", CODE], tmp_path, capsys)
    assert code == 0 and "siguiente publicación" in out and "retirado" in out
    assert {key for (_, key) in store.objects} == {decision_key(CODE), withdrawal_key(CODE)}
    assert (PUBLISHED, PHOTO_KEY) not in store.objects
    code, out, err = run(["borrar", OTHER_CODE], tmp_path, capsys)
    assert code == 1 and out == "" and "no hay ningún dato con ese código" in err


def test_ca4_aviso_publicado_cuyo_tramo_ya_no_figura_se_lista_para_retirar() -> None:
    """CA4. Dado un aviso publicado cuyo tramo ya no figura entre los publicados, cuando se ejecuta `avisos caducidad`, entonces se lista su retirada."""
    store = InMemoryNoticeStore()
    _decide(store)
    use_case = ExpireNoticesUseCase(store, FakeTrails({(LAYER, MUNICIPALITY): frozenset()}))
    result = use_case.preview(TODAY)
    assert f"{CODE}: foto publicada — el tramo ya no figura entre los publicados" in result.lines


def test_ca5_verificar_sale_con_1_si_algo_supera_su_plazo() -> None:
    """CA5. Dado un `avisos verificar`, cuando se ejecuta, entonces comprueba que nada supera su plazo máximo (incluida la foto publicada de un aviso retirado) y sale con 1 si algo lo supera; sirve como comprobación periódica en local."""
    store = InMemoryNoticeStore()
    use_case = ExpireNoticesUseCase(store, FakeTrails())
    put_notice(store, received="2026-11-25T10:00:00Z")
    assert use_case.verify(TODAY).ok
    put_notice(store, code=OTHER_CODE, received="2026-08-01T10:00:00Z")
    assert not use_case.verify(TODAY).ok
    clean = InMemoryNoticeStore()
    _decide(clean)
    case = ExpireNoticesUseCase(clean, FakeTrails())
    case.delete_on_request(CODE, TODAY)
    assert case.verify(TODAY).ok
    clean.objects[(PUBLISHED, PHOTO_KEY)] = b"x"
    assert not case.verify(TODAY).ok


@pytest.mark.parametrize("guard", GUARDS)
@pytest.mark.parametrize(
    "argv", [["caducidad"], ["caducidad", "--aplicar"], ["borrar", CODE], ["verificar"]]
)
def test_ca6_con_ci_o_github_actions_se_niega(
    guard: str,
    argv: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. Dado un entorno con `CI` o `GITHUB_ACTIONS` definidas, cuando se ejecuta cualquier comando de esta historia, entonces se niega y sale con 1."""
    credentials(monkeypatch)
    monkeypatch.setenv(guard, "")
    code, out, err = run(argv, tmp_path, capsys)
    assert code == 1 and out == "" and "solo los lanza una moderadora" in err


def test_ca7_el_caso_de_uso_no_conoce_el_reloj_ni_adapters() -> None:
    """CA7. Dados los tests, entonces corren con el almacén en memoria y un reloj inyectado (solo `cli/` conoce la hora real)."""
    tree = ast.parse((ROOT / "src/parcel_intel/application/expire_notices.py").read_text())
    imported = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any("adapters" in module for module in imported)
    source = ast.unparse(tree)
    assert (
        "date.today" not in source and "datetime.now" not in source and "import time" not in source
    )
    # y los tests de los casos de uso pasan `today` y usan el almacén en memoria
    store = InMemoryNoticeStore()
    put_notice(store, received="2026-08-01T10:00:00Z")
    assert not ExpireNoticesUseCase(store, FakeTrails()).verify(date(2026, 12, 2)).ok
    assert ExpireNoticesUseCase(store, FakeTrails()).verify(date(2026, 8, 2)).ok
