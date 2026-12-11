"""Plan WMS de las imágenes de revisión (historia #760, ADR 0134 §4). Sin red."""

from urllib.parse import urlsplit

from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner
from parcel_intel.domain.comparison_image import (
    COMPARISON_SLOTS,
    FLIGHTS,
    IDEM_NOTICE,
    attribution_for,
)
from parcel_intel.domain.review_imagery import MAX_REVIEW_WINDOWS

_LINE = [(-3.38, 40.10), (-3.378, 40.101)]


def test_una_imagen_por_franja_con_el_primer_vuelo_y_la_url_canonica() -> None:
    imagery = WmsReviewImageryPlanner().plan([_LINE], [])
    assert imagery is not None and not imagery.truncated and len(imagery.windows) == 1
    window = imagery.windows[0]
    assert [i.slot for i in window.images] == [s.name for s in COMPARISON_SLOTS]
    for image, slot in zip(window.images, COMPARISON_SLOTS, strict=True):
        assert image.vintage == slot.vintages[0]
        assert image.period == FLIGHTS[image.vintage].period
        assert image.attribution == attribution_for(image.vintage)
        assert urlsplit(image.url).hostname in {"www.ign.es", "idem.comunidad.madrid"}
    idem = [i for i in window.images if i.notice is not None]
    assert idem and all(i.notice == IDEM_NOTICE for i in idem)
    assert 448 <= window.width_px <= 1024 and window.width_px == window.height_px
    assert window.stroke_px and all(len(part) >= 2 for part in window.stroke_px)


def test_misma_url_que_el_manifiesto() -> None:
    from parcel_intel.adapters.published_layers.projection import to_metric
    from parcel_intel.domain.comparison_image import comparison_windows
    from parcel_intel.domain.geometry import MultiLineGeometry

    imagery = WmsReviewImageryPlanner().plan([_LINE], [])
    assert imagery is not None
    (window,) = comparison_windows(MultiLineGeometry((to_metric(tuple(_LINE)),), 25830)) or ()
    first = COMPARISON_SLOTS[0].vintages[0]
    assert imagery.windows[0].images[0].url == comparison_window_url(window, first)


def test_poligono_sin_lineas_usa_el_anillo_exterior() -> None:
    ring = [(-3.38, 40.10), (-3.379, 40.10), (-3.379, 40.101), (-3.38, 40.10)]
    imagery = WmsReviewImageryPlanner().plan([], [[ring]])
    assert imagery is not None and len(imagery.windows) == 1


def test_tramo_largo_recortado_y_degenerado_none() -> None:
    imagery = WmsReviewImageryPlanner().plan([[(-3.5, 40.1), (-3.2, 40.1)]], [])
    assert imagery is not None and imagery.truncated
    assert len(imagery.windows) == MAX_REVIEW_WINDOWS
    assert WmsReviewImageryPlanner().plan([[(-3.5, 40.1), (-3.5, 40.1)]], []) is None
    assert WmsReviewImageryPlanner().plan([], []) is None
