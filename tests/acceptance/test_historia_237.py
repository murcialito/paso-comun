"""Historia #237: doble revisión independiente de los candidatos a corte (un fichero por
revisora, `en_disputa`, desempate y transición).

Todo es sintético y sin red. Las revisiones por revisora y el fichero de revisoras salen de
`tests/fixtures/candidatos_doble/` (ver su `LEEME.md`); los candidatos, de
`tests/fixtures/candidatos_revision/` (#168). Cada test copia las fixtures a `tmp_path` antes
de modificarlas y parte siempre del documento original (lección de #168).
"""

import dataclasses
import json
import re
import shutil
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import (
    CANDIDATE_TIEBREAKERS,
    TRANSITION,
    CandidateReview,
    CandidateReviewSet,
    CandidateReviewState,
    InvalidCandidateReviewError,
    ReviewedCandidate,
    ReviewerRoster,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.ports.errors import CandidateReviewFileError
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
DOBLE = ROOT / "tests" / "fixtures" / "candidatos_doble"
REVISION = ROOT / "tests" / "fixtures" / "candidatos_revision"
PUBLICAR = ROOT / "tests" / "fixtures" / "candidatos_publicar"
INE = doble.INE
CANDIDATES = revision.candidates()
IDS = {role: candidate.candidate_id for role, candidate in CANDIDATES.items()}
SECRET = "valor-secreto-rechazado"
REFERENCE = "99999A00109102"  # forma de referencia catastral, sintética (prefijo 99999)
WHEN = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
A, B, T = doble.REVIEWER_A, doble.REVIEWER_B, doble.TIEBREAKER


# --- Utilidades -----------------------------------------------------------------------


class Curated:
    """Copia de `candidatos_doble/curated` en `tmp_path`, con ayudantes para modificarla."""

    def __init__(self, root: Path, roster: bool = True) -> None:
        self.root = root / "curated"
        shutil.copytree(DOBLE / "curated", self.root)
        if not roster:
            self.roster.unlink()

    @property
    def roster(self) -> Path:
        return self.root / "revisoras.json"

    @property
    def directory(self) -> Path:
        return self.root / INE / "revisiones"

    def file(self, user: str) -> Path:
        return self.directory / f"{user}.json"

    def write(self, user: str, document: object, name: str | None = None) -> Path:
        path = self.directory / (name or f"{user}.json")
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        return path

    def write_inherited(self, document: object) -> None:
        path = self.root / INE / "revision.json"
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    def keep(self, user: str, *roles: str) -> None:
        """Deja en el fichero de `user` solo las revisiones de `roles` (del original)."""
        document = _original(user)
        wanted = {IDS[role] for role in roles}
        document["revisiones"] = [r for r in document["revisiones"] if r["candidate_id"] in wanted]
        self.write(user, document)

    def reviews(self) -> CandidateReviewSet:
        return CuratedCandidateReviewFiles(self.root).reviews(INE)

    def state(self) -> CandidateReviewState:
        return reconcile(revision.report(), self.reviews())


def _original(user: str) -> dict[str, Any]:
    document: Any = json.loads(json.dumps(doble.reviewer_documents()[user]))
    return dict(document)


def _entry(user: str, role: str) -> dict[str, Any]:
    entries = [r for r in _original(user)["revisiones"] if r["candidate_id"] == IDS[role]]
    assert len(entries) == 1
    return dict(entries[0])


def _by_id(state: CandidateReviewState) -> dict[str, ReviewedCandidate]:
    return {item.candidate.candidate_id: item for item in state.candidates}


def _item(state: CandidateReviewState, role: str) -> ReviewedCandidate:
    return _by_id(state)[IDS[role]]


def _approval(
    role: str, user: str, at: datetime = WHEN, sha: str | None = None, note: str | None = None
) -> CandidateReview:
    return CandidateReview(
        IDS[role],
        "approved",
        reviewed_by=user,
        reviewed_at=at,
        candidate_sha256=sha or candidate_fingerprint(CANDIDATES[role]),
        review_note=note,
        origin="por_revisora",
    )


def _rejection(role: str, user: str, at: datetime = WHEN, note: str = "Se ve.") -> CandidateReview:
    return CandidateReview(
        IDS[role],
        "rejected",
        reviewed_by=user,
        reviewed_at=at,
        review_note=note,
        origin="por_revisora",
    )


DOUBLE = ReviewerRoster((A, B))


def _reconcile(*reviews: CandidateReview, roster: ReviewerRoster = DOUBLE) -> CandidateReviewState:
    return reconcile(revision.report(), CandidateReviewSet(tuple(reviews), roster))


def _cli_dirs(tmp_path: Path) -> Curated:
    curated = Curated(tmp_path)
    for name in ("candidatos", "comparacion"):
        shutil.copytree(REVISION / name, tmp_path / name)
    return curated


def _run_listing(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[int, str, str]:
    argv = [
        "revision-candidatos",
        "--municipio",
        INE,
        "--curated",
        str(tmp_path / "curated"),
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


def test_fixture_versionada_es_la_que_genera_el_modulo() -> None:
    for relative, text in doble.texts().items():
        assert (doble.DIRECTORY / relative).read_text(encoding="utf-8") == text, relative
    versioned = {
        p.relative_to(doble.DIRECTORY) for p in (doble.DIRECTORY / "curated").rglob("*.json")
    }
    assert versioned == set(doble.texts())


# --- Criterios ------------------------------------------------------------------------


def test_ca1_dos_aprobaciones_vigentes_de_dos_revisoras_aprueban_en_doble(
    tmp_path: Path,
) -> None:
    """CA1. Dado un municipio con ficheros `revisiones/<usuario>.json` de dos revisoras
    distintas que aprueban el mismo candidato con la huella vigente, cuando se concilia,
    entonces el estado efectivo es `approved` y la modalidad, «doble revisión» (`doble`)."""
    state = Curated(tmp_path).state()
    item = _item(state, "aprobado")
    assert (item.status, item.mode) == ("approved", "doble")
    assert [r.reviewed_by for r in item.used] == [A, B]
    assert {r.origin for r in item.used} == {"por_revisora"}
    assert all(r.candidate_sha256 == item.fingerprint for r in item.used)
    assert CANDIDATES["aprobado"] in state.approved()
    # Todo el oráculo de la fixture a la vez (caso no trivial, lecciones 0001-0002).
    for role, expected in doble.EXPECTED.items():
        found = _item(state, role)
        assert (found.status, found.mode) == expected, role


def test_ca2_dos_rechazos_con_nota_rechazan_en_doble(tmp_path: Path) -> None:
    """CA2. Dado un candidato rechazado por las dos revisoras (cada una con nota), cuando se
    concilia, entonces el estado es `rejected` y la modalidad, `doble`."""
    item = _item(Curated(tmp_path).state(), "rechazado")
    assert (item.status, item.mode) == ("rejected", "doble")
    assert [r.status for r in item.used] == ["rejected", "rejected"]
    assert all(r.review_note for r in item.used)


def test_ca3_una_aprueba_y_otra_rechaza_queda_en_disputa_y_no_caduca(tmp_path: Path) -> None:
    """CA3. Dado un candidato aprobado por una revisora y rechazado por otra, cuando se
    concilia, entonces el estado es `en_disputa`, no cuenta como aprobado (`state.approved()`
    no lo incluye), y no figura como caducado aunque la huella del candidato cambie después
    (la aprobación de la disputa con huella antigua sigue dando `en_disputa`, y `is_current()`
    no la cuenta)."""
    curated = Curated(tmp_path)
    state = curated.state()
    item = _item(state, "caducado")
    # En la fixture la aprobación de A es de la huella antigua (`stale_variant`).
    assert item.stale_approvals()
    assert (item.status, item.mode) == ("en_disputa", None)
    assert CANDIDATES["caducado"] not in state.approved()
    assert IDS["caducado"] not in state.stale_ids()
    assert state.disputed_ids() == (IDS["caducado"],)
    # Sin la huérfana el municipio está al día: la disputa no lo hace caducar.
    reviews = curated.reviews()
    without_orphan = CandidateReviewSet(
        tuple(r for r in reviews.reviews if r.candidate_id != revision.orphan_id()),
        reviews.roster,
    )
    assert reconcile(revision.report(), without_orphan).is_current()
    # Con la huella vigente o con una tercera huella, sigue en disputa.
    for changed in (
        revision.stale_variant(CANDIDATES["caducado"]),
        dataclasses.replace(CANDIDATES["caducado"], confidence=0.1),
    ):
        report = dataclasses.replace(
            revision.report(),
            candidates=tuple(
                sorted(
                    [c for c in CANDIDATES.values() if c is not CANDIDATES["caducado"]] + [changed],
                    key=lambda c: c.candidate_id,
                )
            ),
        )
        again = reconcile(report, without_orphan)
        assert _by_id(again)[IDS["caducado"]].status == "en_disputa"
        assert again.is_current()


def test_ca4_desempate_de_la_lista_con_nota_fija_el_estado(tmp_path: Path) -> None:
    """CA4. Dado un candidato `en_disputa` y una tercera revisión, posterior a las dos, de un
    desempatador de la lista del ADR con nota, cuando se concilia, entonces el estado es el de
    esa tercera revisión (`approved` o `rejected`) y la modalidad, `desempate`. Una tercera
    revisión sin nota, o de alguien fuera de la lista, se rechaza con
    `InvalidCandidateReviewError` sin repetir el valor rechazado."""
    curated = Curated(tmp_path)
    item = _item(curated.state(), "sin_revision")
    assert (item.status, item.mode) == ("approved", "desempate")
    assert item.used[-1].reviewed_by == T and len(item.used) == 3

    rejection = _entry(T, "sin_revision")
    rejection.update(review="rechazado")
    del rejection["candidate_sha256"]
    curated.write(T, {"municipio": INE, "revisiones": [rejection]})
    item = _item(curated.state(), "sin_revision")
    assert (item.status, item.mode) == ("rejected", "desempate")

    no_note = _entry(T, "sin_revision")
    del no_note["review_note"]
    curated.write(T, {"municipio": INE, "revisiones": [no_note]})
    with pytest.raises(InvalidCandidateReviewError, match="necesita review_note") as error:
        curated.state()
    assert T not in str(error.value)

    outsider = "-".join([SECRET, "c"])  # usuario válido, fuera de la lista de desempate
    entry = _entry(T, "sin_revision")
    entry["reviewed_by"] = outsider
    curated.file(T).unlink()
    curated.write(outsider, {"municipio": INE, "revisiones": [entry]})
    with pytest.raises(InvalidCandidateReviewError, match="fuera de la lista") as error:
        curated.state()
    assert SECRET not in str(error.value)
    assert str(error.value).startswith(IDS["sin_revision"])


def test_ca5_una_sola_revision_en_transicion_es_revision_simple(tmp_path: Path) -> None:
    """CA5. Dado que solo hay una revisión de un candidato y el municipio está en periodo de
    transición (menos de dos revisoras activas), cuando se concilia, entonces el estado es el
    de esa revisión y la modalidad es «revisión simple» (`simple`)."""
    curated = Curated(tmp_path, roster=False)
    state = curated.state()
    assert state.roster == TRANSITION
    item = _item(state, "propuesto")
    assert (item.status, item.mode) == ("approved", "simple")
    assert CANDIDATES["propuesto"] in state.approved()
    # Una sola revisora activa sigue siendo transición; también un rechazo.
    for roster in (TRANSITION, ReviewerRoster((A,))):
        single = _reconcile(_rejection("propuesto", B), roster=roster)
        assert (_item(single, "propuesto").status, _item(single, "propuesto").mode) == (
            "rejected",
            "simple",
        )
    # Con dos revisiones manda la resolución doble aunque rija la transición.
    assert (_item(state, "aprobado").status, _item(state, "aprobado").mode) == (
        "approved",
        "doble",
    )


def test_ca6_una_sola_revision_con_doble_obligatoria_queda_pendiente(tmp_path: Path) -> None:
    """CA6. Dado que solo hay una revisión de un candidato y ya hay al menos dos revisoras
    activas, cuando se concilia, entonces el candidato queda `proposed` (pendiente de segunda
    revisión: `used` lleva esa revisión y `mode` es `None`), no `approved`; vale igual si esa
    única revisión es un rechazo."""
    state = Curated(tmp_path).state()
    assert state.roster.double_required()
    item = _item(state, "propuesto")
    assert (item.status, item.mode) == ("proposed", None)
    assert [r.reviewed_by for r in item.used] == [A]
    assert CANDIDATES["propuesto"] not in state.approved()
    rejected = _item(_reconcile(_rejection("propuesto", A)), "propuesto")
    assert (rejected.status, rejected.mode, len(rejected.used)) == ("proposed", None, 1)


def test_ca7_revision_json_sin_revisiones_vale_como_revision_simple() -> None:
    """CA7. Dado un `revision.json` existente válido según el ADR 0047 y sin directorio
    `revisiones/`, cuando se lee, entonces vale como una revisión de «revisión simple» con el
    mismo resultado que hoy (compatibilidad): con la fixture `tests/fixtures/candidatos_revision/`
    los estados son exactamente los de #168 (aprobado → `approved`/`simple`, rechazado →
    `rejected`/`simple`, propuesto y sin revisión → `proposed`, caducado → `stale`, una
    huérfana)."""
    assert not (REVISION / "curated" / INE / "revisiones").exists()
    reviews = CuratedCandidateReviewFiles(REVISION / "curated").reviews(INE)
    assert reviews.roster == TRANSITION
    assert {r.origin for r in reviews.reviews} == {"heredada"}
    state = reconcile(revision.report(), reviews)
    found = {role: (_item(state, role).status, _item(state, role).mode) for role in IDS}
    assert found == {
        "aprobado": ("approved", "simple"),
        "rechazado": ("rejected", "simple"),
        "propuesto": ("proposed", None),
        "sin_revision": ("proposed", None),
        "caducado": ("stale", None),
    }
    assert [o.candidate_id for o in state.orphans] == [revision.orphan_id()]
    # El mismo resultado que con la secuencia suelta de #168.
    legacy = reconcile(revision.report(), reviews.reviews)
    assert [(c.status, c.used) for c in legacy.candidates] == [
        (c.status, c.used) for c in state.candidates
    ]


def _assert_file_error(curated: Curated, field: str, candidate_id: str, *hidden: str) -> None:
    with pytest.raises(CandidateReviewFileError) as error:
        curated.reviews()
    assert field in error.value.detail and candidate_id in error.value.detail
    for value in hidden:
        assert value not in error.value.detail


def test_ca8_la_misma_revisora_dos_veces_o_un_nombre_que_no_coincide_rechaza_la_lectura(
    tmp_path: Path,
) -> None:
    """CA8. Dados dos ficheros de la misma revisora para el mismo candidato (nombres que solo
    difieren en mayúsculas, o una entrada suya en `revision.json` y otra en
    `revisiones/<usuario>.json`), o un fichero cuyo nombre no coincide con su `reviewed_by`, o
    la misma persona como primera y segunda revisora, cuando se lee, entonces falla con
    `CandidateReviewFileError` nombrando campo y `candidate_id`, nunca el valor."""
    # Nombres que solo difieren en mayúsculas.
    curated = Curated(tmp_path / "mayusculas")
    upper = "Revisora-Sintetica-A"
    entry = _entry(B, "aprobado")
    entry["reviewed_by"] = upper
    curated.write(upper, {"municipio": INE, "revisiones": [entry]})
    _assert_file_error(curated, "reviewed_by", IDS["aprobado"], upper, A)

    # Una entrada en revision.json y otra en revisiones/ de la misma persona.
    curated = Curated(tmp_path / "heredada")
    curated.write_inherited({"municipio": INE, "revisiones": [_entry(A, "aprobado")]})
    _assert_file_error(curated, "reviewed_by", IDS["aprobado"], A)

    # El nombre del fichero no coincide con su reviewed_by.
    curated = Curated(tmp_path / "nombre")
    document = _original(B)
    document["revisiones"][0]["reviewed_by"] = SECRET
    curated.write(B, document)
    _assert_file_error(curated, "reviewed_by", IDS["aprobado"], SECRET)

    # La misma persona como primera y segunda revisora (comprobación de defensa en reconcile).
    with pytest.raises(InvalidCandidateReviewError) as error:
        _reconcile(_approval("aprobado", A), _approval("aprobado", "REVISORA-sintetica-a"))
    assert str(error.value) == f"{IDS['aprobado']}: reviewed_by repetido para el mismo candidato"


def test_ca9_aprobacion_con_huella_antigua_sin_rechazo_caduca() -> None:
    """CA9. Dada una aprobación cuyo `candidate_sha256` ya no es la huella actual y ningún
    rechazo de otra revisora del mismo candidato, cuando se concilia, entonces esa revisión
    cuenta como caducada (`stale`) y el candidato no queda aprobado por ella, ni en revisión
    simple ni en doble ni en desempate; un rechazo no caduca. (Con un rechazo de otra revisora
    manda CA3: `en_disputa`.)"""
    old = candidate_fingerprint(revision.stale_variant(CANDIDATES["aprobado"]))
    later = WHEN + timedelta(hours=2)
    cases = {
        "simple": _reconcile(_approval("aprobado", A, sha=old), roster=TRANSITION),
        "una con doble obligatoria": _reconcile(_approval("aprobado", A, sha=old)),
        "doble": _reconcile(_approval("aprobado", A), _approval("aprobado", B, sha=old)),
        "desempate": _reconcile(
            _approval("aprobado", A),
            _rejection("aprobado", B),
            _approval("aprobado", T, at=later, sha=old, note="Desempate."),
        ),
    }
    for name, state in cases.items():
        item = _item(state, "aprobado")
        assert (item.status, item.mode) == ("stale", None), name
        assert item.stale_approvals(), name
        assert CANDIDATES["aprobado"] not in state.approved(), name
        assert state.stale_ids() == (IDS["aprobado"],), name
    rejection = dataclasses.replace(_rejection("aprobado", A), candidate_sha256=old)
    for roster in (TRANSITION, DOUBLE):
        state = _reconcile(rejection, _rejection("aprobado", B), roster=roster)
        assert _item(state, "aprobado").status == "rejected" and state.is_current()
    simple = _reconcile(rejection, roster=TRANSITION)
    assert _item(simple, "aprobado").status == "rejected" and simple.is_current()
    dispute = _reconcile(_approval("aprobado", A, sha=old), _rejection("aprobado", B))
    assert _item(dispute, "aprobado").status == "en_disputa"


def test_ca10_revision_de_un_candidato_que_ya_no_existe_es_huerfana(tmp_path: Path) -> None:
    """CA10. Dada una revisión de un `candidate_id` que ya no existe, cuando se concilia,
    entonces queda huérfana, como hoy (una por revisora si hay varias)."""
    curated = Curated(tmp_path)
    state = curated.state()
    assert [(o.candidate_id, o.reviewed_by) for o in state.orphans] == [(revision.orphan_id(), A)]
    document = _original(B)
    orphan = dict(_original(A)["revisiones"][-1])
    assert orphan["candidate_id"] == revision.orphan_id()
    orphan.update(review="rechazado", reviewed_by=B, review_note="Se ve.")
    del orphan["candidate_sha256"]
    document["revisiones"].append(orphan)
    curated.write(B, document)
    state = curated.state()
    assert [(o.candidate_id, o.reviewed_by) for o in state.orphans] == [
        (revision.orphan_id(), A),
        (revision.orphan_id(), B),
    ]
    assert not state.is_current()


@pytest.mark.parametrize(
    ("name", "document"),
    [
        ("clave desconocida", {**doble.roster_document(), SECRET: 1}),
        ("falta vigente_desde", {"revisoras": [A, B]}),
        ("revisoras no es lista", {"revisoras": SECRET, "vigente_desde": "2026-12-01"}),
        ("usuario no válido", {"revisoras": [A, "-" + SECRET], "vigente_desde": "2026-12-01"}),
        ("usuario no texto", {"revisoras": [A, 7], "vigente_desde": "2026-12-01"}),
        (
            "repetido sin distinguir mayúsculas",
            {"revisoras": [SECRET, SECRET.upper()], "vigente_desde": "2026-12-01"},
        ),
        ("fecha no ISO", {"revisoras": [A, B], "vigente_desde": SECRET}),
        ("fecha con hora", {"revisoras": [A, B], "vigente_desde": "2026-12-01T00:00"}),
        ("fecha imposible", {"revisoras": [A, B], "vigente_desde": "2026-13-01"}),
        ("documento no objeto", [A, B]),
    ],
)
def test_ca11_fichero_de_revisoras_ausente_es_transicion_e_invalido_falla(
    tmp_path: Path, name: str, document: object
) -> None:
    """CA11. Dado el fichero de revisoras activas ausente o inválido, cuando se lee, entonces se
    trata como transición (revisión simple) si está ausente y falla con
    `CandidateReviewFileError` si es inválido (clave desconocida, usuario no válido, usuario
    repetido sin distinguir mayúsculas, `vigente_desde` que no es una fecha ISO), sin repetir el
    valor."""
    assert Curated(tmp_path / "ausente", roster=False).reviews().roster == TRANSITION
    present = Curated(tmp_path / "valido").reviews().roster
    assert present.reviewers == (A, B) and present.double_required()
    assert present.effective_from is not None
    assert present.effective_from.isoformat() == doble.EFFECTIVE_FROM

    curated = Curated(tmp_path / "invalido")
    curated.roster.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(CandidateReviewFileError) as error:
        curated.reviews()
    assert "revisoras.json" in str(error.value), name
    assert SECRET not in str(error.value) and SECRET.upper() not in str(error.value), name


def test_ca12_el_estado_expone_revisiones_usadas_y_modalidad(tmp_path: Path) -> None:
    """CA12. El estado efectivo expone, por candidato, todas sus revisiones (`reviews`), las
    usadas para resolverlo (`used`) y la modalidad (`mode`), para que #242 y #244 los consuman
    sin recalcular."""
    curated = Curated(tmp_path)
    curated.write_inherited(
        {
            "municipio": INE,
            "revisiones": [
                {"candidate_id": IDS["aprobado"], "review": "propuesto", "review_note": "Mirar."}
            ],
        }
    )
    state = curated.state()
    item = _item(state, "aprobado")
    assert [r.status for r in item.reviews] == ["proposed", "approved", "approved"]
    assert [r.reviewed_by for r in item.used] == [A, B]  # la propuesta no decide
    assert item.mode == "doble"
    tiebreak = _item(state, "sin_revision")
    assert [r.reviewed_by for r in tiebreak.used] == [A, B, T]
    assert tiebreak.mode == "desempate"
    untouched = _item(Curated(tmp_path / "otra").state(), "propuesto")
    assert (len(untouched.reviews), len(untouched.used), untouched.mode) == (1, 1, None)
    assert {f.name for f in dataclasses.fields(ReviewedCandidate)} >= {"reviews", "used", "mode"}


def test_ca13_tercera_revision_sin_disputa_anterior_o_cuarta_revision_fallan() -> None:
    """CA13. Dado un candidato con tres revisiones cuyas dos primeras no están en disputa (las
    dos aprueban o las dos rechazan), o cuya tercera no es estrictamente posterior a las otras
    dos, o con cuatro o más revisiones, cuando se concilia, entonces falla con
    `InvalidCandidateReviewError` que empieza por el `candidate_id` y no repite valores."""
    later = WHEN + timedelta(hours=2)
    cases: dict[str, tuple[tuple[CandidateReview, ...], str]] = {
        "dos aprueban": (
            (
                _approval("aprobado", A),
                _approval("aprobado", B),
                _approval("aprobado", T, at=later, note="Desempate."),
            ),
            "tercera revisión sin disputa previa",
        ),
        "dos rechazan": (
            (
                _rejection("aprobado", A),
                _rejection("aprobado", B),
                _approval("aprobado", T, at=later, note="Desempate."),
            ),
            "tercera revisión sin disputa previa",
        ),
        # A la misma hora se ordena por usuario: las dos en disputa van antes que `murcialito`.
        "tercera a la vez": (
            (
                _approval("aprobado", "ana-sintetica"),
                _rejection("aprobado", "luis-sintetico"),
                _approval("aprobado", T, at=WHEN, note="Desempate."),
            ),
            "la revisión de desempate debe ser posterior a las dos en disputa",
        ),
        "cuatro": (
            (
                _approval("aprobado", A),
                _rejection("aprobado", B),
                _approval("aprobado", T, at=later, note="Desempate."),
                _approval("aprobado", "otra-revisora", at=later, note="Otra."),
            ),
            "más de tres revisiones",
        ),
    }
    for name, (reviews, reason) in cases.items():
        with pytest.raises(InvalidCandidateReviewError) as error:
            _reconcile(*reviews)
        assert str(error.value) == f"{IDS['aprobado']}: {reason}", name
        for user in (A, B, T, "otra-revisora"):
            assert user not in str(error.value), name


def test_ca14_entrada_propuesta_nombre_no_valido_o_fichero_ajeno_en_revisiones(
    tmp_path: Path,
) -> None:
    """CA14. Dado un fichero `revisiones/<usuario>.json` con una entrada `propuesto`, o con un
    nombre que no cumple el patrón de usuario de GitHub, o un fichero que no es `.json` dentro
    de `revisiones/`, cuando se lee, entonces falla con `CandidateReviewFileError`; con un
    nombre no válido, el mensaje lleva la ruta del directorio, no la del fichero."""
    curated = Curated(tmp_path / "propuesto")
    document = _original(A)
    document["revisiones"][0] = {"candidate_id": IDS["aprobado"], "review": "propuesto"}
    curated.write(A, document)
    with pytest.raises(CandidateReviewFileError, match="no puede ser propuesto") as error:
        curated.reviews()
    assert error.value.path == str(curated.file(A))

    for name in (f"{SECRET}_x.json", "-empieza.json", "con espacio.json", f"{'a' * 40}.json"):
        curated = Curated(tmp_path / f"nombre{len(name)}{name[0]}")
        curated.write(A, _original(A), name=name)
        curated.file(A).unlink()
        with pytest.raises(CandidateReviewFileError) as error:
            curated.reviews()
        assert error.value.path == str(curated.directory), name
        assert name not in str(error.value) and SECRET not in str(error.value), name

    for extra in ("notas.txt", "revisora-sintetica-c"):
        curated = Curated(tmp_path / f"ajeno-{extra}")
        (curated.directory / extra).write_text("{}", encoding="utf-8")
        with pytest.raises(CandidateReviewFileError, match="no se llama") as error:
            curated.reviews()
        assert error.value.path == str(curated.directory)
    curated = Curated(tmp_path / "subdirectorio")
    (curated.directory / "otra.json").mkdir()
    with pytest.raises(CandidateReviewFileError, match="no se llama"):
        curated.reviews()


def _adr() -> Path:
    found = [
        path
        for path in sorted((ROOT / "docs" / "adr").glob("*.md"))
        if re.search(r"^Historias: #237\b", path.read_text(encoding="utf-8"), re.MULTILINE)
    ]
    assert len(found) == 1
    return found[0]


def test_ca15_la_lista_de_desempatadores_del_adr_es_la_del_dominio() -> None:
    """CA15. La lista de desempatadores del ADR nuevo y la constante `CANDIDATE_TIEBREAKERS`
    del dominio son el mismo conjunto (un test lee el ADR)."""
    text = _adr().read_text(encoding="utf-8")
    numbers = [p.name[:4] for p in (ROOT / "docs" / "adr").glob("*.md")]
    assert len(numbers) == len(set(numbers)), "números de ADR repetidos"
    start = text.index("lista de desempatadores:")
    block = text[start:].split("\n\n")[0]
    listed = set(re.findall(r"^\s*- `([A-Za-z0-9-]+)`\s*$", block, re.MULTILINE))
    assert listed
    assert listed == set(CANDIDATE_TIEBREAKERS)
    assert "Enmienda: ADR 0047" in text


def _sentinel_mutations() -> list[tuple[str, Callable[[Curated], None]]]:
    """Cada campo de cada fichero con el centinela (inválido en ese campo) o una referencia."""
    mutations: list[tuple[str, Callable[[Curated], None]]] = []

    def roster(key: str, value: object) -> Callable[[Curated], None]:
        def apply(curated: Curated) -> None:
            document: dict[str, Any] = dict(doble.roster_document())
            document[key] = value
            curated.roster.write_text(json.dumps(document), encoding="utf-8")

        return apply

    def reviewer_top(user: str, key: str, value: object) -> Callable[[Curated], None]:
        def apply(curated: Curated) -> None:
            document = _original(user)
            document[key] = value
            curated.write(user, document)

        return apply

    def reviewer_entry(user: str, key: str, value: object) -> Callable[[Curated], None]:
        def apply(curated: Curated) -> None:
            document = _original(user)
            document["revisiones"][0][key] = value
            curated.write(user, document)

        return apply

    def inherited(key: str, value: object) -> Callable[[Curated], None]:
        def apply(curated: Curated) -> None:
            document: Any = revision.revision_document()
            document["revisiones"][0][key] = value
            curated.write_inherited(document)

        return apply

    def rename(curated: Curated) -> None:
        curated.write(A, _original(A), name=f"{SECRET}!.json")
        curated.file(A).unlink()

    entry_keys = ("candidate_id", "review", "reviewed_by", "reviewed_at", "candidate_sha256")
    for value_name, value in (("centinela", SECRET), ("referencia", REFERENCE)):
        mutations += [
            (f"revisoras.revisoras {value_name}", roster("revisoras", [A, "-" + value])),
            (f"revisoras.vigente_desde {value_name}", roster("vigente_desde", value)),
            (f"revisoras clave {value_name}", roster(value, 1)),
            (f"revisiones.municipio {value_name}", reviewer_top(A, "municipio", value)),
            (f"revisiones clave {value_name}", reviewer_top(A, value, 1)),
            (f"revisiones.review_note {value_name}", reviewer_entry(A, "review_note", value * 40)),
            (f"revisiones entrada clave {value_name}", reviewer_entry(A, value, 1)),
            (f"revision.json.reviewed_by {value_name}", inherited("reviewed_by", "-" + value)),
        ]
        mutations += [
            (f"revisiones.{key} {value_name}", reviewer_entry(B, key, value)) for key in entry_keys
        ]
    mutations.append(("nombre de fichero", rename))
    return mutations


@pytest.mark.parametrize(
    ("name", "mutate"), _sentinel_mutations(), ids=[m[0] for m in _sentinel_mutations()]
)
def test_ca16_el_centinela_no_sale_por_ninguna_salida(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    mutate: Callable[[Curated], None],
) -> None:
    """CA16. Dado cualquier fichero de revisión o de revisoras mutado con un valor centinela
    (`valor-secreto-rechazado`) o una referencia catastral en cada campo, cuando
    `revision-candidatos` falla, entonces el centinela no aparece ni en stdout ni en stderr
    (lección de #168)."""
    curated = _cli_dirs(tmp_path)
    code, out, err = _run_listing(capsys, tmp_path)
    assert code == 1  # la huérfana de la fixture
    assert "municipio 28043: 5 candidatos" in out and IDS["caducado"] + " en_disputa" in out

    mutate(curated)
    code, out, err = _run_listing(capsys, tmp_path)
    assert code == 1, name
    assert f"municipio {INE}: fallo:" in err, name
    assert SECRET not in out + err, name
    assert REFERENCE not in out + err, name
    assert not CADASTRAL_REFERENCE_RE.search(out + err), name


def test_ca17_el_revision_json_real_sin_revisoras_sigue_en_transicion(tmp_path: Path) -> None:
    """CA17. Dado el `curated/candidatos/28043/revision.json` real del repo y sin
    `curated/candidatos/revisoras.json`, cuando lo lee el adapter, entonces no falla, todas las
    revisiones son de origen `heredada` y la política es de transición (la publicación real no
    cambia)."""
    real = ROOT / "curated" / "candidatos" / "28043" / "revision.json"
    if not real.is_file():
        pytest.skip("sin revision.json heredado: las 40 aprobaciones de prueba se retiraron")
    (tmp_path / "28043").mkdir()
    shutil.copyfile(real, tmp_path / "28043" / "revision.json")
    reviews = CuratedCandidateReviewFiles(tmp_path).reviews("28043")
    assert reviews.reviews
    assert {r.origin for r in reviews.reviews} == {"heredada"}
    assert reviews.roster == TRANSITION and not reviews.roster.double_required()
    # El repo real tampoco declara aún la doble revisión (lo hará el fundador en su PR).
    if not (ROOT / "curated" / "candidatos" / "revisoras.json").exists():
        on_repo = CuratedCandidateReviewFiles(ROOT / "curated" / "candidatos").reviews("28043")
        assert on_repo == reviews


def _publicar(tmp_path: Path, curated: Path) -> int:
    salida = tmp_path / "site"
    argv = [
        "publicar-candidatos",
        "--municipio",
        INE,
        "--medicion",
        str(PUBLICAR / "medicion.json"),
        "--entrada",
        str(PUBLICAR / "candidatos"),
        "--curated",
        str(curated),
        "--comparacion",
        str(PUBLICAR / "comparacion"),
        "--salida",
        str(salida),
        "--capas",
        str(PUBLICAR / "capas"),
        "--curated-historico",
        str(tmp_path / "sin_curated_historico"),
        "--cache-historico",
        str(tmp_path / "sin_cache_historico"),
    ]
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _published_ids(tmp_path: Path) -> list[str]:
    path = tmp_path / "site" / "candidatos" / f"{INE}.geojson"
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return [str(feature["id"]) for feature in document["features"]]


def test_ca18_con_doble_obligatoria_una_sola_aprobacion_no_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA18. Dado el régimen de doble revisión (dos revisoras activas) y un candidato con una
    sola aprobación vigente, cuando `PublishCandidatesUseCase` concilia con el adapter de
    ficheros (sin cambiar `publish_candidates.py`), entonces ese candidato no está entre los
    aprobados de `state.approved()`."""
    source = PUBLICAR / "curated"
    # Transición: las tres aprobaciones simples de la fixture de #170 se publican.
    transition = tmp_path / "transicion"
    shutil.copytree(source, transition / "curated")
    assert _publicar(transition, transition / "curated") == 0
    assert len(_published_ids(transition)) == 3

    # Doble obligatoria: sin ninguna segunda aprobación, ningún aprobado; no se escribe nada.
    double = tmp_path / "doble"
    shutil.copytree(source, double / "curated")
    (double / "curated" / "revisoras.json").write_text(
        json.dumps(doble.roster_document()), encoding="utf-8"
    )
    capsys.readouterr()
    assert _publicar(double, double / "curated") == 1
    assert "ningún candidato aprobado" in capsys.readouterr().err
    assert not (double / "site" / "candidatos").exists()

    # Con la segunda aprobación de uno solo, solo ese se publica.
    inherited: dict[str, Any] = json.loads(
        (source / INE / "revision.json").read_text(encoding="utf-8")
    )
    first = dict(inherited["revisiones"][0])
    assert first["review"] == "aprobado"
    first.update(reviewed_by=B, reviewed_at="2026-11-28T11:00:00+01:00")
    (double / "curated" / INE / "revisiones").mkdir()
    (double / "curated" / INE / "revisiones" / f"{B}.json").write_text(
        json.dumps({"municipio": INE, "revisiones": [first]}), encoding="utf-8"
    )
    assert _publicar(double, double / "curated") == 0
    published = _published_ids(double)
    assert len(published) == 1 and published[0] in _published_ids(transition)

    # El caso de uso, con el adapter de ficheros, deja fuera de approved() a los de una sola.
    reviews = CuratedCandidateReviewFiles(double / "curated").reviews(INE)
    from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader

    report = GeoJsonCutCandidateReader(PUBLICAR / "candidatos").get_report(INE)
    assert report is not None
    state = reconcile(report, reviews)
    assert [c.candidate_id for c in state.approved()] == [first["candidate_id"]]
    single = {r["candidate_id"] for r in inherited["revisiones"] if r["review"] == "aprobado"}
    for candidate_id in single - {first["candidate_id"]}:
        assert _by_id(state)[candidate_id].status in {"proposed", "stale"}
