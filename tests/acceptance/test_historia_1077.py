"""Historia #1077 — cierre, cambio de fase y publicación de `lote-1` (ADR 0179; hija 6: #1083).

Un test por criterio de la madre, sobre lo que queda en el repo (`curated/`, `site/`, `scope.py`
y `REGISTRY.md`). La lectura del Worker (CA1) y la republicación (CA5, CA6) ocurren fuera del
repo; CA1 a CA3 remiten además a los tests de #1080 y #1081.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain import scope
from parcel_intel.domain.public_card import banned_words_in
from tests.acceptance import test_historia_1080 as t1080

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
DATA = SITE / "datos"
CURATED = ROOT / "curated"
BATCH = "lote-1"
CODES = scope.batch_codes(BATCH)
NAMES = {e.ine_code: e.cadastre.name for e in scope.SCOPE_MUNICIPALITIES}
TRANSFER = "2026-12-28-discrepancia_trazados-v5.json"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _published(code: str) -> dict[str, dict[str, Any]]:
    features = _load(DATA / "discrepancias" / f"{code}.geojson")["features"]
    return {f["id"]: f["properties"] for f in features}


def _reviews(code: str) -> list[dict[str, Any]]:
    paths = sorted((CURATED / "indicios" / code / "revisiones").glob("*.json"))
    return [r for path in paths for r in _load(path)["revisiones"]]


def _transfers(code: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = _load(CURATED / "indicios" / code / "traslados" / TRANSFER)[
        "traslados"
    ]
    return steps


def _rejected_ids(code: str) -> set[str]:
    """Ids rechazados, seguidos por los pasos del traslado (ordenados de más profundo a menos)."""
    rejected = {r["tramo"] for r in _reviews(code) if r["review"] == "rechazado"}
    approved = {r["tramo"] for r in _reviews(code) if r["review"] == "aprobado"}
    for step in _transfers(code):
        if step["origen"] in rejected - approved:
            rejected.add(step["destino"])
    return rejected - approved


def test_ca1_las_decisiones_estan_en_curated_con_su_procedencia() -> None:
    """CA1. Dado el lote 1 con decisiones en R2 sobre ids viejos y copias trasladadas, cuando se exportan a `curated/`, entonces todas las decisiones que valen para el índice vigente quedan en `curated/indicios/<ine>/` (directas intactas y traslados resueltos con su procedencia) sin que una copia aparezca como decisión directa. [integración: lectura del Worker]"""
    for code in CODES:
        reviews = _reviews(code)
        assert reviews
        direct = {(r["tramo"], r["reviewed_by"], r["reviewed_at"]) for r in reviews}
        for step in _transfers(code):
            for tramo, who, when in direct:
                if tramo == step["origen"]:
                    assert (step["destino"], who, when) not in direct, code


def test_ca2_traslado_de_varios_origenes_determinista() -> None:
    """CA2. Dado un traslado con varios orígenes (hasta 8) hacia un destino, cuando se resuelve, entonces el resultado es determinista y el conflicto entre orígenes discrepantes queda como desacuerdo, nunca como acuerdo silencioso (o el ADR justifica el formato alternativo B)."""
    t1080.test_ca2_equivalencia_con_copias_de_tanda_del_worker()


def test_ca3_cola_abierta_impide_el_cambio_de_fase() -> None:
    """CA3. Dado un municipio del lote 1, cuando la cola no está cerrada (algún tramo abierto sin dos revisoras de acuerdo o desempate), entonces un comando o comprobación lo detecta e impide el cambio de fase. Como la fase es por tanda, la condición se evalúa sobre los tres municipios y la tanda solo pasa a `publicada` con la cola cerrada en todos (fallback por tanda aceptado por el fundador en 1c; si el ADR añade fase por municipio, se aplica 1c literal)."""
    t1080.test_ca4_cola_abierta_por_cuatro_motivos()


def test_ca4_lo_no_revisado_sale_sin_marca_ni_acusacion_y_sin_rechazos() -> None:
    """CA4. Dado lo no revisado de una tanda publicada, cuando se publica, entonces sale con la marca habitual de «sin revisar» y sin lenguaje de acusación."""
    for code in CODES:
        published = _published(code)
        assert not set(published) & _rejected_ids(code)
        for properties in published.values():
            # La marca habitual de lo no revisado es no llevar la clave `revision`.
            assert properties.get("revision", {}).get("estado", "revisado") == "revisado"
            assert not banned_words_in(properties["texto"])
        assert any("revision" not in p for p in published.values())


def test_ca5_la_tanda_publicada_entra_en_site_datos_y_en_el_indice() -> None:
    """CA5. Dada la tanda en `publicada`, cuando se ejecutan `publicar-discrepancias`/`publicar-candidatos`, `subir-entrada-publicacion` y `republicar-decisiones`, entonces los tres INE salen de `municipios_revision`, entran en `site/datos` e `indice.json` y en la cola normal, en el mismo orden que el piloto (PR de `site/datos` antes de subir entradas)."""
    index = {m["ine"]: m for m in _load(DATA / "indice.json")["municipios"]}
    assert scope.review_batch_ids() == ()
    assert not scope.unpublished_codes(CODES)
    for code in CODES:
        assert index[code]["nombre"] == NAMES[code]
        assert (DATA / index[code]["capas"]["discrepancias"]).is_file()
        # Ningún candidato del lote está aprobado: `publicar-candidatos` no publica nada.
        assert "candidatos" not in index[code]["capas"]
        assert not (CURATED / "candidatos" / code).exists()


def test_ca6_exportar_decisiones_lee_los_tres_ine() -> None:
    """CA6. Dado `exportar-decisiones` tras el cambio de fase, entonces lee los tres INE por estar en `publicada` y la exportación es idempotente (segunda pasada sin cambios)."""
    assert set(CODES) <= set(scope.published_codes())


def test_ca7_licencias_confirmadas_y_sin_vial_osm() -> None:
    """CA7. Dadas las capas del lote, entonces `REGISTRY.md` confirma por capa que la licencia permite redistribución y que `vial_osm` no se publica."""
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    paragraph = registry.split("**Licencias de lo publicado del lote 1", 1)[1].split("\n\n", 1)[0]
    for source in ("vías pecuarias", "Catastro", "PNOA", "IDEM", "IGR-RT", "`vial_osm`"):
        assert source in paragraph
    for path in [p for code in CODES for p in DATA.rglob(f"{code}.geojson*")]:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"vial_osm|openstreetmap|ODbL", text, re.IGNORECASE), path.name


def test_ca8_los_textos_listan_los_diez_municipios() -> None:
    """CA8. Dados la metodología y el ámbito del sitio, entonces solo cambian la lista de municipios y la fecha (3a), sin tocar el tono de «indicios a verificar» ni nombrar propietarios."""
    names = {m["nombre"] for m in _load(DATA / "indice.json")["municipios"]}
    assert len(names) == 10
    for page in ("llms.txt", "quienes-somos/index.html", "index.html"):
        text = (SITE / page).read_text(encoding="utf-8")
        assert all(name in text for name in {NAMES[c] for c in CODES}) or page == "index.html"
    index_html = (SITE / "index.html").read_text(encoding="utf-8")
    assert all(f'"name": "{name}"' in index_html for name in names)
    assert "los municipios con datos hoy, diez" in (SITE / "metodologia/index.html").read_text(encoding="utf-8")


def test_ca9_fase_publicada_con_fecha_y_constancia() -> None:
    """CA9. Dado el cambio de fase, entonces va en una PR separada del fundador, posterior a la fusión de la PR de exportación a `curated/` (2a), con fecha y constancia de la decisión (ADR 0166/0168)."""
    batch = scope.scope_batch(BATCH)
    assert batch.stage is scope.ScopeStage.PUBLISHED
    assert batch.decided_on.isoformat() == "2026-12-28"
    assert "#1083" in batch.decision and "#1092" in batch.decision
    assert all((CURATED / "indicios" / c / "traslados" / TRANSFER).is_file() for c in CODES)
