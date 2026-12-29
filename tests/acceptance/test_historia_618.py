"""Tests de aceptación de la historia #618: el inventario de vías pecuarias de la Comunidad de
Madrid como fuente de actos del estado jurídico (ADR 0113), y el estado jurídico curado de
Chinchón (28052) y Villaconejos (28170) con la orden del BOE de su `anchuras.json`.

Todo sin red: la caché cruda de las fixtures de #36 (`real_layers`, la cadena `Ambito` de
#404/#469 y la de `publicar-discrepancias` de #399) y la hoja del inventario de #604
(`tests/fixtures/inventario_vp_2023/inventario_vp_mayo_2026.xlsx`, leída con la stdlib).
El fichero de Aranjuez (28013) es **sintético** (el real es #630); la marca de los textos del
inventario de los tests es una calculada en el test, nunca la real (lección de #569).
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.published_layers.legal_status import (
    SIDECAR_DISPOSITION_KEYS,
    SIDECAR_INVENTORY_DISPOSITION_KEYS,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.legal_status import (
    INVENTORY_LICENSE,
    ActScope,
    LegalAct,
    resolve_legal_statuses,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_legal_status import (
    LegalStatusNotPublishableError,
    LegalStatusUnit,
    PublishedLegalStatus,
    check_published_legal_status,
    public_legal_status_text,
    publish_legal_statuses,
)
from parcel_intel.ports.errors import LegalStatusCatalogFileError
from tests.acceptance import test_historia_399 as h399
from tests.acceptance.test_historia_404 import Ambito, _load, _snapshot
from tests.acceptance.test_historia_469 import _copy, _publish
from tests.indicio_publication_support import indicio_publication_options
from tests.inventario_vp_support import FIXTURE, contrast, read_inventory
from tests.legal_width_support import real_layers

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "vias_pecuarias"
INVENTORY_ID = "INVENTARIO-VP-CM-2026-05"
INVENTORY_URL = (
    "https://www.comunidad.madrid/transparencia/sites/default/files/open-data/downloads/"
    "inventario_vp_mayo_2026.xlsx"
)
INVENTORY_CITATION = "Inventario de vías pecuarias de la Comunidad de Madrid, datos a mayo de 2026"
CLI_CITATION = "inventario de la Comunidad de Madrid, datos a mayo de 2026"
CLASSIFIED_1935 = (
    "Vía clasificada (30-09-1935, según el inventario de la Comunidad de Madrid); deslinde no "
    "localizado en las fuentes consultadas"
)
DELIMITED_1944 = (
    "Vía deslindada (5-10-1944, según el inventario de la Comunidad de Madrid; resolución no "
    "localizada)"
)
PARTIAL_1944 = (
    "Vía con deslinde de una parte (5-10-1944, según el inventario de la Comunidad de Madrid); "
    "tramo no localizado en las fuentes consultadas"
)
MENTION = (
    "Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias, datos a mayo "
    "de 2026, extraído el 5-12-2026"
)
INVENTORY_ERROR = (
    "la huella de los textos del estado jurídico del inventario no es la aprobada; pide el "
    "visto bueno al fundador"
)
CLASSIFIED_399 = "Vía clasificada; deslinde no localizado en las fuentes consultadas"


# --- Ayudas ---------------------------------------------------------------------------------


def _inventory_disposition() -> dict[str, object]:
    return {
        "id": INVENTORY_ID,
        "origen": "inventario_comunidad",
        "url": INVENTORY_URL,
        "fecha_extraccion": "2026-12-05",
        "licencia": INVENTORY_LICENSE,
    }


def _inv(kind: str, day: str, scope: object = "via_completa") -> dict[str, object]:
    return {"tipo": kind, "disposicion": INVENTORY_ID, "fecha": day, "alcance": scope}


_ARANJUEZ: dict[str, Any] = {
    "municipio": "28013",
    "disposiciones": [_inventory_disposition()],
    "vias": [
        {
            "nombre": "Vereda de Mora",
            "numero_tramos": 1,
            "actos": [
                _inv("clasificacion", "1935-09-30"),
                _inv("deslinde_aprobado", "1944-10-05"),
                _inv("amojonamiento", "2000-01-25"),
            ],
        },
        {
            "nombre": "Colada de Toledo",
            "numero_tramos": 1,
            "actos": [_inv("clasificacion", "1935-09-30")],
        },
        {
            "nombre": "Vereda de Ontígola",
            "numero_tramos": 1,
            "actos": [
                _inv("clasificacion", "1935-09-30"),
                _inv("deslinde_aprobado", "1944-10-05", "sin_tramo_asignado"),
            ],
        },
    ],
}
"""Sintético, con nombres reales de la IDEM y fechas de la hoja (el real es #630)."""


def aranjuez() -> dict[str, Any]:
    return copy.deepcopy(_ARANJUEZ)


def _write(root: Path, doc: dict[str, Any], code: str = "28013") -> Path:
    path = root / code / "estado_juridico.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def _approved() -> TextValidation:
    """Marca calculada en el test (nunca la real)."""
    return TextValidation(
        validated_by_founder=date(2026, 12, 5),
        validation_url="https://example.invalid/marca-de-prueba",
        text_hash=pls.compute_legal_status_inventory_text_hash(),
    )


def _reject(root: Path, doc: dict[str, Any], *forbidden: str) -> str:
    _write(root, doc)
    with pytest.raises(LegalStatusCatalogFileError) as info:
        CuratedLegalStatusCatalog(root).get_catalog("28013")
    message = str(info.value)
    for value in forbidden:
        assert value not in message.split(":", 1)[1], (value, message)
    return message


def _act(
    kind: str,
    day: date,
    *,
    inventory: bool,
    scope: ActScope | None = None,
    identifier: str | None = None,
) -> LegalAct:
    if inventory:
        return LegalAct(
            kind=kind,  # type: ignore[arg-type]
            act_date=day,
            date_precision="dia",
            scope=scope or ActScope("via_completa"),
            identifier=INVENTORY_ID,
            bulletin=None,
            url=INVENTORY_URL,
            published_on=None,
            page=None,
            section_description=None,
            provenance=Provenance("x", INVENTORY_URL, date(2026, 12, 5)),
            origin="inventario_comunidad",
        )
    ident = identifier or "BOCM-20130417-22"
    return LegalAct(
        kind=kind,  # type: ignore[arg-type]
        act_date=day,
        date_precision="dia",
        scope=scope or ActScope("via_completa"),
        identifier=ident,
        bulletin="BOE" if ident.startswith("BOE") else "BOCM",
        url=f"https://example.invalid/{ident}",
        published_on=None if ident.startswith("BOE") else date(2013, 4, 17),
        page=None,
        section_description=None,
        provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
    )


def _estado(capsys: pytest.CaptureFixture[str], curated: Path, *argv: str) -> tuple[int, str]:
    args = cli._build_parser().parse_args(
        ["estado-juridico-vias", "--curated", str(curated), "--sin-red", *argv]
    )
    code = int(args.func(args))
    out, _ = capsys.readouterr()
    return code, out


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache618")
    real_layers(path)
    return path


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h618"))


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`discrepancias` sobre las capas de #94 (28043), como en #399."""
    out = tmp_path_factory.mktemp("h618d") / "discrepancias"
    code = h399._run(
        ["discrepancias", "--municipio", h399.INE, "--entrada", str(h399.FIXTURES)]
        + ["--salida", str(out)]
    )
    assert code == 0
    indicio_publication_options(out / "publicable", h399.FIXTURES)
    return out


def _real_curated(base: Path, extra: dict[str, Any] | None = None) -> Path:
    curated = base / "curated"
    shutil.copytree(CURATED, curated)
    if extra is not None:
        _write(curated, extra)
    return curated


BLANCA: dict[str, str | None] = {
    "nombre": "Vereda de la Blanca. Tramo 1º",
    "codigo_via": "2805203,1",
    "tipo": "Vereda",
    "municipio_tramo": "28052",
}
MORA: dict[str, str | None] = {
    "nombre": "Vereda de Mora",
    "codigo_via": "2801306",
    "tipo": "Vereda",
    "municipio_tramo": "28013",
}


# --- CA1 ------------------------------------------------------------------------------------


def test_ca1_validacion_de_la_disposicion_de_inventario(tmp_path: Path) -> None:
    """CA1. Dado un `estado_juridico.json` con una disposición de origen `inventario_comunidad` (id `INVENTARIO-VP-CM-AAAA-MM`, URL de la hoja, fecha de extracción, licencia literal del aviso legal, sin boletín) y actos de clasificación, deslinde aprobado o amojonamiento que la citan, cuando se valida, entonces se acepta; sin URL, fecha de extracción o licencia literal, con una URL fuera del Portal de Transparencia, con un `origen` desconocido, con `origen` y `boletin` a la vez, con un acto de inventario de otro tipo (`deslinde_inicio`, `deslinde_informacion_publica`, `antecedente_acuerdo_municipal`), con fecha de precisión de mes o con fecha posterior a la extracción, falla el municipio sin repetir valores. Los ficheros de 28043 y 28180 siguen valiendo sin cambios."""
    _write(tmp_path, aranjuez())
    catalog = CuratedLegalStatusCatalog(tmp_path).get_catalog("28013")
    assert catalog is not None and len(catalog.trails) == 3
    # La licencia literal es la de la procedencia de la fixture de #604.
    sidecar = json.loads(Path(f"{FIXTURE}.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["licencia_literal"] == INVENTORY_LICENSE

    def disposition(**changes: object) -> dict[str, Any]:
        doc = aranjuez()
        item = doc["disposiciones"][0]
        for key, value in changes.items():
            if value is None:
                item.pop(key)
            else:
                item[key] = value
        return doc

    other_url = "https://www.comunidad.madrid/otra/inventario_vp_mayo_2026.xlsx"
    cases: list[tuple[dict[str, Any], str, tuple[str, ...]]] = [
        (disposition(url=None), "falta url", ()),
        (disposition(fecha_extraccion=None), "falta fecha_extraccion", ()),
        (disposition(licencia=None), "falta licencia", ()),
        (disposition(licencia="CC BY 4.0"), "licencia no es la del aviso legal", ("CC BY",)),
        (disposition(url=other_url), "url no es una descarga del Portal", ("/otra/",)),
        (disposition(origen="catalogo_secreto"), "origen no reconocido", ("catalogo_secreto",)),
        (disposition(boletin="BOE"), "1 claves desconocidas", ()),
        (disposition(id="INVENTARIO-XX-2026-05"), "id no cumple", ("INVENTARIO-XX",)),
    ]
    for kind in (
        "deslinde_inicio",
        "deslinde_informacion_publica",
        "antecedente_acuerdo_municipal",
    ):
        doc = aranjuez()
        doc["vias"][1]["actos"].append(_inv(kind, "1940-01-01"))
        cases.append((doc, "un acto de inventario solo puede ser", ()))
    doc = aranjuez()
    doc["vias"][1]["actos"][0]["fecha"] = "1935-09"
    cases.append((doc, "fecha con precisión de mes solo vale en el BOPM", ()))
    doc = aranjuez()
    doc["vias"][1]["actos"][0]["fecha"] = "2026-12-06"
    cases.append((doc, "la fecha del acto es posterior a la de extracción", ("2026-12-06",)))
    doc = aranjuez()
    del doc["vias"][1]["actos"][0]["fecha"]
    cases.append((doc, "falta fecha", ()))
    for doc, expected, forbidden in cases:
        message = _reject(tmp_path, doc, *forbidden)
        assert expected in message, (expected, message)
    # Los ficheros reales de 28043 y 28180 siguen valiendo.
    for code in ("28043", "28180"):
        assert CuratedLegalStatusCatalog(CURATED).get_catalog(code) is not None


# --- CA2 ------------------------------------------------------------------------------------


def test_ca2_acto_de_inventario_pesa_como_uno_de_boletin_y_se_cita_como_inventario(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un acto citado a una disposición `inventario_comunidad`, cuando se calcula el estado de un tramo, entonces el estado y su prioridad son los de ADR 0082 §4 y el acto lleva `origin == "inventario_comunidad"` (los de boletín, `"boletin"`); un acto de inventario nunca lleva boletín, fecha de publicación ni página, y en la CLI interna su cita dice «inventario de la Comunidad de Madrid, datos a mayo de 2026», nunca un identificador de boletín."""
    _write(tmp_path, aranjuez())
    catalog = CuratedLegalStatusCatalog(tmp_path).get_catalog("28013")
    assert catalog is not None
    statuses = resolve_legal_statuses(catalog, None)  # sin anchuras.json
    for status in statuses:
        for act in status.acts:
            assert act.origin == "inventario_comunidad"
            assert act.bulletin is None and act.published_on is None and act.page is None
            assert act.url == INVENTORY_URL
    # Los de boletín de un fichero real llevan "boletin".
    real = CuratedLegalStatusCatalog(CURATED).get_catalog("28180")
    assert real is not None
    widths = CuratedLegalWidthCatalog(CURATED).get_catalog("28180")
    for status in resolve_legal_statuses(real, widths):
        assert {act.origin for act in status.acts} == {"boletin"}
        assert all(act.bulletin is not None for act in status.acts)

    code, out = _estado(capsys, tmp_path, "--cache", str(cache_dir), "--municipio", "28013")
    assert code == 0, out
    lines = {
        line.split("«", 1)[1].split("»", 1)[0]: line
        for line in out.splitlines()
        if line.startswith("  tramo ")
    }
    assert "deslindada=1 deslinde_sin_tramo_asignado=1 deslinde_en_tramitacion=0 " in out
    assert "clasificada_sin_deslinde_localizado=1 " in out
    assert (
        f": deslindada: deslinde aprobado el 5 de octubre de 1944 ({CLI_CITATION})"
        in lines["Vereda de Mora"]
    )
    assert lines["Colada de Toledo"].endswith(
        f": clasificada_sin_deslinde_localizado: clasificada el 30 de septiembre de 1935 "
        f"({CLI_CITATION}); deslinde no localizado en las fuentes consultadas"
    )
    assert ": deslinde_sin_tramo_asignado: " in lines["Vereda de Ontígola"]
    assert f"acto amojonamiento el 25 de enero de 2000 ({CLI_CITATION}) {INVENTORY_URL}" in out
    assert INVENTORY_ID not in out


# --- CA3 ------------------------------------------------------------------------------------


def test_ca3_chinchon_y_villaconejos_con_la_orden_del_boe(
    cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado el fichero curado de 28052, cuando se ejecuta `estado-juridico-vias --municipio 28052 --sin-red` sobre la caché de las fixtures, entonces los 9 tramos de las 8 vías que casan salen `clasificada_sin_deslinde_localizado` con la orden `BOE-A-1974-44784` de `anchuras.json` citada; los 3 tramos de «Senda Galiana o Cañada de las Merinas» y «Vereda del Molino Caido» salen `sin_casar` (sin pareja); los 4 anejos `sin_casar` (anejo); y las huérfanas son exactamente «Cañada Galiana» (tramos 1 y 2) y «Vereda de Molincaldo». Igual 28170: sus 2 vías `clasificada_sin_deslinde_localizado` con `BOE-A-1972-46448`, sin huérfanas. Sin `inventario_comunidad` en esos ficheros."""
    code, out = _estado(
        capsys, CURATED, "--cache", str(cache_dir), "--municipio", "28052", "--municipio", "28170"
    )
    assert code == 0, out
    chinchon, villaconejos = out.split("28170 Villaconejos\n")
    tramos = [line for line in chinchon.splitlines() if line.startswith("  tramo ")]
    classified = [t for t in tramos if ": clasificada_sin_deslinde_localizado: " in t]
    assert len(classified) == 9
    assert all("(BOE-A-1974-44784)" in t for t in classified)
    assert len({t.split("casada con «")[1].split("»")[0] for t in classified}) == 8
    unmatched = [t for t in tramos if "sin_casar (ningún nombre y tramo" in t]
    assert len(unmatched) == 3
    assert all(
        "Senda Galiana o Cañada de las Merinas" in t or "Vereda del Molino Caido" in t
        for t in unmatched
    )
    assert sum("sin_casar (anejo" in t for t in tramos) == 4
    assert len(tramos) == 16
    orphans = [line.strip() for line in chinchon.splitlines() if line.startswith("  huerfana ")]
    assert orphans == [
        "huerfana «Cañada Galiana» tramo=1",
        "huerfana «Cañada Galiana» tramo=2",
        "huerfana «Vereda de Molincaldo» tramo=-",
    ]
    tramos = [line for line in villaconejos.splitlines() if line.startswith("  tramo ")]
    assert len(tramos) == 2
    assert all(
        ": clasificada_sin_deslinde_localizado: " in t and "(BOE-A-1972-46448)" in t for t in tramos
    )
    assert "huerfana=0 " in villaconejos and "  huerfana " not in villaconejos
    for code_ in ("28052", "28170"):
        text = (CURATED / code_ / "estado_juridico.json").read_text(encoding="utf-8")
        assert "inventario_comunidad" not in text and "INVENTARIO-" not in text


# --- CA4 ------------------------------------------------------------------------------------


def test_ca4_vias_json_e_indicios_de_chinchon_y_villaconejos(
    ambito: Ambito, derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado `publicar-vias` y `publicar-discrepancias` con 28052 y 28170 curados, cuando se ejecutan, entonces cada vía que casa y cada indicio sobre ella llevan `estado_juridico` con el texto aprobado de #399 («Vía clasificada; deslinde no localizado en las fuentes consultadas») y su acto con la cita del BOE; ningún otro municipio cambia. En `vias.json` (cadena de fixtures de #523): `clasificada_sin_deslinde_localizado` pasa de 0 a 11 y `sin_datos` de 62 a 51; los demás recuentos y los textos de 28043 y 28180, iguales byte a byte; `municipios_con_fichero` = 28043, 28052, 28170, 28180; disposiciones citadas, 10 (las 8 de antes más las dos órdenes del BOE). Se actualizan los recuentos fijados en `test_historia_523` (CA7) y el ADR 0103 no se reescribe (lo dice el ADR nuevo). `site/datos/vias.json` y su `.procedencia.json` se regeneran en la PR con la cadena de fixtures (como en #523)."""
    assert ambito.code == 0, ambito.stderr
    # Desde #630 (Aranjuez, 28013, curado con el inventario) los recuentos incluyen sus 13 vías
    # (12 deslindadas y 1 con deslinde sin tramo asignado) y sus 6 anejos siguen en `sin_datos`.
    assert (
        "estado jurídico: deslindada=15 deslinde_sin_tramo_asignado=2 deslinde_en_tramitacion=0 "
        "clasificada_sin_deslinde_localizado=11 sin_clasificacion_vigente_localizada=0 "
        "antecedente_sin_deslinde_aprobado=1 referencia_clasificacion_bocm=0 sin_datos=38 "
        "(municipios con fichero: 28013, 28043, 28052, 28170, 28180)\n"
    ) in ambito.stdout
    classified = {
        via["id"]: via["estado_juridico"]
        for via in ambito.document["vias"]
        if via["estado_juridico"][0]["estado"] == "clasificada_sin_deslinde_localizado"
    }
    assert len(classified) == 11
    for route_id, [item] in classified.items():
        assert route_id.startswith(("vp-28052", "vp-28170")), route_id
        assert item["texto"] == CLASSIFIED_399
        [act] = item["actos"]
        assert act["cita"] in ("BOE-A-1974-44784", "BOE-A-1972-46448")
        assert act["url"] == f"https://www.boe.es/buscar/doc.php?id={act['cita']}"
    block = ambito.sidecar["estado_juridico"]
    assert block["municipios_con_fichero"] == ["28013", "28043", "28052", "28170", "28180"]
    # 10 de #618, la disposición de inventario de Aranjuez (#630) y los 4 boletines del BOCM
    # histórico con hallazgos revisados de Aranjuez (#810).
    assert len(block["disposiciones"]) == 15
    assert {"BOE-A-1974-44784", "BOE-A-1972-46448"} <= {d["cita"] for d in block["disposiciones"]}
    # Las demás vías (28043, 28180 y el resto), iguales que lo publicado antes de #618
    # (`site/datos/vias.json` de main, sin las 11 vías que cambian).
    before = _load(
        ROOT / "tests" / "fixtures" / "estado_juridico_618" / "vias_estado_juridico_antes.json"
    )
    assert len(before) + len(classified) == len(ambito.document["vias"])
    # (Desde #630 las vías de 28013 ya no son las de «antes»: se comparan aparte, abajo.)
    now = {
        via["id"]: via["estado_juridico"]
        for via in ambito.document["vias"]
        if via["id"] in before and not via["id"].startswith("vp-28013")
    }
    assert now == {k: v for k, v in before.items() if not k.startswith("vp-28013")}
    # El repo lleva lo regenerado (estado jurídico; #630 actualiza solo las vías de 28013).
    committed = _load(ROOT / "site" / "datos" / "vias.json")
    published = {v["id"]: v["estado_juridico"] for v in committed["vias"]}
    for via in ambito.document["vias"]:
        assert published[via["id"]] == via["estado_juridico"], via["id"]
    sidecar = _load(ROOT / "site" / "datos" / "vias.json.procedencia.json")
    assert sidecar["estado_juridico"] == block

    # publicar-discrepancias: un indicio sobre «Vereda de la Blanca» (28052).
    document_, notes = h399._publish_ok(
        derived, tmp_path, capsys, {"VP-2": BLANCA}, curated=_real_curated(tmp_path)
    )
    items = [
        item
        for feature in document_["features"]
        for item in feature["properties"].get("estado_juridico", [])
        if item["via"] == "Vereda de la Blanca"
    ]
    assert items
    for item in items:
        assert item == {
            "via": "Vereda de la Blanca",
            "estado": "clasificada_sin_deslinde_localizado",
            "texto": CLASSIFIED_399,
            "actos": [
                {
                    "tipo": "clasificacion",
                    "fecha": "1974-05-20",
                    "cita": "BOE-A-1974-44784",
                    "url": "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44784",
                }
            ],
        }
    assert "textos_inventario" not in notes["estado_juridico"]


# --- CA5 ------------------------------------------------------------------------------------


def test_ca5_sin_marca_de_inventario_no_se_publica_nada(
    ambito: Ambito,
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA5. Dado un acto de inventario, cuando se publica, entonces el texto sale de las plantillas de abajo (constantes aparte de `LEGAL_STATUS_TEXTS`: `LEGAL_STATUS_INVENTORY_TEXTS` con su marca propia `LEGAL_STATUS_INVENTORY_TEXT_VALIDATION`, que vale `None` hasta el visto bueno). Con la marca ausente o con otra huella, en cuanto un estado a publicar lleva un acto de inventario, falla con `la huella de los textos del estado jurídico del inventario no es la aprobada; pide el visto bueno al fundador`, sale con 1 y **no escribe nada** (`ERROR <ine>: estado jurídico: …; no se ha publicado nada` en `publicar-vias`, `ERROR <ine>: estado jurídico: …` en `publicar-discrepancias`). La huella de `LEGAL_STATUS_TEXTS` y `LEGAL_STATUS_TEXT_VALIDATION` no cambia."""
    # La huella de #399 no cambia.
    assert pls.compute_legal_status_text_hash() == pls.LEGAL_STATUS_TEXT_VALIDATION.text_hash
    assert pls.LEGAL_STATUS_TEXT_VALIDATION.text_hash == (
        "37a59147def2d6b7df4aa13f4e44aa148bbb5312201ca59ccf43135218c98977"
    )
    assert set(pls.LEGAL_STATUS_INVENTORY_TEXTS).isdisjoint(pls.LEGAL_STATUS_TEXTS)
    validation = pls.LEGAL_STATUS_INVENTORY_TEXT_VALIDATION
    if validation is not None:  # tras el visto bueno, la marca casa con los textos
        assert validation.text_hash == pls.compute_legal_status_inventory_text_hash()

    wrong = TextValidation(date(2026, 12, 5), "https://example.invalid", "0" * 64)
    for marca in (None, wrong):
        monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", marca)
        # publicar-vias
        raw, pub, curated = _copy(ambito, tmp_path / f"vias-{marca is None}")
        _write(curated, aranjuez())
        before = _snapshot(pub)
        code, out, err = _publish(raw, pub, curated)
        assert code == 1, out
        assert err.startswith(f"ERROR 28013: estado jurídico: {INVENTORY_ERROR}"), err
        assert err.rstrip().endswith("; no se ha publicado nada"), err
        assert _snapshot(pub) == before
        # publicar-discrepancias
        base = tmp_path / f"disc-{marca is None}"
        err = h399._fails(
            derived, base, capsys, {"VP-2": MORA}, curated=_real_curated(base, aranjuez())
        )
        prefix = "ERROR 28043: estado jurídico: "
        [line] = [line for line in err.splitlines() if line.startswith(prefix)]
        assert INVENTORY_ERROR in line


# --- CA6 ------------------------------------------------------------------------------------


def test_ca6_procedencia_de_una_disposicion_de_inventario(
    ambito: Ambito,
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA6. Dado el bloque `estado_juridico` del `.procedencia.json`, cuando incluye un acto de inventario, entonces la disposición lleva exactamente `origen: inventario_comunidad`, `cita`, `fuente`, `url` de la hoja, `fecha_extraccion`, `licencia` literal, `mencion` («Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias, datos a mayo de 2026, extraído el <fecha>») y `aviso` (que no es una disposición oficial), y el bloque gana `textos_inventario` (marca de los textos de inventario). Sin actos de inventario, el bloque y cada disposición de boletín son byte a byte los de hoy."""
    marca = _approved()
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", marca)
    expected_disposition = {
        "origen": "inventario_comunidad",
        "cita": INVENTORY_CITATION,
        "fuente": "Comunidad de Madrid, Portal de Transparencia, inventario de vías pecuarias",
        "url": INVENTORY_URL,
        "fecha_extraccion": "2026-12-05",
        "licencia": INVENTORY_LICENSE,
        "mencion": MENTION,
        "aviso": pls.LEGAL_STATUS_INVENTORY_NOTICE,
    }
    expected_texts = {
        "validado_por_fundador": marca.validated_by_founder.isoformat(),
        "url": marca.validation_url,
        "huella": marca.text_hash,
    }
    assert "no es una disposición oficial" in pls.LEGAL_STATUS_INVENTORY_NOTICE

    def check(block: dict[str, Any], base_keys: set[str]) -> None:
        assert set(block) == base_keys | {"textos_inventario"}
        assert block["textos_inventario"] == expected_texts
        inventory = [d for d in block["disposiciones"] if d.get("origen") == "inventario_comunidad"]
        assert inventory == [expected_disposition]
        assert set(inventory[0]) == set(SIDECAR_INVENTORY_DISPOSITION_KEYS)
        for disposition in block["disposiciones"]:
            if disposition not in inventory:
                assert set(disposition) == set(SIDECAR_DISPOSITION_KEYS)

    # publicar-vias
    raw, pub, curated = _copy(ambito, tmp_path / "vias")
    _write(curated, aranjuez())
    code, out, err = _publish(raw, pub, curated)
    assert code == 0, err
    block = _load(pub / "vias.json.procedencia.json")["estado_juridico"]
    check(block, {"metodo", "textos", "uso", "municipios_con_fichero", "disposiciones"})
    # Las de boletín, iguales que sin inventario.
    # (Desde #630 la procedencia lleva también la de inventario de Aranjuez; sin «boletin».)
    boletin = [d for d in block["disposiciones"] if "boletin" in d]
    # (Las de `bocm_historico` (#810) son de 28013, que aquí se sustituye por el sintético.)
    assert boletin == [
        d
        for d in ambito.sidecar["estado_juridico"]["disposiciones"]
        if "boletin" in d and "bocm.es/boletin/CM_Boletin_BOCM/" not in d["url"]
    ]
    # publicar-discrepancias
    base = tmp_path / "disc"
    _, notes = h399._publish_ok(
        derived, base, capsys, {"VP-2": MORA}, curated=_real_curated(base, aranjuez())
    )
    check(notes["estado_juridico"], {"textos", "uso", "disposiciones"})

    # Sin actos de inventario (Aranjuez, 28013, fuera: desde #630 cura con inventario), el bloque
    # de hoy: sin `textos_inventario`, con las claves de boletín e igual al del repo (menos 28013).
    raw2, pub2, curated2 = _copy(ambito, tmp_path / "sin28013")
    shutil.rmtree(curated2 / "28013")
    assert _publish(raw2, pub2, curated2)[0] == 0
    block = _load(pub2 / "vias.json.procedencia.json")["estado_juridico"]
    assert set(block) == {"metodo", "textos", "uso", "disposiciones", "municipios_con_fichero"}
    assert all(set(d) == set(SIDECAR_DISPOSITION_KEYS) for d in block["disposiciones"])
    committed = _load(ROOT / "site" / "datos" / "vias.json.procedencia.json")["estado_juridico"]
    assert block["disposiciones"] == [
        d
        for d in committed["disposiciones"]
        if "boletin" in d and "bocm.es/boletin/CM_Boletin_BOCM/" not in d["url"]  # (#810: aparte)
    ]
    assert block["municipios_con_fichero"] == [
        m for m in committed["municipios_con_fichero"] if m != "28013"
    ]


# --- CA7 ------------------------------------------------------------------------------------


def _forged(state: str, text: str, acts: list[LegalAct]) -> PublishedLegalStatus:
    unit = LegalStatusUnit("Vereda de Mora", state, tuple(acts))  # type: ignore[arg-type]
    [published] = publish_legal_statuses([unit])
    return replace(published, text=text)


def test_ca7_ultima_barrera_de_los_textos_de_inventario(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA7. Dado un acto de inventario, cuando la última barrera revisa el texto, entonces: sin afirmación de ausencia, sin palabras vetadas ni términos de titularidad; todo texto de inventario nombra «según el inventario de la Comunidad de Madrid» y su fecha es la de un acto de inventario del mismo tipo del elemento; un texto «Vía deslindada (resolución de …)» de #399 solo pasa si cada resolución citada es un acto de boletín del elemento; «Vía clasificada; …» de #399 solo con un acto de clasificación de boletín; un acto de inventario lleva la cita de inventario y la URL de la hoja, y uno de boletín nunca."""
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", _approved())
    for template in (
        pls.LEGAL_STATUS_INVENTORY_CLASSIFIED,
        pls.LEGAL_STATUS_INVENTORY_DELIMITED,
        pls.LEGAL_STATUS_INVENTORY_PARTIAL_SURVEY,
    ):
        assert pls.INVENTORY_MARK in template
    classification = _act("clasificacion", date(1935, 9, 30), inventory=True)
    survey = _act("deslinde_aprobado", date(1944, 10, 5), inventory=True)
    bocm = _act("deslinde_aprobado", date(2013, 3, 8), inventory=False)
    boe = _act("clasificacion", date(1974, 5, 20), inventory=False, identifier="BOE-A-1974-44784")

    def ok(state: str, text: str, acts: list[LegalAct]) -> None:
        check_published_legal_status(_forged(state, text, acts))

    def fails(state: str, text: str, acts: list[LegalAct]) -> None:
        with pytest.raises(LegalStatusNotPublishableError):
            check_published_legal_status(_forged(state, text, acts))

    ok("deslindada", DELIMITED_1944, [classification, survey])
    ok("clasificada_sin_deslinde_localizado", CLASSIFIED_1935, [classification])
    # La fecha del texto es la de un acto de inventario del mismo tipo.
    fails("deslindada", DELIMITED_1944.replace("5-10-1944", "6-10-1944"), [classification, survey])
    fails("deslindada", DELIMITED_1944.replace("5-10-1944", "30-09-1935"), [classification, survey])
    fails("clasificada_sin_deslinde_localizado", CLASSIFIED_1935, [boe])
    # Texto de inventario en un estado que no lo tiene, o con otra redacción.
    fails("deslinde_en_tramitacion", CLASSIFIED_1935, [classification])
    fails("deslindada", DELIMITED_1944.replace("según el", "segun el"), [survey])
    # Un texto de #399 no cita como resolución un acto de inventario.
    fails(
        "deslindada",
        f"Vía deslindada (resolución de 5-10-1944, {INVENTORY_CITATION})",
        [survey],
    )
    ok(
        "deslindada",
        "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22)",
        [survey, bocm],
    )
    # «Vía clasificada; …» de #399 solo con una clasificación de boletín.
    fails("clasificada_sin_deslinde_localizado", CLASSIFIED_399, [classification])
    ok("clasificada_sin_deslinde_localizado", CLASSIFIED_399, [boe])
    # Ausencia, palabras vetadas, titularidad.
    fails("deslindada", DELIMITED_1944 + "; no existe", [survey])
    # Cita y URL de cada acto.
    published = _forged("deslindada", DELIMITED_1944, [survey])
    [act] = published.acts
    assert act.citation == INVENTORY_CITATION and act.url == INVENTORY_URL
    for bad in (
        replace(act, citation="BOE-A-1944-1"),
        replace(act, bulletin="BOE"),
        replace(act, url="https://www.boe.es/buscar/doc.php?id=BOE-A-1944-1"),
        replace(act, kind="deslinde_inicio"),
    ):
        with pytest.raises(LegalStatusNotPublishableError):
            check_published_legal_status(replace(published, acts=(bad,)))
    published = _forged(
        "deslindada", "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22)", [bocm]
    )
    [act] = published.acts
    for bad in (replace(act, citation=INVENTORY_CITATION), replace(act, url=INVENTORY_URL)):
        with pytest.raises(LegalStatusNotPublishableError):
            check_published_legal_status(replace(published, acts=(bad,)))


# --- CA8 ------------------------------------------------------------------------------------


def test_ca8_contraste_con_la_hoja_del_inventario(cache_dir: Path, tmp_path: Path) -> None:
    """CA8. Dado el test de contraste (fixture `tests/fixtures/inventario_vp_2023/inventario_vp_mayo_2026.xlsx`, sin red, leída con la stdlib), cuando se compara cada acto curado de los siete municipios con la hoja (códigos, fechas, y boletín cuando lo hay; reglas en el Diseño), entonces coinciden; un desacuerdo falla nombrando municipio, `COD_VP` y campo, no el valor. Un test con un fichero curado alterado (fecha cambiada) comprueba que falla así.

    Reglas en `tests/inventario_vp_support.py`. `deslinde_inicio`, `deslinde_informacion_publica`,
    `antecedente_acuerdo_municipal` y lo que solo da el BOPM no se contrastan: la hoja no los
    recoge."""
    inventory = read_inventory()
    # Cordura (lección de #585): filas por INE.
    counts = {
        code: sum(1 for row in inventory.values() if row.ine == code)
        for code in ("28043", "28013", "28052", "28170", "28180", "28019", "28157")
    }
    assert counts == {
        "28043": 15,
        "28013": 19,
        "28052": 16,
        "28170": 2,
        "28180": 4,
        "28019": 0,
        "28157": 0,
    }
    layers = real_layers(cache_dir)
    assert contrast(CURATED, layers, inventory) == []
    # También el sintético de Aranjuez, con fechas de la hoja.
    synthetic = tmp_path / "sintetico"
    _write(synthetic, aranjuez())
    assert contrast(synthetic, layers, inventory) == []
    # Un fichero alterado (fecha de deslinde cambiada) falla con municipio, código y campo.
    altered = tmp_path / "alterado"
    shutil.copytree(CURATED, altered)
    # Los hallazgos del BOCM histórico (#810) viven en la carpeta hermana de `curated`.
    shutil.copytree(CURATED.parent / "bocm_historico", tmp_path / "bocm_historico")
    path = altered / "28180" / "estado_juridico.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    act = next(a for a in data["vias"][0]["actos"] if a["tipo"] == "deslinde_aprobado")
    act["fecha"] = "2013-03-07"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    problems = contrast(altered, layers, inventory)
    assert problems == ["28180 2818001: deslinde no coincide con el inventario"]
    assert not any("2013" in p for p in problems)
    # Y una clasificación de inventario cuando la hoja da boletín, o de otra fecha.
    doc = aranjuez()
    doc["vias"][1]["actos"][0]["fecha"] = "1935-09-29"
    _write(synthetic, doc)
    assert contrast(synthetic, layers, inventory) == [
        "28013 2801305: fecha de clasificación no coincide con el inventario"
    ]


# --- CA9 ------------------------------------------------------------------------------------


def test_ca9_aranjuez_sintetico_con_las_plantillas_de_inventario(
    ambito: Ambito,
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA9. Dado un `estado_juridico.json` sintético de 28013 con varias vías (clasificación 30/09/1935 y deslinde 05/10/1944 desde el inventario; una con deslinde `sin_tramo_asignado`), cuando se valida y se publica con una marca calculada en el test, entonces se acepta y salen las plantillas de inventario. El fichero real **no entra en esta historia** (#630)."""
    # Desde #630 el fichero real de 28013 existe en el repo; este test usa el sintético en una copia.
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", _approved())
    raw, pub, curated = _copy(ambito, tmp_path / "vias")
    _write(curated, aranjuez())
    code, out, err = _publish(raw, pub, curated)
    assert code == 0, err
    routes = {via["id"]: via["estado_juridico"] for via in _load(pub / "vias.json")["vias"]}
    inventory_act = {"url": INVENTORY_URL, "cita": INVENTORY_CITATION}
    [mora] = routes["vp-2801306"]
    assert (mora["estado"], mora["texto"]) == ("deslindada", DELIMITED_1944)
    assert [(a["tipo"], a["fecha"]) for a in mora["actos"]] == [
        ("clasificacion", "1935-09-30"),
        ("deslinde_aprobado", "1944-10-05"),
        ("amojonamiento", "2000-01-25"),
    ]
    assert all({k: a[k] for k in inventory_act} == inventory_act for a in mora["actos"])
    [toledo] = routes["vp-2801305"]
    assert (toledo["estado"], toledo["texto"]) == (
        "clasificada_sin_deslinde_localizado",
        CLASSIFIED_1935,
    )
    [ontigola] = routes["vp-2801307"]
    assert (ontigola["estado"], ontigola["texto"]) == ("deslinde_sin_tramo_asignado", PARTIAL_1944)
    # Ninguna otra vía de Aranjuez cambia de estado.
    others = {
        route_id: items
        for route_id, items in routes.items()
        if route_id.startswith("vp-28013")
        and route_id not in ("vp-2801305", "vp-2801306", "vp-2801307")
    }
    assert others and all(items[0]["estado"] == "sin_datos" for items in others.values())
    # Y en un indicio.
    base = tmp_path / "disc"
    document_, _ = h399._publish_ok(
        derived, base, capsys, {"VP-2": MORA}, curated=_real_curated(base, aranjuez())
    )
    texts = {
        item["texto"]
        for feature in document_["features"]
        for item in feature["properties"].get("estado_juridico", [])
        if item["via"] == "Vereda de Mora"
    }
    assert texts == {DELIMITED_1944}


# --- CA10 -----------------------------------------------------------------------------------


def test_ca10_sin_integracion_todo_con_fixtures() -> None:
    """CA10. [integración] No hay: todo con fixtures, sin red."""
    marks = pytestmark if isinstance(pytestmark, list) else [pytestmark]
    names = [mark.name for mark in marks]
    assert "acceptance" in names and "integration" not in names
    assert FIXTURE.is_file()
    sidecar = json.loads(Path(f"{FIXTURE}.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["url"] == INVENTORY_URL


# --- CA11 -----------------------------------------------------------------------------------


def test_ca11_sin_actos_de_inventario_la_marca_none_no_estorba(
    ambito: Ambito,
    derived: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA11. Dado el dato curado del repo (sin ningún acto de inventario) y la marca de inventario en `None`, cuando se ejecutan `publicar-vias` y `publicar-discrepancias`, entonces publican sin error: la marca solo se exige si hay algo de inventario que publicar."""
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", None)
    # Sin Aranjuez (28013, que desde #630 cura con inventario): el resto no tiene inventario.
    for path in CURATED.glob("*/estado_juridico.json"):
        if path.parent.name != "28013":
            assert "inventario_comunidad" not in path.read_text(encoding="utf-8")
    raw, pub, curated = _copy(ambito, tmp_path / "vias")
    shutil.rmtree(curated / "28013")
    code, _, err = _publish(raw, pub, curated)
    assert code == 0, err
    base = tmp_path / "disc"
    real = _real_curated(base)
    shutil.rmtree(real / "28013")
    document_, notes = h399._publish_ok(derived, base, capsys, {"VP-2": BLANCA}, curated=real)
    assert "textos_inventario" not in notes["estado_juridico"]


# --- CA12 -----------------------------------------------------------------------------------


def test_ca12_manda_el_boletin_sobre_el_inventario(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA12. Dada una vía con a la vez un deslinde aprobado de boletín y uno de inventario que la alcanzan, cuando se publica, entonces el texto es el de #399 con solo las resoluciones de boletín y los dos actos salen en `actos`; con una clasificación de boletín y otra de inventario, el texto fijo de #399."""
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", _approved())
    survey_inv = _act("deslinde_aprobado", date(1944, 10, 5), inventory=True)
    survey_bocm = _act("deslinde_aprobado", date(2013, 3, 8), inventory=False)
    [item] = publish_legal_statuses(
        [LegalStatusUnit("Vereda de Mora", "deslindada", (survey_inv, survey_bocm))]
    )
    assert item.text == "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22)"
    assert [a.citation for a in item.acts] == [INVENTORY_CITATION, "BOCM-20130417-22"]
    check_published_legal_status(item)
    # Sin tramo asignado: también manda el de boletín.
    unassigned = ActScope("sin_tramo_asignado")
    acts = [
        _act("deslinde_aprobado", date(1944, 10, 5), inventory=True, scope=unassigned),
        _act("deslinde_aprobado", date(2013, 3, 8), inventory=False, scope=unassigned),
    ]
    assert public_legal_status_text("deslinde_sin_tramo_asignado", acts) == (
        "Vía con deslinde de una parte (resolución de 8-03-2013, BOCM-20130417-22); tramo no "
        "localizado en las fuentes consultadas"
    )
    # Clasificación de boletín y de inventario: el texto fijo de #399.
    classification_inv = _act("clasificacion", date(1935, 9, 30), inventory=True)
    classification_boe = _act(
        "clasificacion", date(1974, 5, 20), inventory=False, identifier="BOE-A-1974-44784"
    )
    [item] = publish_legal_statuses(
        [
            LegalStatusUnit(
                "Vereda de Mora",
                "clasificada_sin_deslinde_localizado",
                (classification_inv, classification_boe),
            )
        ]
    )
    assert item.text == CLASSIFIED_399
    assert [a.citation for a in item.acts] == [INVENTORY_CITATION, "BOE-A-1974-44784"]
    check_published_legal_status(item)
    # Varios de inventario del mismo tipo: la fecha del más reciente.
    acts = [
        _act("deslinde_aprobado", date(1944, 10, 5), inventory=True),
        _act("deslinde_aprobado", date(1950, 1, 2), inventory=True),
    ]
    assert public_legal_status_text("deslindada", acts) == DELIMITED_1944.replace(
        "5-10-1944", "2-01-1950"
    )
