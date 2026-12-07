"""Caso de uso del listado de comprobaciones de campo (historia #655). Dobles en memoria."""

from collections.abc import Mapping

import pytest

from parcel_intel.adapters.curated_field_checks.files import parse_field_checks
from parcel_intel.application.list_field_checks import ListFieldChecksUseCase
from parcel_intel.domain import field_check_texts
from parcel_intel.domain.cut_candidate import MunicipalCutCandidateReport
from parcel_intel.domain.field_check import FieldCheck, FieldCheckSet
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.ports.errors import (
    CutCandidateFileError,
    FieldCheckFileError,
    PublishedIndicioFileError,
)
from tests.fixtures.campo import (
    ID_A,
    INDICIO_AB,
    INE,
    candidate_entry,
    check_entry,
    document_text,
)
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import published_file


class Published:
    def __init__(self, found: PublishedIndicioFile | Exception | None) -> None:
        self._found = found
        self.calls = 0

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        self.calls += 1
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


class Candidates:
    def __init__(self, found: MunicipalCutCandidateReport | Exception | None) -> None:
        self._found = found
        self.calls = 0

    def get_report(self, municipality_code: str) -> MunicipalCutCandidateReport | None:
        self.calls += 1
        if isinstance(self._found, Exception):
            raise self._found
        return self._found


class Checks:
    def __init__(self, by_code: Mapping[str, tuple[FieldCheck, ...] | Exception]) -> None:
        self._by_code = by_code

    def checks(self, municipality_code: str) -> FieldCheckSet:
        found = self._by_code.get(municipality_code, ())
        if isinstance(found, Exception):
            raise found
        return FieldCheckSet(found)


def _checks(*entries: dict[str, object]) -> tuple[FieldCheck, ...]:
    return parse_field_checks(document_text(list(entries)), INE, "ana")


def _use_case(
    checks: Mapping[str, tuple[FieldCheck, ...] | Exception],
    published: Published | None = None,
    candidates: Candidates | None = None,
) -> ListFieldChecksUseCase:
    return ListFieldChecksUseCase(
        published or Published(published_file()),
        candidates or Candidates(candidatos.report()),
        Checks(checks),
    )


def test_sin_comprobaciones_no_lee_lo_publicado_ni_los_candidatos() -> None:
    published, candidates = Published(None), Candidates(None)
    (listing,) = _use_case({}, published, candidates).execute([INE])
    assert listing.outcome == "sin_comprobaciones" and not listing.failed
    assert (published.calls, candidates.calls) == (0, 0)


def test_solo_lee_la_coleccion_que_tiene_comprobaciones() -> None:
    published, candidates = Published(published_file()), Candidates(candidatos.report())
    use_case = _use_case(
        {INE: _checks(check_entry(ID_A, INDICIO_AB, "ana"))}, published, candidates
    )
    (listing,) = use_case.execute([INE])
    assert listing.outcome == "listado" and not listing.failed
    assert (published.calls, candidates.calls) == (1, 0)
    use_case = _use_case({INE: _checks(candidate_entry("aprobado", "ana"))}, published, candidates)
    use_case.execute([INE])
    assert (published.calls, candidates.calls) == (1, 1)


def test_marcas_sin_visto_bueno_se_listan_sin_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", None)
    use_case = _use_case(
        {INE: _checks(check_entry(ID_A, INDICIO_AB, "ana"), candidate_entry("aprobado", "ana"))}
    )
    (listing,) = use_case.execute([INE])
    assert [e.texts_unapproved for e in listing.elements] == [True, True]
    assert [e.mark for e in listing.elements] == [None, None]


def test_municipio_invalido_y_fallos_no_frenan_el_lote() -> None:
    use_case = _use_case(
        {
            "28001": FieldCheckFileError("ruta/secreta", "28001/ana.json: algo"),
            "28002": _checks(check_entry(ID_A, INDICIO_AB, "ana")),
            "28003": _checks(candidate_entry("aprobado", "ana")),
        },
        Published(published_file()),
        Candidates(CutCandidateFileError("ruta/secreta", "malo")),
    )
    listings = {x.municipality_code: x for x in use_case.execute(["XX", "28001", "28002", "28003"])}
    assert listings["XX"].outcome == "fallo" and "5" in (listings["XX"].error or "")
    assert listings["28001"].error == "28001/ana.json: algo"
    assert listings["28003"].outcome == "fallo" and listings["28003"].error == "malo"
    assert all("ruta/secreta" not in (x.error or "") for x in listings.values())
    # 28002 es de otro municipio que el de las fixtures: falla con motivo, sin frenar al resto.
    assert listings["28002"].outcome == "fallo" and listings["28002"].failed


def test_publicado_ilegible_o_de_formato_anterior_pide_republicar() -> None:
    checks = {INE: _checks(check_entry(ID_A, INDICIO_AB, "ana"))}
    (a,) = _use_case(checks, Published(PublishedIndicioFileError("x", "ilegible"))).execute([INE])
    assert a.outcome == "fallo" and "vuelve a publicar con publicar-discrepancias" in (
        a.error or ""
    )
    old = published_file()
    older = PublishedIndicioFile(
        old.municipality_code,
        old.municipality_name,
        "indicios@1",
        old.notice,
        old.attribution,
        old.provenance,
        old.features,
    )
    (b,) = _use_case(checks, Published(older)).execute([INE])
    assert b.outcome == "fallo" and "vuelve a publicar con publicar-discrepancias" in (
        b.error or ""
    )


def test_caducada_y_huerfana_hacen_fallar_el_listado() -> None:
    stale = check_entry(ID_A, INDICIO_AB, "ana", sha="e" * 64)
    (listing,) = _use_case({INE: _checks(stale)}).execute([INE])
    assert listing.failed and listing.state is not None and listing.state.stale_count() == 1
    orphan = check_entry("1" * 16, "2" * 16, "ana")
    (listing,) = _use_case({INE: _checks(orphan)}).execute([INE])
    assert listing.failed and listing.state is not None and len(listing.state.orphans) == 1


def test_sin_fichero_de_candidatos_deja_huerfanas_a_las_de_candidatos() -> None:
    (listing,) = _use_case(
        {INE: _checks(candidate_entry("aprobado", "ana"))}, candidates=Candidates(None)
    ).execute([INE])
    assert listing.state is not None
    assert listing.state.orphans[0].reason == "sin_fichero_de_candidatos"


def test_es_determinista() -> None:
    use_case = _use_case({INE: _checks(check_entry(ID_A, INDICIO_AB, "ana"))})
    assert use_case.execute([INE]) == use_case.execute([INE])
