"""Historia #1098: los tests comprueban reglas, no el estado de los datos publicados.

Sobre datos reales (`site/`, `curated/`, `docs/informes/`) se comprueban invariantes; los valores
exactos solo se fijan sobre fixtures o datos construidos en el test. CA7 (las cuatro mutaciones) y
CA8 se verifican a mano en la PR; aquí quedan las comprobaciones que se pueden automatizar.
"""

import ast
import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.scope import published_codes
from scripts.construir_sitio import main as construir
from tests.marcas import assert_marca, assert_url_comentario

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
MARCAS = sorted((ROOT / "curated").glob("*/validaciones.json"))
COMENTARIO_ID = re.compile(r"issuecomment-(\d+)")
URL = "https://github.com/murcialito/paso-comun/issues/1#issuecomment-"


def _ids_reales() -> set[str]:
    ficheros = [*(ROOT / "curated").rglob("*.json"), *(ROOT / "src").rglob("*.py")]
    return {i for f in ficheros for i in COMENTARIO_ID.findall(f.read_text("utf-8"))}


def _literales(path: Path) -> list[str]:
    """Cadenas del fichero, sin docstrings (copian criterios y pueden citar el comentario)."""
    tree = ast.parse(path.read_text("utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def _tests_que_fijan_una_marca(raiz: Path, ids: set[str]) -> list[str]:
    return sorted(
        path.name
        for path in raiz.rglob("*.py")
        if "fixtures" not in path.relative_to(raiz).parts
        and any(ids & set(COMENTARIO_ID.findall(texto)) for texto in _literales(path))
    )


def test_ca1_los_datos_publicados_son_coherentes() -> None:
    """CA1. Dado un test que lee datos publicados o `curated/` reales, cuando comprueba
    cantidades, entonces no fija recuentos, fechas ni identificadores: comprueba la coherencia
    (fichero frente a su `.procedencia.json`, índice frente a `scope.published_codes()`, capa
    frente a las retiradas y revisiones vigentes)."""
    indice = json.loads((SITE / "datos" / "indice.json").read_text("utf-8"))
    assert {m["ine"] for m in indice["municipios"]} <= set(published_codes())
    for municipio in indice["municipios"]:
        for relativo in municipio["capas"].values():
            capa = SITE / "datos" / relativo
            assert capa.is_file(), relativo
            assert capa.with_name(capa.name + ".procedencia.json").is_file(), relativo


@pytest.mark.parametrize("path", MARCAS, ids=lambda p: p.parent.name)
def test_ca2_las_marcas_reales_citan_un_comentario(path: Path) -> None:
    """CA2. Dada una marca de validación real, cuando se prueba, entonces se comprueba que casa
    con la huella calculada, que su texto está en la página y que `comentario` es la URL de un
    comentario de una issue del repo; no se fija cuál, ni su fecha."""
    documento = json.loads(path.read_text("utf-8"))
    # Las páginas marcan bajo «paginas»; los relatos (ADR 0180), bajo «relatos».
    marcas = documento["relatos" if path.parent.name == "relatos" else "paginas"]
    assert marcas
    for marca in marcas.values():
        assert_url_comentario(marca["comentario"])
        date.fromisoformat(marca["fecha"])
        assert re.fullmatch(r"[0-9a-f]{64}", marca["sha256"])


def test_ca3_un_js_nuevo_no_rompe_la_construccion(tmp_path: Path) -> None:
    """CA3. Dado un test con una lista cerrada de ficheros, claves o filas que crece con cada
    historia, cuando se reescribe, entonces compara con la lista que declara el código de
    producción (lista blanca, manifiesto) o comprueba presencia de lo que su criterio pide y
    ausencia de lo prohibido."""
    origen = tmp_path / "site"
    shutil.copytree(SITE, origen)
    (origen / "utilidad-nueva.js").write_text("export const x = 1;\n", "utf-8")
    assert construir(str(origen), str(tmp_path / "salida")) == 0
    assert (tmp_path / "salida" / "utilidad-nueva.js").is_file()


def test_ca4_la_version_vigente_no_se_fija_sobre_datos_reales() -> None:
    """CA4. Dado un test que fija la versión vigente de un criterio o regla
    (`discrepancia_trazados v5`), entonces la toma de la constante de producción."""
    texto = (ROOT / "tests" / "acceptance" / "test_historia_1034.py").read_text("utf-8")
    assert "criterion_label()" in texto


def test_ca5_no_quedan_huellas_de_salidas_sin_cambios() -> None:
    """CA5. Dado un test con huellas sha256 de salidas, cuando solo servían para demostrar «esta
    historia no cambió nada», entonces se sustituye por la invariante que protegía o se retira;
    las huellas de textos aprobados y de ficheros inmutables con procedencia se conservan."""
    nombres = re.compile(r"^(BEFORE\w*SHA256|GOLDEN_\w+|ORACLE_SHA256|MAIN_\w+_SHA)\b", re.M)
    for path in (ROOT / "tests" / "acceptance").glob("*.py"):
        assert nombres.search(path.read_text("utf-8")) is None, path.name


def test_ca6_las_barreras_siguen() -> None:
    """CA6. Dadas las barreras de principios (sin titularidad ni referencias catastrales,
    licencia publicable, textos públicos solo con marca, aprobación humana), cuando se
    reescriben los tests, entonces ninguna se retira ni se afloja."""
    marca = TextValidation(date(2026, 1, 1), URL + "1", "a" * 64)
    with pytest.raises(AssertionError):
        assert_marca(marca, "b" * 64)
    with pytest.raises(AssertionError):
        assert_marca(None, "a" * 64)
    with pytest.raises(AssertionError):
        assert_url_comentario("https://example.org/aprobado")


def test_ca7_renovar_una_marca_no_rompe_la_regla() -> None:
    """CA7. Dada una copia de trabajo en la que (a) se renueva una marca con otra URL y fecha,
    (b) se retira de una capa publicada un elemento con su procedencia coherente, (c) se añade
    una revisión o comprobación de campo válida en `curated/` y (d) se añade un fichero `.js`
    legítimo al visor, cuando se pasa la suite, entonces no falla ningún test. Se hace a mano en
    el desarrollo y el resultado de las cuatro pruebas va en la PR."""
    for numero, dia in (("1", date(2026, 1, 1)), ("999", date(2030, 6, 30))):
        assert_marca(TextValidation(dia, URL + numero, "a" * 64), "a" * 64)


def test_ca8_la_documentacion_recoge_la_regla() -> None:
    """CA8. Dada la documentación, entonces `docs/proceso.md` recoge la regla en la Definición de
    Hecho (y que un criterio de tipo «esta PR publica X» se verifica en la PR, no con un test
    permanente), y `docs/lessons/LESSONS.md` lleva la lección."""
    proceso = (ROOT / "docs" / "proceso.md").read_text("utf-8")
    hecho = proceso.split("## Definición de Hecho", 1)[1].split("\n## ", 1)[0]
    assert "invariante" in hecho and "esta PR publica" in hecho
    assert "Historia #1098" in (ROOT / "docs" / "lessons" / "LESSONS.md").read_text("utf-8")


def test_ca9_ningun_test_fija_la_url_de_una_marca_real(tmp_path: Path) -> None:
    """CA9. Dado un test nuevo que fije una URL `issuecomment-<n>` contra una marca real de
    `curated/`, cuando corre la suite, entonces un test guardián falla y nombra el fichero."""
    ids = _ids_reales()
    assert ids
    fijan = _tests_que_fijan_una_marca(ROOT / "tests", ids)
    assert not fijan, f"fijan la URL de una marca real (usa tests/marcas.py): {fijan}"
    (tmp_path / "test_nuevo.py").write_text(f'URL = "x#issuecomment-{sorted(ids)[0]}"\n', "utf-8")
    assert _tests_que_fijan_una_marca(tmp_path, ids) == ["test_nuevo.py"]
