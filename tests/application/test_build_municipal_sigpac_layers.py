from dataclasses import replace
from datetime import date

from parcel_intel.application.build_municipal_sigpac_layers import (
    BuildMunicipalSigpacLayersUseCase,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.sigpac_enclosure import MunicipalSigpacEnclosures

PROVENANCE = Provenance(
    source="sigpac", url="https://idem.comunidad.madrid/x.zip", retrieved_at=date(2026, 11, 29)
)


def layer(ine: str, provenance: Provenance = PROVENANCE) -> MunicipalSigpacEnclosures:
    return MunicipalSigpacEnclosures(
        ine_code=ine,
        name=f"M{ine}",
        enclosures=(),
        discarded=(),
        provenance=provenance,
        source_sha256="0" * 64,
        data_date="2025-12-15T15:00:00Z",
    )


class FakePort:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_municipal_enclosures(self, ine_code: str) -> MunicipalSigpacEnclosures:
        self.calls.append(ine_code)
        if ine_code == "28013":
            raise RuntimeError("caída")
        if ine_code == "28019":
            return layer(ine_code, replace(PROVENANCE, redistribution=Redistribution.PUBLIC))
        if ine_code == "28052":
            return layer("28043")
        return layer(ine_code)


def test_un_municipio_que_falla_no_frena_el_lote() -> None:
    port = FakePort()
    batch = BuildMunicipalSigpacLayersUseCase(port).execute(["28043", "28013", "28157"])
    assert [item.ine_code for item in batch.layers] == ["28043", "28157"]
    assert [(f.ine_code, f.reason) for f in batch.failures] == [("28013", "RuntimeError: caída")]
    assert port.calls == ["28043", "28013", "28157"]


def test_una_capa_publicable_es_un_fallo() -> None:
    batch = BuildMunicipalSigpacLayersUseCase(FakePort()).execute(["28019"])
    assert batch.layers == ()
    assert "solo de uso interno" in batch.failures[0].reason


def test_otro_municipio_es_un_fallo() -> None:
    batch = BuildMunicipalSigpacLayersUseCase(FakePort()).execute(["28052"])
    assert "llegaron los recintos de 28043" in batch.failures[0].reason


def test_codigo_no_valido_no_llama_al_port() -> None:
    port = FakePort()
    batch = BuildMunicipalSigpacLayersUseCase(port).execute(["2804"])
    assert port.calls == [] and "5 dígitos" in batch.failures[0].reason
