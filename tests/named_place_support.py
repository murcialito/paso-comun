"""Dobles y constructores comunes de las pruebas de la capa del NGBE (historia #631)."""

from collections.abc import Sequence
from datetime import date

from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.geometry import BBox, Geometry, MultiLineGeometry, TrailShape
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.named_place import (
    NAMED_PLACE_LICENSE,
    NamedPlaceDownload,
    NamedPlaceRecord,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.errors import TrailLayerUnavailableError

D1 = date(2026, 12, 5)
INE = "28043"
HIDRONIMO = ("5.5", "Hidrónimo puntual")
CONSTRUCCION = ("2.2.1", "Construcción/instalación abierta")

# Término sintético de 2 km × 2 km que contiene el punto real 2119007 (469709, 4439348).
BOUNDARY_RING = (
    (468800.0, 4438400.0),
    (470800.0, 4438400.0),
    (470800.0, 4440400.0),
    (468800.0, 4440400.0),
    (468800.0, 4438400.0),
)
TRAIL_Y = 4439000.0
"""Un camino horizontal sintético: la línea y = 4439000 entre x = 468900 y 470700."""


def boundary(ine: str = INE) -> MunicipalBoundary:
    return MunicipalBoundary(
        ine_code=ine,
        name="Colmenar de Oreja",
        geometry=Geometry(rings=(BOUNDARY_RING,), srid=25830),
        provenance=Provenance("ign-au", "https://ign.example/au", D1, "CC BY 4.0"),
    )


def record(
    identifier: str,
    label: str,
    x: float,
    y: float,
    clazz: tuple[str, str] = HIDRONIMO,
    source_tag: str = "MITMA.IGN.BTN25",
) -> NamedPlaceRecord:
    return NamedPlaceRecord(
        identifier=identifier,
        class_code=clazz[0],
        class_name=clazz[1],
        label=label,
        source_tag=source_tag,
        record_date=date(2023, 7, 5),
        point=(x, y),
    )


def ngbe_provenance(license_: str | None = NAMED_PLACE_LICENSE) -> Provenance:
    return Provenance(
        "ign-ngbe",
        "https://api-features.ign.es/collections/namedplace/items?f=json",
        D1,
        license_,
        Redistribution.PUBLIC,
    )


class FakeBoundaries:
    def __init__(self, boundaries: Sequence[MunicipalBoundary] | None = None) -> None:
        self._boundaries = list(boundaries or [boundary()])

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        return [b for b in self._boundaries if b.ine_code in ine_codes]


class FakeNamedPlaces:
    def __init__(
        self,
        records: Sequence[NamedPlaceRecord],
        number_matched: int | None = None,
        provenance: Provenance | None = None,
    ) -> None:
        self._download = NamedPlaceDownload(
            records=tuple(records),
            provenance=provenance or ngbe_provenance(),
            number_matched=number_matched,
        )
        self.bboxes: list[tuple[BBox, int]] = []

    def get_named_places_in_bbox(self, bbox: BBox, srid: int) -> NamedPlaceDownload:
        self.bboxes.append((bbox, srid))
        return self._download


def road(shape: TrailShape | None = None, source: SourceKind = "ign_red_transporte") -> Trail:
    return Trail(
        identifier="t1",
        source=source,
        role="via",
        name=None,
        trail_type=None,
        municipality_code=INE,
        geometry=shape
        or MultiLineGeometry(lines=(((468900.0, TRAIL_Y), (470700.0, TRAIL_Y)),), srid=25830),
        provenance=Provenance("t", "u", D1, "CC BY 4.0", Redistribution.PUBLIC),
        data_date=None,
        character="dato de prueba",
    )


class FakeTrails:
    """Capas por fuente; una fuente ausente de `layers` lanza `TrailLayerUnavailableError`."""

    def __init__(self, layers: dict[SourceKind, tuple[Trail, ...]]) -> None:
        self._layers = layers

    def get_layer(self, source: SourceKind, municipality_code: str) -> TrailLayer:
        if source not in self._layers:
            raise TrailLayerUnavailableError(source, municipality_code, "sin capa derivada")
        return TrailLayer(
            source=source,
            municipality_code=municipality_code,
            provenance=Provenance(f"capa-{source}", "u", D1, "CC BY 4.0", Redistribution.PUBLIC),
            trails=self._layers[source],
        )


def both_layers() -> FakeTrails:
    return FakeTrails({"via_pecuaria_oficial": (), "ign_red_transporte": (road(),)})
