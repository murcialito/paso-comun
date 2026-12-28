"""Historia #1034: regenerar y republicar el piloto con `discrepancia_trazados@5` y trasladar
revisiones (hija B de #1020).

La historia es una pasada local sobre `data/`. Estos tests comprueban lo que queda en el repo:
el runbook, los ficheros de traslado de `curated/` y la capa publicada en `site/datos/`. CA2,
CA7 y CA8 se cumplen fuera del repo: la importación de decisiones (PR #1072), la subida de la
entrada de publicación y `republicar-decisiones` tras la fusión, y el armado del backoffice. Los
recuentos del traslado (CA3) van en la PR, sin ids.

Decisión del fundador (comentario del 2026-12-26 en la issue): 24 decisiones vigentes de tramos
SOLAPE se quedan sin traslado (`solape_insuficiente`, `ambiguo_varios_origenes`,
`retirado_por_cruce`) y se **aceptan como huérfanas listadas**: vuelven a la cola y se revisan de
nuevo. CA3 y CA4 se leen con esa adaptación.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)
import json
import math
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.discrepancy_detection import criterion_label

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site" / "datos"
CURATED = ROOT / "curated"
RUNBOOK = ROOT / "docs" / "runbook-backoffice.md"
PILOT = ("28013", "28043", "28052", "28170", "28180")
PILOT_CANDIDATES = ("28013", "28043", "28052", "28170")
INDICIO_TRANSFER = "2026-12-26-discrepancia_trazados-v5.json"
CANDIDATE_TRANSFER = "2026-12-26-discrepancia_trazados-5.json"
# Motivos que el fundador aceptó como huérfanas listadas (DESPLAZAMIENTO desaparecidos y tramos
# que cambian de forma por la regla del ángulo), más los que ya no eran vigentes.
ACCEPTED_REASONS = {
    "sin_pareja",
    "solape_insuficiente",
    "ambiguo_varios_origenes",
    "retirado_por_cruce",
    "no_vigente",
}


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _features(code: str) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = _load(SITE / "discrepancias" / f"{code}.geojson")["features"]
    return features


def _length_m(geometry: dict[str, Any]) -> float:
    """Longitud geodésica aproximada (haversine) de una geometría lineal en EPSG:4326."""
    lines = (
        [geometry["coordinates"]]
        if geometry["type"] == "LineString"
        else geometry["coordinates"]
        if geometry["type"] == "MultiLineString"
        else []
    )
    total = 0.0
    for line in lines:
        for (lon1, lat1), (lon2, lat2) in zip(line, line[1:], strict=False):
            p1, p2 = math.radians(lat1), math.radians(lat2)
            dp, dl = p2 - p1, math.radians(lon2 - lon1)
            a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
            total += 2 * 6_371_000 * math.asin(math.sqrt(a))
    return total


def test_ca1_runbook_con_el_orden_de_despliegue() -> None:
    """CA1. El runbook (`docs/runbook-backoffice.md`) tiene la sección «Orden de despliegue de #1020 (`discrepancia_trazados@5`)» con los pasos de abajo, en este orden, y la del lote 1 según la respuesta del fundador."""
    text = RUNBOOK.read_text(encoding="utf-8")
    heading = "### Orden de despliegue de #1020 (`discrepancia_trazados@5`)"
    assert heading in text
    section = text.split(heading, 1)[1].split("\n## ", 1)[0]
    steps = [
        "1. **Fusionar el código**",
        "2. **Decisiones al día.** Exportar e importar",
        "3. **Regenerar en local**",
        "4. **`trasladar-revisiones`.**",
        "5. **Publicar sobre `site/datos`.**",
        "6. **PR a `main`**",
        "7. **`subir-entrada-publicacion`**",
        "8. **Lote 1**",
    ]
    positions = [section.index(step) for step in steps]
    assert positions == sorted(positions)
    # Los dos hallazgos de la pasada: copia de curated/ sin traslados y los 500 de Catastro.
    assert "sin `traslados/`" in section and "500" in section


def test_ca3_traslados_por_municipio_y_motivos_aceptados() -> None:
    """CA3. Ensayo: `trasladar-revisiones` con `--curated` apuntando a una copia temporal de `curated/` da, por municipio del piloto y colección, `N trasladados, M sin traslado`, y los únicos sin traslado son los DESPLAZAMIENTO desaparecidos (si tienen decisión) o los ya listados antes. Ninguna revisión vigente de un tramo o candidato que se queda queda huérfana. La PR anota los recuentos, sin ids.

    Adaptado (decisión del fundador): las 24 de SOLAPE sin traslado son huérfanas listadas y aceptadas."""
    for code in PILOT:
        document = _load(CURATED / "indicios" / code / "traslados" / INDICIO_TRANSFER)
        assert document["criterio_destino"] == criterion_label().replace("@", " v")
        assert document["traslados"]
        assert {n["motivo"] for n in document["sin_traslado"]} <= ACCEPTED_REASONS
        assert all(t["solape"] >= 0.5 for t in document["traslados"])
    for code in PILOT_CANDIDATES:
        document = _load(CURATED / "candidatos" / code / "traslados" / CANDIDATE_TRANSFER)
        assert document["criterio_destino"] == criterion_label()
        # Casi todos conservan el id (origen = destino); nada se pierde salvo lo no vigente.
        assert all(t["solape"] >= 0.5 for t in document["traslados"])
        assert {n["motivo"] for n in document["sin_traslado"]} <= {"no_vigente"}


def test_ca5_publicado_en_v5_sin_desplazamientos_cortos_y_con_ids_anteriores() -> None:
    """CA5. Todo `site/datos/discrepancias/*.geojson` del piloto lleva `criterio` `discrepancia_trazados v5`; ningún DESPLAZAMIENTO publicado tiene sujeto de menos de 50 m; los tramos que se quedan llevan su id `@4` en `ids_anteriores` (test de aceptación que lee `site/datos`)."""
    for code in PILOT:
        features = _features(code)
        assert features
        for feature in features:
            properties = feature["properties"]
            assert properties["criterio"] == criterion_label().replace("@", " v")
            assert properties["convergencia"]["criterio"] == criterion_label().replace("@", " v")
            if (
                properties["tipo"] == "DESPLAZAMIENTO"
                and properties["tramo"]["estado"] == "sin_eje"
            ):
                # Sin eje, la geometría publicada es la del sujeto (holgura por la reproyección).
                assert _length_m(feature["geometry"]) >= 49.0
        transfer = _load(CURATED / "indicios" / code / "traslados" / INDICIO_TRANSFER)
        by_target = {t["destino"]: t["origen_indicio"] for t in transfer["traslados"]}
        published = {f["id"]: f["properties"] for f in features}
        for target, old_indicio in by_target.items():
            if target in published:
                assert old_indicio in (published[target]["ids_anteriores"] or [])


def test_ca6_candidatos_con_la_medicion_de_esta_pasada() -> None:
    """CA6. Los candidatos publicados llevan la fecha y la medición de **esta** pasada (`medir-candidatos` tras `candidatos-corte` y `prioridad-red`; `publicar-candidatos` con ese `--medicion`), no la del 2026-12-24 (lección de #1016)."""
    for code in PILOT_CANDIDATES:
        provenance = _load(SITE / "candidatos" / f"{code}.geojson.procedencia.json")
        assert provenance["medicion"]["fecha"] == "2026-12-26"
        assert provenance["medicion"]["fecha"] != "2026-12-24"
