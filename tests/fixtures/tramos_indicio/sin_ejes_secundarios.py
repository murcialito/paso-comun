"""Vías SINTÉTICAS sin ejes secundarios para la regresión de la historia #904 (CA3).

Ninguna geometría es real (EPSG:25830, X ≈ 460 000). Cada vía cubre un caso de #458, #793 y
#843: franja en L, franja recta con un indicio `AUSENTE_EN_FUENTE` (anillo que arranca a
mitad), un `SOLAPE` con sus dos bordes, un trozo lejos del eje, dos partes encadenadas, un
grupo descartado por corto, un trozo que toca dos tramos y una vía fuera del municipio.

`sin_ejes_secundarios_main.json` es la salida de `tramos-indicio` de estos casos con el código
de `main` antes de #904 (`eje_franja_voronoi@1`). Se generó con `golden_text()` y no se
regenera: es el oráculo de que la historia no cambia nada de las vías sin ejes secundarios.
"""

from pathlib import Path

from parcel_intel.adapters.indicio_stretch_files.json_writer import report_to_json_text
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from tests.fixtures.tramos_indicio import sinteticos as syn

GOLDEN = Path(__file__).with_name("sin_ejes_secundarios_main.json")

X, Y = syn.X, syn.Y


def _id(n: int) -> str:
    return f"{n:016x}"


def report() -> MunicipalIndicioStretchReport:
    x, y = X, Y
    l_axis = ((x, y), (x + 800.0, y), (x + 800.0, y + 600.0))
    straight_axis = ((x, y - 1000.0), (x + 1000.0, y - 1000.0), (x + 2000.0, y - 1000.0))
    straight = syn.strip_along(straight_axis, 10.0)
    rotated = syn.rotate_ring(straight, 1)
    yb = y - 1000.0
    first = syn.strip_along(((x, y - 2000.0), (x + 800.0, y - 2000.0)), 10.0)
    near = syn.strip_along(((x + 1000.0, y - 2000.0), (x + 1800.0, y - 2000.0)), 10.0)
    short = syn.strip_along(((x, y - 3000.0), (x + 1500.0, y - 3000.0)), 10.0)
    outside = syn.strip_along(((x, y + 3000.0), (x + 1000.0, y + 3000.0)), 10.0)
    yc = y - 3000.0
    records = (
        syn.record(_id(1), syn.lines(l_axis), "2804391"),
        syn.record(_id(2), Geometry((rotated,), 25830), "2804392"),
        syn.record(
            _id(3),
            syn.lines(
                ((x + 200.0, yb - 5.0), (x + 800.0, yb - 5.0)),
                ((x + 200.0, yb + 5.0), (x + 800.0, yb + 5.0)),
            ),
            "2804392",
            kind="SOLAPE",
        ),
        syn.record(
            _id(4),
            syn.lines(
                ((x + 100.0, yb), (x + 400.0, yb)),
                ((x + 100.0, yb + 200.0), (x + 400.0, yb + 200.0)),
                ((x + 1000.0, yb), (x + 1300.0, yb)),
                (
                    (x + 200.0, yb + 2.0),
                    (x + 400.0, yb + 2.0),
                    (x + 400.0, yb + 100.0),
                    (x + 1100.0, yb + 100.0),
                    (x + 1100.0, yb + 2.0),
                    (x + 1250.0, yb + 2.0),
                ),
            ),
            "2804392",
            kind="DESPLAZAMIENTO",
        ),
        syn.record(
            _id(5),
            syn.lines(((x + 100.0, y - 2000.0), (x + 1700.0, y - 2000.0))),
            "2804393",
        ),
        syn.record(_id(6), syn.lines(((x + 700.0, yc), (x + 706.0, yc))), "2804394"),
        syn.record(
            _id(7),
            syn.lines(((x + 100.0, yc), (x + 400.0, yc)), ((x + 900.0, yc), (x + 905.0, yc))),
            "2804394",
            kind="SOLAPE",
        ),
        syn.record(
            _id(8), syn.lines(((x + 100.0, y + 3000.0), (x + 900.0, y + 3000.0))), "2804395"
        ),
    )
    uc, _ = syn.use_case(
        syn.report(*records),
        syn.FakeLayers(
            syn.layer(
                syn.trail("2804391", [syn.strip_along(l_axis, 10.0)]),
                syn.trail("2804392", [straight]),
                syn.trail("2804393", [first, near]),
                syn.trail("2804394", [short]),
                syn.trail("2804395", [outside]),
            )
        ),
    )
    result = uc.execute(syn.INE)
    assert result is not None
    return result


def golden_text() -> str:
    return report_to_json_text(report())
