"""Historia #981 — comprobar sin red que un lote de descarga manual es apto para el repo
privado (hija A de #967, ADR 0167). Todo sobre lotes SINTÉTICOS en `tmp_path`: sin titularidad
ni referencias reales, sin red ni `gh`."""

import os
import re
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.catastro_shapefile_model import MODEL_FIELDS
from parcel_intel.domain.raw_source import (
    RAW_SOURCES,
    TITULARITY_FIELD_PARTS,
    InspectedFile,
    LotInspection,
    LotProvenance,
    allowed_fields,
    estimated_tar_bytes,
    lot_problems,
)
from tests.raw_source_support import (
    PARCELA_FIELDS,
    dbf_bytes,
    fit_lot,
    nested_zip,
    write_provenance,
    write_split,
    zip_bytes,
)

pytestmark = pytest.mark.acceptance


def run(*argv: str) -> int:
    args = cli._build_parser().parse_args(["datos-privados", "comprobar-fuente", *argv])
    code: int = args.func(args)
    return code


def check(raw: Path, *extra: str, source: str = "catastro_shapefile") -> int:
    return run("--fuente", source, "--crudos", str(raw), *extra)


def test_ca1_tabla_de_fuentes() -> None:
    """`RAW_SOURCES` (dominio) tiene exactamente `catastro_shapefile` (raíz
    `catastro_shapefile`, lote = cada subdirectorio, extensiones `zip`, `z01`-`z99`, `shp`,
    `shx`, `dbf`, `prj`, `cpg` y `json` solo como procedencia, con comprobación de campos) y
    `lidar_mdt02` (raíz `lidar/originales`, lote único, extensiones `tif` y `json` de
    procedencia). Los ids coinciden con los de `MANUAL_SOURCES` de #962."""
    assert set(RAW_SOURCES) == {"catastro_shapefile", "lidar_mdt02"}
    shape = RAW_SOURCES["catastro_shapefile"]
    assert shape.root == "catastro_shapefile" and shape.checks_fields
    assert shape.allowed_extensions == {
        "zip",
        "shp",
        "shx",
        "dbf",
        "prj",
        "cpg",
        "json",
        *(f"z{n:02d}" for n in range(1, 100)),
    }
    lidar = RAW_SOURCES["lidar_mdt02"]
    assert lidar.root == "lidar/originales" and not lidar.checks_fields
    assert lidar.allowed_extensions == {"tif", "json"}
    assert shape.lot_mode.name == "SUBDIRECTORIES" and lidar.lot_mode.name == "WHOLE"
    # ids de MANUAL_SOURCES (#962), copiados como cadenas para no importar #962
    assert sorted(RAW_SOURCES) == ["catastro_shapefile", "lidar_mdt02"]


def test_ca2_lote_apto(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`datos-privados comprobar-fuente --fuente catastro_shapefile [--lote <nombre> ...]
    [--crudos data/raw]` sobre una fixture sintética apta imprime `catastro_shapefile/<lote>:
    apto (N ficheros, B bytes, K tablas DBF revisadas, V juegos de volúmenes cubiertos, H
    ocultos excluidos)` y sale con 0. Sin `--lote` revisa todos los lotes, ordenados por
    nombre."""
    fit_lot(tmp_path, "lote_b")
    lot = fit_lot(tmp_path, "lote_a")
    (lot / ".DS_Store").write_bytes(b"x")
    assert check(tmp_path) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines] == [
        "catastro_shapefile/lote_a",
        "catastro_shapefile/lote_b",
    ]
    assert re.fullmatch(
        r"catastro_shapefile/lote_a: apto \(3 ficheros, \d+ bytes, 1 tablas DBF revisadas, "
        r"0 juegos de volúmenes cubiertos, 1 ocultos excluidos\)",
        lines[0],
    )
    assert check(tmp_path, "--lote", "lote_b") == 0
    assert len(capsys.readouterr().out.splitlines()) == 1


def test_ca3_campo_fuera_de_la_lista_blanca(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un `PARCELA.dbf` (dentro de un ZIP anidado de dos niveles) con un campo de más
    (`TITULAR`) da `NO APTO catastro_shapefile/<lote>: <ruta relativa>: campo TITULAR fuera de
    la lista de PARCELA` y sale con 1. Una capa desconocida (`RUTITULAR.dbf`) también da NO
    APTO. Un campo de la lista blanca no lleva ninguna de las raíces de titularidad."""
    lot = fit_lot(tmp_path)
    (lot / "outer.zip").write_bytes(nested_zip([*PARCELA_FIELDS, "TITULAR"]))
    assert check(tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        "NO APTO catastro_shapefile/lote_a: outer.zip!/UA/inner.zip!/28/PARCELA.dbf: "
        "campo TITULAR fuera de la lista de PARCELA"
    ]
    (lot / "outer.zip").write_bytes(nested_zip(["CC"], layer="RUTITULAR"))
    assert check(tmp_path) == 1
    assert "capa RUTITULAR desconocida" in capsys.readouterr().out
    for layer in MODEL_FIELDS:
        for name in allowed_fields(layer) or ():
            assert not any(part in name.lower() for part in TITULARITY_FIELD_PARTS)


def volumes(lot: Path, joined: dict[str, bytes] | None) -> None:
    members = {"a/PARCELA.dbf": dbf_bytes(PARCELA_FIELDS), "a/PARCELA.prj": b"prj"}
    write_split(lot, "juego", members)
    if joined is not None:
        (lot / "unido.zip").write_bytes(zip_bytes(joined))


def test_ca4_volumenes_partidos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Con una fixture sintética (un ZIP normal partido en `.z01` y `.zip`, con el EOCD
    parcheado): con un ZIP unido con los mismos miembros el lote es apto y cuenta 1 juego
    cubierto; si al unido le falta un miembro o un CRC difiere, NO APTO; sin ZIP unido,
    también NO APTO."""
    lot = fit_lot(tmp_path)
    same = {"a/PARCELA.dbf": dbf_bytes(PARCELA_FIELDS), "a/PARCELA.prj": b"prj"}
    volumes(lot, same)
    assert check(tmp_path) == 0
    assert "1 juegos de volúmenes cubiertos" in capsys.readouterr().out
    (lot / "unido.zip").write_bytes(zip_bytes({"a/PARCELA.dbf": dbf_bytes(PARCELA_FIELDS)}))
    assert check(tmp_path) == 1
    assert "juego de volúmenes no cubierto" in capsys.readouterr().out
    (lot / "unido.zip").write_bytes(zip_bytes({**same, "a/PARCELA.prj": b"PRJ"}))
    assert check(tmp_path) == 1
    assert "juego de volúmenes no cubierto" in capsys.readouterr().out
    (lot / "unido.zip").unlink()
    assert check(tmp_path) == 1
    assert "juego de volúmenes no cubierto" in capsys.readouterr().out


def test_ca4b_volumenes_en_zip_exteriores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """(Corrección tras CA10) Un juego cuyos volúmenes están repartidos entre ZIP exteriores
    del mismo lote cuenta como cubierto si su directorio central casa con el ZIP unido."""
    lot = fit_lot(tmp_path)
    members = {"a/PARCELA.dbf": dbf_bytes(PARCELA_FIELDS), "a/PARCELA.prj": b"prj"}
    work = tmp_path / "trabajo"
    work.mkdir()
    first, last = write_split(work, "28_RA_SHP", members)
    (lot / "peticion_1.zip").write_bytes(zip_bytes({first.name: first.read_bytes()}))
    (lot / "peticion_2.zip").write_bytes(zip_bytes({last.name: last.read_bytes()}))
    (lot / "28_RA_completo.zip").write_bytes(zip_bytes(members))
    assert check(tmp_path) == 0
    assert "1 juegos de volúmenes cubiertos" in capsys.readouterr().out
    (lot / "28_RA_completo.zip").write_bytes(zip_bytes({"a/PARCELA.prj": b"prj"}))
    assert check(tmp_path) == 1
    assert "juego de volúmenes no cubierto" in capsys.readouterr().out
    (lot / "peticion_2.zip").unlink()
    assert check(tmp_path) == 1


@pytest.mark.parametrize("name", ["datos.csv", "datos.cat", "datos.xlsx"])
def test_ca5_extension_enlace_y_oculto(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """Un `.csv`, un `.cat` o un `.xlsx` en el lote (también dentro de un ZIP) dan NO APTO.
    Un enlace simbólico también. Un `.DS_Store` se excluye y se cuenta en «ocultos
    excluidos»."""
    lot = fit_lot(tmp_path)
    (lot / name).write_text("x")
    assert check(tmp_path) == 1
    assert "extensión" in capsys.readouterr().out
    (lot / name).unlink()
    (lot / "otro.zip").write_bytes(zip_bytes({f"d/{name}": b"x"}))
    assert check(tmp_path) == 1
    assert f"otro.zip!/d/{name}: extensión" in capsys.readouterr().out
    (lot / "otro.zip").unlink()
    os.symlink(lot / "capa.prj", lot / "enlace.prj")
    assert check(tmp_path) == 1
    assert "enlace simbólico" in capsys.readouterr().out
    (lot / "enlace.prj").unlink()
    (lot / ".DS_Store").write_bytes(b"x")
    assert check(tmp_path) == 0
    assert "1 ocultos excluidos" in capsys.readouterr().out


def test_ca6_procedencia(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Un lote sin procedencia, o con una sin `url` o sin `fecha_descarga` ISO, da NO APTO.
    También una procedencia con una clave `titular` o un valor con forma de referencia
    catastral. En el mensaje, la referencia sale como `<ruta>` o con la clave, nunca con el
    valor."""
    lot = fit_lot(tmp_path)
    (lot / "procedencia.json").unlink()
    assert check(tmp_path) == 1
    assert "sin procedencia" in capsys.readouterr().out
    write_provenance(lot, {"fecha_descarga": "2026-08-14"})
    assert check(tmp_path) == 1
    assert "sin url" in capsys.readouterr().out
    write_provenance(lot, {"url": "https://x.test", "fecha_descarga": "ayer"})
    assert check(tmp_path) == 1
    assert "sin fecha_descarga ISO" in capsys.readouterr().out
    base = {"url": "https://x.test", "fecha_descarga": "2026-08-14"}
    write_provenance(lot, {**base, "titular": "x"})
    assert check(tmp_path) == 1
    assert "clave titular" in capsys.readouterr().out
    write_provenance(lot, {**base, "nota": "1234567VK1234A0001AB"})
    assert check(tmp_path) == 1
    out = capsys.readouterr().out
    assert "(clave nota)" in out and "1234567VK1234A0001AB" not in out
    (lot / "12345A12345678.json").write_text("{}")
    assert check(tmp_path) == 1
    out = capsys.readouterr().out
    assert "12345A12345678" not in out and "<ruta>" in out


def test_ca7_tope_fat32() -> None:
    """Un lote cuyo tar calculado (cabeceras de 512 B, relleno y fin) llegue a 4 GiB da NO
    APTO, sin leer los ficheros. Se prueba con tamaños simulados en el dominio."""
    four = 4 * 2**30
    assert estimated_tar_bytes([four - 4096]) < four
    source = RAW_SOURCES["catastro_shapefile"]
    provenance = LotProvenance("p.json", (("url", "u"), ("fecha_descarga", "2026-01-01")))
    big = LotInspection((InspectedFile("a.zip", four - 1024),), (), (), (provenance,), 0, (), ())
    assert estimated_tar_bytes([four - 1024]) >= four
    assert any("4 GiB" in problem for problem in lot_problems(source, big))
    small = LotInspection((InspectedFile("a.zip", 10),), (), (), (provenance,), 0, (), ())
    assert lot_problems(source, small) == ()


def test_ca8_lidar(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`--fuente lidar_mdt02` sobre una fixture con un `.tif` sintético y su
    `.procedencia.json` es apto. Un `.asc` en `originales/` da NO APTO."""
    lot = tmp_path / "lidar" / "originales"
    lot.mkdir(parents=True)
    (lot / "MDT02-x.tif").write_bytes(b"II*\x00")
    (lot / "MDT02-x.procedencia.json").write_text(
        '{"url": "https://x.test", "fecha_descarga": "2026-12-01"}'
    )
    assert check(tmp_path, source="lidar_mdt02") == 0
    assert capsys.readouterr().out.startswith("lidar_mdt02: apto (2 ficheros")
    (lot / "MDT02-x.asc").write_text("x")
    assert check(tmp_path, source="lidar_mdt02") == 1
    assert "MDT02-x.asc: extensión .asc" in capsys.readouterr().out


def test_ca9_lista_blanca_real() -> None:
    """Los campos de `RUCULTIVO` y `RUSUBPARCELA` son los que la sesión principal pegó en
    #967. `MODEL_FIELDS` pasa al dominio sin cambiar sus valores y
    `catastro-shapefile-informe` da la misma salida."""
    assert set(allowed_fields("RUCULTIVO") or ()) == {
        "DELEGACIO",
        "CC",
        "DENOMINA",
        "VUE_PIES",
        "REGADIO",
    }
    rusub = allowed_fields("RUSUBPARCELA")
    assert rusub is not None and "TIPOSUBP" in rusub and "SUPERFICIE" in rusub
    from parcel_intel.adapters.catastro.shapefile import layers

    assert layers.MODEL_FIELDS is MODEL_FIELDS
    assert len(MODEL_FIELDS) == 14 and MODEL_FIELDS["PARCELA"] >= {"REFCAT", "AREA", "VIA"}


def test_ca10_con_ci_definida_funciona_igual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con `CI` definida, `comprobar-fuente` funciona igual: no toca nada privado."""
    fit_lot(tmp_path)
    monkeypatch.setenv("CI", "true")
    assert check(tmp_path) == 0


def test_ca11_documentacion() -> None:
    """ADR 0167 creado, enmienda del ADR 0055 §4, `docs/comandos.md` y `REGISTRY.md` al día."""
    root = Path(__file__).resolve().parents[2]
    adr = next((root / "docs" / "adr").glob("0167-*.md")).read_text()
    assert "RAW_SOURCES" in adr and "comprobar-fuente" in adr
    adr55 = next((root / "docs" / "adr").glob("0055-*.md")).read_text()
    assert "#967" in adr55 and "RAW_SOURCES" in adr55
    assert "datos-privados comprobar-fuente" in (root / "docs" / "comandos.md").read_text()
    registry = (root / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text()
    assert "RUSUBPARCELA" in registry and "#981" in registry
