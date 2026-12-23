"""Dominio de las comprobaciones de campo (historia #655, ADR 0123). Todo sintético."""

import copy
from datetime import UTC, datetime
from typing import Any

import pytest

from parcel_intel.domain import field_check_texts
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.field_check import (
    FIELD_NOTE_MARKERS,
    MAX_FIELD_NOTE,
    MONTH_RE,
    PHOTO_NAME_RE,
    CheckedElement,
    FieldCheck,
    FieldCheckSet,
    InvalidFieldCheckError,
    public_field_mark,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_texts import (
    FIELD_CHECK_MARK_TEMPLATE,
    MONTH_NAMES,
    UnapprovedFieldCheckTextError,
    compute_field_check_text_hash,
    field_check_text_fingerprint,
    field_check_texts_approved,
)
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.public_card import TextValidation
from tests.fixtures.backoffice_indicios.generar import discrepancias_document
from tests.fixtures.campo import ID_A, ID_B, ID_C, ID_D, INDICIO_AB, INDICIO_D, INE, fingerprint_of
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import published_file, reviewables

SHA_X = "f" * 64
WHEN = datetime(2026, 12, 3, 10, tzinfo=UTC)
APPROVED = TextValidation(
    validated_by_founder=WHEN.date(),
    validation_url="https://example.invalid/aprobado",
    text_hash=compute_field_check_text_hash(),
)


def _check(
    element_id: str = ID_A,
    indicio: str | None = INDICIO_AB,
    alias: str = "ana",
    result: str = "comprobado_en_campo",
    month: str = "2026-12",
    sha: str | None = None,
    collection: str = "indicios",
) -> FieldCheck:
    return FieldCheck(
        collection=collection,  # type: ignore[arg-type]
        element_id=element_id,
        result=result,  # type: ignore[arg-type]
        month=month,
        fingerprint=sha if sha is not None else fingerprint_of(element_id),
        checked_by=alias,
        registered_at=WHEN,
        record_id="0123456789abcdef",
        indicio=indicio,
    )


def _candidate_check(role: str = "aprobado", alias: str = "ana", **kwargs: Any) -> FieldCheck:
    candidate = candidatos.candidates()[role]
    return FieldCheck(
        collection="candidatos",
        element_id=candidate.candidate_id,
        result=kwargs.get("result", "comprobado_en_campo"),
        month=kwargs.get("month", "2026-12"),
        fingerprint=kwargs.get("sha", candidate_fingerprint(candidate)),
        checked_by=alias,
        registered_at=WHEN,
        record_id="0123456789abcdef",
    )


def _state(*checks: FieldCheck, document: dict[str, object] | None = None, with_candidates=True):  # type: ignore[no-untyped-def]
    items = reviewables(document)
    candidates = tuple(candidatos.candidates().values()) if with_candidates else None
    return reconcile_field_checks(INE, items, candidates, FieldCheckSet(tuple(checks)))


@pytest.mark.parametrize(
    "change",
    [
        {"month": "2026-13"},
        {"month": "2026-1"},
        {"month": "1999-12"},
        {"result": "dudoso"},
        {"sha": "ABC"},
        {"alias": "no valido!"},
        {"indicio": None},
        {"indicio": "no-es-id"},
    ],
)
def test_check_invalido_falla_con_el_id_y_sin_el_valor(change: dict[str, Any]) -> None:
    with pytest.raises(InvalidFieldCheckError) as error:
        _check(**change)
    message = str(error.value)
    assert message.startswith(ID_A)
    for value in change.values():
        if isinstance(value, str) and len(value) > 3:
            assert value not in message


def test_check_invalido_sin_zona_registro_y_candidato_con_indicio() -> None:
    kwargs: dict[str, Any] = {
        "collection": "indicios",
        "element_id": ID_A,
        "result": "comprobado_en_campo",
        "month": "2026-12",
        "fingerprint": SHA_X,
        "checked_by": "ana",
        "registered_at": datetime(2026, 12, 3),
        "record_id": "0123456789abcdef",
        "indicio": INDICIO_AB,
    }
    with pytest.raises(InvalidFieldCheckError, match="zona"):
        FieldCheck(**kwargs)
    kwargs["registered_at"] = WHEN
    with pytest.raises(InvalidFieldCheckError, match="registro_id"):
        FieldCheck(**{**kwargs, "record_id": "xyz"})
    candidate = candidatos.candidates()["aprobado"]
    with pytest.raises(InvalidFieldCheckError, match="indicio solo"):
        FieldCheck(**{**kwargs, "collection": "candidatos", "element_id": candidate.candidate_id})
    with pytest.raises(InvalidFieldCheckError, match="id no cumple"):
        FieldCheck(**{**kwargs, "collection": "candidatos", "element_id": ID_C, "indicio": None})


def test_constantes_de_campo() -> None:
    assert MONTH_RE.fullmatch("2026-12") and not MONTH_RE.fullmatch("2026-00")
    assert MAX_FIELD_NOTE == 1000
    assert PHOTO_NAME_RE.fullmatch("IMG_001.JPG") and not PHOTO_NAME_RE.fullmatch("../x.jpg")
    assert PHOTO_NAME_RE.fullmatch("a.heic") and not PHOTO_NAME_RE.fullmatch("a.gif")
    assert all(m == m.lower() and m for m in FIELD_NOTE_MARKERS)
    assert "finca" not in FIELD_NOTE_MARKERS and "parcela" not in FIELD_NOTE_MARKERS


def test_vigente_caducada_y_orden() -> None:
    state = _state(
        _check(ID_B, alias="bea"),
        _check(ID_A, alias="bea"),
        _check(ID_A, alias="ana", sha=SHA_X),
        _candidate_check("sin_revision"),
        _candidate_check("aprobado"),
    )
    assert [e.element_id for e in state.elements][:2] == [ID_A, ID_B]  # orden publicado
    ids = [c.candidate_id for c in candidatos.candidates().values()]
    assert [e.element_id for e in state.elements][2:] == sorted(
        [ids[0], ids[4]]
    )  # candidatos por id
    a = state.elements[0]
    assert [c.checked_by for c in a.checks] == ["ana", "bea"]
    assert [c.checked_by for c in a.current()] == ["bea"]
    assert [c.checked_by for c in a.stale()] == ["ana"]
    assert state.stale_count() == 1 and not state.is_current() and not state.orphans


def test_sin_comprobaciones_es_vigente_y_no_lista_elementos() -> None:
    state = _state()
    assert state.elements == () and state.is_current()


def test_huerfanas_de_indicios_con_prioridad() -> None:
    document = discrepancias_document()
    features = document["features"]
    assert isinstance(features, list)
    # A desaparece: B comparte su indicio (tramo_sustituido); D la declara anterior (prioridad).
    document["features"] = [f for f in features if f["id"] != ID_A]
    state = _state(_check(ID_A, INDICIO_AB, sha=SHA_X), document=document)
    (orphan,) = state.orphans
    assert orphan.reason == "tramo_sustituido" and ID_B in orphan.related
    assert not state.is_current()

    with_previous = copy.deepcopy(document)
    for feature in with_previous["features"]:  # type: ignore[attr-defined]
        if feature["id"] == ID_D:
            feature["properties"]["ids_anteriores"] = [ID_A]
    state = _state(_check(ID_A, INDICIO_AB), document=with_previous)
    assert state.orphans[0].reason == "id_anterior" and state.orphans[0].related == (ID_D,)

    state = _state(_check("1" * 16, "2" * 16, sha=SHA_X))
    assert state.orphans[0].reason == "indicio_retirado" and state.orphans[0].related == ()


def test_huerfanas_de_candidatos() -> None:
    gone = "9" * 16
    orphan = FieldCheck(
        collection="candidatos",
        element_id=gone,
        result="comprobado_en_campo",
        month="2026-12",
        fingerprint=SHA_X,
        checked_by="ana",
        registered_at=WHEN,
        record_id="0123456789abcdef",
    )
    assert _state(orphan).orphans[0].reason == "candidato_retirado"
    assert _state(orphan, with_candidates=False).orphans[0].reason == "sin_fichero_de_candidatos"


def test_entradas_incoherentes_fallan_sin_valores() -> None:
    with pytest.raises(InvalidFieldCheckError, match="repetido"):
        _state(_check(alias="ana"), _check(alias="ANA"))
    with pytest.raises(InvalidFieldCheckError, match="indicio no coincide"):
        _state(_check(ID_A, INDICIO_D))
    items = reviewables()
    with pytest.raises(InvalidFieldCheckError, match="otro municipio"):
        reconcile_field_checks("28999", items, (), FieldCheckSet())
    with pytest.raises(InvalidFieldCheckError, match="tramo repetido"):
        reconcile_field_checks(INE, items + items[:1], (), FieldCheckSet())
    candidate = candidatos.candidates()["aprobado"]
    with pytest.raises(InvalidFieldCheckError, match="candidato repetido"):
        reconcile_field_checks(INE, items, (candidate, candidate), FieldCheckSet())


def test_no_lee_la_revision_ni_la_confianza() -> None:
    """Una comprobación no mira revisiones: el estado y su huella solo dependen del elemento."""
    items = reviewable_indicios(published_file())
    (item_c,) = (i for i in items if i.tramo_id == ID_C)
    state = reconcile_field_checks(INE, items, None, FieldCheckSet((_check(ID_C, item_c.indicio),)))
    assert state.elements[0].fingerprint == fingerprint_of(ID_C)


# --- Marca pública ---------------------------------------------------------------------------


def _element(*checks: FieldCheck) -> CheckedElement:
    return CheckedElement("indicios", ID_A, fingerprint_of(ID_A), checks)


def test_marca_sin_nada_que_dar_no_mira_la_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", None)
    assert public_field_mark(_element()) is None
    assert public_field_mark(_element(_check(result="no_comprobable"))) is None
    assert public_field_mark(_element(_check(sha=SHA_X))) is None  # caducada
    monkeypatch.setattr(
        field_check_texts, "field_check_texts_approved", lambda *_: pytest.fail("mirada")
    )
    assert public_field_mark(_element(_check(result="no_comprobable"))) is None


def test_marca_sin_visto_bueno_lanza_solo_si_hay_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", None)
    with pytest.raises(UnapprovedFieldCheckTextError, match="visto bueno del fundador"):
        public_field_mark(_element(_check()))
    wrong = TextValidation(WHEN.date(), "https://example.invalid/x", "0" * 64)
    with pytest.raises(UnapprovedFieldCheckTextError):
        public_field_mark(_element(_check()), wrong)


def test_marca_texto_y_ultimo_mes_vigente() -> None:
    element = _element(
        _check(alias="ana", month="2026-03"),
        _check(alias="bea", month="2026-12"),
        _check(alias="eva", month="2027-01", result="no_comprobable"),
        _check(alias="ivo", month="2027-02", sha=SHA_X),
    )
    mark = public_field_mark(element, APPROVED)
    assert mark is not None
    assert (mark.valor, mark.mes) == ("comprobado_en_campo", "2026-12")
    assert mark.texto == "Comprobado sobre el terreno, diciembre de 2026"


def test_marca_con_la_marca_del_modulo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", APPROVED)
    mark = public_field_mark(_element(_check(month="2026-01")))
    assert mark is not None and mark.texto == "Comprobado sobre el terreno, enero de 2026"


def test_textos_y_huella() -> None:
    assert len(MONTH_NAMES) == 12 and all(m == m.lower() for m in MONTH_NAMES)
    assert FIELD_CHECK_MARK_TEMPLATE == "Comprobado sobre el terreno, {mes} de {anio}"
    assert "PLANTILLA|" in field_check_text_fingerprint()
    assert field_check_texts_approved()  # marca del fundador (#655), con la huella de hoy
    assert field_check_texts_approved(APPROVED)
    for banned in ("público", "ilegal", "titular", "propiedad"):
        assert banned not in field_check_text_fingerprint().lower()


# -- Traslados (historia #847, ADR 0148) ------------------------------------------------------


def test_comprobacion_vigente_viaja_con_el_tramo_trasladado() -> None:
    from parcel_intel.domain.review_transfer import ReviewTransfer

    old = _check("a000000000000001", "c000000000000001", sha="1" * 64, month="2026-10")
    stale = _check("a000000000000002", "c000000000000002", sha="7" * 64, alias="bea")
    transfers = (
        ReviewTransfer(
            "indicios", "a000000000000001", "c000000000000001", "1" * 64, ID_A, INDICIO_AB,
            fingerprint_of(ID_A), 1.0,
        ),
        ReviewTransfer(
            "indicios", "a000000000000002", "c000000000000002", "1" * 64, ID_B, INDICIO_AB,
            fingerprint_of(ID_B), 1.0,
        ),
    )  # fmt: skip
    state = reconcile_field_checks(INE, reviewables(), None, FieldCheckSet((old, stale), transfers))
    elements = {e.element_id: e for e in state.elements}
    (moved,) = elements[ID_A].current()
    assert (moved.result, moved.month, moved.element_id) == ("comprobado_en_campo", "2026-10", ID_A)
    # La caducada en el origen no viaja y sigue huérfana.
    assert ID_B not in elements
    assert [o.check.element_id for o in state.orphans] == ["a000000000000002"]


def test_huerfana_listada_en_sin_traslado_no_bloquea_pero_la_no_listada_si() -> None:
    """Enmienda del ADR 0148 §4 (2026-12-23), ampliada a campo (#935)."""
    from parcel_intel.domain.review_transfer import NoTransfer

    gone, other = "8888888888888888", "9999999999999999"
    checks = (
        _check(gone, indicio="7777777777777777", sha="a" * 64),
        _check(other, indicio="7777777777777777", sha="a" * 64),
    )
    listed = NoTransfer("indicios", gone, "tramo_no_significativo")
    items = reviewables()
    both = reconcile_field_checks(INE, items, None, FieldCheckSet(checks, (), (listed,)))
    assert [(o.check.element_id, why) for o, why in both.listed_orphans()] == [
        (gone, "tramo_no_significativo")
    ]
    assert [o.check.element_id for o in both.blocking_orphans()] == [other]
    assert not both.is_current()
    only = reconcile_field_checks(INE, items, None, FieldCheckSet(checks[:1], (), (listed,)))
    assert only.is_current() and len(only.orphans) == 1
    # Un `sin_traslado` de otra colección con el mismo id no explica la huérfana.
    wrong = NoTransfer("candidatos", gone, "sin_pareja")
    assert not reconcile_field_checks(
        INE, items, None, FieldCheckSet(checks[:1], (), (wrong,))
    ).is_current()
