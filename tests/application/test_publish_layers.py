"""Caso de uso `PublishLayersUseCase` con dobles en memoria. Datos SINTÉTICOS."""

from collections.abc import Sequence
from datetime import date

import pytest

from parcel_intel.application.publish_layers import PublishLayersUseCase
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_utility_forest import (
    DerivedPublicUtilityForestLayer,
    PublicUtilityForestPiece,
)
from parcel_intel.domain.published_layers import (
    AreaLayerPublication,
    LayerPublication,
    PublishedFile,
    TrailLayerPublication,
)
from parcel_intel.domain.trail import SourceKind, Trail
from parcel_intel.ports.errors import (
    PublicUtilityForestLayerUnavailableError,
    TrailLayerUnavailableError,
)

VP: SourceKind = "via_pecuaria_oficial"
RT: SourceKind = "ign_red_transporte"
PUBLIC = Provenance(
    "sintética", "https://example.invalid", date(2026, 11, 26), "CC BY 4.0", Redistribution.PUBLIC
)


def _trail(source: SourceKind, code: str) -> Trail:
    return Trail(
        identifier="T1",
        source=source,
        role="via",
        name=None,
        trail_type=None,
        municipality_code=code,
        geometry=MultiLineGeometry(lines=(((0.0, 0.0), (1.0, 1.0)),), srid=25830),
        provenance=PUBLIC,
        data_date=None,
        character="sintética",
    )


class _Layers:
    def __init__(self, layers: dict[tuple[SourceKind, str], TrailLayer | Exception]) -> None:
        self._layers = layers
        self.calls: list[tuple[SourceKind, str]] = []

    def get_layer(self, source: SourceKind, municipality_code: str) -> TrailLayer:
        self.calls.append((source, municipality_code))
        value = self._layers.get((source, municipality_code))
        if value is None:
            raise TrailLayerUnavailableError(source, municipality_code, "sin fichero")
        if isinstance(value, Exception):
            raise value
        return value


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
    source: SourceKind, code: str, *, empty: bool = False, name: str | None = "M"
) -> TrailLayer:
    trails = () if empty else (_trail(source, code),)
    return TrailLayer(source, code, PUBLIC, trails, name, None)


def test_publica_en_orden_municipio_y_capa_con_una_sola_llamada_al_sink() -> None:
    layers = _Layers(
        {
            (VP, "28001"): _layer(VP, "28001"),
            (RT, "28001"): _layer(RT, "28001"),
            (VP, "28002"): _layer(VP, "28002"),
            (RT, "28002"): _layer(RT, "28002"),
        }
    )
    sink = _Sink()

    result = PublishLayersUseCase(layers, sink).execute(["28002", "28001"])

    assert layers.calls == [(VP, "28002"), (RT, "28002"), (VP, "28001"), (RT, "28001")]
    assert len(sink.calls) == 1
    assert [(p.spec.layer_id, p.municipality_code) for p in sink.calls[0]] == [
        ("vias_pecuarias", "28002"),
        ("camino_actual", "28002"),
        ("vias_pecuarias", "28001"),
        ("camino_actual", "28001"),
    ]
    assert len(result.published) == 4
    assert result.failures == ()


def test_solo_las_capas_pedidas() -> None:
    layers = _Layers({(RT, "28001"): _layer(RT, "28001")})
    sink = _Sink()

    result = PublishLayersUseCase(layers, sink).execute(["28001"], ["camino_actual"])

    assert layers.calls == [(RT, "28001")]
    assert [f.layer_id for f in result.published] == ["camino_actual"]


def test_sin_capa_es_fallo_y_no_se_llama_al_sink() -> None:
    sink = _Sink()

    result = PublishLayersUseCase(_Layers({(VP, "28001"): _layer(VP, "28001")}), sink).execute(
        ["28001"]
    )

    assert sink.calls == []
    assert result.published == ()
    assert [(f.layer_id, f.municipality_code) for f in result.failures] == [
        ("camino_actual", "28001")
    ]
    assert result.failures[0].reason.startswith("sin capa: ")


def test_un_fichero_corrupto_se_propaga_sin_llamar_al_sink() -> None:
    sink = _Sink()
    layers = _Layers({(VP, "28001"): ValueError("corrupto")})

    with pytest.raises(ValueError, match="corrupto"):
        PublishLayersUseCase(layers, sink).execute(["28001"])
    assert sink.calls == []


def test_capa_vacia_publicable_no_se_publica() -> None:
    sink = _Sink()
    layers = _Layers(
        {(VP, "28001"): _layer(VP, "28001", empty=True), (RT, "28001"): _layer(RT, "28001")}
    )

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert result.empty == (("vias_pecuarias", "28001"),)
    assert [p.spec.layer_id for p in sink.calls[0]] == ["camino_actual"]


def test_todo_vacio_no_llama_al_sink() -> None:
    sink = _Sink()
    layers = _Layers(
        {
            (VP, "28001"): _layer(VP, "28001", empty=True),
            (RT, "28001"): _layer(RT, "28001", empty=True),
        }
    )

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert sink.calls == []
    assert len(result.empty) == 2
    assert result.failures == ()


def test_capa_sin_nombre_de_municipio_es_fallo() -> None:
    sink = _Sink()
    layers = _Layers(
        {(VP, "28001"): _layer(VP, "28001", name=None), (RT, "28001"): _layer(RT, "28001")}
    )

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert sink.calls == []
    assert "sin nombre de municipio" in result.failures[0].reason


def test_capa_de_otra_fuente_es_fallo() -> None:
    sink = _Sink()
    layers = _Layers({(VP, "28001"): _layer(RT, "28001"), (RT, "28001"): _layer(RT, "28001")})

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert sink.calls == []
    assert "ign_red_transporte" in result.failures[0].reason


def test_capa_vacia_con_procedencia_interna_se_omite_sin_fallo() -> None:
    """Belmonte de Tajo (historia #86): sin trazados no se publica nada y la
    procedencia de la colección (el límite del IGN) no es motivo de fallo."""
    internal = Provenance("ign", "https://example.invalid/limite", date(2026, 11, 26), "x")
    sink = _Sink()
    layers = _Layers(
        {
            (VP, "28001"): TrailLayer(VP, "28001", internal, (), "M"),
            (RT, "28001"): _layer(RT, "28001"),
        }
    )

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert result.failures == ()
    assert result.empty == (("vias_pecuarias", "28001"),)
    assert [p.spec.layer_id for p in sink.calls[0]] == ["camino_actual"]


def test_no_redistribuible_nombra_la_procedencia() -> None:
    internal = Provenance("idem", "https://example.invalid/interna", date(2026, 11, 26), "x")
    sink = _Sink()
    layers = _Layers(
        {
            (VP, "28001"): TrailLayer(VP, "28001", internal, (_trail(VP, "28001"),), "M"),
            (RT, "28001"): _layer(RT, "28001"),
        }
    )

    result = PublishLayersUseCase(layers, sink).execute(["28001"])

    assert sink.calls == []
    reason = result.failures[0].reason
    assert reason.startswith("no redistribuible: procedencia ")
    assert "https://example.invalid/interna" in reason
    assert "solo_uso_interno" in reason


# --- Montes de utilidad pública (historia #224, ADR 0067) ---------------------------------

_SQUARE = (
    (440000.0, 4400000.0),
    (440010.0, 4400000.0),
    (440010.0, 4400010.0),
    (440000.0, 4400000.0),
)


def _piece(identifier: str = "208", provenance: Provenance = PUBLIC) -> PublicUtilityForestPiece:
    return PublicUtilityForestPiece(
        identifier=identifier,
        forest_code=identifier.split("-")[0],
        name="Monte sintético",
        geometry=Geometry(rings=(_SQUARE,), srid=25830),
        provenance=provenance,
        data_date=None,
    )


class _Forests:
    def __init__(self, layers: dict[str, DerivedPublicUtilityForestLayer | Exception]) -> None:
        self._layers = layers
        self.calls: list[str] = []

    def get_layer(self, municipality_code: str) -> DerivedPublicUtilityForestLayer:
        self.calls.append(municipality_code)
        value = self._layers.get(municipality_code)
        if value is None:
            raise PublicUtilityForestLayerUnavailableError(municipality_code, "sin fichero")
        if isinstance(value, Exception):
            raise value
        return value


def _forest_layer(
    code: str, pieces: tuple[PublicUtilityForestPiece, ...] = (), provenance: Provenance = PUBLIC
) -> DerivedPublicUtilityForestLayer:
    return DerivedPublicUtilityForestLayer(code, "M", provenance, None, pieces)


def test_montes_y_trazados_en_una_sola_llamada_al_sink() -> None:
    sink = _Sink()
    layers = _Layers({(VP, "28001"): _layer(VP, "28001")})
    forests = _Forests({"28001": _forest_layer("28001", (_piece(),))})

    result = PublishLayersUseCase(layers, sink, forests).execute(
        ["28001"], ["vias_pecuarias", "montes_utilidad_publica"]
    )

    assert result.failures == ()
    assert len(sink.calls) == 1
    kinds = [type(p) for p in sink.calls[0]]
    assert kinds == [TrailLayerPublication, AreaLayerPublication]
    area = sink.calls[0][1]
    assert isinstance(area, AreaLayerPublication)
    assert area.spec.layer_id == "montes_utilidad_publica"
    assert area.spec.attribution == "CC BY 4.0 Comunidad de Madrid"
    assert [p.identifier for p in area.content.items] == ["208"]


def test_montes_sin_lector_es_error_de_composicion_antes_de_leer() -> None:
    layers = _Layers({})

    with pytest.raises(ValueError, match="lector de montes"):
        PublishLayersUseCase(layers, _Sink()).execute(["28001"], ["montes_utilidad_publica"])
    assert layers.calls == []


def test_montes_vacios_con_procedencia_interna_se_omiten() -> None:
    internal = Provenance("ign", "https://example.invalid/limite", date(2026, 11, 26), "x")
    sink = _Sink()
    forests = _Forests({"28001": _forest_layer("28001", provenance=internal)})

    result = PublishLayersUseCase(_Layers({}), sink, forests).execute(
        ["28001"], ["montes_utilidad_publica"]
    )

    assert result.failures == ()
    assert result.empty == (("montes_utilidad_publica", "28001"),)
    assert sink.calls == []


def test_montes_sin_capa_y_no_redistribuible_son_fallos_sin_llamar_al_sink() -> None:
    internal = Provenance("idem", "https://example.invalid/interna", date(2026, 11, 26), "x")
    sink = _Sink()
    forests = _Forests(
        {
            "28002": _forest_layer("28002", (_piece(provenance=internal),)),
            "28003": _forest_layer("28003", (_piece(),)),
        }
    )

    result = PublishLayersUseCase(_Layers({}), sink, forests).execute(
        ["28001", "28002", "28003"], ["montes_utilidad_publica"]
    )

    assert sink.calls == []
    assert result.published == ()
    assert [(f.layer_id, f.municipality_code) for f in result.failures] == [
        ("montes_utilidad_publica", "28001"),
        ("montes_utilidad_publica", "28002"),
    ]
    assert result.failures[0].reason.startswith("sin capa: ")
    assert result.failures[1].reason.startswith("no redistribuible: procedencia 'idem'")


def test_montes_un_fichero_corrupto_se_propaga() -> None:
    sink = _Sink()
    forests = _Forests({"28001": ValueError("corrupto")})

    with pytest.raises(ValueError, match="corrupto"):
        PublishLayersUseCase(_Layers({}), sink, forests).execute(
            ["28001"], ["montes_utilidad_publica"]
        )
    assert sink.calls == []
