"""Caducidad por lotes, borrado a petición y verificación de avisos (historia #373)."""

import json
from datetime import date

from parcel_intel.application.expire_notices import ExpireNoticesUseCase
from parcel_intel.domain.notice import NoticeStance, NoticeStatus, RejectionReason
from parcel_intel.domain.notice_moderation import (
    NoticeDecisionDocument,
    PublishedPhoto,
    contact_key,
    decision_key,
    pending_notice_key,
    pending_photo_key,
    serialize_decision,
)
from parcel_intel.domain.notice_withdrawal import parse_withdrawal, withdrawal_key
from parcel_intel.ports.notice_store import NoticeBucket, NoticeStoreError
from tests.application.moderation_support import (
    CODE,
    EMAIL,
    LAYER,
    MUNICIPALITY,
    OTHER_CODE,
    POINT_TEXT,
    TODAY,
    TRAIL,
    FakeTrails,
    put_notice,
)
from tests.application.notice_store_memory import InMemoryNoticeStore

PENDING = NoticeBucket.PENDIENTES
PUBLISHED = NoticeBucket.PUBLICADAS
PHOTO_KEY = "fotos/" + "a" * 32 + ".jpg"
SHA = "b" * 64


def _case(
    trails: FakeTrails | None = None,
) -> tuple[ExpireNoticesUseCase, InMemoryNoticeStore]:
    store = InMemoryNoticeStore()
    return ExpireNoticesUseCase(store, trails or FakeTrails()), store


def _decide(
    store: InMemoryNoticeStore,
    code: str = CODE,
    status: NoticeStatus = NoticeStatus.APROBADO,
    decided_on: date = date(2026, 11, 25),
    received_on: date = date(2026, 11, 20),
) -> None:
    approved = status is NoticeStatus.APROBADO
    document = NoticeDecisionDocument(
        code=code,
        public_id="av-0000000000000001",
        municipality=MUNICIPALITY,
        layer=LAYER,
        trail_public_id=TRAIL,
        stance=NoticeStance.CONFIRMA,
        visit_month="2026-10",
        received_on=received_on,
        status=status,
        reason=None if approved else RejectionReason.CON_METADATOS,
        decided_on=decided_on,
        moderated_by="murcialito",
        published_photos=(PublishedPhoto(PHOTO_KEY, SHA, 10, 1024, 768),) if approved else (),
    )
    store.objects[(PENDING, decision_key(code))] = serialize_decision(document)
    if approved:
        store.objects[(PUBLISHED, PHOTO_KEY)] = b"publicada"


def _all(*results: object) -> str:
    return json.dumps([getattr(r, "lines", ()) + getattr(r, "errors", ()) for r in results])


def test_sin_moderar_pasados_tres_meses_lista_foto_punto_y_contacto() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-08-01T10:00:00Z")
    result = use_case.preview(TODAY)
    assert result.ok
    text = "\n".join(result.lines)
    assert f"{CODE}: foto — sin moderar" in text
    assert f"{CODE}: punto marcado — sin moderar" in text
    assert f"{CODE}: contacto —" in text
    assert "resumen: 4 objetos de 1 avisos" in text


def test_dentro_de_plazo_no_se_lista_nada() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-11-20T10:00:00Z")
    result = use_case.preview(TODAY)
    assert result.ok and "nada que borrar" in result.lines


def test_la_simulacion_no_toca_nada_ni_muestra_datos_personales() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-08-01T10:00:00Z")
    before = dict(store.objects)
    result = use_case.preview(TODAY)
    assert store.objects == before
    assert not any(op[0] in ("delete", "create") for op in store.operations)
    out = _all(result)
    assert EMAIL not in out and not any(t in out for t in POINT_TEXT)
    assert "pendientes/" not in out and "foto-1.jpg" not in out


def test_foto_rechazada_se_lista_a_los_siete_dias_y_no_antes() -> None:
    use_case, store = _case()
    _decide(store, status=NoticeStatus.RECHAZADO, decided_on=date(2026, 11, 26))
    put_notice(store)
    store.objects.pop((PENDING, pending_notice_key(CODE)))  # el punto ya se borró al decidir
    store.objects.pop((PENDING, contact_key(CODE)))
    assert "nada que borrar" in use_case.preview(date(2026, 12, 2)).lines  # día 6
    result = use_case.preview(date(2026, 12, 3))  # día 7
    assert sum("foto — rechazada" in line for line in result.lines) == 2


def test_contacto_a_los_30_dias_de_la_decision_y_maximo_120_desde_recepcion() -> None:
    use_case, store = _case()
    _decide(store, decided_on=date(2026, 11, 25))
    store.objects[(PENDING, contact_key(CODE))] = json.dumps(
        {"codigo": CODE, "correo": EMAIL, "recibido": "2026-11-20T10:00:00Z"}
    ).encode()
    assert "nada que borrar" in use_case.preview(date(2026, 12, 24)).lines  # día 29
    assert any("contacto" in line for line in use_case.preview(date(2026, 12, 25)).lines)
    # decidido muy tarde: manda el máximo de 120 días desde la recepción
    store.objects.pop((PENDING, decision_key(CODE)))
    _decide(store, decided_on=date(2027, 3, 1))
    assert any("contacto" in line for line in use_case.preview(date(2027, 3, 20)).lines)  # día 120


def test_punto_de_un_aviso_decidido_se_lista() -> None:
    use_case, store = _case()
    _decide(store)
    put_notice(store, has_contact=False)
    result = use_case.preview(TODAY)
    assert f"{CODE}: punto marcado — aviso decidido: el punto marcado ya no se conserva" in (
        result.lines
    )
    assert any("original de un aviso aprobado" in line for line in result.lines)


def test_aplicar_borra_exactamente_lo_listado_y_conserva_la_decision() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-08-01T10:00:00Z")  # caducado
    put_notice(store, code=OTHER_CODE, received="2026-11-25T10:00:00Z")  # vigente
    _decide(store, code="ZZZZ-ZZZZ-ZZZZ")
    listed = use_case.preview(TODAY)
    result = use_case.apply(TODAY)
    assert result.ok and not result.errors
    assert len([x for x in result.lines if x.startswith("borrado ")]) == 4
    assert listed.lines[-1] == "simulación: no se ha tocado nada; añade --aplicar para borrar"
    remaining = {key for (_, key) in store.objects}
    assert remaining == {
        pending_notice_key(OTHER_CODE),
        pending_photo_key(OTHER_CODE, 1),
        pending_photo_key(OTHER_CODE, 2),
        contact_key(OTHER_CODE),
        decision_key("ZZZZ-ZZZZ-ZZZZ"),
        PHOTO_KEY,
    }


def test_un_fallo_de_borrado_no_detiene_los_demas_y_nombra_el_codigo() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-08-01T10:00:00Z")
    put_notice(store, code=OTHER_CODE, received="2026-08-01T10:00:00Z")
    real = store.delete

    def flaky(bucket: NoticeBucket, key: str) -> None:
        if key == pending_photo_key(CODE, 1):
            raise NoticeStoreError("fallo sintético")
        real(bucket, key)

    store.delete = flaky  # type: ignore[method-assign]
    result = use_case.apply(TODAY)
    assert not result.ok
    assert any(CODE in error and "foto" in error for error in result.errors)
    assert not any(key.startswith("pendientes/" + OTHER_CODE) for (_, key) in store.objects)
    assert (PENDING, pending_photo_key(CODE, 1)) in store.objects
    assert (PENDING, pending_photo_key(CODE, 2)) not in store.objects


def test_contacto_huerfano_tras_borrar_el_aviso_caduca_por_su_fecha() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-08-01T10:00:00Z")
    use_case.apply(date(2026, 11, 2))  # 3 meses justos: aviso borrado, contacto aún no (30 días)
    assert (PENDING, contact_key(CODE)) in store.objects
    assert any("contacto" in x for x in use_case.preview(date(2026, 12, 1)).lines)


def test_tramo_que_ya_no_se_publica_retira_el_aviso_aprobado() -> None:
    use_case, store = _case(FakeTrails({(LAYER, MUNICIPALITY): frozenset()}))
    _decide(store)
    listed = use_case.preview(TODAY)
    assert f"{CODE}: foto publicada — el tramo ya no figura entre los publicados" in listed.lines
    result = use_case.apply(TODAY)
    assert result.ok
    assert (PUBLISHED, PHOTO_KEY) not in store.objects
    withdrawn = parse_withdrawal(store.objects[(PENDING, withdrawal_key(CODE))])
    assert withdrawn.withdrawn_on == TODAY and withdrawn.code == CODE
    assert (PENDING, decision_key(CODE)) in store.objects
    assert use_case.preview(TODAY).lines[0] == "nada que borrar"


def test_tramo_publicado_no_se_retira() -> None:
    use_case, store = _case()
    _decide(store)
    assert "nada que borrar" in use_case.preview(TODAY).lines


def test_capa_publicada_ilegible_falla_sin_retirar() -> None:
    from parcel_intel.ports.published_trail_ids import PublishedTrailsError

    class Broken:
        def ids(self, layer: str, municipality: str) -> frozenset[str] | None:
            raise PublishedTrailsError("x")

    store = InMemoryNoticeStore()
    _decide(store)
    result = ExpireNoticesUseCase(store, Broken()).apply(TODAY)
    assert not result.ok
    assert (PUBLISHED, PHOTO_KEY) in store.objects


def test_borrar_aprobado_borra_todo_y_deja_solo_decision_y_retirada() -> None:
    use_case, store = _case()
    _decide(store)
    put_notice(store)
    result = use_case.delete_on_request(CODE.lower(), TODAY)
    assert result.ok, result.errors
    assert any("siguiente publicación" in line for line in result.lines)
    assert {key for (_, key) in store.objects} == {decision_key(CODE), withdrawal_key(CODE)}
    assert not any(EMAIL in line or t in line for line in result.lines for t in POINT_TEXT)


def test_borrar_pendiente_sin_decision_lo_retira() -> None:
    use_case, store = _case()
    put_notice(store)
    result = use_case.delete_on_request(CODE, TODAY)
    assert result.ok
    assert {key for (_, key) in store.objects} == {withdrawal_key(CODE)}
    assert not any("siguiente publicación" in line for line in result.lines)


def test_borrar_codigo_desconocido_o_mal_formado_sale_con_error_sin_datos() -> None:
    use_case, store = _case()
    put_notice(store)
    unknown = use_case.delete_on_request(OTHER_CODE, TODAY)
    assert not unknown.ok and unknown.errors == (
        f"{OTHER_CODE}: no hay ningún dato con ese código",
    )
    assert not use_case.delete_on_request("mal", TODAY).ok
    assert (PENDING, pending_notice_key(CODE)) in store.objects


def test_borrar_rechazado_no_cambia_el_estado() -> None:
    use_case, store = _case()
    _decide(store, status=NoticeStatus.RECHAZADO)
    put_notice(store)
    result = use_case.delete_on_request(CODE, TODAY)
    assert result.ok
    assert {key for (_, key) in store.objects} == {decision_key(CODE)}


def test_borrar_con_fallo_no_registra_la_retirada_y_repetir_lo_completa() -> None:
    use_case, store = _case()
    put_notice(store)
    real = store.delete
    state = {"fail": True}

    def flaky(bucket: NoticeBucket, key: str) -> None:
        if state["fail"] and key == contact_key(CODE):
            raise NoticeStoreError("x")
        real(bucket, key)

    store.delete = flaky  # type: ignore[method-assign]
    first = use_case.delete_on_request(CODE, TODAY)
    assert not first.ok and any(CODE in e for e in first.errors)
    assert (PENDING, withdrawal_key(CODE)) not in store.objects
    state["fail"] = False
    assert use_case.delete_on_request(CODE, TODAY).ok
    assert (PENDING, withdrawal_key(CODE)) in store.objects


def test_borrar_dos_veces_es_idempotente() -> None:
    use_case, store = _case()
    put_notice(store)
    use_case.delete_on_request(CODE, TODAY)
    again = use_case.delete_on_request(CODE, TODAY)
    assert again.ok and f"{CODE}: ya estaba retirado" in again.lines


def test_verificar_limpio_y_con_incumplimientos() -> None:
    use_case, store = _case()
    put_notice(store, received="2026-11-20T10:00:00Z")
    assert use_case.verify(TODAY).ok
    put_notice(store, code=OTHER_CODE, received="2026-08-01T10:00:00Z")
    result = use_case.verify(TODAY)
    assert not result.ok
    assert all(OTHER_CODE in e for e in result.errors if e.startswith("INCUMPLE"))
    assert not any(CODE + ":" in e for e in result.errors)


def test_verificar_detecta_la_foto_publicada_de_un_aviso_retirado() -> None:
    use_case, store = _case()
    _decide(store)
    use_case.delete_on_request(CODE, TODAY)
    assert use_case.verify(TODAY).ok
    store.objects[(PUBLISHED, PHOTO_KEY)] = b"reaparece"  # alguien la volvió a subir
    result = use_case.verify(TODAY)
    assert not result.ok and any(CODE in e and "foto publicada" in e for e in result.errors)


def test_verificar_no_falla_por_una_retirada_pendiente_del_tramo() -> None:
    use_case, store = _case(FakeTrails({(LAYER, MUNICIPALITY): frozenset()}))
    _decide(store)
    result = use_case.verify(TODAY)
    assert result.ok and any(line.startswith("por retirar") for line in result.lines)


def test_ignora_claves_ajenas_a_un_codigo() -> None:
    use_case, store = _case()
    store.objects[(PENDING, "pendientes/uso/ABCD-EFGH-JKMN/aviso.json")] = b"{}"
    store.objects[(PENDING, "limite/algo")] = b"1"
    assert use_case.verify(TODAY).ok


def test_aviso_no_valido_se_informa_y_hace_fallar() -> None:
    use_case, store = _case()
    store.objects[(PENDING, pending_notice_key(CODE))] = b'{"contrato": "aviso@1"}'
    result = use_case.preview(TODAY)
    assert not result.ok and f"{CODE}: aviso no válido" in result.errors
