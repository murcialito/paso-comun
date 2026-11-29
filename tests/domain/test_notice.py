"""Tests unitarios del núcleo del aviso (historia #367)."""

import dataclasses
from datetime import date

import pytest

from parcel_intel.domain import notice as n

TRAIL = "0123456789abcdef"
RECEIVED = date(2026, 11, 29)


def _notice(received: date = RECEIVED) -> n.Notice:
    return n.new_notice(TRAIL, n.NoticeStance.CONFIRMA, "2026-10", received)


def test_codigo_generado_cumple_el_formato_y_varia() -> None:
    codes = {n.generate_notice_code() for _ in range(50)}
    assert len(codes) == 50
    assert all(n.NOTICE_CODE_RE.fullmatch(c) for c in codes)


@pytest.mark.parametrize(
    "bad", ["", "ABCD-EFGH-JKMN-", "abcd-efgh-jkmn", "ILOU-ILOU-ILOU", "ABCD-EFGH-JKMNP"]
)
def test_codigo_invalido(bad: str) -> None:
    with pytest.raises(ValueError):
        n.new_notice(TRAIL, n.NoticeStance.CONFIRMA, "2026-10", RECEIVED, notice_code=bad)


@pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-1", "2026-10-05", "26-10"])
def test_mes_invalido(month: str) -> None:
    with pytest.raises(ValueError):
        n.new_notice(TRAIL, n.NoticeStance.CONFIRMA, month, RECEIVED)


def test_tramo_invalido() -> None:
    with pytest.raises(ValueError):
        n.new_notice("no-es-un-id", n.NoticeStance.CONFIRMA, "2026-10", RECEIVED)


def test_publico_con_sufijo_de_id() -> None:
    assert n.new_notice(TRAIL + "-2", n.NoticeStance.DESMIENTE, "2026-10", RECEIVED)


def test_formato_del_mes() -> None:
    assert n.format_visit_month("2026-03") == "marzo de 2026"
    assert n.format_visit_month("2025-12") == "diciembre de 2025"


def test_textos_exactos() -> None:
    assert n.public_text("no_concluyente", "2026-03") == (
        "Aviso ciudadano (marzo de 2026): la visita no permitió saber si se puede pasar por "
        "este tramo. Hace falta verificarlo sobre el terreno."
    )


def test_texto_libre_o_sentido_desconocido_se_rechaza() -> None:
    for bad in ("", "denuncia", "Aviso: el camino está cortado", "CONFIRMA"):
        with pytest.raises(ValueError):
            n.public_text(bad, "2026-03")


def test_hash_coincide() -> None:
    assert n.compute_notice_text_hash() == n.NOTICE_TEXT_VALIDATION.text_hash


def test_plantillas_sin_palabras_vetadas() -> None:
    for text in n.PUBLIC_TEMPLATES.values():
        assert n.forbidden_words_in(text) == ()
    assert n.forbidden_words_in("Una denuncia") == ("denuncia",)


def test_texto_publico_solo_si_aprobado() -> None:
    pending = _notice()
    with pytest.raises(ValueError):
        n.notice_public_text(pending)
    approved = n.approve(pending, "moderadora", date(2026, 12, 1))
    assert n.notice_public_text(approved).startswith("Aviso ciudadano (octubre de 2026)")


def test_el_aviso_no_tiene_campos_sensibles() -> None:
    names = {f.name for f in dataclasses.fields(n.Notice)}
    for forbidden in (
        "gps",
        "lat",
        "lon",
        "point",
        "photo",
        "contact",
        "email",
        "catastral",
        "owner",
    ):
        assert not any(forbidden in name for name in names)


def test_nuevo_aviso_pendiente() -> None:
    notice = _notice()
    assert notice.status is n.NoticeStatus.PENDIENTE
    assert notice.decided_on is None and notice.reviewed_by is None


def test_transiciones_permitidas_y_prohibidas() -> None:
    rejected = n.reject(_notice(), "mod", date(2026, 12, 1), n.RejectionReason.CARAS_O_MATRICULAS)
    with pytest.raises(n.InvalidTransitionError, match="rechazado → aprobado"):
        n.approve(rejected, "mod", date(2026, 12, 2))
    with pytest.raises(n.InvalidTransitionError):
        n.withdraw(rejected, date(2026, 12, 2))
    approved = n.approve(_notice(), "mod", date(2026, 12, 1))
    with pytest.raises(n.InvalidTransitionError):
        n.reject(approved, "mod", date(2026, 12, 2), n.RejectionReason.CON_METADATOS)
    assert n.withdraw(approved, date(2027, 1, 1)).status is n.NoticeStatus.RETIRADO


@pytest.mark.parametrize("who", ["", " ", "-x", "a b", "nombre con espacios"])
def test_aprobar_exige_moderador_valido(who: str) -> None:
    with pytest.raises(ValueError):
        n.approve(_notice(), who, date(2026, 12, 1))


def test_aprobado_construido_a_mano_sin_moderador_falla() -> None:
    with pytest.raises(ValueError):
        dataclasses.replace(_notice(), status=n.NoticeStatus.APROBADO)
    with pytest.raises(ValueError):
        dataclasses.replace(
            _notice(), status=n.NoticeStatus.APROBADO, decided_on=RECEIVED, reviewed_by=""
        )


def test_rechazo_exige_motivo_de_la_lista() -> None:
    with pytest.raises(ValueError):
        n.reject(_notice(), "mod", date(2026, 12, 1), "porque sí")  # type: ignore[arg-type]


def test_caducar_antes_de_plazo_falla() -> None:
    with pytest.raises(n.InvalidTransitionError):
        n.expire(_notice(), date(2027, 2, 27))


def test_caducar_en_el_dia_del_plazo() -> None:
    notice = _notice()
    expiry = n.unmoderated_expiry(notice.received_on)
    assert expiry == date(2027, 2, 28)
    assert n.expire(notice, expiry).status is n.NoticeStatus.CADUCADO


@pytest.mark.parametrize(
    ("received", "expected"),
    [
        (date(2026, 11, 30), date(2027, 2, 28)),
        (date(2023, 11, 30), date(2024, 2, 29)),  # bisiesto
        (date(2024, 11, 30), date(2025, 2, 28)),
        (date(2026, 5, 31), date(2026, 8, 31)),
        (date(2026, 11, 29), date(2027, 2, 28)),
        (date(2026, 10, 31), date(2027, 1, 31)),
        (date(2025, 12, 15), date(2026, 3, 15)),
    ],
)
def test_vencimiento_sin_moderar(received: date, expected: date) -> None:
    assert n.unmoderated_expiry(received) == expected


def test_plazos_rechazado() -> None:
    notice = n.reject(_notice(), "mod", date(2026, 12, 10), n.RejectionReason.IDENTIFICA_PERSONA)
    d = n.retention_deadlines(notice)
    assert d.photo_delete_on == date(2026, 12, 17)
    assert d.point_delete_on == date(2026, 12, 10)
    assert d.contact_delete_on == date(2027, 1, 9)


def test_contacto_nunca_pasa_de_120_dias() -> None:
    notice = n.approve(_notice(), "mod", date(2027, 2, 28))  # +30 días sería el 30 de marzo
    d = n.retention_deadlines(notice)
    assert d.contact_delete_on == date(2027, 3, 29)


def test_plazos_aprobado_foto_no_caduca() -> None:
    d = n.retention_deadlines(n.approve(_notice(), "mod", date(2026, 12, 1)))
    assert d.photo_delete_on is None
    assert d.point_delete_on == date(2026, 12, 1)
    assert d.contact_delete_on == date(2026, 12, 31)


def test_plazos_caducado_parten_del_vencimiento() -> None:
    notice = n.expire(_notice(), date(2027, 3, 5))  # marcado tarde por el lote
    d = n.retention_deadlines(notice)
    assert d.photo_delete_on == date(2027, 2, 28)
    assert d.contact_delete_on == date(2027, 3, 29)  # 120 días desde la recepción


def test_plazos_pendiente() -> None:
    d = n.retention_deadlines(_notice())
    assert d.photo_delete_on == date(2027, 2, 28)
    assert d.contact_delete_on == date(2027, 3, 29)


def test_retirado_borra_ya() -> None:
    approved = n.approve(_notice(), "mod", date(2026, 12, 1))
    gone = n.withdraw(approved, date(2026, 12, 5))
    d = n.retention_deadlines(gone)
    assert d.photo_delete_on == date(2026, 12, 5)
    assert d.contact_delete_on == date(2026, 12, 5)
    pending_gone = n.withdraw(_notice(), date(2026, 12, 2))
    assert n.retention_deadlines(pending_gone).photo_delete_on == date(2026, 12, 2)


def test_registro_de_decision() -> None:
    notice = n.reject(_notice(), "mod", date(2026, 12, 1), n.RejectionReason.CON_METADATOS)
    record = n.decision_record(notice)
    assert {f.name for f in dataclasses.fields(record)} == {
        "notice_code",
        "trail_public_id",
        "status",
        "reason",
        "decided_on",
        "visit_month",
    }
    assert record.decided_on == date(2026, 12, 1)
    assert record.reason is n.RejectionReason.CON_METADATOS


def test_registro_de_pendiente_falla() -> None:
    with pytest.raises(ValueError):
        n.decision_record(_notice())


def test_registro_de_retirado_y_caducado() -> None:
    assert n.decision_record(n.withdraw(_notice(), date(2026, 12, 2))).decided_on == date(
        2026, 12, 2
    )
    assert (
        n.decision_record(n.expire(_notice(), date(2027, 3, 1))).status is n.NoticeStatus.CADUCADO
    )
