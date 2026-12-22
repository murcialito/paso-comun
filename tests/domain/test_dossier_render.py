"""Tests unitarios de la plantilla del dossier (historia #190), con la fixture sintética."""

import dataclasses
import re

from parcel_intel.domain.dossier import DOSSIER_MAX_BYTES, DossierImageSeries, DossierImageWindow
from parcel_intel.domain.dossier_render import (
    DOSSIER_CSS,
    INVENTORY_CSS,
    evidence_section,
    identification_section,
    inventory_section,
    render_dossier,
)
from tests.fixtures.dossier.sintetico import (
    dossier_sintetico,
    identificacion_sintetica,
    imagen,
    inventario_completo,
    inventario_minimo,
    mapa_sintetico,
    serie_sintetica,
)


def _window(points: tuple[tuple[float, float], ...]) -> DossierImageWindow:
    return DossierImageWindow(10, 10, (points,), (imagen(),), ())


def test_coordenadas_negativas_y_cero_negativo() -> None:
    series = DossierImageSeries((_window(((-0.04, -3.26), (2.0, 5.0))),))
    document = render_dossier(dossier_sintetico(images=series))
    assert 'points="0.0,-3.3 2.0,5.0"' in document
    assert "-0.0" not in document


def test_resolucion_con_coma_decimal() -> None:
    series = DossierImageSeries((_window(((0.0, 0.0), (1.0, 1.0))),))
    document = render_dossier(dossier_sintetico(images=series))
    assert "<dd>0,25 m por píxel</dd>" in document
    whole = DossierImageSeries(
        (DossierImageWindow(10, 10, (((0.0, 0.0), (1.0, 1.0)),), (imagen(resolution_m=1.0),), ()),)
    )
    assert "<dd>1 m por píxel</dd>" in render_dossier(dossier_sintetico(images=whole))


def test_mapa_con_barra_de_escala_y_un_trazo_por_parte() -> None:
    document = render_dossier(
        dossier_sintetico(identification=identificacion_sintetica(map=mapa_sintetico()))
    )
    figure = re.search(r'<figure class="mapa">(.*?)</figure>', document, re.DOTALL)
    assert figure is not None
    assert figure.group(1).count('<polyline class="trazo"') == 2
    assert '<line class="escala" x1="10.0" y1="290.0" x2="90.0" y2="290.0"/>' in figure.group(1)
    assert '<text x="10.0" y="284.0">100 m</text>' in figure.group(1)
    assert "<figcaption>Trazado del tramo a verificar</figcaption>" in figure.group(1)


def test_sin_mapa_no_hay_figura_ni_texto_de_ausencia() -> None:
    document = render_dossier(dossier_sintetico())
    assert '<figure class="mapa">' not in document
    assert "<svg" not in document


def test_tope_inclusivo() -> None:
    base = render_dossier(dossier_sintetico())
    assert len(base.encode("utf-8")) < DOSSIER_MAX_BYTES


def test_css_imprimible_sin_reglas_de_ocultacion() -> None:
    assert "@page { size: A4; margin: 15mm; }" in DOSSIER_CSS
    assert "@media print" in DOSSIER_CSS
    assert "break-inside: avoid" in DOSSIER_CSS


def test_titulo_con_etiqueta_e_id_publico() -> None:
    dossier = dossier_sintetico()
    document = render_dossier(dossier)
    expected = (
        f"<title>Paso Común · {dossier.card.label} · {dossier.identification.public_id}</title>"
    )
    assert expected in document


def test_la_fecha_de_generacion_no_depende_del_reloj() -> None:
    from datetime import date

    a = render_dossier(dossier_sintetico(generated_on=date(2030, 1, 9)))
    assert a.count('<time datetime="2030-01-09">09/01/2030</time>') == 2
    assert dataclasses.replace(dossier_sintetico()).generated_on == date(2026, 11, 28)


# --- Ficha de inventario (historia #289) -------------------------------------------
def _ids(document: str) -> list[str]:
    return re.findall(r'<section id="([a-z]+)"', document)


def test_orden_de_secciones_con_y_sin_inventario() -> None:
    without = render_dossier(dossier_sintetico())
    assert _ids(without) == ["identificacion", "ficha", "imagenes", "aviso", "procedencia"]
    with_sheet = render_dossier(dossier_sintetico(inventory=inventario_minimo()))
    assert _ids(with_sheet) == [
        "identificacion",
        "ficha",
        "inventario",
        "imagenes",
        "aviso",
        "procedencia",
    ]


def test_css_del_inventario_solo_con_ficha() -> None:
    without = render_dossier(dossier_sintetico())
    assert INVENTORY_CSS not in without
    assert f"<style>\n{DOSSIER_CSS}\n</style>" in without
    with_sheet = render_dossier(dossier_sintetico(inventory=inventario_minimo()))
    assert f"<style>\n{DOSSIER_CSS}\n{INVENTORY_CSS}\n</style>" in with_sheet
    assert "url(" not in INVENTORY_CSS and "@import" not in INVENTORY_CSS
    assert ".casilla { break-inside: avoid; }" in INVENTORY_CSS


def test_casillas_y_leyenda() -> None:
    document = render_dossier(dossier_sintetico(inventory=inventario_minimo()))
    assert document.count('<dd class="casilla">') == 10
    assert document.count('<p class="leyenda">a rellenar tras la visita</p>') == 1


def test_fotografia_aerea_con_y_sin_serie() -> None:
    with_series = render_dossier(
        dossier_sintetico(images=serie_sintetica(), inventory=inventario_completo())
    )
    assert "<p>Las imágenes del tramo están en la sección «Serie de imágenes» de este" in (
        with_series
    )
    no_series = render_dossier(dossier_sintetico(inventory=inventario_completo()))
    section = re.search(r'<section id="inventario">(.*?)</section>', no_series, re.DOTALL)
    assert section is not None
    assert "<p>Este documento no incluye serie de imágenes del tramo.</p>" in section.group(1)
    # La imagen no se duplica: una sola aparición del data URI por imagen de la serie.
    total = sum(len(w.images) for w in serie_sintetica().windows)
    assert with_series.count("data:image/") == total


def test_documentacion_repite_fuentes_sin_url() -> None:
    dossier = dossier_sintetico(inventory=inventario_minimo())
    document = render_dossier(dossier)
    section = re.search(r'<section id="inventario">(.*?)</section>', document, re.DOTALL)
    assert section is not None
    for source in dossier.card.sources:
        assert source.url not in section.group(1)
        assert source.source in section.group(1)


def test_secciones_publicas_con_prefijo_y_titulo_571() -> None:
    """#571: con prefijo y otro nivel de título cambian solo los ids y el título; con los
    valores por defecto, lo mismo que dentro de `render_dossier`."""
    dossier = dossier_sintetico(
        identification=identificacion_sintetica(map=mapa_sintetico()),
        inventory=inventario_completo(),
    )
    document = render_dossier(dossier)
    sheet = dossier.inventory
    assert sheet is not None
    for section in (
        identification_section(dossier),
        evidence_section(dossier),
        inventory_section(dossier, sheet),
    ):
        assert "\n".join(section) in document
    prefixed = "\n".join(identification_section(dossier, "t2-", "h3"))
    assert prefixed.startswith('<section id="t2-identificacion">\n<h3>')
    aerial = "\n".join(inventory_section(dossier, sheet, "t2-", "h3", aerial_text="Otro texto."))
    assert "<p>Otro texto.</p>" in aerial and 'id="t2-inventario"' in aerial
