from datetime import date

import pytest

from parcel_intel.domain.physical_barrier import (
    BARRIER_KINDS,
    OSM_BBOX_PAD_M,
    BarrierDownload,
    PhysicalBarrier,
)
from parcel_intel.domain.provenance import Provenance, Redistribution


def _provenance(
    redistribution: Redistribution = Redistribution.INTERNAL_ONLY, license: str = "ODbL 1.0"
) -> Provenance:
    return Provenance(
        "OpenStreetMap (Overpass API)", "u", date(2026, 12, 6), license, redistribution
    )


def test_los_cuatro_tipos_y_el_margen() -> None:
    assert BARRIER_KINDS == ("gate", "fence", "access_private", "access_no")
    assert OSM_BBOX_PAD_M == 100.0


def test_una_barrera_valida_es_un_nodo_o_una_via() -> None:
    assert PhysicalBarrier("gate", ((1.0, 2.0),)).points == ((1.0, 2.0),)
    assert len(PhysicalBarrier("fence", ((1.0, 2.0), (3.0, 4.0))).points) == 2


@pytest.mark.parametrize(
    ("kind", "points"),
    [
        ("wall", ((1.0, 2.0),)),
        ("gate", ()),
        ("gate", ((float("nan"), 2.0),)),
        ("gate", ((1.0, float("inf")),)),
    ],
)
def test_una_barrera_no_valida_se_rechaza(
    kind: str, points: tuple[tuple[float, float], ...]
) -> None:
    with pytest.raises(ValueError):
        PhysicalBarrier(kind, points)  # type: ignore[arg-type]


def test_una_descarga_es_interna_odbl_y_de_un_solo_tipo() -> None:
    gate = PhysicalBarrier("gate", ((1.0, 2.0),))
    BarrierDownload("gate", (0.0, 0.0, 1.0, 1.0), (gate,), _provenance(), "2026-12-05T20:00:00Z")
    with pytest.raises(ValueError):
        BarrierDownload("fence", (0.0, 0.0, 1.0, 1.0), (gate,), _provenance(), "t")
    with pytest.raises(ValueError):
        BarrierDownload(
            "gate", (0.0, 0.0, 1.0, 1.0), (gate,), _provenance(Redistribution.PUBLIC), "t"
        )
    with pytest.raises(ValueError):
        BarrierDownload("gate", (0.0, 0.0, 1.0, 1.0), (gate,), _provenance(license="CC0"), "t")
    with pytest.raises(ValueError):
        BarrierDownload("gate", (0.0, 0.0, 1.0, 1.0), (gate,), _provenance(), "")
