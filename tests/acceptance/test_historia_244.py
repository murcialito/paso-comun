"""Historia #244: `publicar-candidatos` exige doble revisión (con transición «revisión simple»).

Todo sintético y sin red. Las revisiones se construyen en memoria sobre los candidatos de
`tests/fixtures/candidatos_revision/` y el manifiesto de `tests/fixtures/candidatos_publicar/`;
la capa se escribe con el sink real en `tmp_path`. Los criterios del visor (CA8, CA9) se
prueban en Node (`tests/site/visor.test.mjs`, casos `H244 CA<n>:`).
"""

import dataclasses
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.candidate_sink import GeoJsonPublishedCandidateSink
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain.candidate_review import (
    TRANSITION,
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
    StaleCandidateApprovalError,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.published_candidate import (
    REVIEW_MODE_TEXTS,
    REVIEWED_BY_HAND,
    CandidateLayerBuild,
    MeasurementReport,
    build_candidate_layer,
    summarize_measurement,
)
from tests.convergence_support import candidate_tables
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar as revision
from tests.site.nodo import assert_node_tests_pass

pytestmark = pytest.mark.acceptance

URL = "https://github.com/murcialito/paso-comun"
A, B, T = "revisora-sintetica-a", "revisora-sintetica-b", "murcialito"
DOUBLE = ReviewerRoster((A, B))
WHEN = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
NOTE = "Nota interna de prueba que no debe salir."
CANDIDATES = revision.candidates()
APPROVED = CANDIDATES["aprobado"]
OTHER = CANDIDATES["propuesto"]


def _review(
    candidate: Any,
    status: str,
    user: str,
    minutes: int = 0,
    sha: str | None = None,
    note: str | None = NOTE,
) -> CandidateReview:
    approved = status == "approved"
    return CandidateReview(
        candidate.candidate_id,
        status,  # type: ignore[arg-type]
        reviewed_by=user,
        reviewed_at=WHEN + timedelta(minutes=minutes),
        candidate_sha256=(sha or candidate_fingerprint(candidate)) if approved else None,
        review_note=note,
        origin="por_revisora",
    )


def _build(reviews: list[CandidateReview], roster: ReviewerRoster) -> CandidateLayerBuild:
    report = revision.report()
    state = reconcile(report, CandidateReviewSet(tuple(reviews), roster))
    summary = summarize_measurement(_measurement(), report.method)
    manifest = publicar.manifest_for(list(CANDIDATES.values()))
    tables, failures = candidate_tables(state.approved(), manifest)
    return build_candidate_layer(state, summary, "Colmenar de Oreja", manifest, tables, failures)


def _measurement() -> MeasurementReport:
    return MeasurementReport(
        label="validacion-v1",
        frozen=True,
        run_date=date(2026, 11, 27),
        candidate_methods=("candidato_corte@1",),
        total_cases=6,
        out_of_scope_cases=4,
        evaluable_cases=2,
        flagged_cases=1,
        coverage=0.5,
        evaluable_candidates=8,
        hit_candidates=1,
        precision=0.125,
        precision_bound="inferior",
    )


def _publish(build: CandidateLayerBuild, tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    (published,) = GeoJsonPublishedCandidateSink(tmp_path, URL).publish([build.publication])
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    sidecar = json.loads(
        (tmp_path / (published.path + ".procedencia.json")).read_text(encoding="utf-8")
    )
    return document, sidecar


def _modes(document: dict[str, Any]) -> list[str]:
    return [f["properties"]["revision"] for f in document["features"]]


def test_ca1_transicion_con_una_aprobacion_sale_como_simple(tmp_path: Path) -> None:
    """CA1. Dado un municipio sin `revisoras.json` (transición) y un candidato con una
    aprobación vigente, cuando se publica, entonces el tramo sale con la modalidad `simple` y
    el resto del fichero no cambia."""
    build = _build([_review(APPROVED, "approved", A)], TRANSITION)
    document, _ = _publish(build, tmp_path)
    assert _modes(document) == ["simple"]
    properties = document["features"][0]["properties"]
    assert set(properties) == {
        "etiqueta",
        "texto",
        "aviso",
        "confianza",
        "evidencia",
        "aviso_omision",
        "revision",
        "imagenes_comparacion",
        "convergencia",
    }


def test_ca2_dos_aprobaciones_de_ficheros_distintos_salen_como_doble(tmp_path: Path) -> None:
    """CA2. Dado un `revisoras.json` con dos o más revisoras y un candidato con dos
    aprobaciones vigentes de ficheros distintos, cuando se publica, entonces sale con
    `doble`."""
    reviews = [_review(APPROVED, "approved", A), _review(APPROVED, "approved", B, 1)]
    document, _ = _publish(_build(reviews, DOUBLE), tmp_path)
    assert _modes(document) == ["doble"]


def test_ca3_una_sola_aprobacion_en_doble_queda_pendiente_sin_error(tmp_path: Path) -> None:
    """CA3. Dado ese mismo régimen y un candidato con una sola aprobación (pendiente de
    segunda), cuando se publica, entonces no sale en el fichero y se cuenta como pendiente de
    segunda revisión (no como error)."""
    reviews = [
        _review(APPROVED, "approved", A),
        _review(APPROVED, "approved", B, 1),
        _review(OTHER, "approved", A),
    ]
    build = _build(reviews, DOUBLE)
    document, _ = _publish(build, tmp_path)
    assert _modes(document) == ["doble"]
    assert len(document["features"]) == 1
    assert build.pending_second == 1
    assert build.proposed == len(CANDIDATES) - 2  # los demás, sin ninguna revisión
    assert build.disputed == 0


def test_ca4_en_disputa_no_sale_y_con_desempate_aprobatorio_sale_con_su_frase(
    tmp_path: Path,
) -> None:
    """CA4. Dado un candidato `en_disputa`, cuando se publica, entonces no sale, no hace
    fallar el municipio y se cuenta aparte; si se resuelve con desempate aprobatorio vigente,
    sale con la modalidad `desempate` y su frase propia."""
    base = [_review(APPROVED, "approved", A), _review(APPROVED, "approved", B, 1)]
    dispute = [_review(OTHER, "approved", A), _review(OTHER, "rejected", B, 1)]
    build = _build(base + dispute, DOUBLE)
    document, _ = _publish(build, tmp_path / "disputa")
    assert _modes(document) == ["doble"]
    assert build.disputed == 1
    tiebreak = _review(OTHER, "approved", T, 2)
    resolved = _build(base + dispute + [tiebreak], DOUBLE)
    document, _ = _publish(resolved, tmp_path / "desempate")
    assert sorted(_modes(document)) == ["desempate", "doble"]
    assert resolved.disputed == 0
    assert REVIEW_MODE_TEXTS["desempate"] == (
        "Revisión con desempate: dos revisoras discreparon y una tercera decidió."
    )


def test_ca5_la_modalidad_es_un_valor_cerrado_y_no_sale_ninguna_persona(tmp_path: Path) -> None:
    """CA5. Dado cualquier fichero publicado, entonces la modalidad es una de un conjunto
    cerrado de valores validado en el sink y en el dominio; ningún campo publicado contiene
    usuario, nota, `reviewed_by` ni huellas de revisión."""
    reviews = [_review(APPROVED, "approved", A), _review(APPROVED, "approved", B, 1)]
    build = _build(reviews, DOUBLE)
    document, sidecar = _publish(build, tmp_path)
    assert set(REVIEW_MODE_TEXTS) == {"simple", "doble", "desempate"}
    assert set(_modes(document)) <= set(REVIEW_MODE_TEXTS)
    text = json.dumps(document) + json.dumps(sidecar)
    for forbidden in (A, B, NOTE, "reviewed_by", "reviewed_at", "review_note"):
        assert forbidden not in text
    assert candidate_fingerprint(APPROVED) not in text
    assert not re.search(r"[0-9a-f]{64}", text)
    # Dominio: una modalidad fuera del conjunto no se construye.
    item = build.publication.content.items[0]
    with pytest.raises(ValueError, match="modalidad"):
        dataclasses.replace(item, review_mode="triple")  # type: ignore[arg-type]
    # Sink: si alguien se salta el dominio, no se escribe nada.
    object.__setattr__(item, "review_mode", "triple")
    with pytest.raises(PublishedLayerError, match="modalidad"):
        GeoJsonPublishedCandidateSink(tmp_path / "otro", URL).publish([build.publication])
    assert not (tmp_path / "otro").exists()


def test_ca6_caducadas_o_huerfanas_siguen_fallando_todo_o_nada() -> None:
    """CA6. Dado un municipio con aprobaciones caducadas o revisiones huérfanas, cuando se
    publica, entonces sigue fallando todo o nada con el mensaje de #170 (sin cambios)."""
    stale = _review(APPROVED, "approved", A, sha="0" * 64)
    with pytest.raises(StaleCandidateApprovalError) as error:
        _build([stale], TRANSITION)
    assert APPROVED.candidate_id in str(error.value)
    orphan = CandidateReview(
        "f" * 16,
        "rejected",
        reviewed_by=A,
        reviewed_at=WHEN,
        review_note="x",
        origin="por_revisora",
    )
    with pytest.raises(StaleCandidateApprovalError) as error:
        _build([_review(APPROVED, "approved", A), orphan], TRANSITION)
    assert "f" * 16 in str(error.value)


def test_ca7_recuento_por_modalidad_en_la_coleccion_y_el_sidecar(tmp_path: Path) -> None:
    """CA7. El `.procedencia.json` y el fichero llevan el recuento por modalidad
    (`revision_simple`, `doble_revision`, `revision_desempate`) sin identificar tramos ni
    personas; la salida del comando imprime aprobados por modalidad, propuestos, pendientes
    de segunda, en disputa y rechazados."""
    reviews = [
        _review(APPROVED, "approved", A),
        _review(APPROVED, "approved", B, 1),
        _review(OTHER, "approved", A),
        _review(OTHER, "rejected", B, 1),
        _review(OTHER, "approved", T, 2),
        _review(CANDIDATES["rechazado"], "rejected", A),
        _review(CANDIDATES["rechazado"], "rejected", B, 1),
        _review(CANDIDATES["caducado"], "approved", A),
        _review(CANDIDATES["caducado"], "rejected", B, 1),
    ]
    build = _build(reviews, DOUBLE)
    document, sidecar = _publish(build, tmp_path)
    expected = {"revision_simple": 0, "doble_revision": 1, "revision_desempate": 1}
    assert document["properties"]["revision"] == expected
    assert sidecar["revision"] == expected
    assert build.count_by_mode() == (0, 1, 1)
    assert (build.proposed, build.pending_second, build.disputed, build.rejected) == (
        1,
        0,
        1,
        1,
    )


def test_ca7_la_salida_del_comando_lista_las_cifras() -> None:
    """CA7 (salida del comando): el formato lo fija `tests/acceptance/test_historia_170.py`
    (`test_ca1_...`), que comprueba la línea completa con aprobados por modalidad, propuestos,
    pendientes de segunda, en disputa y rechazados."""
    source = (Path(__file__).with_name("test_historia_170.py")).read_text(encoding="utf-8")
    for fragment in ("revisión simple: 3", "pendientes de segunda revisión", "en disputa"):
        assert fragment in source


def test_ca8_el_visor_muestra_la_marca_y_falla_cerrado(tmp_path: Path) -> None:
    """CA8. El visor muestra la marca de cada tramo con el texto aprobado, con `textContent`,
    y falla cerrado (el tramo no se pinta y se registra el error) si la modalidad falta o no
    es un valor conocido."""
    assert_node_tests_pass("^H244 CA8:", tmp_path, minimum=2)


def test_ca9_la_frase_de_coleccion_ya_no_dice_una_persona(tmp_path: Path) -> None:
    """CA9. La frase `revisado_a_mano` de colección es la aprobada arriba, y deja de afirmar
    «una persona» para todos los tramos."""
    assert REVIEWED_BY_HAND == (
        "Revisado por personas: cada tramo publicado lo han aprobado una o dos personas tras "
        "mirarlo; la marca de cada tramo dice cuántas."
    )
    assert_node_tests_pass("^H244 CA9:", tmp_path)
