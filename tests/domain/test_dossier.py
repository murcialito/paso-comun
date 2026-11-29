"""Tests unitarios de la entidad `Dossier` y su validación (historia #190).

Usan la fixture sintética de `tests/fixtures/dossier/sintetico.py`."""

import dataclasses
from typing import Any

import pytest

from parcel_intel.domain.dossier import (
    MAX_SHORT_TEXT,
    MAX_SVG_SIDE_PX,
    DossierImageOmission,
    DossierImageSeries,
    DossierImageWindow,
    DossierMap,
    DossierNormativeBlock,
    DossierNormativeCitation,
    InvalidDossierError,
)
from parcel_intel.domain.public_card import WARNING
from tests.fixtures.dossier.sintetico import (
    dossier_sintetico,
    ficha_candidato,
    ficha_discrepancia,
    identificacion_sintetica,
    imagen,
    imagen_1956,
    mapa_sintetico,
    normativa_sintetica,
    provenance_imagen,
    serie_sintetica,
)

_LINE = (((0.0, 0.0), (1.0, 1.0)),)


def test_la_fixture_es_valida_en_todas_sus_formas() -> None:
    dossier_sintetico(
        identification=identificacion_sintetica(map=mapa_sintetico()),
        images=serie_sintetica(),
        normative=normativa_sintetica(),
    )
    dossier_sintetico(card=ficha_discrepancia())
    dossier_sintetico(card=ficha_candidato(False))


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"municipality_code": "2804"}, "código de municipio"),
        ({"municipality_code": "28O43"}, "código de municipio"),
        ({"municipality_name": ""}, "nombre del municipio"),
        ({"municipality_name": "x" * (MAX_SHORT_TEXT + 1)}, "nombre del municipio"),
        ({"public_id": "0" * 15}, "identificador público"),
        ({"public_id": "0" * 16 + "-0"}, "identificador público"),
        ({"public_id": "A" * 16}, "identificador público"),
    ],
)
def test_identificacion_invalida(changes: dict[str, Any], field: str) -> None:
    with pytest.raises(InvalidDossierError) as error:
        identificacion_sintetica(**changes)
    assert error.value.field == field


def test_id_publico_con_sufijo_de_colision_vale() -> None:
    assert identificacion_sintetica(public_id="0" * 16 + "-2").public_id.endswith("-2")
    assert len(identificacion_sintetica(municipality_name="x" * MAX_SHORT_TEXT).municipality_name)


@pytest.mark.parametrize(
    "changes",
    [
        {"width_px": 0},
        {"width_px": MAX_SVG_SIDE_PX + 1},
        {"height_px": True},
        {"lines_px": ()},
        {"lines_px": (((0.0, 0.0),),)},
        {"lines_px": (((0.0, 0.0), (float("inf"), 1.0)),)},
        {"scale_bar_px": 0.0},
        {"scale_bar_px": float("nan")},
        {"scale_bar_m": 0},
        {"scale_bar_m": 1.5},
    ],
)
def test_mapa_invalido(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidDossierError):
        dataclasses.replace(mapa_sintetico(), **changes)


def test_mapa_en_el_limite_vale() -> None:
    DossierMap(MAX_SVG_SIDE_PX, 1, _LINE, 0.1, 1)


@pytest.mark.parametrize(
    "changes",
    [
        {"alt_text": " "},
        {"alt_text": "x" * (MAX_SHORT_TEXT + 1)},
        {"period": ""},
        {"period_start": True},
        {"period_start": 0},
        {"provenance": provenance_imagen(source=" ")},
        {"provenance": provenance_imagen(url="")},
    ],
)
def test_imagen_invalida(changes: dict[str, Any]) -> None:
    with pytest.raises(InvalidDossierError):
        imagen(**changes)


def test_imagen_jpeg_valida() -> None:
    assert imagen_1956().mime_type == "image/jpeg"


def test_vista_sin_imagenes_ni_omisiones_falla() -> None:
    with pytest.raises(InvalidDossierError, match="sin imágenes ni omisiones"):
        DossierImageWindow(10, 10, _LINE, (), ())


def test_vista_solo_con_omisiones_vale() -> None:
    DossierImageWindow(10, 10, _LINE, (), (DossierImageOmission("1975", "sin cobertura"),))


def test_vista_con_trazo_de_dos_partes_valida_cada_parte() -> None:
    with pytest.raises(InvalidDossierError) as error:
        DossierImageWindow(10, 10, (*_LINE, ((1.0, 1.0),)), (imagen(),), ())
    assert error.value.field == "vista: trazo, parte 2"


def test_omision_y_notas_vacias_fallan() -> None:
    with pytest.raises(InvalidDossierError):
        DossierImageOmission("1975", " ")
    window = DossierImageWindow(10, 10, _LINE, (imagen(),), ())
    with pytest.raises(InvalidDossierError):
        DossierImageSeries((window,), notes=("",))
    with pytest.raises(InvalidDossierError):
        DossierImageSeries(())


def test_normativa_invalida() -> None:
    with pytest.raises(InvalidDossierError):
        DossierNormativeCitation("x" * (MAX_SHORT_TEXT + 1), "literal", ("fuente",))
    with pytest.raises(InvalidDossierError):
        DossierNormativeCitation("Artículo 1", "literal", ())
    with pytest.raises(InvalidDossierError):
        DossierNormativeCitation("Artículo 1", "literal", ("fuente", " "))
    with pytest.raises(InvalidDossierError):
        DossierNormativeBlock("intro", ())
    with pytest.raises(InvalidDossierError):
        DossierNormativeBlock(" ", normativa_sintetica().citations)


def test_ficha_con_aviso_cambiado_falla() -> None:
    card = dataclasses.replace(ficha_candidato(True), warning="Otro aviso. " + WARNING)
    with pytest.raises(InvalidDossierError, match="aviso validado"):
        dossier_sintetico(card=card)


def test_ficha_con_fuente_incompleta_falla() -> None:
    card = ficha_discrepancia()
    broken = dataclasses.replace(card.sources[0], attribution=" ")
    with pytest.raises(InvalidDossierError) as error:
        dossier_sintetico(card=dataclasses.replace(card, sources=(broken,)))
    assert error.value.field == "ficha: fuente 1: atribución"


def test_ficha_de_otro_tipo_falla() -> None:
    with pytest.raises(InvalidDossierError, match="ficha"):
        dossier_sintetico(card="no es una ficha")


# --- Ficha de inventario (historia #289) -------------------------------------------
def test_invalid_dossier_error_es_el_mismo_objeto_que_en_dossier_validation() -> None:
    from parcel_intel.domain import dossier, dossier_validation

    assert dossier.InvalidDossierError is dossier_validation.InvalidDossierError
    assert dossier.MAX_SHORT_TEXT is dossier_validation.MAX_SHORT_TEXT
    assert str(dossier_validation.InvalidDossierError("campo", "motivo")) == (
        "dossier: campo: motivo"
    )


def test_inventario_solo_con_ficha_de_tramo_y_codigo_del_municipio() -> None:
    from tests.fixtures.dossier.sintetico import inventario_completo, inventario_minimo

    assert dossier_sintetico(inventory=inventario_completo()).inventory is not None
    assert dossier_sintetico().inventory is None
    with pytest.raises(InvalidDossierError, match="solo para la ficha de un tramo"):
        dossier_sintetico(card=ficha_discrepancia(), inventory=inventario_minimo())
    with pytest.raises(InvalidDossierError, match="no es un InventorySheet"):
        dossier_sintetico(inventory=object())
    # Un municipio sin prefijo fijado no admite código, aunque tenga buena forma.
    with pytest.raises(InvalidDossierError, match="el municipio no tiene prefijo fijado"):
        dossier_sintetico(
            identification=identificacion_sintetica(municipality_code="28013"),
            inventory=inventario_completo(),
        )
    # Sin código, cualquier municipio vale.
    assert dossier_sintetico(
        identification=identificacion_sintetica(municipality_code="28013"),
        inventory=inventario_minimo(),
    )
