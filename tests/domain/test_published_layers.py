from pathlib import Path
from typing import get_args

from parcel_intel.domain.published_layers import (
    INDEXED_LAYER_IDS,
    PUBLISHABLE_LAYER_IDS,
    PUBLISHED_AREA_LAYERS,
    PUBLISHED_LAYERS,
    AreaLayerId,
    IndexedLayerId,
    PublishedLayerId,
    is_area_layer,
    is_trail_layer,
)

NOTICE = Path(__file__).resolve().parents[2] / "NOTICE"


def test_catalogo_cerrado_de_dos_capas_sin_catastro() -> None:
    assert set(PUBLISHED_LAYERS) == set(get_args(PublishedLayerId))
    assert set(PUBLISHED_LAYERS) == {"vias_pecuarias", "camino_actual"}
    assert all("catastro" not in spec.source for spec in PUBLISHED_LAYERS.values())
    assert all(layer_id == spec.layer_id for layer_id, spec in PUBLISHED_LAYERS.items())


def test_fuentes_de_cada_capa() -> None:
    assert PUBLISHED_LAYERS["vias_pecuarias"].source == "via_pecuaria_oficial"
    assert PUBLISHED_LAYERS["camino_actual"].source == "ign_red_transporte"


def test_la_atribucion_es_literal_de_notice() -> None:
    notice = NOTICE.read_text(encoding="utf-8")

    for spec in PUBLISHED_LAYERS.values():
        assert f"Atribución: `{spec.attribution}`" in notice or (
            f"Atribución declarada por el servicio: `{spec.attribution}`" in notice
        )


def test_capas_del_indice_son_las_de_trazados_mas_los_indicios() -> None:
    """#94 (ADR 0044): la capa de indicios entra en el índice sin entrar en PUBLISHED_LAYERS.
    #224 (ADR 0067): también las de superficies de PUBLISHED_AREA_LAYERS."""
    assert set(INDEXED_LAYER_IDS) == set(PUBLISHED_LAYERS) | set(PUBLISHED_AREA_LAYERS) | {
        "discrepancias",
        "candidatos",
        "franjas",
        "nomenclator_ngbe",  # #632: capa de puntos de PUBLISHED_POINT_LAYERS
    }
    assert set(INDEXED_LAYER_IDS) == set(get_args(IndexedLayerId))
    assert list(INDEXED_LAYER_IDS) == sorted(INDEXED_LAYER_IDS)


def test_catalogo_de_superficies_y_union_publicable() -> None:
    """#224 y #251 (ADR 0067 y 0072): las capas de superficies, con la atribución literal de
    NOTICE."""
    notice = NOTICE.read_text(encoding="utf-8")

    assert (
        set(PUBLISHED_AREA_LAYERS)
        == set(get_args(AreaLayerId))
        == {
            "montes_utilidad_publica",
            "servidumbre_cauces",
            "planeamiento",  # #401 (ADR 0118)
        }
    )
    spec = PUBLISHED_AREA_LAYERS["montes_utilidad_publica"]
    assert spec.layer_id == "montes_utilidad_publica"
    assert spec.attribution == "CC BY 4.0 Comunidad de Madrid"
    assert spec.notice == "cartografía informativa del catálogo de montes de utilidad pública"
    assert "### Comunidad de Madrid — Montes de utilidad pública (IDEM)" in notice
    section = notice.split("### Comunidad de Madrid — Montes de utilidad pública (IDEM)")[1]
    section = section.split("\n### ")[0]
    assert f"Atribución declarada por el servicio: `{spec.attribution}`" in section
    assert spec.notice in section
    assert PUBLISHABLE_LAYER_IDS == (
        "vias_pecuarias",
        "camino_actual",
        "montes_utilidad_publica",
        "servidumbre_cauces",
        "planeamiento",
        "nomenclator_ngbe",
    )
    assert spec.method is None and spec.card is None  # montes no cambia (#251 CA12)
    assert is_area_layer("montes_utilidad_publica")
    assert not is_area_layer("vias_pecuarias")
    assert is_trail_layer("camino_actual")
    assert not is_trail_layer("montes_utilidad_publica")
