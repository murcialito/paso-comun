"""Aceptación de la historia #427: dominio de la moderación de avisos y tapado de fotos."""

import ast
import io
import json
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from PIL import Image, ImageCms

from parcel_intel.adapters.image_redaction import PillowPhotoRedactor
from parcel_intel.domain import notice_moderation
from parcel_intel.domain.jpeg_segments import inspect_jpeg
from parcel_intel.domain.notice import NoticeStance, NoticeStatus, RejectionReason
from parcel_intel.domain.notice_moderation import (
    FREE_TIER_BYTES,
    LIFECYCLE_PENDING_DAYS,
    MODERATION_CHECKLIST,
    OPACITY_INSET_PX,
    OPAQUE_MAX_CHANNEL,
    REASON_FOR_ITEM,
    STORAGE_WARNING_RATIO,
    ChecklistError,
    NoticeDecisionDocument,
    NoticeDocumentError,
    NoticeRecordError,
    PublishedPhoto,
    RedactionZone,
    RosterError,
    ZoneError,
    checklist_template,
    contact_key,
    days_to_expiry,
    decision_key,
    is_moderator,
    output_size,
    parse_checklist,
    parse_decision,
    parse_pending_notice,
    parse_registry_record,
    parse_roster,
    parse_zones,
    pending_notice_key,
    pending_photo_key,
    registry_record_from,
    serialize_decision,
    serialize_registry_record,
    storage_warning,
    verification_box,
)
from tests.adapters.image_redaction.photos import (
    jpeg_markers,
    noise_image,
    photo_with_noise_around,
    to_jpeg,
)
from tests.infra.nodo_worker import dump_constants, jpeg_samples, written_notices

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REDACTOR = PillowPhotoRedactor()
BIG = (1600, 1200)
CODE = "ABCD-0123-WXYZ"


def _box(zone: RedactionZone, src: tuple[int, int]) -> RedactionZone:
    box = verification_box(zone, src, output_size(*src))
    assert box is not None
    return box


def test_ca1_bloque_0_oraculo_de_opacidad() -> None:
    """Bloque 0 (lección de #241): antes de fijar `OPACITY_INSET_PX = 3` y
    `OPAQUE_MAX_CHANNEL = 40`,
    el desarrollador ejecuta el oráculo con una foto sintética de 1600 × 1200 con ruido blanco
    saturado alrededor de una zona de 40 × 40 px, reducida a 1024; si no pasa, sube el recorte a 4
    px o el umbral a 48 y anota en el ADR de #370 los valores probados y por qué; si ni así pasa,
    para y pregunta al fundador en #370."""
    assert (OPACITY_INSET_PX, OPAQUE_MAX_CHANNEL) == (3, 40)  # pasó con los valores iniciales
    worst = 0
    for seed, (x, y) in enumerate([(300, 300), (777, 555), (0, 0), (1560, 1160), (801, 399)]):
        zone = RedactionZone(x, y, x + 40, y + 40)
        source = to_jpeg(noise_image(BIG, seed), quality=95)
        out = REDACTOR.redact(source, (zone,), (1024, 768))
        worst = max(worst, REDACTOR.max_channel(out, (_box(zone, BIG),))[0])
    assert worst <= OPAQUE_MAX_CHANNEL


def test_ca2_dos_fotos_tapadas_y_comprobadas() -> None:
    """Dadas dos fotos sintéticas (una de 1600 × 1200 con tres zonas, una tocando la esquina y el
    borde; otra de 800 × 600 sin zonas), cuando se tapan con `PillowPhotoRedactor` y se
    comprueban, entonces la primera sale de 1024 × 768 y la segunda de 800 × 600 (no se amplía),
    `inspect_jpeg` acepta las dos, y `max_channel` en cada caja de `verification_box` es ≤
    `OPAQUE_MAX_CHANNEL`; con el relleno pintado a la mitad (doble que solo pinta media zona), la
    comprobación falla."""
    zones = (
        RedactionZone(0, 0, 120, 90),
        RedactionZone(700, 500, 800, 620),
        RedactionZone(1480, 1100, 1600, 1200),
    )
    first = to_jpeg(photo_with_noise_around(BIG, zones, seed=1))
    second = to_jpeg(photo_with_noise_around((800, 600), (), seed=2))
    out_1 = REDACTOR.redact(first, zones, output_size(*BIG))
    out_2 = REDACTOR.redact(second, (), output_size(800, 600))
    assert Image.open(io.BytesIO(out_1)).size == (1024, 768)
    assert Image.open(io.BytesIO(out_2)).size == (800, 600)
    assert inspect_jpeg(out_1).ok and inspect_jpeg(out_2).ok
    channels = REDACTOR.max_channel(out_1, tuple(_box(z, BIG) for z in zones))
    assert all(c <= OPAQUE_MAX_CHANNEL for c in channels)

    zone = zones[1]
    half = RedactionZone(zone.x0, zone.y0, zone.x0 + 50, zone.y1)
    out_half = REDACTOR.redact(first, (half,), output_size(*BIG))
    assert REDACTOR.max_channel(out_half, (_box(zone, BIG),))[0] > OPAQUE_MAX_CHANNEL


def test_ca3_la_salida_no_lleva_metadatos() -> None:
    """Dada una entrada con perfil ICC, EXIF (con GPS) y comentario construida con Pillow, pasada
    directamente al adapter, cuando se tapa, entonces la salida no lleva APP1, APP2, APP13 ni COM
    (la imagen se reconstruye con `Image.frombytes`)."""
    exif = Image.Exif()
    exif[0x010F] = "Fabricante"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (40.0, 8.0, 31.0), "W", (3.0, 24.0, 44.0)
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    dirty = to_jpeg(
        photo_with_noise_around((800, 600), (), seed=7),
        exif=exif.tobytes(),
        icc_profile=icc,
        comment=b"comentario",
    )
    assert {0xE1, 0xE2, 0xFE} <= set(jpeg_markers(dirty))
    out = REDACTOR.redact(dirty, (), (800, 600))
    assert not set(jpeg_markers(out)) & {0xE1, 0xE2, 0xED, 0xFE}
    assert inspect_jpeg(out).ok


def test_ca4_zonas_demasiado_pequenas_fuera_o_en_exceso() -> None:
    """Dada una zona que tras reducir y recortar queda por debajo de 2 × 2 px, o fuera de la foto, o
    con `x1 ≤ x0`, o un fichero con más de 50 zonas, cuando se parsea o se calcula su caja,
    entonces `ZoneError` (o `None` en `verification_box`) con el número de línea y sin repetir el
    contenido."""
    assert verification_box(RedactionZone(0, 0, 12, 12), BIG, (1024, 768)) is None
    assert verification_box(RedactionZone(790, 590, 810, 610), (800, 600), (800, 600)) is None
    for text, line in (("0,0,801,10", 1), ("# c\n10,10,5,20", 2)):
        with pytest.raises(ZoneError) as error:
            parse_zones(text, 800, 600)
        assert error.value.line == line and f"línea {line}" in str(error.value)
    many = "\n".join(f"{k},0,{k + 1},1" for k in range(51))
    with pytest.raises(ZoneError) as error:
        parse_zones(many, 800, 600)
    assert error.value.line == 51


def test_ca5_la_lista_blanca_jpeg_es_la_del_worker() -> None:
    """Dados los mismos bytes de `infra/avisos-worker/test/jpeg-sintetico.mjs` (válido, Exif, XMP,
    ICC, IPTC, Adobe APP14, COM, JFIF con miniatura y datos tras el EOI), cuando los inspeccionan
    `inspect_jpeg` y `inspeccionarJpeg` de `jpeg.js` (vía `tests/infra/nodo_worker.py`), entonces
    aceptan y rechazan lo mismo."""
    samples = jpeg_samples()
    for name in (
        "valido",
        "exif",
        "xmp",
        "icc",
        "iptc",
        "adobe_app14",
        "comentario",
        "jfif_con_miniatura",
        "datos_tras_eoi",
    ):
        assert name in samples
    assert samples["valido"]["ok"] is True
    for name, sample in samples.items():
        assert inspect_jpeg(bytes.fromhex(sample["hex"])).ok is sample["ok"], name


def test_ca6_aviso_json_como_lo_escribe_almacen_js() -> None:
    """Dado `aviso.json` tal como lo escribe `almacen.js` (con y sin punto, con una y dos fotos, con
    y sin contacto), cuando se parsea, entonces da el `PendingNoticeDocument` esperado; con una
    clave de más o de menos, `contrato` distinto de `aviso@1` o una foto con sha256 mal formado,
    `NoticeDocumentError` sin repetir valores; el `repr` del documento no contiene las coordenadas
    del punto."""
    avisos = written_notices()["avisos"]
    docs = {n: parse_pending_notice(a["aviso"].encode()) for n, a in avisos.items()}
    assert [len(d.photos) for d in docs.values()] == [
        len(json.loads(a["aviso"])["fotos"]) for a in avisos.values()
    ]
    assert {d.point is None for d in docs.values()} == {True, False}
    assert {d.has_contact for d in docs.values()} == {True, False}
    ref = docs["dos_fotos_con_punto_y_contacto"]
    assert ref.received_at == datetime(2026, 11, 29, 10, 15, 30, tzinfo=UTC)
    assert ref.stance is NoticeStance.CONFIRMA
    assert "3.412346" not in repr(ref) and "40.123457" not in repr(ref)

    raw = json.loads(avisos["dos_fotos_con_punto_y_contacto"]["aviso"])
    broken = [
        {**raw, "extra": 1},
        {k: v for k, v in raw.items() if k != "mayor_14"},
        {**raw, "contrato": "aviso@9"},
        {**raw, "fotos": [{**raw["fotos"][0], "sha256": "ZZ-secreto"}, raw["fotos"][1]]},
    ]
    for item in broken:
        with pytest.raises(NoticeDocumentError) as error:
            parse_pending_notice(json.dumps(item).encode())
        assert "secreto" not in str(error.value) and "aviso@9" not in str(error.value)


def test_ca7_claves_y_constantes_como_el_worker() -> None:
    """Dadas las claves y constantes del dominio, entonces coinciden con `almacen.js` (`claveAviso`,
    `claveFoto`, `claveContacto` sobre un código de ejemplo) y con `plazos.js`
    (`PLAZOS_DIAS.pendientes`, `CAPA_GRATUITA_BYTES`, `UMBRAL_AVISO`) por `dump_constants` o una
    línea de Node equivalente."""
    keys = written_notices()["claves"]
    code = keys["codigo"]
    assert pending_notice_key(code) == keys["aviso"]
    assert pending_photo_key(code, 1) == keys["foto1"]
    assert pending_photo_key(code, 2) == keys["foto2"]
    assert contact_key(code) == keys["contacto"]
    assert decision_key(code) == f"decisiones/{code}.json"
    constants = dump_constants()
    assert LIFECYCLE_PENDING_DAYS == constants["PLAZOS_DIAS"]["pendientes"]
    assert FREE_TIER_BYTES == constants["CAPA_GRATUITA_BYTES"]
    assert STORAGE_WARNING_RATIO == constants["UMBRAL_AVISO"]


def test_ca8_dias_hasta_caducar_y_aviso_de_almacenamiento() -> None:
    """Dado `days_to_expiry`, entonces es el menor de los dos plazos (casos: recibido el 30 nov —el
    dominio da 28 feb, el ciclo de vida 88 días—, recibido el 31 may, y uno ya caducado que da ≤ 0);
    `storage_warning` es verdadero desde el 80 % de 10 GB."""
    avisos = written_notices()["avisos"]
    base = json.loads(avisos["dos_fotos_con_punto_y_contacto"]["aviso"])

    def doc(received: str) -> notice_moderation.PendingNoticeDocument:
        return parse_pending_notice(
            json.dumps({**base, "recibido": f"{received}T08:00:00Z"}).encode()
        )

    nov30 = doc("2026-11-30")
    assert (date(2027, 2, 28) - date(2026, 11, 30)).days == 90  # el dominio
    assert days_to_expiry(nov30, date(2026, 11, 30)) == 88  # gana el ciclo de vida
    assert days_to_expiry(doc("2026-05-31"), date(2026, 5, 31)) == 88  # el dominio da 92
    assert days_to_expiry(doc("2026-01-10"), date(2026, 6, 1)) <= 0
    assert not storage_warning(7_999_999_999)
    assert storage_warning(8_000_000_000)


def test_ca9_lista_de_comprobacion() -> None:
    """Dada `MODERATION_CHECKLIST`, entonces tiene siete puntos con el texto literal del ADR 0058
    «Moderación» §2, `REASON_FOR_ITEM` es una biyección con `RejectionReason`,
    `checklist_template()` pasa por `parse_checklist` sin marcas y con todas, y una línea con otro
    texto, un id repetido o desordenado da `ChecklistError` con el número de línea."""
    adr = next((ROOT / "docs" / "adr").glob("0058-*.md")).read_text(encoding="utf-8")
    assert len(MODERATION_CHECKLIST) == 7
    assert all(f"- [ ] {item.text}" in adr for item in MODERATION_CHECKLIST)
    assert sorted(REASON_FOR_ITEM.values()) == sorted(RejectionReason)
    assert len(set(REASON_FOR_ITEM.values())) == 7
    template = checklist_template()
    assert parse_checklist(template) == frozenset()
    assert len(parse_checklist(template.replace("[ ]", "[x]"))) == 7
    lines = template.splitlines()
    cases = {
        "texto": [*lines[:2], lines[2] + " otro", *lines[3:]],
        "repetido": [*lines[:3], lines[2], *lines[4:]],
        "desordenado": [lines[0], lines[2], lines[1], *lines[3:]],
    }
    for name, content in cases.items():
        with pytest.raises(ChecklistError) as error:
            parse_checklist("\n".join(content))
        assert error.value.line is not None and f"línea {error.value.line}" in str(error.value), (
            name
        )


def _decision(approved: bool) -> NoticeDecisionDocument:
    photo = PublishedPhoto(f"fotos/{'1' * 32}.jpg", "a" * 64, 90_000, 1024, 768)
    return NoticeDecisionDocument(
        code=CODE,
        public_id="av-0123456789abcdef",
        municipality="28043",
        layer="candidatos",
        trail_public_id="0123456789abcdef",
        stance=NoticeStance.DESMIENTE,
        visit_month="2026-11",
        received_on=date(2026, 11, 29),
        status=NoticeStatus.APROBADO if approved else NoticeStatus.RECHAZADO,
        reason=None if approved else RejectionReason.CARAS_O_MATRICULAS,
        decided_on=date(2026, 12, 1),
        moderated_by="murcialito",
        published_photos=(photo,) if approved else (),
    )


def test_ca10_decision_y_registro() -> None:
    """Dadas `serialize_decision`/`parse_decision` (`decision-aviso@1`) y
    `serialize_registry_record`/`parse_registry_record` (`registro-aviso@1`), entonces van y vuelven
    sin pérdida, son reproducibles byte a byte, `rechazado` exige motivo y cero fotos, `aprobado`
    exige 1–2 fotos, licencia `CC0-1.0` y moderadora válida, y **el registro no tiene ninguna clave
    `codigo`** ni acepta una."""
    for approved in (True, False):
        decision = _decision(approved)
        raw = serialize_decision(decision)
        assert parse_decision(raw) == decision and serialize_decision(parse_decision(raw)) == raw
        record = registry_record_from(decision, "https://fotos.example.org")
        rec_raw = serialize_registry_record(record)
        assert parse_registry_record(rec_raw) == record
        assert serialize_registry_record(parse_registry_record(rec_raw)) == rec_raw
        assert "codigo" not in json.loads(rec_raw) and CODE.encode() not in rec_raw
        assert record.license == ("CC0-1.0" if approved else None)
        with pytest.raises(NoticeRecordError):
            parse_registry_record(json.dumps({**json.loads(rec_raw), "codigo": CODE}).encode())
    with pytest.raises(NoticeRecordError):
        NoticeDecisionDocument(**{**_decision(False).__dict__, "reason": None})
    with pytest.raises(NoticeRecordError):
        NoticeDecisionDocument(
            **{**_decision(False).__dict__, "published_photos": _decision(True).published_photos}
        )
    with pytest.raises(NoticeRecordError):
        NoticeDecisionDocument(**{**_decision(True).__dict__, "published_photos": ()})
    with pytest.raises(NoticeRecordError):
        NoticeDecisionDocument(**{**_decision(True).__dict__, "moderated_by": "no válido!"})
    approved_raw = json.loads(
        serialize_registry_record(registry_record_from(_decision(True), "https://x.org"))
    )
    with pytest.raises(NoticeRecordError):
        parse_registry_record(json.dumps({**approved_raw, "licencia": "CC-BY-4.0"}).encode())


def test_ca11_lista_de_moderadoras() -> None:
    """Dado `moderadoras.json` con otra clave, vacío, un usuario no válido o repetido con otras
    mayúsculas, cuando se parsea, entonces `RosterError`; `is_moderator` no distingue mayúsculas."""
    bad_rosters: tuple[dict[str, object], ...] = (
        {"otra": ["a"]},
        {"moderadoras": []},
        {"moderadoras": ["a b"]},
        {"moderadoras": ["Ana", "ana"]},
    )
    for bad in bad_rosters:
        with pytest.raises(RosterError):
            parse_roster(json.dumps(bad).encode())
    roster = parse_roster(json.dumps({"moderadoras": ["murcialito"]}).encode())
    assert is_moderator(roster, "MurciaLito") and not is_moderator(roster, "otra")


def test_ca12_capas_respetadas() -> None:
    """`lint-imports` en verde: `PIL` solo en `adapters/image_redaction/`; el dominio solo
    stdlib."""
    src = ROOT / "src" / "parcel_intel"
    for layer in ("domain", "ports", "application"):
        for path in (src / layer).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = (
                    [a.name for a in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""]
                    if isinstance(node, ast.ImportFrom)
                    else []
                )
                assert not any(n == "PIL" or n.startswith("PIL.") for n in names), path
    users = [
        p
        for p in src.rglob("*.py")
        if "from PIL" in p.read_text(encoding="utf-8")
        or "import PIL" in p.read_text(encoding="utf-8")
    ]
    assert all("adapters" in p.parts for p in users)
    assert (src / "adapters" / "image_redaction" / "pillow_redactor.py") in users
    linter = Path(sys.executable).with_name("lint-imports")
    resultado = subprocess.run(
        [str(linter)], cwd=ROOT, capture_output=True, text=True, check=False, timeout=300
    )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
