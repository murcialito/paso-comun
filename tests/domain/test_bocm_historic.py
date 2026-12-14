"""Dominio del BOCM histórico (historia #807). Slugs y HTML inventados."""

from datetime import date

import pytest

from parcel_intel.domain.bocm_historic import (
    BulletinFailure,
    BulletinTextRecord,
    HistoricFinding,
    InvalidHistoricFindingError,
    YearCoverage,
    classify_failure,
    current_failures,
    finding_cache_problem,
    guessed_pdf_urls,
    issues_in_index_page,
    normalize_page,
    not_located_lines,
    parse_bulletin_slug,
    parse_findings,
    part_ids,
    pdf_links_in_bulletin_page,
    screen_page,
    trail_name_problem,
)

ROOT = "https://www.bocm.es/boletin/CM_Boletin_BOCM"


def test_parse_slug_con_suplemento_y_parte() -> None:
    slug = parse_bulletin_slug("bocm-19010109-supl-1-5-p2")
    assert slug.issue == "bocm-19010109-supl-1-5"
    assert slug.published_on == date(1901, 1, 9)
    assert (slug.number, slug.supplement, slug.part) == (5, 1, 2)
    assert slug.part_id == "bocm-19010109-supl-1-5-p2"


def test_parse_slug_conserva_supl_0() -> None:
    slug = parse_bulletin_slug("bocm-19010109-supl-0-15")
    assert slug.issue == "bocm-19010109-supl-0-15"
    assert slug.supplement == 0


@pytest.mark.parametrize("text", ["bocm-1901-1", "BOCM-19010101-1", "bocm-19011301-1", "x"])
def test_parse_slug_invalido_sin_repetir_valor(text: str) -> None:
    with pytest.raises(ValueError) as info:
        parse_bulletin_slug(text)
    assert text not in str(info.value)


def test_indice_y_enlaces_de_la_pagina() -> None:
    html = (
        '<a href="/boletin/bocm-19010105-3">a</a><a href="/boletin/bocm-19010105-3">a</a>'
        '<a href="/boletin/bocm-19010107-supl-2-4">b</a><a href="/otra">c</a>'
    )
    assert issues_in_index_page(html) == ("bocm-19010105-3", "bocm-19010107-supl-2-4")
    page = (
        f'<a href="{ROOT}/1901/01/05/sumario.pdf">s</a>'
        f'<a href="{ROOT}/1901/01/05/00300.PDF">1</a>'
        f'<a href="/boletin/CM_Boletin_BOCM/1901/01/05/00300%2C0.pdf">2</a>'
        f'<a href="{ROOT}/1901/01/05/i.pdf">i</a>'
        f'<a href="{ROOT}/1901/01/05/00300.PDF">1 otra vez</a>'
    )
    assert pdf_links_in_bulletin_page(page) == (
        f"{ROOT}/1901/01/05/00300.PDF",
        f"{ROOT}/1901/01/05/00300%2C0.pdf",
    )


def test_nombres_adivinados_y_partes() -> None:
    urls = guessed_pdf_urls(parse_bulletin_slug("bocm-19010105-3"))
    assert urls == (
        f"{ROOT}/1901/01/05/00300.pdf",
        f"{ROOT}/1901/01/05/00300.PDF",
        f"{ROOT}/1901/01/05/300.pdf",
        f"{ROOT}/1901/01/05/300.PDF",
    )
    assert len(guessed_pdf_urls(parse_bulletin_slug("bocm-19010105-supl-1-123"))) == 2
    assert part_ids("bocm-19010105-3", 3) == (
        "bocm-19010105-3",
        "bocm-19010105-3-p1",
        "bocm-19010105-3-p2",
    )


@pytest.mark.parametrize(
    ("reason", "kind"),
    [
        ("<HTTPError 404: 'Not Found'>", "no_encontrado"),
        ("no_encontrado: 404", "no_encontrado"),
        ("PdfReadError('Invalid object')", "pdf_ilegible"),
        ("LimitReachedError('x')", "pdf_ilegible"),
        ("TimeoutError()", "otro"),
    ],
)
def test_clasifica_fallos(reason: str, kind: str) -> None:
    assert classify_failure(reason) == kind


def test_fallos_vigentes_ultimo_motivo_y_resueltos_fuera() -> None:
    log = [
        ("bocm-19010105-3", "404"),  # boletín hecho: resuelto
        ("bocm-19010107-4", "404"),
        ("bocm-19010107-4", "PdfReadError()"),  # el último manda
        ("bocm-19010109-5-p1", "TimeoutError()"),
        ("bocm-19010110-6", "404"),  # tiene procedencia: resuelto
        ("no-es-slug", "x"),
    ]
    failures = current_failures(
        log, frozenset({"bocm-19010105-3"}), lambda part: part == "bocm-19010110-6"
    )
    assert failures == (
        BulletinFailure("bocm-19010107-4", "bocm-19010107-4", "pdf_ilegible"),
        BulletinFailure("bocm-19010109-5", "bocm-19010109-5-p1", "otro"),
    )


def _record(part: str = "bocm-19010105-3", pages: int = 2) -> BulletinTextRecord:
    return BulletinTextRecord(
        parse_bulletin_slug(part),
        f"{ROOT}/1901/01/05/00300.pdf",
        date(2026, 12, 14),
        "0" * 64,
        pages,
        "l",
        None,
    )


def test_normaliza_y_criba() -> None:
    assert normalize_page("Vía Pecua-\nria y CAÑADA­\nREAL") == "via pecuaria y canadareal"
    record = _record()
    assert screen_page(record, 1, "Sin nada", frozenset({"28043"})) is None
    assert screen_page(record, 1, "Cordel sin más", frozenset({"28043"})) is None
    hit = screen_page(record, 2, "Cordel en Colmenar de Oreja; ocupación", frozenset({"28043"}))
    assert hit is not None
    assert (hit.page, hit.municipalities, hit.trail_terms, hit.act_terms) == (
        2,
        ("28043",),
        ("cordel",),
        ("ocupacion",),
    )
    only_other = screen_page(record, 1, "Vereda en Aranjuez", frozenset({"28043"}))
    assert only_other is None


def _raw(**overrides: object) -> dict[str, object]:
    from parcel_intel.domain.bocm_historic import (
        FINDINGS_FORMAT,
        HISTORIC_LICENSE,
        HISTORIC_SOURCE,
    )

    finding: dict[str, object] = {
        "id": "bh-001",
        "boletin": "bocm-19010105-3",
        "pagina": 1,
        "url": f"{ROOT}/1901/01/05/00300.pdf",
        "ine": "28043",
        "acto": "amojonamiento",
        "via": "Vereda inventada",
        "organismo": "comunidad_madrid",
    }
    finding.update(overrides)
    return {
        "formato": FINDINGS_FORMAT,
        "fuente": HISTORIC_SOURCE,
        "licencia": HISTORIC_LICENSE,
        "hallazgos": [finding],
    }


def test_parse_findings_valido_y_raiz_estricta() -> None:
    (finding,) = parse_findings(_raw())
    assert finding.part_id == "bocm-19010105-3" and finding.trail_name == "Vereda inventada"
    raw = _raw()
    raw["formato"] = "otro@1"
    with pytest.raises(InvalidHistoricFindingError, match="formato"):
        parse_findings(raw)
    with pytest.raises(InvalidHistoricFindingError, match="raíz"):
        parse_findings({**_raw(), "extra": 1})
    with pytest.raises(InvalidHistoricFindingError, match="pagina"):
        parse_findings(_raw(pagina=True))


@pytest.mark.parametrize(
    "name",
    ["Cañada Real de Doña Inventada", "Vereda de Inventos, S.A.", "Colada_x", "  "],
)
def test_nombre_de_via_rechazado(name: str) -> None:
    assert trail_name_problem(name) is not None


def test_nombre_de_via_admitido() -> None:
    assert trail_name_problem("Cordel de la Inventada nº 2 - tramo 1º") is None


def test_cruce_con_la_caché() -> None:
    (finding,) = parse_findings(_raw(pagina=2))
    assert finding_cache_problem(0, finding, None) is not None
    assert finding_cache_problem(0, finding, _record(pages=2)) is None
    assert "pagina" in (finding_cache_problem(0, finding, _record(pages=1)) or "")


def test_no_localizado() -> None:
    finding = HistoricFinding(
        "bh-001", "bocm-19830105-1", 1, "u", "28043", "deslinde", "V", "comunidad_madrid"
    )
    coverage = [
        YearCoverage(
            1983, 5, 5, 10, (BulletinFailure("bocm-19830106-2", "bocm-19830106-2", "pdf_ilegible"),)
        ),
        YearCoverage(2008, 3, 3, 6, ()),
    ]
    lines = not_located_lines([finding], coverage, ["28043"])
    assert "28043: deslinde:" not in "\n".join(lines)
    assert lines[0] == (
        "28043: clasificacion: no localizado en el BOCM 1983–2008 "
        "(8 boletines leídos, 1 no legibles)"
    )
    assert len(lines) == 4


def test_huella_y_revision_de_hallazgos_810() -> None:
    from parcel_intel.domain.bocm_historic import (
        InvalidReviewedFindingError,
        finding_fingerprint,
        parse_reviewed,
    )
    from tests.bocm_revision_support import AMOJONAMIENTO, parsed, reviewed_document

    findings = parsed()
    assert len(finding_fingerprint(findings[0])) == 64
    assert len({finding_fingerprint(f) for f in findings}) == len(findings)
    assert parse_reviewed(reviewed_document(AMOJONAMIENTO), findings)[0].finding_id == AMOJONAMIENTO
    with pytest.raises(InvalidReviewedFindingError):
        parse_reviewed([], findings)
