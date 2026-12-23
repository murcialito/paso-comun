"""Elige qué tests de aceptación corre el check `rapida` de CI (historia #926).

Dada la lista de ficheros que cambia una PR respecto a `origin/main`, devuelve la unión de:

(a) las `tests/acceptance/test_historia_<n>.py` que cambian;
(b) las que importan, con cierre transitivo por análisis estático, algún módulo cambiado de
    `src/parcel_intel/` o de los módulos auxiliares de `tests/`;
(c) las que citan por ruta literal un fichero cambiado de `curated/`, `site/`, `tests/fixtures/`,
    `docs/` o `sources/` (o el directorio que lo contiene).

Sin falsos negativos por construcción: un fichero que no encaja en ninguna regla conocida, o que es
configuración compartida (`pyproject.toml`, `uv.lock`, `.github/workflows/`, `tests/conftest.py`,
`tests/*_support.py`, `tests/factories.py`), devuelve **todas** las aceptaciones. También decide si
la PR es «de riesgo» (toca datos publicados, `curated/`, el visor, textos públicos con marca de
validación o configuración compartida): entonces `rapida` pasa la suite completa.

Uso: `python scripts/elegir_aceptaciones.py [--base origin/main]` imprime un JSON con `todas`,
`aceptaciones` y `riesgo`. Solo stdlib.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAQUETE = "parcel_intel"
ACEPTACION = "tests/acceptance/"

# Configuración compartida: cualquier cambio dispara todas las aceptaciones y cuenta como riesgo.
COMPARTIDOS = (
    "pyproject.toml",
    "uv.lock",
    ".github/workflows/*",
    "tests/conftest.py",
    "tests/*_support.py",
    "tests/factories.py",
)
# Rutas cuyo cambio hace la PR «de riesgo» (suite completa antes de fusionar).
PREFIJOS_RIESGO = ("site/", "curated/")
# Datos que las aceptaciones citan por ruta literal (regla c).
PREFIJOS_DATOS = (
    "curated/",
    "site/",
    "tests/fixtures/",
    "docs/",
    "sources/",
    "src/parcel_intel/sources/",
    "data/",
    "scripts/",
    ".claude/",
    ".github/",
)
# Cambiarlos devuelve todas las aceptaciones: los tests montan estas rutas por piezas o con `glob`
# y la referencia literal tiene agujeros (ADR 0122, 0121 y 0102 -> historias 651, 645 y 542).
PREFIJOS_TODAS = (
    "docs/adr/",
    "docs/diseno/",
    "docs/stories/",
    "docs/plantillas/",
    "docs/validacion/",
    "docs/design-system/",
    "docs/guias/",
    "docs/marca/",
    "docs/informes/",
    "tests/fixtures/",
)
# Ficheros sueltos de la raíz que no afectan a ningún test conocido.
RAIZ_INOCUA = ("README.md", "CLAUDE.md", "LICENSE", ".gitignore", ".gitattributes")
MARCA_TEXTOS = "TextValidation("


@dataclass(frozen=True)
class Seleccion:
    todas: bool
    aceptaciones: tuple[str, ...]
    riesgo: tuple[str, ...] = field(default_factory=tuple)
    motivo_todas: str = ""

    def como_dict(self) -> dict[str, object]:
        return {
            "todas": self.todas,
            "motivo_todas": self.motivo_todas,
            "aceptaciones": list(self.aceptaciones),
            "riesgo": list(self.riesgo),
        }


def _compartido(ruta: str) -> bool:
    return any(fnmatch(ruta, patron) for patron in COMPARTIDOS)


def _modulo_de(ruta: str) -> str | None:
    """`src/parcel_intel/a/b.py` -> `parcel_intel.a.b`; `tests/x.py` -> `tests.x`."""
    if not ruta.endswith(".py"):
        return None
    if ruta.startswith("src/"):
        partes = ruta[len("src/") : -len(".py")].split("/")
    elif ruta.startswith("tests/"):
        partes = ruta[: -len(".py")].split("/")
    else:
        return None
    if partes[-1] == "__init__":
        partes = partes[:-1]
    return ".".join(partes)


def _con_padres(modulo: str) -> set[str]:
    partes = modulo.split(".")
    return {".".join(partes[:i]) for i in range(1, len(partes) + 1)}


def _importados(fuente: str, modulos: set[str]) -> set[str]:
    """Módulos del proyecto que `fuente` importa, o cita como cadena (`monkeypatch`, `-m`)."""
    try:
        arbol = ast.parse(fuente)
    except SyntaxError:
        return set()
    hallados: set[str] = set()

    def anotar(nombre: str) -> None:
        # El prefijo más largo que es un módulo existente (`a.b.funcion` -> `a.b`).
        partes = nombre.split(".")
        for i in range(len(partes), 0, -1):
            candidato = ".".join(partes[:i])
            if candidato in modulos:
                hallados.update(p for p in _con_padres(candidato) if p in modulos)
                return

    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                anotar(alias.name)
        elif isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
            anotar(nodo.module)
            for alias in nodo.names:
                anotar(f"{nodo.module}.{alias.name}")
        elif isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
            valor = nodo.value.strip()
            if valor.startswith((f"{PAQUETE}.", "tests.")) and " " not in valor:
                anotar(valor)
    return hallados


class Proyecto:
    """Vista de solo lectura del árbol: lista de ficheros y lector de su texto."""

    def __init__(self, ficheros: Iterable[str], leer: Callable[[str], str]) -> None:
        self.ficheros = sorted(ficheros)
        self._leer = leer
        self.rutas_por_modulo: dict[str, str] = {}
        for ruta in self.ficheros:
            modulo = _modulo_de(ruta)
            if modulo is not None:
                self.rutas_por_modulo[modulo] = ruta
        self._modulos = set(self.rutas_por_modulo)
        self._dependencias: dict[str, set[str]] = {}

    def texto(self, ruta: str) -> str:
        try:
            return self._leer(ruta)
        except OSError:
            return ""

    def dependencias_directas(self, modulo: str) -> set[str]:
        if modulo not in self._dependencias:
            ruta = self.rutas_por_modulo[modulo]
            self._dependencias[modulo] = _importados(self.texto(ruta), self._modulos)
        return self._dependencias[modulo]

    def cierre(self, raices: Iterable[str]) -> set[str]:
        visto: set[str] = set()
        pendientes = [m for m in raices if m in self._modulos]
        while pendientes:
            modulo = pendientes.pop()
            if modulo in visto:
                continue
            visto.add(modulo)
            pendientes.extend(self.dependencias_directas(modulo) - visto)
        return visto

    def aceptaciones(self) -> list[str]:
        return [
            r
            for r in self.ficheros
            if r.startswith(ACEPTACION) and r.rsplit("/", 1)[-1].startswith("test_historia_")
        ]


def _referencias_literales(cambiado: str) -> list[str]:
    """Cadenas que, si aparecen en un test, indican que lee `cambiado` (él o su directorio)."""
    partes = cambiado.split("/")
    claves = [cambiado, partes[-1]]
    for i in range(1, len(partes)):
        if i == 1 and partes[0] == "docs":
            continue  # «docs/» aparece en demasiados tests: basta la ruta o su carpeta concreta
        claves.append("/".join(partes[:i]) + "/")
        if i >= 2:
            claves.append("/".join(partes[:i]))
    return claves


def es_texto_con_marca(ruta: str, contenido: str) -> bool:
    """Fichero de `src/` que define una marca de validación de textos públicos."""
    return ruta.startswith("src/") and ruta.endswith(".py") and MARCA_TEXTOS in contenido


def elegir(cambiados: Iterable[str], proyecto: Proyecto) -> Seleccion:
    cambiados = sorted({c for c in cambiados if c})
    riesgo = [
        c
        for c in cambiados
        if c.startswith(PREFIJOS_RIESGO)
        or _compartido(c)
        or es_texto_con_marca(c, proyecto.texto(c))
    ]
    todas_aceptaciones = proyecto.aceptaciones()

    def todas(motivo: str) -> Seleccion:
        return Seleccion(True, tuple(todas_aceptaciones), tuple(riesgo), motivo)

    modulos_cambiados: list[str] = []
    datos_cambiados: list[str] = []
    elegidas: set[str] = set()
    for ruta in cambiados:
        if _compartido(ruta):
            return todas(f"configuración compartida: {ruta}")
        if ruta.startswith(PREFIJOS_TODAS):
            return todas(f"ruta que los tests montan por piezas: {ruta}")
        if ruta in todas_aceptaciones:
            elegidas.add(ruta)
        modulo = _modulo_de(ruta)
        if modulo is not None and (ruta.startswith("src/") or ruta.startswith("tests/")):
            if ruta.startswith("tests/") and ruta in todas_aceptaciones:
                continue
            modulos_cambiados.append(modulo)
        elif ruta.startswith(PREFIJOS_DATOS):
            datos_cambiados.append(ruta)
        elif ruta in RAIZ_INOCUA:
            continue
        elif ruta.startswith("tests/") and ruta.endswith(".py"):
            continue  # un test unitario: corre en el paso de unitarios
        elif ruta.startswith(("src/",)):
            datos_cambiados.append(ruta)  # recurso no Python de src/ (json, md...)
        else:
            return todas(f"fichero sin regla conocida: {ruta}")

    for aceptacion in todas_aceptaciones:
        if aceptacion in elegidas:
            continue
        modulo = _modulo_de(aceptacion)
        assert modulo is not None
        cierre = proyecto.cierre([modulo])
        if cierre & set(modulos_cambiados):
            elegidas.add(aceptacion)
            continue
        if datos_cambiados:
            textos = [proyecto.texto(aceptacion)] + [
                proyecto.texto(proyecto.rutas_por_modulo[m])
                for m in cierre
                if m.startswith("tests.") and m != modulo
            ]
            claves = [k for d in datos_cambiados for k in _referencias_literales(d)]
            if any(k in t for k in claves for t in textos):
                elegidas.add(aceptacion)
    return Seleccion(False, tuple(sorted(elegidas)), tuple(riesgo))


def proyecto_de_disco(raiz: Path = RAIZ) -> Proyecto:
    salida = subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, cwd=raiz, check=True
    ).stdout
    ficheros = [f for f in salida.split("\n") if f]
    return Proyecto(ficheros, lambda r: (raiz / r).read_text(encoding="utf-8", errors="replace"))


def cambiados_contra(base: str, raiz: Path = RAIZ) -> list[str]:
    salida = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        capture_output=True,
        text=True,
        cwd=raiz,
        check=True,
    ).stdout
    return [f for f in salida.split("\n") if f]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main")
    args = parser.parse_args(argv)
    seleccion = elegir(cambiados_contra(args.base), proyecto_de_disco())
    json.dump(seleccion.como_dict(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
