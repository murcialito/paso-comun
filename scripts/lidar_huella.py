"""¿El MDT del IGN deja ver la huella de un camino arado? (historia #583, spike).

Uso (en local, con las hojas bajadas a mano por el fundador, #531):

    uv run python scripts/lidar_huella.py --casos <casos.json> [--lidar data/raw/lidar] \
        [--salida data/derived/lidar_huella]

Terceros solo aquí (numpy y Pillow, que ya están en el entorno de desarrollo); no entra en
``src/parcel_intel/`` ni se publica nada. No descarga nada ni llama a red: si falta un ráster,
su ``.procedencia.json`` o un campo de la procedencia, sale con 1 nombrando qué falta.

Entrada
- ``<lidar>/*.asc``: ráster ESRI ASCII (MDT02/MDT01 del CNIG en EPSG:25830, 1 punto por celda).
  Cada ``<hoja>.asc`` lleva ``<hoja>.asc.procedencia.json`` con ``url``, ``fecha_descarga`` y
  ``licencia`` (literal).
- ``--casos``: ``{"formato": "lidar_casos@1", "casos": [{"id", "rol": "hubo_camino_arado" |
  "control_vivo", "linea": [[x, y], ...]}]}`` con el eje en EPSG:25830 (metros). Sin titularidad
  ni referencias catastrales: el script rechaza cualquier id o clave con forma de referencia.

Salida (en ``--salida``, fuera de git): ``<id>.png`` (sombreado a la izquierda, relieve local a
la derecha, con el eje) y ``medidas.json``. Sin LLM.

Medida. Relieve local = MDT menos su media en un entorno cuadrado de ``--entorno`` m (por defecto
25). Por estaciones cada ``--paso`` m a lo largo del eje se toma el perfil perpendicular de
±``--semiancho`` m. ``contraste`` de una estación = media del relieve local a ≤ 1,5 m del eje menos
la media entre 4 y 8 m; ``rastro`` = mediana de los contrastes en valor absoluto; ``constancia`` =
fracción de estaciones con el mismo signo que la mediana y |contraste| ≥ ``--minimo`` m. La nulidad
(suelo sin camino) sale de los mismos cálculos sobre copias del eje desplazadas ±20, ±40 y ±60 m;
``razon`` = rastro / máximo de la nulidad. «Distingue» solo si todos los casos «hubo camino» tienen
razón > 1 y constancia ≥ 0,6 y la mediana de sus razones supera la de los controles. Umbrales
iniciales, NO validados.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import warnings
from pathlib import Path
from typing import Any

import numpy as np

FORMATO = "lidar_casos@1"
ROLES = ("hubo_camino_arado", "control_vivo")
CAMPOS_PROCEDENCIA = ("url", "fecha_descarga", "licencia")
REF_CATASTRAL = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b")
DESPLAZAMIENTOS_NULIDAD = (-60.0, -40.0, -20.0, 20.0, 40.0, 60.0)
MIN_CONSTANCIA = 0.6


class FaltaDato(Exception):
    """Falta o no es válido algo de la entrada; se informa y se sale con 1."""


class Raster:
    """Ráster ESRI ASCII; filas de norte a sur, origen en la esquina inferior izquierda."""

    def __init__(self, data: np.ndarray, x0: float, y0: float, celda: float) -> None:
        self.data = data
        self.x0 = x0
        self.y0 = y0
        self.celda = celda

    @property
    def alto(self) -> int:
        return int(self.data.shape[0])

    @property
    def ancho(self) -> int:
        return int(self.data.shape[1])

    def contiene(self, x: float, y: float) -> bool:
        c = (x - self.x0) / self.celda
        f = self.alto - (y - self.y0) / self.celda
        return 0 <= c < self.ancho - 1 and 0 <= f < self.alto - 1

    def muestra(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Interpolación bilineal de la superficie en (x, y); NaN fuera o sobre huecos."""
        c = (x - self.x0) / self.celda - 0.5
        f = self.alto - (y - self.y0) / self.celda - 0.5
        c0 = np.floor(c).astype(int)
        f0 = np.floor(f).astype(int)
        ok = (c0 >= 0) & (c0 < self.ancho - 1) & (f0 >= 0) & (f0 < self.alto - 1)
        c0c = np.clip(c0, 0, self.ancho - 2)
        f0c = np.clip(f0, 0, self.alto - 2)
        tc = c - c0c
        tf = f - f0c
        d = self.data
        v = (
            d[f0c, c0c] * (1 - tc) * (1 - tf)
            + d[f0c, c0c + 1] * tc * (1 - tf)
            + d[f0c + 1, c0c] * (1 - tc) * tf
            + d[f0c + 1, c0c + 1] * tc * tf
        )
        return np.where(ok, v, np.nan)


def leer_asc(path: Path) -> Raster:
    cab: dict[str, float] = {}
    with path.open("r", encoding="ascii") as fh:
        for _ in range(6):
            pos = fh.tell()
            partes = fh.readline().split()
            if len(partes) != 2 or not partes[0].replace("_", "").isalpha():
                fh.seek(pos)
                break
            cab[partes[0].lower()] = float(partes[1])
        cuerpo = np.loadtxt(fh, dtype=np.float64, ndmin=2)
    for clave in ("ncols", "nrows", "cellsize"):
        if clave not in cab:
            raise FaltaDato(f"{path.name}: falta `{clave}` en la cabecera ASC")
    nodata = cab.get("nodata_value", -9999.0)
    if cuerpo.shape != (int(cab["nrows"]), int(cab["ncols"])):
        raise FaltaDato(f"{path.name}: el tamaño del cuerpo no casa con la cabecera")
    cuerpo = np.where(cuerpo == nodata, np.nan, cuerpo)
    if "xllcenter" in cab:
        x0 = cab["xllcenter"] - cab["cellsize"] / 2
        y0 = cab.get("yllcenter", 0.0) - cab["cellsize"] / 2
    else:
        x0 = cab.get("xllcorner", 0.0)
        y0 = cab.get("yllcorner", 0.0)
    return Raster(cuerpo, x0, y0, cab["cellsize"])


def comprobar_procedencia(asc: Path) -> None:
    prov = asc.with_name(asc.name + ".procedencia.json")
    if not prov.is_file():
        raise FaltaDato(f"falta {prov.name} (url, fecha de descarga y licencia literal)")
    try:
        datos = json.loads(prov.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FaltaDato(f"{prov.name}: no es un JSON legible") from exc
    for campo in CAMPOS_PROCEDENCIA:
        if not isinstance(datos, dict) or not str(datos.get(campo, "")).strip():
            raise FaltaDato(f"{prov.name}: falta `{campo}`")


def leer_rasters(directorio: Path) -> list[Raster]:
    if not directorio.is_dir():
        raise FaltaDato(f"falta el directorio {directorio} con las hojas del MDT bajadas a mano")
    hojas = sorted(directorio.glob("*.asc"))
    if not hojas:
        raise FaltaDato(f"no hay ningún .asc en {directorio} (hojas del MDT02, bajadas a mano)")
    for hoja in hojas:
        comprobar_procedencia(hoja)
    return [leer_asc(h) for h in hojas]


def leer_casos(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FaltaDato(f"falta el fichero de casos {path}")
    texto = path.read_text(encoding="utf-8")
    if REF_CATASTRAL.search(texto):
        raise FaltaDato("el fichero de casos contiene algo con forma de referencia catastral")
    try:
        datos = json.loads(texto)
    except ValueError as exc:
        raise FaltaDato("el fichero de casos no es JSON") from exc
    if not isinstance(datos, dict) or datos.get("formato") != FORMATO:
        raise FaltaDato(f"el fichero de casos debe tener formato {FORMATO}")
    casos = datos.get("casos")
    if not isinstance(casos, list) or not casos:
        raise FaltaDato("el fichero de casos no tiene casos")
    vistos: set[str] = set()
    for c in casos:
        if not isinstance(c, dict) or set(c) != {"id", "rol", "linea"}:
            raise FaltaDato("cada caso lleva exactamente id, rol y linea")
        if not isinstance(c["id"], str) or not re.fullmatch(r"[a-z0-9-]+", c["id"]):
            raise FaltaDato("id de caso no válido (a-z, 0-9 y guiones)")
        if c["id"] in vistos:
            raise FaltaDato(f"id de caso repetido: {c['id']}")
        vistos.add(c["id"])
        if c["rol"] not in ROLES:
            raise FaltaDato(f"{c['id']}: rol fuera de {ROLES}")
        linea = c["linea"]
        if (
            not isinstance(linea, list)
            or len(linea) < 2
            or any(
                not isinstance(p, list)
                or len(p) != 2
                or not all(isinstance(v, int | float) for v in p)
                for p in linea
            )
        ):
            raise FaltaDato(f"{c['id']}: linea debe ser una lista de al menos 2 puntos [x, y]")
    return casos


def unir(rasters: list[Raster]) -> Raster:
    """Mosaico de hojas con la misma celda, alineadas a la rejilla de la primera."""
    celda = rasters[0].celda
    if any(abs(r.celda - celda) > 1e-9 for r in rasters):
        raise FaltaDato("las hojas del MDT no tienen todas la misma celda")
    x0 = min(r.x0 for r in rasters)
    y0 = min(r.y0 for r in rasters)
    x1 = max(r.x0 + r.ancho * celda for r in rasters)
    y1 = max(r.y0 + r.alto * celda for r in rasters)
    ancho = round((x1 - x0) / celda)
    alto = round((y1 - y0) / celda)
    mosaico = np.full((alto, ancho), np.nan)
    for r in rasters:
        c = round((r.x0 - x0) / celda)
        f = round((y1 - (r.y0 + r.alto * celda)) / celda)
        mosaico[f : f + r.alto, c : c + r.ancho] = r.data
    return Raster(mosaico, x0, y0, celda)


def _media_movil(a: np.ndarray, radio: int) -> np.ndarray:
    """Media en una ventana cuadrada de lado 2·radio+1, ignorando NaN (suma integral)."""
    valido = ~np.isnan(a)
    z = np.where(valido, a, 0.0)
    n = valido.astype(float)
    pad = ((radio + 1, radio), (radio + 1, radio))
    sz = np.pad(z, pad).cumsum(0).cumsum(1)
    sn = np.pad(n, pad).cumsum(0).cumsum(1)
    k = 2 * radio + 1
    h, w = a.shape

    def caja(s: np.ndarray) -> np.ndarray:
        return s[k : k + h, k : k + w] - s[0:h, k : k + w] - s[k : k + h, 0:w] + s[0:h, 0:w]

    cuenta = caja(sn)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(cuenta > 0, caja(sz) / cuenta, np.nan)


def relieve_local(r: Raster, entorno_m: float) -> Raster:
    radio = max(1, round(entorno_m / (2 * r.celda)))
    return Raster(r.data - _media_movil(r.data, radio), r.x0, r.y0, r.celda)


def sombreado(r: Raster, azimut: float = 315.0, altura: float = 45.0) -> np.ndarray:
    gy, gx = np.gradient(np.nan_to_num(r.data, nan=float(np.nanmean(r.data))), r.celda)
    pendiente = np.arctan(np.hypot(gx, gy))
    aspecto = np.arctan2(gy, -gx)
    az = math.radians(360.0 - azimut + 90.0)
    al = math.radians(altura)
    h = np.sin(al) * np.cos(pendiente) + np.cos(al) * np.sin(pendiente) * np.cos(az - aspecto)
    return np.clip(h, 0.0, 1.0)


def estaciones(linea: np.ndarray, paso: float) -> tuple[np.ndarray, np.ndarray]:
    """Puntos cada ``paso`` m a lo largo de la polilínea y su normal unitaria."""
    seg = np.diff(linea, axis=0)
    largo = np.hypot(seg[:, 0], seg[:, 1])
    if not np.all(largo > 0):
        raise FaltaDato("la línea tiene dos puntos seguidos iguales")
    acum = np.concatenate([[0.0], np.cumsum(largo)])
    s = np.arange(paso / 2, acum[-1], paso)
    if s.size == 0:
        raise FaltaDato("la línea es más corta que el paso de estación")
    i = np.clip(np.searchsorted(acum, s, side="right") - 1, 0, len(seg) - 1)
    t = (s - acum[i]) / largo[i]
    pts = linea[i] + seg[i] * t[:, None]
    tang = seg[i] / largo[i][:, None]
    normal = np.stack([-tang[:, 1], tang[:, 0]], axis=1)
    return pts, normal


def contrastes(
    relieve: Raster, linea: np.ndarray, paso: float, semiancho: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(contraste por estación, distancias del perfil, perfil medio) de una línea."""
    pts, nor = estaciones(linea, paso)
    d = np.arange(-semiancho, semiancho + 1e-9, relieve.celda)
    x = pts[:, 0:1] + nor[:, 0:1] * d[None, :]
    y = pts[:, 1:2] + nor[:, 1:2] * d[None, :]
    perfiles = relieve.muestra(x, y)
    centro = np.abs(d) <= 1.5
    flanco = (np.abs(d) >= 4.0) & (np.abs(d) <= 8.0)
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        c = np.nanmean(perfiles[:, centro], axis=1) - np.nanmean(perfiles[:, flanco], axis=1)
        medio = np.nanmean(perfiles, axis=0)
    return c[~np.isnan(c)], d, medio


def desplazar(linea: np.ndarray, metros: float) -> np.ndarray:
    """Copia de la línea desplazada ``metros`` por la normal de su primer segmento."""
    seg = linea[1] - linea[0]
    n = np.array([-seg[1], seg[0]]) / math.hypot(seg[0], seg[1])
    return linea + n * metros


def medir(
    relieve: Raster, linea: np.ndarray, paso: float, semiancho: float, minimo: float
) -> dict[str, Any]:
    c, d, medio = contrastes(relieve, linea, paso, semiancho)
    if c.size == 0:
        raise FaltaDato("el eje cae fuera de las hojas del MDT (o sobre huecos)")
    mediana = float(np.median(c))
    rastro = float(np.median(np.abs(c)))
    constancia = float(np.mean((np.sign(c) == np.sign(mediana)) & (np.abs(c) >= minimo)))
    nulos: list[float] = []
    for m in DESPLAZAMIENTOS_NULIDAD:
        cn, _, _ = contrastes(relieve, desplazar(linea, m), paso, semiancho)
        if cn.size:
            nulos.append(float(np.median(np.abs(cn))))
    nulo_max = max(nulos) if nulos else float("nan")
    razon = rastro / nulo_max if nulos and nulo_max > 0 else float("nan")
    return {
        "estaciones": int(c.size),
        "contraste_mediano_m": round(mediana, 3),
        "rastro_m": round(rastro, 3),
        "constancia": round(constancia, 3),
        "nulidad_max_m": round(nulo_max, 3),
        "razon": round(razon, 3),
        "perfil_medio": {
            "distancia_m": [round(float(v), 2) for v in d],
            "relieve_m": [None if math.isnan(v) else round(float(v), 3) for v in medio],
        },
    }


def veredicto(medidas: dict[str, dict[str, Any]], roles: dict[str, str]) -> dict[str, Any]:
    def razones(rol: str) -> list[float]:
        return [
            m["razon"] for k, m in medidas.items() if roles[k] == rol and not math.isnan(m["razon"])
        ]

    casos = razones("hubo_camino_arado")
    controles = razones("control_vivo")
    cons = [m["constancia"] for k, m in medidas.items() if roles[k] == "hubo_camino_arado"]
    if not casos or not controles:
        return {"distingue": None, "motivo": "faltan casos o controles con medida"}
    ok = (
        min(casos) > 1.0
        and min(cons) >= MIN_CONSTANCIA
        and float(np.median(casos)) > float(np.median(controles))
    )
    return {
        "distingue": bool(ok),
        "mediana_razon_casos": round(float(np.median(casos)), 3),
        "mediana_razon_controles": round(float(np.median(controles)), 3),
        "motivo": "criterio de la cabecera del script (umbrales iniciales, no validados)",
    }


def _png(path: Path, r: Raster, relieve: Raster, linea: np.ndarray, margen: float) -> None:
    from PIL import Image, ImageDraw

    x0, x1 = linea[:, 0].min() - margen, linea[:, 0].max() + margen
    y0, y1 = linea[:, 1].min() - margen, linea[:, 1].max() + margen
    paso = r.celda
    xs = np.arange(x0, x1, paso) + paso / 2
    ys = np.arange(y1, y0, -paso) - paso / 2
    gx, gy = np.meshgrid(xs, ys)
    sh = sombreado(r)
    sh_r = Raster(sh, r.x0, r.y0, r.celda)
    a = np.nan_to_num(sh_r.muestra(gx, gy), nan=0.5)
    b = relieve.muestra(gx, gy)
    b_img = np.clip(0.5 + np.nan_to_num(b) / 1.0, 0.0, 1.0)  # ±0,5 m a gris extremo
    lado = np.concatenate([a, b_img], axis=1)
    img = Image.fromarray((lado * 255).astype(np.uint8)).convert("RGB")
    esc = max(1, 400 // max(img.size[1], 1))
    img = img.resize((img.size[0] * esc, img.size[1] * esc), Image.NEAREST)
    dib = ImageDraw.Draw(img)
    ancho = a.shape[1] * esc
    for desplaza in (0, ancho):
        pts = [
            (desplaza + (px - x0) / paso * esc, (y1 - py) / paso * esc) for px, py in linea.tolist()
        ]
        dib.line(pts, fill=(255, 0, 0), width=1)
    img.save(path)


def ejecutar(
    casos_path: Path,
    lidar: Path,
    salida: Path,
    entorno: float,
    paso: float,
    semiancho: float,
    minimo: float,
) -> dict[str, Any]:
    casos = leer_casos(casos_path)
    mdt = unir(leer_rasters(lidar))
    relieve = relieve_local(mdt, entorno)
    for c in casos:
        linea = np.array(c["linea"], dtype=float)
        if not all(mdt.contiene(float(x), float(y)) for x, y in linea):
            raise FaltaDato(
                f"{c['id']}: el eje sale de las hojas del MDT; falta la hoja que lo cubre"
            )
    salida.mkdir(parents=True, exist_ok=True)
    medidas: dict[str, dict[str, Any]] = {}
    for c in casos:
        linea = np.array(c["linea"], dtype=float)
        medidas[c["id"]] = medir(relieve, linea, paso, semiancho, minimo)
        _png(salida / f"{c['id']}.png", mdt, relieve, linea, 30.0)
    roles = {c["id"]: c["rol"] for c in casos}
    informe = {
        "formato": "lidar_huella@1",
        "celda_m": mdt.celda,
        "parametros": {
            "entorno_m": entorno,
            "paso_m": paso,
            "semiancho_m": semiancho,
            "minimo_m": minimo,
        },
        "casos": {k: {"rol": roles[k], **m} for k, m in medidas.items()},
        "veredicto": veredicto(medidas, roles),
    }
    (salida / "medidas.json").write_text(
        json.dumps(informe, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return informe


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else "")
    p.add_argument("--casos", type=Path, required=True)
    p.add_argument("--lidar", type=Path, default=Path("data/raw/lidar"))
    p.add_argument("--salida", type=Path, default=Path("data/derived/lidar_huella"))
    p.add_argument("--entorno", type=float, default=25.0)
    p.add_argument("--paso", type=float, default=5.0)
    p.add_argument("--semiancho", type=float, default=15.0)
    p.add_argument("--minimo", type=float, default=0.05)
    a = p.parse_args(argv)
    if "site" in a.salida.resolve().parts:
        print("ERROR: la salida no puede estar bajo site/", file=sys.stderr)
        return 1
    try:
        informe = ejecutar(a.casos, a.lidar, a.salida, a.entorno, a.paso, a.semiancho, a.minimo)
    except FaltaDato as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for k, m in informe["casos"].items():
        print(
            f"{k} [{m['rol']}]: rastro={m['rastro_m']} m constancia={m['constancia']} "
            f"nulidad={m['nulidad_max_m']} m razon={m['razon']}"
        )
    v = informe["veredicto"]
    print(f"distingue: {v['distingue']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
