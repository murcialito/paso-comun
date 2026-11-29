"""Historia #299: comando local de informe de la cartografía catastral Shapefile.

Todo es SINTÉTICO (`tests/fixtures/catastro_shapefile/generar.py`, generado en `tmp_path`) y sin
red: cada ejecución del comando va dentro de `tests.network_guard.no_network()`. La caché de #37
para `--comparar` se prepara con `CachedRawFetcher` y la respuesta WFS sintética de
`tests/fixtures/caminos/`; el límite del IGN se inyecta con un `MunicipalBoundaryPort` falso.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from parcel_intel.adapters.catastro.area_adapter import (
    CATASTRO_WFS_TILE_SIDE_M,
    CatastroAreaAdapter,
)
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.application.cadastral_shapefile_report import (
    BuildCadastralShapefileReportUseCase,
)
from parcel_intel.cli import main
from parcel_intel.domain.geometry import BBox, municipality_tiles
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort
from tests.caminos_catastro_support import TODAY, WFS_FIXTURE, FixtureCatastroHttp
from tests.cut_signal_support import Boundaries
from tests.fixtures import generate_caminos
from tests.fixtures.catastro_shapefile import generar
from tests.fixtures.generate_catastro import SyntheticParcel, SyntheticSurface, wfs_cp_collection
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

REAL_BUILD = main.build_cadastral_shapefile_report
# Dos teselas de 900 m: la ventana sintética de #37 cae entera en la primera.
TWO_TILES: BBox = (469000.0, 4439000.0, 470800.0, 4439600.0)

ALL_REFERENCES = tuple(
    p.reference for p in (*generar.PARCELS_99001_RA, *generar.PARCELS_99001_UA)
) + tuple(p.reference for p in generar.parcels_28043())
SENTINELS = (
    *ALL_REFERENCES,
    generar.TITULAR_SENTINEL,
    generar.TITULAR_SENTINEL.title(),
    generar.NIF_SENTINEL,
    *generar.LABEL_SENTINELS,
    generar.DELETED_LABEL,
)


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    with no_network():
        args = main._build_parser().parse_args(["catastro-shapefile-informe", *argv])
        code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _assert_clean(*texts: str) -> None:
    """Ningún centinela (referencias, titular, NIF, rótulos no impresos) ni forma de
    referencia catastral, ni el nombre de los campos señuelo."""
    for text in texts:
        for sentinel in SENTINELS:
            assert sentinel not in text, sentinel
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert re.search(r"\bTITULAR\b|\bNIF\b", text) is None


def _with_boundaries(monkeypatch: pytest.MonkeyPatch, boundaries: MunicipalBoundaryPort) -> None:
    def build(
        entrada: Path, comparar: Path | None, cache: Path
    ) -> BuildCadastralShapefileReportUseCase:
        return REAL_BUILD(entrada, comparar, cache, boundaries=boundaries)

    monkeypatch.setattr(main, "build_cadastral_shapefile_report", build)


def _inspire_wfs(extra: tuple[SyntheticParcel, ...] = ()) -> bytes:
    parcels = [
        SyntheticParcel(
            reference=tile.ref,
            area_m2=tile.area,
            surfaces=(SyntheticSurface(exterior=generate_caminos.clockwise_ring(tile)),),
        )
        for tile in generate_caminos.TILES
    ]
    return wfs_cp_collection([*parcels, *extra])


def _prepare_cache(cache: Path, bbox: BBox, wfs: bytes | None = None, skip: int = 0) -> int:
    """Llena la caché cruda de #37 con la rejilla de `bbox` salvo las `skip` últimas teselas."""
    fetcher = CachedRawFetcher(
        FixtureCatastroHttp(wfs=wfs), cache, lambda: TODAY, sleep=lambda _s: None
    )
    adapter = CatastroAreaAdapter("MADRID", "COLMENAR DE OREJA", fetcher)
    tiles = municipality_tiles(bbox, CATASTRO_WFS_TILE_SIDE_M)
    for tile in tiles[: len(tiles) - skip]:
        adapter.get_parcels_in_bbox(tile)
    return len(tiles)


@pytest.fixture
def plana(tmp_path: Path) -> Iterator[Path]:
    yield generar.generate(tmp_path / "descarga", "plana")


def test_ca1_lista_capas_por_municipio_con_recuento_crs_y_fecha(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un directorio con la descarga de una provincia (fixture sintética, provincia 99),
    cuando se ejecuta `catastro-shapefile-informe`, entonces lista por municipio las capas presentes
    (`PARCELA`, `ELEMLIN`, `ELEMTEX`, `EJES`, `SUBPARCE`…) con recuento de registros, el CRS leído
    del `.prj` y la fecha de los ficheros."""
    code, out, err = _run(["--entrada", str(plana)], capsys)
    assert code == 0, err
    block = out.split("Unidad 99_RA_01082026_SHP/99001", 1)[1].split("\nUnidad ", 1)[0]
    assert "municipio: 99001; tipo: rústica; fecha de generación: 2026-08-01" in block
    expected = {
        "EJES": 1,
        "ELEMLIN": 6,
        "ELEMTEX": 31,
        "MAPA": 1,
        "MASA": 1,
        "PARCELA": 8,
        "SUBPARCE": 2,
    }
    layer_lines = [line for line in block.splitlines() if line.startswith("  capa ")]
    assert [line.split(":")[0].removeprefix("  capa ") for line in layer_lines] == sorted(expected)
    for line in layer_lines:
        name = line.split(":")[0].removeprefix("  capa ")
        assert f"{expected[name]} registros" in line
        assert "CRS ETRS_1989_UTM_Zone_30N (EPSG:25830)" in line
        assert "fecha de los ficheros 2026-08-01" in line
    assert "Unidad 99_UA_01082026_SHP/99001" in out
    assert "municipio: 99001; tipo: urbana" in out
    _assert_clean(out, err)


def test_ca2_serie_9000_y_artificio_sin_referencias(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un municipio con parcelas de serie 9000, cuando se ejecuta con `--municipio`,
    entonces informa del recuento de parcelas ≥ 9000, del de `PARCELA = '09000'` (artificio,
    excluidas y contadas aparte) y de la superficie total, sin imprimir ninguna referencia
    catastral."""
    code, out, err = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert code == 0, err
    assert "serie 9000 (vigentes, TIPO R, número > 9000): 3" in out
    assert "artificio PARCELA = 09000 (vigentes; excluidas): 1" in out
    # Oráculo a mano: 9 800 (con hueco) + 1 300 (multiparte) + 600 (expediente abierto).
    assert "serie 9000, superficie geométrica (exteriores menos huecos): 11700.0 m²" in out
    assert "serie 9000, superficie declarada (AREA): 11900.0 m²" in out
    _assert_clean(out, err)


def test_ca3_compara_con_la_cache_de_37(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado `--comparar` con la caché de #37 del mismo municipio, cuando se ejecuta, entonces
    informa de coincidencias, de parcelas solo en una fuente y de diferencias de geometría por
    encima de 1 m² (solo recuentos y superficies agregados)."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    cache = tmp_path / "raw" / "catastro"
    _prepare_cache(cache, TWO_TILES)
    _with_boundaries(monkeypatch, Boundaries(TWO_TILES))
    code, out, err = _run(
        ["--entrada", str(entrada), "--municipio", "28043", "--comparar", str(cache)], capsys
    )
    assert code == 0, err
    section = out.split("Comparación con la caché de #37 (serie 9000):", 1)[1]
    assert main.SHAPEFILE_CODE_NOTE in section
    for expected in (
        "teselas: 2",
        "INSPIRE, serie 9000 (número > 9000): 4",
        "Shapefile, serie 9000: 4",
        "coincidencias (misma referencia): 3",
        "solo en el Shapefile: 1",
        "solo en INSPIRE: 1",
        "diferencias de geometría > 1 m²: 1",
        "diferencia simétrica máxima: 20.0 m²",
        # 6 000 + 2 900 + 3 020 + 100 (+ 0,005 de la esquina movida).
        "superficie Shapefile (serie 9000): 12020.0 m²",
        # 6 000 + 2 900 + 3 000 + 1 950.
        "superficie INSPIRE (serie 9000): 13850.0 m²",
    ):
        assert expected in section, expected
    _assert_clean(out, err)


def test_ca4_elemlin_por_codigo_con_longitud(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado `ELEMLIN` (con `--municipio`), cuando se ejecuta, entonces lista cada código
    `TTGGSS` con su recuento y longitud total, para cruzarlo a mano con el anexo de codificación de
    Catastro."""
    code, out, err = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert code == 0, err
    section = out.split("  ELEMLIN (vigentes, por TTGGSS;", 1)[1].split("  ELEMTEX", 1)[0]
    lines = [line.strip() for line in section.splitlines()[1:] if line.strip()]
    assert lines == [
        "030102 Curso fluvíal: 1 elementos, 30.0 m",
        "060402 Margen de Camino, vía pecuaria: 2 elementos, 150.0 m",
        "060404 Eje de Camino, vía pecuaria: 1 elementos, 5.0 m",
        "999999 sin descripción en el anexo II (v2.0): 1 elementos, 7.0 m",
    ]


def test_ca5_elemtex_recuento_y_ejemplos_de_lista_blanca(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado `ELEMTEX` (con `--municipio`), cuando se ejecuta, entonces da el recuento y hasta
    20 rótulos de ejemplo, solo los que empiezan por un prefijo de camino o paraje de una lista
    blanca (Camino, Cañada, Vereda, Cordel, Colada, Arroyo, Paraje…); el resto se cuenta pero no
    se imprime."""
    code, out, err = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert code == 0, err
    assert "ELEMTEX: 30 rótulos vigentes" in out
    examples = [
        line.removeprefix("      - ") for line in out.splitlines() if line.startswith("      - ")
    ]
    assert 0 < len(examples) <= 20
    assert all(e.split()[0] in ("Camino", "CAÑADA", "Paraje") for e in examples)
    assert "no impresos (prefijo fuera de la lista o con dígitos): 3" in out
    assert "Calle Mayor" not in out and "Casa de Titular Centinela" not in out


def test_ca6_campos_de_titularidad_nunca_se_imprimen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado cualquier campo de titularidad, referencia catastral o NIF en los `.dbf`, cuando
    se ejecuta, entonces nunca se imprime (lista blanca de campos); un test lo comprueba con una
    fixture que los trae."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    dbf = (entrada / generar.RA_99001 / "PARCELA.dbf").read_bytes()
    assert generar.TITULAR_SENTINEL.encode() in dbf and generar.NIF_SENTINEL.encode() in dbf
    code, out, err = _run(["--entrada", str(entrada), "--municipio", "99001"], capsys)
    assert code == 0, err
    assert "campos fuera del modelo 2" in out  # TITULAR y NIF: se cuentan, no se nombran
    _assert_clean(out, err)


@pytest.mark.parametrize("case", ["inexistente", "vacio", "sin_shp"])
def test_ca7_entrada_inexistente_o_sin_shapefile_sale_con_1(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un directorio inexistente o sin Shapefile, cuando se ejecuta, entonces sale con 1
    y un mensaje claro. No hay red en ningún caso."""
    entrada = tmp_path / "entrada"
    if case != "inexistente":
        entrada.mkdir()
    if case == "sin_shp":
        (entrada / "LEEME.txt").write_text("nada", encoding="utf-8")
    code, out, err = _run(["--entrada", str(entrada)], capsys)
    assert code == 1
    assert out == ""
    message = "la entrada no existe" if case == "inexistente" else "no hay ningún .shp"
    assert f"ERROR: {message}" in err and str(entrada) in err


def test_ca8_registry_seccion_shapefile_pendiente_de_verificar() -> None:
    """CA8. `REGISTRY.md` recoge la sección «Cartografía vectorial en Shapefile» con lo ya
    conocido, marcada «pendiente de verificar con la descarga»."""
    registry = Path("src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    heading = "## Cartografía vectorial en Shapefile (Catastro, historia #299)"
    assert heading in registry
    section = registry.split(heading, 1)[1].split("\n## ", 1)[0]
    assert "pendiente de verificar con la descarga" in section
    for fact in (
        "manual_descriptivo_shapefile.pdf",
        "manual_descargas_shapefile.pdf",
        "09000",
        "99999999",
        "SUBPARCE",
        "catastro-shapefile-informe",
    ):
        assert fact in section, fact


def test_ca9_bajas_expedientes_abiertos_huecos_y_multiparte(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado un municipio cuya capa `PARCELA` trae parcelas dadas de baja (`FECHABAJA` distinta
    de `99999999`) y parcelas de expediente abierto (`FECHAALTA` ≥ `30000000`, «mil años sumados»
    según el anexo III del modelo de datos), cuando se ejecuta con `--municipio`, entonces las de
    baja se cuentan aparte y quedan fuera de los recuentos, superficies y de la comparación; las de
    expediente abierto se cuentan como vigentes y además aparte. Dada una parcela ≥ 9000 multiparte
    y otra con hueco, entonces se cuentan aparte y la superficie geométrica resta el hueco (oráculo
    calculado a mano en el test)."""
    code, out, err = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert code == 0, err
    for expected in (
        "registros: 10",
        "no vigentes (FECHABAJA distinta de 99999999; fuera del resto): 1",
        "vigentes por TIPO: R=6, U=2, X=1",
        "expediente abierto (FECHAALTA >= 30000000; vigentes, contadas también arriba): 1",
        "serie 9000 (vigentes, TIPO R, número > 9000): 3",
        "serie 9000 con huecos: 1",
        "serie 9000 multiparte: 1",
        # 100 × 100 − 20 × 10 + (50 × 20 + 30 × 10) + 60 × 10; la de baja (40 × 40) no suma.
        "serie 9000, superficie geométrica (exteriores menos huecos): 11700.0 m²",
        "FECHAALTA más reciente (vigentes, sin expediente abierto): 20250601",
    ):
        assert expected in out, expected


def test_ca9_la_baja_queda_fuera_de_la_comparacion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 (comparación). La `…09202` del Shapefile está de baja: no casa con la de INSPIRE, que
    queda «solo en INSPIRE»."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    cache = tmp_path / "catastro"
    _prepare_cache(cache, TWO_TILES)
    _with_boundaries(monkeypatch, Boundaries(TWO_TILES))
    code, out, _ = _run(
        ["--entrada", str(entrada), "--municipio", "28043", "--comparar", str(cache)], capsys
    )
    assert code == 0
    assert "solo en INSPIRE: 1" in out and "coincidencias (misma referencia): 3" in out


def test_ca10_parcelas_9000_de_inspire_y_umbral_de_1_m2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. Dado `--comparar` y una caché de #37 que trae una parcela con número exactamente 9000,
    cuando se ejecuta, entonces el informe dice cuántas parcelas de número 9000 trae INSPIRE
    (pregunta 5 de #298) y las deja fuera del casamiento. Dada una pareja con diferencia de
    geometría de menos de 1 m² y otra de más, solo la segunda cuenta como diferencia."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    artifice = SyntheticParcel(
        reference="28043A99109000",
        area_m2=100,
        surfaces=(
            SyntheticSurface(exterior=generar.rect(469700.0, 4439000.0, 469710.0, 4439010.0)),
        ),
    )
    cache = tmp_path / "catastro"
    _prepare_cache(cache, TWO_TILES, wfs=_inspire_wfs((artifice,)))
    _with_boundaries(monkeypatch, Boundaries(TWO_TILES))
    code, out, err = _run(
        ["--entrada", str(entrada), "--municipio", "28043", "--comparar", str(cache)], capsys
    )
    assert code == 0, err
    assert "INSPIRE, número exactamente 9000 (fuera del casamiento): 1" in out
    assert "INSPIRE, serie 9000 (número > 9000): 4" in out
    # 09102 difiere 0,005 m² (no cuenta); 09201 difiere 20 m² (cuenta).
    assert "diferencias de geometría > 1 m²: 1" in out
    assert "diferencia simétrica total: 20.0 m²" in out
    _assert_clean(out, err)


@pytest.mark.parametrize("case", ["tesela", "prj", "limite"])
def test_ca11_no_comparable_con_motivo_y_sin_cifras_parciales(
    case: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA11. Dado `--comparar` y una caché de #37 a la que le falta alguna tesela de la rejilla, o
    un `.prj` de `PARCELA` que no es EPSG:25830, o un municipio sin límite del IGN en la caché,
    cuando se ejecuta, entonces la sección de comparación dice «no comparable» con el motivo (p. ej.
    «faltan 3 de 312 teselas en la caché»), no da cifras parciales, el resto del informe sale igual
    y el comando sale con 1. `--comparar` sin `--municipio` sale con 1 sin leer nada."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    cache = tmp_path / "catastro"
    _prepare_cache(cache, TWO_TILES, skip=1 if case == "tesela" else 0)
    if case == "prj":
        (entrada / generar.RA_28043 / "PARCELA.prj").write_bytes(generar.PRJ_ETRS89_GEO)
    if case == "limite":  # caché del IGN vacía: el límite real no está
        argv_cache = ["--cache", str(tmp_path / "raw_vacia")]
    else:
        _with_boundaries(monkeypatch, Boundaries(TWO_TILES))
        argv_cache = []
    code, out, err = _run(
        ["--entrada", str(entrada), "--municipio", "28043", "--comparar", str(cache), *argv_cache],
        capsys,
    )
    assert code == 1
    section = out.split("Comparación con la caché de #37 (serie 9000):", 1)[1].split("\n\n")[0]
    reason = {
        "tesela": "no comparable: faltan 1 de 2 teselas en la caché de #37; "
        "ejecuta catastro-caminos",
        "prj": "no comparable: PARCELA no está en EPSG:25830 (EPSG:4258): no se reproyecta",
        "limite": "no comparable: no hay límite del IGN del municipio 28043 en la caché",
    }[case]
    assert reason in section
    assert "coincidencias" not in section and "teselas:" not in section
    assert "registros: 6" in out  # el resto del informe sale igual
    if case == "prj":
        assert "superficie geométrica (exteriores menos huecos): no calculada: CRS" in out


def test_ca11_comparar_sin_municipio_no_lee_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA11 (segunda frase). `--comparar` sin `--municipio` sale con 1 sin leer nada."""

    def no_build(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("no debe construir ni leer nada")

    monkeypatch.setattr(main, "build_cadastral_shapefile_report", no_build)
    code, out, err = _run(
        ["--entrada", str(tmp_path / "no_existe"), "--comparar", str(tmp_path)], capsys
    )
    assert code == 1 and out == ""
    assert "--comparar exige --municipio" in err


def _without_paths(text: str) -> str:
    return "\n".join(
        line
        for line in text.splitlines()
        if not line.startswith("Unidad ") and not line.startswith("Entrada:")
    )


def test_ca12_tres_disposiciones_mismo_informe_y_zip_partido(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. Dada la misma fixture en tres disposiciones (capas sueltas en la carpeta del
    municipio; una subcarpeta por capa; todo dentro de un ZIP con el ZIP del municipio anidado),
    cuando se ejecuta, entonces el informe es idéntico salvo la ruta de la unidad. Dado un ZIP
    partido (`.z01`), entonces se informa como problema («une los volúmenes con 7-Zip») y el comando
    sale con 1."""
    outputs: dict[str, str] = {}
    for layout in ("plana", "por_capa", "zip"):
        entrada = generar.generate(tmp_path / layout, layout)
        code, out, err = _run(["--entrada", str(entrada), "--municipio", "99001"], capsys)
        assert code == 0, (layout, err)
        outputs[layout] = out
    assert "Unidad 99_RA_01082026_SHP/99001" in outputs["plana"]
    assert "Unidad 99_RA_01082026_SHP/99001" in outputs["por_capa"]
    assert f"Unidad {generar.REQUEST_ZIP}!/99_RA_01082026_SHP.zip!/99001.zip!" in outputs["zip"]
    reference = _without_paths(outputs["plana"])
    assert _without_paths(outputs["por_capa"]) == reference
    assert _without_paths(outputs["zip"]) == reference

    split = tmp_path / "partido"
    generar.generate(split, "plana")
    (split / "20260801_PETICION.z01").write_bytes(b"")
    code, out, err = _run(["--entrada", str(split)], capsys)
    assert code == 1
    assert (
        "PROBLEMA: ZIP partido o ilegible: 20260801_PETICION.z01; une los volúmenes con 7-Zip"
        in err
    )
    assert "Problemas: 1 (detalle en stderr)" in out


def _mutate(entrada: Path, case: str) -> None:
    unit = entrada / generar.RA_99001
    if case == "dbf_corrupto":
        data = (unit / "PARCELA.dbf").read_bytes()
        (unit / "PARCELA.dbf").write_bytes(data[: len(data) // 2])
    elif case == "recuentos":
        layer = generar.parcel_layer(generar.PARCELS_99001_RA[:-1], 99, 1)
        (unit / "PARCELA.dbf").write_bytes(layer[".dbf"])
    elif case == "prj_ilegible":
        (unit / "PARCELA.prj").write_bytes(b"basura que no es WKT")
    elif case == "duplicada":
        generar.write(
            entrada,
            "plana",
            {"99_RA_01022026_SHP/99001": generar.units()[generar.RA_99001]},
        )


@pytest.mark.parametrize("case", ["dbf_corrupto", "recuentos", "prj_ilegible", "duplicada"])
def test_ca13_mensajes_nombran_capa_y_ruta_nunca_valores(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. Dados los mensajes de error y avisos (DBF corrupto, recuentos distintos entre `.shp` y
    `.dbf`, `.prj` ilegible, dos descargas del mismo municipio y tipo), cuando se ejecuta, entonces
    nombran capa, campo, posición o ruta, pero nunca un valor de un registro: el test busca los
    valores centinela de la fixture (referencias, `TITULAR`, `NIF`, rótulos no impresos) en stdout
    **y** stderr (lección de #168)."""
    entrada = generar.generate(tmp_path / "descarga", "plana")
    _mutate(entrada, case)
    code, out, err = _run(["--entrada", str(entrada), "--municipio", "99001"], capsys)
    assert code == 1
    layer = f"{generar.RA_99001}/PARCELA.shp"  # la capa se nombra por su .shp
    expected = {
        "dbf_corrupto": f"{layer}: DBF corrupto",
        "recuentos": f"{layer}: el .shp tiene 8 registros y el .dbf 7",
        "prj_ilegible": f"{layer}: .prj ilegible",
        "duplicada": "dos descargas del municipio 99001 (rústica): "
        f"99_RA_01022026_SHP/99001, {generar.RA_99001}",
    }[case]
    assert expected in err, err
    _assert_clean(out, err)


def test_ca14_rotulos_con_digitos_y_tope_de_20_en_orden_estable(
    plana: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA14. Dado un rótulo que empieza por un prefijo de la lista blanca pero contiene algún dígito
    (p. ej. un número de parcela), cuando se ejecuta, entonces no se imprime y se cuenta como «no
    impreso»; más de 20 rótulos válidos dan exactamente 20 ejemplos, en orden estable."""
    code, out, _ = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert code == 0
    examples = [
        line.removeprefix("      - ") for line in out.splitlines() if line.startswith("      - ")
    ]
    assert examples == [f"Camino Ficticio {chr(ord('A') + i)}" for i in range(20)]
    assert "Camino 9012" not in out
    # 27 admitidos (25 + Cañada + Paraje): 20 impresos y 7 no; 3 no admitidos (con «Camino 9012»).
    assert "admitidos no impresos (pasan de 20 o repetidos): 7" in out
    assert "no impresos (prefijo fuera de la lista o con dígitos): 3" in out
    _, again, _ = _run(["--entrada", str(plana), "--municipio", "99001"], capsys)
    assert again == out


def test_fixture_wfs_sigue_siendo_la_de_37() -> None:
    """Guarda: la caché de #37 de estos tests sale de la fixture WFS versionada."""
    assert WFS_FIXTURE.read_bytes() == _inspire_wfs()
