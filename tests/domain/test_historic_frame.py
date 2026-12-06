"""Dominio de los fotogramas históricos de la Fototeca (historia #626)."""

import pytest

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHTS,
    FrameFootprint,
    InvalidFrameFootprintError,
    InvalidFrameUrlError,
    frame_server_path,
    frame_window,
    frame_year,
    select_frame,
    window_center,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow

INTER = FRAME_FLIGHTS["interministerial"]
NACIONAL = FRAME_FLIGHTS["nacional"]
URL_I = "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw"
URL_N = (
    "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/A-0005_0606_00K_0002_cog.tif"
)


def _stretch(*points: tuple[float, float]) -> MultiLineGeometry:
    return MultiLineGeometry((tuple(points),), 25830)


def _frame(code: str, bbox: tuple[float, float, float, float]) -> FrameFootprint:
    flight = INTER if code.startswith("A-0004") else NACIONAL
    return FrameFootprint(
        frame_code=code,
        flight_code=flight.code,
        date_text="07/1977" if flight is INTER else "29/06/1984",
        year=1977 if flight is INTER else 1984,
        download_url=URL_I if flight is INTER else URL_N,
        bbox_25830=bbox,
    )


def test_ventana_minima_de_512_m_a_medio_metro() -> None:
    window = frame_window(_stretch((460000.0, 4436000.0), (460100.0, 4436000.0)))
    assert window == OrthophotoWindow(459794, 4435744, 460306, 4436256, 25830, 1024, 1024)


def test_ventana_sube_el_lado_a_multiplos_de_64() -> None:
    window = frame_window(_stretch((460000.0, 4436000.0), (460760.0, 4436000.0)))
    assert window is not None
    assert window.max_x - window.min_x == 1216  # 760 + 400 = 1160 -> 1216
    assert window.width_px == window.height_px == 2432


def test_tramo_demasiado_largo_no_tiene_ventana() -> None:
    assert frame_window(_stretch((460000.0, 4436000.0), (461200.0, 4436000.0))) is None
    # 1.136 m + 400 = 1.536: cabe justo; 1.137 m ya no.
    assert frame_window(_stretch((460000.0, 4436000.0), (461136.0, 4436000.0))) is not None
    assert frame_window(_stretch((460000.0, 4436000.0), (461137.0, 4436000.0))) is None


def test_centro_de_ventana_redondeado_al_metro() -> None:
    window = frame_window(_stretch((460000.2, 4436000.0), (460100.1, 4436001.0)))
    assert window is not None
    assert (window.min_x + window.max_x) % 2 == 0
    assert window_center(window)[0] == 460050.0  # 460050.15 -> 460050


def test_tramo_sin_lineas_validas_falla() -> None:
    with pytest.raises(ValueError):
        frame_window(MultiLineGeometry((((1.0, 1.0),),), 25830))


def test_ruta_del_servidor_valida() -> None:
    assert frame_server_path(INTER, URL_I) == (
        "/var/www/apps/fototeca/data/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/"
        "A-0004_0606_00D_0004.ecw"
    )
    assert frame_server_path(NACIONAL, URL_N.replace("http:", "https:")).endswith("_cog.tif")


@pytest.mark.parametrize(
    "url",
    [
        "http://evil.example/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw",
        "http://ftpcdd.cnig.es.evil.example/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw",
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_Nacional/HUSO_30/A-0004_0606_00D_0004.ecw",
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/../x/A-0004_0606_00D_0004.ecw",
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.tif",
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0005_0606_00D_0004.ecw",
        "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw?x=1",
        "W:\\Vuelos_Historicos\\Vuelo_interministerial\\HUSO_30\\A-0004_0606_00D_0004.ecw",
        "",
    ],
)
def test_ruta_fuera_de_lista_no_repite_el_valor(url: str) -> None:
    with pytest.raises(InvalidFrameUrlError) as error:
        frame_server_path(INTER, url)
    assert url not in str(error.value) or url == ""


def test_anio_dentro_del_periodo_del_vuelo() -> None:
    assert frame_year(INTER, "07/1977") == 1977
    assert frame_year(NACIONAL, "29/06/1984") == 1984
    with pytest.raises(InvalidFrameFootprintError):
        frame_year(NACIONAL, "07/1977")  # el Nacional empieza en 1981
    with pytest.raises(InvalidFrameFootprintError):
        frame_year(INTER, "1977")


def test_huella_con_codigo_o_fecha_mal_formados_falla() -> None:
    with pytest.raises(InvalidFrameFootprintError):
        FrameFootprint("A-0004_xx", "A-0004", "07/1977", 1977, URL_I, (0, 0, 1, 1))
    with pytest.raises(InvalidFrameFootprintError):
        FrameFootprint("A-0004_0606_00D_0004", "A-0005", "07/1977", 1977, URL_I, (0, 0, 1, 1))
    with pytest.raises(InvalidFrameFootprintError):
        FrameFootprint("A-0004_0606_00D_0004", "A-0004", "1977", 1977, URL_I, (0, 0, 1, 1))
    with pytest.raises(InvalidFrameFootprintError):
        FrameFootprint("A-0004_0606_00D_0004", "A-0004", "07/1977", 1977, URL_I, (0, 0, 0, 1))


WINDOW = OrthophotoWindow(1000, 1000, 1512, 1512, 25830, 1024, 1024)


def test_seleccion_exige_la_ventana_dentro_de_la_huella_recortada_un_12_por_ciento() -> None:
    # Huella de 1.000 m de lado: el recorte del 12 % deja [120, 880] relativo a su origen.
    inside = _frame("A-0004_0606_00D_0005", (500.0, 500.0, 2000.0, 2000.0))
    # A 100 m del borde: la ventana entra en la huella pero no en la huella recortada.
    edge = _frame("A-0004_0606_00D_0004", (950.0, 500.0, 2000.0, 2000.0))
    assert select_frame(INTER, WINDOW, [edge, inside]) == inside
    assert select_frame(INTER, WINDOW, [edge]) is None


def test_seleccion_elige_el_centro_mas_cercano_y_filtra_el_vuelo() -> None:
    # Centro de la ventana: (1256, 1256).
    near = _frame("A-0004_0606_00D_0006", (-500.0, -500.0, 2500.0, 2500.0))  # centro 1000,1000
    far = _frame("A-0004_0606_00D_0005", (-1000.0, -500.0, 3000.0, 2500.0))  # centro 1000,1000
    nearer = _frame("A-0004_0606_00D_0007", (-300.0, -300.0, 2800.0, 2800.0))  # centro 1250
    other_flight = _frame("A-0005_0606_00K_0002", (900.0, 900.0, 1600.0, 1600.0))
    assert select_frame(INTER, WINDOW, [near, other_flight, far, nearer]) == nearer
    assert select_frame(NACIONAL, WINDOW, [nearer, far, near]) is None
    assert select_frame(NACIONAL, WINDOW, [nearer, other_flight]) == other_flight


def test_empate_de_distancia_lo_gana_el_codigo_menor() -> None:
    a = _frame("A-0004_0606_00D_0009", (-500.0, -500.0, 2500.0, 2500.0))
    b = _frame("A-0004_0606_00D_0008", (-500.0, -500.0, 2500.0, 2500.0))
    assert select_frame(INTER, WINDOW, [a, b]) == b
    assert select_frame(INTER, WINDOW, [b, a]) == b
