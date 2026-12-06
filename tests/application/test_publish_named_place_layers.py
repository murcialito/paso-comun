"""`PublishLayersUseCase` con la capa del NGBE (historia #632). SINTÉTICO."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.publish_layers import PublishLayersUseCase
from parcel_intel.domain import named_place
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.named_place import (
    NAMED_PLACE_METHOD,
    DerivedNamedPlaceLayer,
    NamedPlacePoint,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_layers import (
    LayerPublication,
    NamedPlaceLayerPublication,
    PublishedFile,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import (
    NamedPlaceLayerUnavailableError,
    NamedPlaceTextsNotApprovedError,
    TrailLayerUnavailableError,
)
from tests.named_place_support import ngbe_provenance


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


def _layer(
    code: str,
    provenance: Provenance | None = None,
    empty: bool = False,
    method: str = NAMED_PLACE_METHOD,
) -> DerivedNamedPlaceLayer:
    points = (
        ()
        if empty
        else (NamedPlacePoint("1", "pozo", "5.5", "MITMA", date(2023, 7, 5), (1.0, 2.0), 3.0),)
    )
    return DerivedNamedPlaceLayer(code, "M", provenance or ngbe_provenance(), points, method, 200.0)


class _Places:
    def __init__(self, layers: dict[str, DerivedNamedPlaceLayer]) -> None:
        self._layers = layers
        self.calls: list[str] = []

    def get_layer(self, municipality_code: str) -> DerivedNamedPlaceLayer:
        self.calls.append(municipality_code)
        if municipality_code not in self._layers:
            raise NamedPlaceLayerUnavailableError(municipality_code, "sin fichero")
        return self._layers[municipality_code]


def test_sin_su_lector_es_error() -> None:
    with pytest.raises(ValueError, match="nomenclator_ngbe sin su lector"):
        PublishLayersUseCase(_NoTrails(), _Sink()).execute(["28043"], ["nomenclator_ngbe"])


def test_publica_la_vacia_se_omite_y_la_ausente_falla() -> None:
    sink = _Sink()
    places = _Places({"28043": _layer("28043"), "28013": _layer("28013", empty=True)})
    use_case = PublishLayersUseCase(_NoTrails(), sink, named_places=places)

    result = use_case.execute(["28043", "28013"], ["nomenclator_ngbe"])
    assert result.empty == (("nomenclator_ngbe", "28013"),)
    (publication,) = sink.calls[0]
    assert isinstance(publication, NamedPlaceLayerPublication)

    sink2 = _Sink()
    failed = PublishLayersUseCase(_NoTrails(), sink2, named_places=places).execute(
        ["28043", "28052"], ["nomenclator_ngbe"]
    )
    assert sink2.calls == []
    assert [(f.layer_id, f.municipality_code) for f in failed.failures] == [
        ("nomenclator_ngbe", "28052")
    ]
    assert failed.failures[0].reason.startswith("sin capa: ")


def test_no_redistribuible_otro_municipio_y_otro_metodo_son_fallo() -> None:
    internal = Provenance("ign-ngbe", "https://example.invalid", date(2026, 12, 5), "x")
    cases = {
        "28043": (_layer("28043", internal), "no redistribuible"),
        "28013": (_layer("28052"), "otro municipio"),
        "28052": (_layer("28052", method="otro"), "otro método"),
    }
    for code, (layer, reason) in cases.items():
        sink = _Sink()
        use_case = PublishLayersUseCase(_NoTrails(), sink, named_places=_Places({code: layer}))
        result = use_case.execute([code], ["nomenclator_ngbe"])
        assert sink.calls == []
        assert reason in result.failures[0].reason


def test_sin_marca_vigente_falla_antes_de_leer(monkeypatch: pytest.MonkeyPatch) -> None:
    mark = named_place.NAMED_PLACE_TEXT_VALIDATION
    bad = TextValidation(mark.validated_by_founder, mark.validation_url, "0" * 64)
    monkeypatch.setattr(named_place, "NAMED_PLACE_TEXT_VALIDATION", bad)
    places = _Places({"28043": _layer("28043")})
    sink = _Sink()
    with pytest.raises(NamedPlaceTextsNotApprovedError) as error:
        PublishLayersUseCase(_NoTrails(), sink, named_places=places).execute(
            ["28043"], ["nomenclator_ngbe"]
        )
    assert error.value.computed_hash == named_place.compute_named_place_text_hash()
    assert places.calls == [] and sink.calls == []
