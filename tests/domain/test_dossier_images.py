"""Funciones puras de `domain/dossier_images.py` (historia #193)."""

import pytest

from parcel_intel.domain.dossier import InvalidDossierError
from parcel_intel.domain.dossier_images import build_dossier_map, image_mime_of
from parcel_intel.domain.geometry import MultiLineGeometry


def _stretch(*parts: tuple[tuple[float, float], ...], srid: int = 25830) -> MultiLineGeometry:
    return MultiLineGeometry(lines=parts, srid=srid)


def test_mapa_proyecta_con_margen_y_eje_y_hacia_abajo() -> None:
    mapa = build_dossier_map(_stretch(((1000.0, 2000.0), (1100.0, 2100.0))))
    assert (mapa.width_px, mapa.height_px) == (480, 480)
    assert mapa.lines_px == (((24.0, 456.0), (456.0, 24.0)),)


def test_mapa_es_determinista_y_la_barra_es_redonda() -> None:
    stretch = _stretch(((0.0, 0.0), (300.0, 0.0)), ((310.0, 5.0), (420.0, 50.0)))
    assert build_dossier_map(stretch) == build_dossier_map(stretch)
    mapa = build_dossier_map(stretch)
    assert str(mapa.scale_bar_m)[0] in "125" and set(str(mapa.scale_bar_m)[1:]) <= {"0"}
    assert mapa.scale_bar_px <= (mapa.width_px - 48) * 0.4 + 0.1


def test_mapa_con_tramo_diminuto_tiene_barra_de_un_metro() -> None:
    mapa = build_dossier_map(_stretch(((0.0, 0.0), (0.5, 0.0))))
    assert mapa.scale_bar_m == 1


def test_mapa_ignora_partes_de_un_punto_y_rechaza_lo_no_medible() -> None:
    mapa = build_dossier_map(_stretch(((0.0, 0.0),), ((0.0, 0.0), (10.0, 0.0))))
    assert len(mapa.lines_px) == 1
    with pytest.raises(InvalidDossierError):
        build_dossier_map(_stretch(((0.0, 0.0),)))


def test_mapa_exige_epsg_25830() -> None:
    with pytest.raises(InvalidDossierError, match="EPSG:25830"):
        build_dossier_map(_stretch(((0.0, 0.0), (1.0, 1.0)), srid=4326))


@pytest.mark.parametrize(
    ("content", "mime"),
    [
        (b"\xff\xd8\xff\xe0resto", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\nresto", "image/png"),
    ],
)
def test_el_mime_sale_de_la_firma(content: bytes, mime: str) -> None:
    assert image_mime_of(content) == mime


@pytest.mark.parametrize("content", [b"", b"GIF89a", b"<html>", b"\x89PNG"])
def test_sin_firma_conocida_falla_sin_suponer_jpeg(content: bytes) -> None:
    with pytest.raises(InvalidDossierError, match="JPEG ni PNG"):
        image_mime_of(content)
