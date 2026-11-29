"""Lector del Shapefile de Catastro (historia #299) sobre la fixture SINTÉTICA de
`tests/fixtures/catastro_shapefile/generar.py`, generada en `tmp_path`."""

import zipfile
from pathlib import Path

import pytest

from parcel_intel.adapters.catastro.shapefile import CatastroShapefileAdapter
from parcel_intel.adapters.catastro.shapefile.dbf import iter_dbf_fields, read_dbf_header
from parcel_intel.adapters.catastro.shapefile.prj import read_prj
from parcel_intel.adapters.catastro.shapefile.shp import POLYGON_TYPES, read_shapes
from parcel_intel.domain.cadastral_shapefile import is_series_9000
from parcel_intel.domain.geometry import ring_signed_area
from parcel_intel.ports.errors import (
    ShapefileAmbiguousMunicipalityError,
    ShapefileFormatError,
    ShapefileInputError,
    ShapefileMunicipalityNotFoundError,
)
from tests.fixtures.catastro_shapefile import generar


def test_dbf_solo_devuelve_los_campos_pedidos() -> None:
    data = generar.parcel_layer(generar.PARCELS_99001_RA, 99, 1)[".dbf"]
    header = read_dbf_header(data, "PARCELA")
    assert header.records == 8 and header.language_driver == 0x57
    assert "TITULAR" in header.field_names
    rows = list(iter_dbf_fields(data, header, ("REFCAT", "FECHABAJA"), "PARCELA"))
    assert all(set(values) == {"REFCAT", "FECHABAJA"} for _, values in rows)
    assert rows[0][1]["REFCAT"] == b"99001A99100001"


def test_dbf_campo_de_lista_blanca_ausente() -> None:
    data = generar.label_layer()[".dbf"]
    header = read_dbf_header(data, "ELEMTEX")
    with pytest.raises(ShapefileFormatError, match="ELEMTEX: falta el campo REFCAT"):
        list(iter_dbf_fields(data, header, ("REFCAT",), "ELEMTEX"))


def test_dbf_marca_de_borrado() -> None:
    fields = (generar.Field("FECHABAJA", "N", 8),)
    data = generar.dbf_bytes(fields, [{"FECHABAJA": 1}, {"FECHABAJA": 2}], deleted=frozenset({0}))
    header = read_dbf_header(data, "X")
    assert [deleted for deleted, _ in iter_dbf_fields(data, header, ("FECHABAJA",), "X")] == [
        True,
        False,
    ]


def test_dbf_truncado() -> None:
    data = generar.label_layer()[".dbf"]
    with pytest.raises(ShapefileFormatError, match="DBF corrupto"):
        read_dbf_header(data[:100], "ELEMTEX")


def test_shp_hueco_y_multiparte_con_orientacion_esri() -> None:
    data = generar.parcel_layer(generar.PARCELS_99001_RA, 99, 1)[".shp"]
    shapes = read_shapes(data, "PARCELA", POLYGON_TYPES)
    with_hole = shapes[3]
    assert with_hole is not None and len(with_hole) == 2
    # Exterior horario (área con signo negativa), hueco antihorario (positiva).
    assert ring_signed_area(with_hole[0]) == pytest.approx(-10000.0)
    assert ring_signed_area(with_hole[1]) == pytest.approx(200.0)
    multipart = shapes[4]
    assert multipart is not None and len(multipart) == 2


def test_shp_tipo_no_esperado() -> None:
    data = generar.line_layer()[".shp"]
    with pytest.raises(ShapefileFormatError, match="tipo de forma línea no esperado"):
        read_shapes(data, "ELEMLIN", POLYGON_TYPES)


def test_prj_proyectado_geografico_e_ilegible() -> None:
    utm = read_prj(generar.PRJ_UTM30)
    assert (utm.name, utm.epsg, utm.metric) == ("ETRS_1989_UTM_Zone_30N", 25830, True)
    geo = read_prj(generar.PRJ_ETRS89_GEO)
    assert (geo.name, geo.epsg, geo.metric) == ("GCS_ETRS_1989", 4258, False)
    bad = read_prj(b"no es WKT")
    assert (bad.name, bad.epsg, bad.metric) == (None, None, False)


@pytest.mark.parametrize("layout", ["plana", "por_capa", "zip"])
def test_tres_disposiciones_mismas_unidades(layout: str, tmp_path: Path) -> None:
    entrada = generar.generate(tmp_path, layout)  # type: ignore[arg-type]
    inventory = CatastroShapefileAdapter(entrada).inventory()
    assert inventory.problems == ()
    assert [(u.municipality_code, u.kind) for u in inventory.units] == [
        ("28043", "rústica"),
        ("99001", "rústica"),
        ("99001", "urbana"),
    ]
    rural = inventory.units[1]
    assert [layer.name for layer in rural.layers] == [
        "EJES",
        "ELEMLIN",
        "ELEMTEX",
        "MAPA",
        "MASA",
        "PARCELA",
        "SUBPARCE",
    ]
    assert all(str(layer.file_date) == "2026-08-01" for layer in rural.layers)
    assert str(rural.generation_date) == "2026-08-01"


def test_codificacion_informada_con_su_origen(tmp_path: Path) -> None:
    inventory = CatastroShapefileAdapter(generar.generate(tmp_path, "plana")).inventory()
    layers = {layer.name: layer for layer in inventory.units[1].layers}
    assert layers["ELEMTEX"].encoding == "cp1252 (.cpg)"
    assert layers["PARCELA"].encoding == "cp1252 (byte de idioma 0x57)"
    assert layers["EJES"].encoding == "cp1252 (asumido)"
    assert layers["PARCELA"].missing_parts == (".cpg",)
    assert (layers["PARCELA"].model_fields_present, layers["PARCELA"].extra_fields) == (20, 2)


def test_registros_del_municipio_juntan_rustica_y_urbana(tmp_path: Path) -> None:
    records = CatastroShapefileAdapter(generar.generate(tmp_path, "plana")).read_municipality(
        "99001"
    )
    assert records.parcels is not None and len(records.parcels) == 10
    assert records.parcels_epsg == 25830
    with_hole = next(p for p in records.parcels if p.hole_count)
    assert with_hole.geometry_area_m2 == pytest.approx(9800.0)
    assert len(with_hole.exterior.rings) == 1  # solo exteriores
    assert sum(1 for p in records.parcels if is_series_9000(p)) == 3
    assert records.labels is not None
    assert "CAÑADA REAL SINTÉTICA" in {label.text for label in records.labels}
    assert records.undecodable_labels == 0
    assert records.lines is not None and len(records.lines) == 6


def test_rotulo_no_decodificable_se_cuenta(tmp_path: Path) -> None:
    units = generar.units()
    layer = generar.label_layer((("189803", "Camino Ñ", 99999999),))
    layer[".cpg"] = b"UTF-8"  # el byte de «Ñ» en cp1252 no es UTF-8 válido
    units[generar.RA_99001]["ELEMTEX"] = layer
    records = CatastroShapefileAdapter(generar.write(tmp_path, "plana", units)).read_municipality(
        "99001"
    )
    assert records.undecodable_labels == 1


def test_municipio_inexistente_y_ambiguo(tmp_path: Path) -> None:
    units = generar.units()
    units["99_RA_01022026_SHP/99001"] = units[generar.RA_99001]
    adapter = CatastroShapefileAdapter(generar.write(tmp_path, "plana", units))
    with pytest.raises(ShapefileMunicipalityNotFoundError):
        adapter.read_municipality("99002")
    with pytest.raises(ShapefileAmbiguousMunicipalityError, match="99_RA_01022026_SHP/99001"):
        adapter.read_municipality("99001")


def test_recuentos_distintos_entre_shp_y_dbf(tmp_path: Path) -> None:
    units = generar.units()
    short = generar.parcel_layer(generar.PARCELS_99001_RA[:-1], 99, 1)[".dbf"]
    units[generar.RA_99001]["PARCELA"][".dbf"] = short
    adapter = CatastroShapefileAdapter(generar.write(tmp_path, "plana", units))
    with pytest.raises(ShapefileFormatError, match="el .shp tiene 8 registros y el .dbf 7"):
        adapter.read_municipality("99001")


def test_el_zip_de_un_juego_partido_no_se_abre(tmp_path: Path) -> None:
    """Con `.z01` al lado, el `.zip` es el último volumen: no se lee a medias."""
    generar.generate(tmp_path, "zip")
    (tmp_path / "20260801120000_PETICION_DESCARGA_SHA.z01").write_bytes(b"")
    with pytest.raises(ShapefileInputError, match="PETICION_DESCARGA_SHA.z01; une los volúmenes"):
        CatastroShapefileAdapter(tmp_path).inventory()


def test_solo_volumen_partido_da_error_de_entrada(tmp_path: Path) -> None:
    (tmp_path / "x.z01").write_bytes(b"")
    with pytest.raises(ShapefileInputError, match="une los volúmenes con 7-Zip"):
        CatastroShapefileAdapter(tmp_path).inventory()


def test_zip_ilegible_es_un_problema(tmp_path: Path) -> None:
    generar.generate(tmp_path, "plana")
    (tmp_path / "roto.zip").write_bytes(b"no es un zip")
    inventory = CatastroShapefileAdapter(tmp_path).inventory()
    assert any("ZIP partido o ilegible: roto.zip" in p for p in inventory.problems)


def test_entrada_zip_directa(tmp_path: Path) -> None:
    generar.generate(tmp_path, "zip")
    entrada = tmp_path / generar.REQUEST_ZIP
    assert zipfile.is_zipfile(entrada)
    inventory = CatastroShapefileAdapter(entrada).inventory()
    assert len(inventory.units) == 3


def test_codigos_en_conflicto(tmp_path: Path) -> None:
    units = generar.units()
    units[generar.RA_99001]["MAPA"] = generar.units()[generar.RA_28043]["MAPA"]
    inventory = CatastroShapefileAdapter(generar.write(tmp_path, "plana", units)).inventory()
    assert f"códigos de municipio en conflicto en {generar.RA_99001}" in inventory.problems
    conflicted = next(u for u in inventory.units if u.path == generar.RA_99001)
    assert conflicted.municipality_code is None


def test_codigo_desde_la_ruta_sin_capas_con_codigo(tmp_path: Path) -> None:
    units = {"99_RA_01082026_SHP/99007": {"EJES": generar.units()[generar.RA_99001]["EJES"]}}
    inventory = CatastroShapefileAdapter(generar.write(tmp_path, "plana", units)).inventory()
    assert inventory.units[0].municipality_code == "99007"
    assert inventory.units[0].kind == "rústica"


def test_entrada_inexistente(tmp_path: Path) -> None:
    with pytest.raises(ShapefileInputError, match="la entrada no existe"):
        CatastroShapefileAdapter(tmp_path / "nada").inventory()
