"""Sink de `vias.json` (historia #404). Datos sintéticos etiquetados."""

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.route_sink import (
    COLLECTION_KEYS,
    PIECE_KEYS,
    ROUTE_KEYS,
    JsonLivestockTrailRouteSink,
    routes_to_texts,
)
from parcel_intel.domain.livestock_trail_route import RouteSet, build_routes
from parcel_intel.domain.published_legal_width import NO_LEGAL_WIDTH
from tests.domain.test_livestock_trail_route import PROVENANCE, SLIVER, WIDE, layer, piece


def with_no_legal_width(routes: RouteSet) -> RouteSet:
    """Lo que hace el caso de uso sin dato curado (#469): toda vía «sin dato»."""
    return replace(
        routes, routes=tuple(replace(r, legal_width=NO_LEGAL_WIDTH) for r in routes.routes)
    )


def _routes(url: str = PROVENANCE.url) -> RouteSet:
    provenance = replace(PROVENANCE, url=url)
    return with_no_legal_width(
        build_routes(
            [
                layer("28013", piece("2805203,2", WIDE, share=0.123456, provenance=provenance)),
                layer("28052", piece("2805203,2", SLIVER, share=0.00001)),
                layer("28019"),
            ]
        )
    )


def test_escribe_los_dos_ficheros_compactos_y_deterministas(tmp_path: Path) -> None:
    sink = JsonLivestockTrailRouteSink(tmp_path)
    published = sink.publish(_routes())
    text = (tmp_path / "vias.json").read_text(encoding="utf-8")
    assert published.path == "vias.json"
    assert published.size_bytes == len(text.encode("utf-8"))
    document = json.loads(text)
    assert set(document) == COLLECTION_KEYS
    (via,) = document["vias"]
    assert set(via) == ROUTE_KEYS
    assert via["id"] == "vp-2805203-2"
    assert via["codigo_via"] == "2805203,2"
    assert via["municipios"] == ["28013"]
    assert via["longitud_idem_m"] == 1234.5
    assert via["parte_en_ambito"] == 0.1235
    assert [set(t) for t in via["trozos"]] == [PIECE_KEYS, PIECE_KEYS]
    assert [(t["municipio"], t["astilla"], t["parte_del_tramo"]) for t in via["trozos"]] == [
        ("28013", False, 0.1235),
        ("28052", True, 0.0),
    ]
    assert via["trozos"][0]["area_m2"] == 1000.0
    assert document["municipios_ambito"] == ["28013", "28019", "28052"]
    sidecar = json.loads((tmp_path / "vias.json.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["url"] == "https://idem.example/wfs"
    assert sidecar["procedencias"] == {
        "28013": {"url": PROVENANCE.url, "fecha_descarga": "2026-11-26"},
        "28052": {"url": PROVENANCE.url, "fecha_descarga": "2026-11-26"},
    }
    assert sorted(sidecar["procedencia_limites"]) == ["28013", "28019", "28052"]
    assert routes_to_texts(_routes()) == routes_to_texts(_routes())
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "vias.json",
        "vias.json.procedencia.json",
    ]


def test_varias_bases_de_url_fallan_sin_escribir(tmp_path: Path) -> None:
    sink = JsonLivestockTrailRouteSink(tmp_path)
    with pytest.raises(PublishedLayerError, match="más de un servicio"):
        sink.publish(_routes(url="https://otro.example/wfs?x=1"))
    assert list(tmp_path.iterdir()) == []


def test_sin_trozos_falla(tmp_path: Path) -> None:
    with pytest.raises(PublishedLayerError, match="ninguna vía"):
        JsonLivestockTrailRouteSink(tmp_path).publish(
            with_no_legal_width(build_routes([layer("28019")]))
        )


def test_palabra_prohibida_falla(tmp_path: Path) -> None:
    routes = with_no_legal_width(
        build_routes([layer("28013", piece("2801301", WIDE, name="Vereda del Titular"))])
    )
    with pytest.raises(PublishedLayerError, match="no admitido"):
        JsonLivestockTrailRouteSink(tmp_path).publish(routes)
    assert list(tmp_path.iterdir()) == []


def test_fallo_al_colocar_no_deja_temporales_ni_toca_lo_anterior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "vias.json").write_text("antes", encoding="utf-8")

    def failing_replace(src: str, dst: object) -> None:
        raise OSError("disco lleno")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        JsonLivestockTrailRouteSink(tmp_path).publish(_routes())
    assert [p.name for p in tmp_path.iterdir()] == ["vias.json"]
    assert (tmp_path / "vias.json").read_text(encoding="utf-8") == "antes"
