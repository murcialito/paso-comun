"""Estado jurídico publicable de las vías pecuarias de un indicio (historia #399, ADR 0088)."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.legal_status import ActScope, LegalAct, TrailLegalStatus
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotPublishableError,
    LegalStatusUnit,
    LivestockTrailPiece,
    PublishedLegalStatus,
    check_published_legal_status,
    legal_status_notes,
    legal_status_unit,
    public_act_date,
    public_citation,
    public_legal_status_text,
    publish_legal_statuses,
)

SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
VIA = ActScope("via_completa")
SIN = ActScope("sin_tramo_asignado")
PROV = Provenance(
    "Boletín Oficial de la Comunidad de Madrid", "https://www.bocm.es", date(2026, 11, 29)
)


def _act(
    kind: str,
    day: date = date(2013, 3, 8),
    identifier: str = "BOCM-20130417-22",
    scope: ActScope = VIA,
    precision: str = "dia",
    provenance: Provenance = PROV,
) -> LegalAct:
    bulletin = identifier.split("-")[0]
    published: date | None = None if bulletin == "BOE" else date(2013, 4, 17)
    page = None
    if bulletin == "BOPM":
        published, page = date(1913, 5, 31), 3
    return LegalAct(
        kind=kind,  # type: ignore[arg-type]
        act_date=day,
        date_precision=precision,  # type: ignore[arg-type]
        scope=scope,
        identifier=identifier,
        bulletin=bulletin,  # type: ignore[arg-type]
        url=f"https://example.invalid/{identifier}",
        published_on=published,
        page=page,
        section_description=None,
        provenance=provenance,
    )


def _piece(
    name: str = "Vereda de las Asperillas. Tramo 2º",
    code: str = "2818003,2",
    trail_type: str = "Vereda",
    municipality: str = "28180",
) -> LivestockTrailPiece:
    return LivestockTrailPiece("p", code, name, trail_type, municipality)


CLASSIFICATION = _act("clasificacion", date(1974, 5, 20), "BOE-A-1974-44786")
APPROVED_2 = _act(
    "deslinde_aprobado", date(2010, 12, 3), "BOCM-20110114-14", ActScope("tramos", (2,))
)
STATUSES = (TrailLegalStatus("Vereda de las Asperillas", 2, (CLASSIFICATION, APPROVED_2)),)


# --- Textos ------------------------------------------------------------------


def test_fechas_y_citas_publicas() -> None:
    assert public_act_date(_act("deslinde_aprobado", date(2013, 3, 8))) == "8-03-2013"
    assert public_act_date(_act("deslinde_aprobado", date(2010, 12, 13))) == "13-12-2010"
    month = _act(
        "antecedente_acuerdo_municipal", date(1913, 2, 1), "BOPM-19130531-p3", precision="mes"
    )
    assert public_act_date(month) == "02-1913"
    assert public_citation(month) == "BOPM de 31-05-1913, p. 3"
    assert public_citation(CLASSIFICATION) == "BOE-A-1974-44786"
    assert public_citation(APPROVED_2) == "BOCM-20110114-14"
    broken = replace(month, page=None)
    with pytest.raises(LegalStatusNotPublishableError):
        public_citation(broken)


def test_deslindada_enumera_solo_las_resoluciones_con_tramo() -> None:
    first = _act("deslinde_aprobado", date(2013, 3, 8))
    second = _act("deslinde_aprobado", date(2015, 11, 2), "BOCM-20151201-7")
    unassigned = _act("deslinde_aprobado", date(2016, 1, 1), "BOCM-20160201-1", SIN)
    text = public_legal_status_text("deslindada", [second, unassigned, first, CLASSIFICATION])
    assert text == (
        "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22; resolución de 2-11-2015, "
        "BOCM-20151201-7)"
    )
    with pytest.raises(LegalStatusNotPublishableError) as info:
        public_legal_status_text("deslindada", [CLASSIFICATION])
    assert info.value.reason == pls.REASON_MISSING_ACTS


def test_deslinde_sin_tramo_exige_resolucion() -> None:
    approved = _act("deslinde_aprobado", date(2010, 12, 3), "BOCM-20110114-14", SIN)
    assert public_legal_status_text("deslinde_sin_tramo_asignado", [approved]) == (
        "Vía con deslinde de una parte (resolución de 3-12-2010, BOCM-20110114-14); tramo no "
        "localizado en las fuentes consultadas"
    )
    start = _act("deslinde_inicio", date(2010, 7, 5), scope=SIN)
    with pytest.raises(LegalStatusNotPublishableError) as info:
        public_legal_status_text("deslinde_sin_tramo_asignado", [start])
    assert info.value.reason == pls.REASON_PARTIAL_WITHOUT_RESOLUTION


@pytest.mark.parametrize(
    ("state", "scope", "expected"),
    [
        (
            "deslindada",
            VIA,
            "Vía deslindada (resolución de 02-1913, BOPM de 31-05-1913, p. 3)",
        ),
        (
            "deslinde_sin_tramo_asignado",
            SIN,
            "Vía con deslinde de una parte (resolución de 02-1913, BOPM de 31-05-1913, p. 3); "
            "tramo no localizado en las fuentes consultadas",
        ),
    ],
)
def test_resolucion_del_bopm_con_precision_de_mes_pasa_la_barrera(
    state: str, scope: ActScope, expected: str
) -> None:
    """Revisión de la PR #439: un `deslinde_aprobado` con `precision: mes` no revienta la
    última barrera; generador y barrera coinciden en la forma «mm-aaaa»."""
    approved = _act("deslinde_aprobado", date(1913, 2, 1), "BOPM-19130531-p3", scope, "mes")
    (status,) = publish_legal_statuses([LegalStatusUnit("Cordel de Prueba", state, (approved,))])  # type: ignore[arg-type]
    assert status.text == expected
    assert status.acts[0].date_text == "1913-02"
    check_published_legal_status(status)
    # Con la fecha en forma de día, la resolución ya no está entre sus actos.
    forged = replace(status, text=expected.replace("02-1913", "1-02-1913"))
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(forged)
    # Una fecha de acto mal formada falla limpia, sin ValueError genérico.
    broken = replace(status, acts=(replace(status.acts[0], date_text="1913"),))
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(broken)


def test_antecedente_usa_el_ultimo_acuerdo() -> None:
    old = _act(
        "antecedente_acuerdo_municipal", date(1913, 2, 1), "BOPM-19130531-p3", precision="mes"
    )
    new = replace(old, act_date=date(1920, 6, 1))
    assert public_legal_status_text("antecedente_sin_deslinde_aprobado", [new, old]) == (
        "acuerdo municipal de deslindar (1920); sin deslinde aprobado localizado"
    )
    with pytest.raises(LegalStatusNotPublishableError):
        public_legal_status_text("antecedente_sin_deslinde_aprobado", [])


def test_marca_de_validacion_y_ninguna_ausencia_afirmada() -> None:
    assert pls.LEGAL_STATUS_TEXT_VALIDATION.text_hash == pls.compute_legal_status_text_hash()
    assert pls.LEGAL_STATUS_TEXT_VALIDATION.validated_by_founder == date(2026, 11, 30)
    lines = pls.legal_status_text_fingerprint().splitlines()
    assert [line.split("|", 1)[0] for line in lines] == sorted(pls.LEGAL_STATUS_TEXTS)
    source = (SRC / "domain" / "published_legal_status.py").read_text(encoding="utf-8")
    for text in [*pls.LEGAL_STATUS_TEXTS.values(), pls.LEGAL_STATUS_USE_NOTICE, source]:
        assert "no existe" not in text.casefold()


# --- Asociación por pieza ----------------------------------------------------


def test_unidad_casada_por_el_tramo() -> None:
    unit = legal_status_unit(_piece(), STATUSES, True)
    assert unit == LegalStatusUnit(
        "Vereda de las Asperillas", "deslindada", (CLASSIFICATION, APPROVED_2)
    )
    first = legal_status_unit(
        _piece("Vereda de las Asperillas. Tramo 1º", "2818003,1"), STATUSES, True
    )
    assert first == LegalStatusUnit(
        "Vereda de las Asperillas", "clasificada_sin_deslinde_localizado", (CLASSIFICATION,)
    )


def test_unidad_sin_dato_anejo_y_fuera_del_ambito() -> None:
    no_data = LegalStatusUnit("Vereda de las Asperillas", "sin_datos", ())
    assert legal_status_unit(_piece(), None, True) == no_data  # sin fichero
    assert legal_status_unit(_piece("Vereda Otra", "2818009"), STATUSES, True) == LegalStatusUnit(
        "Vereda Otra", "sin_datos", ()
    )
    assert legal_status_unit(_piece(), STATUSES, False) == no_data  # fuera del ámbito
    for statuses, in_scope in ((STATUSES, True), (None, True), (None, False)):
        assert (
            legal_status_unit(_piece("Abrevadero", "281800A", "Abrevadero"), statuses, in_scope)
            is None
        )
    # Fuera del ámbito un tipo que la tabla cerrada no recoge no bloquea.
    odd = _piece(trail_type="Tipo-Inventado", municipality="28132")
    assert legal_status_unit(odd, None, False) == no_data
    with pytest.raises(UnknownLivestockTrailTypeError):
        legal_status_unit(replace(odd, trail_municipality_code="28180"), STATUSES, True)


def test_conflicto_de_tramo_falla() -> None:
    conflict = _piece("Vereda de las Asperillas. Tramo 2º", "2818003,1")
    with pytest.raises(LegalStatusNotPublishableError) as info:
        legal_status_unit(conflict, STATUSES, True)
    assert info.value.reason == pls.REASON_TRAMO_CONFLICT_PUBLIC


def test_en_ambito() -> None:
    assert pls.is_in_scope(_piece(municipality="28043"))
    assert not pls.is_in_scope(_piece(municipality="99999"))


# --- Agrupación y procedencia ------------------------------------------------


def test_agrupa_por_via_y_estado_con_orden_determinista() -> None:
    delimited = LegalStatusUnit(
        "Vereda de las Asperillas", "deslindada", (CLASSIFICATION, APPROVED_2)
    )
    classified = LegalStatusUnit(
        "Vereda de las Asperillas", "clasificada_sin_deslinde_localizado", (CLASSIFICATION,)
    )
    mesa = LegalStatusUnit("Vereda de la Mesa", "sin_datos", ())
    result = publish_legal_statuses([classified, delimited, mesa, delimited, classified])
    assert [(s.trail_name, s.state) for s in result] == [
        ("Vereda de la Mesa", "sin_datos"),
        ("Vereda de las Asperillas", "deslindada"),
        ("Vereda de las Asperillas", "clasificada_sin_deslinde_localizado"),
    ]
    assert result == publish_legal_statuses([mesa, classified, delimited])
    delimited_out = result[1]
    assert [a.citation for a in delimited_out.acts] == ["BOE-A-1974-44786", "BOCM-20110114-14"]
    assert [a.date_text for a in delimited_out.acts] == ["1974-05-20", "2010-12-03"]
    assert delimited_out.text == "Vía deslindada (resolución de 3-12-2010, BOCM-20110114-14)"
    for status in result:
        check_published_legal_status(status)


def test_notas_de_procedencia_sin_repetir() -> None:
    assert legal_status_notes([(), ()]) is None
    statuses = publish_legal_statuses(
        [LegalStatusUnit("Vereda de las Asperillas", "deslindada", (CLASSIFICATION, APPROVED_2))]
    )
    notes = legal_status_notes([statuses, statuses])
    assert notes is not None
    assert notes.validation == pls.LEGAL_STATUS_TEXT_VALIDATION
    assert [d.citation for d in notes.dispositions] == ["BOCM-20110114-14", "BOE-A-1974-44786"]
    only_no_data = legal_status_notes(
        [publish_legal_statuses([LegalStatusUnit("V", "sin_datos", ())])]
    )
    assert only_no_data is not None and only_no_data.dispositions == ()


# --- Última barrera ----------------------------------------------------------


def _published() -> PublishedLegalStatus:
    [status] = publish_legal_statuses(
        [LegalStatusUnit("Vereda de las Asperillas", "deslindada", (CLASSIFICATION, APPROVED_2))]
    )
    return status


@pytest.mark.parametrize(
    "change",
    [
        {"text": "Vía deslindada (resolución de 3-12-2010, BOCM-20990101-1)"},
        {"text": "Vía deslindada ()"},
        {"text": "Vía deslindada"},
        {"state": "otro"},
        {"trail_name": " Vereda"},
        {"trail_name": ""},
        {"trail_name": "Vereda del titular"},
        {"trail_name": "Vereda que no existe"},
        {"trail_name": "Vereda 1234567AB1234C0001XY"},
    ],
)
def test_ultima_barrera_rechaza(change: dict[str, str]) -> None:
    status = replace(_published(), **change)  # type: ignore[arg-type]
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(status)


def test_ultima_barrera_rechaza_actos_mal_formados() -> None:
    status = _published()
    act = status.acts[0]
    for bad in (
        replace(act, url="http://www.boe.es/x"),
        replace(act, date_text="20-05-1974"),
        replace(act, citation="BOE 1974"),
        replace(act, kind="otro"),  # type: ignore[arg-type]
    ):
        with pytest.raises(LegalStatusNotPublishableError):
            check_published_legal_status(replace(status, acts=(bad, *status.acts[1:])))
    no_data = PublishedLegalStatus("V", "sin_datos", pls.LEGAL_STATUS_NO_DATA, status.acts)
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(no_data)
    check_published_legal_status(replace(no_data, acts=()))
    wrong_fixed = PublishedLegalStatus("V", "deslinde_en_tramitacion", pls.LEGAL_STATUS_NO_DATA, ())
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(wrong_fixed)


# --- Estado jurídico de una vía de vias.json (historia #523) --------------------------------


def _route(
    name: str = "Vereda de las Asperillas. Tramo 2º",
    code: str = "2818003,2",
    trail_type: str = "Vereda",
    municipality: str = "28180",
    statuses: tuple[TrailLegalStatus, ...] | None = STATUSES,
) -> tuple[PublishedLegalStatus, ...]:
    return pls.route_legal_statuses(
        "vp-" + code.replace(",", "-"), code, name, trail_type, municipality, statuses
    )


def test_via_casada_un_elemento_con_su_estado_y_actos() -> None:
    [item] = _route()
    assert (item.trail_name, item.state) == ("Vereda de las Asperillas", "deslindada")
    assert item.text == "Vía deslindada (resolución de 3-12-2010, BOCM-20110114-14)"
    assert [a.citation for a in item.acts] == ["BOE-A-1974-44786", "BOCM-20110114-14"]
    check_published_legal_status(item)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"statuses": None},  # sin fichero
        {"name": "Vereda Otra. Tramo 2º"},  # sin pareja exacta
        {"municipality": "28132", "trail_type": "Tipo-Inventado"},  # fuera del ámbito
        # Sin fichero en el ámbito no se clasifica el tipo (como la anchura y #522).
        {"statuses": None, "trail_type": "Tipo-Inventado"},
        {"trail_type": "Descansadero"},  # anejo: aquí sí sale, como «sin datos»
    ],
)
def test_sin_datos_siempre_un_elemento(kwargs: dict[str, object]) -> None:
    [item] = _route(**kwargs)  # type: ignore[arg-type]
    assert item.state == "sin_datos"
    assert item.text == pls.LEGAL_STATUS_NO_DATA
    assert item.acts == ()
    assert item.trail_name == split_name(kwargs)


def split_name(kwargs: dict[str, object]) -> str:
    name = kwargs.get("name", "Vereda de las Asperillas. Tramo 2º")
    return str(name).split(". Tramo")[0]


def test_ds_tipo_desconocido_en_el_ambito_con_fichero_falla() -> None:
    with pytest.raises(UnknownLivestockTrailTypeError):
        _route(trail_type="Tipo-Inventado")


def test_deslinde_sin_tramo_sin_resolucion_falla() -> None:
    start = _act("deslinde_inicio", date(2010, 7, 5), scope=SIN)
    statuses = (TrailLegalStatus("Vereda de las Asperillas", 2, (start,)),)
    with pytest.raises(LegalStatusNotPublishableError) as info:
        _route(statuses=statuses)
    assert info.value.reason == pls.REASON_PARTIAL_WITHOUT_RESOLUTION


def test_huella_de_los_textos(monkeypatch: pytest.MonkeyPatch) -> None:
    pls.check_published_legal_status_texts()
    texts = {**pls.LEGAL_STATUS_TEXTS, "LEGAL_STATUS_NO_DATA": "Sin datos"}
    monkeypatch.setattr(pls, "LEGAL_STATUS_TEXTS", texts)
    with pytest.raises(LegalStatusNotPublishableError) as info:
        pls.check_published_legal_status_texts()
    assert info.value.reason == pls.REASON_TEXTS_NOT_APPROVED


# --- BOCM histórico (#810) -------------------------------------------------------------------


def test_bocm_historico_cita_y_ultima_barrera() -> None:
    from parcel_intel.domain.published_legal_status import PublishedLegalAct

    good = PublishedLegalAct(
        kind="amojonamiento",
        date_text="1990-01-05",
        citation=pls.LEGAL_STATUS_BOCM_HISTORIC_CITATION.format(fecha="5-01-1990", pagina=12),
        url="https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/05/00300.pdf",
        bulletin="BOCM",
        provenance=PROV,
        origin="bocm_historico",
        identifier="bh-901",
    )
    status = PublishedLegalStatus("Vía X", "sin_datos", "Sin datos de estado jurídico", (good,))
    check_published_legal_status(status)
    for bad in (
        replace(good, citation="BOCM-19900105-3"),
        replace(good, url="https://example.invalid/x.pdf"),
        replace(good, kind="deslinde_aprobado"),
        replace(good, bulletin="BOE"),
    ):
        with pytest.raises(LegalStatusNotPublishableError):
            check_published_legal_status(replace(status, acts=(bad,)))
    # Un estado sin datos con un acto que no es del BOCM histórico sigue sin valer.
    with pytest.raises(LegalStatusNotPublishableError):
        check_published_legal_status(
            replace(status, acts=(replace(good, origin="boletin", bulletin="BOCM"),))
        )
