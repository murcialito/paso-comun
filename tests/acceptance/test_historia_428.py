# ruff: noqa: E501
"""Historia #428: comandos `avisos listar|revisar|tapar|aprobar|rechazar` (moderación local) y runbook.

Un test por criterio. Los docstrings copian el criterio y pasan de 100 columnas: el `noqa` de
fichero lo justifica (partirlos alteraría el texto). Almacén en memoria, Pillow, fotos sintéticas,
un correo y un punto conocidos y el reloj fijo. CA9 (a mano contra los buckets de pruebas) se
comprueba aquí solo en lo documental.
"""

import json
from pathlib import Path

import pytest

from parcel_intel.cli import main
from parcel_intel.domain.notice import RejectionReason
from parcel_intel.domain.notice_moderation import (
    decision_key,
    parse_decision,
    parse_registry_record,
)
from parcel_intel.ports.notice_store import NoticeBucket
from tests.application.moderation_support import (
    CODE,
    EMAIL,
    MODERATOR,
    OTHER_CODE,
    POINT_TEXT,
    PUBLIC_URL,
    TODAY,
    all_output,
    make_case,
    prepare_ready,
    put_notice,
    write_zones,
)
from tests.application.notice_store_memory import InMemoryNoticeStore
from tests.application.test_moderate_notices import FailingDeleteStore, RacingStore

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PENDING = NoticeBucket.PENDIENTES
PUBLISHED = NoticeBucket.PUBLICADAS


def test_ca1_listar_una_linea_por_aviso_sin_decididos_ni_datos_personales(tmp_path: Path) -> None:
    """CA1 (#370 CA1, CA11). `avisos listar` muestra una línea por aviso pendiente sin decisión, en el formato de #370 §3, ordenada por días hasta caducar; no salen los decididos; un `aviso.json` no válido sale como `<código>: aviso no válido` y el comando sale con 1; imprime el almacenamiento total y el aviso del 80 % cuando toca. Ni `stdout` ni `stderr` contienen el correo, las coordenadas ni bytes de foto."""
    case = make_case(tmp_path)
    put_notice(case.store, code=CODE, received="2026-11-20T10:00:00Z")
    put_notice(case.store, code=OTHER_CODE, received="2026-09-10T10:00:00Z", has_contact=False)
    put_notice(case.store, code="ZZZZ-ZZZZ-ZZZZ")
    case.store.objects[(PENDING, "decisiones/ZZZZ-ZZZZ-ZZZZ.json")] = b"{}"
    ok = case.use_case.list_pending(TODAY)
    assert ok.ok and ok.lines[0].startswith(OTHER_CODE) and ok.lines[1].startswith(CODE)
    assert "ZZZZ" not in all_output(ok)
    assert ok.lines[-1].startswith("almacenamiento: ")
    case.store.objects[(PENDING, "pendientes/2222-3333-4444/aviso.json")] = b"{}"
    bad = case.use_case.list_pending(TODAY)
    assert not bad.ok and "2222-3333-4444: aviso no válido" in bad.lines
    out = all_output(ok, bad)
    assert EMAIL not in out and not any(t in out for t in POINT_TEXT)


def test_ca2_revisar_deja_el_espacio_local_sin_publicar_nada(tmp_path: Path) -> None:
    """CA2 (#370 CA2). `avisos revisar <código>` deja en `data/avisos/<código>/` el `aviso.json`, las fotos, una cuadrícula PNG por foto, `comprobacion.txt` y un fichero de zonas por foto (sin sobrescribir los editables si ya existen); imprime la lista de comprobación, `punto marcado: sí|no` y `tramo publicado: sí|no|capa no publicada`; no escribe nada en `PUBLICADAS` ni en `decisiones/`. Una foto con otro sha256 o fuera de la lista blanca JPEG falla nombrando la foto. Un código desconocido sale con 1."""
    case = make_case(tmp_path)
    put_notice(case.store)
    result = case.use_case.review(CODE)
    assert result.ok
    names = {p.name for p in case.folder.iterdir()}
    assert names >= {
        "aviso.json",
        "foto-1.jpg",
        "foto-2.jpg",
        "foto-1.cuadricula.png",
        "foto-2.cuadricula.png",
        "comprobacion.txt",
        "foto-1.zonas.txt",
        "foto-2.zonas.txt",
    }
    assert "punto marcado: sí" in result.lines and "tramo publicado: sí" in result.lines
    assert not any(op[0] in ("create", "delete") for op in case.store.operations)
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)
    assert (PENDING, decision_key(CODE)) not in case.store.objects
    assert not case.use_case.review(OTHER_CODE).ok
    from tests.application.moderation_support import jpeg_with_exif, synthetic_photo

    other = make_case(tmp_path / "otro")
    put_notice(other.store, photos=(synthetic_photo(), jpeg_with_exif()))
    failed = other.use_case.review(CODE)
    assert not failed.ok and "foto-2.jpg" in failed.errors[0]


def test_ca3_tapar_escribe_las_copias_o_no_deja_nada(tmp_path: Path) -> None:
    """CA3 (#370 CA3). `avisos tapar <código>` escribe `foto-N.publicar.jpg` y `tapado.json` (todo o nada); una zona demasiado pequeña o un fallo de opacidad sale con 1 nombrando foto y zona y no deja salida."""
    case = make_case(tmp_path)
    put_notice(case.store)
    assert case.use_case.review(CODE).ok
    write_zones(case, "foto-1.jpg", "10,10,200,150\n")
    assert case.use_case.redact(CODE).ok
    assert (case.folder / "foto-1.publicar.jpg").is_file()
    assert (case.folder / "foto-2.publicar.jpg").is_file()
    assert json.loads((case.folder / "tapado.json").read_text(encoding="utf-8"))["fotos"]

    small = make_case(tmp_path / "pequena")
    put_notice(small.store)
    assert small.use_case.review(CODE).ok
    write_zones(small, "foto-2.jpg", "300,300,305,305\n")
    result = small.use_case.redact(CODE)
    assert not result.ok and "zona 1 de foto-2.jpg" in result.errors[0]
    assert (
        not list(small.folder.glob("*.publicar.jpg"))
        and not (small.folder / "tapado.json").exists()
    )


def test_ca4_aprobar_publica_la_copia_y_escribe_la_propuesta_sin_codigo(tmp_path: Path) -> None:
    """CA4 (#370 CA4). `avisos aprobar <código> --moderador <usuario>`: sale con 1 si el usuario no está en `curated/avisos/moderadoras.json`, si falta un punto de la lista, si `tapado.json` no casa con las fotos, las zonas o las salidas, o si el tramo no está en `site/datos/<capa>/<ine>.geojson`. Si todo vale: sube las copias a `PUBLICADAS` como `fotos/<32 hex>.jpg`, escribe `decisiones/<código>.json`, borra `pendientes/<código>/` (originales y `aviso.json`), escribe `data/avisos/propuestas/<ine>/<id>.json` (`registro-aviso@1`, **sin código**, URL = `PASO_COMUN_AVISOS_URL_PUBLICA` + `/` + clave) y, si hay contacto, `comunicar.txt` (0600). El contacto sigue en `contacto/`. Imprime la ruta de la propuesta y que se lleve a `curated/avisos/` en una PR."""
    case = make_case(tmp_path)
    put_notice(case.store)
    prepare_ready(case, {"foto-1.jpg": "10,10,200,150\n"})
    assert not case.use_case.approve(CODE, "intrusa", TODAY).ok
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert result.ok, result.errors
    keys = sorted(k for (b, k) in case.store.objects if b is PUBLISHED)
    assert len(keys) == 2 and all(k.startswith("fotos/") and k.endswith(".jpg") for k in keys)
    decision = parse_decision(case.store.objects[(PENDING, decision_key(CODE))])
    assert [p.key for p in decision.published_photos] == keys
    assert sorted(k for (b, k) in case.store.objects if b is PENDING) == [
        f"contacto/{CODE}.json",
        f"decisiones/{CODE}.json",
    ]
    proposal = case.root / "propuestas" / "28043" / f"{decision.public_id}.json"
    record = parse_registry_record(proposal.read_bytes())
    assert [p.url for p in record.photos] == [f"{PUBLIC_URL}/{k}" for k in keys]
    assert CODE not in proposal.read_text(encoding="utf-8")
    assert (case.folder / "comunicar.txt").stat().st_mode & 0o777 == 0o600
    assert str(proposal) in "\n".join(result.lines) and "curated/avisos/28043/" in "\n".join(
        result.lines
    )


def test_ca5_rechazar_escribe_la_decision_sin_fotos_y_el_texto_a_comunicar(tmp_path: Path) -> None:
    """CA5 (#370 CA5). `avisos rechazar <código> --moderador <usuario> --motivo <motivo>` (solo los siete `RejectionReason`) escribe la decisión sin fotos, borra `aviso.json`, deja las fotos, escribe la propuesta con `estado: rechazado` y, si hay contacto, `comunicar.txt` con el texto de `CONTACT_MESSAGES`; imprime la fecha `decidido_en + 7` desde la que #373 borra las fotos."""
    case = make_case(tmp_path, public_url=None)
    put_notice(case.store)
    result = case.use_case.reject(CODE, MODERATOR, RejectionReason.IDENTIFICA_PERSONA, TODAY)
    assert result.ok
    decision = parse_decision(case.store.objects[(PENDING, decision_key(CODE))])
    assert decision.published_photos == () and decision.reason is RejectionReason.IDENTIFICA_PERSONA
    left = sorted(k for (b, k) in case.store.objects if b is PENDING)
    assert f"pendientes/{CODE}/aviso.json" not in left and f"pendientes/{CODE}/foto-1.jpg" in left
    proposal = case.root / "propuestas" / "28043" / f"{decision.public_id}.json"
    assert parse_registry_record(proposal.read_bytes()).status.value == "rechazado"
    assert "no se publicará" in (case.folder / "comunicar.txt").read_text(encoding="utf-8")
    assert "2026-12-09" in "\n".join(result.lines)
    parser = main._build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["avisos", "rechazar", CODE, "--moderador", "x", "--motivo", "otro"])


@pytest.mark.parametrize("guard", ["CI", "GITHUB_ACTIONS", "CLAUDECODE"])
@pytest.mark.parametrize("command", ["listar", "revisar", "tapar", "aprobar", "rechazar"])
def test_ca6_el_entorno_niega_cada_comando_sin_leer_credenciales(
    guard: str,
    command: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6 (#370 CA6, CA9). Con `CI`, `GITHUB_ACTIONS` o `CLAUDECODE` definidas (aunque vacías), cualquier comando de `avisos` sale con 1 sin leer credenciales; sin las variables de R2, sale con 1 nombrando solo las variables. Un test por variable y por comando."""
    from parcel_intel.adapters.notice_store_r2 import R2Config

    argv = {
        "listar": [],
        "revisar": [CODE],
        "tapar": [CODE],
        "aprobar": [CODE, "--moderador", MODERATOR],
        "rechazar": [CODE, "--moderador", MODERATOR, "--motivo", "con_metadatos"],
    }[command]
    for name in ("CI", "GITHUB_ACTIONS", "CLAUDECODE", "PASO_COMUN_R2_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(name, raising=False)
    args = main._build_parser().parse_args(["avisos", command, *argv])

    # sin variables de R2: sale con 1 y solo nombra variables
    monkeypatch.setenv("PASO_COMUN_R2_SECRET_ACCESS_KEY", "valor-secreto-sintetico")
    assert args.func(args) == 1
    err = capsys.readouterr().err
    assert "PASO_COMUN_R2_ACCOUNT_ID" in err and "valor-secreto-sintetico" not in err

    # con la variable de entorno prohibida: sale con 1 antes de leer credenciales
    monkeypatch.setenv(guard, "")
    monkeypatch.setattr(R2Config, "from_env", staticmethod(lambda env: pytest.fail("leyó")))
    assert args.func(args) == 1
    assert "solo los lanza una moderadora" in capsys.readouterr().err


def test_ca7_dos_decisiones_a_la_vez_y_fallos_a_mitad(tmp_path: Path) -> None:
    """CA7 (#370 CA10). Dos `aprobar` del mismo código (el segundo con la decisión ya escrita por otra moderadora): el segundo sale con 1 y borra las copias que subió. Un `aprobar` con un fallo inyectado en el borrado de `pendientes/`: sale con 1; repetirlo completa el borrado y la propuesta y dice «reanudado»; `rechazar` sobre un aprobado sale con 1."""
    racing = RacingStore()
    case = make_case(tmp_path / "carrera", store=racing)
    put_notice(racing)
    prepare_ready(case)
    second = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not second.ok and not any(b is PUBLISHED for (b, _) in racing.objects)

    failing = FailingDeleteStore()
    other = make_case(tmp_path / "fallo", store=failing)
    put_notice(failing)
    prepare_ready(other)
    failing.fail_on = "pendientes/"
    assert not other.use_case.approve(CODE, MODERATOR, TODAY).ok
    failing.fail_on = None
    resumed = other.use_case.approve(CODE, MODERATOR, TODAY)
    assert resumed.ok and f"{CODE}: reanudado" in resumed.lines
    assert list((other.root / "propuestas").glob("*/*.json"))
    assert not other.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY).ok


def test_ca8_sin_llm_ni_vision_automatica() -> None:
    """CA8 (#370 CA8). Un test recorre los imports de `application/moderate_notices.py`, `adapters/notice_files/`, `adapters/image_redaction/` y `adapters/notice_store_r2/` y no encuentra `deepseek`, `rule_authoring` ni librerías de visión (`cv2`, `face_recognition`, `mediapipe`, `dlib`)."""
    from tests.application.test_moderation_imports import (
        test_el_recorrido_detecta_un_import_prohibido,
        test_ningun_modulo_de_moderacion_importa_llm_ni_vision,
    )

    test_ningun_modulo_de_moderacion_importa_llm_ni_vision()
    import tempfile

    test_el_recorrido_detecta_un_import_prohibido(Path(tempfile.mkdtemp()))


def test_ca9_runbook_y_guia_de_la_moderadora() -> None:
    """CA9 (#370 CA7). [integración, a mano] `docs/runbook-avisos.md` gana la sección «Moderación de extremo a extremo»: enviar un aviso al Worker de pruebas, `revisar`, `tapar` con una zona, `aprobar` y otro `rechazar` contra los buckets de pruebas, comprobar en el panel que no quedan `pendientes/<código>/aviso.json` ni originales del aprobado, y una fila en el registro de pruebas. `docs/moderacion-avisos.md` es la guía de la moderadora (marcar zonas con la cuadrícula, la lista, qué hacer con `comunicar.txt`, borrarlo tras enviar el correo)."""
    runbook = (ROOT / "docs" / "runbook-avisos.md").read_text(encoding="utf-8")
    assert "## 11. Moderación de extremo a extremo" in runbook
    section = runbook.split("## 11. Moderación de extremo a extremo", 1)[1].split("## Registro", 1)[
        0
    ]
    for needle in (
        "Worker de pruebas",
        "avisos revisar",
        "avisos tapar",
        "avisos aprobar",
        "avisos rechazar",
        "aviso.json",
        "| Fecha | Quién | Resultado |",
    ):
        assert needle in section, needle
    guide = (ROOT / "docs" / "moderacion-avisos.md").read_text(encoding="utf-8")
    for needle in ("cuadrícula", "comprobacion.txt", "comunicar.txt", "borra el fichero"):
        assert needle in guide, needle


def test_ca10_claude_md_documenta_los_comandos_y_la_regla() -> None:
    """CA10. `CLAUDE.md` documenta los comandos (estilo de las demás líneas) y la regla: «Ningún agente, workflow ni sesión de Claude Code (tampoco en local) lanza los comandos `avisos` ni lee `data/avisos/`; los lanza una moderadora de `curated/avisos/moderadoras.json` desde su equipo»."""
    text = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    rule = (
        "Ningún agente, workflow ni sesión de Claude Code (tampoco en local) lanza los comandos "
        "`avisos` ni lee `data/avisos/`; los lanza una moderadora de "
        "`curated/avisos/moderadoras.json` desde su equipo"
    )
    assert rule in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for command in ("listar", "revisar", "tapar", "aprobar", "rechazar"):
        assert f"main avisos {command}" in text
    roster = json.loads((ROOT / "curated" / "avisos" / "moderadoras.json").read_text("utf-8"))
    assert roster == {"moderadoras": ["murcialito"]}
    assert InMemoryNoticeStore().objects == {}
