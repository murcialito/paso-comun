"""Historia #530: página «Las vías de la comarca» (ADR 0106).

Sin red. Desde #1132 (ADR 0182) la página es una redirección a `/vias/` («Las vías»), que genera
`publicar-pagina-vias`. Lo que estos tests comprobaban del contenido se comprueba ahora donde
queda cada dato: el nombre, los municipios y los km en `/vias/<ine>/`; el estado jurídico y la
anchura en `site/datos/vias.json` (la ficha de la vía); el antecedente de 1913 y los «no
localizado» en `site/datos/relatos.json`. Compara todo con los ficheros curados.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType

import pytest

from parcel_intel.domain import trail_listing_page as page
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.trail_listing_page import compute_text_hash
from tests.site import divulgacion as dv
from tests.site import paginas as pg
from tests.site import vias as vs

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DIVULGACION = SITE / "conoce"
REDIRECCION = DIVULGACION / "vias-de-la-comarca.html"
VIAS_HTML = SITE / "vias"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
MARCAS_PAGINAS = RAIZ / "curated" / "paginas" / "validaciones.json"
VIAS = SITE / "datos" / "vias.json"
RELATOS = SITE / "datos" / "relatos.json"
SLUG = "vias-de-la-comarca"
MUNICIPIOS = {
    "28013": "Aranjuez",
    "28019": "Belmonte de Tajo",
    "28040": "Ciempozuelos",
    "28043": "Colmenar de Oreja",
    "28052": "Chinchón",
    "28091": "Morata de Tajuña",
    "28147": "Titulcia",
    "28157": "Valdelaguna",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
}
GALIANA = ("vp-2801301", "vp-2805201-1", "vp-2805201-2")
MESA = "vp-2804303"
URL_BOPM = "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/media/group/1109449.do"


def _vias() -> dict[str, dict[str, object]]:
    return {v["id"]: v for v in json.loads(VIAS.read_text(encoding="utf-8"))["vias"]}


def _relatos() -> dict[str, dict[str, object]]:
    vias: dict[str, dict[str, object]] = json.loads(RELATOS.read_text(encoding="utf-8"))["vias"]
    return vias


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _texto(ruta: Path) -> str:
    return _plano(
        " ".join(e.split("|", 1)[1] for e in dv.leer_pagina(ruta).eventos if e.startswith("T|"))
    )


def _paginas() -> list[Path]:
    return pg.paginas_generadas(SITE)


def _texto_vias() -> str:
    return " ".join(_texto(p) for p in _paginas())


def _veredas() -> list[str]:
    return [
        i
        for i, v in _vias().items()
        if v["tipo"] == "Vereda"
        and v["municipios"]
        and float(v["parte_en_ambito"]) >= 0.5  # type: ignore[arg-type]
        and i != MESA
    ]


def _fragmentos(via_id: str) -> str:
    relato = _relatos()[via_id]
    return _plano(" ".join(f["texto"] for f in relato["fragmentos"]))  # type: ignore[attr-defined]


def _comprobar(via_id: str) -> None:
    """La vía sale en la página de cada uno de sus municipios con su tipo, sus municipios y sus
    km, y su ficha (vias.json) lleva los textos aprobados de estado y de anchura de #399."""
    v = _vias()[via_id]
    municipios = list(v["municipios"])  # type: ignore[call-overload]
    nombres = [MUNICIPIOS[m] for m in municipios]
    juntos = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
    km = f"{float(v['longitud_idem_m']) / 1000:.1f}".replace(".", ",")  # type: ignore[arg-type]
    for ine in municipios:
        texto = _texto(VIAS_HTML / ine / "index.html")
        assert str(v["nombre"]) in texto, (via_id, ine)
        assert f"{v['tipo']} · {juntos} · {km} km" in texto, (via_id, ine)
    estado = v["estado_juridico"][0]  # type: ignore[index]
    assert estado["texto"] and estado["via"], via_id
    assert str(v["anchura_legal"]["texto"]).startswith("Anchura legal: "), via_id  # type: ignore[index]


def test_ca1_cada_via_con_descripcion_municipios_y_estado_aprobado() -> None:
    """CA1. Dado un visitante cuando lee la página entonces encuentra, por cada vía tratada
    (Senda Galiana, veredas del piloto y la Vereda de la Mesa), su descripción, los municipios
    que cruza y su estado jurídico conocido con los textos aprobados de #399, que no se
    reescriben."""
    pagina = dv.leer_pagina(VIAS_HTML / "index.html")
    assert pagina.estado == "contenido" and pagina.slug == "vias"
    veredas = _veredas()
    assert len(veredas) >= 15
    for via_id in (*GALIANA, MESA, *veredas):
        _comprobar(via_id)
    indice = _texto(VIAS_HTML / "index.html")
    assert "Vereda de la Mesa" in indice and "Senda Galiana" in indice
    # El estado y la anchura no se reescriben en «Las vías»: están en la ficha de cada vía.
    assert "Estado jurídico:" not in _texto_vias() and "Anchura legal:" not in _texto_vias()
    assert "El estado jurídico y la anchura de cada vía están en su ficha del mapa" in indice


def test_ca2_antecedente_con_cita_completa_y_los_no_leidos_fuera() -> None:
    """CA2. Dado un antecedente documental (BOPM de 1913, deslindes de 1862 y 1904) cuando
    aparece entonces lleva su cita completa (boletín, fecha, URL canónica, fecha de descarga) y
    consta que se leyó el documento primario; el que no se pueda leer queda fuera de la página y
    se explica en la PR."""
    mesa = _relatos()[MESA]
    fuentes = [f for frag in mesa["fragmentos"] for f in frag["fuentes"]]  # type: ignore[attr-defined]
    bopm = [f for f in fuentes if f.get("identificador") == "BOPM-19130531-p3"]
    assert bopm, "falta la cita del BOPM de 1913 en el relato de la Mesa"
    assert all(f["url"] == URL_BOPM for f in bopm)
    assert all(
        f["fecha_documento"] == "1913-05-31" and f["consultado"] == "2026-11-29" for f in bopm
    )
    assert all(f["nombre"].startswith("BOPM de 31-05-1913, p. 3") for f in bopm)
    curado = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28043" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )
    disposicion = next(d for d in curado["disposiciones"] if d["id"] == "BOPM-19130531-p3")
    assert disposicion["url"] == URL_BOPM and disposicion["fecha_descarga"] == "2026-11-29"
    # La lectura del documento primario consta en REGISTRY.md (#366), con el antecedente.
    registro = (RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text("utf-8")
    assert "BOPM de 31-05-1913, p. 3 (leída sobre su OCR y comprobada en la imagen" in registro
    # Los deslindes de 1862 y 1904 no se han leído: no se publican como hecho.
    texto = _texto_vias() + " " + _fragmentos(MESA)
    assert "1862" not in texto and "1904" not in texto
    assert "No es un deslinde aprobado." in _fragmentos(MESA)  # el matiz, en el relato


def test_ca3_los_datos_coinciden_con_vias_json_y_los_curados() -> None:
    """CA3. Dado un dato de la página (nombre de vía, municipios, anchura, estado) cuando se
    compara entonces coincide con `site/datos/vias.json` y con los ficheros curados; un test lo
    comprueba y falla si divergen."""
    # «Las vías» es exactamente lo que genera el comando desde vias.json (test de sincronía).
    assert vs.problemas_sincronia(SITE / "datos", VIAS_HTML) == []
    vias = _vias()
    # La fecha de la Vereda de la Mesa del relato es la del dato curado.
    curado = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28043" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )
    acto = curado["vias"][0]["actos"][0]
    assert curado["vias"][0]["nombre"] == "Vereda de la Mesa"
    assert acto["tipo"] == "antecedente_acuerdo_municipal" and acto["fecha"] == "1913-02-04"
    assert "4 de febrero de 1913" in _fragmentos(MESA)
    # La anchura de cada orden citada está en la ficha de la vía (texto aprobado de #399).
    for via_id in _veredas():
        v = vias[via_id]
        texto = str(v["anchura_legal"]["texto"])  # type: ignore[index]
        for a in v["anchura_legal"]["anchuras"]:  # type: ignore[index]
            if a.get("metros") is not None:
                metros = f"{float(a['metros']):.2f}".replace(".", ",")
                assert f"{metros} m" in texto, via_id
    # El inventario citado es el de las disposiciones curadas de Aranjuez, con su fecha de
    # extracción en las fuentes del relato.
    aranjuez = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28013" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )["disposiciones"][0]
    assert aranjuez["fecha_extraccion"] == "2026-12-05"
    actos = [a for v in vias.values() for e in v["estado_juridico"] for a in e["actos"]]  # type: ignore[attr-defined]
    assert aranjuez["url"] in {a["url"] for a in actos}
    galiana = _relatos()["vp-2801301"]
    inventario = [
        f
        for frag in [*galiana["fragmentos"], *galiana["no_localizado"]]  # type: ignore[misc]
        for f in frag["fuentes"]
        if f["url"] == aranjuez["url"]
    ]
    assert inventario and all(f["consultado"] == "2026-12-05" for f in inventario)


def test_ca4_sin_propietarios_ni_acusaciones_y_con_no_localizado() -> None:
    """CA4. Dado el texto cuando se revisa entonces no nombra propietarios ni fincas, no acusa a
    nadie de pérdida alguna y habla de indicios y de «no localizado», nunca de ausencia
    afirmada."""
    for ruta in _paginas():
        pagina = dv.leer_pagina(ruta)
        texto = _texto(ruta)
        assert not banned_words_in(texto), ruta
        assert not banned_words_in(pagina.titulo + " " + pagina.descripcion), ruta
        minusculas = texto.lower()
        for vetada in (
            "propietari",
            "finca",
            "parcela",
            "referencia catastral",
            "titular",
            "ilegal",
            "usurp",
            "invad",
            "apropia",
            "ocupa",
        ):
            assert vetada not in minusculas, (ruta, vetada)
        assert "señala pistas por comprobar, nunca dictámenes" in minusculas, ruta
        assert "no afirma pérdidas ni responsabilidades" in minusculas, ruta
    # «No localizado» describe lo buscado: va en el relato, con las fuentes consultadas.
    assert _relatos()[MESA]["no_localizado"]
    assert "qué no se ha localizado" in _texto(VIAS_HTML / "index.html")


def test_ca5_enlaces_al_visor_por_municipio_y_tramo() -> None:
    """CA5. Dadas las vías con enlace al visor cuando se pulsa entonces abre el visor centrado en
    esa vía con los parámetros de URL que ya admite (`?via=` si existe; si no, se enlaza al
    municipio, sin tocar el visor)."""
    enlace_js = (SITE / "enlace.js").read_text(encoding="utf-8")
    assert 'parametros.get("municipio")' in enlace_js and 'parametros.get("tramo")' in enlace_js
    # Cuando se escribió no había `?via=`: la página enlaza por municipio y trozo. Desde #865
    # el visor lee `via` solo con `modo=ruta`; un `?via=` suelto se sigue ignorando, así que los
    # enlaces por municipio y trozo son los correctos.
    assert enlace_js.count('get("via")') == 1
    # #1126 (ADR 0181): `leerEnlace` lee `via` siempre y `normalizarEnlace` solo la conserva en
    # Recorre (antes Ruta); un `?via=` suelto se sigue ignorando.
    assert "via !== null && VIA.test(via)" in enlace_js
    assert 'nuevo === MODO_RECORRE && typeof via === "string"' in enlace_js
    vias = _vias()
    # Desde #1132, en la página de cada municipio de la vía, con el trozo de ese municipio (la
    # página antigua enlazaba siempre al primer municipio).
    for via_id in (*GALIANA, MESA, *_veredas()):
        v = vias[via_id]
        for ine in v["municipios"]:  # type: ignore[attr-defined]
            html = (VIAS_HTML / ine / "index.html").read_text("utf-8")
            visor = [h for h in vs.hrefs(html) if h.startswith("../../?municipio=")]
            assert f"../../?municipio={ine}&tramo={v['codigo_via']}" in visor, (via_id, ine)
    for ruta in _paginas():
        assert dv.problemas_recursos_pagina(ruta, ruta.name, SITE) == []
    assert dv.problemas_recursos(DIVULGACION, SITE) == []


def test_ca6_sin_imagenes_y_con_los_requisitos_de_la_seccion() -> None:
    """CA6. Dadas imágenes, si las hay, cuando se publican entonces tienen licencia
    redistribuible (IGN CC BY 4.0, con atribución) y fichero de procedencia (CA7 de #525)."""
    for ruta in _paginas():
        assert not [e for e in dv.leer_pagina(ruta).eventos if e.startswith("I|")], ruta
    assert dv.problemas_imagenes(DIVULGACION) == []


def test_ca7_marca_del_fundador_y_huella() -> None:
    """CA7. Dada la página cuando se publica entonces lleva la marca de validación del fundador
    con huella que coincide (CA4 de #525)."""
    # La redirección no es una página de contenido: no lleva marca (la huérfana se retiró).
    assert SLUG not in dv.leer_marcas(MARCAS)
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []
    assert dv.problemas_redirecciones(SITE / "divulgacion", SITE) == []
    # «Las vías»: marca de sus textos fijos (ADR 0182 §4).
    marcas = dv.leer_marcas(MARCAS_PAGINAS, pg.FORMATO_MARCAS)
    assert marcas["vias"]["sha256"] == compute_text_hash()
    assert pg.problemas_validacion(SITE, MARCAS_PAGINAS) == []


def test_ca7_cambiar_el_texto_invalida_la_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA7 (negativo). Con una marca sintética, la página pasa la barrera de #525 y, con el
    texto cambiado, la huella deja de coincidir."""
    assert not any(p.startswith("vias:") for p in pg.problemas_validacion(SITE, MARCAS_PAGINAS))
    textos = dict(page.TEXTS)
    textos["lista.aviso"] = textos["lista.aviso"] + " Texto añadido."
    monkeypatch.setattr(page, "TEXTS", MappingProxyType(textos))
    problemas = pg.problemas_validacion(SITE, MARCAS_PAGINAS)
    assert any(p.startswith("vias: sha256: la huella no coincide") for p in problemas)
    assert compute_text_hash() in " ".join(problemas)
