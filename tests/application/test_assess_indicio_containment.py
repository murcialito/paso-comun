"""`AssessIndicioContainmentUseCase` (historia #1024, ADR 0170): proyecta y mide de verdad."""

from typing import Any

from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.application.assess_indicio_containment import AssessIndicioContainmentUseCase
from parcel_intel.domain.indicio_package import reviewable_indicios
from tests.indicio_containment_support import contained_document, published_file_of, tramo_id


def _assess(document: dict[str, Any]) -> Any:
    file = published_file_of(document)
    return AssessIndicioContainmentUseCase(PyprojMetricProjection()).assess(
        file, reviewable_indicios(file)
    )


def test_el_corto_dentro_del_largo_de_otra_fuente_forma_un_par() -> None:
    result = _assess(contained_document())
    assert [(p.long_id, p.short_id) for p in result.pairs] == [(tramo_id(1), tramo_id(2))]
    pair = result.pairs[0]
    assert pair.fraction == 1.0
    assert 395 < pair.long_m < 405 and 295 < pair.short_m < 305


def test_la_misma_contraparte_no_forma_par() -> None:
    assert _assess(contained_document(counterpart_short="IGN")).pairs == ()


def test_otra_via_no_forma_par() -> None:
    document = contained_document()
    document["features"][1]["properties"]["tramo"]["via"] = "vp-9999999"  # type: ignore[index]
    assert _assess(document).pairs == ()


def test_un_poligono_no_forma_par() -> None:
    document = contained_document()
    ring = [[-3.38, 40.1], [-3.379, 40.1], [-3.379, 40.101], [-3.38, 40.1]]
    document["features"][1]["geometry"] = {"type": "Polygon", "coordinates": [ring]}  # type: ignore[index]
    assert _assess(document).pairs == ()
