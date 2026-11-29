"""`PublishLayersUseCase` con la capa de servidumbre (historia #354, ADR 0072). SINTÉTICO."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.publish_layers import PublishLayersUseCase
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_layers import (
    LayerPublication,
    PublishedFile,
    WatercourseEasementLayerPublication,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.domain.watercourse_easement import (
    DerivedWatercourseEasementLayer,
    WatercourseEasementPiece,
    WidthUsed,
)
from parcel_intel.ports.errors import (
    TrailLayerUnavailableError,
    WatercourseEasementLayerUnavailableError,
)

_RING = ((455000.0, 4436000.0), (455010.0, 4436000.0), (455010.0, 4436010.0), (455000.0, 4436000.0))
_PUBLIC = Provenance(
    "sintética", "https://example.invalid", date(2026, 11, 29), "CC BY 4.0", Redistribution.PUBLIC
)
_INTERNAL = Provenance("ign", "https://example.invalid/limite", date(2026, 11, 29), "x")


class _NoTrails:
    def get_layer(self, source: SourceKind, municipality_code: str) -> TrailLayer:
        raise TrailLayerUnavailableError(source, municipality_code, "sin fichero")


class _Sink:
    def __init__(self) -> None:
        self.calls: list[tuple[LayerPublication, ...]] = []

    def publish(self, publications: Sequence[LayerPublication]) -> tuple[PublishedFile, ...]:
        self.calls.append(tuple(publications))
        return tuple(
            PublishedFile(p.spec.layer_id, p.municipality_code, "x", 1, None, False)
            for p in publications
        )


def _easement(
    code: str, provenance: Provenance = _PUBLIC, empty: bool = False
) -> DerivedWatercourseEasementLayer:
    pieces = (
        ()
        if empty
        else (
            WatercourseEasementPiece(
                f"{code}-1", None, WidthUsed(0.0, "ninguna"), Geometry((_RING,), 25830), provenance
            ),
        )
    )
    return DerivedWatercourseEasementLayer(code, "M", provenance, None, pieces)


class _Easements:
    def __init__(self, layers: dict[str, DerivedWatercourseEasementLayer]) -> None:
        self._layers = layers

    def get_layer(self, municipality_code: str) -> DerivedWatercourseEasementLayer:
        if municipality_code not in self._layers:
            raise WatercourseEasementLayerUnavailableError(municipality_code, "sin fichero")
        return self._layers[municipality_code]


def test_sin_su_lector_es_error() -> None:
    use_case = PublishLayersUseCase(_NoTrails(), _Sink())
    with pytest.raises(ValueError, match="servidumbre_cauces sin su lector"):
        use_case.execute(["28001"], ["servidumbre_cauces"])


def test_se_publica_la_vacia_se_omite_y_la_ausente_falla() -> None:
    sink = _Sink()
    easements = _Easements(
        {"28001": _easement("28001"), "28002": _easement("28002", _INTERNAL, empty=True)}
    )
    use_case = PublishLayersUseCase(_NoTrails(), sink, easements=easements)

    result = use_case.execute(["28001", "28002"], ["servidumbre_cauces"])
    assert result.empty == (("servidumbre_cauces", "28002"),)
    (publication,) = sink.calls[0]
    assert isinstance(publication, WatercourseEasementLayerPublication)
    assert publication.spec.layer_id == "servidumbre_cauces"

    sink2 = _Sink()
    failed = PublishLayersUseCase(_NoTrails(), sink2, easements=easements).execute(
        ["28001", "28003"], ["servidumbre_cauces"]
    )
    assert sink2.calls == []
    assert [(f.layer_id, f.municipality_code) for f in failed.failures] == [
        ("servidumbre_cauces", "28003")
    ]
    assert failed.failures[0].reason.startswith("sin capa: ")


def test_no_redistribuible_es_fallo_y_no_llama_al_sink() -> None:
    sink = _Sink()
    internal = Provenance("idee", "https://example.invalid", date(2026, 11, 29), "x")
    use_case = PublishLayersUseCase(
        _NoTrails(), sink, easements=_Easements({"28001": _easement("28001", internal)})
    )
    result = use_case.execute(["28001"], ["servidumbre_cauces"])
    assert sink.calls == []
    assert result.failures[0].reason.startswith("no redistribuible")


def test_capa_con_otro_municipio_es_fallo() -> None:
    sink = _Sink()
    use_case = PublishLayersUseCase(
        _NoTrails(), sink, easements=_Easements({"28001": _easement("28002")})
    )
    result = use_case.execute(["28001"], ["servidumbre_cauces"])
    assert sink.calls == []
    assert "otro municipio" in result.failures[0].reason
