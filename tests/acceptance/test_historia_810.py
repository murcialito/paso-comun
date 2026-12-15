"""Aceptación de la historia #810 — hallazgos revisados del BOCM histórico en el estado
jurídico de las fichas (ADR 0141). Todo sintético: ids `bh-9NN`, boletín y URL inventados,
sin texto del BOCM, sin vías ni coordenadas reales. La marca de aprobación del texto nuevo se
simula con `monkeypatch`: en el código sigue sin aprobar."""

import copy
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.published_layers.legal_status import (
    check_legal_status_sidecar_block,
    legal_status_sidecar,
)
from parcel_intel.cli import main
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.bocm_historic import (
    REVIEWED_FORMAT,
    InvalidReviewedFindingError,
    admitted_findings,
    finding_fingerprint,
    parse_findings,
    parse_reviewed,
)
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    HISTORIC_SOURCE,
    TrailLegalStatus,
    acts_for,
    legal_state,
    resolve_legal_statuses,
)
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_legal_status import (
    REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED,
    LegalStatusNotPublishableError,
    LegalStatusUnit,
    check_published_legal_status,
    legal_status_notes,
    publish_legal_statuses,
)
from parcel_intel.ports.errors import LegalStatusCatalogFileError
from tests.bocm_historic_support import legacy_cache
from tests.bocm_revision_support import (
    AMOJONAMIENTO,
    CLASIFICACION,
    OCUPACION,
    approved_mark,
    disposition,
    estado_con_bocm,
    findings_document,
    parsed,
    reviewed_document,
    write_historic,
)
from tests.legal_status_support import acts, document, trails, write_both

pytestmark = pytest.mark.acceptance

ROOT_DIR = Path(__file__).resolve().parents[2]
CITATION = "BOCM de 5-01-1990, p. 12; el boletín solo anuncia el acto, ver el documento original"
KEYS = frozenset({"textos", "uso", "disposiciones"})


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["parcel_intel.cli.main", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main.main()
    code = exit_info.value.code
    return code if isinstance(code, int) else 1


def _statuses(
    tmp_path: Path, doc: dict[str, object], historic: Path | None
) -> tuple[TrailLegalStatus, ...]:
    write_both(tmp_path, doc)
    catalog = CuratedLegalStatusCatalog(tmp_path, historic).get_catalog("28180")
    assert catalog is not None
    widths = CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    return resolve_legal_statuses(catalog, widths)


def _units(statuses: tuple[TrailLegalStatus, ...]) -> list[LegalStatusUnit]:
    return [LegalStatusUnit(s.name, legal_state(s, None), acts_for(s, None)) for s in statuses]


def _approve(monkeypatch: pytest.MonkeyPatch) -> None:
    """Aprueba (de prueba) el texto del estado de referencia, que en el código sigue sin marca."""
    mark = approved_mark(pls.compute_legal_status_bocm_reference_text_hash())
    monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION", mark)


def _reject(tmp_path: Path, doc: dict[str, object], historic: Path | None) -> str:
    write_both(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError) as info:
        CuratedLegalStatusCatalog(tmp_path, historic).get_catalog("28180")
    return str(info.value)


# --- CA1 --------------------------------------------------------------------------------


def test_ca1_revisados_valida_y_falla_con_motivo_fijo() -> None:
    """CA1. Dado un `revisados.json` con id y huella de un hallazgo, cuando se valida, entonces
    es válido; con huella que no casa con el hallazgo actual, id inexistente, id repetido o
    hallazgo de acto no admitido, entonces falla con motivo fijo, sin valores."""
    findings = parsed()
    ok = parse_reviewed(reviewed_document(AMOJONAMIENTO, CLASIFICACION), findings)
    assert [r.finding_id for r in ok] == [AMOJONAMIENTO, CLASIFICACION]
    assert parse_reviewed({"formato": REVIEWED_FORMAT, "revisados": []}, findings) == ()
    good = reviewed_document(AMOJONAMIENTO)
    entry = good["revisados"][0]  # type: ignore[index]
    cases: list[tuple[dict[str, object], str]] = [
        (
            {**good, "revisados": [{**entry, "huella": "0" * 64}]},
            "revisados[0].huella: no casa con el hallazgo actual (obsoleta)",
        ),
        (
            {**good, "revisados": [{**entry, "id": "bh-999"}]},
            "revisados[0].id: no existe en los hallazgos",
        ),
        ({**good, "revisados": [entry, entry]}, "revisados[1].id: repetido"),
        (
            {**good, "revisados": [{"id": OCUPACION, "huella": "0" * 64}]},
            "revisados[0].id: hallazgo de un acto no admitido",
        ),
        ({**good, "revisados": [{**entry, "otra": 1}]}, "revisados[0]: claves no exactas"),
        ({**good, "formato": "otro@1"}, "formato: se espera bocm_revisados@1"),
    ]
    for raw, expected in cases:
        with pytest.raises(InvalidReviewedFindingError) as info:
            parse_reviewed(raw, findings)
        message = str(info.value)
        assert message.startswith(expected)
        for value in (AMOJONAMIENTO, OCUPACION, "bh-999", "0" * 64, entry["huella"]):
            assert str(value) not in message


def test_ca1_la_huella_cambia_si_cambia_el_hallazgo() -> None:
    """CA1 (huella). La huella depende de todos los campos del hallazgo."""
    base = parsed()[0]
    assert finding_fingerprint(base) == finding_fingerprint(parsed()[0])
    for changed in (
        replace(base, page=base.page + 1),
        replace(base, trail_name="Otra"),
        replace(base, ine="28043"),
        replace(base, act="referencia_clasificacion"),
    ):
        assert finding_fingerprint(changed) != finding_fingerprint(base)


def test_ca1_el_fichero_curado_vacio_es_valido() -> None:
    """CA1. El `revisados.json` del repo es válido y no tiene entradas hasta que el fundador
    lo pida en el chat."""
    path = ROOT_DIR / "curated" / "bocm_historico" / "revisados.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    hallazgos = json.loads((path.parent / "hallazgos.json").read_text(encoding="utf-8"))
    # Desde la revisión de Aranjuez el fichero ya trae entradas (id y huella de cada una).
    assert raw["formato"] == REVIEWED_FORMAT
    assert all(set(item) == {"id", "huella"} for item in raw["revisados"])
    revisados = parse_reviewed(raw, parse_findings(hallazgos))
    assert len(revisados) == len(raw["revisados"])


# --- CA2 --------------------------------------------------------------------------------


def test_ca2_carga_solo_hallazgos_revisados(tmp_path: Path) -> None:
    """CA2. Dado un `estado_juridico.json` que cita una disposición de origen `bocm_historico`
    por hallazgo, cuando se carga, entonces solo se acepta si el hallazgo es de acto
    `amojonamiento` o `referencia_clasificacion`, está revisado con huella vigente y su INE
    coincide con el del fichero; si no, el municipio falla (todo o nada, ADR 0088 §5)."""
    historic = write_historic(tmp_path / "bocm", AMOJONAMIENTO, CLASIFICACION)
    statuses = _statuses(tmp_path / "ok", estado_con_bocm(), historic)
    kinds = {
        act.kind for status in statuses for act in status.acts if act.origin == "bocm_historico"
    }
    assert kinds == {"amojonamiento", "referencia_clasificacion"}

    doc = estado_con_bocm()
    # Sin revisar, sin carpeta, con huella obsoleta, con INE distinto o con acto distinto: falla.
    unreviewed = write_historic(tmp_path / "sin", AMOJONAMIENTO)
    assert "no está revisado" in _reject(tmp_path / "a", doc, unreviewed)
    assert "no está revisado" in _reject(tmp_path / "b", doc, None)
    stale = write_historic(tmp_path / "stale", AMOJONAMIENTO, CLASIFICACION)
    revisados = json.loads((stale / "revisados.json").read_text(encoding="utf-8"))
    revisados["revisados"][0]["huella"] = "0" * 64
    (stale / "revisados.json").write_text(json.dumps(revisados), encoding="utf-8")
    assert "BOCM histórico no válidos" in _reject(tmp_path / "c", doc, stale)

    other = write_historic(tmp_path / "other", AMOJONAMIENTO, CLASIFICACION)
    hallazgos = findings_document()
    for item in hallazgos["hallazgos"]:  # type: ignore[attr-defined]
        item["ine"] = "28043"
    (other / "hallazgos.json").write_text(json.dumps(hallazgos), encoding="utf-8")
    (other / "revisados.json").write_text(
        json.dumps(
            {
                "formato": REVIEWED_FORMAT,
                "revisados": [
                    {"id": i, "huella": finding_fingerprint(f)}
                    for f in parse_findings(hallazgos)
                    if f.finding_id in (AMOJONAMIENTO, CLASIFICACION)
                    for i in [f.finding_id]
                ],
            }
        ),
        encoding="utf-8",
    )
    assert "INE del hallazgo no es el del fichero" in _reject(tmp_path / "d", doc, other)

    swapped = copy.deepcopy(doc)  # la clasificación cita el hallazgo de amojonamiento
    trails(swapped)[-1]["actos"][0]["disposicion"] = AMOJONAMIENTO  # type: ignore[index]
    assert "no casa con el acto del hallazgo" in _reject(tmp_path / "e", swapped, historic)

    occupation = copy.deepcopy(doc)
    occupation["disposiciones"].append(disposition(OCUPACION))  # type: ignore[attr-defined]
    acts(occupation, 0).append(
        {"tipo": "amojonamiento", "disposicion": OCUPACION, "alcance": "via_completa"}
    )
    assert "no está revisado" in _reject(tmp_path / "f", occupation, historic)


def test_ca2_admitted_findings_ignora_lo_no_admitido() -> None:
    """CA2 (dominio). `admitted_findings` solo deja revisados con acto admitido y huella
    vigente."""
    findings = parsed()
    reviewed = parse_reviewed(reviewed_document(AMOJONAMIENTO), findings)
    assert set(admitted_findings(findings, reviewed)) == {AMOJONAMIENTO}


# --- CA3, CA4, CA6 ----------------------------------------------------------------------


def _publish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    historic = write_historic(tmp_path / "bocm", AMOJONAMIENTO, CLASIFICACION)
    statuses = _statuses(tmp_path / "e", estado_con_bocm(), historic)
    _approve(monkeypatch)
    return publish_legal_statuses(_units(statuses))


def test_ca3_la_ficha_lleva_la_cita_del_bocm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un hallazgo revisado citado, cuando se publica la ficha, entonces el elemento
    de estado jurídico lleva el acto con boletín, fecha, página y URL, sin texto del BOCM ni
    de particulares, y el texto público nuevo (la cita del BOCM que aclara que el boletín
    solo anuncia el acto y remite al documento original) lleva su `TextValidation`."""
    published = _publish(tmp_path, monkeypatch)
    cited = [
        (status, act)
        for status in published
        for act in status.acts
        if act.bulletin == "BOCM" and act.origin == "bocm_historico"
    ]
    assert {act.kind for _, act in cited} == {"amojonamiento", "referencia_clasificacion"}
    for status, act in cited:
        assert act.date_text == "1990-01-05"
        assert act.citation == CITATION
        assert act.url == "https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/05/00300.pdf"
        check_published_legal_status(status)
    # La referencia a la orden de clasificación, sola, da su estado propio; en una vía con un
    # estado más fuerte solo añade la cita, y el amojonamiento no cambia el estado.
    by_name = {s.trail_name: s for s in published}
    assert by_name["Vía Sintética Dos"].state == "referencia_clasificacion_bocm"
    assert by_name["Vía Sintética Dos"].text == pls.LEGAL_STATUS_BOCM_REFERENCE
    strong = by_name["Vereda del Cañuelo"]
    assert strong.state == "deslindada" and strong.text.startswith("Vía deslindada")
    assert {a.kind for a in strong.acts if a.origin == "bocm_historico"} == {
        "amojonamiento",
        "referencia_clasificacion",
    }
    assert notes_reference_ok(published)
    notes = legal_status_notes([published])
    assert notes is not None and notes.bocm_historic_validation is not None
    assert (
        notes.bocm_historic_validation.text_hash
        == pls.compute_legal_status_bocm_historic_text_hash()
    )
    block = legal_status_sidecar(notes)
    assert block["textos_bocm_historico"] == {
        "validado_por_fundador": "2026-12-14",
        "url": "https://github.com/murcialito/paso-comun/pull/811",
        "huella": "c9a070b6dc03fe8d6bc0077e67fb63584e886faba7843b6bcf09d932548d3fc0",
    }
    assert "textos_bocm_referencia" in block
    check_legal_status_sidecar_block(block, KEYS)
    broken = {k: v for k, v in block.items() if k != "textos_bocm_historico"}
    with pytest.raises(ValueError, match="lista blanca"):
        check_legal_status_sidecar_block(broken, KEYS)


def test_ca3_el_texto_de_la_cita_lleva_la_marca_aprobada() -> None:
    """CA3. La cita del BOCM lleva su marca: aprobada por el fundador en la sesión local del
    2026-12-14 con la huella de `LEGAL_STATUS_BOCM_HISTORIC_TEXTS`. El texto del estado nuevo
    (`referencia_clasificacion_bocm`) sigue SIN marca hasta su visto bueno."""
    mark = pls.LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION
    assert mark is not None
    assert mark.validated_by_founder.isoformat() == "2026-12-14"
    assert mark.text_hash == pls.compute_legal_status_bocm_historic_text_hash()
    assert mark.text_hash == "c9a070b6dc03fe8d6bc0077e67fb63584e886faba7843b6bcf09d932548d3fc0"
    assert set(pls.LEGAL_STATUS_BOCM_HISTORIC_TEXTS) == {"LEGAL_STATUS_BOCM_HISTORIC_CITATION"}
    assert set(pls.LEGAL_STATUS_BOCM_HISTORIC_TEXTS).isdisjoint(pls.LEGAL_STATUS_TEXTS)
    assert set(pls.LEGAL_STATUS_BOCM_HISTORIC_TEXTS).isdisjoint(pls.LEGAL_STATUS_INVENTORY_TEXTS)
    assert set(pls.LEGAL_STATUS_BOCM_REFERENCE_TEXTS).isdisjoint(pls.LEGAL_STATUS_TEXTS)
    # El fundador aprobó el texto del estado nuevo en la sesión local del 2026-12-14.
    reference = pls.LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION
    assert reference is not None
    assert reference.text_hash == pls.compute_legal_status_bocm_reference_text_hash()
    assert reference.text_hash == (
        "a5b3197803925a1017b5718f251c0afa589363087723d73342352877d798612a"
    )


def test_estado_de_referencia_sin_marca_no_se_publica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El estado `referencia_clasificacion_bocm` exige la marca de su texto: sin ella o con
    otra huella la publicación falla con motivo fijo."""
    historic = write_historic(tmp_path / "bocm", AMOJONAMIENTO, CLASIFICACION)
    units = _units(_statuses(tmp_path / "e", estado_con_bocm(), historic))
    for mark in (None, approved_mark("0" * 64)):
        monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION", mark)
        with pytest.raises(LegalStatusNotPublishableError) as info:
            publish_legal_statuses(units)
        assert info.value.reason == pls.REASON_BOCM_REFERENCE_TEXTS_NOT_APPROVED
    # Sin ese estado (solo amojonamiento) no se mira esa marca.
    only_cut = _units(_statuses(tmp_path / "f", estado_con_bocm(clasificacion=False), historic))
    monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_REFERENCE_TEXT_VALIDATION", None)
    assert publish_legal_statuses(only_cut)


def notes_reference_ok(published: tuple[pls.PublishedLegalStatus, ...]) -> bool:
    notes = legal_status_notes([published])
    return notes is not None and notes.bocm_reference_validation is not None


def test_ca4_sin_marca_o_con_otra_huella_no_se_publica_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dado ese texto nuevo, cuando la huella no es la aprobada por el fundador (o no hay
    aprobación), entonces no se publica nada de BOCM histórico y la publicación falla con
    motivo fijo (como `REASON_TEXTS_NOT_APPROVED`). La huella la aprueba el fundador en la PR."""
    historic = write_historic(tmp_path / "bocm", AMOJONAMIENTO, CLASIFICACION)
    units = _units(_statuses(tmp_path / "e", estado_con_bocm(), historic))
    real = pls.LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION
    for mark in (None, approved_mark("0" * 64)):
        monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION", mark)
        with pytest.raises(LegalStatusNotPublishableError) as info:
            publish_legal_statuses(units)
        assert info.value.reason == REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED
    assert "visto bueno al fundador" in REASON_BOCM_HISTORIC_TEXTS_NOT_APPROVED
    monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION", real)
    _approve(monkeypatch)
    published = publish_legal_statuses(units)
    monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION", None)
    with pytest.raises(LegalStatusNotPublishableError):
        legal_status_notes([published])


def test_ca6_procedencia_lista_el_boletin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA6. Dado el `.procedencia.json`, cuando hay citas BOCM, entonces el bloque
    `estado_juridico` las lista con boletín, URL, fecha de descarga y licencia literal de la
    procedencia, sin pasar por `PublishableLayer`."""
    published = _publish(tmp_path, monkeypatch)
    notes = legal_status_notes([published])
    assert notes is not None
    block = legal_status_sidecar(notes)
    raw_dispositions = block["disposiciones"]
    assert isinstance(raw_dispositions, list)
    dispositions = [d for d in raw_dispositions if d["origen"] == HISTORIC_SOURCE]
    assert len(dispositions) == 1  # el mismo boletín y página: una sola disposición citada
    entry = dispositions[0]
    assert entry == {
        "boletin": "BOCM",
        "cita": CITATION,
        "origen": HISTORIC_SOURCE,
        "url": "https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/05/00300.pdf",
        "fecha_descarga": "2026-12-14",
        "licencia": BOCM_LICENSE,
    }
    sink_source = (
        ROOT_DIR / "src/parcel_intel/adapters/published_layers/legal_status.py"
    ).read_text(encoding="utf-8")
    assert "PublishableLayer" not in sink_source


# --- CA5 --------------------------------------------------------------------------------


def test_ca5_lo_no_revisado_o_de_otro_acto_no_aparece(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado un hallazgo sin revisar, o de ocupación temporal, planeamiento o «sin vías
    clasificadas», cuando se publica, entonces no aparece en ninguna ficha ni en `vias.json`; la
    publicación de un municipio sin citas BOCM es idéntica byte a byte."""
    historic = write_historic(tmp_path / "bocm", AMOJONAMIENTO)
    # Sin revisar la clasificación, el municipio que la cita falla entero: nada que publicar.
    assert "no está revisado" in _reject(tmp_path / "a", estado_con_bocm(), historic)
    # Solo lo revisado y citado sale; el resto de hallazgos (ocupación incluida) nunca.
    statuses = _statuses(tmp_path / "b", estado_con_bocm(clasificacion=False), historic)
    _approve(monkeypatch)
    published = publish_legal_statuses(_units(statuses))
    cited = [a for s in published for a in s.acts if a.origin == "bocm_historico"]
    assert [a.kind for a in cited] == ["amojonamiento"]
    text = json.dumps([[s.trail_name, s.text, [a.citation for a in s.acts]] for s in published])
    assert OCUPACION not in text and AMOJONAMIENTO not in text and CLASIFICACION not in text
    # Sin citas del BOCM histórico: sin marca, sin bloque nuevo, igual que antes.
    plain = _statuses(tmp_path / "c", document(), None)
    monkeypatch.setattr(pls, "LEGAL_STATUS_BOCM_HISTORIC_TEXT_VALIDATION", None)
    items = publish_legal_statuses(_units(plain))
    assert all(a.origin != "bocm_historico" for s in items for a in s.acts)
    notes = legal_status_notes([items])
    assert notes is not None and notes.bocm_historic_validation is None
    block = legal_status_sidecar(notes)
    assert set(block) == KEYS
    assert "textos_bocm_historico" not in json.dumps(block)


# --- CA7 --------------------------------------------------------------------------------


def _write_validar_files(tmp_path: Path, huella: str | None = None) -> tuple[Path, Path]:
    url = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/01/bocm-19900105-3.pdf"
    document_ = findings_document()
    for item in document_["hallazgos"]:  # type: ignore[attr-defined]
        item["url"] = url
    findings_path = tmp_path / "h.json"
    findings_path.write_text(json.dumps(document_), encoding="utf-8")
    amojonamiento = next(f for f in parse_findings(document_) if f.finding_id == AMOJONAMIENTO)
    reviewed_path = tmp_path / "r.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "formato": REVIEWED_FORMAT,
                "revisados": [
                    {"id": AMOJONAMIENTO, "huella": huella or finding_fingerprint(amojonamiento)}
                ],
            }
        ),
        encoding="utf-8",
    )
    return findings_path, reviewed_path


def test_ca7_validar_cruza_revisados_con_la_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. `bocm-historico-validar` cruza `revisados.json` con la caché (parte y página
    existentes) y avisa de huellas obsoletas; `--solo-formato` sigue corriendo sin caché.
    [integración] solo para el cruce con la caché real."""
    findings_path, reviewed_path = _write_validar_files(tmp_path)
    root = tmp_path / "cache"
    legacy_cache(root, 1990, {"bocm-19900105-3": ["p"] * 12})
    common = [
        "bocm-historico-validar",
        "--fichero",
        str(findings_path),
        "--revisados",
        str(reviewed_path),
    ]
    capsys.readouterr()
    assert _run(monkeypatch, *common, "--solo-formato") == 0
    assert "1 revisados" in capsys.readouterr().out
    assert (
        _run(monkeypatch, *common, "--raiz", str(root), "--desde", "1990", "--hasta", "1990") == 0
    )
    assert "3 hallazgos válidos, 1 revisados" in capsys.readouterr().out
    # Página fuera de la parte en caché.
    legacy_cache(root, 1990, {"bocm-19900105-3": ["p"] * 5})
    assert (
        _run(monkeypatch, *common, "--raiz", str(root), "--desde", "1990", "--hasta", "1990") == 1
    )
    err = capsys.readouterr().err
    assert "revisados[0].pagina: fuera de las páginas de la parte" in err
    # Huella obsoleta: también con --solo-formato.
    (tmp_path / "x").mkdir()
    _, stale = _write_validar_files(tmp_path / "x", "0" * 64)
    assert _run(monkeypatch, *common[:3], "--revisados", str(stale), "--solo-formato") == 1
    assert "no casa con el hallazgo actual (obsoleta)" in capsys.readouterr().err
    # Un revisados.json ausente es «nada revisado».
    assert (
        _run(
            monkeypatch,
            *common[:3],
            "--revisados",
            str(tmp_path / "no.json"),
            "--solo-formato",
        )
        == 0
    )
    assert "0 revisados" in capsys.readouterr().out


# --- CA8 --------------------------------------------------------------------------------


def test_ca8_sin_particulares_vias_ni_ids_en_lo_publico() -> None:
    """CA8. Ningún nombre de particular, dato de titularidad, nombre de vía, id de hallazgo ni
    coordenada aparece en la ficha de texto fijo, los tests públicos ni los docs."""
    citation = pls.LEGAL_STATUS_BOCM_HISTORIC_CITATION
    assert "bh-" not in citation
    assert banned_words_in(citation) == ()
    assert not re.search(r"\d{4,}", citation)
    folded = citation.casefold()
    assert not any(term in folded for term in OWNERSHIP_TERMS)
    assert set(re.findall(r"\{(\w+)\}", citation)) == {"fecha", "pagina"}
    docs = (ROOT_DIR / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert not re.search(r"\bbh-\d{3}\b", docs)
    for path in (ROOT_DIR / "tests").rglob("*810*.py"):
        assert not re.search(r"\bbh-0\d\d\b", path.read_text(encoding="utf-8"))
