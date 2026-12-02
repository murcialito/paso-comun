"""Verificación puntual de la historia #493 (no es código de producto).

Averigua qué ediciones intermedias del MTN50 (1934-1975) y del MTN25 (1995) del IGN cubren
los 7 municipios del ámbito, cómo se acceden y con qué licencia. Subcomandos:

- ``hojas``: GetFeatureInfo de las capas ``Enlace`` (MTN50) y ``EnlaceMTN25`` del WMS
  ``primera-edicion-mtn`` sobre una rejilla dentro de cada término: hojas, código de
  ediciones y enlace al Centro de Descargas.
- ``servicios``: GetCapabilities de otros servicios del IGN que podrían servir reediciones.
- ``fichas``: abre la ficha del Centro de Descargas de cada hoja (sin descargar ningún zip).
- ``detalles``: ficha ``detalleArchivo`` de cada archivo de las fichas (producto, fichero, año,
  tamaño, licencia y fórmulas literales de atribución). Nunca descarga el zip: la descarga
  exige un token reCAPTCHA v3 y no se intenta sortear.
- ``imagenes``: GetMap de una ventana de ejemplo de las capas ``MTN50`` y ``MTN25``.
- ``fixtures``: copia lo pequeño a ``tests/fixtures/caminos/mtn_ediciones/``.

Cachea lo crudo en ``data/raw/ign_mtn_ediciones/``.

Uso (requiere red):
    uv run python scripts/verificar_mtn_ediciones.py hojas
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verificar_catastrones import AMBITO, puntos_consulta  # noqa: E402
from verificar_planimetrias import curva_gradiente, decodificar_png_gris, dimensiones_png  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
RAW = REPO / "data" / "raw" / "ign_mtn_ediciones"
FIXTURES = REPO / "tests" / "fixtures" / "caminos" / "mtn_ediciones"
WMS = "https://www.ign.es/wms/primera-edicion-mtn"
UA = {"User-Agent": "parcel-intel-verificacion/0.1"}
CAPAS_HOJAS = {"MTN50": "Enlace", "MTN25": "EnlaceMTN25"}
# Otros servicios del IGN que podrían servir reediciones (se consulta su GetCapabilities).
SERVICIOS = {
    "primera-edicion-mtn": WMS,
    "mapa-raster": "https://www.ign.es/wms-inspire/mapa-raster",
    "mtn-raster": "https://www.ign.es/wms-inspire/mtn-raster",
    "ign-base": "https://www.ign.es/wms-inspire/ign-base",
    "mapas-historicos": "https://www.ign.es/wms/mapas-historicos",
    "minutas-cartograficas": "https://www.ign.es/wms/minutas-cartograficas",
    "planimetrias": "https://www.ign.es/wms/planimetrias",
    "mtn": "https://www.ign.es/wms/mtn",
}
# Código de edición del campo «Ediciones» de la capa Enlace: AAAA + 3 letras (sin documentar).
CODIGO = re.compile(r"^(\d{4})([a-z]{3})$")


def pedir(url: str, **kw: Any) -> requests.Response:
    for intento in range(4):
        try:
            r = requests.get(url, timeout=120, headers=UA, **kw)
        except requests.RequestException as e:
            if intento == 3:
                raise
            print("  reintento:", type(e).__name__)
            time.sleep(5 * (intento + 1))
            continue
        if r.status_code < 500:
            return r
        time.sleep(5 * (intento + 1))
    return r


def url_gfi(capa: str, x: float, y: float) -> str:
    bbox = f"{x - 50:.2f},{y - 50:.2f},{x + 50:.2f},{y + 50:.2f}"
    return (
        f"{WMS}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetFeatureInfo&LAYERS={capa}&STYLES="
        f"&QUERY_LAYERS={capa}&CRS=EPSG:25830&BBOX={bbox}&WIDTH=101&HEIGHT=101&I=50&J=50"
        "&INFO_FORMAT=text/html&FORMAT=image/png"
    )


def url_getmap(capa: str, bbox: tuple[float, float, float, float], ancho: int, alto: int) -> str:
    b = ",".join(f"{v:.2f}" for v in bbox)
    return (
        f"{WMS}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={capa}&STYLES="
        f"&CRS=EPSG:25830&BBOX={b}&WIDTH={ancho}&HEIGHT={alto}&FORMAT=image/png"
    )


def parsear_hoja(html: str) -> dict[str, Any] | None:
    """Extrae nombre, número, año, ediciones y enlace de la tabla del GFI (None si no hay)."""
    if "tablainfo" not in html:
        return None

    def campo(etiqueta: str) -> str:
        m = re.search(rf"(?:{etiqueta})\s*</th>\s*<td>\s*(.*?)\s*</td>", html, re.S)
        return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""

    enlace = re.search(r"href=\"?([^\" >]+buscar\.do[^\" >]*)", html)
    ediciones = campo("Ediciones")
    codigos = [c for c in ediciones.split(",") if c]
    return {
        "nombre": campo("Nombre"),
        "numero": campo("N[úu]mero|N&uacute;mero"),
        "anio": campo("A[ñn]o|A&ntilde;o"),
        "ediciones_codigo": ediciones,
        "ediciones": [
            {"codigo": c, "anio": int(m.group(1)), "sufijo": m.group(2)}
            for c in codigos
            if (m := CODIGO.match(c))
        ],
        "codigos_no_reconocidos": [c for c in codigos if not CODIGO.match(c)],
        "enlace": (enlace.group(1).replace("&amp;", "&") if enlace else ""),
    }


def hojas() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    resultado: dict[str, Any] = {
        "fecha_consulta": datetime.now(UTC).strftime("%Y-%m-%d"),
        "wms": WMS,
        "capas": CAPAS_HOJAS,
        "municipios": {},
    }
    for ine in AMBITO:
        pts = puntos_consulta(ine)
        por_producto: dict[str, dict[str, Any]] = {p: {} for p in CAPAS_HOJAS}
        sin_hoja = dict.fromkeys(CAPAS_HOJAS, 0)
        for x, y in pts:
            for producto, capa in CAPAS_HOJAS.items():
                r = pedir(url_gfi(capa, x, y))
                r.raise_for_status()
                r.encoding = "utf-8"
                hoja = parsear_hoja(r.text)
                if hoja is None:
                    sin_hoja[producto] += 1
                    continue
                vistas = por_producto[producto]
                if hoja["numero"] not in vistas:
                    vistas[hoja["numero"]] = {
                        **hoja,
                        "puntos": 0,
                        "ejemplo_25830": [round(x), round(y)],
                    }
                    (RAW / f"gfi_{capa}_{hoja['numero']}.html").write_text(r.text, encoding="utf-8")
                vistas[hoja["numero"]]["puntos"] += 1
        resultado["municipios"][ine] = {
            "puntos_consultados": len(pts),
            "puntos_sin_hoja": sin_hoja,
            **{p: sorted(v.values(), key=lambda h: h["numero"]) for p, v in por_producto.items()},
        }
        print(
            ine,
            len(pts),
            "puntos;",
            {
                p: [(h["numero"], h["ediciones_codigo"], h["puntos"]) for h in v.values()]
                for p, v in por_producto.items()
            },
            "sin hoja:",
            sin_hoja,
        )
    (RAW / "hojas.json").write_text(
        json.dumps(resultado, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def servicios() -> None:
    """GetCapabilities de los servicios candidatos: estado, capas con «MTN»/«edición»/año."""
    RAW.mkdir(parents=True, exist_ok=True)
    salida: dict[str, Any] = {"fecha_consulta": datetime.now(UTC).strftime("%Y-%m-%d")}
    for clave, base in SERVICIOS.items():
        url = f"{base}?SERVICE=WMS&REQUEST=GetCapabilities"
        fila: dict[str, Any] = {"url": base}
        try:
            r = pedir(url)
        except requests.RequestException as e:
            fila["estado"] = f"error de red: {type(e).__name__}"
            salida[clave] = fila
            print(clave, fila["estado"])
            continue
        fila["status"] = r.status_code
        fila["content_type"] = r.headers.get("content-type")
        r.encoding = "utf-8"
        texto = r.text
        if r.status_code == 200 and "<Layer" in texto:
            (RAW / f"cap_{clave}.xml").write_text(texto, encoding="utf-8")
            fila["bytes"] = len(r.content)
            fila["sha256"] = hashlib.sha256(r.content).hexdigest()
            capas = re.findall(
                r"<Layer[^>]*>\s*(?:<Name>([^<]*)</Name>\s*)?<Title>([^<]*)</Title>", texto
            )
            fila["capas"] = [{"name": n, "title": t} for n, t in capas]
            fila["dimension_time"] = "<Dimension" in texto
            m = re.search(r"<AccessConstraints>\s*([^<]*?)\s*</AccessConstraints>", texto)
            fila["access_constraints"] = m.group(1) if m else None
        else:
            fila["estado"] = "sin capacidades WMS"
        salida[clave] = fila
        print(
            clave,
            {k: v for k, v in fila.items() if k != "capas"},
            len(fila.get("capas", [])),
            "capas",
        )
    (RAW / "servicios.json").write_text(
        json.dumps(salida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def filas_ficha(texto: str) -> list[dict[str, Any]]:
    """Filas de la tabla de resultados de la ficha: nombre, formato, año, escala, MB y `sec`."""
    filas = []
    for tr in re.findall(r"<tr class=\"fontSize08em row100\">(.*?)</tr>", texto, re.S):
        celdas = [
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"col-m-8[^>]*>(.*?)</div>", tr, re.S)
        ]
        sec = re.search(r"detalleArchivo\?sec=(\d+)", tr)
        filas.append(
            {
                "nombre": celdas[0] if celdas else "",
                "formato": celdas[1] if len(celdas) > 1 else "",
                "anio": celdas[2] if len(celdas) > 2 else "",
                "escala": celdas[3] if len(celdas) > 3 else "",
                "mb": celdas[4] if len(celdas) > 4 else "",
                "sec": sec.group(1) if sec else "",
            }
        )
    return filas


def fichas() -> None:
    """Abre la ficha del Centro de Descargas de cada hoja y mira si hay captcha."""
    hj = json.loads((RAW / "hojas.json").read_text(encoding="utf-8"))
    enlaces: dict[str, str] = {}
    for d in hj["municipios"].values():
        for producto in CAPAS_HOJAS:
            for h in d[producto]:
                enlaces[f"{producto}:{h['numero']}"] = h["enlace"]
    salida: dict[str, Any] = {"fecha_consulta": datetime.now(UTC).strftime("%Y-%m-%d")}
    for clave, enlace in sorted(enlaces.items()):
        if not enlace:
            salida[clave] = {"enlace": "", "estado": "sin enlace"}
            continue
        try:
            r = requests.get(enlace, timeout=60, headers=UA, allow_redirects=True)
        except requests.RequestException as e:
            salida[clave] = {"enlace": enlace, "estado": f"error de red: {type(e).__name__}"}
            print(clave, salida[clave])
            continue
        texto = r.text
        nombre = clave.replace(":", "_")
        (RAW / f"cdd_{nombre}.html").write_bytes(r.content)
        fila: dict[str, Any] = {
            "enlace": enlace,
            "url_final": r.url,
            "status": r.status_code,
            "content_type": r.headers.get("content-type"),
            "bytes": len(r.content),
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "recaptcha_v3": "recaptcha/api.js?render=" in texto,
            "captcha": bool(re.search("captcha", texto, re.I)),
            "pre_autorizacion": "preAutorizarDescarga" in texto,
        }
        fila["archivos"] = filas_ficha(texto)
        salida[clave] = fila
        print(
            clave,
            fila["status"],
            "captcha" if fila["recaptcha_v3"] else "sin captcha",
            [(a["anio"], a["escala"], a["mb"], a["sec"]) for a in fila["archivos"]],
        )
    (RAW / "fichas.json").write_text(
        json.dumps(salida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def texto_plano(html: str) -> str:
    html = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def detalles() -> None:
    """Ficha de detalle de cada archivo: producto, fichero, licencia y atribución literal."""
    import html as hmod

    fi = json.loads((RAW / "fichas.json").read_text(encoding="utf-8"))
    secs: dict[str, str] = {}
    for clave, f in fi.items():
        if not isinstance(f, dict):
            continue
        for a in f.get("archivos", []):
            secs.setdefault(a["sec"], clave)
    salida: dict[str, Any] = {"fecha_consulta": datetime.now(UTC).strftime("%Y-%m-%d")}
    for sec, clave in sorted(secs.items(), key=lambda kv: int(kv[0])):
        url = f"https://centrodedescargas.cnig.es/CentroDescargas/detalleArchivo?sec={sec}"
        try:
            r = pedir(url)
        except requests.RequestException as e:
            salida[sec] = {"url": url, "estado": f"error de red: {type(e).__name__}"}
            print(sec, salida[sec]["estado"])
            continue
        r.encoding = "utf-8"
        html = r.text
        (RAW / f"det_{sec}.html").write_bytes(r.content)
        plano = texto_plano(html)

        def campo(etq: str, plano: str = plano) -> str | None:
            m = re.search(
                rf"{etq}:\s*(.*?)\s*(?:Producto:|Fichero:|Fecha:|Tama|Formato:|Sistema|Unidad"
                r"|M.s informaci|Tienda|Licencia|$)",
                plano,
            )
            return m.group(1).strip() if m else None

        tipos = re.findall(r"Tipo 3:.*?<ul>(.*?)</ul>", html.replace("\\/", "/"), re.S)
        obra = (
            [
                re.sub(r"<[^>]+>", "", hmod.unescape(x)).strip()
                for x in re.findall(r"<li>(.*?)</li>", tipos[0], re.S)
            ]
            if tipos
            else []
        )
        obra = [re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), o) for o in obra]
        fila: dict[str, Any] = {
            "ficha": clave,
            "url": url,
            "status": r.status_code,
            "bytes": len(r.content),
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "producto": campo("Producto"),
            "fichero": campo("Fichero"),
            "fecha": campo("Fecha"),
            "tamano_mb": campo("Tamaño").replace(" (Mb)", "") if campo("Tamaño") else None,
            "formato": campo("Formato"),
            "licencia_compatible_cc_by_4_0": "compatible con CC-BY 4.0" in plano,
            "orden_fom_2807_2015": "Orden FOM/2807/2015" in plano,
            "atribucion_obra_derivada": obra,
            "serie_licencia": (re.findall(r"data-level=\"([^\"]+)\"", html) or [None])[0],
        }
        salida[sec] = fila
        print(
            sec,
            clave,
            fila["fichero"],
            fila["fecha"],
            fila["tamano_mb"],
            fila["atribucion_obra_derivada"],
        )
    (RAW / "detalles.json").write_text(
        json.dumps(salida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def sondeo_ediciones(hj: dict[str, Any]) -> dict[str, Any]:
    """¿Sirve el WMS otras ediciones? Pide la misma ventana con TIME/EDITION/YEAR y compara."""
    h = next(h for h in hj["municipios"]["28043"]["MTN50"] if h["numero"] == "0606")
    x, y = h["ejemplo_25830"]
    bbox = (x - 500.0, y - 500.0, x + 500.0, y + 500.0)
    base = url_getmap("MTN50", bbox, 500, 500)
    ref = pedir(base).content
    res: dict[str, Any] = {
        "ventana_25830": [x, y],
        "referencia_sha256": hashlib.sha256(ref).hexdigest(),
    }
    for extra in (
        "TIME=1934",
        "TIME=1948",
        "TIME=1975",
        "TIME=1968",
        "EDITION=1948",
        "YEAR=1948",
        "ANIO=1948",
    ):
        r = pedir(f"{base}&{extra}")
        res[extra] = {
            "status": r.status_code,
            "content_type": r.headers.get("content-type"),
            "igual_que_la_referencia": r.content == ref,
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "extracto": r.text[:200]
            if r.headers.get("content-type", "").startswith("text")
            else None,
        }
    for capa in ("MTN50_1948", "MTN50-1948", "1948", "MTN50_1934"):
        r = pedir(url_getmap(capa, bbox, 500, 500))
        res[f"LAYERS={capa}"] = {
            "status": r.status_code,
            "content_type": r.headers.get("content-type"),
            "extracto": r.text[:200] if not r.content[:4] == b"\x89PNG" else "PNG",
        }
    return res


def imagenes() -> None:
    """GetMap de 1 km (500 px) y de 300 m (1200 px) por hoja y producto."""
    hj = json.loads((RAW / "hojas.json").read_text(encoding="utf-8"))
    salida: dict[str, Any] = {}
    hechas: set[str] = set()
    for ine, datos in hj["municipios"].items():
        for producto in CAPAS_HOJAS:
            for hoja in datos[producto]:
                clave = f"{producto}:{hoja['numero']}"
                if clave in hechas:
                    continue
                hechas.add(clave)
                x, y = hoja["ejemplo_25830"]
                url = url_getmap(producto, (x - 500.0, y - 500.0, x + 500.0, y + 500.0), 500, 500)
                r = pedir(url)
                png = r.content
                fila: dict[str, Any] = {
                    "municipio_ejemplo": ine,
                    "ejemplo_25830": [x, y],
                    "url": url,
                    "status": r.status_code,
                    "content_type": r.headers.get("content-type"),
                    "bytes": len(png),
                }
                if r.status_code == 200 and png[:4] == b"\x89PNG":
                    gris = decodificar_png_gris(png)
                    fino = pedir(
                        url_getmap(
                            producto, (x - 150.0, y - 150.0, x + 150.0, y + 150.0), 1200, 1200
                        )
                    )
                    curva = curva_gradiente(decodificar_png_gris(fino.content))
                    ancho, alto = dimensiones_png(png)
                    fila.update(
                        sha256=hashlib.sha256(png).hexdigest(),
                        ancho_px=ancho,
                        alto_px=alto,
                        desviacion_tipica_gris=round(float(gris.std()), 2),
                        fraccion_no_blanca=round(float((gris < 240).mean()), 4),
                        curva_gradiente_normalizada_0_25mpx={
                            k: round(v / (k * curva[1]), 3) for k, v in curva.items()
                        },
                    )
                    (RAW / f"recorte_{producto}_{hoja['numero']}.png").write_bytes(png)
                salida[clave] = fila
                print(clave, {k: v for k, v in fila.items() if k != "url"})
    salida["_sondeo_ediciones"] = sondeo_ediciones(hj)
    (RAW / "imagenes.json").write_text(
        json.dumps(salida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def fixtures() -> None:
    """Fixtures pequeñas: GFI y capacidades completos; una ficha, un detalle y un recorte por
    producto como muestra (los 19 recortes y las 66 fichas pesarían ~15 MB; sus huellas están
    en los JSON agregados)."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    muestra = (
        "recorte_MTN50_0606.png",
        "recorte_MTN25_0606-1.png",
        "cdd_MTN50_0606.html",
        "cdd_MTN25_0606-1.html",
        "det_10285.html",
        "det_15587.html",
    )
    for patron in ("gfi_*.html", "cap_*.xml"):
        for f in sorted(RAW.glob(patron)):
            (FIXTURES / f.name).write_bytes(f.read_bytes())
    for nombre in muestra:
        (FIXTURES / nombre).write_bytes((RAW / nombre).read_bytes())
    leyenda = RAW / "leyenda_MTN50.bin"
    if leyenda.exists():
        (FIXTURES / "getlegendgraphic_MTN50.png").write_bytes(leyenda.read_bytes())
    for nombre in ("hojas.json", "servicios.json", "fichas.json", "detalles.json", "imagenes.json"):
        if (RAW / nombre).exists():
            (FIXTURES / nombre).write_bytes((RAW / nombre).read_bytes())
    procedencia = {
        "fuente": (
            f"IGN — WMS {WMS} (capas Enlace, EnlaceMTN25, MTN50, MTN25), GetCapabilities de "
            "otros servicios del IGN y fichas del Centro de Descargas del CNIG"
        ),
        "licencia": "CC BY 4.0 (AccessConstraints del GetCapabilities: «CC BY 4.0 ign.es»)",
        "fecha_descarga": datetime.now(UTC).strftime("%Y-%m-%d"),
        "generado_por": "scripts/verificar_mtn_ediciones.py (historia #493)",
        "nota": "Recortes pequeños del render del WMS (primera edición); no son los originales.",
    }
    (FIXTURES / "procedencia.json").write_text(
        json.dumps(procedencia, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    {
        "hojas": hojas,
        "servicios": servicios,
        "fichas": fichas,
        "detalles": detalles,
        "imagenes": imagenes,
        "fixtures": fixtures,
    }[sys.argv[1]]()
