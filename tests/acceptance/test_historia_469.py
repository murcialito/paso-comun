"""Historia #469: anchura legal de las vías pecuarias publicada en `site/datos/vias.json`.

Cadena de extremo a extremo sobre la caché de las fixtures reales de la IDEM (#36) y los
`anchuras.json` reales de `curated/vias_pecuarias/` (la de #404: `vias-pecuarias-municipios
--sin-red` → `publicar-capas` → `publicar-vias`). Los casos sintéticos lo dicen en su nombre.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.route_sink import JsonLivestockTrailRouteSink
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_legal_width as plw
from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_REUSE_LICENSE,
    LegalWidth,
    boe_record_url,
    normalize_trail_name,
    split_idem_section,
)
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.published_legal_width import (
    PublishedLegalWidth,
    PublishedWidthValue,
    render_published_legal_width,
)
from tests.acceptance.test_historia_404 import Ambito, _load, _run, _snapshot
from tests.adapters.published_layers.test_route_sink import with_no_legal_width
from tests.domain.test_legal_width import order
from tests.domain.test_livestock_trail_route import WIDE, layer, piece
from tests.marcas import assert_referencia_aprobacion
from tests.municipal_layer_fixtures import NoNetwork
from tests.site.nodo import _node_json

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "vias_pecuarias"
DATOS = ROOT / "site" / "datos"
LEGAL_WIDTH_KEYS = {"resultado", "texto", "anchuras"}
VALUE_KEYS = {"tramo_orden", "estado", "metros", "minimo_m", "orden"}
ORDER_KEYS = {
    "identificador",
    "tipo",
    "fecha",
    "boletin",
    "url",
    "url_pdf",
    "fecha_descarga",
    "licencia",
    "atribucion",
}
FORBIDDEN_RE = re.compile(r"catastr|titular|propietari|refcat|referencia_catastral", re.I)
FORMULA_RE = re.compile(r"miteco|aproximativ", re.I)
NO_DATA = "Anchura legal: sin dato."
TAIL = ". Es la anchura que fija la orden; la franja dibujada es la de la IDEM y no es un deslinde."
SURVEY = " La orden remite el deslinde; la anchura efectiva puede variar."
VARIABLE_TAIL = (
    "). La determina el deslinde; la franja dibujada es la de la IDEM y no es un deslinde."
)
AMBIGUOUS = (
    "La orden da más de una anchura que puede corresponder a esta vía; se citan todas, sin "
    "elegir ninguna."
)
_DATE = r"[1-9][0-9]?-[0-9]{2}-[0-9]{4}"
_FIGURE = r"[1-9][0-9]*(?:,[0-9]{1,2})?"
_ORDER = (
    rf"(?:orden de clasificación de {_DATE}, BOE|"
    rf"orden de modificación de la clasificación de {_DATE}, BOE)"
)
_CITE = rf"(?:Tramo [1-9][0-9]* de la {_ORDER}|{_ORDER})"
ALLOWED_TEXT_RES = {
    "con_cifra": re.compile(
        rf"Anchura legal: {_FIGURE} m \({_CITE}\){re.escape(TAIL)}(?:{re.escape(SURVEY)})?"
    ),
    "variable_con_minimo": re.compile(
        rf"Anchura legal: variable, con un mínimo de {_FIGURE} m "
        rf"\({_CITE}{re.escape(VARIABLE_TAIL)}"
    ),
    "sin_anchura_en_orden": re.compile(
        rf"Anchura legal: la orden no da anchura para este tramo \({_CITE}\)\."
    ),
    "ambigua": re.compile(
        rf"{re.escape(AMBIGUOUS)} (?:(?:{_FIGURE} m|mínimo {_FIGURE} m|sin anchura) \({_CITE}\)"
        rf"(?:; |\.$))+"
    ),
    "sin_dato": re.compile(re.escape(NO_DATA)),
}
CASADAS = {  # REGISTRY.md, «Anchura legal curada»: Chinchón 9, Villaconejos 2, Villarejo 4.
    "28052": 9,
    "28170": 2,
    "28180": 4,
}
NO_DATA_CHINCHON = {
    "vp-2805201-1",  # Senda Galiana o Cañada de las Merinas. Tramo 1º
    "vp-2805201-2",  # Senda Galiana o Cañada de las Merinas. Tramo 2º
    "vp-2805205",  # Vereda del Molino Caido
    "vp-280520A",  # los 4 Abrevadero-Descansadero
    "vp-280520B",
    "vp-280520C",
    "vp-280520D",
}


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h469"))


def _idem_municipality(ambito: Ambito) -> dict[str, str]:
    return {
        p.source.trail_code: p.source.municipality_code for la in ambito.layers for p in la.trails
    }


def _curated() -> dict[str, dict[str, Any]]:
    return {path.parent.name: _load(path) for path in sorted(CURATED.glob("*/anchuras.json"))}


def _curated_orders() -> dict[str, dict[str, Any]]:
    return {o["id"]: o for data in _curated().values() for o in data["ordenes"]}


def _copy(ambito: Ambito, tmp_path: Path) -> tuple[Path, Path, Path]:
    raw, pub, curated = tmp_path / "raw", tmp_path / "pub", tmp_path / "curated"
    shutil.copytree(ambito.raw, raw)
    shutil.copytree(ambito.pub, pub)
    shutil.copytree(CURATED, curated)
    # Los hallazgos del BOCM histórico viven en la carpeta hermana (#810): una disposición
    # `bocm_historico` de estado_juridico.json solo vale si están junto a la copia.
    shutil.copytree(CURATED.parent / "bocm_historico", curated.parent / "bocm_historico")
    return raw, pub, curated


def _publish(raw: Path, pub: Path, curated: Path) -> tuple[int, str, str]:
    return _run(
        ["publicar-vias", "--cache", str(raw), "--publicado", str(pub), "--salida", str(pub)]
        + ["--tramos-indicio", str(raw / "sin_tramos_indicio")]  # #865: hermético
        + ["--curated-vias", str(curated)]
    )


def _strip(document: dict[str, Any]) -> dict[str, Any]:
    clone: dict[str, Any] = json.loads(json.dumps(document))
    for via in clone["vias"]:
        via.pop("anchura_legal")
        via.pop("estado_juridico")  # historia #523: también depende de curated/
        via.pop("divulgacion_tipo", None)  # historia #522: clave aditiva, la prueba #522
    return clone


def _all_strings(value: object) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [k, *_all_strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return [value] if isinstance(value, str) else []


# --- Criterios ----------------------------------------------------------------------------


def test_ca1_cada_tramo_casado_lleva_anchura_orden_y_procedencia(ambito: Ambito) -> None:
    """CA1. Dado un municipio con `anchuras.json` válido, cuando se publica, entonces cada tramo
    que casa por nombre normalizado y tramo exactos lleva su anchura, el estado, la orden, el
    boletín, la URL canónica, la fecha de descarga y la licencia literal; el dato publicado no
    incluye nada fuera de la lista blanca (sin titularidad ni referencias catastrales)."""
    assert ambito.code == 0, ambito.stderr
    orders = _curated_orders()
    with_value = 0
    for via in ambito.document["vias"]:
        block = via["anchura_legal"]
        assert set(block) == LEGAL_WIDTH_KEYS, via["id"]
        for value in block["anchuras"]:
            with_value += 1
            assert set(value) == VALUE_KEYS
            assert set(value["orden"]) == ORDER_KEYS
            cited = value["orden"]
            curated = orders[cited["identificador"]]
            assert cited["boletin"] == "BOE"
            assert cited["url"] == boe_record_url(cited["identificador"])
            assert cited["url_pdf"] == curated["url_pdf"]
            assert cited["url"] == curated["url_ficha"]
            assert cited["tipo"] == curated["tipo"]
            assert cited["fecha"] == curated["fecha_orden"]
            assert cited["fecha_descarga"] == curated["fecha_descarga"]
            assert cited["licencia"] == BOE_REUSE_LICENSE == curated["licencia"]
            assert cited["atribucion"] == BOE_ATTRIBUTION == curated["atribucion"]
            assert value["estado"] in (
                "fijada_en_orden",
                "pendiente_de_deslinde",
                "variable_con_minimo",
                "sin_anchura_en_orden",
            )
    assert with_value == sum(CASADAS.values())
    for text in _all_strings(ambito.document) + _all_strings(ambito.sidecar):
        assert not FORBIDDEN_RE.search(text), text


def test_ca2_textos_aprobados(ambito: Ambito) -> None:
    """CA2. Dado un tramo publicado, entonces su texto es exactamente uno de estos: con cifra,
    con `pendiente_de_deslinde` además la frase del deslinde, ambigua, sin dato y las variantes
    de Diseño §3 aprobadas por el fundador (una sola anchura, orden de modificación, sin anchura
    en la orden, variable con mínimo, citas de la ambigua)."""
    for via in ambito.document["vias"]:
        block = via["anchura_legal"]
        assert ALLOWED_TEXT_RES[block["resultado"]].fullmatch(block["texto"]), block["texto"]
        survey = any(v["estado"] == "pendiente_de_deslinde" for v in block["anchuras"])
        if block["resultado"] == "con_cifra":
            assert block["texto"].endswith(SURVEY) == survey
    # Variantes que los datos reales no traen (sintéticas etiquetadas), por la única función.
    clasificacion = order("BOE-A-1974-44784", order_date=date(1974, 5, 20))
    modificacion = order(
        "BOE-A-1974-44786", survey_clause=False, kind="modificacion", order_date=date(1974, 5, 20)
    )

    def value(status: str, section: int | None, o: Any, **kw: float | None) -> PublishedWidthValue:
        width = LegalWidth(section or 1, status, kw.get("m"), kw.get("minimum"))  # type: ignore[arg-type]
        return PublishedWidthValue.from_width(width, section, o)

    variable = render_published_legal_width(
        "variable_con_minimo", [value("variable_con_minimo", None, modificacion, minimum=6.0)]
    )
    assert variable == (
        "Anchura legal: variable, con un mínimo de 6 m (orden de modificación de la "
        "clasificación de 20-05-1974, BOE). La determina el deslinde; la franja dibujada es la "
        "de la IDEM y no es un deslinde."
    )
    ambigua = render_published_legal_width(
        "ambigua",
        [
            value("pendiente_de_deslinde", 1, clasificacion, m=20.0),
            value("pendiente_de_deslinde", 2, clasificacion, m=15.0),
        ],
    )
    assert ambigua == (
        f"{AMBIGUOUS} 20 m (Tramo 1 de la orden de clasificación de 20-05-1974, BOE); "
        "15 m (Tramo 2 de la orden de clasificación de 20-05-1974, BOE)."
    )
    for outcome, text in (("variable_con_minimo", variable), ("ambigua", ambigua)):
        assert ALLOWED_TEXT_RES[outcome].fullmatch(text), text
    assert render_published_legal_width("sin_dato", []) == NO_DATA


def test_ca3_sin_orden_o_sin_casar_sin_dato_y_nunca_el_art_4(
    ambito: Ambito, tmp_path: Path
) -> None:
    """CA3. Dado un tramo sin orden curada, sin casar, o un municipio sin `anchuras.json`
    (28043), entonces sale «Anchura legal: sin dato.» y nunca la anchura máxima del art. 4 ni
    ninguna cifra inferida."""
    cd_muni = _idem_municipality(ambito)
    curated_figures = {
        w.get(k)
        for data in _curated().values()
        for v in data["vias"]
        for w in v["anchuras"]
        for k in ("metros", "minimo_metros")
    } - {None}
    for via in ambito.document["vias"]:
        block = via["anchura_legal"]
        if cd_muni[via["codigo_via"]] not in CASADAS:
            assert block == {"resultado": "sin_dato", "texto": NO_DATA, "anchuras": []}, via["id"]
        for value in block["anchuras"]:
            for figure in (value["metros"], value["minimo_m"]):
                assert figure is None or figure in curated_figures
        if block["resultado"] == "sin_dato":
            assert not re.search(r"\d", block["texto"])
        # Máximos del art. 4 de la Ley 3/1995 (75, 37,5 y 20 m): nunca salen.
        assert not re.search(r"\b(75|37,5|20) m\b", block["texto"]), block["texto"]
    assert [v for v in ambito.document["vias"] if cd_muni[v["codigo_via"]] == "28043"]
    # Sin ningún fichero curado: todas «sin dato».
    raw, pub, curated = _copy(ambito, tmp_path)
    shutil.rmtree(curated)
    curated.mkdir()
    code, out, err = _publish(raw, pub, curated)
    assert code == 0, err
    assert (
        "anchura legal: con_cifra=0 variable_con_minimo=0 sin_anchura_en_orden=0 ambigua=0 "
        "sin_dato=67\n" in out
    )
    assert "órdenes citadas: ninguna\n" in out
    document = _load(pub / "vias.json")
    assert {v["anchura_legal"]["texto"] for v in document["vias"]} == {NO_DATA}
    assert _load(pub / "vias.json.procedencia.json")["anchura_legal"]["ordenes"] == []


def test_ca4_texto_cambiado_o_sin_marca_no_se_publica(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dado un texto cambiado respecto al aprobado, o sin marca de validación, entonces el
    caso de uso falla o la huella no coincide (nunca se publica un texto no aprobado)."""
    validation = plw.PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION
    assert_referencia_aprobacion(validation.validation_url)
    assert validation.text_hash == plw.compute_published_legal_width_text_hash()
    # Todas las plantillas que redactan entran en la huella.
    assert {name for name in dir(plw) if name.startswith("LEGAL_WIDTH_")} == set(
        plw.PUBLISHED_LEGAL_WIDTH_TEXTS
    )
    raw, pub, curated = _copy(ambito, tmp_path)
    before = _snapshot(pub)
    for key in ("LEGAL_WIDTH_FIGURE", "LEGAL_WIDTH_NO_DATA"):
        texts = {**plw.PUBLISHED_LEGAL_WIDTH_TEXTS, key: plw.PUBLISHED_LEGAL_WIDTH_TEXTS[key] + "!"}
        with monkeypatch.context() as m:
            m.setattr(plw, "PUBLISHED_LEGAL_WIDTH_TEXTS", texts)
            assert plw.compute_published_legal_width_text_hash() != validation.text_hash
            code, out, err = _publish(raw, pub, curated)
        assert code == 1
        assert "ERROR: anchura legal: textos de la anchura legal distintos de los aprobados" in err
        assert "no se ha publicado nada" in err
        assert _snapshot(pub) == before
    with pytest.raises(plw.PublishedLegalWidthError, match="sin marca"):
        plw.check_published_legal_width_texts(None)


def test_ca5_fichero_curado_no_valido_o_ds_tipo_desconocido_todo_o_nada(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado un `anchuras.json` no válido de un municipio del ámbito, o un `DS_TIPO`
    desconocido en un tramo de un municipio del ámbito con orden, cuando se ejecuta
    `publicar-vias`, entonces sale `ERROR <ine>: anchura legal: <campo y motivo>; no se ha
    publicado nada` (sin repetir el valor), no escribe `vias.json` ni su `.procedencia.json` (los
    anteriores quedan intactos byte a byte) y sale con 1. Un tramo cuyo `CD_MUNI` está fuera del
    ámbito sale «sin dato» y no hace fallar nada, aunque su `DS_TIPO` no esté en la tabla
    (`Colada-Abrevadero` de 28132 en la capa de Chinchón; lección de #467)."""
    # Fichero curado no válido (un estado fuera de la lista): falla 28170, sin repetir el valor.
    raw, pub, curated = _copy(ambito, tmp_path / "curado")
    path = curated / "28170" / "anchuras.json"
    data = _load(path)
    data["vias"][0]["anchuras"][0]["estado"] = "ESTADO-INVENTADO"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    before = _snapshot(pub)
    code, out, err = _publish(raw, pub, curated)
    assert code == 1, out
    assert err.startswith("ERROR 28170: anchura legal: "), err
    assert err.rstrip().endswith("; no se ha publicado nada"), err
    assert "ESTADO-INVENTADO" not in err
    assert _snapshot(pub) == before
    # Un fichero no válido de un municipio cuyas vías no lo usan (28157) también falla.
    raw, pub, curated = _copy(ambito, tmp_path / "valdelaguna")
    (curated / "28157").mkdir()
    (curated / "28157" / "anchuras.json").write_text("{", encoding="utf-8")
    before = _snapshot(pub)
    code, _, err = _publish(raw, pub, curated)
    assert code == 1
    assert err.startswith("ERROR 28157: anchura legal: "), err
    assert _snapshot(pub) == before

    # DS_TIPO desconocido en un tramo de Chinchón (CD_MUNI 28052, con orden).
    raw, pub, curated = _copy(ambito, tmp_path / "tipo")
    layers = list(ambito.layers)
    [chinchon] = [i for i, la in enumerate(layers) if la.municipality.ine_code == "28052"]
    trails = list(layers[chinchon].trails)
    [position] = [
        i for i, p in enumerate(trails) if p.source.trail_code == "2805202"
    ]  # Cordel llamado de la Julia
    trails[position] = replace(
        trails[position], source=replace(trails[position].source, trail_type="Tipo-Raro")
    )
    layers[chinchon] = replace(layers[chinchon], trails=tuple(trails))
    published = pub / "vias_pecuarias" / "28052.geojson"
    document = _load(published)
    for feature in document["features"]:
        if feature["id"] == "2805202":
            feature["properties"]["tipo"] = "Tipo-Raro"
    published.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    before = _snapshot(pub)
    monkeypatch.setattr(cli, "build_municipal_layers", lambda *a, **k: tuple(layers))
    code, _, err = _publish(raw, pub, curated)
    assert code == 1
    assert err.startswith("ERROR 28052: anchura legal: "), err
    assert "DS_TIPO desconocido" in err
    assert "Tipo-Raro" not in err
    assert _snapshot(pub) == before

    # Fuera del ámbito con DS_TIPO fuera de la tabla (dato real): sin dato, sin fallo.
    cd_muni = _idem_municipality(ambito)
    types = {p.source.trail_code: p.source.trail_type for la in ambito.layers for p in la.trails}
    outside = [code for code, t in types.items() if t == "Colada-Abrevadero"]
    assert outside and all(cd_muni[c] == "28132" for c in outside)
    for c in outside:
        via = ambito.routes["vp-" + c.replace(",", "-")]
        assert via["anchura_legal"]["texto"] == NO_DATA


def test_ca6_reproducible_y_procedencia_con_las_ordenes(ambito: Ambito, tmp_path: Path) -> None:
    """CA6. Dado el mismo origen, cuando se publica dos veces, entonces la salida es idéntica
    byte a byte (sin fecha de generación) y lleva `.procedencia.json` con las órdenes citadas."""
    outputs = []
    for run in ("a", "b"):
        out = tmp_path / run
        code = cli.publish_livestock_trail_routes(
            ambito.raw, ambito.pub, out, ign_http_get=NoNetwork(), idem_http_get=NoNetwork()
        )
        assert code == 0
        outputs.append(_snapshot(out))
    assert outputs[0] == outputs[1]
    assert outputs[0]["vias.json"] == (ambito.pub / "vias.json").read_bytes()
    block = ambito.sidecar["anchura_legal"]
    assert set(block) == {"metodo", "textos", "municipios_con_orden", "ordenes"}
    assert block["metodo"] == "anchura_legal_por_tramo_idem@1"
    assert block["municipios_con_orden"] == ["28052", "28170", "28180"]
    assert block["textos"] == {
        "validado_por_fundador": (
            plw.PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION.validated_by_founder.isoformat()
        ),
        "url_validacion": plw.PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION.validation_url,
        "huella": plw.compute_published_legal_width_text_hash(),
    }
    cited = sorted(
        {
            v["orden"]["identificador"]
            for via in ambito.document["vias"]
            for v in via["anchura_legal"]["anchuras"]
        }
    )
    assert (
        [o["identificador"] for o in block["ordenes"]]
        == cited
        == [
            "BOE-A-1969-49149",
            "BOE-A-1972-46448",
            "BOE-A-1974-44784",
            "BOE-A-1974-44786",
        ]
    )
    assert f"órdenes citadas: {', '.join(cited)}\n" in ambito.stdout
    for o in block["ordenes"]:
        assert set(o) == ORDER_KEYS
    text = outputs[0]["vias.json"].decode("utf-8")
    assert not re.search(r"generad|generation|generated", text, re.I)


def test_ca7_no_cambia_indicios_ni_cita_la_formula_excluida(ambito: Ambito) -> None:
    """CA7. Dado el dato publicado, entonces ni la anchura ni el texto cambian `confianza`,
    `convergencia` ni los indicios; no hay referencia alguna a MITECO ni a su fórmula."""
    # `publicar-vias` solo escribe `vias.json` y su procedencia (y, desde #1148, `ejes.json` y
    # la suya): lo demás, byte a byte igual.
    after = _snapshot(ambito.pub)
    assert set(after) - set(ambito.before) == {
        "vias.json",
        "vias.json.procedencia.json",
        "ejes.json",
        "ejes.json.procedencia.json",
    }
    assert {k: after[k] for k in ambito.before} == ambito.before
    for text in _all_strings(ambito.document) + _all_strings(ambito.sidecar):
        assert not FORMULA_RE.search(text), text
    for template in plw.PUBLISHED_LEGAL_WIDTH_TEXTS.values():
        assert not FORMULA_RE.search(template)
    assert "confianza" not in json.dumps(ambito.document)
    assert "convergencia" not in json.dumps(ambito.document)


def test_ca8_adr() -> None:
    """CA8. Dado el ADR, entonces recoge la decisión de dónde se publica (fichero propio o campo
    del geojson) con su razonamiento a largo plazo, los consumidores (#405, #409) y su migración,
    y no hay ningún LLM en la ruta."""
    [adr] = sorted((ROOT / "docs" / "adr").glob("*-anchura-legal-*-publicada-en-vias-json.md"))
    text = adr.read_text(encoding="utf-8")
    for needle in (
        "#469",
        "#405",
        "#409",
        "`anchura_legal`",
        "`site/datos/vias.json`",
        "`vias_pecuarias/<ine>.geojson`",
        "Fichero propio",
        "via_por_cd_vp@1",
        "Migración de consumidores",
        "Sin LLM",
        "PUBLISHED_LEGAL_WIDTH_TEXT_VALIDATION",
        "anchura_legal_por_tramo_idem@1",
    ):
        assert needle in text, needle
    # Ningún LLM en el código de la ruta.
    for module in (
        "domain/published_legal_width.py",
        "application/publish_livestock_trail_routes.py",
        "adapters/published_layers/route_sink.py",
    ):
        source = (ROOT / "src" / "parcel_intel" / module).read_text(encoding="utf-8")
        assert not re.search(r"deepseek|\bllm\b|LlmPort", source, re.I), module


def test_ca9_oraculo_con_datos_reales(ambito: Ambito) -> None:
    """CA9. Oráculo con datos reales. Dadas las fixtures reales de la IDEM y los `anchuras.json`
    reales, cuando se ejecuta `publicar-vias`, entonces: las 15 casadas de REGISTRY (Chinchón 9,
    Villaconejos 2, Villarejo 4) llevan cifra o estado de su orden; «Vereda de la Blanca» tramos
    1.º y 2.º citan «Tramo 1» y «Tramo 2»; las vías de una sola anchura no llevan «Tramo»;
    «Vereda de las Asperillas» tramo 1 sale con 33,43 m, `fijada_en_orden`, sin la frase de
    deslinde y con la orden de modificación BOE-A-1974-44786; su tramo 2 sale con el texto de
    `sin_anchura_en_orden`; «Senda Galiana o Cañada de las Merinas», «Vereda del Molino Caido»,
    los 4 abrevaderos-descansaderos y todas las vías con `CD_MUNI` 28043, 28013, 28019, 28157 o
    fuera del ámbito salen «Anchura legal: sin dato.». Los recuentos por `resultado` se fijan en
    el test."""
    vias = ambito.routes
    cd_muni = _idem_municipality(ambito)
    outcomes = Counter(v["anchura_legal"]["resultado"] for v in vias.values())
    assert outcomes == {"con_cifra": 14, "sin_anchura_en_orden": 1, "sin_dato": 52}
    assert (
        "anchura legal: con_cifra=14 variable_con_minimo=0 sin_anchura_en_orden=1 ambigua=0 "
        "sin_dato=52\n" in ambito.stdout
    )
    casadas = Counter(
        cd_muni[v["codigo_via"]] for v in vias.values() if v["anchura_legal"]["anchuras"]
    )
    assert casadas == CASADAS
    blanca_1 = vias["vp-2805203-1"]["anchura_legal"]
    blanca_2 = vias["vp-2805203-2"]["anchura_legal"]
    assert "(Tramo 1 de la orden de clasificación de 20-05-1974, BOE)" in blanca_1["texto"]
    assert blanca_1["anchuras"][0]["metros"] == 6.69
    assert "(Tramo 2 de la orden de clasificación de 20-05-1974, BOE)" in blanca_2["texto"]
    assert blanca_2["anchuras"][0]["metros"] == 20.89
    tramos = {"vp-2805203-1", "vp-2805203-2", "vp-2818003-1", "vp-2818003-2"}
    for route_id, via in vias.items():
        block = via["anchura_legal"]
        if block["anchuras"] and route_id not in tramos:
            assert "Tramo" not in block["texto"], route_id
            assert block["anchuras"][0]["tramo_orden"] is None
    julia = vias["vp-2805202"]["anchura_legal"]
    assert julia["texto"] == (
        "Anchura legal: 37,61 m (orden de clasificación de 20-05-1974, BOE)" + TAIL + SURVEY
    )
    asperillas_1 = vias["vp-2818003-1"]["anchura_legal"]
    assert asperillas_1["texto"] == (
        "Anchura legal: 33,43 m (Tramo 1 de la orden de modificación de la clasificación de "
        "20-05-1974, BOE)" + TAIL
    )
    [value] = asperillas_1["anchuras"]
    assert (value["metros"], value["estado"], value["tramo_orden"]) == (33.43, "fijada_en_orden", 1)
    assert value["orden"]["identificador"] == "BOE-A-1974-44786"
    assert value["orden"]["tipo"] == "modificacion"
    asperillas_2 = vias["vp-2818003-2"]["anchura_legal"]
    assert asperillas_2["resultado"] == "sin_anchura_en_orden"
    assert asperillas_2["texto"] == (
        "Anchura legal: la orden no da anchura para este tramo (Tramo 2 de la orden de "
        "modificación de la clasificación de 20-05-1974, BOE)."
    )
    for route_id in NO_DATA_CHINCHON:
        assert vias[route_id]["anchura_legal"]["texto"] == NO_DATA, route_id
    for route_id, via in vias.items():
        if cd_muni[via["codigo_via"]] not in CASADAS:
            assert via["anchura_legal"]["texto"] == NO_DATA, route_id
    # Cifras de Villaconejos y Villarejo (orden de 1972 y de 1969).
    assert vias["vp-2817001"]["anchura_legal"]["texto"].startswith(
        "Anchura legal: 20,89 m (orden de clasificación de 13-07-1972, BOE)"
    )
    assert vias["vp-2818001"]["anchura_legal"]["texto"].startswith(
        "Anchura legal: 20,89 m (orden de clasificación de 8-10-1969, BOE)"
    )


def test_ca10_compatibilidad_con_la_ficha_de_la_via(ambito: Ambito, tmp_path: Path) -> None:
    """CA10. Compatibilidad. Dado el nuevo `vias.json`, entonces `metodo` sigue siendo
    `via_por_cd_vp@1`, toda vía lleva `anchura_legal` y el resto de claves y valores no cambian
    (comparación con el `vias.json` anterior sin la clave nueva); `validarVias` y `fichaVia` del
    visor (#405) siguen funcionando sin cambios y la ficha sigue diciendo «Anchura legal: sin
    dato.» hasta la historia hija del diseñador (#524: ahora muestra el texto del dato)."""
    document = ambito.document
    assert document["metodo"] == "via_por_cd_vp@1"
    assert all("anchura_legal" in via for via in document["vias"])
    # Sin dato curado, el fichero es el de #404 más la clave; con dato, lo demás no cambia.
    raw, pub, curated = _copy(ambito, tmp_path / "vacio")
    shutil.rmtree(curated)
    curated.mkdir()
    code, _, err = _publish(raw, pub, curated)
    assert code == 0, err
    assert _strip(_load(pub / "vias.json")) == _strip(document)
    sidecar = _load(pub / "vias.json.procedencia.json")
    curated_keys = ("anchura_legal", "estado_juridico")  # #523 también depende de curated/
    for key in curated_keys:
        sidecar.pop(key)
    assert sidecar == {k: v for k, v in ambito.sidecar.items() if k not in curated_keys}
    # Desde #522: también sin `divulgacion_tipo`, el fichero es el de #404 más la anchura.
    assert all("divulgacion_tipo" not in via for via in _strip(document)["vias"])
    # El fichero del repo: lo demás, igual que la cadena de las fixtures (ids y municipios).
    committed = _load(DATOS / "vias.json")
    assert committed["metodo"] == "via_por_cd_vp@1"
    assert all("anchura_legal" in via for via in committed["vias"])
    # El visor de #405, sin cambios, sobre el fichero nuevo.
    guion = (
        'import { readFileSync } from "node:fs";'
        'import { CONFIG } from "./config.js";'
        'import { validarVias, fichaVia } from "./controlador.js";'
        "const json = JSON.parse(readFileSync(0, 'utf8'));"
        "const v = validarVias(json, CONFIG);"
        "const via = v.porTrozo.get('28052|2805202');"
        "const f = fichaVia(via, [{ ine: '28052', nombre: 'Chinchón' }], v.aviso, CONFIG);"
        "console.log(JSON.stringify({ n: v.porTrozo.size, id: f.id, anchura: f.anchura,"
        " texto: via.anchura_legal.texto }));"
    )
    for name, text in (
        ("fixtures", (ambito.pub / "vias.json").read_text(encoding="utf-8")),
        ("repo", (DATOS / "vias.json").read_text(encoding="utf-8")),
    ):
        result = _node_json(tmp_path / name, guion, text)
        assert isinstance(result, dict)
        assert result["n"] == sum(len(v["trozos"]) for v in json.loads(text)["vias"])
        assert result["id"] == "vp-2805202"
        # Desde #524 la ficha muestra el texto aprobado del dato (con orden, o «sin dato» sin ella).
        assert result["anchura"] == result["texto"]
        assert result["texto"] == NO_DATA or result["texto"].startswith("Anchura legal: ")


def _routes_with(width: PublishedLegalWidth | None) -> RouteSet:
    # Desde #523 toda vía lleva también su estado jurídico («sin datos» aquí) y desde #522 su
    # divulgación del tipo (catálogo normativo real).
    routes = with_no_legal_width(build_routes([layer("28043", piece("2804301", WIDE))]))
    return replace(routes, routes=tuple(replace(r, legal_width=width) for r in routes.routes))


def _value() -> PublishedWidthValue:
    return PublishedWidthValue.from_width(
        LegalWidth(1, "pendiente_de_deslinde", 20.89), None, order()
    )


def _forged(text: str) -> PublishedLegalWidth:
    """Sintética: salta el `__post_init__` para probar la barrera propia del sink."""
    forged = object.__new__(PublishedLegalWidth)
    object.__setattr__(forged, "outcome", "sin_dato")
    object.__setattr__(forged, "text", text)
    object.__setattr__(forged, "values", ())
    return forged


def test_ca11_ultima_barrera_del_sink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA11. Última barrera. Dado un `RouteSet` con una vía sin `anchura_legal`, una clave fuera
    de la lista blanca de `anchura_legal`, de una anchura o de una orden, un texto con «MITECO»,
    «aproximativ», una referencia catastral, un localizador, un término de `OWNERSHIP_TERMS` o
    una palabra de `BANNED_WORDS`, entonces el sink sale con `PublishedLayerError` sin escribir
    nada y sin repetir el valor."""
    from parcel_intel.adapters.published_layers import route_sink

    def fails(routes: RouteSet, needle: str, forbidden: str | None = None) -> None:
        out = tmp_path / str(len(list(tmp_path.iterdir())))
        with pytest.raises(PublishedLayerError) as info:
            JsonLivestockTrailRouteSink(out).publish(routes)
        assert needle in str(info.value), str(info.value)
        if forbidden:
            assert forbidden not in str(info.value)
        assert not out.exists() or list(out.iterdir()) == []

    fails(_routes_with(None), "vía vp-2804301: sin anchura legal")
    # Claves fuera de la lista blanca: la anchura, el valor y la orden.
    good = _routes_with(
        PublishedLegalWidth(
            "con_cifra", render_published_legal_width("con_cifra", [_value()]), (_value(),)
        )
    )
    JsonLivestockTrailRouteSink(tmp_path / "bien").publish(good)
    for function, extra, needle in (
        ("_legal_width", "extra", "claves de anchura_legal"),
        ("_width_value", "extra", "claves de una anchura"),
        ("_order", "extra", "claves de una orden"),
    ):
        original = getattr(route_sink, function)
        with monkeypatch.context() as m:
            m.setattr(route_sink, function, lambda x, f=original, e=extra: {**f(x), e: 1})
            fails(good, needle)
    for bad in (
        "Anchura legal: según MITECO.",
        "Anchura legal: meramente aproximativa.",
        "Anchura legal: 28043A99109101.",
        "Anchura legal: ver https://x/?refcat=1.",
        "Anchura legal: a nombre de alguien.",
        "Anchura legal: una usurpación.",
    ):
        fails(_routes_with(_forged(bad)), "vía vp-2804301", bad)


def test_ca12_fichero_commiteado_coherente_con_curated() -> None:
    """CA12. Fichero commiteado. Dado `site/datos/vias.json` del repo, entonces cada
    `anchura_legal` es coherente con `curated/vias_pecuarias/` (las órdenes citadas existen con el
    mismo identificador, URLs, fechas y licencia; las cifras y estados son los del tramo curado)
    y su `.procedencia.json` lista exactamente las órdenes citadas."""
    document = _load(DATOS / "vias.json")
    sidecar = _load(DATOS / "vias.json.procedencia.json")
    orders = _curated_orders()
    trails: dict[tuple[str, str], dict[str, Any]] = {
        (v["orden"], normalize_trail_name(v["nombre"])): v
        for data in _curated().values()
        for v in data["vias"]
    }
    cited: set[str] = set()
    with_value = 0
    for via in document["vias"]:
        block = via["anchura_legal"]
        assert set(block) == LEGAL_WIDTH_KEYS
        assert ALLOWED_TEXT_RES[block["resultado"]].fullmatch(block["texto"]), via["id"]
        base, section, _ = split_idem_section(via["nombre"], via["codigo_via"])
        for value in block["anchuras"]:
            with_value += 1
            cita = value["orden"]
            curated_order = orders[cita["identificador"]]
            assert cita["url"] == curated_order["url_ficha"]
            assert cita["url_pdf"] == curated_order["url_pdf"]
            assert cita["fecha"] == curated_order["fecha_orden"]
            assert cita["fecha_descarga"] == curated_order["fecha_descarga"]
            assert cita["licencia"] == curated_order["licencia"]
            assert cita["tipo"] == curated_order["tipo"]
            trail = trails[(cita["identificador"], normalize_trail_name(base))]
            widths = trail["anchuras"]
            expected = widths[0] if len(widths) == 1 else widths[(section or 0) - 1]
            assert value["tramo_orden"] == (None if len(widths) == 1 else expected["tramo"])
            assert value["estado"] == expected["estado"]
            assert value["metros"] == expected.get("metros")
            assert value["minimo_m"] == expected.get("minimo_metros")
            cited.add(cita["identificador"])
    assert with_value == sum(CASADAS.values())
    block = sidecar["anchura_legal"]
    assert [o["identificador"] for o in block["ordenes"]] == sorted(cited)
    assert block["textos"]["huella"] == plw.compute_published_legal_width_text_hash()
    assert block["municipios_con_orden"] == sorted(_curated())
