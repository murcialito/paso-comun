"""Ayudas SINTÉTICAS para los tests de #1024: tramos revisables y publicados inventados.

Ningún id, coordenada ni nombre es real. Los tramos se dibujan en metros sobre un meridiano para
poder medir a mano: 1 m de norte son ~1/111 200 grados de latitud (la proyección a EPSG:25830
cambia la escala menos de 0,1 %).
"""

import copy
from collections.abc import Sequence
from typing import Any

from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    PublishedIndicioFile,
    ReviewableIndicio,
)
from tests.fixtures.backoffice_indicios.generar import INE, discrepancias_document

METRES_PER_DEGREE = 111_200.0
LON0, LAT0 = -3.3800, 40.1000


def tramo_id(n: int) -> str:
    return f"{n:016x}"


def metric_line(y0: float, y1: float, x: float = 0.0, srid: int = 25830) -> MultiLineGeometry:
    """Una línea norte-sur en metros, de `y0` a `y1`, `x` m al este."""
    return MultiLineGeometry(lines=(((x, y0), (x, y1)),), srid=srid)


def reviewable(
    n: int,
    via: str | None = "vp-0000001",
    counterparts: Sequence[str] = ("Catastro",),
    polygons: bool = False,
) -> ReviewableIndicio:
    identifier = tramo_id(n)
    feature = PublishedIndicioFeature(identifier=identifier, geometry=None, properties={})
    return ReviewableIndicio(
        municipality_code=INE,
        tramo_id=identifier,
        indicio=tramo_id(900 + n),
        lines=(),
        polygons=(object(),) if polygons else (),
        kind="solape_parcial",
        confidence="media",
        criterion="x",
        evidence=(
            ("sujeto", "IDEM", "1998"),
            *(("contraparte", origin, "2023") for origin in counterparts),
        ),
        stretch={"estado": "con_eje", "via": via},
        convergence_method="m",
        convergence_criterion="c",
        convergence_rows=(),
        legal_status=None,
        images=(),
        feature=feature,
    )


def published_line(y0: float, y1: float, x: float = 0.0) -> dict[str, object]:
    return {
        "type": "LineString",
        "coordinates": [
            [LON0 + x / (METRES_PER_DEGREE * 0.7634), LAT0 + y0 / METRES_PER_DEGREE],
            [LON0 + x / (METRES_PER_DEGREE * 0.7634), LAT0 + y1 / METRES_PER_DEGREE],
        ],
    }


def contained_document(
    counterpart_short: str = "Catastro",
    counterpart_long: str = "IGN",
    short: tuple[float, float] = (50.0, 350.0),
    long: tuple[float, float] = (0.0, 400.0),
    via: str = "vp-2804301",
    extra: int = 0,
) -> dict[str, object]:
    """El publicado sintético con DOS tramos (ids `…01` y `…02`) de la misma vía: el largo con
    contraparte `counterpart_long` y el corto con `counterpart_short`, más `extra` tramos de la
    misma vía (a 5 km, ajenos). Reutiliza las propiedades de la fixture de #563."""
    document: Any = copy.deepcopy(discrepancias_document())
    base = document["features"][0]

    def feature(n: int, geometry: dict[str, object], counterpart: str, y: float) -> dict[str, Any]:
        found = copy.deepcopy(base)
        found["id"] = tramo_id(n)
        found["geometry"] = geometry
        properties = found["properties"]
        properties["indicio"] = tramo_id(900 + n)
        properties["tramo"]["via"] = via
        properties["tramo"]["longitud_m"] = round(abs(y))
        properties.pop("estado_juridico", None)
        properties["evidencia"][1]["origen"] = counterpart
        return found  # type: ignore[no-any-return]

    document["features"] = [
        feature(1, published_line(*long), counterpart_long, long[1] - long[0]),
        feature(2, published_line(*short), counterpart_short, short[1] - short[0]),
        *(
            feature(3 + k, published_line(5000.0 * (k + 1), 5000.0 * (k + 1) + 100.0), "Otro", 100)
            for k in range(extra)
        ),
    ]
    return document  # type: ignore[no-any-return]


def published_file_of(document: dict[str, Any]) -> PublishedIndicioFile:
    return PublishedIndicioFile(
        municipality_code=INE,
        municipality_name="Colmenar de Oreja",
        format="indicios_por_tramo@1",
        notice="",
        attribution=(),
        provenance={},
        features=tuple(
            PublishedIndicioFeature(f["id"], f["geometry"], f["properties"])
            for f in document["features"]
        ),
    )
