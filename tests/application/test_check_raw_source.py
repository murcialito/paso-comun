"""Pruebas de `CheckRawSourceUseCase` (historia #981) con un directorio falso."""

from parcel_intel.application.check_raw_source import CheckRawSourceUseCase
from parcel_intel.domain.raw_source import (
    RAW_SOURCES,
    InspectedFile,
    LotInspection,
    LotProvenance,
    RawSource,
)

PROVENANCE = LotProvenance("p.json", (("url", "u"), ("fecha_descarga", "2026-01-01")))


class FakeDirectory:
    def lots(self, source: RawSource) -> tuple[str, ...]:
        return ("b", "a")

    def inspect(self, source: RawSource, lot: str) -> LotInspection:
        if lot == "malo":
            raise ValueError("el lote no existe")
        return LotInspection((InspectedFile("x.zip", 10),), (), (), (PROVENANCE,), 1, (), ())


def test_sin_lotes_revisa_todos_ordenados_por_nombre() -> None:
    use_case = CheckRawSourceUseCase(FakeDirectory())
    verdicts = use_case.execute(RAW_SOURCES["catastro_shapefile"], ())
    assert [v.lot for v in verdicts] == ["a", "b"]
    assert all(v.fit and v.hidden == 1 for v in verdicts)


def test_lote_inexistente_es_no_apto() -> None:
    use_case = CheckRawSourceUseCase(FakeDirectory())
    (verdict,) = use_case.execute(RAW_SOURCES["catastro_shapefile"], ("malo",))
    assert not verdict.fit
    assert verdict.problems == ("el lote no existe",)
