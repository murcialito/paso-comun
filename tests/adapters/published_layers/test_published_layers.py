"""Adapter de salida `published_layers`. Datos SINTÉTICOS en EPSG:25830 dentro del ámbito."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers import GeoJsonPublishedLayerSink, PublishedLayerError
from parcel_intel.adapters.published_layers.index import IndexEntry, build_index
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.adapters.published_layers.simplification import simplify_shape
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry, TrailShape
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_utility_forest import PublicUtilityForestPiece
from parcel_intel.domain.publication import PublishableLayer
from parcel_intel.domain.published_layers import (
    PUBLISHED_AREA_LAYERS,
    PUBLISHED_LAYERS,
    AreaLayerPublication,
    TrailLayerPublication,
)
from parcel_intel.domain.trail import SourceKind, Trail

PUBLIC = Provenance(
    "sintética",
    "https://example.invalid",
    date(2026, 11, 26),
    "CC BY 4.0",
    Redistribution.PUBLIC,
)
X, Y = 455_000.0, 4_436_000.0


def _trail(geometry: TrailShape, identifier: str = "T1") -> Trail:
    source: SourceKind = (
        "via_pecuaria_oficial" if isinstance(geometry, Geometry) else "ign_red_transporte"
    )
    return Trail(
        identifier=identifier,
        source=source,
        role="via",
        name="Vereda sintética" if isinstance(geometry, Geometry) else None,
        trail_type="Vereda" if isinstance(geometry, Geometry) else None,
        municipality_code="28997",
        geometry=geometry,
        provenance=PUBLIC,
        data_date=None,
        character="sintética",
    )


def _publication(
    layer_id: str, trails: tuple[Trail, ...], code: str = "28997", name: str = "Sintético"
) -> TrailLayerPublication:
    spec = PUBLISHED_LAYERS["vias_pecuarias" if layer_id == "vias_pecuarias" else "camino_actual"]
    return TrailLayerPublication(
        spec=spec,
        municipality_code=code,
        municipality_name=name,
        content=PublishableLayer[Trail](
            name=f"{layer_id}/{code}", items=trails, layer_provenance=PUBLIC
        ),
        boundary_provenance=None,
    )


def _square(dx: float = 0.0) -> tuple[tuple[float, float], ...]:
    return ((X + dx, Y), (X + dx + 20, Y), (X + dx + 20, Y + 20), (X + dx, Y + 20))


def _dense_line(dy: float, n: int = 500) -> tuple[tuple[float, float], ...]:
    return tuple((X + i, Y + dy + (0.3 if i % 2 else -0.3)) for i in range(n))


def test_proyeccion_lon_lat_en_el_ambito_con_6_decimales() -> None:
    [[lon, lat]] = to_lonlat(((X, Y),))

    assert -3.62 < lon < -3.15
    assert 39.98 < lat < 40.22
    assert round(lon, 6) == lon
    assert to_lonlat(()) == []


def test_simplificar_conserva_partes_y_tipo() -> None:
    lines = MultiLineGeometry(lines=(_dense_line(0), ((X, Y), (X + 1, Y))), srid=25830)

    simplified = simplify_shape(lines, 2.0)

    assert isinstance(simplified, MultiLineGeometry)
    assert len(simplified.lines) == 2
    assert len(simplified.lines[0]) < 10
    assert simplified.lines[1] == ((X, Y), (X + 1, Y))


def test_simplificar_no_pierde_un_anillo_diminuto() -> None:
    tiny = ((X, Y), (X + 0.5, Y), (X + 0.5, Y + 0.5), (X, Y + 0.5), (X, Y))
    polygon = Geometry(rings=(_square(), tiny), srid=25830)

    simplified = simplify_shape(polygon, 2.0)

    assert isinstance(simplified, Geometry)
    assert len(simplified.rings) == 2
    # La parte diminuta puede simplificarse, pero nunca desaparece ni se abre.
    assert len(simplified.rings[1]) >= 4
    assert simplified.rings[1][0] == simplified.rings[1][-1]


def test_indice_ordenado_por_nombre_y_codigo() -> None:
    entries = [
        IndexEntry("camino_actual", "28002", "B", (-3.5, 40.0, -3.4, 40.1), "2026-11-01"),
        IndexEntry("vias_pecuarias", "28001", "B", (-3.6, 40.0, -3.4, 40.1), "2026-11-20"),
        IndexEntry("camino_actual", "28003", "A", (-3.5, 40.0, -3.4, 40.1), "2026-10-01"),
    ]

    index, provenance = build_index(entries, "https://example.invalid/repo")

    municipios = index["municipios"]
    assert isinstance(municipios, list)
    assert [m["ine"] for m in municipios] == ["28003", "28001", "28002"]
    assert provenance["fecha_descarga"] == "2026-11-20"
    assert provenance["url"] == "https://example.invalid/repo"


def test_indice_ordena_nombres_con_tilde_junto_a_su_letra() -> None:
    bbox = (-3.5, 40.0, -3.4, 40.1)
    entries = [
        IndexEntry("camino_actual", "28001", "Zarzalejo", bbox, "2026-11-01"),
        IndexEntry("camino_actual", "28002", "Álamo", bbox, "2026-11-01"),
        IndexEntry("camino_actual", "28003", "Belmonte", bbox, "2026-11-01"),
        IndexEntry("camino_actual", "28004", "Alameda", bbox, "2026-11-01"),
    ]

    index, _ = build_index(entries, "u")

    municipios = index["municipios"]
    assert isinstance(municipios, list)
    assert [m["nombre"] for m in municipios] == ["Alameda", "Álamo", "Belmonte", "Zarzalejo"]


def test_indice_falla_si_un_municipio_tiene_dos_nombres() -> None:
    entries = [
        IndexEntry("camino_actual", "28001", "A", (0, 0, 1, 1), "2026-11-01"),
        IndexEntry("vias_pecuarias", "28001", "B", (0, 0, 1, 1), "2026-11-01"),
    ]

    with pytest.raises(PublishedLayerError, match="nombres distintos"):
        build_index(entries, "u")


def test_sink_escribe_capa_procedencia_e_indice(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "https://example.invalid/repo")

    files = sink.publish(
        [_publication("vias_pecuarias", (_trail(Geometry(rings=(_square(),), srid=25830)),))]
    )

    assert [f.path for f in files] == ["vias_pecuarias/28997.geojson"]
    path = tmp_path / "vias_pecuarias" / "28997.geojson"
    assert files[0].size_bytes == path.stat().st_size
    assert files[0].simplification is None
    assert not files[0].over_threshold
    ring = json.loads(path.read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1]
    assert len(ring) == 5
    assert (tmp_path / "vias_pecuarias" / "28997.geojson.procedencia.json").is_file()
    assert (tmp_path / "indice.json").is_file()
    assert (tmp_path / "indice.json.procedencia.json").is_file()


def test_sink_sin_publicaciones_no_escribe_nada(tmp_path: Path) -> None:
    assert GeoJsonPublishedLayerSink(tmp_path, "u").publish([]) == ()
    assert list(tmp_path.iterdir()) == []


def test_sink_avisa_si_sigue_por_encima_del_umbral(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u", size_threshold_bytes=100)
    lines = MultiLineGeometry(lines=(_dense_line(0),), srid=25830)

    [published] = sink.publish([_publication("camino_actual", (_trail(lines),))])

    assert published.simplification is not None
    assert published.simplification.tolerance_m == 2.0
    assert published.simplification.bytes_before > published.size_bytes
    assert published.over_threshold


def test_sink_con_un_fichero_publicado_ilegible_no_escribe_nada(tmp_path: Path) -> None:
    broken = tmp_path / "camino_actual" / "28001.geojson"
    broken.parent.mkdir(parents=True)
    broken.write_text("{roto", encoding="utf-8")
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")

    with pytest.raises(PublishedLayerError, match="28001.geojson"):
        sink.publish(
            [_publication("vias_pecuarias", (_trail(Geometry(rings=(_square(),), srid=25830)),))]
        )

    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["28001.geojson"]


def test_sink_repara_un_fichero_ilegible_al_republicarlo(tmp_path: Path) -> None:
    # Diseño de #84, §2: el índice sale de los ficheros que NO se van a reemplazar;
    # el que se reemplaza no se lee, así que estar corrupto no bloquea su reparación.
    broken = tmp_path / "vias_pecuarias" / "28001.geojson"
    broken.parent.mkdir(parents=True)
    broken.write_text("{roto", encoding="utf-8")
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")

    sink.publish(
        [
            _publication(
                "vias_pecuarias",
                (_trail(Geometry(rings=(_square(),), srid=25830)),),
                code="28001",
                name="Uno",
            )
        ]
    )

    document = json.loads(broken.read_text(encoding="utf-8"))
    assert document["properties"]["municipio"] == "28001"
    assert len(document["features"]) == 1
    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    assert "28001" in json.dumps(index)


def test_sink_rechaza_un_trazado_sin_geometria_sin_escribir(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")
    empty = _trail(MultiLineGeometry(lines=(), srid=25830))

    with pytest.raises(PublishedLayerError, match="sin geometría"):
        sink.publish([_publication("camino_actual", (empty,))])
    assert list(tmp_path.iterdir()) == []


def test_sink_reemplaza_la_capa_del_mismo_municipio_y_conserva_las_demas(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")
    square = Geometry(rings=(_square(),), srid=25830)
    sink.publish([_publication("vias_pecuarias", (_trail(square),), code="28001", name="Uno")])
    sink.publish([_publication("vias_pecuarias", (_trail(square),), code="28002", name="Dos")])
    sink.publish(
        [_publication("vias_pecuarias", (_trail(square, "T2"),), code="28001", name="Uno")]
    )

    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    assert [m["nombre"] for m in index["municipios"]] == ["Dos", "Uno"]
    layer = json.loads((tmp_path / "vias_pecuarias" / "28001.geojson").read_text("utf-8"))
    assert [f["id"] for f in layer["features"]] == ["T2"]


# --- Historia #224: capas de superficies (montes de utilidad pública) ----------------------

SLIVER = (
    (X, Y),
    (X + 100, Y),
    (X + 100, Y + 10),
    (X, Y + 10),
    (X, Y + 0.02),
    (X + 99, Y + 0.01),
    (X, Y),
)


def _piece(identifier: str, *rings: tuple[tuple[float, float], ...]) -> PublicUtilityForestPiece:
    return PublicUtilityForestPiece(
        identifier=identifier,
        forest_code=identifier.split("-")[0],
        name="Monte SINTÉTICO",
        geometry=Geometry(rings=rings, srid=25830),
        provenance=PUBLIC,
        data_date=None,
    )


def _closed(ring: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    return (*ring, ring[0])


def _area_publication(*pieces: PublicUtilityForestPiece) -> AreaLayerPublication:
    return AreaLayerPublication(
        spec=PUBLISHED_AREA_LAYERS["montes_utilidad_publica"],
        municipality_code="28997",
        municipality_name="Sintético",
        content=PublishableLayer[PublicUtilityForestPiece](
            name="montes_utilidad_publica/28997", items=pieces, layer_provenance=PUBLIC
        ),
        boundary_provenance=None,
    )


def test_sink_superficies_lista_blanca_y_procedencia_con_reparados(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")
    pieces = (_piece("182", _closed(_square())), _piece("184", SLIVER, _closed(_square(300))))

    [published] = sink.publish([_area_publication(*pieces)])

    assert published.path == "montes_utilidad_publica/28997.geojson"
    assert published.repaired_ids == ("184",)
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    assert document["properties"]["capa"] == "montes_utilidad_publica"
    assert document["properties"]["atribucion"] == "CC BY 4.0 Comunidad de Madrid"
    assert [f["id"] for f in document["features"]] == ["182", "184"]
    for feature in document["features"]:
        assert set(feature["properties"]) == {"codigo_monte", "nombre", "fecha_dato", "procedencia"}
        assert feature["properties"]["fecha_dato"] is None
    sidecar = json.loads(
        (tmp_path / f"{published.path}.procedencia.json").read_text(encoding="utf-8")
    )
    assert sidecar["transformacion"]["poligonos_reparados"] == ["184"]
    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    assert index["municipios"][0]["capas"] == {
        "montes_utilidad_publica": "montes_utilidad_publica/28997.geojson"
    }


def test_sink_trazados_no_ganan_poligonos_reparados(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")
    square = Geometry(rings=(_square(),), srid=25830)

    [published] = sink.publish([_publication("vias_pecuarias", (_trail(square),))])

    sidecar = json.loads(
        (tmp_path / f"{published.path}.procedencia.json").read_text(encoding="utf-8")
    )
    assert "poligonos_reparados" not in sidecar["transformacion"]
    assert published.repaired_ids == ()


def test_sink_superficies_simplifica_conservando_partes(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u", size_threshold_bytes=100)
    dense = tuple((X + i, Y + (0.3 if i % 2 else -0.3)) for i in range(200))
    ring = (*dense, (X + 199, Y + 50), (X, Y + 50), dense[0])
    piece = _piece("184", ring, _closed(_square(400)))

    [published] = sink.publish([_area_publication(piece)])

    assert published.simplification is not None
    assert published.simplification.tolerance_m == 2.0
    document = json.loads((tmp_path / published.path).read_text(encoding="utf-8"))
    geometry = document["features"][0]["geometry"]
    assert geometry["type"] == "MultiPolygon" and len(geometry["coordinates"]) == 2


def test_sink_superficies_y_trazados_juntos_en_una_sola_publicacion(tmp_path: Path) -> None:
    sink = GeoJsonPublishedLayerSink(tmp_path, "u")
    square = Geometry(rings=(_square(),), srid=25830)
    speck = ((X, Y), (X + 0.01, Y), (X + 0.01, Y + 0.01), (X, Y))

    with pytest.raises(PublishedLayerError, match="montes_utilidad_publica/28997 feature '901'"):
        sink.publish(
            [
                _publication("vias_pecuarias", (_trail(square),)),
                _area_publication(_piece("901", speck)),
            ]
        )
    assert list(tmp_path.iterdir()) == []  # todo o nada

    files = sink.publish(
        [
            _publication("vias_pecuarias", (_trail(square),)),
            _area_publication(_piece("182", _closed(_square()))),
        ]
    )
    assert [f.path for f in files] == [
        "vias_pecuarias/28997.geojson",
        "montes_utilidad_publica/28997.geojson",
    ]
    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    assert set(index["municipios"][0]["capas"]) == {"vias_pecuarias", "montes_utilidad_publica"}
