"""Oráculo de CA8 de la historia #241 (ADR 0071): script INDEPENDIENTE del código evaluado.

Solo usa `shapely` y la fixture `sigpac_sintetico.py`; no importa
`domain/strip_occupation.py` ni el adapter `ShapelyEnclosureCover`. La regla «lo solapado,
al primero por registro» se hace aquí de otra forma: cada recinto aporta lo suyo menos la
unión (`unary_union`) de **todos** los anteriores, en vez de ir acumulando lo cubierto.

Imprime una fila por pieza con área, fracciones (agrícola, no agrícola, sin clasificar, sin
recinto), resultado y banda. Sus valores se copian como literales en el ADR y en
`tests/acceptance/test_historia_241.py`; el test no ejecuta este script.

Uso: `uv run python tests/fixtures/ocupacion/oraculo_shapely.py`
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shapely import unary_union  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from tests.fixtures.ocupacion.sigpac_sintetico import (  # noqa: E402
    colmenar_pieces,
    synthetic_records,
)

AGRI = {"TA", "OV", "VI", "FY", "FS", "TH", "VO", "VF", "OF", "FV", "FL", "IV"}
NON_AGRI = {"PR", "PS", "PA", "FO", "CA", "IM", "ED", "ZU", "AG"}


def main() -> None:
    pieces = colmenar_pieces()
    records = synthetic_records(pieces)
    shapes = [
        unary_union([Polygon(exterior, holes) for exterior, holes in r.parts]) for r in records
    ]
    print("pieza|area_m2|agricola|no_agricola|sin_clasificar|sin_recinto|resultado|confianza")
    for index, geometry in enumerate(pieces):
        strip = unary_union([Polygon(ring) for ring in geometry.rings])
        area = strip.area
        sums = {"a": 0.0, "n": 0.0, "u": 0.0}
        for k, (record, shape) in enumerate(zip(records, shapes, strict=True)):
            if not shape.intersects(strip):
                continue
            own = shape.intersection(strip)
            previous = [s for s in shapes[:k] if s.intersects(own)]
            if previous:
                own = own.difference(unary_union(previous))
            key = "a" if record.use in AGRI else "n" if record.use in NON_AGRI else "u"
            sums[key] += own.area
        if area < 500.0:
            print(f"{index}|{area:.4f}|-|-|-|-|no_evaluable|-")
            continue
        a, n, u = (sums[k] / area for k in "anu")
        rest = 1.0 - a - n - u
        outcome = "indicio" if a >= 0.5 else "sin_indicio"
        band = "-" if a < 0.5 else "alta" if a >= 0.8 else "media" if a >= 0.65 else "baja"
        print(f"{index}|{area:.4f}|{a:.6f}|{n:.6f}|{u:.6f}|{rest:.6f}|{outcome}|{band}")


if __name__ == "__main__":
    main()
