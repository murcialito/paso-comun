"""Historia #522: textos citados por tipo de vía pecuaria en `site/datos/vias.json`.

Cadena de extremo a extremo sobre la caché de las fixtures reales de la IDEM (#36), los
`anchuras.json` reales y el catálogo normativo real de `curated/normativa/` (la de #404/#469:
`vias-pecuarias-municipios --sin-red` → `publicar-capas` → `publicar-vias`). Los casos sintéticos
lo dicen en su nombre.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal, que pasa de 100 columnas)

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.route_sink import JsonLivestockTrailRouteSink
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_type_text as ptt
from parcel_intel.domain.inventory_official_width import LAW_PHRASES
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.normative_citation import (
    NormativeCatalog,
    build_catalog,
    citation_payload,
    text_fingerprint,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_type_text import (
    PublishedTypeSource,
    PublishedTypeText,
    published_type_text,
    render_type_text,
)
from tests.acceptance.test_historia_404 import Ambito, _load, _run, _snapshot
from tests.adapters.published_layers.test_route_sink import with_no_legal_width
from tests.domain.test_livestock_trail_route import WIDE, layer, piece
from tests.fixtures.inventario.sintetico import normativa_real
from tests.municipal_layer_fixtures import NoNetwork
from tests.site.nodo import _node_json

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED_VIAS = ROOT / "curated" / "vias_pecuarias"
CURATED_NORMATIVE = ROOT / "curated" / "normativa"
DATOS = ROOT / "site" / "datos"
CITATION_ID = "ley-3-1995-art-04"
SOURCE_KEYS = {"norma", "articulo", "url"}
TYPE_KEYS = {"tipo", "texto", "fuente"}
APPROVED = {  # Diseño §1, aprobados tal cual por el fundador el 2026-12-02.
    "canada": "Cañada: la Ley 3/1995 (art. 4) llama cañadas a las vías pecuarias cuya anchura no excede de 75 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su orden de clasificación.",
    "cordel": "Cordel: la Ley 3/1995 (art. 4) llama cordeles a las vías pecuarias cuya anchura no sobrepasa los 37,5 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su orden de clasificación.",
    "vereda": "Vereda: la Ley 3/1995 (art. 4) llama veredas a las vías pecuarias cuya anchura no es superior a 20 m. Es el máximo del tipo, no la anchura de esta vía: esa la fija su orden de clasificación.",
    "colada": "Colada: según la Ley 3/1995 (art. 4), la anchura de las coladas la determina el acto de clasificación; la ley no les fija un máximo.",
    "colada_abrevadero": "Colada con abrevadero: según la Ley 3/1995 (art. 4), la anchura de la colada y la superficie del abrevadero las determina el acto de clasificación.",
    "lugar_asociado": "Lugar asociado al tránsito ganadero (abrevadero o descansadero): según la Ley 3/1995 (art. 4), su superficie la determina el acto de clasificación.",
    "sin_dato": "Tipo de vía: sin dato.",
}
COUNTS = {  # CA7: primera ejecución (2026-12-02), anotados en el ADR 0100.
    "canada": 7,
    "cordel": 6,
    "vereda": 26,
    "colada": 12,
    "colada_abrevadero": 1,
    "lugar_asociado": 15,
    "sin_dato": 0,
}
# Huellas de `site/datos/vias.json` y su procedencia sin las claves de #522 (CA9). Al fusionar
# #522 eran las de `main` antes de la historia (724aad46… y 5ec4fbd7…); la regeneración @4 de
# la PR #924 cambia los datos de fondo (ejes secundarios, longitudes del eje @2 y fechas de
# descarga de los límites y de IDEM) y se renuevan con la publicación nueva. Lo que prueba el
# criterio sigue igual: quitar `divulgacion_tipo` no deja nada más de esta historia.
BEFORE_DOCUMENT_SHA256 = "8c3abb4a41ed6299e0c0cca3148ff5035313646a6e6116d1ad051c60e3ffb1f9"
BEFORE_SIDECAR_SHA256 = "7277ab1574d7d121ae6f556e61bb41c285972584a029fe6dbe8780c7ddbb25b0"


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h522"))


def _catalog_citation() -> dict[str, Any]:
    data = _load(CURATED_NORMATIVE / "catalogo.json")
    [citation] = [c for c in data["citas"] if c["id"] == CITATION_ID]
    assert isinstance(citation, dict)
    return citation


def _expected_source() -> dict[str, str]:
    citation = _catalog_citation()
    return {"norma": citation["norma"], "articulo": citation["articulo"], "url": citation["url"]}


def _copy(ambito: Ambito, tmp_path: Path) -> tuple[Path, Path, Path]:
    raw, pub, normative = tmp_path / "raw", tmp_path / "pub", tmp_path / "normativa"
    shutil.copytree(ambito.raw, raw)
    shutil.copytree(ambito.pub, pub)
    shutil.copytree(CURATED_NORMATIVE, normative)
    return raw, pub, normative


def _publish(
    raw: Path, pub: Path, normative: Path, curated_vias: Path = CURATED_VIAS
) -> tuple[int, str, str]:
    return _run(
        ["publicar-vias", "--cache", str(raw), "--publicado", str(pub), "--salida", str(pub)]
        + ["--tramos-indicio", str(raw / "sin_tramos_indicio")]  # #865: hermético
        + ["--curated-vias", str(curated_vias), "--curated-normativa", str(normative)]
    )


def _write_catalog(path: Path, catalog: NormativeCatalog) -> None:
    """Escribe un `catalogo.json` con el formato de #187 (sintético: el catálogo dado)."""
    citations = []
    for citation in catalog.citations:
        payload = citation_payload(citation)
        if payload["nota"] is None:
            payload.pop("nota")
        citations.append(payload)
    document = {
        "version": catalog.version,
        "huella_catalogo": catalog.fingerprint,
        "citas": citations,
    }
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")


def _catalog_with_text(text: str) -> NormativeCatalog:
    real = normativa_real()
    return build_catalog(
        real.version,
        [
            replace(c, text=text, text_sha256=text_fingerprint(text))
            if c.citation_id == CITATION_ID
            else c
            for c in real.citations
        ],
    )


def _all_strings(value: object) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [k, *_all_strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return [value] if isinstance(value, str) else []


def _strip(document: dict[str, Any]) -> dict[str, Any]:
    clone: dict[str, Any] = json.loads(json.dumps(document))
    for via in clone["vias"]:
        via.pop("divulgacion_tipo")
        via.pop("estado_juridico", None)  # historia #523: clave aditiva, la prueba #523
        via.pop("longitud_eje_m", None)  # historia #865: clave aditiva, la prueba #865
    return clone


# --- Criterios ----------------------------------------------------------------------------


def test_ca1_cada_tipo_su_texto_aprobado_y_la_cita_del_catalogo(ambito: Ambito) -> None:
    """CA1. Dado cada tipo de `LIVESTOCK_TRAIL_TYPE_ROLE` presente en `vias.json`, cuando se publica, entonces su vía lleva `divulgacion_tipo` = {`tipo`, `texto`, `fuente`} con el texto aprobado de su clase (§1) y `fuente` = {`norma`, `articulo`, `url`} de la cita `ley-3-1995-art-04` del catálogo normativo, literal."""
    assert ambito.code == 0, ambito.stderr
    assert {name: render_type_text(name) for name in APPROVED} == APPROVED  # type: ignore[arg-type]
    source = _expected_source()
    seen: set[str] = set()
    for via in ambito.document["vias"]:
        block = via["divulgacion_tipo"]
        assert set(block) == TYPE_KEYS, via["id"]
        assert via["tipo"] in LIVESTOCK_TRAIL_TYPE_ROLE
        text_class = ptt.TYPE_CLASS_BY_DS_TIPO[via["tipo"]]
        assert block == {"tipo": via["tipo"], "texto": APPROVED[text_class], "fuente": source}
        assert set(block["fuente"]) == SOURCE_KEYS
        seen.add(via["tipo"])
    # Los nueve tipos reales de la tabla de ADR 0029 están en el fichero.
    assert seen == set(LIVESTOCK_TRAIL_TYPE_ROLE)
    assert source["url"] == "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241#a4"


def test_ca2_tipo_desconocido_o_ausente_sin_dato_y_no_falla(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Dado un tipo desconocido (fuera de `LIVESTOCK_TRAIL_TYPE_ROLE`) o ausente, cuando se publica, entonces `divulgacion_tipo` es {`tipo`: null, `texto`: el texto aprobado de «sin dato» (`TYPE_TEXT_NO_DATA`), `fuente`: null}, no se infiere ningún tipo y la publicación no falla por ello."""
    source = PublishedTypeSource.from_citation(
        next(c for c in normativa_real().citations if c.citation_id == CITATION_ID)
    )
    for value in (None, "", "Tipo-Inventado", "vereda", "Cañada Real"):
        assert published_type_text(value, source) == ptt.NO_TYPE_TEXT
    # Sintético de extremo a extremo: dos tramos de Aranjuez (28013). Desde #630 Aranjuez tiene
    # estado jurídico curado, y un DS_TIPO desconocido en un municipio con `estado_juridico.json`
    # hace fallar el estado jurídico (CA8 d de #523); por eso se publica con una copia del
    # curado sin ese fichero. Uno con un tipo inventado y otro con «vereda» en minúsculas (no se
    # infiere «Vereda»), en la caché y en lo publicado.
    # Un tipo vacío no llega aquí: la capa publicada lo rechaza antes (#84); el caso «ausente»
    # queda probado arriba sobre la función de publicación.
    raw, pub, normative = _copy(ambito, tmp_path)
    [aranjuez] = [la for la in ambito.layers if la.municipality.ine_code == "28013"]
    codes = [p.source.trail_code for p in aranjuez.trails if p.source.municipality_code == "28013"]
    changes = dict(zip(codes[:2], ("Tipo-Inventado", "vereda"), strict=True))
    codes = codes[:2]
    layers = [
        replace(
            la,
            trails=tuple(
                replace(p, source=replace(p.source, trail_type=changes[p.source.trail_code]))
                if p.source.trail_code in changes
                else p
                for p in la.trails
            ),
        )
        for la in ambito.layers
    ]
    for ine in {la.municipality.ine_code for la in layers}:
        published = pub / "vias_pecuarias" / f"{ine}.geojson"
        if not published.exists():
            continue
        document = _load(published)
        for feature in document["features"]:
            if feature["id"] in changes:
                feature["properties"]["tipo"] = changes[feature["id"]]
        published.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(cli, "build_municipal_layers", lambda *a, **k: tuple(layers))
    curated_vias = tmp_path / "curated_vias"
    shutil.copytree(CURATED_VIAS, curated_vias)
    shutil.rmtree(curated_vias / "28013")
    code, out, err = _publish(raw, pub, normative, curated_vias)
    assert code == 0, err
    assert "sin_dato=2\n" in out
    routes = {via["codigo_via"]: via for via in _load(pub / "vias.json")["vias"]}
    for trail_code in codes:
        assert routes[trail_code]["divulgacion_tipo"] == {
            "tipo": None,
            "texto": ptt.TYPE_TEXT_NO_DATA,
            "fuente": None,
        }


def test_ca3_plantilla_cambiada_no_publica(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un cambio en cualquier plantilla de `PUBLISHED_TYPE_TEXTS` (monkeypatch), cuando se calcula la huella, entonces no coincide con `PUBLISHED_TYPE_TEXT_VALIDATION` y `publicar-vias` sale con 1 (`ERROR: divulgación del tipo: …; no se ha publicado nada`) sin escribir `vias.json` ni su procedencia (como en #469)."""
    validation = ptt.PUBLISHED_TYPE_TEXT_VALIDATION
    assert validation is not None
    assert validation.validated_by_founder == date(2026, 12, 2)
    assert validation.validation_url == (
        "https://github.com/murcialito/paso-comun/issues/522#issuecomment-7357413629"
    )
    assert validation.text_hash == ptt.compute_published_type_text_hash()
    raw, pub, normative = _copy(ambito, tmp_path)
    before = _snapshot(pub)
    for key in ptt.PUBLISHED_TYPE_TEXTS:
        texts = {**ptt.PUBLISHED_TYPE_TEXTS, key: ptt.PUBLISHED_TYPE_TEXTS[key] + "!"}
        with monkeypatch.context() as m:
            m.setattr(ptt, "PUBLISHED_TYPE_TEXTS", texts)
            assert ptt.compute_published_type_text_hash() != validation.text_hash
            code, _, err = _publish(raw, pub, normative)
        assert code == 1, key
        assert err.startswith("ERROR: divulgación del tipo: "), err
        assert "distintos de los aprobados" in err
        assert err.rstrip().endswith("; no se ha publicado nada"), err
        assert _snapshot(pub) == before
    with monkeypatch.context() as m:
        m.setattr(ptt, "PUBLISHED_TYPE_TEXT_VALIDATION", None)
        with pytest.raises(ptt.PublishedTypeTextError, match="sin marca"):
            ptt.check_published_type_texts(ptt.PUBLISHED_TYPE_TEXT_VALIDATION)


def _forged(text: str) -> PublishedTypeText:
    """Sintética: salta el `__post_init__` para probar la barrera propia del sink."""
    forged = object.__new__(PublishedTypeText)
    object.__setattr__(forged, "trail_type", None)
    object.__setattr__(forged, "text_class", "sin_dato")
    object.__setattr__(forged, "text", text)
    object.__setattr__(forged, "source", None)
    return forged


def _routes_with(type_text: PublishedTypeText) -> RouteSet:
    routes = with_no_legal_width(build_routes([layer("28043", piece("2804301", WIDE))]))
    return replace(routes, routes=tuple(replace(r, type_text=type_text) for r in routes.routes))


def test_ca4_ultima_barrera_del_sink(tmp_path: Path) -> None:
    """CA4. Dado cualquier texto publicado (y un `PublishedTypeText` fabricado con `object.__new__` con un texto que no es el aprobado, con una referencia catastral, un localizador, un término de `OWNERSHIP_TERMS` o una palabra de `banned_words_in`), cuando se comprueba en el sink, entonces sale `PublishedLayerError` (`vía vp-…: divulgación del tipo: <motivo>`) sin escribir y sin repetir el valor."""
    # Todo texto aprobado pasa la barrera (lo comprueba el sink al publicar los de verdad).
    for text in APPROVED.values():
        assert ptt.public_text_problem(text) is None
    JsonLivestockTrailRouteSink(tmp_path / "bien").publish(
        with_no_legal_width(build_routes([layer("28043", piece("2804301", WIDE))]))
    )
    assert OWNERSHIP_TERMS and BANNED_WORDS
    bad_texts = (
        "Tipo de vía: otro texto.",
        "Tipo de vía: 28043A99109101.",
        "Tipo de vía: ver https://x/?refcat=1.",
        f"Tipo de vía: {OWNERSHIP_TERMS[2]} alguien.",
        f"Tipo de vía: {BANNED_WORDS[2]}.",
    )
    for k, bad in enumerate(bad_texts):
        out = tmp_path / str(k)
        with pytest.raises(PublishedLayerError) as info:
            JsonLivestockTrailRouteSink(out).publish(_routes_with(_forged(bad)))
        message = str(info.value)
        assert re.match(r"vía vp-2804301: divulgación del tipo: \S", message), message
        assert bad not in message
        assert bad.removeprefix("Tipo de vía: ").rstrip(".") not in message
        assert not out.exists() or list(out.iterdir()) == []


def test_ca5_reproducible_y_procedencia_con_la_cita(ambito: Ambito, tmp_path: Path) -> None:
    """CA5. Dado el mismo origen, cuando se publica dos veces, entonces `vias.json` sale idéntico byte a byte y `metodo` sigue en `via_por_cd_vp@1`; el `.procedencia.json` incluye el bloque `divulgacion_tipo` con la cita normativa completa (`citation_payload`: id, norma, artículo, URL, identificador BOE, fecha de consulta, última actualización, licencia, `texto_sha256`) y la marca de los textos."""
    outputs = []
    for run in ("a", "b"):
        out = tmp_path / run
        code = cli.publish_livestock_trail_routes(
            ambito.raw,
            ambito.pub,
            out,
            ign_http_get=NoNetwork(),
            idem_http_get=NoNetwork(),
            normative_dir=CURATED_NORMATIVE,
        )
        assert code == 0
        outputs.append(_snapshot(out))
    assert outputs[0] == outputs[1]
    assert outputs[0]["vias.json"] == (ambito.pub / "vias.json").read_bytes()
    assert ambito.document["metodo"] == "via_por_cd_vp@1"
    block = ambito.sidecar["divulgacion_tipo"]
    assert set(block) == {"metodo", "textos", "cita"}
    assert block["metodo"] == "divulgacion_tipo_via@1"
    validation = ptt.PUBLISHED_TYPE_TEXT_VALIDATION
    assert validation is not None
    assert block["textos"] == {
        "validado_por_fundador": "2026-12-02",
        "url_validacion": validation.validation_url,
        "huella": ptt.compute_published_type_text_hash(),
    }
    citation = _catalog_citation()
    cita = block["cita"]
    for key in (
        "id",
        "norma",
        "articulo",
        "url",
        "identificador",
        "consultado",
        "ultima_actualizacion",
        "licencia",
        "texto_sha256",
        "texto",
    ):
        assert cita[key] == citation[key], key
    assert cita["texto_sha256"] == hashlib.sha256(cita["texto"].encode("utf-8")).hexdigest()


def test_ca6_coherencia_de_cifras_y_sin_varas(ambito: Ambito, tmp_path: Path) -> None:
    """CA6. Coherencia de cifras. (a) Para cada tipo con cifra de la ley (Cañada, Cordel, Vereda), la cifra en metros del texto aprobado es la de la línea literal de `LAW_PHRASES` y esa línea está **entera** en el `texto` de `ley-3-1995-art-04` del catálogo; si la línea falta del catálogo (fixture con el texto cambiado), `publicar-vias` sale con 1 (`ERROR: divulgación del tipo: cita ley-3-1995-art-04: …`). (b) **Solo si el fundador aprueba la opción B de §0**: […]. Con la opción A, el test comprueba que ningún texto publicado contiene «vara»."""
    lines = _catalog_citation()["texto"].split("\n")
    for text_class, ds_tipo in ptt.LAW_FIGURE_CLASSES.items():
        phrase = LAW_PHRASES[ds_tipo]
        assert phrase in lines, ds_tipo
        [law_figure] = re.findall(r"([0-9]+(?:,[0-9]+)?) metros", phrase)
        [text_figure] = re.findall(r"([0-9]+(?:,[0-9]+)?) m\b", APPROVED[text_class])
        assert law_figure == text_figure, ds_tipo
    assert {c: f for c, f in ptt.LAW_FIGURE_CLASSES.items()} == {
        "canada": "Cañada",
        "cordel": "Cordel",
        "vereda": "Vereda",
    }
    # Los textos sin cifra de la ley no llevan ninguna cifra en metros.
    for name, text in APPROVED.items():
        if name not in ptt.LAW_FIGURE_CLASSES:
            assert not re.search(r"[0-9]+(?:,[0-9]+)? m\b", text), name
    # Sintético: la línea del cordel cambiada en el catálogo → falla sin escribir.
    real_text = _catalog_citation()["texto"]
    raw, pub, normative = _copy(ambito, tmp_path)
    _write_catalog(
        normative / "catalogo.json",
        _catalog_with_text(real_text.replace("37,5 metros", "38 metros")),
    )
    before = _snapshot(pub)
    code, _, err = _publish(raw, pub, normative)
    assert code == 1
    assert err.startswith(f"ERROR: divulgación del tipo: cita {CITATION_ID}: "), err
    assert err.rstrip().endswith("; no se ha publicado nada"), err
    assert "38 metros" not in err
    assert _snapshot(pub) == before
    # Opción A: ninguna vara en lo publicado ni en las plantillas.
    for text in (
        _all_strings(ambito.document)
        + list(ptt.PUBLISHED_TYPE_TEXTS.values())
        + _all_strings(ambito.sidecar["divulgacion_tipo"])
    ):
        assert not re.search(r"vara", text, re.I), text


def test_ca7_datos_reales(ambito: Ambito) -> None:
    """CA7 (añadido por el arquitecto). Datos reales. Con la cadena de las fixtures de #404/#469 (`Ambito`), cuando se publica, entonces cada vía de tipo `Vereda` lleva exactamente el texto aprobado de vereda, cada anejo el de lugar asociado, la `Colada-Abrevadero` el suyo, y los recuentos por clase (`canada`, `cordel`, `vereda`, `colada`, `colada_abrevadero`, `lugar_asociado`, `sin_dato`) se fijan en el test con los de la primera ejecución y se anotan en el ADR (hoy en `site/datos/vias.json` del repo: 7 Cañada, 6 Cordel, 26 Vereda, 12 Colada, 1 Colada-Abrevadero, 15 anejos, 0 sin dato)."""
    anejos = {t for t, role in LIVESTOCK_TRAIL_TYPE_ROLE.items() if role == "anejo"}
    counts: Counter[str] = Counter()
    for via in ambito.document["vias"]:
        text = via["divulgacion_tipo"]["texto"]
        if via["tipo"] == "Vereda":
            assert text == APPROVED["vereda"]
        if via["tipo"] in anejos:
            assert text == APPROVED["lugar_asociado"]
        if via["tipo"] == "Colada-Abrevadero":
            assert text == APPROVED["colada_abrevadero"]
        [text_class] = [c for c, t in APPROVED.items() if t == text]
        counts[text_class] += 1
    assert {c: counts[c] for c in APPROVED} == COUNTS
    assert (
        "divulgación del tipo: canada=7 cordel=6 vereda=26 colada=12 colada_abrevadero=1 "
        "lugar_asociado=15 sin_dato=0\n" in ambito.stdout
    )
    adr = next((ROOT / "docs" / "adr").glob("0100-*.md")).read_text(encoding="utf-8")
    assert (
        "canada=7,\n  cordel=6, vereda=26, colada=12, colada_abrevadero=1, lugar_asociado=15, sin_dato=0"
        in adr
    )
    assert "#522" in adr and "PUBLISHED_TYPE_TEXT_VALIDATION" in adr


def test_ca8_sin_catalogo_no_publica(ambito: Ambito, tmp_path: Path) -> None:
    """CA8 (añadido por el arquitecto). Sin catálogo. Dado `curated/normativa/catalogo.json` ausente o no válido, o sin la cita `ley-3-1995-art-04`, cuando se publica, entonces sale con 1 (`ERROR: divulgación del tipo: <motivo>; no se ha publicado nada`), sin escribir y sin repetir valores del fichero."""
    real = normativa_real()
    without = build_catalog(
        real.version, [c for c in real.citations if c.citation_id != CITATION_ID]
    )
    cases = {
        "ausente": None,
        "no_json": "{",
        "huella_rota": "VALOR-SECRETO",
        "sin_cita": without,
    }
    for name, content in cases.items():
        raw, pub, normative = _copy(ambito, tmp_path / name)
        path = normative / "catalogo.json"
        if content is None:
            path.unlink()
        elif isinstance(content, NormativeCatalog):
            _write_catalog(path, content)
        elif content == "{":
            path.write_text(content, encoding="utf-8")
        else:
            data = _load(path)
            data["huella_catalogo"] = content
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        before = _snapshot(pub)
        code, out, err = _publish(raw, pub, normative)
        assert code == 1, (name, out)
        assert err.startswith("ERROR: divulgación del tipo: "), (name, err)
        assert err.rstrip().endswith("; no se ha publicado nada"), (name, err)
        assert "VALOR-SECRETO" not in err
        assert _snapshot(pub) == before, name
    # El mensaje de «sin cita» nombra la cita y el motivo.
    raw, pub, normative = _copy(ambito, tmp_path / "sin_cita_2")
    _write_catalog(normative / "catalogo.json", without)
    _, _, err = _publish(raw, pub, normative)
    assert f"cita {CITATION_ID}: no está en el catálogo normativo" in err


def test_ca9_compatibilidad(ambito: Ambito, tmp_path: Path) -> None:
    """CA9 (añadido por el arquitecto). Compatibilidad. Quitando `divulgacion_tipo` de cada vía y del `.procedencia.json`, el documento es igual al publicado sin esta historia; `validarVias` y `fichaVia` del visor (#405) siguen funcionando sin cambios sobre `site/datos/vias.json` del repo (mismo guion de Node que el CA10 de #469). `test_historia_404` (CA5 claves; CA8 «únicas fechas»: quitar `divulgacion_tipo` y la procedencia) y `test_historia_469` (`_strip` del CA10) se amplían, no se relajan."""
    committed = _load(DATOS / "vias.json")
    sidecar = _load(DATOS / "vias.json.procedencia.json")
    assert all("divulgacion_tipo" in via for via in committed["vias"])
    sidecar.pop("divulgacion_tipo")
    sidecar.pop("estado_juridico", None)  # historia #523: bloque aditivo, lo prueba #523
    sidecar.pop("longitud_eje", None)  # historia #865: bloque aditivo, lo prueba #865
    stripped = dump_compact(_strip(committed)).encode("utf-8")
    assert hashlib.sha256(stripped).hexdigest() == BEFORE_DOCUMENT_SHA256
    side = dump_provenance(sidecar).encode("utf-8")
    assert hashlib.sha256(side).hexdigest() == BEFORE_SIDECAR_SHA256
    assert committed["metodo"] == "via_por_cd_vp@1"
    # Las listas de #404 y #469 se amplían con la clave nueva.
    from tests.acceptance import test_historia_404 as t404

    assert "divulgacion_tipo" in t404.ROUTE_KEYS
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
        assert result["n"] == 79
        assert result["id"] == "vp-2805202"
        # Desde #524 la ficha muestra el texto aprobado de `anchura_legal` del dato.
        assert result["anchura"] == result["texto"]


def test_ca10_fichero_commiteado(ambito: Ambito) -> None:
    """CA10 (añadido por el arquitecto). Fichero commiteado. `site/datos/vias.json` y su `.procedencia.json` se regeneran en la PR con la cadena de las fixtures, y un test comprueba que cada `divulgacion_tipo` es el que da `published_type_text(via["tipo"])` y que la `fuente` es la del catálogo del repo."""
    committed = _load(DATOS / "vias.json")
    sidecar = _load(DATOS / "vias.json.procedencia.json")
    real = normativa_real()
    [citation] = [c for c in real.citations if c.citation_id == CITATION_ID]
    source = PublishedTypeSource.from_citation(citation)
    for via in committed["vias"]:
        expected = published_type_text(via["tipo"], source)
        assert via["divulgacion_tipo"] == {
            "tipo": expected.trail_type,
            "texto": expected.text,
            "fuente": _expected_source() if expected.source else None,
        }, via["id"]
    assert sidecar["divulgacion_tipo"]["cita"] == json.loads(
        json.dumps(
            {k: v for k, v in citation_payload(citation).items()},
            ensure_ascii=False,
        )
    )
    # Mismo contenido que la cadena de las fixtures, salvo las fechas de descarga del repo.
    fixtures = {via["id"]: via["divulgacion_tipo"] for via in ambito.document["vias"]}
    assert {via["id"]: via["divulgacion_tipo"] for via in committed["vias"]} == fixtures
    assert sidecar["divulgacion_tipo"] == ambito.sidecar["divulgacion_tipo"]
