"""Lector estricto de `curated/candidatos/<ine>/revision.json` (historia #168). Sintético."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import (
    CuratedCandidateReviewFiles,
    parse_reviewer_reviews,
    parse_roster,
)
from parcel_intel.domain.candidate_review import TRANSITION, CandidateReviewSet
from parcel_intel.ports.errors import CandidateReviewFileError
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "candidatos_revision" / "curated"
CID = "0123456789abcdef"


def _write(root: Path, document: object, code: str = INE) -> CuratedCandidateReviewFiles:
    directory = root / code
    directory.mkdir(parents=True, exist_ok=True)
    text = document if isinstance(document, str) else json.dumps(document, ensure_ascii=False)
    (directory / "revision.json").write_text(text, encoding="utf-8")
    return CuratedCandidateReviewFiles(root)


def _doc(*revisions: object) -> dict[str, Any]:
    return {"municipio": INE, "revisiones": list(revisions)}


def test_lee_la_fixture() -> None:
    found = CuratedCandidateReviewFiles(FIXTURE_ROOT).reviews(INE)
    assert found.roster == TRANSITION
    reviews = found.reviews
    assert {r.origin for r in reviews} == {"heredada"}
    assert [r.status for r in reviews] == [
        "approved",
        "rejected",
        "proposed",
        "approved",
        "approved",
    ]
    assert reviews[0].reviewed_by == generar.REVIEWER
    assert reviews[0].reviewed_at is not None and reviews[0].reviewed_at.utcoffset() is not None
    assert reviews[2].review_note == "Pendiente de imágenes."


def test_sin_fichero_o_sin_directorio_devuelve_vacio(tmp_path: Path) -> None:
    files = CuratedCandidateReviewFiles(tmp_path / "no-existe")
    assert files.reviews(INE) == CandidateReviewSet()
    (tmp_path / INE).mkdir()
    assert CuratedCandidateReviewFiles(tmp_path).reviews(INE) == CandidateReviewSet()


def test_lista_vacia_y_null_como_ausente(tmp_path: Path) -> None:
    assert _write(tmp_path, _doc()).reviews(INE).reviews == ()
    reviews = (
        _write(tmp_path, _doc({"candidate_id": CID, "review": "propuesto", "reviewed_by": None}))
        .reviews(INE)
        .reviews
    )
    assert reviews[0].status == "proposed" and reviews[0].reviewed_by is None


def test_codigo_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        CuratedCandidateReviewFiles(tmp_path).reviews("2804")


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ("￾{", "no es JSON válido"),
        ("[]", "objeto JSON"),
        ({"municipio": INE}, "faltan revisiones"),
        ({"municipio": INE, "revisiones": [], "otra": 1, "mas": 2}, "2 claves desconocidas"),
        ({"municipio": "28013", "revisiones": []}, "municipio no coincide"),
        ({"municipio": INE, "revisiones": {}}, "revisiones debe ser una lista"),
        (_doc("texto"), "revisión 1 debe ser un objeto"),
        (_doc({"review": "propuesto"}), "revisión 1: faltan candidate_id"),
        (_doc({"candidate_id": 7, "review": "propuesto"}), "revisión 1: candidate_id no cumple"),
        (_doc({"candidate_id": CID}), f"{CID}: faltan review"),
        (_doc({"candidate_id": CID, "review": "propuesto", "x": 1}), f"{CID}: 1 claves"),
        (_doc({"candidate_id": CID, "review": "hecho"}), f"{CID}: review no reconocido"),
        (_doc({"candidate_id": CID, "review": 1}), f"{CID}: review no reconocido"),
        (
            _doc({"candidate_id": CID, "review": "propuesto", "review_note": 3}),
            f"{CID}: review_note debe ser texto",
        ),
        (
            _doc({"candidate_id": CID, "review": "aprobado", "reviewed_at": "hoy"}),
            f"{CID}: reviewed_at no es un instante ISO 8601",
        ),
        (
            _doc({"candidate_id": CID, "review": "aprobado"}),
            f"{CID}: una revisión aprobado necesita reviewed_by",
        ),
        (
            _doc(
                {"candidate_id": CID, "review": "propuesto"},
                {"candidate_id": CID, "review": "propuesto"},
            ),
            f"{CID}: candidate_id repetido",
        ),
        (
            _doc({"candidate_id": CID, "review": "propuesto", "review_note": "99999A00109102"}),
            "contiene una referencia catastral o un localizador de parcela",
        ),
        (
            _doc({"candidate_id": CID, "review": "propuesto", "review_note": "?refcat=1"}),
            "contiene una referencia catastral o un localizador de parcela",
        ),
    ],
)
def test_formato_cerrado(tmp_path: Path, document: object, expected: str) -> None:
    files = _write(tmp_path, document)
    with pytest.raises(CandidateReviewFileError) as error:
        files.reviews(INE)
    assert expected in str(error.value)
    assert "revision.json" in str(error.value)


def test_no_utf8(tmp_path: Path) -> None:
    directory = tmp_path / INE
    directory.mkdir()
    (directory / "revision.json").write_bytes(b"\xff\xfe")
    with pytest.raises(CandidateReviewFileError, match="no es UTF-8"):
        CuratedCandidateReviewFiles(tmp_path).reviews(INE)


def test_los_mensajes_no_repiten_valores(tmp_path: Path) -> None:
    secret = "valor-secreto"
    for document in (
        {"municipio": INE, "revisiones": [], secret: 1},
        _doc({"candidate_id": secret, "review": "propuesto"}),
        _doc({"candidate_id": CID, "review": secret}),
        _doc({"candidate_id": CID, "review": "propuesto", secret: 1}),
        _doc({"candidate_id": CID, "review": "aprobado", "reviewed_by": secret + "!"}),
        _doc({"candidate_id": CID, "review": "aprobado", "reviewed_at": secret}),
        _doc({"candidate_id": CID, "review": "propuesto", "review_note": secret + " ilegal"}),
        {"municipio": secret, "revisiones": []},
    ):
        files = _write(tmp_path, document)
        with pytest.raises(CandidateReviewFileError) as error:
            files.reviews(INE)
        assert secret not in str(error.value)


# -- Doble revisión (historia #237) ------------------------------------------------------

SHA = "a" * 64
AT = "2026-11-28T10:00:00+01:00"


def _entry(**changes: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "candidate_id": CID,
        "review": "aprobado",
        "reviewed_by": "revisora-a",
        "reviewed_at": AT,
        "candidate_sha256": SHA,
    }
    entry.update(changes)
    return entry


def test_parse_reviewer_reviews_valida_y_marca_el_origen() -> None:
    text = json.dumps(
        _doc(_entry(), _entry(candidate_id="f" * 16, review="rechazado", review_note="n"))
    )
    reviews = parse_reviewer_reviews(text, INE, "revisora-a")
    assert [r.origin for r in reviews] == ["por_revisora", "por_revisora"]
    assert [r.status for r in reviews] == ["approved", "rejected"]
    assert parse_reviewer_reviews(json.dumps(_doc()), INE, "revisora-a") == ()


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        (
            _entry(review="propuesto", reviewed_by=None, reviewed_at=None, candidate_sha256=None),
            "no puede ser propuesto",
        ),
        (_entry(reviewed_by="Revisora-A"), "reviewed_by no coincide con el nombre del fichero"),
        ({k: v for k, v in _entry().items() if k != "reviewed_by"}, "necesita reviewed_by"),
    ],
)
def test_parse_reviewer_reviews_rechaza(entry: dict[str, object], expected: str) -> None:
    with pytest.raises(Exception, match=expected) as error:
        parse_reviewer_reviews(json.dumps(_doc(entry)), INE, "revisora-a")
    assert "Revisora-A" not in str(error.value)


def test_parse_reviewer_reviews_rechaza_candidato_repetido() -> None:
    with pytest.raises(Exception, match=f"{CID}: candidate_id repetido"):
        parse_reviewer_reviews(json.dumps(_doc(_entry(), _entry())), INE, "revisora-a")


def test_parse_roster() -> None:
    roster = parse_roster(json.dumps({"revisoras": ["a", "b"], "vigente_desde": "2026-12-01"}))
    assert roster.reviewers == ("a", "b") and roster.double_required()
    assert roster.effective_from is not None and roster.effective_from.isoformat() == "2026-12-01"
    empty = parse_roster(json.dumps({"revisoras": [], "vigente_desde": "2026-12-01"}))
    assert not empty.double_required()
    for bad in ("20261201", "2026-12-1", "2026-12-01 ", 20261201, None):
        with pytest.raises(Exception, match="vigente_desde"):
            parse_roster(json.dumps({"revisoras": ["a"], "vigente_desde": bad}))


def test_lector_combina_heredadas_por_revisora_y_politica(tmp_path: Path) -> None:
    files = _write(tmp_path, _doc({"candidate_id": CID, "review": "propuesto"}))
    directory = tmp_path / INE / "revisiones"
    directory.mkdir()
    for user in ("revisora-b", "revisora-a"):
        (directory / f"{user}.json").write_text(
            json.dumps(_doc(_entry(reviewed_by=user))), encoding="utf-8"
        )
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": ["revisora-a", "revisora-b"], "vigente_desde": "2026-12-01"}),
        encoding="utf-8",
    )
    found = files.reviews(INE)
    # Primero las heredadas y después los ficheros por orden de nombre.
    assert [(r.origin, r.reviewed_by) for r in found.reviews] == [
        ("heredada", None),
        ("por_revisora", "revisora-a"),
        ("por_revisora", "revisora-b"),
    ]
    assert found.roster.double_required()


def _distingue_mayusculas(directory: Path) -> bool:
    """¿El sistema de ficheros de `directory` distingue `a` de `A`? En macOS (APFS por defecto)
    no: `Revisora-A.json` sobrescribe `revisora-a.json` y nunca hay dos ficheros."""
    (directory / "sonda-mayusculas").write_text("", encoding="utf-8")
    return not (directory / "SONDA-MAYUSCULAS").exists()


def test_dos_ficheros_de_la_misma_revisora_sin_candidato_comun(tmp_path: Path) -> None:
    files = CuratedCandidateReviewFiles(tmp_path)
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    if not _distingue_mayusculas(tmp_path):
        # El caso solo existe en un disco que distingue mayúsculas (Linux, el CI). En uno que no
        # las distingue, git solo saca uno de los dos ficheros y el lector no puede ver el choque.
        pytest.skip("el sistema de ficheros no distingue mayúsculas: no puede haber dos ficheros")
    (directory / "revisora-a.json").write_text(json.dumps(_doc(_entry())), encoding="utf-8")
    other = _entry(candidate_id="f" * 16, reviewed_by="Revisora-A")
    (directory / "Revisora-A.json").write_text(json.dumps(_doc(other)), encoding="utf-8")
    with pytest.raises(
        CandidateReviewFileError, match="dos ficheros de la misma revisora"
    ) as error:
        files.reviews(INE)
    assert error.value.path == str(directory)


def test_ficheros_por_revisora_no_utf8_y_referencia(tmp_path: Path) -> None:
    directory = tmp_path / INE / "revisiones"
    directory.mkdir(parents=True)
    path = directory / "revisora-a.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(CandidateReviewFileError, match="no es UTF-8"):
        CuratedCandidateReviewFiles(tmp_path).reviews(INE)
    path.write_text(json.dumps(_doc(_entry(review_note="99999A00109102"))), encoding="utf-8")
    with pytest.raises(CandidateReviewFileError, match="referencia catastral") as error:
        CuratedCandidateReviewFiles(tmp_path).reviews(INE)
    assert error.value.path == str(path)
    (tmp_path / "revisoras.json").write_bytes(b"\xff")
    with pytest.raises(CandidateReviewFileError, match="no es UTF-8") as error:
        CuratedCandidateReviewFiles(tmp_path).reviews(INE)
    assert error.value.path.endswith("revisoras.json")


# --- Historia #839 (ADR 0156): `calificativos` solo en `revisiones/<usuario>.json` -----------

_REJECTED = {"review": "rechazado", "review_note": "n"}


def test_calificativos_en_revisiones_por_revisora() -> None:
    entry = _entry(**_REJECTED, calificativos=["desplazado_transitable"])
    (review,) = parse_reviewer_reviews(json.dumps(_doc(entry)), INE, "revisora-a")
    assert review.qualifiers == ("desplazado_transitable",)
    (plain,) = parse_reviewer_reviews(json.dumps(_doc(_entry())), INE, "revisora-a")
    assert plain.qualifiers == ()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"calificativos": ["desplazado_transitable"]}, "calificativos solo con una revisión rech"),
        ({**_REJECTED, "calificativos": ["CENTINELA839"]}, "calificativo fuera de la lista"),
        ({**_REJECTED, "calificativos": ["desplazado_transitable"] * 2}, "calificativo repetido"),
        (
            {**_REJECTED, "calificativos": ["desdibujado_sin_ocupacion", "desplazado_transitable"]},
            "calificativos fuera de orden",
        ),
        ({**_REJECTED, "calificativos": []}, "calificativos debe ser una lista de textos no vacía"),
        ({**_REJECTED, "calificativos": "CENTINELA839"}, "calificativos debe ser una lista"),
    ],
)
def test_calificativos_no_validos_en_revisiones(changes: dict[str, object], expected: str) -> None:
    with pytest.raises(Exception, match=expected) as error:
        parse_reviewer_reviews(json.dumps(_doc(_entry(**changes))), INE, "revisora-a")
    assert "CENTINELA839" not in str(error.value)


def test_calificativos_en_revision_json_es_clave_desconocida(tmp_path: Path) -> None:
    entry = _entry(**_REJECTED, calificativos=["desplazado_transitable"])
    files = _write(tmp_path, _doc(entry))
    with pytest.raises(CandidateReviewFileError, match="1 claves desconocidas"):
        files.reviews(INE)
