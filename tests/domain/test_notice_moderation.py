"""Dominio de la moderación de avisos (historia #427)."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from parcel_intel.domain.notice import NoticeStance, NoticeStatus, RejectionReason
from parcel_intel.domain.notice_moderation import (
    CONTACT_MESSAGES,
    FREE_TIER_BYTES,
    LIFECYCLE_PENDING_DAYS,
    MODERATION_CHECKLIST,
    OPACITY_INSET_PX,
    REASON_FOR_ITEM,
    STORAGE_WARNING_RATIO,
    ChecklistError,
    NoticeDecisionDocument,
    NoticeDocumentError,
    NoticeRecordError,
    PendingNoticeDocument,
    PublishedPhoto,
    RedactionZone,
    RosterError,
    ZoneError,
    checklist_template,
    contact_key,
    contact_message,
    days_to_expiry,
    decision_key,
    is_moderator,
    new_notice_public_id,
    new_photo_name,
    output_size,
    parse_checklist,
    parse_contact,
    parse_decision,
    parse_pending_notice,
    parse_registry_record,
    parse_roster,
    parse_zones,
    pending_notice_key,
    pending_photo_key,
    published_photo_key,
    registry_record_from,
    serialize_decision,
    serialize_registry_record,
    storage_warning,
    to_notice,
    verification_box,
)
from tests.infra.nodo_worker import dump_constants, written_notices

ADR_0058 = next(Path("docs/adr").glob("0058-*.md"))
CODE = "ABCD-0123-WXYZ"
SHA = "a" * 64


# --- Lista de comprobación (CA9) ------------------------------------------------------------
def test_la_lista_tiene_los_siete_puntos_literales_del_adr() -> None:
    adr = ADR_0058.read_text(encoding="utf-8")
    assert len(MODERATION_CHECKLIST) == 7
    for item in MODERATION_CHECKLIST:
        assert f"- [ ] {item.text}" in adr, item.id


def test_los_motivos_son_una_biyeccion_con_los_puntos() -> None:
    assert set(REASON_FOR_ITEM) == {i.id for i in MODERATION_CHECKLIST}
    assert sorted(REASON_FOR_ITEM.values()) == sorted(RejectionReason)


def test_la_plantilla_se_lee_sin_marcas_y_con_todas() -> None:
    template = checklist_template()
    assert parse_checklist(template) == frozenset()
    all_marked = template.replace("[ ]", "[x]")
    assert parse_checklist(all_marked) == {i.id for i in MODERATION_CHECKLIST}
    assert parse_checklist(template.replace("[ ] sin_metadatos", "[X] sin_metadatos")) == {
        "sin_metadatos"
    }


def _lines() -> list[str]:
    return checklist_template().splitlines()


@pytest.mark.parametrize("case", ["texto", "repetido", "desordenado", "sobra", "marca", "falta"])
def test_una_lista_mal_formada_da_error_con_su_linea(case: str) -> None:
    lines = _lines()  # línea 1 = cabecera; los puntos son las líneas 2 a 8
    if case == "texto":
        lines[3] = lines[3] + " y más"
    elif case == "repetido":
        lines[3] = lines[2]
    elif case == "desordenado":
        lines[2], lines[3] = lines[3], lines[2]
    elif case == "sobra":
        lines.append("[ ] sin_metadatos — otra")
    elif case == "marca":
        lines[3] = "(x)" + lines[3][3:]
    else:
        lines.pop()
    with pytest.raises(ChecklistError) as error:
        parse_checklist("\n".join(lines))
    if case == "falta":
        assert error.value.line is None
    else:
        expected = {"texto": 4, "repetido": 4, "desordenado": 3, "sobra": 9, "marca": 4}[case]
        assert error.value.line == expected
        assert f"línea {expected}" in str(error.value)
    assert "otra" not in str(error.value)


def test_lineas_vacias_y_comentarios_se_ignoran() -> None:
    text = "\n\n# nota\n" + checklist_template() + "\n# fin\n"
    assert parse_checklist(text) == frozenset()


# --- aviso.json y claves (CA6, CA7) ----------------------------------------------------------
_WRITTEN = written_notices()


@pytest.mark.parametrize("name", sorted(_WRITTEN["avisos"]))
def test_aviso_json_tal_como_lo_escribe_almacen_js(name: str) -> None:
    written = _WRITTEN["avisos"][name]
    doc = parse_pending_notice(written["aviso"].encode())
    raw = json.loads(written["aviso"])
    assert doc.code == CODE
    assert doc.received_at == datetime(2026, 11, 29, 10, 15, 30, tzinfo=UTC)
    assert (doc.municipality, doc.layer, doc.trail_public_id) == (
        "28043",
        "discrepancias",
        "0123456789abcdef",
    )
    assert (doc.stance, doc.visit_month) == (NoticeStance.CONFIRMA, "2026-11")
    assert doc.point == (None if raw["punto"] is None else tuple(raw["punto"]))
    assert doc.has_contact is (written["contacto"] is not None)
    assert [p.name for p in doc.photos] == [f["nombre"] for f in raw["fotos"]]
    assert [(p.sha256, p.size, p.width, p.height) for p in doc.photos] == [
        (f["sha256"], f["bytes"], f["ancho"], f["alto"]) for f in raw["fotos"]
    ]
    if written["contacto"] is not None:
        assert parse_contact(written["contacto"].encode()) == "alguien@example.org" or (
            parse_contact(written["contacto"].encode()).endswith("@example.org")
        )


def _written_raw() -> dict[str, object]:
    loaded: dict[str, object] = json.loads(
        _WRITTEN["avisos"]["dos_fotos_con_punto_y_contacto"]["aviso"]
    )
    return loaded


def _mutated(**changes: object) -> bytes:
    raw = _written_raw()
    for key, value in changes.items():
        if value is KeyError:
            del raw[key]
        else:
            raw[key] = value
    return json.dumps(raw).encode()


@pytest.mark.parametrize(
    "changes",
    [
        {"extra": 1},
        {"punto": KeyError},
        {"contrato": "aviso@2"},
        {"codigo": "no-es-un-codigo"},
        {"recibido": "2026-13-45T10:15:30Z"},
        {"recibido": "2026-11-29 10:15:30"},
        {"municipio": "2804"},
        {"capa": "otra"},
        {"trail_public_id": "XYZ"},
        {"sentido": "quizá"},
        {"mes_visita": "2026-13"},
        {"mayor_14": False},
        {"tiene_contacto": "si"},
        {"punto": [1.0]},
        {"punto": [True, 2.0]},
        {"punto": ["a", "b"]},
        {"fotos": []},
        {"fotos": "rarisimo"},
    ],
)
def test_un_aviso_que_no_es_del_contrato_se_rechaza_sin_repetir_valores(
    changes: dict[str, object],
) -> None:
    with pytest.raises(NoticeDocumentError) as error:
        parse_pending_notice(_mutated(**changes))
    message = str(error.value)
    for value in changes.values():
        if isinstance(value, str) and value not in ("", "si"):
            assert value not in message


def test_una_foto_con_sha256_mal_formado_o_clave_de_mas_se_rechaza() -> None:
    for patch in (
        {"sha256": "XYZ"},
        {"sha256": "A" * 64},
        {"nombre": "foto-2.jpg"},
        {"ancho": 1601},
        {"alto": 0},
        {"bytes": 1_000_001},
        {"bytes": True},
        {"extra": 1},
    ):
        raw = _written_raw()
        photos = raw["fotos"]
        assert isinstance(photos, list)
        photos[0].update(patch)
        with pytest.raises(NoticeDocumentError):
            parse_pending_notice(json.dumps(raw).encode())
    raw = _written_raw()
    photos = raw["fotos"]
    assert isinstance(photos, list)
    del photos[0]["alto"]
    with pytest.raises(NoticeDocumentError):
        parse_pending_notice(json.dumps(raw).encode())


def test_json_no_valido_o_con_claves_repetidas_se_rechaza() -> None:
    for raw in (b"no json", b"[]", b'{"contrato": 1, "contrato": 2}', b"\xff\xfe"):
        with pytest.raises(NoticeDocumentError):
            parse_pending_notice(raw)


def test_el_repr_del_documento_no_contiene_el_punto() -> None:
    doc = parse_pending_notice(
        _WRITTEN["avisos"]["dos_fotos_con_punto_y_contacto"]["aviso"].encode()
    )
    assert doc.point == (-3.412346, 40.123457)
    for text in (repr(doc), str(doc), repr(doc.photos)):
        assert "3.412346" not in text
        assert "40.123457" not in text
    assert "point" not in repr(doc)


def test_to_notice_usa_la_fecha_utc_de_recepcion() -> None:
    doc = parse_pending_notice(_WRITTEN["avisos"]["una_foto_con_punto"]["aviso"].encode())
    notice = to_notice(doc)
    assert (notice.notice_code, notice.received_on) == (CODE, date(2026, 11, 29))
    assert notice.status is NoticeStatus.PENDIENTE


def test_el_contacto_mal_formado_se_rechaza() -> None:
    for raw in (b'{"codigo": "x"}', b'{"codigo": "ABCD-0123-WXYZ", "correo": "", "recibido": "x"}'):
        with pytest.raises(NoticeDocumentError):
            parse_contact(raw)


def test_las_claves_coinciden_con_almacen_js() -> None:
    keys = _WRITTEN["claves"]
    assert pending_notice_key(keys["codigo"]) == keys["aviso"]
    assert pending_photo_key(keys["codigo"], 1) == keys["foto1"]
    assert pending_photo_key(keys["codigo"], 2) == keys["foto2"]
    assert contact_key(keys["codigo"]) == keys["contacto"]
    assert decision_key(CODE) == f"decisiones/{CODE}.json"
    name = "0123456789abcdef0123456789abcdef"
    assert published_photo_key(name) == f"fotos/{name}.jpg"


def test_una_clave_con_un_codigo_o_nombre_no_validos_falla() -> None:
    calls: tuple[Callable[[], str], ...] = (
        lambda: pending_notice_key("../etc"),
        lambda: pending_photo_key(CODE, 3),
        lambda: contact_key("abc"),
        lambda: decision_key("ABCD-0123"),
        lambda: published_photo_key("../x"),
    )
    for call in calls:
        with pytest.raises(ValueError, match=r"."):
            call()


def test_las_constantes_coinciden_con_plazos_js() -> None:
    constants = dump_constants()
    assert LIFECYCLE_PENDING_DAYS == constants["PLAZOS_DIAS"]["pendientes"]
    assert FREE_TIER_BYTES == constants["CAPA_GRATUITA_BYTES"]
    assert STORAGE_WARNING_RATIO == constants["UMBRAL_AVISO"]


def test_los_ids_aleatorios_tienen_su_forma() -> None:
    assert new_notice_public_id() != new_notice_public_id()
    assert len(new_photo_name()) == 32
    assert published_photo_key(new_photo_name()).startswith("fotos/")


# --- Plazos (CA8) -----------------------------------------------------------------------------
def _doc(received: str) -> PendingNoticeDocument:
    raw = _written_raw()
    raw["recibido"] = f"{received}T08:00:00Z"
    return parse_pending_notice(json.dumps(raw).encode())


def test_dias_hasta_caducar_es_el_menor_de_los_dos_plazos() -> None:
    nov30 = _doc("2026-11-30")
    assert days_to_expiry(nov30, date(2026, 11, 30)) == 88  # dominio: 28 feb = 90 días
    assert days_to_expiry(nov30, date(2026, 12, 10)) == 78
    may31 = _doc("2026-05-31")
    assert days_to_expiry(may31, date(2026, 5, 31)) == 88  # dominio: 31 ago = 92 días
    # Con el ciclo de vida a 88 días y tres meses de calendario (≥ 89), gana siempre el ciclo.
    assert days_to_expiry(nov30, date(2027, 2, 27)) == -1  # dominio: 1 día


def test_un_aviso_ya_caducado_da_cero_o_menos() -> None:
    old = _doc("2026-01-10")
    assert days_to_expiry(old, date(2026, 6, 1)) <= 0
    assert days_to_expiry(old, date(2026, 4, 8)) == 0


def test_el_aviso_de_almacenamiento_empieza_en_el_ochenta_por_ciento() -> None:
    assert not storage_warning(0)
    assert not storage_warning(7_999_999_999)
    assert storage_warning(8_000_000_000)
    assert storage_warning(10 * 10**9)


# --- Zonas y geometría (CA4) -----------------------------------------------------------------
def test_zonas_validas_comentarios_y_fichero_vacio() -> None:
    text = "# cara\n10,20,110,220\n\n  0 , 0 , 5 , 5 \n"
    assert parse_zones(text, 1600, 1200) == (
        RedactionZone(10, 20, 110, 220),
        RedactionZone(0, 0, 5, 5),
    )
    assert parse_zones("", 800, 600) == ()
    assert parse_zones("# nada\n", 800, 600) == ()


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("10,10,5,20", 1),  # x1 ≤ x0
        ("10,10,10,20", 1),
        ("\n10,10,20,5", 2),  # y1 ≤ y0
        ("0,0,801,10", 1),  # fuera de la foto
        ("0,0,10,601", 1),
        ("# c\n1,2,3", 2),
        ("a,b,c,d", 1),
        ("-1,0,10,10", 1),
        ("1,2,3,4,5", 1),
    ],
)
def test_una_zona_mal_formada_da_error_con_su_linea_sin_repetir_el_contenido(
    text: str, line: int
) -> None:
    with pytest.raises(ZoneError) as error:
        parse_zones(text, 800, 600)
    assert error.value.line == line
    assert f"línea {line}" in str(error.value)
    assert "a,b" not in str(error.value)


def test_mas_de_cincuenta_zonas_se_rechazan() -> None:
    fifty = "\n".join(f"{k},0,{k + 1},1" for k in range(50))
    assert len(parse_zones(fifty, 800, 600)) == 50
    with pytest.raises(ZoneError) as error:
        parse_zones(fifty + "\n60,0,61,1", 800, 600)
    assert error.value.line == 51


def test_tamano_de_salida() -> None:
    assert output_size(1600, 1200) == (1024, 768)
    assert output_size(1200, 1600) == (768, 1024)
    assert output_size(800, 600) == (800, 600)
    assert output_size(1024, 1024) == (1024, 1024)
    assert output_size(1025, 1) == (1024, 1)  # nunca 0
    assert output_size(1599, 1201) == (1024, 769)  # 1201 × 1024 / 1599 = 769,1
    assert output_size(1500, 1001) == (1024, 683)  # 683,3
    assert output_size(1000, 1) == (1000, 1)


def test_caja_de_verificacion_escala_hacia_dentro_y_recorta() -> None:
    zone = RedactionZone(300, 300, 340, 340)
    box = verification_box(zone, (1600, 1200), (1024, 768))
    # 300 × 0,64 = 192; 340 × 0,64 = 217,6 → [192, 217) y 3 px por lado.
    assert box == RedactionZone(192 + OPACITY_INSET_PX, 192 + OPACITY_INSET_PX, 217 - 3, 217 - 3)
    unscaled = verification_box(RedactionZone(10, 10, 30, 30), (800, 600), (800, 600))
    assert unscaled == RedactionZone(13, 13, 27, 27)
    # `ceil` en el origen: 301 × 0,64 = 192,64 → 193.
    assert verification_box(RedactionZone(301, 301, 341, 341), (1600, 1200), (1024, 768)) == (
        RedactionZone(193 + 3, 193 + 3, 218 - 3, 218 - 3)
    )


def test_una_zona_demasiado_pequena_o_fuera_no_tiene_caja() -> None:
    assert (
        verification_box(RedactionZone(0, 0, 7, 7), (800, 600), (800, 600)) is None
    )  # 1 × 1 tras recortar
    assert verification_box(RedactionZone(0, 0, 8, 8), (800, 600), (800, 600)) == RedactionZone(
        3, 3, 5, 5
    )  # 2 × 2
    assert verification_box(RedactionZone(0, 0, 40, 6), (800, 600), (800, 600)) is None
    assert verification_box(RedactionZone(790, 590, 810, 610), (800, 600), (800, 600)) is None
    assert verification_box(RedactionZone(0, 0, 12, 12), (1600, 1200), (1024, 768)) is None


def test_una_zona_con_coordenadas_invalidas_no_se_construye() -> None:
    for args in ((5, 0, 5, 10), (0, 5, 10, 5), (-1, 0, 5, 5)):
        with pytest.raises(ValueError, match="Zona"):
            RedactionZone(*args)


# --- Decisión y registro (CA10) --------------------------------------------------------------
def _photo(k: int = 1) -> PublishedPhoto:
    return PublishedPhoto(f"fotos/{str(k) * 32}.jpg", SHA, 90_000, 1024, 768)


def _decision(
    status: NoticeStatus = NoticeStatus.APROBADO,
    reason: RejectionReason | None = None,
    photos: tuple[PublishedPhoto, ...] | None = None,
    moderator: str = "murcialito",
) -> NoticeDecisionDocument:
    if photos is None:
        photos = (_photo(),) if status is NoticeStatus.APROBADO else ()
    return NoticeDecisionDocument(
        code=CODE,
        public_id="av-0123456789abcdef",
        municipality="28043",
        layer="discrepancias",
        trail_public_id="0123456789abcdef",
        stance=NoticeStance.CONFIRMA,
        visit_month="2026-11",
        received_on=date(2026, 11, 29),
        status=status,
        reason=reason,
        decided_on=date(2026, 12, 1),
        moderated_by=moderator,
        published_photos=photos,
    )


def test_la_decision_va_y_vuelve_sin_perdida_y_es_reproducible() -> None:
    for decision in (
        _decision(),
        _decision(photos=(_photo(1), _photo(2))),
        _decision(NoticeStatus.RECHAZADO, RejectionReason.CARAS_O_MATRICULAS),
    ):
        raw = serialize_decision(decision)
        assert parse_decision(raw) == decision
        assert serialize_decision(parse_decision(raw)) == raw
        assert raw.endswith(b"\n")
    assert json.loads(serialize_decision(_decision()))["contrato"] == "decision-aviso@1"


@pytest.mark.parametrize(
    "build",
    [
        lambda: _decision(NoticeStatus.RECHAZADO, None),
        lambda: _decision(NoticeStatus.RECHAZADO, RejectionReason.CON_METADATOS, (_photo(),)),
        lambda: _decision(NoticeStatus.APROBADO, None, ()),
        lambda: _decision(NoticeStatus.APROBADO, None, (_photo(1), _photo(2), _photo(3))),
        lambda: _decision(NoticeStatus.APROBADO, RejectionReason.CON_METADATOS),
        lambda: _decision(moderator="no válido!"),
        lambda: _decision(NoticeStatus.PENDIENTE),
    ],
)
def test_una_decision_incoherente_no_se_construye(build: object) -> None:
    with pytest.raises(NoticeRecordError):
        build()  # type: ignore[operator]


def test_el_registro_no_lleva_codigo_ni_lo_acepta() -> None:
    record = registry_record_from(_decision(), "https://fotos.example.org")
    raw = serialize_registry_record(record)
    assert b"codigo" not in raw
    assert CODE.encode() not in raw
    assert "codigo" not in json.loads(raw)
    with_code = json.loads(raw)
    with_code["codigo"] = CODE
    with pytest.raises(NoticeRecordError):
        parse_registry_record(json.dumps(with_code).encode())


def test_el_registro_va_y_vuelve_sin_perdida_y_es_reproducible() -> None:
    for decision in (
        _decision(photos=(_photo(1), _photo(2))),
        _decision(NoticeStatus.RECHAZADO, RejectionReason.IDENTIFICA_PERSONA),
    ):
        record = registry_record_from(decision, "https://fotos.example.org")
        raw = serialize_registry_record(record)
        assert parse_registry_record(raw) == record
        assert serialize_registry_record(parse_registry_record(raw)) == raw
    approved = parse_registry_record(
        serialize_registry_record(registry_record_from(_decision(), "https://fotos.example.org"))
    )
    assert approved.license == "CC0-1.0"
    assert approved.photos[0].url == f"https://fotos.example.org/{_photo().key}"
    rejected = registry_record_from(
        _decision(NoticeStatus.RECHAZADO, RejectionReason.CON_METADATOS), "https://x.org"
    )
    assert rejected.license is None and rejected.photos == ()


def test_el_registro_exige_licencia_motivo_y_fotos_coherentes() -> None:
    raw = json.loads(
        serialize_registry_record(registry_record_from(_decision(), "https://fotos.example.org"))
    )
    patches: tuple[dict[str, object], ...] = (
        {"licencia": None},
        {"licencia": "CC-BY-4.0"},
        {"fotos": []},
        {"motivo": "con_metadatos"},
        {"moderado_por": "no válido!"},
        {"estado": "caducado"},
        {"estado": "pendiente"},
        {"id": "av-xyz"},
        {"decidido_en": "2026-12-32"},
    )
    for patch in patches:
        with pytest.raises(NoticeRecordError):
            parse_registry_record(json.dumps({**raw, **patch}).encode())
    bad_photo = json.loads(json.dumps(raw))
    bad_photo["fotos"][0]["url"] = "http://otra.example.org/x.jpg"
    with pytest.raises(NoticeRecordError):
        parse_registry_record(json.dumps(bad_photo).encode())
    missing = dict(raw)
    del missing["licencia"]
    with pytest.raises(NoticeRecordError):
        parse_registry_record(json.dumps(missing).encode())


def test_el_registro_rechazado_exige_cero_fotos_y_sin_licencia() -> None:
    raw = json.loads(
        serialize_registry_record(
            registry_record_from(
                _decision(NoticeStatus.RECHAZADO, RejectionReason.CON_METADATOS), "https://x.org"
            )
        )
    )
    for patch in ({"licencia": "CC0-1.0"}, {"motivo": None}):
        with pytest.raises(NoticeRecordError):
            parse_registry_record(json.dumps({**raw, **patch}).encode())


@pytest.mark.parametrize("url", ["http://x.org", "https://x.org/", "https://x.org?a=1", "x.org"])
def test_la_url_base_publica_debe_ser_https_sin_barra_ni_consulta(url: str) -> None:
    with pytest.raises(NoticeRecordError):
        registry_record_from(_decision(), url)


def test_una_decision_con_clave_de_mas_o_de_menos_se_rechaza() -> None:
    raw = json.loads(serialize_decision(_decision()))
    for broken in ({**raw, "correo": "a@b.c"}, {k: v for k, v in raw.items() if k != "motivo"}):
        with pytest.raises(NoticeRecordError):
            parse_decision(json.dumps(broken).encode())
    with pytest.raises(NoticeRecordError):
        parse_decision(json.dumps({**raw, "contrato": "decision-aviso@2"}).encode())


# --- Moderadoras (CA11) -----------------------------------------------------------------------
def test_la_lista_de_moderadoras_valida_y_no_distingue_mayusculas() -> None:
    roster = parse_roster(json.dumps({"moderadoras": ["murcialito", "Otra-Persona"]}).encode())
    assert roster.moderators == ("murcialito", "Otra-Persona")
    assert is_moderator(roster, "MURCIALITO")
    assert is_moderator(roster, "otra-persona")
    assert not is_moderator(roster, "alguien")
    assert not is_moderator(roster, "")
    assert not is_moderator(roster, "no válido!")


@pytest.mark.parametrize(
    "raw",
    [
        {"otra": ["a"]},
        {"moderadoras": ["a"], "extra": 1},
        {"moderadoras": []},
        {"moderadoras": "a"},
        {"moderadoras": ["a b"]},
        {"moderadoras": [""]},
        {"moderadoras": [1]},
        {"moderadoras": ["Ana", "ana"]},
        {},
    ],
)
def test_una_lista_de_moderadoras_no_valida_da_error(raw: dict[str, object]) -> None:
    with pytest.raises(RosterError):
        parse_roster(json.dumps(raw).encode())
    with pytest.raises(RosterError):
        parse_roster(b"no json")


# --- Textos para quien envió el aviso ---------------------------------------------------------
def test_los_textos_para_comunicar_la_decision() -> None:
    assert contact_message(CODE, NoticeStatus.APROBADO) == CONTACT_MESSAGES["aprobado"].format(
        codigo=CODE
    )
    text = contact_message(CODE, NoticeStatus.RECHAZADO, RejectionReason.CARAS_O_MATRICULAS)
    assert MODERATION_CHECKLIST[3].text in text and CODE in text
    for status, reason in (
        (NoticeStatus.APROBADO, RejectionReason.CON_METADATOS),
        (NoticeStatus.RECHAZADO, None),
        (NoticeStatus.CADUCADO, None),
    ):
        with pytest.raises(ValueError, match=r"."):
            contact_message(CODE, status, reason)
