"""Comprueba que el sitio estático sigue siendo ligero (historias #86 y #876).

Uso: python3 scripts/comprobar_peso_sitio.py <sitio> [--max-municipios N]

Mide dos pesos: el de red (bytes gzip nivel 6, lo que baja el navegador) y el de disco
(bytes sin comprimir, lo que parsea). Falla (código 1) y nombra el fichero o municipio, su
tamaño y el umbral superado si:
- algún GeoJSON de ``datos/<capa>/<ine>.geojson`` supera 1 MB gzip o 3 MB en disco;
- lo que carga una pantalla (todas las capas de un municipio) supera 3 MB gzip u 8 MB en disco;
- ``datos/relatos.json`` supera 30 kB gzip (lo descarga toda visita, #1122);
- la suma de todo el sitio supera 15 MB gzip o 40 MB en disco;
- vista amplia: la suma de ``camino_actual`` y ``discrepancias`` de los N municipios más
  pesados supera 3 MB gzip o 10 MB en disco. N es el ``maxMunicipios`` de ``site/config.js``
  (``site/config.js`` junto al sitio o dentro de él) o la opción ``--max-municipios``.

Si se superan, el camino no es forzar la simplificación sino pasar a teselas vectoriales
(.pmtiles), según el ADR del visor (#85). Solo stdlib.
"""

from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

# Umbrales de disco (parseo).
MAX_GEOJSON_BYTES = 3_000_000
MAX_SITE_BYTES = 40_000_000
MAX_SCREEN_BYTES = 8_000_000
MAX_WIDE_BYTES = 10_000_000
# Umbrales de red (gzip nivel 6).
MAX_GEOJSON_GZIP = 1_000_000
MAX_SITE_GZIP = 15_000_000
MAX_SCREEN_GZIP = 3_000_000
MAX_WIDE_GZIP = 3_000_000
# `relatos.json` lo pide toda visita al arrancar (#1122); unos 5 kB en 2026-12.
MAX_RELATOS_GZIP = 30_000

WIDE_LAYERS = ("camino_actual", "discrepancias")
DEFAULT_MAX_MUNICIPIOS = 7
GZIP_LEVEL = 6


def _gzip_size(path: Path) -> int:
    return len(gzip.compress(path.read_bytes(), compresslevel=GZIP_LEVEL, mtime=0))


def pesos(sitio: Path) -> dict[Path, tuple[int, int]]:
    """Devuelve, por fichero (ruta relativa al sitio), ``(bytes en disco, bytes gzip)``."""
    result: dict[Path, tuple[int, int]] = {}
    for path in sorted(sitio.rglob("*")):
        if path.is_file():
            result[path.relative_to(sitio)] = (path.stat().st_size, _gzip_size(path))
    return result


def leer_max_municipios(sitio: Path) -> int | None:
    """Lee ``maxMunicipios`` de ``config.js`` (dentro del sitio o en ``site/`` junto a él)."""
    for candidate in (sitio / "config.js", sitio / "site" / "config.js"):
        if candidate.is_file():
            match = re.search(r"maxMunicipios\s*[:=]\s*(\d+)", candidate.read_text("utf-8"))
            if match:
                return int(match.group(1))
    return None


def _is_layer_file(rel: Path) -> bool:
    return rel.parts[0] == "datos" and len(rel.parts) == 3 and rel.suffix.lower() == ".geojson"


def comprobar(sitio: Path, max_municipios: int | None = None) -> list[str]:
    n = max_municipios or leer_max_municipios(sitio) or DEFAULT_MAX_MUNICIPIOS
    errors: list[str] = []
    total_disk = total_gzip = 0
    screens: dict[str, list[int]] = {}
    wide: dict[str, list[int]] = {}
    for rel, (disk, comp) in pesos(sitio).items():
        total_disk += disk
        total_gzip += comp
        if rel.as_posix() == "datos/relatos.json" and comp > MAX_RELATOS_GZIP:
            errors.append(
                f"{rel}: {comp} bytes gzip, supera el umbral de "
                f"{MAX_RELATOS_GZIP} bytes de los relatos (red)"
            )
        if rel.suffix.lower() != ".geojson":
            continue
        if disk > MAX_GEOJSON_BYTES:
            errors.append(
                f"{rel}: {disk} bytes en disco, supera el umbral de "
                f"{MAX_GEOJSON_BYTES} bytes por fichero (disco)"
            )
        if comp > MAX_GEOJSON_GZIP:
            errors.append(
                f"{rel}: {comp} bytes gzip, supera el umbral de "
                f"{MAX_GEOJSON_GZIP} bytes por fichero (red)"
            )
        if _is_layer_file(rel):
            acc = screens.setdefault(rel.stem, [0, 0])
            acc[0] += disk
            acc[1] += comp
            if rel.parts[1] in WIDE_LAYERS:
                acc = wide.setdefault(rel.stem, [0, 0])
                acc[0] += disk
                acc[1] += comp
    for ine, (disk, comp) in sorted(screens.items()):
        if disk > MAX_SCREEN_BYTES:
            errors.append(
                f"municipio {ine}: {disk} bytes por pantalla en disco, supera el umbral "
                f"de {MAX_SCREEN_BYTES} bytes (disco)"
            )
        if comp > MAX_SCREEN_GZIP:
            errors.append(
                f"municipio {ine}: {comp} bytes gzip por pantalla, supera el umbral "
                f"de {MAX_SCREEN_GZIP} bytes (red)"
            )
    wide_disk = sum(sorted((v[0] for v in wide.values()), reverse=True)[:n])
    wide_gzip = sum(sorted((v[1] for v in wide.values()), reverse=True)[:n])
    if wide_disk > MAX_WIDE_BYTES:
        errors.append(
            f"vista amplia ({n} municipios más pesados): {wide_disk} bytes en disco, "
            f"supera el umbral de {MAX_WIDE_BYTES} bytes (disco)"
        )
    if wide_gzip > MAX_WIDE_GZIP:
        errors.append(
            f"vista amplia ({n} municipios más pesados): {wide_gzip} bytes gzip, "
            f"supera el umbral de {MAX_WIDE_GZIP} bytes (red)"
        )
    if total_disk > MAX_SITE_BYTES:
        errors.append(
            f"{sitio}: {total_disk} bytes en total en disco, supera el umbral de "
            f"{MAX_SITE_BYTES} bytes (disco)"
        )
    if total_gzip > MAX_SITE_GZIP:
        errors.append(
            f"{sitio}: {total_gzip} bytes gzip en total, supera el umbral de "
            f"{MAX_SITE_GZIP} bytes (red)"
        )
    return errors


def resumen(sitio: Path, max_municipios: int | None = None) -> list[str]:
    """Líneas de resumen: disco y gzip por GeoJSON, por pantalla y del sitio."""
    n = max_municipios or leer_max_municipios(sitio) or DEFAULT_MAX_MUNICIPIOS
    lines: list[str] = []
    screens: dict[str, list[int]] = {}
    total = [0, 0]
    for rel, (disk, comp) in pesos(sitio).items():
        total[0] += disk
        total[1] += comp
        if rel.suffix.lower() == ".geojson":
            lines.append(f"{rel}: disco={disk} gzip={comp}")
            if _is_layer_file(rel):
                acc = screens.setdefault(rel.stem, [0, 0])
                acc[0] += disk
                acc[1] += comp
    for ine, (disk, comp) in sorted(screens.items()):
        lines.append(f"pantalla {ine}: disco={disk} gzip={comp}")
    lines.append(f"sitio: disco={total[0]} gzip={total[1]} (vista amplia con N={n})")
    return lines


def main(sitio: str, max_municipios: int | None = None) -> int:
    path = Path(sitio)
    if not path.is_dir():
        print(f"error: {path} no es un directorio", file=sys.stderr)
        return 2
    for line in resumen(path, max_municipios):
        print(line)
    errors = comprobar(path, max_municipios)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    if errors:
        print(
            "Si no basta con simplificar, el siguiente paso son teselas vectoriales "
            "(.pmtiles), ver el ADR del visor (#85). Umbrales de red (gzip): "
            f"{MAX_GEOJSON_GZIP} por fichero, {MAX_SCREEN_GZIP} por pantalla, "
            f"{MAX_WIDE_GZIP} vista amplia, {MAX_SITE_GZIP} sitio; de disco: "
            f"{MAX_GEOJSON_BYTES}, {MAX_SCREEN_BYTES}, {MAX_WIDE_BYTES}, {MAX_SITE_BYTES}.",
            file=sys.stderr,
        )
    return 1 if errors else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    n: int | None = None
    if len(args) == 3 and args[1] == "--max-municipios" and args[2].isdigit():
        n = int(args[2])
        args = args[:1]
    if len(args) != 1:
        print("uso: comprobar_peso_sitio.py <sitio> [--max-municipios N]", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(args[0], n))
