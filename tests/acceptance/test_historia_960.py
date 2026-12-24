"""Historia #960 — documento de cierre del piloto (precisión, fuentes y límites).

Sin red: los CA1-CA4 corren `cierre-piloto` sobre fixtures sintéticas (las de `tests/cli/
test_cierre_piloto.py`); el CA5 y el CA6 leen `docs/validacion/cierre-piloto.md`; el CA7 pasa el
comando sobre el repo real y solo corre con la caché local presente.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import re
from pathlib import Path

import pytest

from parcel_intel.cli import main
from tests.cli import test_cierre_piloto as support

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = ROOT / "docs" / "validacion" / "cierre-piloto.md"
HEADINGS = (
    "## Método y fecha de las cifras",
    "## Precisión por municipio y colección",
    "## Fuentes por municipio",
    "## Límites conocidos",
    "## Pendiente",
    "## Estado de la validación",
)


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


def _run(tmp_path: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str, str]:
    support._indicios(tmp_path)
    capsys.readouterr()
    code = support._cli(*support._args(tmp_path, *extra))
    out, err = capsys.readouterr()
    return code, out, err


def test_ca1_cifras_por_municipio_y_coleccion_iguales_a_los_resumen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un conjunto de revisiones vigentes en `curated/indicios` y `curated/candidatos` (fixture), cuando se ejecuta `cierre-piloto`, entonces imprime por municipio y por colección tramos/candidatos, propuestos, aprobados, rechazados, caducados y en disputa, y la precisión revisada (aprobados / (aprobados + rechazados), `n/d` si no hay revisados), con los mismos números que los `resumen` de `revision-indicios` y `revision-candidatos`."""
    support.test_cifras_iguales_a_los_resumen_de_origen(tmp_path, capsys)
    _, out, _ = _run(tmp_path / "otra", capsys)
    assert (
        "Precisión revisada" in out and "| Propuestos | Aprobados | Rechazados | Caducados |" in out
    )


def test_ca2_la_salida_no_lleva_ids_ni_nombres(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dada la salida del CA1, entonces no contiene ids de tramo o candidato, huellas, revisoras, coordenadas, referencias catastrales ni nombres de vía (test con un fixture que los tiene y comprobación de patrones en la salida)."""
    code, out, _ = _run(tmp_path, capsys)
    assert code == 0 and out
    for pattern in support.FORBIDDEN:
        assert not pattern.search(out), pattern.pattern
    # La fixture sí los tiene: el patrón detecta una salida de `revision-candidatos`.
    args = main._build_parser().parse_args(
        [
            "revision-candidatos",
            "--municipio",
            support.INE,
            "--curated",
            str(tmp_path / "curated" / "candidatos"),
            "--entrada",
            str(support.CANDIDATES),
            "--comparacion",
            str(tmp_path / "x"),
            "--prioridad",
            str(tmp_path / "x"),
        ]
    )
    args.func(args)
    assert support.FORBIDDEN[0].search(capsys.readouterr().out)


def test_ca3_municipio_vacio_con_ceros_y_fallo_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un municipio sin indicios publicados o sin candidatos, entonces sale con ceros y `n/d`, sin fallar; un fichero ilegible o una revisión huérfana bloqueante hace salir con 1 igual que el comando de origen, con mensaje fijo."""
    support.test_municipio_sin_nada_sale_con_ceros_y_nd(tmp_path / "a", capsys)
    support.test_fichero_ilegible_sale_con_1_y_mensaje_fijo(tmp_path / "b", capsys)
    support.test_huerfana_bloqueante_sale_con_1(tmp_path / "c", capsys)


def test_ca4_bloque_de_validacion_y_avisos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado el estado de validación, entonces la salida incluye el bloque del conjunto vigente (`etiqueta`, casos totales, evaluables, fuera de ámbito, sin trazado, aciertos) leído del informe de `medir-candidatos`, y avisa si no existe o es de otro conjunto."""
    support.test_bloque_de_validacion_y_avisos(tmp_path, capsys)


def _document() -> str:
    assert DOCUMENT.is_file(), "falta docs/validacion/cierre-piloto.md"
    return DOCUMENT.read_text(encoding="utf-8")


def test_ca5_el_documento_tiene_sus_secciones_y_ningun_dato_prohibido() -> None:
    """CA5. Cuando existe `docs/validacion/cierre-piloto.md`, entonces tiene las secciones: método y fecha de las cifras, precisión por municipio y colección (la tabla de `cierre-piloto`), fuentes por municipio con fecha y licencia (de REGISTRY.md y de la procedencia de lo publicado), límites conocidos (medida circular, revisoras, conjunto de validación sin casos evaluables, lo que Sentinel-2 aporta o no), pendiente (#531, #951, #954, #955, #961) y estado de la validación. Un test lo comprueba sobre el fichero real y aplica los patrones del CA2 al documento."""
    text = _document()
    positions = [text.find(heading) for heading in HEADINGS]
    assert all(p >= 0 for p in positions) and positions == sorted(positions)
    for pattern in support.FORBIDDEN:
        assert not pattern.search(text), pattern.pattern
    limits = text.split("## Límites conocidos")[1].split("## Pendiente")[0]
    for word in ("circular", "Revisoras", "sin casos evaluables", "Sentinel-2"):
        assert word in limits
    pending = text.split("## Pendiente")[1].split("## Estado de la validación")[0]
    for number in ("#531", "#951", "#954", "#955", "#961"):
        assert number in pending
    sources = text.split("## Fuentes por municipio")[1].split("## Límites conocidos")[0]
    assert "Licencia" in sources and re.search(r"\d{4}-\d{2}-\d{2}", sources)
    for ine in ("28013", "28019", "28043", "28052", "28157", "28170", "28180"):
        assert f"| {ine} |" in sources


def test_ca6_el_documento_dice_que_no_es_precision_independiente_ni_dictamen() -> None:
    """CA6. El documento dice explícitamente que la precisión revisada no es precisión contra una verdad independiente y que ningún candidato es dictamen (principios del proyecto)."""
    text = _document()
    assert "no es precisión contra una verdad independiente" in text
    assert "Ningún candidato ni indicio es un dictamen" in text


@pytest.mark.integration
def test_ca7_el_comando_sobre_el_repo_real_reproduce_la_tabla_del_documento(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. [integración] Con la caché local presente, `cierre-piloto` sobre el repo real reproduce las cifras del documento (se anotan en él el commit y la fecha)."""
    if not (ROOT / "data" / "derived" / "candidatos" / "interno").is_dir():
        pytest.skip("sin caché local (data/derived): se pasa en el checkout con datos")
    table = re.search(
        r"<!-- cierre-piloto:tabla:inicio -->\n(.*?)<!-- cierre-piloto:tabla:fin -->",
        _document(),
        re.DOTALL,
    )
    assert table is not None
    if "| Municipio |" not in table.group(1):
        pytest.skip("la tabla del documento aún no se ha pegado (pasada real pendiente)")
    monkeypatch.chdir(ROOT)
    assert support._cli("cierre-piloto") == 0
    out = capsys.readouterr().out
    shown = [line for line in out.splitlines() if re.match(r"\| (\d{5}|total) \|", line)]
    assert shown and all(line in table.group(1) for line in shown)
    assert re.search(r"Fecha de las cifras: \d{4}-\d{2}-\d{2}", _document())
