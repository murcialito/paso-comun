"""Historia #853: los anejos de las vías pecuarias no se comparan con las redes de caminos."""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from parcel_intel.adapters.road_layer_files import GeoJsonLivestockTrailLayerWriter
from parcel_intel.adapters.trail_layers import GeoJsonTrailLayerReader, TrailLayerFormatError
from parcel_intel.domain.discrepancy import trail_samples
from parcel_intel.domain.discrepancy_detection import detect_municipal_discrepancies
from parcel_intel.domain.discrepancy_report import TrailLayer
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE
from parcel_intel.domain.network_priority import build_network_graph
from parcel_intel.domain.trail import SourceKind, Trail
from tests import network_priority_support as s
from tests.legal_width_support import real_layers
from tests.trail_factories import MUNICIPALITY

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

VIA: SourceKind = "via_pecuaria_oficial"
IGN: SourceKind = "ign_red_transporte"
_PROVENANCE = {
    "fuente": "SINTÉTICO",
    "url": "https://example.invalid/x",
    "fecha_descarga": "2026-11-26",
    "licencia": "SINTÉTICA",
}
_ANEJOS = ("Abrevadero", "Descansadero", "Descansadero-Abrevadero", "Abrevadero-Descansadero")
_VIAS = ("Cañada", "Cordel", "Vereda", "Colada", "Colada-Abrevadero")


def _strip(x0: float, y0: float, x1: float, y1: float) -> dict[str, object]:
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return {"type": "Polygon", "coordinates": [ring]}


def _write(
    directory: Path,
    features: list[dict[str, object]],
    source: SourceKind = VIA,
    code: str = MUNICIPALITY,
) -> None:
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "EPSG:25830"}},
        "properties": {"fuente": source, "municipio": code, "procedencia": _PROVENANCE},
        "features": features,
    }
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{code}.geojson").write_text(json.dumps(document), encoding="utf-8")


def _feature(identifier: str, geometry: Mapping[str, object], **props: object) -> dict[str, object]:
    return {"type": "Feature", "id": identifier, "geometry": geometry, "properties": props}


def _read(directory: Path, source: SourceKind = VIA) -> TrailLayer:
    return GeoJsonTrailLayerReader({source: directory}).get_layer(source, MUNICIPALITY)


def test_ca1_el_lector_deriva_el_papel_del_tipo(tmp_path: Path) -> None:
    """CA1. Dada una capa de vías pecuarias con piezas de `tipo` anejo y otras (`Cañada`,
    `Colada-Abrevadero`…) sin `papel`, el lector da `anejo` a las primeras y `via` a las demás.
    `papel` explícito se conserva; tipo fuera de la tabla falla con mensaje fijo; sin `tipo`,
    `via`. Las capas de otras fuentes no cambian."""
    features = [
        _feature(f"A{i}", _strip(0, 100 * i, 50, 100 * i + 10), tipo=t)
        for i, t in enumerate(_ANEJOS)
    ]
    features += [
        _feature(f"V{i}", _strip(0, 1000 + 100 * i, 50, 1010 + 100 * i), tipo=t)
        for i, t in enumerate(_VIAS)
    ]
    features.append(_feature("N", _strip(0, 2000, 50, 2010)))
    features.append(_feature("E", _strip(0, 2100, 50, 2110), tipo="Abrevadero", papel="via"))
    _write(tmp_path / "ok", features)
    roles = {t.identifier: t.role for t in _read(tmp_path / "ok").trails}
    assert all(roles[f"A{i}"] == "anejo" for i in range(4))
    assert all(roles[f"V{i}"] == "via" for i in range(5))
    assert roles["N"] == "via" and roles["E"] == "via"

    _write(tmp_path / "mal", [_feature("SECRETO-1", _strip(0, 0, 50, 10), tipo="Marciano")])
    with pytest.raises(TrailLayerFormatError) as error:
        _read(tmp_path / "mal")
    assert "Marciano" not in str(error.value) and "SECRETO-1" not in str(error.value)

    _write(tmp_path / "otra", [_feature("O", _strip(0, 0, 50, 10), tipo="Abrevadero")], source=IGN)
    assert _read(tmp_path / "otra", IGN).trails[0].role == "via"


def test_ca2_el_anejo_no_es_sujeto_de_ausencia_ni_solape(tmp_path: Path) -> None:
    """CA2. Dada una capa con un anejo y una vía sin cobertura en la red del IGN, la detección
    no contiene registros cuyo sujeto sea el anejo, y sí los de la vía."""
    _write(
        tmp_path / "via",
        [
            _feature("ANEJO", _strip(0, 0, 30, 30), tipo="Abrevadero"),
            _feature("VIA", _strip(0, 500, 200, 520), tipo="Cañada"),
        ],
    )
    _write(
        tmp_path / "ign",
        [_feature("R", {"type": "LineString", "coordinates": [[0, 5000], [10, 5000]]})],
        source=IGN,
    )
    layers = [_read(tmp_path / "via"), _read(tmp_path / "ign", IGN)]
    report = detect_municipal_discrepancies(MUNICIPALITY, layers, [])
    subjects = {r.discrepancy.subject.trail_id for r in report.records}
    assert subjects == {"VIA"}


def test_ca3_el_anejo_no_aporta_piezas_al_grafo(tmp_path: Path) -> None:
    """CA3. Dado el grafo de `prioridad_red` con un anejo leído del disco, el anejo no aporta
    piezas."""
    _write(tmp_path, [_feature("ANEJO", _strip(-100, -10, 100, 10), tipo="Descansadero")])
    anejo = _read(tmp_path).trails
    assert anejo[0].role == "anejo" and trail_samples(anejo[0].geometry)
    assert len(build_network_graph(anejo, s.boundary())) == 0
    _write(tmp_path / "v", [_feature("VIA", _strip(-100, -10, 100, 10), tipo="Cañada")])
    via = _read(tmp_path / "v").trails
    assert len(build_network_graph(via, s.boundary())) > 0


def test_ca5_fixture_real_de_chinchon_papel_igual_a_tipo(tmp_path: Path) -> None:
    """CA5. Dado el lector con la fixture real de Chinchón, la suma de piezas por papel
    coincide con la de `tipo` en la tabla cerrada."""
    layer = next(
        layer for layer in real_layers(tmp_path / "cache") if layer.municipality.ine_code == "28052"
    )
    directory = tmp_path / "capa"
    GeoJsonLivestockTrailLayerWriter(directory).write(layer)
    trails: tuple[Trail, ...] = (
        GeoJsonTrailLayerReader({VIA: directory}).get_layer(VIA, "28052").trails
    )
    by_role = sum(1 for t in trails if t.role == "anejo")
    by_type = sum(1 for t in trails if LIVESTOCK_TRAIL_TYPE_ROLE[t.trail_type or ""] == "anejo")
    assert by_role == by_type > 0
    assert sum(1 for t in trails if t.role == "via") == len(trails) - by_type


def test_ca6_sin_eje_anejo_sigue_funcionando() -> None:
    """CA6. Dado el motivo `sin_eje_anejo` de `compute_indicio_stretches`, sigue funcionando
    para cualquier informe que aún lo contenga (el código no se elimina)."""
    from tests.application.test_indicio_stretches import test_tipo_desconocido_y_anejo

    test_tipo_desconocido_y_anejo()
