"""Historia #751: la ficha de la vía explica también los recortes por suelo de infraestructuras
(quinto texto de contexto retirado, `contexto_retirado@2`). Fixtures sintéticas: el escenario de
#416/#706 y objetos de dominio en línea. Los textos son propuesta hasta el visto bueno del
fundador: aquí se les pone una marca de prueba con su huella actual (nunca la marca real)."""

import json
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    check_withdrawn_context_document,
    withdrawal_sidecar,
    withdrawn_context_document,
)
from parcel_intel.domain import withdrawn_context as wc
from parcel_intel.domain.piece_withdrawal import (
    WITHDRAWAL_REASONS,
    InfrastructureCrossing,
    withdrawal_notes,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from tests.acceptance import test_historia_730 as h730
from tests.acceptance.test_historia_416 import (
    SIN_EJE,
    SOLAPE,
    _entry,
    _publish,
    _synthetic_entry,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    pipeline,
    published,
)
from tests.acceptance.test_historia_706 import (
    _best_piece,
    _infra_signals,
    _middle,
    _piece,
    _piece_lengths,
    _sources,
    _w,
)
from tests.km_support import k0
from tests.site.nodo import run_node_tests

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
FAKE_URL = "https://example.invalid/prueba-751"
EXPECTED_INFRA = (
    "La vía cruza suelo reservado a infraestructuras (una autovía o un ferrocarril); "
    "comprobar si hay paso habilitado."
)


def _approve(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    """Marca de prueba con la huella de hoy (CA9: ningún test depende de la marca del módulo)."""
    mark = TextValidation(date(2026, 12, 10), FAKE_URL, wc.compute_withdrawn_context_text_hash())
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", mark)
    return mark


def _publish_crossed(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    crossings: dict[tuple[str, int], Any],
    changes: list[tuple[str, int, str]] | None = None,
) -> Path:
    signals = _infra_signals(pipeline, tmp_path / "senales", crossings, changes)
    code, _, err = _publish(pipeline, tmp_path / "site", signals)
    assert code == 0, err
    return tmp_path / "site"


def _block(site: Path) -> dict[str, Any]:
    document: dict[str, Any] = _load(site / "discrepancias" / f"{INE}.geojson")
    block: dict[str, Any] = document["properties"]["contexto_retirado"]
    return block


def _crossings(
    pipeline: dict[str, Path],  # noqa: F811
    k_solape: int | None = None,
) -> dict[tuple[str, int], Any]:
    k, length = _best_piece(pipeline, SOLAPE)
    sin_eje = _piece_lengths(pipeline, SIN_EJE)
    return {
        (SOLAPE, k if k_solape is None else k_solape): _middle(length, 40.0),
        (SIN_EJE, 0): _middle(sin_eje[0], 40.0),
    }


def test_ca1_via_con_solo_recorte_de_infraestructura(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA1. Dado un municipio con un indicio de vía cuyo único recorte es un cruce con infraestructura (sin trozos retirados por #416) y la marca vigente, cuando se publica, entonces la colección lleva `contexto_retirado@2` con esa vía y un único texto con motivo `infraestructura`, sin km, metros, recuentos ni ids de indicio."""
    mark = _approve(monkeypatch)
    site = _publish_crossed(pipeline, tmp_path, _crossings(pipeline))
    block = _block(site)
    assert block["formato"] == "contexto_retirado@2"
    assert block["encabezado"] == wc.WITHDRAWN_CONTEXT_HEADER
    # #792: el «sin eje» del escenario es SINTÉTICO y no es una vía pecuaria (antes lo era la
    # astilla real 2801309): su cruce no suma una vía al bloque, solo la del SOLAPE.
    assert _entry(pipeline, SIN_EJE).route_id is None
    routes = {str(_entry(pipeline, SOLAPE).route_id)}
    assert {v["via"] for v in block["vias"]} == routes
    for item in block["vias"]:
        assert item["textos"] == [{"motivo": "infraestructura", "texto": EXPECTED_INFRA}]
    text = json.dumps(block, ensure_ascii=False)
    bare = re.sub(r"vp-\d+", "", text.replace("contexto_retirado@2", ""))
    assert not any(ch.isdigit() for ch in bare)
    sidecar = _load(site / "discrepancias" / f"{INE}.geojson.procedencia.json")
    assert sidecar["contexto_retirado"] == {
        "formato": "contexto_retirado@2",
        "textos": {
            "validado_por_fundador": "2026-12-10",
            "url": FAKE_URL,
            "huella": mark.text_hash,
        },
        "vias": len(routes),
    }


def test_ca2_infraestructura_al_final_y_sin_texto_si_no_recorta_nada(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Dada una vía con trozos retirados por #416 y también cruces, cuando se publica, entonces su `textos` lleva los de #416 en el orden fijo de `WITHDRAWAL_REASONS` y al final el de infraestructura; sin cruces o con cruces que no recortan nada (sin proyección o ya retirados por #416), no hay texto de infraestructura."""
    _approve(monkeypatch)
    # SOLAPE: el trozo 1 se retira (urbano) y el cruce cae en otro trozo con km.
    site = _publish_crossed(
        pipeline,
        tmp_path,
        {(SOLAPE, 2): _middle(_piece_lengths(pipeline, SOLAPE)[2], 40.0)},
        [(SOLAPE, 1, "suelo_urbano")],
    )
    route = str(_entry(pipeline, SOLAPE).route_id)
    [item] = [v for v in _block(site)["vias"] if v["via"] == route]
    assert [t["motivo"] for t in item["textos"]] == [
        "suelo_urbano_o_urbanizable",
        "infraestructura",
    ]
    assert item["textos"][-1]["texto"] == EXPECTED_INFRA
    assert WITHDRAWAL_REASONS.index("suelo_urbano") >= 0  # el orden fijo viene de #416
    # Sin cruces: ningún texto de infraestructura.
    site2 = _publish_crossed(pipeline, tmp_path / "sin", {}, [(SOLAPE, 1, "suelo_urbano")])
    [item2] = [v for v in _block(site2)["vias"] if v["via"] == route]
    assert [t["motivo"] for t in item2["textos"]] == ["suelo_urbano_o_urbanizable"]
    # Cruces que no recortan nada: ya retirados por #416 o sin proyección.
    entry = _synthetic_entry()
    retired = _w(
        _piece(0),
        _piece(1, reason="suelo_urbano"),
        _piece(2),
        crossings=(InfrastructureCrossing(1, ((10.0, 60.0),), 50.0, k0((400.0, 450.0))),),
    )
    notes = withdrawal_notes({entry.record_id: retired}, {entry.record_id: entry}, _sources())
    assert notes.infrastructure_routes == ()
    assert notes.by_route == ((str(entry.route_id), ("suelo_urbano",)),)
    unmapped = replace(_w(_piece(0), _piece(1), _piece(2)), crossings_unmapped=2)
    notes = withdrawal_notes({entry.record_id: unmapped}, {entry.record_id: entry}, _sources())
    assert notes.infrastructure_routes == ()


def test_ca3_indicio_sin_via_no_genera_seccion() -> None:
    """CA3. Dado un cruce en un indicio sin vía pecuaria, cuando se publica, entonces no genera sección (igual que `by_route` hoy)."""
    entry = replace(_synthetic_entry(), route_id=None, stretches=(), pieces=())  # sin eje
    crossing = InfrastructureCrossing(0, ((100.0, 150.0),), 50.0, k0((100.0, 150.0)))
    withdrawal = _w(_piece(0), _piece(1), _piece(2), crossings=(crossing,))
    notes = withdrawal_notes({entry.record_id: withdrawal}, {entry.record_id: entry}, _sources())
    assert notes.infrastructure_crossings == 1  # se cuenta, pero no tiene vía
    assert notes.infrastructure_routes == ()
    assert wc.withdrawn_context_notes(notes.by_route, notes.infrastructure_routes) is None
    # Con vía, la misma señal sí la recoge, una sola vez aunque haya varios indicios.
    with_route = _synthetic_entry()
    notes = withdrawal_notes(
        {with_route.record_id: withdrawal}, {with_route.record_id: with_route}, _sources()
    )
    assert notes.infrastructure_routes == (str(with_route.route_id),)


def test_ca4_la_senal_viaja_en_su_campo_y_no_cambia_lo_demas(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA4. `WithdrawalReason`, `WITHDRAWAL_REASONS` y `by_route` no cambian; la señal viaja en un campo propio de `WithdrawalNotes`, y el `.procedencia.json` y el resumen no llevan ids de vía; el bloque `contexto_retirado` del `.procedencia.json` pasa a `formato @2` y su recuento de vías cuenta también las de infraestructura."""
    assert WITHDRAWAL_REASONS == (
        "parcelacion_catalogada",
        "zona_edificada",
        "suelo_urbano",
        "suelo_urbanizable",
    )
    entry = _synthetic_entry()
    crossing = InfrastructureCrossing(0, ((100.0, 150.0),), 50.0, k0((100.0, 150.0)))
    notes = withdrawal_notes(
        {entry.record_id: _w(_piece(0), _piece(1), _piece(2), crossings=(crossing,))},
        {entry.record_id: entry},
        _sources(),
    )
    assert notes.by_route == ()  # solo motivos de #416
    assert notes.infrastructure_routes == (str(entry.route_id),)
    assert str(entry.route_id) not in json.dumps(withdrawal_sidecar(notes))
    # Resumen del comando: sin ids de vía y con la huella nueva.
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", None)
    signals = _infra_signals(pipeline, tmp_path / "senales", _crossings(pipeline))
    code, out, err = _publish(pipeline, tmp_path / "site", signals)
    assert code == 0, err
    huella = wc.compute_withdrawn_context_text_hash()
    assert "vías con trozos retirados o recortados por infraestructura" in out
    assert f"textos sin la marca del fundador (huella {huella}); no se publica" in out
    assert not re.search(r"vp-\d+", out)
    sidecar = _load(tmp_path / "site" / "discrepancias" / f"{INE}.geojson.procedencia.json")
    block = sidecar["contexto_retirado"]
    assert block["formato"] == "contexto_retirado@2" and block["textos"] is None
    # una sola vía con cruce (#792: el segundo cruce es del indicio sintético, que no es vía),
    # aunque no salga el bloque
    assert block["vias"] == 1


def test_ca5_huella_de_cinco_entradas_y_marca_caducada(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA5. Dados el encabezado nuevo y el quinto texto, cuando se calcula la marca, entonces la huella cubre las cinco entradas de `WITHDRAWN_CONTEXT_TEXTS` (encabezado y cuatro textos distintos); con la marca de #730 (huella anterior) o sin marca no sale el bloque, el resumen da la huella nueva y nada falla; sin palabras vetadas (`banned_words_in`) y sin titularidad."""
    assert set(wc.WITHDRAWN_CONTEXT_TEXTS) == {
        "ENCABEZADO",
        "PARCELACION_CATALOGADA",
        "ZONA_EDIFICADA",
        "SUELO_URBANO_O_URBANIZABLE",
        "INFRAESTRUCTURA",
    }
    assert len(set(wc.WITHDRAWN_CONTEXT_TEXTS.values())) == 5
    assert wc.WITHDRAWN_CONTEXT_TEXTS["INFRAESTRUCTURA"] == EXPECTED_INFRA
    assert "infraestructuras" in wc.WITHDRAWN_CONTEXT_HEADER
    assert len(wc.withdrawn_context_text_fingerprint().split("\n")) == 5
    assert wc.withdrawn_context_text_problems() == ()
    for text in wc.WITHDRAWN_CONTEXT_TEXTS.values():
        assert banned_words_in(text) == ()
        assert not re.search(r"(?i)propietari|titular|sociedad", text)
    # La marca de #730 (huella de los cuatro textos antiguos) ya no casa.
    old = TextValidation(
        date(2026, 12, 10),
        "https://github.com/murcialito/paso-comun/issues/730#issuecomment-7580015060",
        "7c7988ce761fd408817c5deadcc80a87d9592f1410d90bd0e15de4cf6ec08fe9",
    )
    monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION", old)
    assert not wc.withdrawn_context_texts_approved(old)
    assert wc.withdrawn_context((), ("vp-1",)) is None
    notes = wc.withdrawn_context_notes((), ("vp-1",))
    assert notes == wc.WithdrawnContextNotes(routes=1, validation=None)
    # La marca vigente del módulo, si existe, casa con la huella de hoy.
    monkeypatch.undo()
    mark = wc.WITHDRAWN_CONTEXT_TEXT_VALIDATION
    assert mark is None or mark.text_hash == wc.compute_withdrawn_context_text_hash()


def test_ca6_el_visor_pinta_la_seccion_con_texto_de_infraestructura(tmp_path: Path) -> None:
    """CA6. Dado el visor con datos `@2`, cuando se abre la ficha de una vía con texto de infraestructura, entonces la sección lleva el encabezado y una viñeta por texto en orden de motivo, también tras unir varios municipios; el visor sigue leyendo `@1` y no guarda copia de los textos. Una forma `@2` no válida (motivo desconocido, texto vacío) no aporta nada y no rompe la ficha."""
    result = run_node_tests("H751 CA6", tmp_path / "node")
    assert result.returncode == 0 and result.passed >= 4, result.output


def test_ca7_el_sink_valida_las_formas_del_miembro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. Dado `test_historia_96::test_ca6` (que audita los ficheros reales de `site/` con una lista blanca de propiedades de colección), cuando entra el formato `@2`, entonces la lista y el chequeo de formas del sink (`check_withdrawn_context_document`) se actualizan y el test sigue en verde con los datos publicados."""
    _approve(monkeypatch)
    context = wc.withdrawn_context((("vp-1", ("zona_edificada",)),), ("vp-1", "vp-2"))
    assert context is not None
    document = withdrawn_context_document(context)
    check_withdrawn_context_document(document)  # no lanza
    assert document["formato"] == "contexto_retirado@2"
    bad_motive = json.loads(json.dumps(document))
    bad_motive["vias"][0]["textos"][0]["motivo"] = "otro"
    unordered = json.loads(json.dumps(document))
    unordered["vias"][0]["textos"].reverse()
    empty = json.loads(json.dumps(document))
    empty["vias"][0]["textos"][0]["texto"] = ""
    plain = json.loads(json.dumps(document))
    plain["vias"][0]["textos"] = ["texto suelto"]
    extra = json.loads(json.dumps(document))
    extra["vias"][0]["textos"][0]["km"] = 1
    for malo in (bad_motive, unordered, empty, plain, extra):
        with pytest.raises(ValueError):
            check_withdrawn_context_document(malo)
    # La auditoría de #96 sobre los ficheros reales sigue en verde (lista blanca con el miembro).
    from tests.acceptance.test_historia_96 import auditar_discrepancias

    assert auditar_discrepancias(ROOT / "site" / "datos" / "discrepancias") == []


def test_ca8_kit_qfield_gpx_paquete_y_lector_admiten_el_miembro_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. Kit, QField, `gpx.js`, `paquete-indicios` y el lector admiten el miembro `@2` como propiedad de colección sin exportarlo (como en #730 CA4)."""
    # El test de #730 CA4 ya usa un miembro `@2` con textos con clave de motivo.
    h730.test_ca4_kit_qfield_gpx_paquete_y_lector_admiten_el_miembro(tmp_path, monkeypatch)


def test_ca9_los_tests_fijan_la_marca_de_forma_explicita() -> None:
    """CA9. Los tests que asumían marca `None` o la huella anterior fijan la marca de forma explícita; ninguno depende del valor del módulo."""
    for name in ("test_historia_730.py", "test_historia_751.py"):
        source = (ROOT / "tests" / "acceptance" / name).read_text(encoding="utf-8")
        assert 'monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION"' in source, name
    unit = (ROOT / "tests" / "domain" / "test_withdrawn_context.py").read_text(encoding="utf-8")
    assert 'monkeypatch.setattr(wc, "WITHDRAWN_CONTEXT_TEXT_VALIDATION"' in unit


@pytest.mark.integration
def test_ca10_site_datos_solo_cambia_con_la_marca_del_fundador() -> None:
    """CA10. [integración] No se escribe en `site/datos/` hasta tener la marca del fundador; con ella, una pasada de `publicar-discrepancias` en los 7 municipios deja `@2` y la sección en 28052 con el texto de infraestructura."""
    mark = wc.WITHDRAWN_CONTEXT_TEXT_VALIDATION
    directory = ROOT / "site" / "datos" / "discrepancias"
    formats = set()
    for path in sorted(directory.glob("*.geojson")):
        block = _load(path)["properties"].get("contexto_retirado")
        if block is not None:
            formats.add(block["formato"])
    if mark is None:
        assert formats <= {"contexto_retirado@1"}  # el bloque ya publicado no se toca
        return
    assert formats == {"contexto_retirado@2"}
    block = _load(directory / "28052.geojson")["properties"]["contexto_retirado"]
    assert any(t["texto"] == EXPECTED_INFRA for via in block["vias"] for t in via["textos"])


def test_ca11_visor_con_colecciones_1_y_2_mezcladas(tmp_path: Path) -> None:
    """CA11. (arquitecto) Dado el visor con colecciones `@1` y `@2` mezcladas que nombran la misma vía (transición), cuando se abre su ficha, entonces los textos `@2` salen en el orden fijo de motivos, los `@1` se unen después con el algoritmo de #730 sin repetir texto, el encabezado es el de la primera colección `@2` que aporta (si no hay, el de la primera `@1`), y una entrada `@2` con un motivo repetido, desconocido o fuera de orden no aporta nada en esa colección."""
    result = run_node_tests("H751 CA11", tmp_path / "node")
    assert result.returncode == 0 and result.passed == 1, result.output
