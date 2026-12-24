"""Pruebas de `domain/raw_source` (historia #981, ADR 0167)."""

from parcel_intel.domain.catastro_shapefile_model import MODEL_FIELDS, UPLOAD_EXTRA_FIELDS
from parcel_intel.domain.raw_source import (
    FAT32_LIMIT_BYTES,
    RAW_SOURCES,
    TITULARITY_FIELD_PARTS,
    DbfTable,
    InspectedFile,
    LotInspection,
    LotProvenance,
    SplitSet,
    allowed_fields,
    estimated_tar_bytes,
    lot_problems,
)

SHAPEFILE = RAW_SOURCES["catastro_shapefile"]
GOOD = LotProvenance(
    "procedencia.json", (("url", "https://x.test"), ("fecha_descarga", "2026-08-14"))
)


def inspection(**overrides: object) -> LotInspection:
    values: dict[str, object] = {
        "files": (InspectedFile("a.zip", 100),),
        "tables": (),
        "split_sets": (),
        "provenances": (GOOD,),
        "hidden": 0,
        "unreadable": (),
        "symlinks": (),
    }
    values.update(overrides)
    return LotInspection(**values)  # type: ignore[arg-type]


def test_tabla_de_fuentes() -> None:
    assert set(RAW_SOURCES) == {"catastro_shapefile", "lidar_mdt02"}
    assert "z99" in SHAPEFILE.allowed_extensions
    assert RAW_SOURCES["lidar_mdt02"].allowed_extensions == {"tif", "json"}


def test_la_lista_blanca_no_lleva_raices_de_titularidad() -> None:
    layers = set(MODEL_FIELDS) | set(UPLOAD_EXTRA_FIELDS)
    for layer in layers:
        allowed = allowed_fields(layer)
        assert allowed is not None
        for name in allowed:
            assert not any(part in name.lower() for part in TITULARITY_FIELD_PARTS), name


def test_tar_estimado() -> None:
    assert estimated_tar_bytes([]) == 1024
    assert estimated_tar_bytes([1, 512, 513]) == 1024 + 1024 + 1024 + 1536


def test_tope_fat32_sin_leer_ficheros() -> None:
    huge = InspectedFile("a.zip", FAT32_LIMIT_BYTES)
    assert any("4 GiB" in p for p in lot_problems(SHAPEFILE, inspection(files=(huge,))))
    ok = InspectedFile("a.zip", FAT32_LIMIT_BYTES - 4096)
    assert lot_problems(SHAPEFILE, inspection(files=(ok,))) == ()


def test_campo_y_capa_fuera_de_la_lista() -> None:
    table = DbfTable("x.zip!/PARCELA.dbf", "PARCELA", ("AREA", "TITULAR"))
    other = DbfTable("x.zip!/RUTITULAR.dbf", "RUTITULAR", ("CC",))
    problems = lot_problems(SHAPEFILE, inspection(tables=(table, other)))
    assert problems == (
        "x.zip!/PARCELA.dbf: campo TITULAR fuera de la lista de PARCELA",
        "x.zip!/RUTITULAR.dbf: capa RUTITULAR desconocida",
    )


def test_la_ruta_con_referencia_sale_saneada() -> None:
    path = "28043A00100001.zip"
    problems = lot_problems(SHAPEFILE, inspection(unreadable=("1234567VK1234A.zip",)))
    assert all("1234567VK1234A" not in p for p in problems)
    assert path not in "".join(lot_problems(SHAPEFILE, inspection(symlinks=("12345A12345678.x",))))


def test_procedencia_con_titular_o_referencia() -> None:
    bad = LotProvenance(
        "p.json",
        (
            ("url", "u"),
            ("fecha_descarga", "2026-01-01"),
            ("titular", "x"),
            ("nota", "12345A12345678"),
        ),
    )
    problems = lot_problems(SHAPEFILE, inspection(provenances=(bad,)))
    assert any("clave titular" in p for p in problems)
    assert any("(clave nota)" in p and "12345A12345678" not in p for p in problems)


def test_sin_procedencia_y_fecha_no_iso() -> None:
    assert lot_problems(SHAPEFILE, inspection(provenances=())) != ()
    bad = LotProvenance("p.json", (("url", "u"), ("fecha_descarga", "ayer")))
    assert any(
        "fecha_descarga" in p for p in lot_problems(SHAPEFILE, inspection(provenances=(bad,)))
    )


def test_volumenes_no_cubiertos_y_extensiones() -> None:
    problems = lot_problems(
        SHAPEFILE,
        inspection(
            split_sets=(SplitSet("a.zip", False),),
            files=(InspectedFile("t.csv", 1), InspectedFile("x.zip!/y.cat", 0, nested=True)),
        ),
    )
    assert len(problems) == 3
