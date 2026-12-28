"""Decide si una PR puede fusionarse sola con el auto-merge nativo de GitHub (historia #1097).

Uso (solo la sesión principal, siempre con la versión de `main`, nunca la de la rama de la PR):

    git fetch -q origin main
    git show origin/main:scripts/fusion_automatica.py | uv run python - <pr> [--activar]

Imprime «sí» o «no» con los motivos y sale con 0 o 1 (2 si falla la activación). Ante cualquier
dato que no pueda leer, «no». `--toca-principios` marca una PR que toca titularidad, textos
públicos, licencias o aprobación humana y que por tanto espera el `APROBADO` del revisor.

Solo stdlib y `gh`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

REPOSITORIO = "murcialito/paso-comun"
# `.claude/`, `pyproject.toml` y el selector de aceptaciones cambian las reglas o lo que se
# comprueba: tampoco se fusionan solos (decisión del fundador, 2026-12-28).
PREFIJOS_EXCLUIDOS = ("curated/", "site/", ".github/workflows/", "infra/", ".claude/")
FICHEROS_EXCLUIDOS = ("pyproject.toml", "scripts/elegir_aceptaciones.py")
COMPROBADOR = "scripts/fusion_automatica.py"
ETIQUETAS_QUE_BLOQUEAN = ("veto", "pendiente-local")

Gh = Callable[[Sequence[str]], str]


class LecturaError(Exception):
    """No se ha podido leer algo que la decisión necesita."""


@dataclass(frozen=True)
class Fichero:
    ruta: str
    anterior: str | None = None


@dataclass(frozen=True)
class Comentario:
    cuerpo: str
    asociacion: str
    creado: datetime


@dataclass(frozen=True)
class Datos:
    estado: str
    borrador: bool
    base: str
    sha: str
    fecha_ultimo_commit: datetime
    etiquetas: frozenset[str]
    ficheros: tuple[Fichero, ...]
    etiquetas_historia: tuple[frozenset[str], ...]
    comentarios: tuple[Comentario, ...]


def _excluida(ruta: str) -> bool:
    return (
        ruta.startswith(PREFIJOS_EXCLUIDOS)
        or ruta == COMPROBADOR
        or ruta in FICHEROS_EXCLUIDOS
        or ruta.rsplit("/", 1)[-1] == "CLAUDE.md"
    )


def _rutas(ficheros: Sequence[Fichero]) -> list[str]:
    return [r for f in ficheros for r in (f.ruta, f.anterior) if r is not None]


def aprobada_por_revisor(comentarios: Sequence[Comentario], desde: datetime) -> bool:
    """El último veredicto del dueño del repo es `APROBADO` y es posterior a `desde`."""
    veredictos = [
        c
        for c in comentarios
        if c.asociacion == "OWNER" and c.cuerpo.lstrip().startswith("Revisión:")
    ]
    if not veredictos:
        return False
    ultimo = max(veredictos, key=lambda c: c.creado)
    return ultimo.cuerpo.lstrip().startswith("Revisión: APROBADO") and ultimo.creado > desde


def decidir(datos: Datos, *, toca_principios: bool = False) -> list[str]:
    """Motivos para no fusionar sola; una lista vacía es «sí»."""
    motivos: list[str] = []
    if datos.estado != "open":
        motivos.append("la PR no está abierta")
    if datos.borrador:
        motivos.append("la PR está en borrador")
    if datos.base != "main":
        motivos.append(f"la PR no va contra main sino contra {datos.base}")
    for etiqueta in ETIQUETAS_QUE_BLOQUEAN:
        if etiqueta in datos.etiquetas:
            motivos.append(f"etiqueta {etiqueta}")
    rutas = _rutas(datos.ficheros)
    excluidas = sorted({r for r in rutas if _excluida(r)})
    if excluidas:
        motivos.append("toca rutas que no se fusionan solas: " + ", ".join(excluidas))

    requiere = []
    if not datos.etiquetas_historia:
        motivos.append("no se sabe de qué historia es la PR")
    for etiquetas in datos.etiquetas_historia:
        tallas = {e for e in etiquetas if e.startswith("talla:")}
        if not tallas:
            motivos.append("la issue de la historia no tiene talla")
        if "talla:l" in tallas:
            requiere.append("historia talla:l")
    if any(r.startswith("docs/adr/") for r in rutas):
        requiere.append("añade o cambia un ADR")
    if toca_principios:
        requiere.append("toca principios")
    if requiere and not aprobada_por_revisor(datos.comentarios, datos.fecha_ultimo_commit):
        motivos.append(
            f"requiere revisión ({', '.join(dict.fromkeys(requiere))}) y no hay «Revisión: "
            "APROBADO» posterior al último commit"
        )
    return motivos


def ejecutar_gh(argumentos: Sequence[str]) -> str:
    try:
        salida = subprocess.run(["gh", *argumentos], capture_output=True, text=True, check=False)
    except OSError as error:
        raise LecturaError(f"no se puede ejecutar gh: {error}") from error
    if salida.returncode != 0:
        raise LecturaError(f"gh {' '.join(argumentos)}: {salida.stderr.strip()}")
    return salida.stdout


def _objeto(gh: Gh, ruta: str) -> Any:
    return json.loads(gh(["api", ruta]))


def _lista(gh: Gh, ruta: str) -> list[Any]:
    """Lista completa de un endpoint paginado: un elemento JSON por línea."""
    salida = gh(["api", ruta, "--paginate", "--jq", ".[] | @json"])
    return [json.loads(linea) for linea in salida.splitlines() if linea.strip()]


def _fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def historias(cuerpo: str, rama: str) -> list[int]:
    """Issues que la PR declara: `Closes #n` del cuerpo y la rama `claude/historia-<n>-…`."""
    numeros = re.findall(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?):?\s+#(\d+)", cuerpo, re.I)
    de_rama = re.match(r"claude/historia-(\d+)(?:-|$)", rama)
    if de_rama:
        numeros.append(de_rama.group(1))
    return sorted({int(n) for n in numeros})


def leer(pr: int, gh: Gh) -> Datos:
    base = f"repos/{REPOSITORIO}"
    try:
        datos = _objeto(gh, f"{base}/pulls/{pr}")
        sha = str(datos["head"]["sha"])
        ficheros = tuple(
            Fichero(f["filename"], f.get("previous_filename"))
            for f in _lista(gh, f"{base}/pulls/{pr}/files?per_page=100")
        )
        if not ficheros or len(ficheros) != datos["changed_files"]:
            raise LecturaError("la lista de ficheros está incompleta")
        commit = _objeto(gh, f"{base}/commits/{sha}")
        etiquetas_historia = tuple(
            frozenset(e["name"] for e in _objeto(gh, f"{base}/issues/{n}")["labels"])
            for n in historias(datos["body"] or "", datos["head"]["ref"])
        )
        comentarios = tuple(
            Comentario(c["body"] or "", c["author_association"], _fecha(c["created_at"]))
            for c in _lista(gh, f"{base}/issues/{pr}/comments?per_page=100")
        )
        return Datos(
            estado=datos["state"],
            borrador=bool(datos["draft"]),
            base=datos["base"]["ref"],
            sha=sha,
            fecha_ultimo_commit=_fecha(commit["commit"]["committer"]["date"]),
            etiquetas=frozenset(e["name"] for e in datos["labels"]),
            ficheros=ficheros,
            etiquetas_historia=etiquetas_historia,
            comentarios=comentarios,
        )
    except (KeyError, TypeError, ValueError) as error:
        raise LecturaError(f"respuesta inesperada de GitHub: {error!r}") from error


def orden_de_fusion(pr: int, sha: str) -> list[str]:
    return [
        "pr",
        "merge",
        str(pr),
        "--repo",
        REPOSITORIO,
        "--auto",
        "--squash",
        "--delete-branch",
        "--match-head-commit",
        sha,
    ]


def main(argv: Sequence[str] | None = None, gh: Gh = ejecutar_gh) -> int:
    parser = argparse.ArgumentParser(description="¿Puede esta PR fusionarse sola?")
    parser.add_argument("pr", type=int)
    parser.add_argument("--activar", action="store_true", help="si es «sí», activa el auto-merge")
    parser.add_argument("--toca-principios", action="store_true")
    args = parser.parse_args(argv)
    try:
        datos = leer(args.pr, gh)
    except LecturaError as error:
        print(f"no: no se puede leer: {error}")
        return 1
    motivos = decidir(datos, toca_principios=args.toca_principios)
    if motivos:
        print("no: " + "; ".join(motivos))
        return 1
    print(f"sí: PR #{args.pr} en {datos.sha}")
    if args.activar:
        try:
            gh(orden_de_fusion(args.pr, datos.sha))
        except LecturaError as error:
            print(f"no se ha activado: {error}")
            return 2
        print("auto-merge pedido (si ya estaba en verde, se ha fusionado)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
