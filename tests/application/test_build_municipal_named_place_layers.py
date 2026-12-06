import pytest

from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.named_place import (
    DISCARD_REASONS,
    NamedPlaceClassError,
    NamedPlaceRecord,
)
from parcel_intel.ports.errors import NamedPlaceLicenseMissingError, TrailLayerUnavailableError
from tests.named_place_support import (
    CONSTRUCCION,
    INE,
    TRAIL_Y,
    FakeBoundaries,
    FakeNamedPlaces,
    FakeTrails,
    both_layers,
    ngbe_provenance,
    record,
    road,
)

X = 469500.0


def _use_case(
    records: list[NamedPlaceRecord], trails: FakeTrails | None = None, **kwargs: object
) -> BuildMunicipalNamedPlaceLayersUseCase:
    return BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(),
        FakeNamedPlaces(records, **kwargs),  # type: ignore[arg-type]
        trails or both_layers(),
    )


def test_filtra_por_termino_clase_etiqueta_y_cercania_y_cuenta_descartes() -> None:
    records = [
        record("1", "Fuente de Arriba", X, TRAIL_Y + 50),
        record("2", "Puente Viejo", X + 10, TRAIL_Y - 50, CONSTRUCCION),
        record("3", "Fuente Lejana", X, TRAIL_Y + 900),
        record("4", "Fuente Fuera", 400000.0, TRAIL_Y),
        record("5", "Camino X", X, TRAIL_Y, ("3.3.2", "Camino y vía pecuaria")),
        record("6", "fuente minúscula", X, TRAIL_Y),
        record("7", "Pozo Hondo", X + 20, TRAIL_Y + 10),
    ]
    (layer,) = _use_case(records, number_matched=50).execute([INE])

    assert [(p.identifier, p.subtype) for p in layer.points] == [
        ("1", "fuente"),
        ("2", "puente"),
        ("7", "pozo"),
    ]
    assert dict(layer.discards) == {
        "fuera_del_termino": 1,
        "clase_no_admitida": 1,
        "etiqueta_fuera_de_lista": 1,
        "lejos_de_trazados": 1,
    }
    assert tuple(layer.discards) == DISCARD_REASONS
    assert layer.returned == 7 and layer.number_matched == 50
    assert layer.points[0].distance_m == 50.0


def test_cercania_150_200_y_201_metros_a_cada_capa() -> None:
    records = [
        record("1", "Fuente A", X, TRAIL_Y + 150),
        record("2", "Fuente B", X, TRAIL_Y + 200),
        record("3", "Fuente C", X, TRAIL_Y + 201),
    ]
    (layer,) = _use_case(records).execute([INE])
    assert [p.identifier for p in layer.points] == ["1", "2"]
    assert layer.discards["lejos_de_trazados"] == 1

    # también contra una pieza de vías pecuarias (franja poligonal): 0 = dentro
    strip = Geometry(
        rings=(
            (
                (468900.0, 4439800.0),
                (470700.0, 4439800.0),
                (470700.0, 4439830.0),
                (468900.0, 4439830.0),
                (468900.0, 4439800.0),
            ),
        ),
        srid=25830,
    )
    trails = FakeTrails(
        {"via_pecuaria_oficial": (road(strip, "via_pecuaria_oficial"),), "ign_red_transporte": ()}
    )
    records = [
        record("1", "Fuente A", X, 4439815.0),
        record("2", "Fuente B", X, 4439830.0 + 200.0),
        record("3", "Fuente C", X, 4439830.0 + 201.0),
    ]
    (layer,) = _use_case(records, trails).execute([INE])
    assert [(p.identifier, p.distance_m) for p in layer.points] == [("1", 0.0), ("2", 200.0)]


def test_orden_por_longitud_y_valor_del_id() -> None:
    records = [record(i, "Fuente A", X, TRAIL_Y) for i in ("100", "9", "20")]
    (layer,) = _use_case(records).execute([INE])
    assert [p.identifier for p in layer.points] == ["9", "20", "100"]


def test_capa_de_trazados_ausente_falla_con_la_pista() -> None:
    no_roads = FakeTrails({"via_pecuaria_oficial": ()})
    with pytest.raises(TrailLayerUnavailableError, match="camino-actual-municipios"):
        _use_case([], no_roads).execute([INE])
    no_vias = FakeTrails({"ign_red_transporte": ()})
    with pytest.raises(TrailLayerUnavailableError, match="vias-pecuarias-municipios"):
        _use_case([], no_vias).execute([INE])


def test_capas_presentes_sin_piezas_dan_todo_lejos_de_trazados() -> None:
    empty = FakeTrails({"via_pecuaria_oficial": (), "ign_red_transporte": ()})
    (layer,) = _use_case([record("1", "Fuente A", X, TRAIL_Y)], empty).execute([INE])
    assert layer.points == ()
    assert layer.discards["lejos_de_trazados"] == 1


def test_sin_puntos_da_capa_vacia_con_procedencia_del_ngbe() -> None:
    (layer,) = _use_case([]).execute([INE])
    assert layer.points == () and layer.provenance.source == "ign-ngbe"
    assert all(count == 0 for count in layer.discards.values())


def test_licencia_ausente_aborta() -> None:
    use_case = BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(),
        FakeNamedPlaces([], provenance=ngbe_provenance(None)),
        both_layers(),
    )
    with pytest.raises(NamedPlaceLicenseMissingError):
        use_case.execute([INE])


def test_registro_incoherente_hace_fallar_el_municipio_sin_repetir_la_etiqueta() -> None:
    bad = record("8", "Fuente del Tío Prueba", X, TRAIL_Y, ("5.5", "Otra cosa"))
    with pytest.raises(NamedPlaceClassError) as error:
        _use_case([bad]).execute([INE])
    assert "Tío" not in str(error.value)


def test_pide_el_bbox_del_termino_en_25830() -> None:
    named = FakeNamedPlaces([])
    BuildMunicipalNamedPlaceLayersUseCase(FakeBoundaries(), named, both_layers()).execute([INE])
    ((bbox, srid),) = named.bboxes
    assert srid == 25830
    assert bbox == (468799.0, 4438399.0, 470801.0, 4440401.0)
