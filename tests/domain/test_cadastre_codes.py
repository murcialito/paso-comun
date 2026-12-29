"""Tabla de códigos de Catastro del ámbito (historia #511)."""

import dataclasses

import pytest

from parcel_intel.domain import cadastre_codes
from parcel_intel.domain.cadastre_codes import (
    CADASTRE_CODE_UNVERIFIED_WARNING,
    CADASTRE_MUNICIPALITIES,
    CadastreCodeStatus,
    CadastreCodeUnknownError,
    CadastreMunicipalityNotFoundError,
    cadastre_code_for,
    cadastre_municipality,
    ine_for_cadastre_code,
    verified_municipality_names,
)

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


def test_consulta_por_ine_y_vuelta_por_codigo() -> None:
    assert cadastre_municipality("28052").cadastre_name == "CHINCHON"
    assert cadastre_code_for("28043") == "28043"
    assert ine_for_cadastre_code("28180") == "28180"
    assert ine_for_cadastre_code("28900") is None


def test_fuera_de_la_tabla_lanza_con_mensaje_claro() -> None:
    with pytest.raises(CadastreMunicipalityNotFoundError, match="28002 fuera de la tabla"):
        cadastre_municipality("28002")
    with pytest.raises(CadastreMunicipalityNotFoundError):
        cadastre_code_for("28079")


def test_lee_la_tabla_en_cada_llamada(monkeypatch: pytest.MonkeyPatch) -> None:
    synthetic = dataclasses.replace(
        CADASTRE_MUNICIPALITIES[1], cadastre_code="28999", status=CadastreCodeStatus.PENDING_LOCAL
    )
    unknown = dataclasses.replace(
        CADASTRE_MUNICIPALITIES[2], cadastre_code=None, status=CadastreCodeStatus.UNKNOWN
    )
    monkeypatch.setattr(cadastre_codes, "CADASTRE_MUNICIPALITIES", (synthetic, unknown))
    assert cadastre_code_for(synthetic.ine_code) == "28999"
    assert ine_for_cadastre_code("28999") == synthetic.ine_code
    with pytest.raises(CadastreCodeUnknownError, match="desconocido"):
        cadastre_code_for(unknown.ine_code)
    assert dict(verified_municipality_names()) == {}


def test_los_siete_del_piloto_verificados() -> None:
    """Desde el 2026-12-10 (dos pasadas locales del CA6 de #511)."""
    assert dict(verified_municipality_names()) == {
        "28043": "Colmenar de Oreja",
        "28013": "Aranjuez",
        "28052": "Chinchón",
        "28019": "Belmonte de Tajo",
        "28170": "Villaconejos",
        "28180": "Villarejo de Salvanés",
        "28157": "Valdelaguna",
    }


def test_aviso_de_pendiente() -> None:
    text = CADASTRE_CODE_UNVERIFIED_WARNING.format(ine="28013", nombre="Aranjuez", codigo="28013")
    assert text.startswith("aviso 28013 Aranjuez: código de Catastro 28013 sin verificar")
    assert "REGISTRY.md" in text
