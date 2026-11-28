"""Tests unitarios de la plantilla del dossier (historia #190), con la fixture sintética."""

import dataclasses
import re

from parcel_intel.domain.dossier import DOSSIER_MAX_BYTES, DossierImageSeries, DossierImageWindow
from parcel_intel.domain.dossier_render import DOSSIER_CSS, render_dossier
from tests.fixtures.dossier.sintetico import (
    dossier_sintetico,
    identificacion_sintetica,
    imagen,
    mapa_sintetico,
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
