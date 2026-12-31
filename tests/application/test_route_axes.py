"""`element_axis` (historia #1148, ADR 0184): el eje de un elemento de la IDEM, común a
`tramos-indicio` y `publicar-vias`. Datos SINTÉTICOS."""

from parcel_intel.application.route_axes import element_axis
from parcel_intel.domain.strip_axis import AXIS_DENSIFY_STEP_M, AxisFailure, StripAxis, strip_axis
from tests.fixtures.tramos_indicio import con_ejes_secundarios as oracle


def test_mismo_eje_que_strip_axis_con_el_esqueleto_de_cada_anillo() -> None:
    skeleton, layers, _ = oracle.scenario()
    [layer] = layers._layers.values()
    for trail in layer.trails:
        source = trail.source
        parts = [
            (ring, skeleton.skeleton(ring, AXIS_DENSIFY_STEP_M)) for ring in source.geometry.rings
        ]
        expected = strip_axis(f"vp-{source.trail_code}", source.length_m, parts)
        assert element_axis(source, skeleton) == expected
        assert isinstance(expected, StripAxis)


class _Unavailable:
    def skeleton(self, part: object, step_m: float) -> tuple[()]:
        from parcel_intel.ports.errors import StripSkeletonUnavailableError

        raise StripSkeletonUnavailableError


def test_sin_esqueleto_es_esqueleto_no_disponible() -> None:
    _, layers, _ = oracle.scenario()
    [layer] = layers._layers.values()
    axis = element_axis(layer.trails[0].source, _Unavailable())
    assert axis == AxisFailure("vp-2804396", "esqueleto_no_disponible")
