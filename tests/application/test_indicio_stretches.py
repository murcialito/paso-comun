"""Caso de uso de los tramos de indicio (historia #458, ADR 0091), con dobles."""

import pytest

from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.strip_axis import Segment
from parcel_intel.ports.errors import (
    InternalReportRequiredError,
    LayerMismatchError,
    LivestockTrailCacheUnavailableError,
    StripSkeletonUnavailableError,
)
from tests.fixtures.tramos_indicio import sinteticos as syn

X, Y = syn.X, syn.Y
RING = syn.strip_along(((X, Y), (X + 600.0, Y)), 10.0)
ZONE = syn.lines(((X + 100.0, Y), (X + 300.0, Y)))


class CountingSkeleton:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        self.calls += 1
        if self.fail:
            raise StripSkeletonUnavailableError
        return (((X + 10.0, Y), (X + 590.0, Y)),)


def test_sin_informe_no_escribe() -> None:
    uc, sink = syn.use_case(None, syn.FakeLayers())
    assert uc.execute(syn.INE) is None
    assert sink.written == []


def test_informe_publicable_falla() -> None:
    from dataclasses import replace

    redacted = replace(syn.report(), redacted=True)
    uc, _ = syn.use_case(redacted, syn.FakeLayers())
    with pytest.raises(InternalReportRequiredError):
        uc.execute(syn.INE)


def test_eje_memorizado_por_cd_vp_y_capas_una_vez() -> None:
    layers = syn.FakeLayers(syn.layer(syn.trail("2804399", [RING])))
    uc, sink = syn.use_case(
        syn.report(
            syn.record("a" * 16, ZONE, "2804399"),
            syn.record("b" * 16, ZONE, "2804399", kind="SOLAPE"),
        ),
        layers,
        skeleton=(skeleton := CountingSkeleton()),
    )
    report = uc.execute(syn.INE)
    assert report is not None and sink.written == [report]
    assert skeleton.calls == 1
    assert layers.requests == [syn.INE]
    assert uc.execute(syn.INE) is not None
    assert skeleton.calls == 1 and layers.requests == [syn.INE]
    assert [a.route_id for a in report.axes] == ["vp-2804399"]
    assert report.livestock_provenance == (syn.IDEM,)
    stretch = report.indicios[0].stretches[0]
    assert stretch.route_municipalities == (syn.INE,)


def test_esqueleto_no_disponible() -> None:
    uc, _ = syn.use_case(
        syn.report(syn.record("a" * 16, ZONE, "2804399")),
        syn.FakeLayers(syn.layer(syn.trail("2804399", [RING]))),
        skeleton=CountingSkeleton(fail=True),
    )
    report = uc.execute(syn.INE)
    assert report is not None
    [indicio] = report.indicios
    assert (indicio.no_axis_reason, indicio.no_axis_detail) == (
        "sin_eje_no_ordenable",
        "esqueleto_no_disponible",
    )


def test_tipo_desconocido_y_anejo() -> None:
    uc, _ = syn.use_case(
        syn.report(
            syn.record("a" * 16, ZONE, "2804398"),
            syn.record("b" * 16, ZONE, "2804399"),
        ),
        syn.FakeLayers(
            syn.layer(
                syn.trail("2804398", [RING], trail_type="Colada-Abrevadero"),
                syn.trail("2804399", [RING], trail_type="Descansadero"),
            )
        ),
    )
    report = uc.execute(syn.INE)
    assert report is not None
    assert [i.no_axis_reason for i in report.indicios] == [
        "sin_eje_tipo_desconocido",
        "sin_eje_anejo",
    ]
    assert report.axes == ()


def test_pieza_que_no_casa_y_cache_que_falta() -> None:
    report = syn.report(syn.record("a" * 16, ZONE, "2804397"))
    uc, sink = syn.use_case(report, syn.FakeLayers(syn.layer(syn.trail("2804399", [RING]))))
    with pytest.raises(LayerMismatchError) as error:
        uc.execute(syn.INE)
    assert "2804397" not in str(error.value)
    uc, sink = syn.use_case(
        syn.report(syn.record("a" * 16, ZONE, "2804399")),
        syn.FakeLayers(syn.layer(syn.trail("2804399", [RING]))),
        scope=(syn.INE, "28013"),
    )
    with pytest.raises(LivestockTrailCacheUnavailableError):
        uc.execute(syn.INE)
    assert sink.written == []


def test_sin_indicios_sobre_vias_no_lee_capas() -> None:
    layers = syn.FakeLayers()
    uc, sink = syn.use_case(
        syn.report(
            syn.record(
                "a" * 16,
                ZONE,
                "R-1",
                subject="ign_red_transporte",
                counterpart="via_pecuaria_oficial",
            )
        ),
        layers,
    )
    report = uc.execute(syn.INE)
    assert report is not None and layers.requests == []
    assert report.indicios[0].no_axis_reason == "sin_eje_via_no_pecuaria"


def test_indicios_no_publicables_no_se_evaluan() -> None:
    uc, _ = syn.use_case(
        syn.report(syn.record("a" * 16, ZONE, "C-1", subject="catastro_vt")),
        syn.FakeLayers(),
    )
    report = uc.execute(syn.INE)
    assert report is not None and report.indicios == ()
