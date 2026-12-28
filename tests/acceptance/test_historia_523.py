"""Historia #523: el estado jurídico de cada vía pecuaria entra en `site/datos/vias.json`.

Cadena de extremo a extremo sobre la caché de las fixtures reales de la IDEM (#36) y el dato
curado real de `curated/vias_pecuarias/` (la de #404/#469: `vias-pecuarias-municipios
--sin-red` → `publicar-capas` → `publicar-vias`). Los casos sintéticos lo dicen en su nombre.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers import route_sink
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.legal_status import (
    legal_status_document,
    legal_status_sidecar,
)
from parcel_intel.adapters.published_layers.route_sink import JsonLivestockTrailRouteSink
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.legal_width import normalize_trail_name, split_idem_section
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.municipal_livestock_trails import livestock_trail_piece_ids
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_legal_status import PublishedLegalStatus
from tests.acceptance.test_historia_404 import Ambito, _load, _snapshot
from tests.acceptance.test_historia_469 import _copy, _idem_municipality, _publish
from tests.adapters.published_layers.test_route_sink import with_no_legal_width
from tests.domain.test_livestock_trail_route import WIDE, layer, piece
from tests.municipal_layer_fixtures import NoNetwork
from tests.site.nodo import _node_json

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "vias_pecuarias"
DATOS = ROOT / "site" / "datos"
INVENTORY_CITATION = "Inventario de vías pecuarias de la Comunidad de Madrid, datos a mayo de 2026"
ITEM_KEYS = {"via", "estado", "texto", "actos"}
ACT_KEYS = {"tipo", "fecha", "cita", "url"}
SIDECAR_KEYS = {"metodo", "textos", "uso", "municipios_con_fichero", "disposiciones"}
DISPOSITION_KEYS = {"boletin", "cita", "origen", "url", "fecha_descarga", "licencia"}
FORBIDDEN_RE = re.compile(r"catastr|titular|propietari|refcat|referencia_catastral", re.I)
NO_DATA = "Sin datos de estado jurídico"
CURATED_ROUTES = {
    "vp-2804303": ("Vereda de la Mesa", "antecedente_sin_deslinde_aprobado"),
    "vp-2818001": ("Vereda del Cañuelo", "deslindada"),
    "vp-2818002": ("Vereda de San José", "deslindada"),
    "vp-2818003-1": ("Vereda de las Asperillas", "deslinde_sin_tramo_asignado"),
    "vp-2818003-2": ("Vereda de las Asperillas", "deslinde_sin_tramo_asignado"),
}
# Historia #618: Chinchón (28052) y Villaconejos (28170) curados con la orden del BOE de su
# `anchuras.json`. Las vías de la orden que no casan por nombre con la IDEM (ADR 0082 §5)
# siguen sin datos y son las únicas huérfanas.
CLASSIFIED = "clasificada_sin_deslinde_localizado"
CURATED_ROUTES.update(
    {
        "vp-2805202": ("Cordel llamado de la Julia", CLASSIFIED),
        "vp-2805203-1": ("Vereda de la Blanca", CLASSIFIED),
        "vp-2805203-2": ("Vereda de la Blanca", CLASSIFIED),
        "vp-2805204": ("Vereda de la Carcabilla y Mojón Alto", CLASSIFIED),
        "vp-2805206": ("Vereda del Rosario, Rostro de Valquegigoso y Valladares", CLASSIFIED),
        "vp-2805207": ("Vereda de la Cuesta del Gramoso", CLASSIFIED),
        "vp-2805208": ("Vereda de Valdelazarza", CLASSIFIED),
        "vp-2805209": ("Colada del Puente de Tablas o del Quiñón", CLASSIFIED),
        "vp-2805210": ("Colada del Serranillo", CLASSIFIED),
        "vp-2817001": ("Vereda del Raso", CLASSIFIED),
        "vp-2817002": ("Vereda del Rosario", CLASSIFIED),
    }
)
UNMATCHED_CURATED = {("28052", "canada galiana"), ("28052", "vereda de molincaldo")}
# Historia #630: Aranjuez (28013) curado con el inventario de la Comunidad de Madrid. Sus 12
# vías con deslinde total de 1944 salen `deslindada` y 2801309, `deslinde_sin_tramo_asignado`.
# Sus 6 anejos (280130A–F) no son vías: salen `sin_datos` como anejos (no en `CURATED_ROUTES`).
CURATED_ROUTES.update(
    {
        "vp-2801301": ("Cordel de Titulcia o de la Senda Galiana", "deslindada"),
        "vp-2801302": ("Colada de la Casa Blanca", "deslindada"),
        "vp-2801303": ("Colada de la Barca Vieja de Añover", "deslindada"),
        "vp-2801304": ("Colada de la Isla Chamula o de Mazarabuzaque", "deslindada"),
        "vp-2801305": ("Colada de Toledo", "deslindada"),
        "vp-2801306": ("Vereda de Mora", "deslindada"),
        "vp-2801307": ("Vereda de Ontígola", "deslindada"),
        "vp-2801308": ("Vereda de Colmenar", "deslindada"),
        "vp-2801309": (
            "Vereda del Vadillo de los Pastores o del Puente de Valdelascasas",
            "deslindada",
        ),
        "vp-2801310": ("Vereda de Fuente de la Reina al Puente de Francisquete", "deslindada"),
        "vp-2801311": ("Colada de Cañete", "deslindada"),
        "vp-2801312": ("Colada del Regajal", "deslindada"),
        "vp-2801313": ("Colada de la Barca de Requena", "deslindada"),
    }
)
# #794 (ADR 0139): la vía de 28180 con la clasificación anulada no tiene tramo en la IDEM.
UNMATCHED_CURATED = {
    ("28052", "canada galiana"),
    ("28052", "vereda de molincaldo"),
    ("28180", "colada toledana"),
}
CURATED_MUNICIPALITIES = ("28013", "28043", "28052", "28170", "28180")
COUNTS = {
    "deslindada": 15,
    "deslinde_sin_tramo_asignado": 2,
    CLASSIFIED: 11,
    "antecedente_sin_deslinde_aprobado": 1,
    "sin_datos": 38,
}
SUMMARY = (
    "estado jurídico: deslindada=15 deslinde_sin_tramo_asignado=2 deslinde_en_tramitacion=0 "
    "clasificada_sin_deslinde_localizado=11 sin_clasificacion_vigente_localizada=0 "
    "antecedente_sin_deslinde_aprobado=1 referencia_clasificacion_bocm=0 sin_datos=38 "
    "(municipios con fichero: 28013, 28043, 28052, 28170, 28180)\n"
)


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h523"))


def _statuses() -> dict[str, dict[str, Any]]:
    return {
        path.parent.name: _load(path) for path in sorted(CURATED.glob("*/estado_juridico.json"))
    }


def _widths() -> dict[str, dict[str, Any]]:
    return {path.parent.name: _load(path) for path in sorted(CURATED.glob("*/anchuras.json"))}


def _bopm_citation(identifier: str) -> str:
    _, stamp, page = identifier.split("-")
    return f"BOPM de {int(stamp[6:])}-{stamp[4:6]}-{stamp[:4]}, p. {page.removeprefix('p')}"


def _historic_findings() -> dict[str, dict[str, Any]]:
    """Hallazgos del BOCM histórico (#810), por id, de `curated/bocm_historico/`."""
    path = CURATED.parent / "bocm_historico" / "hallazgos.json"
    data = _load(path)
    return {item["id"]: item for item in data["hallazgos"]}


def _curated_acts(code: str, name: str) -> list[dict[str, Any]]:
    """Los actos curados de la vía `name` en el municipio `code`, en la forma publicada."""
    data = _statuses()[code]
    orders = {o["id"]: o for o in _widths().get(code, {}).get("ordenes", [])}
    dispositions = {d["id"]: d for d in data["disposiciones"]}
    [trail] = [v for v in data["vias"] if normalize_trail_name(v["nombre"]) == name]
    result = []
    for act in trail["actos"]:
        ident = act["disposicion"]
        if dispositions.get(ident, {}).get("origen") == "inventario_comunidad":
            # Desde #630 (Aranjuez): un acto de inventario cita la hoja, sin boletín.
            url, fecha, cita = dispositions[ident]["url"], act["fecha"], INVENTORY_CITATION
        elif dispositions.get(ident, {}).get("origen") == "bocm_historico":
            # Desde #810: el acto cita el hallazgo revisado del BOCM histórico (boletín y página).
            finding = _historic_findings()[ident]
            day = finding["boletin"].split("-")[1]  # bocm-AAAAMMDD-n
            fecha = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            cita = pls.LEGAL_STATUS_BOCM_HISTORIC_CITATION.format(
                fecha=f"{day[6:]}-{day[4:6]}-{day[:4]}", pagina=finding["pagina"]
            )
            url = finding["url"]
        elif act["tipo"] == "clasificacion":
            order = orders[ident]
            url, fecha, cita = order["url_ficha"], order["fecha_orden"], ident
        else:
            url, fecha = dispositions[ident]["url"], act["fecha"]
            cita = _bopm_citation(ident) if ident.startswith("BOPM-") else ident
        result.append({"tipo": act["tipo"], "fecha": fecha, "cita": cita, "url": url})
    return result


def _items(document: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    return {via["id"]: via["estado_juridico"] for via in document["vias"]}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _fails(
    raw: Path, pub: Path, curated: Path, prefix: str, forbidden: tuple[str, ...] = ()
) -> str:
    before = _snapshot(pub)
    code, out, err = _publish(raw, pub, curated)
    assert code == 1, out
    assert err.startswith(prefix), err
    assert err.rstrip().endswith("; no se ha publicado nada"), err
    for value in forbidden:
        assert value not in err, value
    assert _snapshot(pub) == before
    return err


# --- Criterios ----------------------------------------------------------------------------


def test_ca1_via_con_estado_curado_lleva_estado_texto_y_actos(ambito: Ambito) -> None:
    """CA1. Dada una vía con estado curado, cuando se publica `vias.json`, entonces la vía lleva `estado_juridico` (un elemento por estado, con `estado`, texto aprobado y `actos` con tipo, fecha, cita y URL)."""
    assert ambito.code == 0, ambito.stderr
    items = _items(ambito.document)
    cd_muni = _idem_municipality(ambito)
    for route_id, (name, state) in CURATED_ROUTES.items():
        [item] = items[route_id]
        assert set(item) == ITEM_KEYS
        assert (item["via"], item["estado"]) == (name, state)
        assert item["actos"]
        for act in item["actos"]:
            assert set(act) == ACT_KEYS
            assert act["url"].startswith("https://")
        code = cd_muni[route_id.removeprefix("vp-").replace("-", ",")]
        curated = _curated_acts(code, normalize_trail_name(name))

        def key(act: dict[str, Any]) -> str:
            return json.dumps(act, sort_keys=True)

        assert sorted(item["actos"], key=key) == sorted(curated, key=key)
        # El texto es el aprobado de su estado, con los actos del dato curado.
        assert item["texto"] == pls.public_legal_status_text(
            state,  # type: ignore[arg-type]
            _domain_acts(code, name),
        )


def _domain_acts(code: str, name: str) -> list[Any]:
    """Los `LegalAct` resueltos del dato curado real, para recalcular el texto aprobado."""
    from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
    from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
    from parcel_intel.application.associate_legal_statuses import AssociateLegalStatusesUseCase

    loaded = AssociateLegalStatusesUseCase(
        CuratedLegalStatusCatalog(CURATED, CURATED.parent / "bocm_historico"),
        CuratedLegalWidthCatalog(CURATED),
    ).load_statuses(code)
    assert isinstance(loaded, tuple)
    [status] = [s for s in loaded if normalize_trail_name(s.name) == normalize_trail_name(name)]
    return list(status.acts)


def test_ca2_sin_fichero_sin_pareja_anejo_o_fuera_del_ambito_sin_datos(ambito: Ambito) -> None:
    """CA2. Dada una vía sin fichero curado, sin pareja exacta, anejo o fuera del ámbito, cuando se publica, entonces lleva «Sin datos de estado jurídico» y no se infiere nada."""
    cd_muni = _idem_municipality(ambito)
    types = {p.source.trail_code: p.source.trail_type for la in ambito.layers for p in la.trails}
    by_kind: Counter[str] = Counter()
    for via in ambito.document["vias"]:
        if via["id"] in CURATED_ROUTES:
            continue
        name = split_idem_section(via["nombre"], via["codigo_via"])[0].strip()
        assert via["estado_juridico"] == [
            {"via": name, "estado": "sin_datos", "texto": NO_DATA, "actos": []}
        ], via["id"]
        code = cd_muni[via["codigo_via"]]
        if code not in HITO_MUNICIPALITY_CODES:
            by_kind["fuera"] += 1
        elif types[via["codigo_via"]] in ("Descansadero", "Abrevadero-Descansadero", "Abrevadero"):
            by_kind["anejo"] += 1
        elif code in CURATED_MUNICIPALITIES:
            by_kind["sin_pareja"] += 1
        else:
            by_kind["sin_fichero"] += 1
    # Desde #630 los siete municipios con vías tienen fichero curado: «sin fichero» queda vacío
    # (no hay municipio del ámbito sin fichero); fuera, anejo y sin pareja siguen en los datos.
    assert set(by_kind) == {"fuera", "anejo", "sin_pareja"}, by_kind
    assert sum(by_kind.values()) == COUNTS["sin_datos"]


def test_ca3_fichero_curado_no_valido_o_estado_sin_texto_sale_con_1(
    ambito: Ambito, tmp_path: Path
) -> None:
    """CA3. Dado un fichero curado no válido en un municipio del ámbito o un estado sin texto aprobado, cuando se publica, entonces sale con 1 sin escribir (`ERROR <ine>: estado jurídico: <motivo>`, sin repetir valores)."""
    raw, pub, curated = _copy(ambito, tmp_path / "invalido")
    path = curated / "28180" / "estado_juridico.json"
    data = _load(path)
    data["vias"][0]["actos"][1]["tipo"] = "TIPO-INVENTADO"
    _write(path, data)
    _fails(raw, pub, curated, "ERROR 28180: estado jurídico: ", ("TIPO-INVENTADO",))
    # Estado sin texto aprobado: lo cubre CA8 b con el mensaje completo.
    raw, pub, curated = _copy(ambito, tmp_path / "sin_texto")
    _partial_without_resolution(curated)
    _fails(raw, pub, curated, "ERROR 28180: estado jurídico: estado deslinde_sin_tramo_asignado")


def test_ca4_procedencia_con_las_disposiciones_citadas_y_el_aviso(ambito: Ambito) -> None:
    """CA4. Dado el `.procedencia.json`, entonces lleva el bloque `estado_juridico` con las disposiciones citadas (boletín, URL, fecha de descarga, licencia literal) y el aviso de uso."""
    block = ambito.sidecar["estado_juridico"]
    # Desde #630 (Aranjuez) el bloque lleva también `textos_inventario` (#618) y, desde #810,
    # `textos_bocm_historico`.
    assert set(block) == SIDECAR_KEYS | {"textos_inventario", "textos_bocm_historico"}
    assert block["metodo"] == "estado_juridico_por_tramo_idem@1"
    assert block["uso"] == pls.LEGAL_STATUS_USE_NOTICE
    assert block["municipios_con_fichero"] == list(CURATED_MUNICIPALITIES)
    assert block["textos"] == {
        "validado_por_fundador": pls.LEGAL_STATUS_TEXT_VALIDATION.validated_by_founder.isoformat(),
        "url": pls.LEGAL_STATUS_TEXT_VALIDATION.validation_url,
        "huella": pls.compute_legal_status_text_hash(),
    }
    curated = {d["id"]: d for data in _statuses().values() for d in data["disposiciones"]}
    orders = {o["id"]: o for data in _widths().values() for o in data["ordenes"]}
    for disposition in block["disposiciones"]:
        if disposition["origen"] == "inventario_comunidad":
            # Su forma la fijan los tests de #618 (CA6); aquí, solo que cita la hoja.
            assert disposition["cita"] == INVENTORY_CITATION
            continue
        assert set(disposition) == DISPOSITION_KEYS
        cita = disposition["cita"]
        if cita.startswith("BOCM de "):
            # Desde #810: hallazgo revisado del BOCM histórico; su ficha cita boletín y página.
            historic = [d for d in curated.values() if d.get("origen") == "bocm_historico"]
            assert disposition["url"] in {f["url"] for f in _historic_findings().values()}
            assert disposition["licencia"] in {d["licencia"] for d in historic}
            assert disposition["fecha_descarga"] in {d["fecha_descarga"] for d in historic}
            continue
        source = orders.get(cita) or next(
            (
                d
                for i, d in curated.items()
                if cita in (i, _bopm_citation(i) if i.startswith("BOPM-") else i)
            ),
            None,
        )
        assert source is not None, cita
        assert disposition["licencia"] == source["licencia"]
        assert disposition["fecha_descarga"] == source["fecha_descarga"]
        assert disposition["url"] in (source.get("url"), source.get("url_ficha"))
    # #618: más las órdenes del BOE de Chinchón y Villaconejos (10 disposiciones).
    boletines = [
        d["boletin"]
        for d in block["disposiciones"]
        if "boletin" in d and not d["cita"].startswith("BOCM de ")  # (#810: aparte)
    ]
    assert Counter(boletines) == {"BOCM": 5, "BOE": 4, "BOPM": 1}
    assert SUMMARY in ambito.stdout


def test_ca5_reproducible_y_metodo_sin_cambiar(ambito: Ambito, tmp_path: Path) -> None:
    """CA5. Dada la misma entrada, cuando se publica dos veces, entonces el resultado es idéntico byte a byte y `metodo` sigue en `via_por_cd_vp@1`."""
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
    assert ambito.document["metodo"] == "via_por_cd_vp@1"
    assert ambito.sidecar["metodo"] == "via_por_cd_vp@1"


def _all_strings(value: object) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [k, *_all_strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in _all_strings(v)]
    return [value] if isinstance(value, str) else []


def test_ca6_sin_titularidad_referencias_ni_palabras_vetadas(ambito: Ambito) -> None:
    """CA6. Dado cualquier texto o acto publicado, entonces no hay titularidad, referencias catastrales ni palabras vetadas."""
    texts = _all_strings([v["estado_juridico"] for v in ambito.document["vias"]])
    texts += _all_strings(ambito.sidecar["estado_juridico"])
    for text in texts:
        assert not FORBIDDEN_RE.search(text), text
        assert not CADASTRAL_REFERENCE_RE.search(text), text
        assert not PARCEL_LOCATOR_RE.search(text), text
        assert not banned_words_in(text), text
        assert not any(term in text.casefold() for term in OWNERSHIP_TERMS), text
        assert not re.search(r"\bno\s+exist", text, re.I), text
    # Nunca el tramo descrito del dato curado ni el CD_MUNI.
    described = {
        act["tramo_descrito"]
        for data in _statuses().values()
        for v in data["vias"]
        for act in v["actos"]
        if "tramo_descrito" in act
    }
    joined = json.dumps(ambito.document, ensure_ascii=False)
    assert described and not any(d in joined for d in described)


def test_ca7_datos_reales(ambito: Ambito) -> None:
    """CA7. Datos reales. Dado el dato curado del repo (`curated/vias_pecuarias/`) y la caché de las fixtures de #36 (la cadena `Ambito` de #404/#469), cuando se publica, entonces: «Vereda del Cañuelo» y «Vereda de San José» (28180) salen `deslindada` con el texto «Vía deslindada (resolución de …)» y sus actos; «Vereda de las Asperillas» (28180) sale `deslinde_sin_tramo_asignado` con «Vía con deslinde de una parte (resolución de …); tramo no localizado en las fuentes consultadas»; «Vereda de la Mesa» (28043) sale `antecedente_sin_deslinde_aprobado` con «acuerdo municipal de deslindar (aaaa); sin deslinde aprobado localizado»; y toda vía cuyo `CD_MUNI` no es 28043 ni 28180, o que en esos municipios no casa, sale con un único elemento `sin_datos`. Los recuentos por estado se fijan en el test con los valores que dé la primera ejecución y se anotan en el ADR (lección de #469: el caso no trivial con datos reales, no solo el vacío). Si una vía curada no casa por nombre, el test lo dice con el nombre normalizado (el dato curado es público) y no se relaja."""
    items = _items(ambito.document)
    cd_muni = _idem_municipality(ambito)
    counts = Counter(item["estado"] for group in items.values() for item in group)
    assert dict(counts) == COUNTS
    assert all(len(group) == 1 for group in items.values())
    delimited = "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22)"
    for route_id in ("vp-2818001", "vp-2818002"):
        [item] = items[route_id]
        assert item["texto"] == delimited
        assert [a["cita"] for a in item["actos"]] == [
            "BOE-A-1969-49149",
            "BOCM-20100826-21",
            "BOCM-20120726-25",
            "BOCM-20130417-22",
        ]
    for route_id in ("vp-2818003-1", "vp-2818003-2"):
        [item] = items[route_id]
        assert item["texto"] == (
            "Vía con deslinde de una parte (resolución de 3-12-2010, BOCM-20110114-14); tramo no "
            "localizado en las fuentes consultadas"
        )
        assert [a["cita"] for a in item["actos"]] == [
            "BOE-A-1974-44786",
            "BOCM-20100420-5",
            "BOCM-20110114-14",
        ]
    [mesa] = items["vp-2804303"]
    assert (
        mesa["texto"] == "acuerdo municipal de deslindar (1913); sin deslinde aprobado localizado"
    )
    assert mesa["actos"] == [
        {
            "tipo": "antecedente_acuerdo_municipal",
            "fecha": "1913-02-04",
            "cita": "BOPM de 31-05-1913, p. 3",
            "url": "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/media/group/1109449.do",
        }
    ]
    # #618: las de Chinchón y Villaconejos, el texto fijo de #399 con la orden del BOE.
    for route_id, (_, state) in CURATED_ROUTES.items():
        if state == CLASSIFIED:
            [item] = items[route_id]
            assert item["texto"] == pls.LEGAL_STATUS_CLASSIFIED
            order = "BOE-A-1972-46448" if route_id.startswith("vp-28170") else "BOE-A-1974-44784"
            assert [a["cita"] for a in item["actos"]] == [order]
    # Toda vía curada casa salvo las dos de Chinchón que no casan por nombre (#618, ADR 0082
    # §5); si no, el nombre normalizado lo dice.
    published_names = {
        (cd_muni[v["codigo_via"]], normalize_trail_name(v["estado_juridico"][0]["via"]))
        for v in ambito.document["vias"]
        if v["estado_juridico"][0]["estado"] != "sin_datos"
    }
    for code, data in _statuses().items():
        for trail in data["vias"]:
            key = (code, normalize_trail_name(trail["nombre"]))
            if key in UNMATCHED_CURATED:
                assert key not in published_names, key
                continue
            assert key in published_names, f"vía curada sin casar: {key[1]} ({code})"
    for via in ambito.document["vias"]:
        if via["id"] not in CURATED_ROUTES:
            assert [i["estado"] for i in via["estado_juridico"]] == ["sin_datos"], via["id"]


def _partial_without_resolution(curated: Path) -> None:
    """Sintética: «Vereda de las Asperillas» sin su resolución aprobada (solo la información
    pública sin tramo asignado) → `deslinde_sin_tramo_asignado` sin texto aprobado."""
    path = curated / "28180" / "estado_juridico.json"
    data = _load(path)
    for trail in data["vias"]:
        if trail["nombre"] == "Vereda de las Asperillas":
            trail["actos"] = [a for a in trail["actos"] if a["tipo"] != "deslinde_aprobado"]
    data["disposiciones"] = [d for d in data["disposiciones"] if d["id"] != "BOCM-20110114-14"]
    _write(path, data)


def test_ca8_casos_de_borde_del_todo_o_nada(
    ambito: Ambito, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. Casos de borde del todo o nada. Cada uno sale con 1, sin escribir ni `vias.json` ni su procedencia, y el mensaje no repite el valor del fichero: (a) `estado_juridico.json` no válido en un municipio del ámbito **cuyas vías no toca ninguna** (también falla, como #469 con `anchuras.json`); (b) un estado `deslinde_sin_tramo_asignado` sin resolución aprobada (`ERROR 28180: estado jurídico: …pide el texto al fundador`); (c) una `clasificacion` que cita una orden ausente de `anchuras.json` (el motivo lleva la ubicación del fichero vía `LegalStatusCatalogPort.location`, como #390); (d) un `DS_TIPO` desconocido en un tramo del ámbito con `estado_juridico.json` (`un tramo de la IDEM tiene un DS_TIPO desconocido`); (e) una huella de textos que no casa (monkeypatch de `LEGAL_STATUS_TEXTS`): `ERROR: estado jurídico: …` sin municipio. Un `DS_TIPO` desconocido fuera del ámbito **no** falla y sale `sin_datos`."""
    # (a) 28157 (Valdelaguna): ninguna vía con su CD_MUNI usa su fichero.
    raw, pub, curated = _copy(ambito, tmp_path / "a")
    (curated / "28157").mkdir()
    (curated / "28157" / "estado_juridico.json").write_text('{"municipio": "VALOR-RARO"', "utf-8")
    _fails(raw, pub, curated, "ERROR 28157: estado jurídico: ", ("VALOR-RARO",))
    # (b) deslinde sin tramo asignado sin resolución.
    raw, pub, curated = _copy(ambito, tmp_path / "b")
    _partial_without_resolution(curated)
    err = _fails(raw, pub, curated, "ERROR 28180: estado jurídico: ")
    assert "pide el texto al fundador" in err
    # (c) una clasificación que cita una orden que no está en anchuras.json.
    raw, pub, curated = _copy(ambito, tmp_path / "c")
    path = curated / "28180" / "estado_juridico.json"
    data = _load(path)
    data["vias"][0]["actos"][0]["disposicion"] = "BOE-A-1999-99999"
    _write(path, data)
    err = _fails(raw, pub, curated, "ERROR 28180: estado jurídico: ", ("BOE-A-1999-99999",))
    assert f"{curated / '28180' / 'estado_juridico.json'}: " in err
    # (d) DS_TIPO desconocido en un tramo de 28043 (con estado_juridico.json y sin anchuras.json,
    # así la anchura no falla antes).
    raw, pub, curated = _copy(ambito, tmp_path / "d")
    layers = _retyped(ambito, pub, "28043", "Tipo-Inventado")
    monkeypatch.setattr(cli, "build_municipal_layers", lambda *a, **k: layers)
    err = _fails(raw, pub, curated, "ERROR 28043: estado jurídico: ", ("Tipo-Inventado",))
    assert "un tramo de la IDEM tiene un DS_TIPO desconocido" in err
    monkeypatch.undo()
    # (e) huella de los textos distinta.
    raw, pub, curated = _copy(ambito, tmp_path / "e")
    texts = {**pls.LEGAL_STATUS_TEXTS, "LEGAL_STATUS_NO_DATA": NO_DATA + "!"}
    with monkeypatch.context() as m:
        m.setattr(pls, "LEGAL_STATUS_TEXTS", texts)
        err = _fails(raw, pub, curated, "ERROR: estado jurídico: ")
    assert pls.REASON_TEXTS_NOT_APPROVED in err
    # Fuera del ámbito con un DS_TIPO desconocido: sin datos, sin fallo.
    raw, pub, curated = _copy(ambito, tmp_path / "fuera")
    layers = _retyped(ambito, pub, "28132", "Tipo-Inventado")
    monkeypatch.setattr(cli, "build_municipal_layers", lambda *a, **k: layers)
    code, _, err = _publish(raw, pub, curated)
    assert code == 0, err
    outside = [v for v in _load(pub / "vias.json")["vias"] if v["tipo"] == "Tipo-Inventado"]
    assert outside
    for via in outside:
        assert [i["estado"] for i in via["estado_juridico"]] == ["sin_datos"]


def _retyped(ambito: Ambito, pub: Path, cd_muni: str, new_type: str) -> tuple[Any, ...]:
    """Sintética: cambia el DS_TIPO de los tramos con ese CD_MUNI en las capas y en lo
    publicado (para que la comprobación de #404 siga casando)."""
    changed: set[tuple[str, str]] = set()
    layers = []
    for la in ambito.layers:
        trails = []
        ids = livestock_trail_piece_ids(la.trails)
        for p, piece_id in zip(la.trails, ids, strict=True):
            if p.source.municipality_code == cd_muni:
                p = replace(p, source=replace(p.source, trail_type=new_type))
                changed.add((la.municipality.ine_code, piece_id))
            trails.append(p)
        layers.append(replace(la, trails=tuple(trails)))
    assert changed, cd_muni
    for ine in {ine for ine, _ in changed}:
        path = pub / "vias_pecuarias" / f"{ine}.geojson"
        document = _load(path)
        for feature in document["features"]:
            if (ine, feature["id"]) in changed:
                feature["properties"]["tipo"] = new_type
        _write(path, document)
    return tuple(layers)


NODE_GUION = (
    'import { readFileSync } from "node:fs";'
    'import { CONFIG } from "./config.js";'
    'import { validarVias, fichaVia } from "./controlador.js";'
    "const json = JSON.parse(readFileSync(0, 'utf8'));"
    "const v = validarVias(json, CONFIG);"
    "const via = v.porTrozo.get('28180|2818001');"
    "const f = fichaVia(via, [{ ine: '28180', nombre: 'Villarejo de Salvanés' }], v.aviso, CONFIG);"
    "console.log(JSON.stringify({ n: v.porTrozo.size, id: f.id }));"
)


def test_ca9_compatibilidad(ambito: Ambito, tmp_path: Path) -> None:
    """CA9. Compatibilidad. Sin ningún fichero curado (directorio vacío) el resultado es el de antes más la clave: quitando `estado_juridico` de cada vía y del `.procedencia.json`, el documento es igual al publicado con el dato curado del repo sin esa clave. `validarVias` y `fichaVia` del visor (#405) siguen funcionando sin cambios sobre las fixtures y sobre `site/datos/vias.json` del repo (mismo guion de Node que el CA10 de #469)."""

    def strip(document: dict[str, Any]) -> dict[str, Any]:
        clone: dict[str, Any] = json.loads(json.dumps(document))
        for via in clone.get("vias", []):
            via.pop("estado_juridico")
        clone.pop("estado_juridico", None)
        return clone

    # Sin ningún estado_juridico.json (la anchura sigue con su dato): lo demás, igual.
    raw, pub, curated = _copy(ambito, tmp_path / "sin_estado")
    for path in curated.glob("*/estado_juridico.json"):
        path.unlink()
    code, out, err = _publish(raw, pub, curated)
    assert code == 0, err
    document = _load(pub / "vias.json")
    sidecar = _load(pub / "vias.json.procedencia.json")
    assert strip(document) == strip(ambito.document)
    assert strip(sidecar) == strip(ambito.sidecar)
    assert {i["estado"] for g in _items(document).values() for i in g} == {"sin_datos"}
    assert sidecar["estado_juridico"]["disposiciones"] == []
    assert sidecar["estado_juridico"]["municipios_con_fichero"] == []
    assert "sin_datos=67 (municipios con fichero: ninguno)\n" in out
    # Directorio vacío del todo: también publica, con todo «sin datos».
    raw, pub, curated = _copy(ambito, tmp_path / "vacio")
    shutil.rmtree(curated)
    curated.mkdir()
    code, _, err = _publish(raw, pub, curated)
    assert code == 0, err
    empty = _load(pub / "vias.json")
    assert {i["texto"] for g in _items(empty).values() for i in g} == {NO_DATA}
    # El visor de #405, sin cambios.
    for name, text in (
        ("fixtures", (ambito.pub / "vias.json").read_text(encoding="utf-8")),
        ("repo", (DATOS / "vias.json").read_text(encoding="utf-8")),
    ):
        result = _node_json(tmp_path / name, NODE_GUION, text)
        assert isinstance(result, dict)
        assert result == {
            "n": sum(len(v["trozos"]) for v in json.loads(text)["vias"]),
            "id": "vp-2818001",
        }


def test_ca10_fichero_commiteado_coherente_con_curated(ambito: Ambito) -> None:
    """CA10. Fichero commiteado. `site/datos/vias.json` y su `.procedencia.json` del repo se regeneran con la cadena de las fixtures (como en #469) y un test comprueba que cada `estado_juridico` es coherente con `curated/vias_pecuarias/` (cada acto citado existe en el fichero curado del `CD_MUNI` de la vía con la misma cita, fecha y URL) y que las `disposiciones` del `.procedencia.json` son exactamente las citadas."""
    document = _load(DATOS / "vias.json")
    sidecar = _load(DATOS / "vias.json.procedencia.json")
    cd_muni = _idem_municipality(ambito)
    cited: set[tuple[str, str]] = set()
    for via in document["vias"]:
        [item] = via["estado_juridico"]
        assert set(item) == ITEM_KEYS
        if item["estado"] == "sin_datos":
            assert item == {
                "via": split_idem_section(via["nombre"], via["codigo_via"])[0].strip(),
                "estado": "sin_datos",
                "texto": NO_DATA,
                "actos": [],
            }
            continue
        code = cd_muni[via["codigo_via"]]
        curated = _curated_acts(code, normalize_trail_name(item["via"]))
        for act in item["actos"]:
            assert act in curated, (via["id"], act)
            cited.add((act["cita"], act["url"]))
    block = sidecar["estado_juridico"]
    assert {(d["cita"], d["url"]) for d in block["disposiciones"]} == cited
    assert len(block["disposiciones"]) == len(cited)
    assert block["municipios_con_fichero"] == sorted(_statuses())
    assert block["textos"]["huella"] == pls.compute_legal_status_text_hash()
    # Coincide con la cadena de las fixtures en lo que toca a #523.
    assert _items(ambito.document).items() <= _items(document).items()
    assert block == ambito.sidecar["estado_juridico"]


def _routes() -> RouteSet:
    return with_no_legal_width(build_routes([layer("28043", piece("2804301", WIDE))]))


def _forged(via: str, text: str, state: str = "sin_datos") -> tuple[PublishedLegalStatus, ...]:
    """Sintética: salta los constructores para probar la barrera propia del sink."""
    forged = object.__new__(PublishedLegalStatus)
    object.__setattr__(forged, "trail_name", via)
    object.__setattr__(forged, "state", state)
    object.__setattr__(forged, "text", text)
    object.__setattr__(forged, "acts", ())
    return (forged,)


def test_ca11_ultima_barrera_del_sink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA11. Última barrera del sink. Dado un `RouteSet` con una vía sin `estado_juridico`, una clave fuera de la lista blanca de un elemento, de un acto o del bloque de procedencia, o un elemento fabricado (`object.__new__`, lección de #469) con un texto que no es el aprobado de su estado, con «no existe», una referencia catastral, un localizador, un término de `OWNERSHIP_TERMS` o una palabra de `BANNED_WORDS`, el sink sale con `PublishedLayerError` nombrando la vía (`vía vp-…: estado jurídico: <motivo>`), sin escribir y sin repetir el valor."""

    def fails(routes: RouteSet, needle: str, forbidden: str | None = None) -> None:
        out = tmp_path / str(len(list(tmp_path.iterdir())))
        with pytest.raises(PublishedLayerError) as info:
            JsonLivestockTrailRouteSink(out).publish(routes)
        assert needle in str(info.value), str(info.value)
        if forbidden:
            assert forbidden not in str(info.value)
        assert not out.exists() or list(out.iterdir()) == []

    good = _routes()
    JsonLivestockTrailRouteSink(tmp_path / "bien").publish(good)

    def with_status(items: tuple[PublishedLegalStatus, ...] | None) -> RouteSet:
        return replace(good, routes=tuple(replace(r, legal_status=items) for r in good.routes))

    fails(with_status(None), "vía vp-2804301: sin estado jurídico")
    fails(with_status(()), "vía vp-2804301: sin estado jurídico")
    # Claves fuera de la lista blanca: el elemento, el acto y el bloque de procedencia.
    original = legal_status_document
    with monkeypatch.context() as m:
        m.setattr(
            route_sink,
            "legal_status_document",
            lambda items: [{**d, "extra": 1} for d in original(items)],
        )
        fails(good, "vía vp-2804301: estado jurídico: claves de un elemento")
    with monkeypatch.context() as m:
        m.setattr(
            route_sink,
            "legal_status_document",
            lambda items: [{**d, "actos": [{"extra": 1}]} for d in original(items)],
        )
        fails(good, "vía vp-2804301: estado jurídico: claves de un acto")
    original_sidecar = legal_status_sidecar
    with monkeypatch.context() as m:
        m.setattr(route_sink, "legal_status_sidecar", lambda n: {**original_sidecar(n), "x": 1})
        fails(good, "claves del bloque estado_juridico")
    with monkeypatch.context() as m:
        m.setattr(
            route_sink,
            "legal_status_sidecar",
            lambda n: {**original_sidecar(n), "disposiciones": [{"extra": 1}]},
        )
        fails(good, "claves de una disposición citada")
    # Elementos fabricados: la barrera del dominio, sin repetir el valor.
    for via, text in (
        ("Vereda Sintética", "Vía sin datos de estado"),  # no es el aprobado
        ("Vereda que no existe", NO_DATA),
        ("Vereda 28043A09100101", NO_DATA),
        ("Vereda a nombre de alguien", NO_DATA),
        ("Vereda usurpación", NO_DATA),
    ):
        fails(with_status(_forged(via, text)), "vía vp-2804301: estado jurídico: ", via)
    # La barrera propia del sink, aunque la del dominio no estuviera: localizador y término.
    with monkeypatch.context() as m:
        m.setattr(route_sink, "check_published_legal_status", lambda item: None)
        vetada = "vía vp-2804301: estado jurídico con una palabra vetada"
        forma = "vía vp-2804301: estado jurídico con algo con forma de referencia o localizador"
        for via, needle in (
            ("Vereda https://x/?parcela=1", forma),
            ("Vereda 28043A09100101", forma),
            ("Vereda del dueño", vetada),
            ("Vereda ilegal", vetada),
        ):
            fails(with_status(_forged(via, NO_DATA)), needle, via)
