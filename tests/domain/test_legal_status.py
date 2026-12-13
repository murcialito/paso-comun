"""Dominio del estado jurídico de las vías pecuarias (historia #390)."""

import ast
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_widths import parse_legal_widths
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BOCM_SOURCE,
    BOPM_LICENSE,
    BOPM_SOURCE,
    BOPM_URL_PREFIX,
    PERSON_MARKERS,
    REASON_ANEJO,
    REASON_NO_FILE,
    ActScope,
    BulletinDisposition,
    CuratedLegalAct,
    CuratedTrailLegalStatus,
    InvalidLegalStatusError,
    LegalAct,
    LegalStatusCatalog,
    TrailLegalStatus,
    acts_for,
    associate_legal_statuses,
    associate_trail_legal_status,
    bocm_pdf_url,
    cite_legal_act,
    describe_legal_status,
    format_act_date,
    legal_state,
    resolve_legal_statuses,
    section_description_problem,
)
from parcel_intel.domain.legal_width import (
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    REASON_NO_MATCH,
    REASON_TRAMO_CONFLICT,
    boe_record_url,
)
from parcel_intel.domain.livestock_trail import UnknownLivestockTrailTypeError
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_card import BANNED_WORDS
from tests.legal_width_support import document as widths_document
from tests.legal_width_support import idem_trail

SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
VIA = ActScope("via_completa")
SIN = ActScope("sin_tramo_asignado")


def _bocm(identifier: str = "BOCM-20130417-22") -> BulletinDisposition:
    url = bocm_pdf_url(identifier)
    stamp = identifier.split("-")[1]
    published = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:]))
    return BulletinDisposition(
        identifier,
        "BOCM",
        published,
        url,
        Provenance(BOCM_SOURCE, url, date(2026, 11, 29), BOCM_LICENSE),
    )


def _act(
    kind: str,
    scope: ActScope = VIA,
    day: date | None = date(2013, 3, 8),
    identifier: str = "BOCM-20130417-22",
) -> LegalAct:
    return LegalAct(
        kind=kind,  # type: ignore[arg-type]
        act_date=day or date(1969, 10, 8),
        date_precision="dia",
        scope=scope,
        identifier=identifier,
        bulletin="BOE" if identifier.startswith("BOE") else "BOCM",
        url="https://example.invalid",
        published_on=None if identifier.startswith("BOE") else date(2013, 4, 17),
        page=None,
        section_description=None,
        provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
    )


def _status(*acts: LegalAct, count: int = 2) -> TrailLegalStatus:
    return TrailLegalStatus("Vereda X", count, acts)


# --- Disposiciones -----------------------------------------------------------


def test_url_canonica_del_bocm() -> None:
    assert bocm_pdf_url("BOCM-20130417-22") == (
        "https://www.bocm.es/boletin/CM_Orden_BOCM/2013/04/17/BOCM-20130417-22.PDF"
    )
    with pytest.raises(InvalidLegalStatusError):
        bocm_pdf_url("BOCM-2013-22")


def test_disposicion_bocm_valida_y_sus_invariantes() -> None:
    disposition = _bocm()
    assert disposition.page is None
    url = disposition.url
    good = Provenance(BOCM_SOURCE, url, date(2026, 11, 29), BOCM_LICENSE)
    with pytest.raises(InvalidLegalStatusError, match="fecha del identificador"):
        BulletinDisposition("BOCM-20130417-22", "BOCM", date(2013, 4, 18), url, good)
    with pytest.raises(InvalidLegalStatusError, match="PDF canónico"):
        BulletinDisposition("BOCM-20130417-22", "BOCM", date(2013, 4, 17), url + "x", good)
    with pytest.raises(InvalidLegalStatusError, match="formato de su boletín"):
        BulletinDisposition("BOPM-20130417-p2", "BOCM", date(2013, 4, 17), url, good)
    bad = Provenance(BOCM_SOURCE, url, date(2026, 11, 29), BOCM_LICENSE, Redistribution.PUBLIC)
    with pytest.raises(InvalidLegalStatusError, match="uso interno"):
        BulletinDisposition("BOCM-20130417-22", "BOCM", date(2013, 4, 17), url, bad)
    early = Provenance(BOCM_SOURCE, url, date(2013, 4, 1), BOCM_LICENSE)
    with pytest.raises(InvalidLegalStatusError, match="descarga"):
        BulletinDisposition("BOCM-20130417-22", "BOCM", date(2013, 4, 17), url, early)
    old_url = bocm_pdf_url("BOCM-19820101-1")
    with pytest.raises(InvalidLegalStatusError, match="1983"):
        BulletinDisposition(
            "BOCM-19820101-1",
            "BOCM",
            date(1982, 1, 1),
            old_url,
            Provenance(BOCM_SOURCE, old_url, date(2026, 11, 29), BOCM_LICENSE),
        )


def test_disposicion_bopm_y_boe() -> None:
    url = BOPM_URL_PREFIX + "bib/554.do"
    bopm = BulletinDisposition(
        "BOPM-19130531-p3",
        "BOPM",
        date(1913, 5, 31),
        url,
        Provenance(BOPM_SOURCE, url, date(2026, 11, 29), BOPM_LICENSE),
    )
    assert bopm.page == 3
    with pytest.raises(InvalidLegalStatusError, match="Biblioteca Digital"):
        BulletinDisposition(
            "BOPM-19130531-p3",
            "BOPM",
            date(1913, 5, 31),
            "https://example.invalid/x",
            Provenance(BOPM_SOURCE, "https://example.invalid/x", date(2026, 11, 29), BOPM_LICENSE),
        )
    boe_url = boe_record_url("BOE-A-2001-1")
    boe = BulletinDisposition(
        "BOE-A-2001-1",
        "BOE",
        date(2001, 1, 2),
        boe_url,
        Provenance(BOE_SOURCE, boe_url, date(2026, 11, 29), BOE_REUSE_LICENSE),
    )
    assert boe.page is None


# --- Alcance y actos ---------------------------------------------------------


def test_alcance() -> None:
    assert VIA.covers(None) and VIA.covers(3)
    assert not SIN.covers(1)
    assert ActScope("tramos", (2,)).covers(2) and not ActScope("tramos", (2,)).covers(1)
    for sections in [(), (0,), (2, 1), (1, 1)]:
        with pytest.raises(InvalidLegalStatusError):
            ActScope("tramos", sections)
    with pytest.raises(InvalidLegalStatusError):
        ActScope("via_completa", (1,))


def test_acto_curado_invariantes() -> None:
    CuratedLegalAct("clasificacion", "BOE-A-1969-49149", VIA, None)
    with pytest.raises(InvalidLegalStatusError, match="no lleva fecha"):
        CuratedLegalAct("clasificacion", "BOE-A-1969-49149", VIA, date(1969, 1, 1))
    with pytest.raises(InvalidLegalStatusError, match="sin_tramo_asignado"):
        CuratedLegalAct("clasificacion", "BOE-A-1969-49149", SIN, None)
    with pytest.raises(InvalidLegalStatusError, match="BOE-A"):
        CuratedLegalAct("clasificacion", "BOCM-20130417-22", VIA, None)
    with pytest.raises(InvalidLegalStatusError, match="fecha"):
        CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", VIA, None)
    with pytest.raises(InvalidLegalStatusError, match="día 1"):
        CuratedLegalAct(
            "antecedente_acuerdo_municipal", "BOPM-19130531-p3", VIA, date(1913, 2, 3), "mes"
        )
    with pytest.raises(InvalidLegalStatusError, match="formato"):
        CuratedLegalAct("deslinde_aprobado", "BOCM-2013", VIA, date(2013, 3, 8))


@pytest.mark.parametrize(
    "text",
    [
        "",
        " Valle",
        "dobles  espacios",
        "x" * 201,
        "con_guion_bajo",
        "terreno de don Fulano",
        "Explotaciones S.L.",
        "hasta la parcela 12",
        "junto al polígono 3",
        "a nombre de alguien",
        "zona ilegal",
        "linda con 28043A01200034",
    ],
)
def test_tramo_descrito_rechazado(text: str) -> None:
    problem = section_description_problem(text)
    assert problem is not None
    assert text.strip() == "" or text not in problem


def test_tramo_descrito_valido() -> None:
    assert (
        section_description_problem(
            "desde la raya jurisdiccional de Fuentidueña de Tajo hasta la zona concentrada "
            "de Villamanrique de Tajo (paraje «Barranco de San Pedro»)"
        )
        is None
    )
    # «don» solo como palabra entera: «Mondongo» no es una marca.
    assert section_description_problem("hasta el arroyo de Mondongo") is None


def _curated(*acts: CuratedLegalAct, count: int = 2) -> CuratedTrailLegalStatus:
    return CuratedTrailLegalStatus("Vereda X", count, acts)


def test_via_curada_invariantes_y_amojonamiento() -> None:
    approved2 = CuratedLegalAct(
        "deslinde_aprobado", "BOCM-20130417-22", ActScope("tramos", (2,)), date(2013, 3, 8)
    )
    landmark2 = CuratedLegalAct(
        "amojonamiento", "BOCM-20140101-1", ActScope("tramos", (2,)), date(2014, 1, 1)
    )
    _curated(approved2, landmark2)
    with pytest.raises(InvalidLegalStatusError, match="amojonamiento"):
        _curated(landmark2)
    early = CuratedLegalAct(
        "amojonamiento", "BOCM-20140101-1", ActScope("tramos", (2,)), date(2012, 1, 1)
    )
    with pytest.raises(InvalidLegalStatusError, match="amojonamiento"):
        _curated(approved2, early)
    whole = CuratedLegalAct("amojonamiento", "BOCM-20140101-1", VIA, date(2014, 1, 1))
    with pytest.raises(InvalidLegalStatusError, match="amojonamiento"):
        _curated(approved2, whole)
    unassigned = CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", SIN, date(2013, 3, 8))
    with pytest.raises(InvalidLegalStatusError, match="amojonamiento"):
        _curated(unassigned, landmark2)
    _curated(
        unassigned,
        CuratedLegalAct("amojonamiento", "BOCM-20140101-1", SIN, date(2014, 1, 1)),
    )
    with pytest.raises(InvalidLegalStatusError, match="repetido"):
        _curated(approved2, approved2)
    with pytest.raises(InvalidLegalStatusError, match="numero_tramos"):
        _curated(
            CuratedLegalAct(
                "deslinde_aprobado", "BOCM-20130417-22", ActScope("tramos", (3,)), date(2013, 3, 8)
            )
        )
    with pytest.raises(InvalidLegalStatusError, match="un solo tramo"):
        _curated(approved2, count=1)


def test_catalogo_invariantes() -> None:
    approved = CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", VIA, date(2013, 3, 8))
    trail = CuratedTrailLegalStatus("Vereda del Cañuelo", 1, (approved,))
    LegalStatusCatalog("28180", (_bocm(),), (trail,))
    with pytest.raises(InvalidLegalStatusError, match="no está declarada"):
        LegalStatusCatalog("28180", (), (trail,))
    with pytest.raises(InvalidLegalStatusError, match="ningún acto"):
        LegalStatusCatalog("28180", (_bocm(), _bocm("BOCM-20100826-21")), (trail,))
    with pytest.raises(InvalidLegalStatusError, match="mismo nombre normalizado"):
        LegalStatusCatalog(
            "28180",
            (_bocm(),),
            (trail, CuratedTrailLegalStatus("vereda del canuelo", 1, (approved,))),
        )
    late = CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", VIA, date(2013, 5, 1))
    with pytest.raises(InvalidLegalStatusError, match="posterior a la de publicación"):
        LegalStatusCatalog("28180", (_bocm(),), (CuratedTrailLegalStatus("Vereda Y", 1, (late,)),))
    month = CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", VIA, date(2013, 3, 1), "mes")
    with pytest.raises(InvalidLegalStatusError, match="solo vale en el BOPM"):
        LegalStatusCatalog("28180", (_bocm(),), (CuratedTrailLegalStatus("Vereda Y", 1, (month,)),))


def test_resolver_clasificacion_contra_anchuras() -> None:
    widths = parse_legal_widths(json.dumps(widths_document()), "28180")
    classification = CuratedLegalAct("clasificacion", "BOE-A-1969-49149", VIA, None)
    catalog = LegalStatusCatalog(
        "28180", (), (CuratedTrailLegalStatus("Vereda del Cañuelo", 1, (classification,)),)
    )
    [status] = resolve_legal_statuses(catalog, widths)
    [act] = status.acts
    assert act.act_date == date(1969, 10, 8)
    assert act.url == boe_record_url("BOE-A-1969-49149")
    assert act.published_on is None and act.bulletin == "BOE"
    for missing in (None, widths):
        other = CuratedLegalAct("clasificacion", "BOE-A-2000-1", VIA, None)
        bad = LegalStatusCatalog(
            "28180", (), (CuratedTrailLegalStatus("Vereda del Cañuelo", 1, (other,)),)
        )
        with pytest.raises(InvalidLegalStatusError) as info:
            resolve_legal_statuses(bad, missing)
        assert "vía 1, acto 1" in str(info.value)
        assert "BOE-A-2000-1" not in str(info.value)


# --- Estado ------------------------------------------------------------------


def test_prioridad_de_estados() -> None:
    classification = _act("clasificacion", day=None, identifier="BOE-A-1969-49149")
    start = _act("deslinde_inicio", day=date(2010, 7, 5))
    approved = _act("deslinde_aprobado")
    antecedent = _act("antecedente_acuerdo_municipal", day=date(1913, 2, 1))
    assert legal_state(_status(), 1) == "sin_datos"
    assert legal_state(_status(antecedent), 1) == "antecedente_sin_deslinde_aprobado"
    assert legal_state(_status(antecedent, classification), 1) == (
        "clasificada_sin_deslinde_localizado"
    )
    assert legal_state(_status(classification, start), 1) == "deslinde_en_tramitacion"
    unassigned_start = _act("deslinde_inicio", SIN, date(2010, 7, 5))
    assert legal_state(_status(classification, start, unassigned_start), 1) == (
        "deslinde_sin_tramo_asignado"
    )
    assert legal_state(_status(classification, approved, unassigned_start), 1) == "deslindada"
    # Un antecedente sin tramo asignado sigue contando como antecedente.
    assert legal_state(_status(_act("antecedente_acuerdo_municipal", SIN)), 2) == (
        "antecedente_sin_deslinde_aprobado"
    )
    # Un deslinde de otro tramo no alcanza esta unidad.
    other = _act("deslinde_aprobado", ActScope("tramos", (2,)))
    assert legal_state(_status(classification, other), 1) == ("clasificada_sin_deslinde_localizado")
    assert acts_for(_status(classification, other), 1) == (classification,)


def test_textos_de_cada_estado() -> None:
    approved = _act("deslinde_aprobado")
    assert describe_legal_status("deslindada", [approved]) == (
        "deslinde aprobado el 8 de marzo de 2013 (BOCM-20130417-22)"
    )
    start = _act("deslinde_inicio", day=date(2010, 7, 5))
    assert describe_legal_status("deslinde_en_tramitacion", [start]) == (
        "deslinde en tramitación: inicio del deslinde el 5 de julio de 2010 "
        "(BOCM-20130417-22); aprobación no localizada en las fuentes consultadas"
    )
    unassigned = _act("deslinde_aprobado", SIN)
    assert describe_legal_status("deslinde_sin_tramo_asignado", [unassigned]) == (
        "deslinde de una parte de la vía, sin tramo asignado en el dato curado: aprobación "
        "del deslinde el 8 de marzo de 2013 (BOCM-20130417-22); no localizado en qué tramo"
    )
    classification = _act("clasificacion", day=None, identifier="BOE-A-1969-49149")
    assert describe_legal_status("clasificada_sin_deslinde_localizado", [classification]) == (
        "clasificada por la orden de 8 de octubre de 1969 (BOE-A-1969-49149); deslinde no "
        "localizado en las fuentes consultadas"
    )
    assert describe_legal_status("sin_datos", ()) == (
        "sin datos de estado jurídico en el dato curado; no localizado en las fuentes consultadas"
    )
    for state in (
        "deslindada",
        "deslinde_sin_tramo_asignado",
        "deslinde_en_tramitacion",
        "clasificada_sin_deslinde_localizado",
        "antecedente_sin_deslinde_aprobado",
    ):
        with pytest.raises(InvalidLegalStatusError):
            describe_legal_status(state, ())


def test_bopm_con_precision_de_mes() -> None:
    act = LegalAct(
        kind="antecedente_acuerdo_municipal",
        act_date=date(1913, 2, 1),
        date_precision="mes",
        scope=VIA,
        identifier="BOPM-19130531-p3",
        bulletin="BOPM",
        url=BOPM_URL_PREFIX + "bib/554.do",
        published_on=date(1913, 5, 31),
        page=3,
        section_description=None,
        provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
    )
    assert format_act_date(act.act_date, "mes") == "febrero de 1913"
    assert describe_legal_status("antecedente_sin_deslinde_aprobado", [act]) == (
        "antecedente: acuerdo municipal de deslinde de febrero de 1913 (BOPM de 31 de mayo "
        "de 1913, p. 3); deslinde aprobado no localizado en las fuentes consultadas"
    )
    assert cite_legal_act(act) == (
        "acuerdo municipal de deslinde en febrero de 1913 (BOPM de 31 de mayo de 1913, p. 3) "
        f"{BOPM_URL_PREFIX}bib/554.do"
    )


# --- Asociación --------------------------------------------------------------


def test_asociacion_exacta_por_nombre_y_tramo() -> None:
    approved = _act("deslinde_aprobado", ActScope("tramos", (2,)))
    statuses = (
        TrailLegalStatus("Vereda X", 2, (approved,)),
        TrailLegalStatus("Vereda Sola", 1, (_act("deslinde_aprobado"),)),
        TrailLegalStatus("Vereda Huérfana", 1, (_act("deslinde_aprobado"),)),
    )
    trails = [
        idem_trail("2818001,1", "Vereda X. Tramo 1º"),
        idem_trail("2818001,2", "Vereda X.(Tramo 2)"),
        idem_trail("2818002", "Vereda sola"),
        idem_trail("2818003", "Vereda Parecida"),
        idem_trail("2818004,1", "Vereda X.(Tramo 2)"),
        idem_trail("281800A", "Abrevadero", trail_type="Abrevadero"),
        idem_trail("2819901", "Vereda X", municipality_code="28199"),
    ]
    matches, orphans = associate_legal_statuses("28180", trails, statuses)
    by_code = {m.trail_code: m for m in matches}
    assert [m.trail_code for m in matches] == sorted(by_code)
    assert "2819901" not in by_code
    assert by_code["2818001,1"].outcome == "casada"
    assert by_code["2818001,1"].state == "sin_datos" and by_code["2818001,1"].acts == ()
    assert by_code["2818001,2"].state == "deslindada"
    assert by_code["2818002"].state == "deslindada"
    assert by_code["2818003"].reason == REASON_NO_MATCH
    assert by_code["2818004,1"].reason == REASON_TRAMO_CONFLICT
    assert by_code["281800A"].reason == REASON_ANEJO
    assert all(m.state == "sin_datos" for m in matches if m.outcome == "sin_casar")
    assert [(o.name, o.section) for o in orphans] == [("Vereda Huérfana", None)]


def test_asociacion_sin_fichero_y_tipo_desconocido() -> None:
    trails = [idem_trail("2818001", "Vereda X"), idem_trail("2818002", "Raro", trail_type="Raro")]
    matches, orphans = associate_legal_statuses("28180", trails, None)
    assert {m.reason for m in matches} == {REASON_NO_FILE} and orphans == ()
    with pytest.raises(UnknownLivestockTrailTypeError):
        associate_legal_statuses("28180", trails, ())


def test_resolver_rellena_la_procedencia_de_cada_acto() -> None:
    """#399: cada acto lleva la procedencia de su disposición, o la de la orden de
    `anchuras.json` en una clasificación (va al `.procedencia.json`)."""
    widths = parse_legal_widths(json.dumps(widths_document()), "28180")
    disposition = _bocm()
    catalog = LegalStatusCatalog(
        "28180",
        (disposition,),
        (
            CuratedTrailLegalStatus(
                "Vereda del Cañuelo",
                1,
                (
                    CuratedLegalAct("clasificacion", "BOE-A-1969-49149", VIA, None),
                    CuratedLegalAct("deslinde_aprobado", "BOCM-20130417-22", VIA, date(2013, 3, 8)),
                ),
            ),
        ),
    )
    [status] = resolve_legal_statuses(catalog, widths)
    classification, approved = status.acts
    [order] = [o for o in widths.orders if o.identifier == "BOE-A-1969-49149"]
    assert classification.provenance == order.provenance
    assert approved.provenance == disposition.provenance


def test_asociacion_por_tramo_igual_que_el_bucle() -> None:
    """#399: `associate_trail_legal_status` da, tramo a tramo, lo mismo que
    `associate_legal_statuses` (que la usa)."""
    approved = _act("deslinde_aprobado", ActScope("tramos", (2,)))
    statuses = (
        TrailLegalStatus("Vereda X", 2, (approved,)),
        TrailLegalStatus("Vereda Sola", 1, (_act("deslinde_aprobado"),)),
    )
    trails = [
        idem_trail("2818001,1", "Vereda X. Tramo 1º"),
        idem_trail("2818001,2", "Vereda X.(Tramo 2)"),
        idem_trail("2818002", "Vereda sola"),
        idem_trail("2818003", "Vereda Parecida"),
        idem_trail("2818004,1", "Vereda X.(Tramo 2)"),
        idem_trail("281800A", "Abrevadero", trail_type="Abrevadero"),
    ]
    for curated in (statuses, None):
        matches, _ = associate_legal_statuses("28180", trails, curated)
        by_code = {m.trail_code: m for m in matches}
        for trail in trails:
            single = associate_trail_legal_status(
                trail.trail_code, trail.name, trail.trail_type, curated
            )
            assert single == by_code[trail.trail_code]
    with pytest.raises(UnknownLivestockTrailTypeError):
        associate_trail_legal_status("2818009", "Raro", "Raro", statuses)
    # Sin fichero no se mira el tipo (como el bucle).
    assert associate_trail_legal_status("2818009", "Raro", "Raro", None).reason == REASON_NO_FILE


# --- Vocabulario (lección de #283) --------------------------------------------

_FORBIDDEN = ("no existe", "ilegal", "ocupa", "finca", *BANNED_WORDS)


def _strings_outside_markers(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skipped: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign | ast.Assign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "PERSON_MARKERS" for t in targets):
                skipped.update(id(n) for n in ast.walk(node))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skipped
    ]


@pytest.mark.parametrize(
    "relative",
    [
        "domain/legal_status.py",
        "adapters/curated_legal_status/files.py",
        "application/associate_legal_statuses.py",
        "ports/legal_status_catalog.py",
    ],
)
def test_vocabulario_prohibido_en_el_fuente(relative: str) -> None:
    path = SRC / relative
    text = " ".join(_strings_outside_markers(path)).casefold()
    comments = " ".join(
        line.split("#", 1)[1]
        for line in path.read_text(encoding="utf-8").splitlines()
        if "#" in line
    ).casefold()
    for word in _FORBIDDEN:
        assert word.casefold() not in text, word
        assert word.casefold() not in comments, word
    assert "finca" in PERSON_MARKERS  # la lista de marcas sí la nombra


# --- Clasificación anulada por sentencia (historia #794, ADR 0139) ------------------------
def _boe_act(kind: str, identifier: str, year: int, annuls: str | None = None) -> LegalAct:
    return LegalAct(
        kind=kind,  # type: ignore[arg-type]
        act_date=date(year, 1, 1),
        date_precision="dia",
        scope=ActScope("via_completa"),
        identifier=identifier,
        bulletin="BOE",
        url=f"https://www.boe.es/buscar/doc.php?id={identifier}",
        published_on=None,
        page=None,
        section_description=None,
        provenance=Provenance("BOE", "https://www.boe.es", date(2026, 12, 12)),
        annuls=annuls,
    )


def test_anulacion_lleva_annuls_y_solo_ella() -> None:
    with pytest.raises(InvalidLegalStatusError, match="annuls"):
        _boe_act("clasificacion_anulada_sentencia", "BOE-A-1978-1", 1978)
    with pytest.raises(InvalidLegalStatusError, match="annuls"):
        _boe_act("clasificacion", "BOE-A-1974-1", 1974, annuls="BOE-A-1960-1")


def test_anulacion_sin_fecha_y_sin_alcance_sin_tramo() -> None:
    CuratedLegalAct(
        "clasificacion_anulada_sentencia", "BOE-A-1978-1", ActScope("via_completa"), None
    )
    with pytest.raises(InvalidLegalStatusError, match="no lleva fecha"):
        CuratedLegalAct(
            "clasificacion_anulada_sentencia",
            "BOE-A-1978-1",
            ActScope("via_completa"),
            date(1978, 1, 1),
        )
    with pytest.raises(InvalidLegalStatusError, match="sin_tramo_asignado"):
        CuratedLegalAct(
            "clasificacion_anulada_sentencia", "BOE-A-1978-1", ActScope("sin_tramo_asignado"), None
        )


def test_estado_con_clasificacion_anulada() -> None:
    classification = _boe_act("clasificacion", "BOE-A-1974-1", 1974)
    annulment = _boe_act("clasificacion_anulada_sentencia", "BOE-A-1978-1", 1978, "BOE-A-1974-1")
    other = _boe_act("clasificacion", "BOE-A-1969-1", 1969)
    status = TrailLegalStatus("Colada", 1, (classification, annulment))
    assert legal_state(status, None) == "sin_clasificacion_vigente_localizada"
    text = describe_legal_status("sin_clasificacion_vigente_localizada", status.acts)
    assert text == (
        "clasificación anulada por sentencia: la orden de 1 de enero de 1978 (BOE-A-1978-1) "
        "anula la clasificación de la orden de 1 de enero de 1974 (BOE-A-1974-1); "
        "clasificación vigente no localizada en las fuentes consultadas"
    )
    both = TrailLegalStatus("Colada", 1, (other, classification, annulment))
    assert legal_state(both, None) == "clasificada_sin_deslinde_localizado"
    assert "clasificación anulada por sentencia" in cite_legal_act(annulment)
