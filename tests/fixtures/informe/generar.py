"""Entradas SINTÉTICAS y coherentes del informe por destinatario (historia #571). Sin red.

Dos niveles, que reutilizan las fixtures existentes en vez de dobles vacíos:

- Caso de uso: `reports_result(...)` arma un `MunicipalReportsResult` de #570 con los
  destinatarios de `tests/municipal_report_support.py` (`entity`, `town`) y `prepared(...)`
  da, por tramo, un `PreparedDossier` con un `Dossier` de `tests/fixtures/dossier/sintetico.py`
  (fichas construidas con `build_candidate_card`, nunca a mano) y su HTML de `render_dossier`.
- Comando: `write_cli_inputs(base)` escribe en `base` las entradas de `informe` para el
  candidato «aprobado» de `tests/fixtures/candidatos_revision/`: candidatos, revisión,
  manifiesto e imágenes de comparación (`tests/fixtures/dossier/comparacion.py`), ficha de
  inventario (`tests/fixtures/dossier/ficha.py`) y un catálogo de destinatarios sintético.
  Las capas derivadas son las de `tests/fixtures/candidatos_publicar/capas` (solo lectura).

Las marcas de validación se calculan aquí (`letter_mark`, `text_mark`) para cambiarlas con
`monkeypatch`; nunca son las reales (lecciones de #569 y #628).
"""

import dataclasses
import json
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.cut_candidate_files.geojson_writer import report_to_geojson_text
from parcel_intel.application.build_municipal_report import (
    MunicipalReportOutcome,
    MunicipalReportsResult,
)
from parcel_intel.application.generate_dossier import PreparedDossier
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.convergence import YearSpan
from parcel_intel.domain.cut_candidate import CutCondition
from parcel_intel.domain.dossier import Dossier
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.legal_status import TrailLegalState
from parcel_intel.domain.municipal_report import (
    HistoricMapEvidence,
    Report,
    ReportStretch,
    StretchEvidence,
    build_indexes,
    build_report,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_candidate import CANDIDATE_PUBLISHABLE_MUNICIPALITIES
from parcel_intel.domain.report_document import compute_report_text_hash
from parcel_intel.domain.report_letter import compute_report_letter_text_hash
from parcel_intel.domain.report_recipient import (
    Competence,
    Recipient,
    RecipientAssignment,
)
from tests import municipal_report_support as support
from tests.fixtures.candidatos_revision import generar as revision
from tests.fixtures.dossier import comparacion, ficha
from tests.fixtures.dossier import sintetico as dossier_fixture

INE_A = "28043"
INE_B = "28013"
DAY = date(2026, 12, 22)
REPO = Path(__file__).resolve().parents[3]
CAPAS = REPO / "tests" / "fixtures" / "candidatos_publicar" / "capas"

# Valores que nunca pueden salir en ningún HTML (CA10): se plantan en las entradas.
SECRET_TRAIL_ID = "VP-SECRETA-0001"
SECRET_NOTE = "Nota de revisión secreta con 461234.5 4437654.5"
SECRET_COORDS = "461234.5"
SECRET_OWNER = "Propietaria Sintética Secreta"

IDS: tuple[str, ...] = (
    "a1a1a1a1a1a1a1a1",
    "b2b2b2b2b2b2b2b2",
    "c3c3c3c3c3c3c3c3",
)


def letter_mark() -> TextValidation:
    return TextValidation(
        date(2026, 12, 22), "https://example.invalid/carta", compute_report_letter_text_hash()
    )


def text_mark() -> TextValidation:
    return TextValidation(
        date(2026, 12, 22), "https://example.invalid/textos", compute_report_text_hash()
    )


def stretch(
    candidate_id: str,
    *,
    conditions: Sequence[CutCondition] = ("no_se_distingue",),
    score: int | None = None,
    legal: TrailLegalState = "sin_datos",
    area: str = "vias_pecuarias",
    reason: str = "sin fichero de prioridad",
) -> ReportStretch:
    return ReportStretch(
        candidate_id=candidate_id,
        conditions=tuple(conditions),
        confidence=0.7,
        competence_area=area,  # type: ignore[arg-type]
        review_mode="simple",
        priority_score=score,
        priority_reason=None if score is not None else reason,
        evidence=StretchEvidence(
            legal,
            (
                HistoricMapEvidence("planimetria_historica", "aparece", YearSpan(1875, 1880)),
                HistoricMapEvidence("mtn50_historico", "sin_cobertura", None),
            ),
        ),
    )


def assignment(
    code: str, principal: Recipient, copies: Sequence[Recipient] = ()
) -> RecipientAssignment:
    return RecipientAssignment(
        municipality_code=code,
        competence=Competence("vias_pecuarias", "via_pecuaria_oficial", ("via_pecuaria_oficial",)),
        principal=principal,
        informative_copies=tuple(copies),
    )


def municipal(
    code: str,
    ids: Sequence[str],
    *,
    with_copy: bool = True,
    reasons: Mapping[str, str] | None = None,
) -> MunicipalReportOutcome:
    """Un informe del destinatario de vías pecuarias, con copia al ayuntamiento. Los tramos de
    `reasons` van sin puntuación y con ese motivo de prioridad."""
    entity = support.entity((INE_A, INE_B))
    town = support.town(code)
    report = build_report(
        entity.recipient_id,
        entity.name,
        code,
        [town.recipient_id] if with_copy else [],
        [
            stretch(i, reason=reasons[i]) if reasons and i in reasons else stretch(i, score=10 - n)
            for n, i in enumerate(ids)
        ],
    )
    return MunicipalReportOutcome(
        code,
        "informes",
        reports=(report,),
        assignments=(assignment(code, entity, [town] if with_copy else []),),
    )


def reports_result(*outcomes: MunicipalReportOutcome) -> MunicipalReportsResult:
    ordered = tuple(sorted(outcomes, key=lambda o: o.municipality_code))
    return MunicipalReportsResult(ordered, build_indexes([r for o in ordered for r in o.reports]))


class BuildReports:
    def __init__(self, result: MunicipalReportsResult) -> None:
        self._result = result
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, codes: Sequence[str]) -> MunicipalReportsResult:
        self.calls.append(tuple(codes))
        return self._result


def dossier(
    code: str,
    candidate_id: str,
    *,
    catastro: bool = True,
    inventory: bool = True,
    images: bool = True,
    day: date = DAY,
) -> Dossier:
    return dossier_fixture.dossier_sintetico(
        identification=dossier_fixture.identificacion_sintetica(
            municipality_code=code,
            municipality_name=CANDIDATE_PUBLISHABLE_MUNICIPALITIES[code],
            public_id=candidate_id[::-1],
            map=dossier_fixture.mapa_sintetico(),
        ),
        card=dossier_fixture.ficha_candidato(catastro),
        generated_on=day,
        images=dossier_fixture.serie_sintetica() if images else None,
        inventory=dossier_fixture.inventario_completo() if inventory and code == INE_A else None,
    )


def prepared_ok(
    code: str, candidate_id: str, *, day: date = DAY, **kwargs: bool
) -> PreparedDossier:
    found = dossier(code, candidate_id, day=day, **kwargs)
    return PreparedDossier(
        candidate_id,
        dossier=found,
        html=render_dossier(found),
        notes=("capas no publicadas: camino_actual",),
    )


class PrepareDossiers:
    """Doble de `GenerateDossierUseCase.prepare`: por (ine, candidate_id), lo preparado; por
    defecto, un dossier válido con Catastro."""

    def __init__(self, overrides: Mapping[tuple[str, str], PreparedDossier] | None = None) -> None:
        self._overrides = dict(overrides or {})
        self.calls: list[tuple[str, tuple[str, ...], date]] = []

    def __call__(self, code: str, ids: Sequence[str], day: date) -> tuple[PreparedDossier, ...]:
        self.calls.append((code, tuple(ids), day))
        return tuple(self._overrides.get((code, i)) or prepared_ok(code, i, day=day) for i in ids)


def with_note(prepared: PreparedDossier, **changes: object) -> PreparedDossier:
    return dataclasses.replace(prepared, **changes)  # type: ignore[arg-type]


def report_of(result: MunicipalReportsResult, code: str) -> Report:
    return next(r for o in result.outcomes for r in o.reports if r.municipality_code == code)


# --- Entradas del comando -----------------------------------------------------------
CATALOG = {
    "formato": "destinatarios@1",
    "destinatarios": [
        {
            "id": "entidad-vias",
            "tipo": "entidad",
            "nombre": "Entidad sintética",
            "organo": "Órgano sintético",
            "unidad": "Unidad sintética",
            "competencias": ["vias_pecuarias"],
            "municipios": [INE_A],
            "procedencia": {
                "url": "https://example.invalid/sintetica",
                "consultado": "2026-12-05",
                "licencia": "sintética",
            },
        },
        {
            "id": f"ayto-{INE_A}",
            "tipo": "ayuntamiento",
            "nombre": "Ayuntamiento de Colmenar de Oreja",
            "competencias": ["caminos_municipales"],
            "municipios": [INE_A],
            "procedencia": {
                "url": "https://example.invalid/ayto",
                "consultado": "2026-12-05",
                "licencia": "sintética",
            },
        },
    ],
}


def write_cli_inputs(base: Path, *, note: str | None = None) -> list[str]:
    """Escribe las entradas de `informe` para el candidato «aprobado» y devuelve las
    opciones del comando (sin `--municipio`)."""
    approved = revision.candidates()["aprobado"]
    (base / "candidatos").mkdir(parents=True, exist_ok=True)
    (base / "candidatos" / f"{INE_A}.geojson").write_text(
        report_to_geojson_text(support.candidates_report(approved)), encoding="utf-8"
    )
    review = {
        "candidate_id": approved.candidate_id,
        "review": "aprobado",
        "reviewed_by": revision.REVIEWER,
        "reviewed_at": revision.REVIEWED_AT,
        "candidate_sha256": candidate_fingerprint(approved),
        "review_note": note if note is not None else SECRET_NOTE,
    }
    (base / "curated" / INE_A).mkdir(parents=True, exist_ok=True)
    (base / "curated" / INE_A / "revision.json").write_text(
        json.dumps({"municipio": INE_A, "revisiones": [review]}, ensure_ascii=False),
        encoding="utf-8",
    )
    comparacion.write_inputs(base, approved)
    ficha.write_ficha_inputs(base)
    (base / "informes").mkdir(parents=True, exist_ok=True)
    (base / "informes" / "destinatarios.json").write_text(
        json.dumps(CATALOG, ensure_ascii=False), encoding="utf-8"
    )
    return [
        "--entrada", str(base / "candidatos"),
        "--curated", str(base / "curated"),
        "--salida", str(base / "salida"),
        "--comparacion", str(base / "comparacion"),
        "--cache", str(base / "raw"),
        *ficha.ficha_args(base),
        "--fotogramas", str(base / "sin_fotogramas"),
        "--derivado", str(CAPAS),
        "--curated-historico", str(base / "sin_historico"),
        "--cache-historico", str(base / "sin_cache_historico"),
        "--curated-destinatarios", str(base / "informes"),
        "--curated-vias", str(base / "sin_vias"),
        "--prioridad", str(base / "sin_prioridad"),
    ]  # fmt: skip
