"""Caso de uso del listado de observaciones por vuelo (historia #252). Dobles en memoria."""

import dataclasses
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from parcel_intel.application.list_year_observations import ListYearObservationsUseCase
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.comparison_image import ComparisonManifest
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.disappearance import (
    DisappearanceInterval,
    YearObservation,
    comparison_series,
)
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    YearObservationFileError,
)
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar

INE = generar.INE
CANDIDATES = generar.candidates()
APPROVED = CANDIDATES["aprobado"]
WHEN = datetime(2026, 11, 28, tzinfo=UTC)
FINGERPRINTS = {
    e.vintage: e.fingerprint
    for e in comparison_series(APPROVED.stretch, publicar.stretch_comparison(APPROVED))
}


class Candidates:
    def __init__(self, reports: Mapping[str, MunicipalCutCandidateReport | Exception]) -> None:
        self._reports = reports
        self.calls: list[str] = []

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        self.calls.append(municipality_code)
        found = self._reports.get(municipality_code)
        if isinstance(found, Exception):
            raise found
        return found


class Reviews:
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    def reviews(self, municipality_code: str) -> CandidateReviewSet:
        if self._error is not None:
            raise self._error
        return CandidateReviewSet()


class Observations:
    def __init__(self, found: tuple[YearObservation, ...] | Exception = ()) -> None:
        self._found = found

    def observations(self, municipality_code: str) -> tuple[YearObservation, ...]:
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


class Manifests:
    def __init__(self, found: ComparisonManifest | Exception | None) -> None:
        self._found = found

    def get_manifest(self, municipality_code: str) -> ComparisonManifest | None:
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


def observation(vintage: int | str, state: str) -> YearObservation:
    return YearObservation(
        APPROVED.candidate_id,
        vintage,  # type: ignore[arg-type]
        state,  # type: ignore[arg-type]
        "revisora-sintetica",
        WHEN,
        FINGERPRINTS[vintage],  # type: ignore[index]
    )


def use_case(
    *,
    reports: Mapping[str, MunicipalCutCandidateReport | Exception] | None = None,
    observations: tuple[YearObservation, ...] | Exception = (),
    manifest: ComparisonManifest | Exception | None = None,
    reviews: Exception | None = None,
) -> ListYearObservationsUseCase:
    found = reports if reports is not None else {INE: generar.report()}
    return ListYearObservationsUseCase(
        Candidates(found),
        Reviews(reviews),
        Observations(observations),
        Manifests(
            manifest
            if manifest is not None or isinstance(manifest, Exception)
            else publicar.manifest_for(list(CANDIDATES.values()))
        ),
    )


def test_listado_con_intervalo() -> None:
    observations = (
        observation(2006, "visible"),
        observation(2017, "no_visible"),
        observation("OLISTAT", "visible"),
    )
    (listing,) = use_case(observations=observations).execute([INE])
    assert listing.outcome == "listado" and not listing.failed
    assert listing.state is not None
    approved = next(c for c in listing.state.candidates if c.candidate_id == APPROVED.candidate_id)
    assert isinstance(approved.result, DisappearanceInterval)
    assert (approved.result.from_year, approved.result.to_year) == (2006, 2017)


def test_caducada_huerfana_hacen_fallar_el_listado() -> None:
    stale = dataclasses.replace(observation(2006, "visible"), image_sha256="f" * 64)
    (listing,) = use_case(observations=(stale,)).execute([INE])
    assert listing.outcome == "listado" and listing.failed
    orphan = dataclasses.replace(observation(2006, "visible"), candidate_id="0" * 16)
    (listing,) = use_case(observations=(orphan,)).execute([INE])
    assert listing.failed


def test_sin_candidatos_cuenta_observaciones_sin_comprobar() -> None:
    (listing,) = use_case(reports={}, observations=(observation(2006, "visible"),)).execute([INE])
    assert listing.outcome == "sin_candidatos" and not listing.failed
    assert listing.unchecked_observations == 1


def test_codigo_no_valido_falla_sin_leer_nada() -> None:
    candidates = Candidates({})
    case = ListYearObservationsUseCase(candidates, Reviews(), Observations(), Manifests(None))
    (listing,) = case.execute(["2804X"])
    assert listing.outcome == "fallo" and listing.error is not None
    assert "2804X" not in listing.error
    assert candidates.calls == []


def test_sin_manifiesto_es_fallo() -> None:
    case = ListYearObservationsUseCase(
        Candidates({INE: generar.report()}), Reviews(), Observations(), Manifests(None)
    )
    (listing,) = case.execute([INE])
    assert listing.outcome == "fallo" and "imagenes-comparacion" in (listing.error or "")


def test_manifiesto_de_otra_politica_es_fallo() -> None:
    manifest = publicar.manifest_for(list(CANDIDATES.values()))
    other = dataclasses.replace(manifest, gaps=())
    (listing,) = use_case(manifest=other).execute([INE])
    assert listing.outcome == "fallo" and listing.error


@pytest.mark.parametrize(
    "kwargs",
    [
        {"observations": YearObservationFileError("o.json", "roto")},
        {"reviews": CandidateReviewFileError("r.json", "roto")},
        {"reports": {INE: CutCandidateFileError("c.geojson", "roto")}},
        {"manifest": ComparisonManifestFileError("m.json", "roto")},
        {"observations": (observation(2006, "visible"),) * 2},
    ],
)
def test_errores_son_fallo_del_municipio_sin_frenar_el_lote(kwargs: dict[str, object]) -> None:
    case = use_case(**kwargs)  # type: ignore[arg-type]
    failed, other = case.execute([INE, "28013"])
    assert failed.outcome == "fallo" and failed.failed and failed.error
    assert other.municipality_code == "28013"
