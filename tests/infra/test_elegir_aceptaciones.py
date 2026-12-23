"""`scripts/elegir_aceptaciones.py` (historia #926): selección por imports estáticos."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]


def _cargar() -> ModuleType:
    ruta = RAIZ / "scripts" / "elegir_aceptaciones.py"
    spec = importlib.util.spec_from_file_location("elegir_aceptaciones", ruta)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["elegir_aceptaciones"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


ea = _cargar()

ARBOL = {
    "src/parcel_intel/__init__.py": "",
    "src/parcel_intel/domain/__init__.py": "",
    "src/parcel_intel/domain/a.py": "X = 1\n",
    "src/parcel_intel/domain/b.py": "from parcel_intel.domain.a import X\n",
    "src/parcel_intel/domain/c.py": "Y = 2\n",
    "src/parcel_intel/domain/textos.py": "V = TextValidation(fecha='x')\n",
    "src/parcel_intel/cli/__init__.py": "",
    "src/parcel_intel/cli/main.py": "from parcel_intel.domain import b\n",
    "tests/__init__.py": "",
    "tests/conftest.py": "",
    "tests/ayuda.py": "from parcel_intel.domain.c import Y\n",
    "tests/acceptance/__init__.py": "",
    "tests/acceptance/test_historia_1.py": "from parcel_intel.domain.b import X\n",
    "tests/acceptance/test_historia_2.py": "from parcel_intel.domain.c import Y\n",
    "tests/acceptance/test_historia_3.py": (
        "import subprocess\nsubprocess.run(['python', '-m', 'parcel_intel.cli.main'])\n"
    ),
    "tests/acceptance/test_historia_4.py": "R = 'curated/candidatos/x.json'\n",
    "tests/acceptance/test_historia_5.py": "from tests.ayuda import Y\n",
    "tests/domain/test_a.py": "from parcel_intel.domain.a import X\n",
    "curated/candidatos/x.json": "{}",
    "docs/lessons/LESSONS.md": "texto",
}
TODAS = {f for f in ARBOL if f.startswith("tests/acceptance/test_historia_")}


def _proyecto() -> Any:
    def leer(ruta: str) -> str:
        if ruta not in ARBOL:
            raise FileNotFoundError(ruta)  # fichero borrado en la PR
        return ARBOL[ruta]

    return ea.Proyecto(ARBOL, leer)


def _elegir(*cambiados: str) -> Any:
    return ea.elegir(cambiados, _proyecto())


def test_sin_cambios_no_elige_aceptaciones() -> None:
    sel = _elegir()
    assert not sel.todas and sel.aceptaciones == ()


def test_regla_a_el_test_de_aceptacion_cambiado() -> None:
    sel = _elegir("tests/acceptance/test_historia_2.py")
    assert sel.aceptaciones == ("tests/acceptance/test_historia_2.py",)


def test_regla_b_cierre_transitivo_de_imports() -> None:
    sel = _elegir("src/parcel_intel/domain/a.py")
    # historia 1 importa b, que importa a; historia 3 llega por `-m` -> cli.main -> b -> a.
    assert set(sel.aceptaciones) == {
        "tests/acceptance/test_historia_1.py",
        "tests/acceptance/test_historia_3.py",
    }


def test_regla_b_pasa_por_modulos_auxiliares_de_tests() -> None:
    sel = _elegir("src/parcel_intel/domain/c.py")
    assert set(sel.aceptaciones) == {
        "tests/acceptance/test_historia_2.py",
        "tests/acceptance/test_historia_5.py",
    }


def test_modulo_auxiliar_de_tests_cambiado() -> None:
    sel = _elegir("tests/ayuda.py")
    assert sel.aceptaciones == ("tests/acceptance/test_historia_5.py",)


def test_un_test_unitario_no_dispara_aceptaciones() -> None:
    assert _elegir("tests/domain/test_a.py").aceptaciones == ()


def test_regla_c_ruta_literal_de_datos() -> None:
    sel = _elegir("curated/candidatos/x.json")
    assert sel.aceptaciones == ("tests/acceptance/test_historia_4.py",)
    assert sel.riesgo == ("curated/candidatos/x.json",)


def test_docs_sin_referencia_no_elige_nada() -> None:
    sel = _elegir("docs/lessons/LESSONS.md")
    assert not sel.todas and sel.aceptaciones == ()


def test_configuracion_compartida_devuelve_todas() -> None:
    for ruta in (
        "pyproject.toml",
        "uv.lock",
        ".github/workflows/ci.yml",
        "tests/conftest.py",
        "tests/strip_support.py",
        "tests/factories.py",
    ):
        sel = _elegir(ruta)
        assert sel.todas, ruta
        assert set(sel.aceptaciones) == TODAS
        assert sel.riesgo == (ruta,)


def test_fichero_sin_regla_conocida_devuelve_todas() -> None:
    sel = _elegir("infra/docker-compose.yml")
    assert sel.todas and set(sel.aceptaciones) == TODAS


def test_riesgo_texto_publico_con_marca_y_visor() -> None:
    assert _elegir("src/parcel_intel/domain/textos.py").riesgo == (
        "src/parcel_intel/domain/textos.py",
    )
    assert _elegir("site/index.html").riesgo == ("site/index.html",)
    assert _elegir("src/parcel_intel/domain/c.py").riesgo == ()


def test_la_salida_se_serializa_con_cuatro_campos() -> None:
    sel = _elegir("src/parcel_intel/domain/a.py")
    assert set(sel.como_dict()) == {"todas", "motivo_todas", "aceptaciones", "riesgo"}


def test_adr_y_fixtures_devuelven_todas_aunque_el_test_monte_la_ruta_por_piezas() -> None:
    for ruta in (
        "docs/adr/0122-x.md",
        "docs/adr/0121-y.md",
        "docs/adr/0102-z.md",
        "tests/fixtures/a/b.json",
        "docs/diseno/capturas/fuentes-884/nueva.png",
        "docs/diseno/capturas/ejes-906/nueva.png",
        "docs/stories/0001.md",
        "docs/plantillas/carta.md",
        "docs/validacion/CONGELADO-v1.md",
        "docs/design-system/tokens.md",
        "docs/guias/guia.md",
        "docs/marca/logo.svg",
    ):
        sel = _elegir(ruta)
        assert sel.todas and set(sel.aceptaciones) == TODAS, ruta
