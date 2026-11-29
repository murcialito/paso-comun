"""Historia #242: listado de revisión con concordancia entre revisoras (`revision-candidatos`).

Todo sintético y sin red. Los casos con las dos revisoras de #237 usan las fixtures de
`tests/fixtures/candidatos_doble/`; los de recuentos construyen informes con N candidatos
sintéticos y revisiones en memoria.
"""

import dataclasses
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from parcel_intel.application.list_candidate_reviews import MunicipalReviewListing
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.cut_candidate import CutCandidate, MunicipalCutCandidateReport
from parcel_intel.domain.review_agreement import agreement
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
DOBLE = ROOT / "tests" / "fixtures" / "candidatos_doble"
REVISION = ROOT / "tests" / "fixtures" / "candidatos_revision"
INE = doble.INE
IDS = {role: c.candidate_id for role, c in revision.candidates().items()}
A, B, T = doble.REVIEWER_A, doble.REVIEWER_B, doble.TIEBREAKER
C = "revisora-sintetica-c"
WHEN = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def _run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, curated: Path | None = None
) -> tuple[int, str, str]:
    for name in ("candidatos", "comparacion"):
        if not (tmp_path / name).exists():
            shutil.copytree(REVISION / name, tmp_path / name)
    if curated is None:
        curated = tmp_path / "curated"
        if not curated.exists():
            shutil.copytree(DOBLE / "curated", curated)
    argv = [
        "revision-candidatos",
        "--municipio",
        INE,
        "--curated",
        str(curated),
        "--entrada",
        str(tmp_path / "candidatos"),
        "--comparacion",
        str(tmp_path / "comparacion"),
        "--prioridad",
        str(tmp_path / "sin_prioridad"),
    ]
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _candidates(count: int) -> tuple[CutCandidate, ...]:
    return tuple(
        revision.make_candidate(
            "via_pecuaria_oficial",
            f"VP-N-{n}",
            (((revision.X0, revision.Y0 + 10 * n), (revision.X0 + 100, revision.Y0 + 10 * n)),),
            0.8,
            0.5,
        )
        for n in range(count)
    )


def _review(
    candidate: CutCandidate, user: str, approved: bool, minutes: int = 0
) -> CandidateReview:
    at = WHEN + timedelta(minutes=minutes)
    if approved:
        return CandidateReview(
            candidate.candidate_id,
            "approved",
            reviewed_by=user,
            reviewed_at=at,
            candidate_sha256=candidate_fingerprint(candidate),
            origin="por_revisora",
        )
    return CandidateReview(
        candidate.candidate_id,
        "rejected",
        reviewed_by=user,
        reviewed_at=at,
        review_note="Se ve.",
        origin="por_revisora",
    )


def _state_for(
    candidates: tuple[CutCandidate, ...],
    reviews: list[CandidateReview],
    roster: ReviewerRoster | None = None,
) -> MunicipalReviewListing:
    roster = ReviewerRoster((A, B)) if roster is None else roster
    base = revision.report()
    report = MunicipalCutCandidateReport(
        municipality_code=INE,
        method=base.method,
        discrepancy_criterion_id=base.discrepancy_criterion_id,
        base_record_ids=base.base_record_ids,
        signals=base.signals,
        candidates=tuple(sorted(candidates, key=lambda c: c.candidate_id)),
    )
    state = reconcile(report, CandidateReviewSet(tuple(reviews), roster))
    return MunicipalReviewListing(
        INE,
        "listado",
        state=state,
        images={item.candidate.candidate_id: "con_imagenes" for item in state.candidates},
    )


def _print(listing: MunicipalReviewListing, capsys: pytest.CaptureFixture[str]) -> list[str]:
    main._print_review_listing(listing)
    return capsys.readouterr().out.splitlines()


def _candidate_line(lines: list[str], candidate_id: str) -> int:
    (found,) = [i for i, line in enumerate(lines) if line.startswith(candidate_id + " ")]
    return found


def test_ca1_revisiones_y_modalidad_por_candidato(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un candidato con dos revisiones por revisora cuando se ejecuta
    `revision-candidatos` entonces su línea va seguida de una línea por revisión con
    `<usuario> <aprobado|rechazado> <reviewed_at>` (orden por `reviewed_at` y usuario), sin
    notas, y la misma línea del candidato muestra la modalidad `revision=simple|doble|desempate`
    cuando el estado es aprobado/rechazado."""
    code, out, _ = _run(capsys, tmp_path)
    lines = out.splitlines()
    i = _candidate_line(lines, IDS["aprobado"])
    assert " aprobado " in lines[i] and " revision=doble " in lines[i]
    assert [x.split()[:2] for x in lines[i + 1 : i + 3]] == [[A, "aprobado"], [B, "aprobado"]]
    assert all(re.fullmatch(r"  \S+ aprobado \S+", x) for x in lines[i + 1 : i + 3])
    j = _candidate_line(lines, IDS["rechazado"])
    assert " revision=doble " in lines[j]
    k = _candidate_line(lines, IDS["sin_revision"])
    assert " revision=desempate " in lines[k]
    assert [x.split()[0] for x in lines[k + 1 : k + 4]] == [A, B, T]
    assert "Se ve" not in out and doble.REJECT_NOTE not in out
    assert code == 1  # la huérfana del fixture sigue haciendo salir con 1


def test_ca2_en_disputa_se_informa_y_no_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un candidato `en_disputa` cuando se lista entonces su estado sale
    `en_disputa`, con sus dos revisiones, `revision=-`, el resumen añade `en_disputa=N` y el
    comando sale con 0 si no hay otro motivo de fallo."""
    candidates = _candidates(1)
    listing = _state_for(
        candidates, [_review(candidates[0], A, True), _review(candidates[0], B, False, 1)]
    )
    lines = _print(listing, capsys)
    i = _candidate_line(lines, candidates[0].candidate_id)
    assert " en_disputa " in lines[i] and " revision=- " in lines[i]
    assert [x.split()[:2] for x in lines[i + 1 : i + 3]] == [[A, "aprobado"], [B, "rechazado"]]
    assert any(line.startswith(f"resumen {INE}:") and "en_disputa=1" in line for line in lines)
    assert not listing.failed


def test_ca3_revision_heredada_es_simple_y_no_aporta_pares(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dado un candidato con una sola revisión heredada (`revision.json`, transición)
    cuando se lista entonces sale `revision=simple`, con su revisión, y no aporta pares a la
    concordancia."""
    candidates = _candidates(1)
    inherited = CandidateReview(
        candidates[0].candidate_id,
        "approved",
        reviewed_by=A,
        reviewed_at=WHEN,
        candidate_sha256=candidate_fingerprint(candidates[0]),
    )
    listing = _state_for(candidates, [inherited], ReviewerRoster())
    lines = _print(listing, capsys)
    i = _candidate_line(lines, candidates[0].candidate_id)
    assert " revision=simple " in lines[i]
    assert lines[i + 1].split()[:2] == [A, "aprobado"]
    assert f"concordancia {INE}: no calculable (sin pares)" in lines


def _pairs_listing(
    outcomes: list[tuple[bool, bool]], second: str = B
) -> tuple[MunicipalReviewListing, tuple[CutCandidate, ...]]:
    candidates = _candidates(len(outcomes))
    reviews = []
    for candidate, (a, b) in zip(candidates, outcomes, strict=True):
        reviews += [_review(candidate, A, a), _review(candidate, second, b, 1)]
    return _state_for(candidates, reviews), candidates


def test_ca4_porcentaje_y_kappa_por_pareja(capsys: pytest.CaptureFixture[str]) -> None:
    """CA4. Dados N candidatos con pares de dos revisoras A y B cuando se lista entonces el
    resumen del municipio imprime `concordancia <ine>: pares=N coinciden=K acuerdo=<K/N en %>`
    y una línea `kappa <A>+<B>: pares=… kappa=<valor> a_aprobado=… a_rechazado=…
    b_aprobado=… b_rechazado=…`; el valor coincide con el cálculo a mano (3 A/A, 1 R/R, 1 A/R,
    1 R/A: po = 4/6, pe = 5/9, κ = 0,25)."""
    outcomes = [(True, True)] * 3 + [(False, False), (True, False), (False, True)]
    listing, _ = _pairs_listing(outcomes)
    lines = _print(listing, capsys)
    assert f"concordancia {INE}: pares=6 coinciden=4 acuerdo=66.7%" in lines
    assert (
        f"kappa {A}+{B}: pares=6 kappa=0.250 a_aprobado=4 a_rechazado=2 b_aprobado=4 b_rechazado=2"
        in lines
    )


def test_ca5_sin_pares_y_sin_variacion(capsys: pytest.CaptureFixture[str]) -> None:
    """CA5. Dado un municipio sin ningún par (sin revisiones, solo revisión simple, o solo
    propuestos) cuando se lista entonces imprime `concordancia <ine>: no calculable (sin
    pares)` y ninguna línea kappa; y con acuerdo total en una sola categoría imprime
    `kappa …: no calculable (sin variación)`."""
    candidates = _candidates(2)
    lines = _print(_state_for(candidates, []), capsys)
    assert f"concordancia {INE}: no calculable (sin pares)" in lines
    assert not any(line.startswith("kappa") for line in lines)
    listing, _ = _pairs_listing([(True, True), (True, True)])
    lines = _print(listing, capsys)
    assert f"concordancia {INE}: pares=2 coinciden=2 acuerdo=100.0%" in lines
    assert any(
        line.startswith(f"kappa {A}+{B}:") and "kappa=no calculable (sin variación)" in line
        for line in lines
    )


def test_ca6_una_linea_kappa_por_pareja_y_porcentaje_global(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. Dados dos pares de revisoras distintas (A+B y A+C) cuando se lista entonces hay
    una línea kappa por pareja y el porcentaje bruto global suma ambas."""
    candidates = _candidates(4)
    reviews = []
    for candidate, (second, a, b) in zip(
        candidates,
        [(B, True, True), (B, False, True), (C, True, True), (C, False, False)],
        strict=True,
    ):
        reviews += [_review(candidate, A, a), _review(candidate, second, b, 1)]
    lines = _print(_state_for(candidates, reviews), capsys)
    assert f"concordancia {INE}: pares=4 coinciden=3 acuerdo=75.0%" in lines
    kappas = [line for line in lines if line.startswith("kappa ")]
    assert [line.split(":")[0] for line in kappas] == [f"kappa {A}+{B}", f"kappa {A}+{C}"]


def test_ca7_el_desempate_no_altera_pares_ni_kappa() -> None:
    """CA7. Dado un candidato con tres revisiones (desempate) cuando se calcula la
    concordancia entonces solo cuentan las dos primeras decisivas y el desempate no altera
    pares ni kappa."""
    candidates = _candidates(1)
    only = candidates[0]
    two = [_review(only, A, True), _review(only, B, False, 1)]
    tiebreak = _review(only, T, True, 2)
    three = [*two, dataclasses.replace(tiebreak, review_note="Desempate.")]
    without = agreement(_state_for(candidates, two).state)  # type: ignore[arg-type]
    with_tiebreak = agreement(_state_for(candidates, three).state)  # type: ignore[arg-type]
    assert without == with_tiebreak
    assert with_tiebreak.pairs == 1 and with_tiebreak.agreements == 0
    assert [p.first for p in with_tiebreak.by_pair] == [A]


def test_ca8_caducadas_huerfanas_y_ficheros_no_validos_siguen_igual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dada una aprobación caducada o una revisión huérfana o un fichero de revisiones
    no válido cuando se lista entonces el comportamiento de salida (1) y los mensajes siguen
    igual que antes (sin repetir valores rechazados); la concordancia no cuenta las
    huérfanas."""
    code, out, err = _run(capsys, tmp_path)
    assert code == 1 and err == ""
    assert any(line.startswith(f"huérfana {revision.orphan_id()} ") for line in out.splitlines())
    # Pares de la fixture: aprobado y rechazado coinciden; caducado y sin_revision, no.
    assert f"concordancia {INE}: pares=4 coinciden=2 acuerdo=50.0%" in out.splitlines()
    # Un fichero no válido falla el municipio y no repite el valor.
    bad = tmp_path / "curated" / INE / "revisiones" / f"{A}.json"
    bad.write_text('{"revisiones": "valor-secreto-rechazado"}', encoding="utf-8")
    code, out, err = _run(capsys, tmp_path)
    assert code == 1
    assert "valor-secreto-rechazado" not in out + err
    assert "concordancia" not in out


def test_ca9_nada_confidencial_ni_publicable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado cualquier listado cuando se imprime entonces no aparecen `review_note`,
    `trail_id`, procedencias, URLs ni nada escrito en disco, y no se escribe nada en `site/`
    (la concordancia no es publicable; `publicar-candidatos` no la lee ni la emite)."""
    _run(capsys, tmp_path)  # prepara las entradas
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}
    _, out, err = _run(capsys, tmp_path)
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")} == before
    text = out + err
    for note in (doble.REJECT_NOTE, doble.APPROVE_NOTE, doble.TIEBREAK_NOTE):
        assert note not in text
    assert "http" not in text and "VP-SINT" not in text and "99999A" not in text
    assert not re.search(r"[0-9]{7}[A-Z]{2}[0-9]{4}[A-Z]", text)
    published = (ROOT / "src" / "parcel_intel").rglob("*published*")
    for path in published:
        if path.is_file() and path.suffix == ".py":
            assert "review_agreement" not in path.read_text(encoding="utf-8")


def test_ca10_funcion_pura_de_dominio_sin_entrada_salida() -> None:
    """CA10. Dado el comando cuando se ejecuta sin red ni base entonces solo lee ficheros;
    el cálculo de concordancia es una función pura de dominio con tests unitarios (0 pares,
    pe = 1, kappa negativo: `tests/domain/test_review_agreement.py`)."""
    source = (ROOT / "src" / "parcel_intel" / "domain" / "review_agreement.py").read_text(
        encoding="utf-8"
    )
    imports = re.findall(r"^(?:from|import) (\S+)", source, flags=re.MULTILINE)
    assert all(name.startswith(("parcel_intel.domain", "dataclasses")) for name in imports)
    empty = _state_for(_candidates(1), [])
    assert empty.state is not None and agreement(empty.state).pairs == 0
