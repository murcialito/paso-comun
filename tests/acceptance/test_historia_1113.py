"""Historia #1113 (hija C de #979): los primeros relatos de la red y de las vías."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_relatos.files import CuratedRelatoFiles
from parcel_intel.domain.legal_status import PERSON_MARKERS
from parcel_intel.domain.relato import (
    NETWORK_KEY,
    Relato,
    relato_citations,
    relato_fingerprint,
    relato_text_problem,
)
from tests.marcas import assert_marca
from tests.site.relatos import PUBLISHED, assert_published_relatos

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "relatos"
DATOS = ROOT / "site" / "datos"
REQUIRED = ("vp-2804303", "vp-2801301", "vp-2818001")
MONTHS = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()


def _relatos() -> dict[str, Relato]:
    relatos, _ = CuratedRelatoFiles(CURATED).load()
    return {relato.key: relato for relato in relatos}


def _dates(text: str) -> set[str]:
    """Fechas completas del texto, en ISO (`05-10-1944` o `5 de octubre de 1944`)."""
    found = {f"{y}-{m}-{d}" for d, m, y in re.findall(r"(\d{2})-(\d{2})-(\d{4})", text)}
    for day, month, year in re.findall(r"(\d{1,2}) de (\w+) de (\d{4})", text):
        if month in MONTHS:
            found.add(f"{year}-{MONTHS.index(month) + 1:02}-{int(day):02}")
    return found


def _vias() -> dict[str, dict[str, Any]]:
    document = json.loads((DATOS / "vias.json").read_text(encoding="utf-8"))
    return {via["id"]: via for via in document["vias"]}


def test_ca1_red_y_ocho_vias() -> None:
    """Dados `curated/relatos/`, entonces hay `red.json` (qué es la red de la comarca y por qué es
    de dominio público, según la Ley 3/1995; las anchuras legales y su procedencia; la Senda
    Galiana; los hitos documentados por fecha) y al menos 8 relatos de vía con documentación
    propia, más allá de la IDEM. Entre ellos están `vp-2804303` (Vereda de la Mesa), `vp-2801301`
    (Cordel de Titulcia o de la Senda Galiana) y `vp-2818001` (Vereda del Cañuelo)."""
    relatos = _relatos()
    red = relatos[NETWORK_KEY]
    text = " ".join(fragment.text for fragment in red.fragments)
    assert "dominio público" in text and "Galiana" in text and "sin dato" in text
    assert any("BOE-A-1995-7241" == c.identifier for c in relato_citations(red))
    years = [int(f.text[:4]) for f in red.fragments if re.match(r"\d{4}", f.text)]
    assert len(years) >= 5 and years == sorted(years)

    trails = {key: relato for key, relato in relatos.items() if key != NETWORK_KEY}
    assert len(trails) >= 8 and set(REQUIRED) <= set(trails)
    for key, relato in trails.items():
        # Documentación propia: un documento de esa vía, no solo la IDEM ni el texto de la ley.
        own = [
            c
            for c in relato_citations(relato)
            if c.kind != "idem" and not str(c.identifier).startswith(("BOE-A-1995", "BOE-A-1998"))
        ]
        assert own, key


def test_ca2_fuentes_de_los_ficheros_curados() -> None:
    """Dado cada fragmento `documentado`, entonces lo que afirma está en la fuente que cita y esa
    fuente es de la tabla cerrada de la hija A. Del BOCM solo van hechos con palabras propias y
    datos de cita, nunca su texto (lección 0021: se atribuye tras leer el documento primario). Lo
    que no se ha localizado va en `no_localizado`, con los canales consultados."""
    # La tabla cerrada la aplica la carga. Aquí: cada documento concreto citado ya está curado.
    curated = "".join(
        path.read_text(encoding="utf-8")
        for path in [
            *ROOT.glob("curated/vias_pecuarias/*/*.json"),
            *ROOT.glob("curated/normativa/*.json"),
            ROOT / "curated" / "bocm_historico" / "hallazgos.json",
        ]
    )
    for relato in _relatos().values():
        for citation in relato_citations(relato):
            if citation.kind == "idem" or citation.identifier is None:
                if citation.kind == "bocm" and citation.document_date is not None:
                    assert citation.url in curated, relato.key
                continue
            assert citation.identifier in curated, f"{relato.key} {citation.identifier}"
    assert any(relato.not_located for relato in _relatos().values())
    _assert_dates_widths_and_licences()


def _assert_dates_widths_and_licences() -> None:
    """Fechas, anchuras y licencias del texto contra los datos curados (en los dos sentidos)."""
    vias = _vias()
    history = json.loads(
        (ROOT / "curated" / "normativa" / "documentos_historicos.json").read_text(encoding="utf-8")
    )
    licences = {d["identificador"]: d["licencia"] for d in history["documentos"]}
    acts = {
        key: {a["fecha"] for e in via["estado_juridico"] for a in e["actos"] if a.get("fecha")}
        for key, via in vias.items()
    }
    every_act = set().union(*acts.values())
    for key, relato in _relatos().items():
        told: set[str] = set()
        widths: set[float] = set()
        for fragment in relato.fragments:
            documents = {s.document_date for s in fragment.sources if s.document_date}
            allowed = (every_act if key == NETWORK_KEY else acts[key]) | {str(d) for d in documents}
            assert _dates(fragment.text) <= allowed, f"{key}: {fragment.text}"
            for source in fragment.sources:
                # La tabla cerrada fija la licencia por tipo de fuente (ADR 0180): si la del
                # documento es asumida, lo dice el nombre de la fuente.
                if source.identifier in licences:
                    licence = licences[source.identifier]
                    assert source.license == licence.removeprefix("asumido: "), key
                    if licence.startswith("asumido: "):
                        assert "asumida" in source.name, key
            if fragment.kind != "documentado":
                continue
            told |= _dates(fragment.text)
            # Los máximos legales por tipo (art. 4) no son la anchura de ninguna vía.
            if not any(str(s.url).endswith("#a4") for s in fragment.sources):
                widths |= {
                    float(n.replace(",", "."))
                    for n in re.findall(r"(\d+(?:,\d+)?) metros", fragment.text)
                }
        if key == NETWORK_KEY:
            continue
        # Todo acto fechado de la vía se cuenta, y las anchuras son las de su orden.
        assert acts[key] <= told, f"{key}: sin contar {sorted(acts[key] - told)}"
        legal = {a["metros"] for a in vias[key]["anchura_legal"]["anchuras"]}
        assert widths == legal, key


def test_ca3_tradicion_con_fuente() -> None:
    """Dado cada fragmento `tradicion`, entonces se presenta como tal, con una fuente de la tabla
    cerrada que la recoja (por ejemplo, el nombre de la vía en la IDEM o un antecedente del BOPM).
    No entran toponimia ni bibliografía local sin verificar."""
    vias = json.loads((DATOS / "vias.json").read_text(encoding="utf-8"))["vias"]
    names = {via["id"]: via["nombre"].split(".")[0] for via in vias}
    found = 0
    for key, relato in _relatos().items():
        for fragment in relato.fragments:
            if fragment.kind != "tradicion":
                continue
            found += 1
            assert any(s.kind in ("idem", "biblioteca_digital_madrid") for s in fragment.sources)
            if key != NETWORK_KEY:
                assert names[key] in fragment.text, key
    assert found >= 8


def test_ca4_sin_nombres_ni_referencias() -> None:
    """Dado cualquier relato, entonces no hay nombres de personas, propietarios, sociedades, fincas
    identificables ni referencias catastrales, y no trata de tramos por comprobar ni de avisos. Lo
    hace cumplir la validación de la hija A, y la PR dice cómo se revisó lo que el filtro no
    ve."""
    markers = [re.compile(rf"(?<!\w){re.escape(m)}(?!\w)", re.IGNORECASE) for m in PERSON_MARKERS]
    for relato in _relatos().values():
        for text in [relato.title, *(f.text for f in relato.fragments)]:
            assert relato_text_problem(text, 600) is None
            assert "aviso" not in text.casefold()
        # El filtro no aplica las marcas de persona al nombre de la fuente.
        for citation in relato_citations(relato):
            assert not any(m.search(citation.name) for m in markers), relato.key


def test_ca5_publicado_coincide_con_curado(tmp_path: Path) -> None:
    """Dado `publicar-relatos`, entonces `site/datos/relatos.json` y su procedencia coinciden con
    `curated/relatos/` (invariante de `tests/site/relatos.py`), y cada relato publicado tiene su
    marca en `curated/relatos/validaciones.json`."""
    for name in PUBLISHED:
        assert (DATOS / name).exists(), name
    assert_published_relatos(CURATED, DATOS, DATOS / "vias.json", tmp_path)
    document = json.loads((DATOS / PUBLISHED[0]).read_text(encoding="utf-8"))
    assert set(document["vias"]) | {NETWORK_KEY} == set(_relatos())


def test_ca6_marcas_enlazan_al_comentario_de_la_pr() -> None:
    """Dados los marcadores, entonces la sesión deja en la PR un comentario que registra la
    aprobación por defecto del fundador (memoria del 2026-12-28), y las marcas enlazan a ese
    comentario. El fundador corrige los textos en la PR y la fusiona él, porque toca
    `curated/`."""
    marks = json.loads((CURATED / "validaciones.json").read_text(encoding="utf-8"))["relatos"]
    relatos = _relatos()
    assert set(marks) == set(relatos)
    for key, relato in relatos.items():
        assert_marca(marks[key], relato_fingerprint(relato))
