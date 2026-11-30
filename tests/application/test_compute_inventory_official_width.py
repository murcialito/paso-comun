"""Caso de uso de la anchura oficial de la ficha de inventario (historia #290)."""

import pytest

from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.domain import inventory_official_width as official_width
from parcel_intel.domain.legal_width import LegalWidthCatalog
from parcel_intel.domain.normative_citation import NormativeCatalog
from parcel_intel.ports.errors import LegalWidthCatalogFileError, NormativeCatalogFileError
from tests.fixtures.inventario.sintetico import (
    catalogo,
    coincidencia,
    elemento,
    normativa_real,
    textos_aprobados,
    via,
)

SENTINEL = "valor-secreto-rechazado"
MATCHES = (coincidencia(elemento("2818001", "Vereda de Prueba", "Vereda")),)


class Widths:
    def __init__(self, result: LegalWidthCatalog | None | Exception) -> None:
        self.result = result
        self.calls: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        self.calls.append(municipality_code)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Normative:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def catalog(self) -> NormativeCatalog:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return normativa_real()


def test_sin_vias_coincidentes_no_lee_nada() -> None:
    widths, normative = Widths(None), Normative()
    result = ComputeInventoryOfficialWidthUseCase(widths, normative).execute("28180", ())
    assert result.width is None and result.names_withheld == 0
    assert widths.calls == [] and normative.calls == 0


def test_municipio_no_valido_antes_de_leer() -> None:
    widths, normative = Widths(None), Normative()
    use_case = ComputeInventoryOfficialWidthUseCase(widths, normative)
    for code in ("2818", "28180x", SENTINEL):
        with pytest.raises(Exception, match="municipio") as caught:
            use_case.execute(code, MATCHES)
        assert SENTINEL not in str(caught.value)
    assert widths.calls == []


def test_sin_visto_bueno_no_lee_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(official_width, "OFFICIAL_WIDTH_TEXT_VALIDATION", None)
    widths, normative = Widths(None), Normative()
    with pytest.raises(Exception, match="textos fijos"):
        ComputeInventoryOfficialWidthUseCase(widths, normative).execute("28180", MATCHES)
    assert widths.calls == [] and normative.calls == 0


def test_lee_y_delega() -> None:
    widths, normative = Widths(catalogo(via("Vereda de Prueba"))), Normative()
    with textos_aprobados():
        result = ComputeInventoryOfficialWidthUseCase(widths, normative).execute("28180", MATCHES)
    assert widths.calls == ["28180"] and normative.calls == 1
    assert result.width is not None
    assert result.width.entries[0].values[0].source == "orden"


def test_errores_de_los_ports_son_fallos_con_motivo() -> None:
    with textos_aprobados():
        broken = Widths(LegalWidthCatalogFileError("ruta", "orden 1: falta el campo id"))
        with pytest.raises(Exception) as caught:
            ComputeInventoryOfficialWidthUseCase(broken, Normative()).execute("28180", MATCHES)
        assert str(caught.value) == (
            "anchura oficial: anchura legal 28180: orden 1: falta el campo id"
        )
        failing = Normative(NormativeCatalogFileError("ruta", "cita 2: id: repetido"))
        with pytest.raises(Exception) as caught:
            ComputeInventoryOfficialWidthUseCase(Widths(None), failing).execute("28180", MATCHES)
        assert str(caught.value) == "anchura oficial: catálogo normativo: cita 2: id: repetido"
