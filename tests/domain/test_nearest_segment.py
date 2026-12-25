from parcel_intel.domain.geometry import MultiLineGeometry, nearest_segment


def test_nearest_segment_elige_el_mas_cercano_y_el_primero_en_empate() -> None:
    shape = MultiLineGeometry(
        lines=(((0.0, 0.0), (10.0, 0.0)), ((0.0, 4.0), (10.0, 4.0))), srid=25830
    )
    assert nearest_segment((5.0, 1.0), shape) == ((0.0, 0.0), (10.0, 0.0))
    assert nearest_segment((5.0, 3.0), shape) == ((0.0, 4.0), (10.0, 4.0))
    assert nearest_segment((5.0, 2.0), shape) == ((0.0, 0.0), (10.0, 0.0))


def test_nearest_segment_sin_segmentos_es_none() -> None:
    assert (
        nearest_segment((0.0, 0.0), MultiLineGeometry(lines=(((0.0, 0.0),),), srid=25830)) is None
    )
