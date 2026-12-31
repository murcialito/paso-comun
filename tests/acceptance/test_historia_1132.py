"""Historia #1132: «Las vías» por municipio (ADR 0182).

Sin red. Los casos con datos usan las fixtures fijas de `tests/fixtures/trail_listing/`; solo el
test de sincronía (y los que miran el sitio publicado) leen `site/datos/` y `site/vias/`.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.application import publish_trail_listing
from parcel_intel.cli.main import PUBLISHING_COMMANDS, _build_parser
from parcel_intel.domain import trail_listing_page as page
from parcel_intel.domain.trail_listing import FEATURED_TRAIL_IDS
from tests.site import descubribilidad as ds
from tests.site import divulgacion as dv
from tests.site import paginas as pg
from tests.site import vias

pytestmark = pytest.mark.acceptance

RAIZ = vias.RAIZ
SITE = vias.SITE
DATOS = SITE / "datos"
SALIDA = SITE / "vias"
FIXTURES = vias.FIXTURES
CURATED = RAIZ / "curated"
BLANCA = "vp-2805203-1"


def _run(datos: Path, salida: Path) -> int:
    args = _build_parser().parse_args(
        ["publicar-pagina-vias", "--datos", str(datos), "--salida", str(salida)]
    )
    code: int = args.func(args)
    return code


def _datos(tmp_path: Path) -> Path:
    destino = tmp_path / "datos"
    shutil.copytree(FIXTURES, destino)
    return destino


def _editar(ruta: Path, cambio: object) -> None:
    contenido = json.loads(ruta.read_text(encoding="utf-8"))
    cambio(contenido)  # type: ignore[operator]
    ruta.write_text(json.dumps(contenido, ensure_ascii=False), encoding="utf-8")


def _fixture_pages(tmp_path: Path) -> dict[str, str]:
    salida = tmp_path / "salida"
    assert _run(FIXTURES, salida) == 0
    return {k: v.decode("utf-8") for k, v in vias.ficheros(salida).items()}


def _texto(html: str) -> str:
    sin_etiquetas = re.sub(r"<[^>]+>", " ", html)
    return " ".join(sin_etiquetas.replace("&amp;", "&").split())


def _vias_json() -> dict[str, dict[str, object]]:
    return {v["id"]: v for v in json.loads((DATOS / "vias.json").read_text("utf-8"))["vias"]}


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_paginas_generadas_y_test_de_sincronia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Existen `/vias/` («Las vías») y una página por municipio `/vias/<ine>/`, generadas por
    el comando `publicar-pagina-vias` desde `vias.json`, `indice.json` y `relatos.json`. Al
    republicar datos se regeneran con ese comando sin editar HTML a mano; un test de sincronía
    falla si `site/vias/` no es exactamente lo que generaría el comando con los datos de
    `site/datos/` (mismos ficheros, mismos bytes) y su mensaje nombra el comando."""
    assert "publicar-pagina-vias" in PUBLISHING_COMMANDS
    # Sincronía con lo publicado.
    assert vias.problemas_sincronia(DATOS, SALIDA) == []
    municipios = {
        m["ine"] for m in json.loads((DATOS / "indice.json").read_text("utf-8"))["municipios"]
    }
    publicadas = set(vias.ficheros(SALIDA))
    assert "index.html" in publicadas
    assert {p.split("/")[0] for p in publicadas - {"index.html"}} <= municipios

    # Con las fixtures: el comando escribe índice y una página por municipio con vías.
    salida = tmp_path / "salida"
    assert _run(FIXTURES, salida) == 0
    assert capsys.readouterr().out.strip() == "publicadas: 4 páginas (municipios: 3, vías: 5)"
    assert set(vias.ficheros(salida)) == {
        "index.html",
        "28001/index.html",
        "28002/index.html",
        "28003/index.html",
    }
    primera = vias.ficheros(salida)
    assert _run(FIXTURES, salida) == 0
    assert vias.ficheros(salida) == primera  # determinista
    assert all(v.endswith(b"</html>\n") for v in primera.values())

    # Un byte cambiado, un fichero de más o uno de menos: el test de sincronía falla y dice
    # qué comando ejecutar.
    for estropear in (
        lambda d: (d / "28001" / "index.html").write_bytes(
            (d / "28001" / "index.html").read_bytes().replace(b"Valdeprueba", b"Valdeprueva", 1)
        ),
        lambda d: (d / "sobra.html").write_text("x", encoding="utf-8"),
        lambda d: shutil.rmtree(d / "28003"),
    ):
        copia = tmp_path / f"copia-{len(list(tmp_path.iterdir()))}"
        shutil.copytree(salida, copia)
        estropear(copia)
        problemas = vias.problemas_sincronia(FIXTURES, copia)
        assert len(problemas) == 1 and "publicar-pagina-vias" in problemas[0], problemas


# --- CA2 -------------------------------------------------------------------------------------


def test_ca2_elegir_municipio_con_enlaces(tmp_path: Path) -> None:
    """CA2. Elegir municipio: `/vias/` lista los municipios que tienen al menos una vía, por
    nombre, cada uno con su número de vías, y enlaza a `/vias/<ine>/`. La URL identifica el
    municipio. Cada página de municipio dice cuántas vías tiene y las lista por orden alfabético.
    Todo son enlaces: funciona con teclado y sin JavaScript. No hay buscador por nombre entre
    municipios (decisión de diseño, ver ADR)."""
    paginas = _fixture_pages(tmp_path)
    indice = paginas["index.html"]
    lista = re.search(r'<h2 id="municipios">.*?</ul>', indice, re.DOTALL)
    assert lista is not None
    filas = re.findall(r'<li><a href="([^"]+)">([^<]+)</a> · ([^<]+)</li>', lista.group(0))
    # Por nombre sin tildes (Ábrego antes que Bustar); Zarza no tiene vías y no sale.
    assert filas == [
        ("28002/", "Ábrego", "2 vías"),
        ("28003/", "Bustar", "1 vía"),
        ("28001/", "Valdeprueba", "4 vías"),
    ]
    valde = paginas["28001/index.html"]
    assert "<h1>Las vías de Valdeprueba</h1>" in valde
    assert "Vías pecuarias que pasan por Valdeprueba: 4 vías." in valde
    nombres = re.findall(r'<li><a href="\.\./\.\./\?[^"]+">([^<]+)</a>', valde)
    assert nombres == [
        "Álamo, Colada del",
        "Colada «del &lt;Puente&gt; &amp; &quot;Molino&quot; d&#x27;Arriba»",
        "Cordel de Titulcia o de la Senda Galiana",
        "Vereda de la Mesa",
    ]
    assert '<link rel="canonical" href="https://pasocomun.org/vias/28001/">' in valde
    for html in paginas.values():
        for vetado in ("<script", "<form", "<input", "<button", "<select"):
            assert vetado not in html, vetado
    # En el sitio publicado, cada municipio con vías tiene su página y su recuento.
    publicado = (SALIDA / "index.html").read_text("utf-8")
    cuenta: dict[str, int] = {}
    for via in _vias_json().values():
        for ine in via["municipios"]:  # type: ignore[attr-defined]
            cuenta[ine] = cuenta.get(ine, 0) + 1
    for ine, n in cuenta.items():
        assert f'<a href="{ine}/">' in publicado and (SALIDA / ine / "index.html").is_file()
        assert "Vías pecuarias que pasan por" in (SALIDA / ine / "index.html").read_text("utf-8")
        assert f"</a> · {n} vías</li>" in publicado or f"</a> · {n} vía</li>" in publicado


# --- CA3 -------------------------------------------------------------------------------------


def test_ca3_cada_via_con_tipo_municipios_km_y_enlace(tmp_path: Path) -> None:
    """CA3. Cada vía muestra nombre, tipo, municipios (nombres de `indice.json`) y km
    (`longitud_idem_m`, una cifra decimal con coma), y enlaza al mapa con su ficha abierta
    (`../../?municipio=<ine de la página>&tramo=<id del trozo no astilla de la vía en ese
    municipio>`). La lista marca las vías que tienen relato y no repite el estado jurídico ni la
    anchura."""
    paginas = _fixture_pages(tmp_path)
    valde = paginas["28001/index.html"]
    galiana = re.search(r"<li><a [^\n]*Senda Galiana</a>[^\n]*</li>", valde)
    assert galiana is not None
    assert 'href="../../?municipio=28001&amp;tramo=2801301"' in galiana.group(0)
    assert '<strong class="pc-estado">Tiene historia</strong>' in galiana.group(0)
    assert "Cordel · Ábrego y Valdeprueba · 14,1 km" in galiana.group(0)
    hostil = re.search(r"<li><a [^\n]*Molino[^\n]*</li>", valde)
    assert hostil is not None
    assert "Colada · Valdeprueba · 3,5 km" in hostil.group(0)
    assert "Tiene historia" not in hostil.group(0)
    for html in paginas.values():
        texto = _texto(html).lower()
        assert "estado jurídico:" not in texto and "anchura legal" not in texto
        assert "deslindada" not in texto
    # En lo publicado: cada vía de cada municipio, con su trozo no astilla de ese municipio.
    for via in _vias_json().values():
        for ine in via["municipios"]:  # type: ignore[attr-defined]
            trozo = next(
                t
                for t in via["trozos"]  # type: ignore[attr-defined]
                if t["municipio"] == ine and not t["astilla"]
            )
            html = (SALIDA / ine / "index.html").read_text("utf-8")
            enlace = f"../../?municipio={ine}&tramo={trozo['id']}"
            assert enlace in vias.hrefs(html), (via["id"], ine)
            km = f"{float(via['longitud_idem_m']) / 1000:.1f}".replace(".", ",")  # type: ignore[arg-type]
            assert f"· {km} km</span>" in html, via["id"]


# --- CA4 -------------------------------------------------------------------------------------


def test_ca4_destacadas_y_sin_perder_datos(tmp_path: Path) -> None:
    """CA4. La Vereda de la Mesa y el Cordel de la Senda Galiana aparecen destacados arriba en
    `/vias/` como relatos, con una entradilla y el enlace a su ficha (municipio = el del trozo no
    astilla con mayor `parte_del_tramo`). En ninguna página queda el texto «entorno de Colmenar».
    No se pierde ningún dato de la página actual que no esté ya en la ficha o en los relatos (por
    ejemplo, el antecedente de 1913): la PR trae una tabla con cada dato de la página antigua y
    dónde queda."""
    assert FEATURED_TRAIL_IDS == ("vp-2804303", "vp-2801301")
    indice = _fixture_pages(tmp_path)["index.html"]
    destacadas = re.search(r'<h2 id="con-historia">.*?</ul>', indice, re.DOTALL)
    assert destacadas is not None
    bloque = destacadas.group(0)
    assert bloque.index("Vereda de la Mesa") < bloque.index("Senda Galiana")
    assert indice.index('id="con-historia"') < indice.index('id="municipios"')
    for trail_id in FEATURED_TRAIL_IDS:
        assert page.TEXTS[f"destacada.{trail_id}"] in _texto(bloque)
    # Galiana: el trozo no astilla de mayor parte está en Ábrego (28002), no en Valdeprueba.
    enlaces = vias.hrefs(bloque)
    assert enlaces == ["../?municipio=28001&tramo=2804303", "../?municipio=28002&tramo=2801301"]
    # Lo publicado: la Mesa en Colmenar de Oreja y la Galiana en Aranjuez.
    publicado = (SALIDA / "index.html").read_text("utf-8")
    assert "../?municipio=28043&tramo=2804303" in vias.hrefs(publicado)
    assert "../?municipio=28013&tramo=2801301" in vias.hrefs(publicado)
    for ruta in SITE.rglob("*.html"):
        if "vendor" not in ruta.parts:
            assert "entorno de Colmenar" not in ruta.read_text("utf-8"), ruta
    # Datos de la página antigua: el antecedente de 1913 sigue en el relato de la Mesa (con su
    # cita) y la historia de la red, enlazada desde «Las vías».
    relatos = json.loads((DATOS / "relatos.json").read_text("utf-8"))["vias"]
    fuentes = [f for frag in relatos["vp-2804303"]["fragmentos"] for f in frag["fuentes"]]
    bopm = [f for f in fuentes if f.get("identificador") == "BOPM-19130531-p3"]
    assert bopm and bopm[0]["fecha_documento"] == "1913-05-31"
    assert bopm[0]["consultado"] == "2026-11-29"
    assert bopm[0]["url"].startswith("https://bibliotecavirtualmadrid.comunidad.madrid/")
    assert '<a href="../?relato=red">La historia de la red</a>' in publicado
    registro = (RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text("utf-8")
    assert "site/vias/" in registro and "vias-de-la-comarca.html` es una redirección" in registro


# --- CA5 -------------------------------------------------------------------------------------


def test_ca5_sin_scripts_y_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Las páginas no llevan scripts y están completas sin JavaScript. El comando falla sin
    escribir nada (y deja `site/vias/` como estaba) si falta o no se puede leer un fichero, si
    una vía tiene un municipio que no está en `indice.json`, si una destacada no está en
    `vias.json` o no tiene relato, si una vía no tiene trozo no astilla en un municipio suyo o si
    la marca de los textos fijos no es la vigente. Nunca publica una lista parcial."""
    for html in _fixture_pages(tmp_path / "ok").values():
        assert "<script" not in html and "<noscript" not in html

    def municipio_desconocido(d: dict) -> None:  # type: ignore[type-arg]
        d["vias"][3]["municipios"].append("28999")

    def destacada_fuera(d: dict) -> None:  # type: ignore[type-arg]
        d["vias"] = [v for v in d["vias"] if v["id"] != "vp-2804303"]

    def sin_relato(d: dict) -> None:  # type: ignore[type-arg]
        del d["vias"]["vp-2801301"]

    def solo_astilla(d: dict) -> None:  # type: ignore[type-arg]
        d["vias"][2]["trozos"][1]["astilla"] = True

    casos: list[tuple[str, object]] = [
        ("vias.json", None),
        ("indice.json", None),
        ("relatos.json", None),
        ("vias.json", "no es json"),
        ("vias.json", municipio_desconocido),
        ("vias.json", destacada_fuera),
        ("relatos.json", sin_relato),
        ("vias.json", solo_astilla),
    ]
    for i, (fichero, cambio) in enumerate(casos):
        datos = tmp_path / f"datos-{i}"
        shutil.copytree(FIXTURES, datos)
        ruta = datos / fichero
        if cambio is None:
            ruta.unlink()
        elif isinstance(cambio, str):
            ruta.write_text(cambio, encoding="utf-8")
        else:
            _editar(ruta, cambio)
        salida = tmp_path / f"salida-{i}"
        (salida / "28001").mkdir(parents=True)
        (salida / "28001" / "index.html").write_text("antes", encoding="utf-8")
        antes = vias.ficheros(salida)
        capsys.readouterr()
        assert _run(datos, salida) == 1, (fichero, cambio)
        salida_err = capsys.readouterr()
        assert salida_err.out == ""
        assert salida_err.err.startswith("ERROR: pagina-vias: ")
        assert salida_err.err.rstrip().endswith("; no se ha publicado nada")
        assert "Valdeprueba" not in salida_err.err and "Mesa" not in salida_err.err
        assert vias.ficheros(salida) == antes, (fichero, cambio)
        assert sorted(p.name for p in salida.parent.iterdir() if p.name.startswith(".")) == []

    # Marca de los textos fijos que no es la vigente.
    monkeypatch.setattr(publish_trail_listing, "TRAIL_LISTING_TEXT_VALIDATION_HASH", "0" * 64)
    salida = tmp_path / "salida-marca"
    assert _run(FIXTURES, salida) == 1
    assert "textos fijos: la marca de validación no es la vigente" in capsys.readouterr().err
    assert not salida.exists()


# --- CA6 -------------------------------------------------------------------------------------


def test_ca6_redireccion_y_enlaces_a_vias(tmp_path: Path) -> None:
    """CA6. `divulgacion/vias-de-la-comarca.html` pasa a ser una página de redirección estática
    (`meta refresh` inmediato a `../vias/`, `canonical` a `https://pasocomun.org/vias/`, enlace
    visible y nada más), admitida por el comprobador de páginas como clase aparte que exige
    destino existente. La tarjeta de Conoce del visor, el índice de Divulgación, el «Siguiente»
    de «Cómo leer el mapa», `sitemap.xml` (con `/vias/` y sin la redirección), `llms.txt` y los
    enlaces internos apuntan a `/vias/`."""
    divulgacion = SITE / "divulgacion"  # #1131: en `divulgacion/` solo quedan redirecciones
    conoce = SITE / "conoce"
    assert dv.REDIRECCIONES["vias-de-la-comarca"] == "../vias/"
    assert "vias-de-la-comarca" not in dv.PAGINAS
    redireccion = (divulgacion / "vias-de-la-comarca.html").read_text("utf-8")
    assert '<meta http-equiv="refresh" content="0; url=../vias/">' in redireccion
    assert '<link rel="canonical" href="https://pasocomun.org/vias/">' in redireccion
    assert '<meta name="robots" content="noindex">' in redireccion
    assert vias.hrefs(redireccion) == ["../vias/"]
    assert dv.problemas_redirecciones(divulgacion, SITE) == []
    assert dv.problemas_recursos(conoce, SITE) == []

    # Negativos: destino que no existe y algo de más en la página.
    sitio = tmp_path / "site"
    shutil.copytree(SITE, sitio, ignore=shutil.ignore_patterns("datos", "vendor"))
    copia = sitio / "divulgacion" / "vias-de-la-comarca.html"
    copia.write_text(redireccion.replace("</main>", "<p>Texto de más</p>\n</main>"), "utf-8")
    assert dv.problemas_redirecciones(sitio / "divulgacion", sitio) == [
        "vias-de-la-comarca: la redirección no tiene la forma fija"
    ]
    shutil.rmtree(sitio / "vias")
    assert dv.problemas_redirecciones(sitio / "divulgacion", sitio) == [
        "vias-de-la-comarca: la redirección lleva a una ruta que no existe"
    ]

    visor = (SITE / "index.html").read_text("utf-8")
    assert '<a class="pc-conoce__enlace" href="vias/">Las vías</a>' in visor
    assert '<a href="../vias/">Conoce una vía</a>' in (conoce / "index.html").read_text("utf-8")
    leer = (conoce / "como-se-protegen.html").read_text("utf-8")
    assert 'rel="next" href="../vias/"' in leer
    indice_vias = (SALIDA / "index.html").read_text("utf-8")
    assert 'rel="prev" href="../conoce/como-se-protegen.html"' in indice_vias
    assert dv.problemas_navegacion(conoce) == []
    locs = ds.leer_sitemap(SITE / "sitemap.xml")
    assert "https://pasocomun.org/vias/" in locs
    assert not any("vias-de-la-comarca" in loc for loc in locs)
    assert ds.problemas_cobertura_sitemap(SITE) == []
    assert "](https://pasocomun.org/vias/)" in (SITE / "llms.txt").read_text("utf-8")
    for ruta in sorted(SITE.rglob("*")):
        if ruta.is_file() and ruta.suffix in {".html", ".js", ".txt", ".xml"}:
            if "vendor" in ruta.parts or ruta == divulgacion / "vias-de-la-comarca.html":
                continue
            assert "vias-de-la-comarca" not in ruta.read_text("utf-8"), ruta


# --- CA7 -------------------------------------------------------------------------------------


def test_ca7_lenguaje_escapado_y_marcas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA7. Textos sin vocabulario vetado, sin personas ni referencias catastrales, también en
    los nombres de vía generados; los nombres y demás datos entran escapados (`html.escape`);
    marcas renovadas (la de los textos fijos de `/vias/`, la del índice de Divulgación y la de los
    metadatos), y la marca huérfana de `vias-de-la-comarca` se retira."""
    assert pg.problemas_lenguaje(SITE) == []
    paginas = _fixture_pages(tmp_path)
    valde = paginas["28001/index.html"]
    assert "&lt;Puente&gt; &amp; &quot;Molino&quot; d&#x27;Arriba" in valde
    assert "<Puente>" not in valde
    # Un nombre con palabra vetada o con forma de referencia catastral no se publica.
    for i, nombre in enumerate(("Vereda del Dueño", "Colada 9872023VK4797S0001WX")):
        datos = _datos(tmp_path / f"vetado-{i}")
        _editar(datos / "vias.json", lambda d, n=nombre: d["vias"][4].update(nombre=n))
        salida = tmp_path / f"salida-vetado-{i}"
        assert _run(datos, salida) == 1
        assert nombre not in capsys.readouterr().err
        assert not salida.exists()
    # Marcas.
    huella = page.compute_text_hash()
    assert huella == page.TRAIL_LISTING_TEXT_VALIDATION_HASH
    marcas = json.loads((CURATED / "paginas" / "validaciones.json").read_text("utf-8"))
    assert marcas["paginas"]["vias"]["sha256"] == huella
    assert pg.problemas_validacion(SITE, CURATED / "paginas" / "validaciones.json") == []
    divulgacion = json.loads((CURATED / "divulgacion" / "validaciones.json").read_text("utf-8"))
    assert "vias-de-la-comarca" not in divulgacion["paginas"]
    assert (
        dv.problemas_validacion(SITE / "conoce", CURATED / "divulgacion" / "validaciones.json")
        == []
    )
    assert ds.problemas_validacion(SITE, CURATED / "descubribilidad" / "validaciones.json") == []
    for texto in page.TEXTS.values():
        assert "Colmenar" not in texto
    assert "Comunidad de Madrid" not in page.TEXTS["lista.aviso"] + page.TEXTS["indice.entradilla"]
    # La huella cubre los textos fijos: cambiar uno la cambia; los datos no.
    otra = dict(page.TEXTS)
    otra["indice.h1"] = "Las vías pecuarias"
    assert "\n".join(f"{k}|{otra[k]}" for k in sorted(otra)) != page.text_fingerprint()


# --- CA8 -------------------------------------------------------------------------------------


def test_ca8_comprobaciones_comunes_y_via_de_dos_municipios(tmp_path: Path) -> None:
    """CA8. Las páginas generadas pasan las mismas comprobaciones que las demás páginas de texto
    (CSP fija del ADR 0106, sin `<script>` ni `style=` ni `on*=`, recursos relativos que existen,
    navegación común con «Conoce» marcada con `aria-current="true"`, cabecera y pie idénticos
    a los de las vecinas). Caso no trivial: una vía de dos municipios (p. ej. la Vereda de la
    Blanca. Tramo 1º, trozo `2805203,1` en Aranjuez y en Chinchón) sale en las dos páginas y en
    cada una enlaza con el municipio de esa página."""
    generadas = pg.paginas_generadas(SITE)
    assert len(generadas) >= 2
    vecina = (SITE / "conoce" / "como-se-protegen.html").read_text("utf-8")
    for ruta in generadas:
        nombre = ruta.relative_to(SITE).as_posix()
        assert dv.problemas_recursos_pagina(ruta, nombre, SITE) == [], nombre
        html = ruta.read_text("utf-8")
        assert f'<meta http-equiv="Content-Security-Policy" content="{dv.CSP}">' in html
        assert not re.search(r"\s(style|on\w+)=", html)
        if ruta.parent != SALIDA:
            html = html.replace('"../../', '"../')
        for etiqueta in ("header", "footer"):
            assert vias.bloque(html, etiqueta) == vias.bloque(vecina, etiqueta), (nombre, etiqueta)
        assert dv.leer_pagina(ruta).slug == "vias"
    assert pg.problemas_navegacion(SITE) == []
    assert ds.problemas_head(SITE) == []
    # La Vereda de la Blanca, en Aranjuez y en Chinchón.
    blanca = _vias_json()[BLANCA]
    assert blanca["municipios"] == ["28013", "28052"]
    for ine in ("28013", "28052"):
        html = (SALIDA / ine / "index.html").read_text("utf-8")
        assert f"../../?municipio={ine}&tramo=2805203,1" in vias.hrefs(html), ine
    # Y con las fixtures: Ábrego y Bustar, cada una con su municipio.
    paginas = _fixture_pages(tmp_path)
    for ine in ("28002", "28003"):
        assert f"../../?municipio={ine}&tramo=2805203,1" in vias.hrefs(paginas[f"{ine}/index.html"])


# --- CA9 -------------------------------------------------------------------------------------


def test_ca9_tests_antiguos_ajustados_sin_relajar() -> None:
    """CA9. Los tests antiguos que miran la página de la comarca (#85, #525, #530, #1108, #1109,
    #1112, #1120) se ajustan a la página nueva sin relajar lo que comprueban; lo que comprobaban
    del contenido pasa a comprobarse en `/vias/` o en la redirección."""
    acc = RAIZ / "tests" / "acceptance"
    # Cada test antiguo mira ahora `/vias/` (o la redirección) y nombra esta historia.
    for n in (85, 525, 530, 1108, 1109, 1112, 1120):
        texto = (acc / f"test_historia_{n}.py").read_text("utf-8")
        assert "#1132" in texto, n
        assert "vias/" in texto or "SECUENCIA_FUERA" in texto, n
    # El contenido de la página antigua se comprueba en «Las vías», la ficha y los relatos.
    antiguo = (acc / "test_historia_530.py").read_text("utf-8")
    for dato in ("BOPM-19130531-p3", "problemas_sincronia", "paginas_generadas", "codigo_via"):
        assert dato in antiguo, dato
    # Las comprobaciones comunes, en verde con la página nueva y la redirección.
    assert dv.problemas_navegacion(SITE / "conoce") == []
    assert dv.problemas_imagenes(SITE / "conoce") == []
    assert pg.problemas_recursos(SITE) == []
