"""Caso de uso `ReadArchiveCatalogsUseCase` (historia #623, ADR 0112), con un doble del port."""

from datetime import date

from parcel_intel.application.archive_catalog import ReadArchiveCatalogsUseCase
from parcel_intel.domain.archive_citation import (
    DESCRIPTION_URL_PREFIX,
    PARES_LICENCE,
    ArchiveCatalog,
    ArchiveCitation,
)
from parcel_intel.ports.errors import ArchiveCatalogFileError


def _shared(municipalities: tuple[str, ...], document_date: str = "1295-09-29") -> ArchiveCitation:
    return ArchiveCitation(
        fund="chancilleria",
        archive="ARCHV",
        signature="PERGAMINOS,CARPETA,170,1",
        record_id="543283",
        locality=None,
        url=DESCRIPTION_URL_PREFIX + "543283",
        document_date=document_date,
        theme="limites_terminos",
        municipalities=municipalities,
        observations=(),
        consulted_on=date(2026, 12, 5),
        licence=PARES_LICENCE,
    )


class _FakeSource:
    def __init__(
        self, catalogs: dict[str, ArchiveCatalog], failures: dict[str, str] | None = None
    ) -> None:
        self._catalogs = catalogs
        self._failures = failures or {}
        self.calls: list[str] = []

    def catalog(self, municipality_code: str) -> ArchiveCatalog | None:
        self.calls.append(municipality_code)
        if municipality_code in self._failures:
            raise ArchiveCatalogFileError("ruta", self._failures[municipality_code])
        return self._catalogs.get(municipality_code)


def test_lote_con_sin_catalogo_fallo_y_valido() -> None:
    codes = ("28019", "28043", "28180")
    a = ArchiveCatalog("28043", (_shared(codes),))
    source = _FakeSource({"28043": a}, {"28180": "ficha 1: tema: valor no reconocido"})
    report = ReadArchiveCatalogsUseCase(source).execute(["28043", "28019", "28180"])
    assert source.calls == ["28043", "28019", "28180"]
    assert [o.municipality_code for o in report.outcomes] == ["28043", "28019", "28180"]
    assert report.outcomes[0].catalog is a and report.outcomes[0].failure is None
    assert report.outcomes[1].catalog is None and report.outcomes[1].failure is None
    assert report.outcomes[2].failure == "ficha 1: tema: valor no reconocido"
    assert report.coherence_problems == ()  # 28019 sin fichero y 28180 fallido no se comprueban
    assert not report.ok


def test_incoherencias_entre_catalogos_validos() -> None:
    codes = ("28019", "28043")
    source = _FakeSource(
        {
            "28043": ArchiveCatalog("28043", (_shared(codes),)),
            "28019": ArchiveCatalog("28019", (_shared(codes, "1296"),)),
        }
    )
    report = ReadArchiveCatalogsUseCase(source).execute(["28043", "28019"])
    assert report.coherence_problems == (
        "INCOHERENCIA 28019 ficha 1 ↔ 28043: fecha_documento",
        "INCOHERENCIA 28043 ficha 1 ↔ 28019: fecha_documento",
    )
    assert not report.ok


def test_todo_en_orden() -> None:
    report = ReadArchiveCatalogsUseCase(_FakeSource({})).execute(["28013"])
    assert report.ok
