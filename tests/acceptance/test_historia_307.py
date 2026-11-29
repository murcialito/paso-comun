"""Historia #307: imagen de trabajo de las hojas de renovación, localizador de cruces y datum
ED50 → ETRS89 (uso interno). Los docstrings copian el criterio literal.

Las hojas son SINTÉTICAS (`tests/fixtures/catastro_historico_cuadricula/`): una rejilla de
cruces inventada, sin nada del Catastro.
"""

import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from pyproj.transformer import TransformerGroup

from parcel_intel.adapters.catastro_historico import raster
from parcel_intel.adapters.catastro_historico.datum import PyprojDatumTransform
from parcel_intel.adapters.catastro_historico.extract import extract_working_image
from parcel_intel.adapters.catastro_historico.pdf import extract_jpeg
from parcel_intel.adapters.catastro_historico.raster import PdfSheetRasterAdapter, read_jpeg_header
from parcel_intel.cli import main as cli
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.renovation_sheet import GridAxes, PixelPoint
from parcel_intel.ports.errors import SheetPdfFormatError
from tests.fixtures.catastro_historico_cuadricula import generar

pytestmark = pytest.mark.acceptance

FIXTURE = Path(__file__).parent.parent / "fixtures" / "catastro_historico_cuadricula"
TRUTH: dict[str, Any] = json.loads((FIXTURE / "verdad.json").read_text(encoding="utf-8"))
SEARCH_RADIUS = 25.0
ARM = 24.0


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    finally:
        sys.argv = old
    captured = capsys.readouterr()
    return int(exit_info.value.code or 0), captured.out, captured.err


def _tree(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def _jpeg_in(tmp_path: Path, **kwargs: Any) -> bytes:
    dark = generar.render(generar.GEOMETRIES[0])[:200, :300]
    return generar.encode_jpeg(dark, **kwargs)


def _small_pdf(tmp_path: Path, name: str, pdf: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(pdf)
    return path


def test_ca1_extraer_escribe_la_imagen_tal_cual_y_es_reproducible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un PDF sintético con una sola imagen `DCTDecode`, cuando se ejecuta
    `catastro-historico extraer --pdf <ruta> --ine 28043 --salida <dir>`, entonces escribe
    `<dir>/28043/trabajo/<imagen_sha256>.jpg` byte a byte igual al flujo embebido, imprime
    `pdf_sha256`, `imagen_sha256`, ancho y alto en píxeles, el `/Rotate` de la página y los
    ppp del JPEG si los declara, y sale con 0. Una segunda ejecución da los mismos bytes y la
    misma salida."""
    jpeg = _jpeg_in(tmp_path)
    pdf_bytes = generar.build_pdf([generar.ImageSpec(jpeg, 300, 200)], rotate=90)
    pdf = _small_pdf(tmp_path, "hoja.pdf", pdf_bytes)
    out = tmp_path / "salida"
    argv = ["catastro-historico", "extraer", "--pdf", str(pdf), "--ine", "28043"]
    argv += ["--salida", str(out)]

    code, first_out, _ = _run(argv, capsys)
    assert code == 0
    image_sha = hashlib.sha256(jpeg).hexdigest()
    written = out / "28043" / "trabajo" / f"{image_sha}.jpg"
    assert written.read_bytes() == jpeg
    assert f"pdf_sha256: {hashlib.sha256(pdf_bytes).hexdigest()}" in first_out
    assert f"imagen_sha256: {image_sha}" in first_out
    assert "imagen: 300x200 px; ppp 200x200" in first_out
    assert "rotate de la página: 90" in first_out
    assert f"escrito: {written}" in first_out

    code2, second_out, _ = _run(argv, capsys)
    assert code2 == 0
    assert second_out == first_out
    assert written.read_bytes() == jpeg

    # La hoja sintética completa de la fixture también se extrae igual.
    sheet = TRUTH["hojas"]["recta"]
    info, path = extract_working_image(FIXTURE / sheet["pdf"], "28043", tmp_path / "completa")
    assert info.image_sha256 == sheet["imagen_sha256"]
    assert (info.width_px, info.height_px) == (3200, 2400)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sheet["imagen_sha256"]


def test_ca2_longitud_directa_indirecta_y_filtro_en_lista_dan_lo_mismo(
    tmp_path: Path,
) -> None:
    """CA2. Dado el mismo JPEG envuelto en PDF con `/Length` directo, con `/Length` como
    referencia indirecta y con `/Filter [/DCTDecode]` en lista, cuando se extrae, entonces el
    resultado es idéntico en los tres casos."""
    jpeg = _jpeg_in(tmp_path)
    variants = [
        generar.ImageSpec(jpeg, 300, 200),
        generar.ImageSpec(jpeg, 300, 200, length_mode="indirect"),
        generar.ImageSpec(jpeg, 300, 200, filter="[/DCTDecode]"),
    ]
    results = [extract_jpeg(generar.build_pdf([spec], rotate=180)) for spec in variants]
    assert all(r.data == jpeg for r in results)
    assert len({(r.data, r.page_rotate) for r in results}) == 1
    assert results[0].page_rotate == 180


def _failing_pdfs(tmp_path: Path) -> dict[str, tuple[bytes, str]]:
    jpeg = _jpeg_in(tmp_path)
    ok = generar.ImageSpec(jpeg, 300, 200)
    return {
        "cero": (generar.build_pdf([]), "ninguna imagen"),
        "dos": (generar.build_pdf([ok, ok]), "2 imágenes"),
        "jpx": (
            generar.build_pdf([generar.ImageSpec(jpeg, 300, 200, filter="/JPXDecode")]),
            "JPXDecode",
        ),
        "flate_dct": (
            generar.build_pdf(
                [generar.ImageSpec(jpeg, 300, 200, filter="[/FlateDecode /DCTDecode]")]
            ),
            "encadena filtros",
        ),
        "decode": (
            generar.build_pdf([generar.ImageSpec(jpeg, 300, 200, extra="/Decode [1 0]")]),
            "/Decode",
        ),
        "exif": (
            generar.build_pdf(
                [generar.ImageSpec(_jpeg_in(tmp_path, exif_orientation=6), 300, 200)]
            ),
            "orientación EXIF",
        ),
    }


def test_ca3_pdf_no_admitido_falla_con_motivo_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un PDF con cero o dos imágenes, con `/JPXDecode`, con `/FlateDecode`
    encadenado a `DCTDecode`, con `/Decode`, con un JPEG con orientación EXIF distinta de 1 o
    con más píxeles que el máximo, cuando se extrae, entonces falla con un mensaje que nombra
    el motivo (sin volcar bytes ni rutas fuera de la dada), sale con 1 y no escribe nada."""
    for name, (pdf_bytes, motive) in _failing_pdfs(tmp_path).items():
        pdf = _small_pdf(tmp_path, f"{name}.pdf", pdf_bytes)
        out = tmp_path / f"salida_{name}"
        code, stdout, stderr = _run(
            ["catastro-historico", "extraer", "--pdf", str(pdf), "--ine", "28043"]
            + ["--salida", str(out)],
            capsys,
        )
        assert code == 1, name
        assert motive in stderr, (name, stderr)
        assert str(tmp_path) not in stderr and "\xff" not in stderr
        assert stdout == ""
        assert not out.exists(), name

    # Más píxeles que el máximo (aquí rebajado a 10 000 px; el JPEG sintético tiene 60 000).
    jpeg = _jpeg_in(tmp_path)
    monkeypatch.setattr(raster, "MAX_PIXELS", 10_000)
    with pytest.raises(SheetPdfFormatError, match="más de"):
        read_jpeg_header(jpeg)
    big = _small_pdf(tmp_path, "grande.pdf", generar.build_pdf([generar.ImageSpec(jpeg, 300, 200)]))
    out_big = tmp_path / "salida_grande"
    code, stdout, stderr = _run(
        ["catastro-historico", "extraer", "--pdf", str(big), "--ine", "28043"]
        + ["--salida", str(out_big)],
        capsys,
    )
    assert code == 1 and stdout == "" and "más de" in stderr and "Mpx" in stderr
    assert not out_big.exists()


def _axes(sheet: dict[str, Any]) -> GridAxes:
    return GridAxes(tuple(sheet["ejes"]["este"]), tuple(sheet["ejes"]["norte"]))


_OFFSETS = (
    (0.0, 0.0),
    (20.0, 0.0),
    (-20.0, 0.0),
    (0.0, 20.0),
    (0.0, -20.0),
    (14.0, 14.0),
    (-14.0, 14.0),
    (14.0, -14.0),
    (-14.0, -14.0),
    (7.0, -19.0),
)


@pytest.mark.parametrize("name", ["recta", "giro_leve", "giro_180"])
def test_ca4_localizador_de_cruces(name: str) -> None:
    """CA4. Dadas las tres hojas sintéticas de la fixture (recta, con giro leve de 1,5° y
    girada 180°), cuando se pide el cruce de cada nodo de su `verdad.json` desde una posición
    desplazada hasta `radio − 5` píxeles, entonces el localizador lo devuelve a ≤ 0,25 px de
    su posición verdadera; y dado un punto junto a una línea sola, una «T» o una esquina sin
    cruce, devuelve `None`."""
    sheet = TRUTH["hojas"][name]
    raster = PdfSheetRasterAdapter(FIXTURE).open(
        sheet["pdf"], sheet["pdf_sha256"], sheet["imagen_sha256"]
    )
    axes = _axes(sheet)
    assert len(sheet["nodos"]) == 12
    for node in sheet["nodos"]:
        for dx, dy in _OFFSETS:
            found = raster.locate_cross(
                PixelPoint(node["col"] + dx, node["row"] + dy), SEARCH_RADIUS, ARM, axes
            )
            assert found is not None, (name, node, dx, dy)
            error = math.hypot(found.position.col - node["col"], found.position.row - node["row"])
            assert error <= 0.25, (name, node, dx, dy, error)
            assert found.score >= 0.5
    for kind, point in sheet["negativos"].items():
        for dx, dy in ((0.0, 0.0), (5.0, 5.0), (-10.0, 8.0), (12.0, -12.0)):
            near = PixelPoint(point[0] + dx, point[1] + dy)
            assert raster.locate_cross(near, SEARCH_RADIUS, ARM, axes) is None, (name, kind)


def test_ca4_cruce_desplazado_se_localiza_donde_esta_dibujado() -> None:
    """CA4 (hoja `cruce_desplazado`, usada por la hermana): el cruce redibujado 20 px a la
    derecha se localiza en su sitio dibujado y no en el nominal."""
    sheet = TRUTH["hojas"]["cruce_desplazado"]
    raster = PdfSheetRasterAdapter(FIXTURE).open(
        sheet["pdf"], sheet["pdf_sha256"], sheet["imagen_sha256"]
    )
    moved = next(n for n in sheet["nodos"] if "dibujado_col" in n)
    found = raster.locate_cross(
        PixelPoint(moved["dibujado_col"] + 8, moved["dibujado_row"] - 6),
        SEARCH_RADIUS,
        ARM,
        _axes(sheet),
    )
    assert found is not None
    assert (
        math.hypot(
            found.position.col - moved["dibujado_col"], found.position.row - moved["dibujado_row"]
        )
        <= 0.25
    )
    assert (
        raster.locate_cross(PixelPoint(moved["col"], moved["row"]), 10.0, ARM, _axes(sheet)) is None
    )


_POINT_23030 = (468000.0, 4437000.0)
# Fijado en el Bloque 0 con PROJ 9.8.1 / pyproj 3.8.0 (EPSG:1632).
_LITERAL_25830 = (467890.56345815165, 4436792.443812621)


def test_ca5_datum_ed50_a_etrs89() -> None:
    """CA5. Dado un punto en EPSG:23030 del ámbito, cuando se transforma a EPSG:25830,
    entonces el resultado coincide a ≤ 1 mm con el literal fijado en el Bloque 0, coincide a
    ≤ 1 mm con la operación «ED50 to ETRS89 (7)» que ofrece
    `pyproj.transformer.TransformerGroup` en el entorno de CI, el desplazamiento frente a no
    transformar está entre 50 y 400 m (y su valor exacto queda fijado en el test y en
    `REGISTRY.md`), y el nombre de la operación devuelto es `ED50 to ETRS89 (7) (EPSG:1632)`.
    Un punto en EPSG:25830 sale idéntico. Cualquier otro CRS se rechaza."""
    datum = PyprojDatumTransform()
    ((x, y),) = datum.to_etrs89([_POINT_23030], "EPSG:23030")
    assert abs(x - _LITERAL_25830[0]) <= 0.001 and abs(y - _LITERAL_25830[1]) <= 0.001

    group = TransformerGroup("EPSG:23030", "EPSG:25830", always_xy=True)
    seven = [t for t in group.transformers if "ED50 to ETRS89 (7)" in t.description]
    assert len(seven) == 1
    rx, ry = seven[0].transform(*_POINT_23030)
    assert abs(x - rx) <= 0.001 and abs(y - ry) <= 0.001

    shift = math.hypot(x - _POINT_23030[0], y - _POINT_23030[1])
    assert 50.0 < shift < 400.0
    assert shift == pytest.approx(234.6, abs=0.1)  # (−109,44 m; −207,56 m)
    assert x - _POINT_23030[0] == pytest.approx(-109.4365, abs=0.001)
    assert y - _POINT_23030[1] == pytest.approx(-207.5562, abs=0.001)

    assert datum.operation("EPSG:23030").name == "ED50 to ETRS89 (7) (EPSG:1632)"
    assert datum.operation("EPSG:23030").accuracy_m == 1.5
    assert datum.operation("EPSG:25830").name == "identidad (EPSG:25830)"
    assert datum.to_etrs89([_POINT_23030], "EPSG:25830") == (_POINT_23030,)
    for other in ("EPSG:4326", "EPSG:32630", ""):
        with pytest.raises(ValueError):
            datum.to_etrs89([_POINT_23030], other)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            datum.operation(other)  # type: ignore[arg-type]


def test_ca6_la_salida_no_lleva_imagen_ni_referencias_y_solo_escribe_bajo_salida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado cualquier ejecución de `extraer`, cuando se inspecciona, entonces stdout y
    stderr no contienen bytes de imagen (`\\xff\\xd8`, `/9j/`), ni `CADASTRAL_REFERENCE_RE`;
    solo se escribe bajo `--salida`; nada en `site/`."""
    work = tmp_path / "trabajo"
    work.mkdir()
    out = tmp_path / "salida"
    outputs: list[str] = []
    sheet = TRUTH["hojas"]["giro_180"]
    runs = [
        ["--pdf", str(FIXTURE / sheet["pdf"]), "--ine", "28043", "--salida", str(out)],
        ["--pdf", str(FIXTURE / sheet["pdf"]), "--ine", "280", "--salida", str(out)],
        ["--pdf", str(tmp_path / "no_existe.pdf"), "--ine", "28043", "--salida", str(out)],
    ]
    for pdf_name, (pdf_bytes, _motive) in _failing_pdfs(tmp_path).items():
        failing = _small_pdf(work, f"{pdf_name}.pdf", pdf_bytes)
        runs.append(["--pdf", str(failing), "--ine", "28043", "--salida", str(out)])
    site = Path("site")
    site_before = _tree(site) if site.exists() else []
    for argv in runs:
        _, stdout, stderr = _run(["catastro-historico", "extraer", *argv], capsys)
        outputs += [stdout, stderr]
    for text in outputs:
        assert "\xff\xd8" not in text and "/9j/" not in text
        assert CADASTRAL_REFERENCE_RE.search(text) is None
    assert _tree(out) == [
        "28043",
        "28043/trabajo",
        f"28043/trabajo/{sheet['imagen_sha256']}.jpg",
    ]
    assert (_tree(site) if site.exists() else []) == site_before


def test_ca7_contrato_de_capas_pillow_y_adr() -> None:
    """CA7. `uv run lint-imports` en verde con un contrato nuevo que prohíbe `PIL` fuera de
    `parcel_intel.adapters` (y `PIL` añadido a los prohibidos del dominio); `mypy`, `ruff` y
    `pytest` en verde; Pillow en `pyproject.toml` y `uv.lock`; el ADR de #305 creado en
    `docs/adr/` con el número siguiente libre."""
    root = Path(__file__).parent.parent.parent
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'"pillow>=', pyproject, re.IGNORECASE)
    assert 'forbidden_modules = ["PIL"]' in pyproject
    domain_block = pyproject.split("El dominio no importa nada de terceros")[1].split("[[")[0]
    assert '"PIL"' in domain_block
    lock = (root / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "pillow"' in lock
    adrs = sorted(p.name for p in (root / "docs" / "adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
    numbers = [int(name[:4]) for name in adrs]
    assert len(numbers) == len(set(numbers))
    mine = [n for n in adrs if "renovacion" in n and "cuadricula" in n]
    assert len(mine) == 1
    text = (root / "docs" / "adr" / mine[0]).read_text(encoding="utf-8")
    assert "EPSG:1632" in text and "a revisar con el fundador" in text.lower()
    # Pillow solo se importa en los adapters.
    for layer in ("domain", "ports", "application"):
        for path in (root / "src" / "parcel_intel" / layer).rglob("*.py"):
            assert not re.search(r"^\s*(from|import)\s+PIL\b", path.read_text("utf-8"), re.M)
