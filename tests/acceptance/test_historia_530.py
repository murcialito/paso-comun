"""Historia #530: página «Las vías de la comarca» (ADR 0106).

Sin red. Compara la página con `site/datos/vias.json` y los ficheros curados.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.site import divulgacion as dv

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
DIVULGACION = RAIZ / "site" / "divulgacion"
PAGINA = DIVULGACION / "vias-de-la-comarca.html"
MARCAS = RAIZ / "curated" / "divulgacion" / "validaciones.json"
VIAS = RAIZ / "site" / "datos" / "vias.json"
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


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _texto() -> str:
    return _plano(
        " ".join(e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("T|"))
    )


def _veredas() -> list[str]:
    return [
        i
        for i, v in _vias().items()
        if v["tipo"] == "Vereda"
        and v["municipios"]
        and float(v["parte_en_ambito"]) >= 0.5  # type: ignore[arg-type]
        and i != MESA
    ]


def _anchura(v: dict[str, object]) -> str:
    texto = str(v["anchura_legal"]["texto"])  # type: ignore[index]
    return texto.split(" Es la anchura")[0].rstrip(".") + "."


def _comprobar(via_id: str, texto: str) -> None:
    v = _vias()[via_id]
    assert str(v["nombre"]) in texto, via_id
    municipios = " y ".join(MUNICIPIOS[m] for m in v["municipios"])  # type: ignore[attr-defined]
    km = f"{float(v['longitud_idem_m']) / 1000:.1f}".replace(".", ",")  # type: ignore[arg-type]
    assert f"{str(v['tipo']).lower()}; {municipios}; {km} km en la IDEM" in texto, via_id
    assert "Estado jurídico: " + str(v["estado_juridico"][0]["texto"]) + "." in texto, via_id  # type: ignore[index]
    assert _anchura(v) in texto, via_id


def test_ca1_cada_via_con_descripcion_municipios_y_estado_aprobado() -> None:
    """CA1. Dado un visitante cuando lee la página entonces encuentra, por cada vía tratada
    (Senda Galiana, veredas del piloto y la Vereda de la Mesa), su descripción, los municipios
    que cruza y su estado jurídico conocido con los textos aprobados de #399, que no se
    reescriben."""
    pagina = dv.leer_pagina(PAGINA)
    assert pagina.estado == "contenido" and pagina.slug == SLUG
    texto = _texto()
    veredas = _veredas()
    assert len(veredas) >= 15
    for via_id in (*GALIANA, MESA, *veredas):
        _comprobar(via_id, texto)
    assert "Vereda de la Mesa" in texto and "Senda Galiana" in texto


def test_ca2_antecedente_con_cita_completa_y_los_no_leidos_fuera() -> None:
    """CA2. Dado un antecedente documental (BOPM de 1913, deslindes de 1862 y 1904) cuando
    aparece entonces lleva su cita completa (boletín, fecha, URL canónica, fecha de descarga) y
    consta que se leyó el documento primario; el que no se pueda leer queda fuera de la página y
    se explica en la PR."""
    texto = _texto()
    assert "Boletín Oficial de la Provincia de Madrid, 31-05-1913, p. 3" in texto
    assert "Fecha de descarga: 29-11-2026" in texto
    assert "Se leyó el documento primario" in texto
    curado = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28043" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )
    disposicion = next(d for d in curado["disposiciones"] if d["id"] == "BOPM-19130531-p3")
    assert disposicion["url"] == URL_BOPM and disposicion["fecha_descarga"] == "2026-11-29"
    enlaces = {e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("A|")}
    assert URL_BOPM in enlaces
    # Los deslindes de 1862 y 1904 no se han leído: no se publican como hecho.
    assert "1862" not in texto and "1904" not in texto
    assert "no es un deslinde aprobado" not in texto  # el matiz va en positivo
    assert "no un deslinde aprobado" in texto


def test_ca3_los_datos_coinciden_con_vias_json_y_los_curados() -> None:
    """CA3. Dado un dato de la página (nombre de vía, municipios, anchura, estado) cuando se
    compara entonces coincide con `site/datos/vias.json` y con los ficheros curados; un test lo
    comprueba y falla si divergen."""
    vias = _vias()
    texto = _texto()
    # Todo «Estado jurídico: …» de la página es exactamente el de alguna vía publicada.
    estados = {str(v["estado_juridico"][0]["texto"]) for v in vias.values()}  # type: ignore[index]
    citados = re.findall(r"Estado jurídico: (.+?)\. Anchura legal", texto)
    assert len(citados) >= 24
    assert set(citados) <= estados
    # La fecha de la Vereda de la Mesa de la página es la del dato curado.
    curado = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28043" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )
    acto = curado["vias"][0]["actos"][0]
    assert curado["vias"][0]["nombre"] == "Vereda de la Mesa"
    assert acto["tipo"] == "antecedente_acuerdo_municipal" and acto["fecha"] == "1913-02-04"
    assert "4 de febrero de 1913" in texto
    # La anchura de cada orden citada coincide con anchuras.json del municipio.
    for via_id in _veredas():
        v = vias[via_id]
        for a in v["anchura_legal"]["anchuras"]:  # type: ignore[index]
            if a.get("metros") is not None:
                metros = f"{float(a['metros']):.2f}".replace(".", ",")
                assert f"{metros} m" in texto, via_id
    # El inventario citado es el de las disposiciones curadas de Aranjuez.
    aranjuez = json.loads(
        (RAIZ / "curated" / "vias_pecuarias" / "28013" / "estado_juridico.json").read_text(
            encoding="utf-8"
        )
    )["disposiciones"][0]
    assert aranjuez["fecha_extraccion"] == "2026-12-05" and aranjuez["url"] in {
        e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("A|")
    }
    assert "05-12-2026" in texto


def test_ca4_sin_propietarios_ni_acusaciones_y_con_no_localizado() -> None:
    """CA4. Dado el texto cuando se revisa entonces no nombra propietarios ni fincas, no acusa a
    nadie de pérdida alguna y habla de indicios y de «no localizado», nunca de ausencia
    afirmada."""
    pagina = dv.leer_pagina(PAGINA)
    texto = _texto()
    assert not banned_words_in(texto)
    assert not banned_words_in(pagina.titulo + " " + pagina.descripcion)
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
        assert vetada not in minusculas, vetada
    assert "señala pistas por comprobar, nunca dictámenes" in minusculas
    assert "no localizado" in minusculas
    assert "no afirma pérdidas ni responsabilidades" in minusculas
    assert "no se afirma que existiera o no existiera" in minusculas


def test_ca5_enlaces_al_visor_por_municipio_y_tramo() -> None:
    """CA5. Dadas las vías con enlace al visor cuando se pulsa entonces abre el visor centrado en
    esa vía con los parámetros de URL que ya admite (`?via=` si existe; si no, se enlaza al
    municipio, sin tocar el visor)."""
    enlace_js = (RAIZ / "site" / "enlace.js").read_text(encoding="utf-8")
    assert 'parametros.get("municipio")' in enlace_js and 'parametros.get("tramo")' in enlace_js
    # Cuando se escribió no había `?via=`: la página enlaza por municipio y trozo. Desde #865
    # el visor lee `via` solo con `modo=ruta`; un `?via=` suelto se sigue ignorando, así que los
    # enlaces de la página son los correctos y no cambian (su texto lleva marca del fundador).
    assert enlace_js.count('get("via")') == 1
    # #1126 (ADR 0181): `leerEnlace` lee `via` siempre y `normalizarEnlace` solo la conserva en
    # Recorre (antes Ruta); un `?via=` suelto se sigue ignorando.
    assert "via !== null && VIA.test(via)" in enlace_js
    assert 'nuevo === MODO_RECORRE && typeof via === "string"' in enlace_js
    enlaces = [e.split("|", 1)[1] for e in dv.leer_pagina(PAGINA).eventos if e.startswith("A|")]
    visor = [e for e in enlaces if e.startswith("../?municipio=")]
    vias = _vias()
    esperados = {
        f"../?municipio={vias[i]['municipios'][0]}&tramo={vias[i]['codigo_via']}"  # type: ignore[index]
        for i in (*GALIANA, MESA, *_veredas())
    }
    assert set(visor) == esperados
    assert dv.problemas_recursos(DIVULGACION, RAIZ / "site") == []


def test_ca6_sin_imagenes_y_con_los_requisitos_de_la_seccion() -> None:
    """CA6. Dadas imágenes, si las hay, cuando se publican entonces tienen licencia
    redistribuible (IGN CC BY 4.0, con atribución) y fichero de procedencia (CA7 de #525)."""
    assert not [e for e in dv.leer_pagina(PAGINA).eventos if e.startswith("I|")]
    assert dv.problemas_imagenes(DIVULGACION) == []


def test_ca7_marca_del_fundador_y_huella() -> None:
    """CA7. Dada la página cuando se publica entonces lleva la marca de validación del fundador
    con huella que coincide (CA4 de #525)."""
    huella = dv.huella(dv.leer_pagina(PAGINA))
    marcas = dv.leer_marcas(MARCAS)
    assert SLUG in marcas, f"falta la marca del fundador (huella calculada: {huella})"
    assert marcas[SLUG]["sha256"] == huella
    assert dv.problemas_validacion(DIVULGACION, MARCAS) == []


def test_ca7_cambiar_el_texto_invalida_la_marca(tmp_path: Path) -> None:
    """CA7 (negativo). Con una marca sintética, la página pasa la barrera de #525 y, con el
    texto cambiado, la huella deja de coincidir."""
    huella = dv.huella(dv.leer_pagina(PAGINA))
    marcas = tmp_path / "validaciones.json"
    marcas.write_text(
        '{"formato": "validaciones_divulgacion@1", "paginas": {"vias-de-la-comarca": '
        '{"fecha": "2026-12-06", "comentario": '
        '"https://github.com/murcialito/paso-comun/issues/530#issuecomment-1", '
        f'"sha256": "{huella}"}}}}}}\n',
        encoding="utf-8",
    )
    div = tmp_path / "divulgacion"
    shutil.copytree(DIVULGACION, div)
    assert not any(p.startswith(f"{SLUG}:") for p in dv.problemas_validacion(div, marcas))
    pagina = div / f"{SLUG}.html"
    pagina.write_text(
        pagina.read_text(encoding="utf-8").replace("La Senda Galiana", "La Senda Galiana II", 1),
        encoding="utf-8",
    )
    problemas = dv.problemas_validacion(div, marcas)
    assert any(p.startswith(f"{SLUG}: sha256: la huella no coincide") for p in problemas)
