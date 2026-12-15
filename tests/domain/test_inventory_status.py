"""Historia #238: estado del inventario de caminos por municipio (dominio)."""

from __future__ import annotations

from datetime import date

import pytest

from parcel_intel.domain import inventory_status as mod
from parcel_intel.domain.inventory_status import (
    INVENTORY_TEMPLATES,
    InvalidInventoryStatusError,
    InventoryState,
    InventoryStatusCatalog,
    InventoryTextsNotApprovedError,
    MunicipalInventoryStatus,
    build_published_inventory,
    check_scope,
    compute_inventory_text_hash,
    forbidden_text_problems,
    inventory_text,
    inventory_texts_approved,
)
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.public_card import TextValidation

DIA = date(2026, 11, 25)
VIGENTE = TextValidation(date(2026, 12, 15), "https://example.org/x", compute_inventory_text_hash())


def _nf(ine: str) -> MunicipalInventoryStatus:
    return MunicipalInventoryStatus(ine, InventoryState.NOT_FOUND, DIA)


def _mixto() -> InventoryStatusCatalog:
    codes = list(HITO_MUNICIPALITY_CODES)
    return InventoryStatusCatalog(
        (
            MunicipalInventoryStatus(
                codes[0], InventoryState.PUBLISHED, date(2020, 3, 1), "https://example.org/i.pdf"
            ),
            MunicipalInventoryStatus(codes[1], InventoryState.REQUESTED, date(2026, 12, 1)),
            *(_nf(code) for code in codes[2:]),
        )
    )


def test_la_marca_del_modulo_esta_vigente() -> None:
    assert inventory_texts_approved()
    assert mod.INVENTORY_TEXT_VALIDATION is not None
    assert mod.INVENTORY_TEXT_VALIDATION.text_hash == compute_inventory_text_hash()


def test_la_huella_cambia_si_cambia_un_texto(monkeypatch: pytest.MonkeyPatch) -> None:
    antes = compute_inventory_text_hash()
    monkeypatch.setattr(mod, "INVENTORY_NOTICE", "otro aviso")
    assert compute_inventory_text_hash() != antes
    assert not inventory_texts_approved()


@pytest.mark.parametrize(
    ("state", "link", "motivo"),
    [
        (InventoryState.PUBLISHED, None, "enlace: obligatorio"),
        (InventoryState.PUBLISHED, "http://example.org", "enlace: debe ser"),
        (InventoryState.PUBLISHED, "https://", "enlace: debe ser"),
        (InventoryState.REQUESTED, "https://example.org", "no se admite"),
        (InventoryState.NOT_FOUND, "https://example.org", "no se admite"),
    ],
)
def test_invariantes_del_enlace(state: InventoryState, link: str | None, motivo: str) -> None:
    with pytest.raises(InvalidInventoryStatusError, match=motivo):
        MunicipalInventoryStatus("28043", state, DIA, link)


def test_ine_de_cinco_digitos() -> None:
    with pytest.raises(InvalidInventoryStatusError, match="ine"):
        MunicipalInventoryStatus("2804", InventoryState.NOT_FOUND, DIA)


def test_textos_por_estado_con_la_fecha_en_castellano() -> None:
    assert "búsqueda del 25 de noviembre de 2026" in inventory_text(_nf("28043"))
    for state, template in INVENTORY_TEMPLATES.items():
        assert "{fecha}" in template, state
        assert not forbidden_text_problems(template), state


def test_ambito_duplicado_fuera_y_ausente() -> None:
    with pytest.raises(InvalidInventoryStatusError, match="municipio 2: ine repetido"):
        check_scope(InventoryStatusCatalog((_nf("28043"), _nf("28043"))), ["28043"])
    with pytest.raises(InvalidInventoryStatusError, match="municipio 1: ine fuera del ámbito"):
        check_scope(InventoryStatusCatalog((_nf("28999"),)), ["28043"])
    with pytest.raises(InvalidInventoryStatusError, match="faltan municipios"):
        check_scope(InventoryStatusCatalog((_nf("28043"),)), ["28043", "28013"])


def test_publicado_con_los_tres_estados() -> None:
    published = build_published_inventory(_mixto(), HITO_MUNICIPALITY_CODES, VIGENTE)
    assert [e.ine_code for e in published.entries] == sorted(HITO_MUNICIPALITY_CODES)
    by_state = {e.state for e in published.entries}
    assert by_state == set(InventoryState)
    assert published.data_date == date(2026, 12, 1)
    assert all(e.name for e in published.entries)
    assert {e.link for e in published.entries if e.state is not InventoryState.PUBLISHED} == {None}


@pytest.mark.parametrize(
    "validation",
    [None, TextValidation(date(2026, 12, 15), "https://example.org/x", "0" * 64)],
)
def test_sin_marca_vigente_no_se_publica(validation: TextValidation | None) -> None:
    with pytest.raises(InventoryTextsNotApprovedError, match="visto bueno del fundador"):
        build_published_inventory(_mixto(), HITO_MUNICIPALITY_CODES, validation)


def test_frases_prohibidas() -> None:
    assert forbidden_text_problems("El ayuntamiento no tiene inventario")
    assert forbidden_text_problems("Incumplimiento")
    assert forbidden_text_problems("del propietario")
    assert not forbidden_text_problems("Inventario de caminos del municipio")
