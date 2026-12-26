import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.osm_road_overlap_files import (
    JsonOsmRoadOverlapReader,
    JsonOsmRoadOverlapWriter,
    overlap_to_json_text,
)
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES
from parcel_intel.domain.osm_road_overlap import (
    OsmRoadsSummary,
    RoadDownloadRef,
    RoadOverlapAssessment,
    classify_stretch,
    no_data_stretch,
)
from parcel_intel.domain.street_directory_citation import LineProximity
from parcel_intel.ports.errors import OsmRoadOverlapFileError, OsmRoadOverlapWriteError

H = "ab" * 32
D1 = date(2026, 12, 25)
TOP = {
    "formato", "metodo", "municipio", "calculado_en", "umbrales", "osm", "huella_indicios",
    "recuento", "tramos",
}  # fmt: skip
TRAMO = {
    "tramo_id", "huella", "estado", "motivo", "longitud_m", "metros_cerca", "fraccion", "clase",
}  # fmt: skip


def _assessment(code: str = "28043", with_osm: bool = True) -> RoadOverlapAssessment:
    refs = tuple(
        RoadDownloadRef(c, f"{i:064x}", f"https://example.invalid/{c}", D1)
        for i, c in enumerate(OSM_ROAD_CLASSES)
    )
    return RoadOverlapAssessment(
        code,
        H,
        OsmRoadsSummary("2026-12-25T10:00:00Z", refs) if with_osm else None,
        (
            classify_stretch("a1b2c3d4e5f60718", H, 100.0, LineProximity((80.0,), 80.0), ["track"]),
            classify_stretch("b2c3d4e5f6071829", H, 100.0, LineProximity((), 0.0), []),
            no_data_stretch("c3d4e5f607182930-2", H, "sin_linea", 0.0),
        ),
    )


def test_lista_blanca_de_claves_y_determinismo(tmp_path: Path) -> None:
    writer = JsonOsmRoadOverlapWriter(tmp_path)
    assert writer.write([_assessment()], D1) == 1
    first = (tmp_path / "28043.json").read_bytes()
    writer.write([_assessment()], D1)
    assert (tmp_path / "28043.json").read_bytes() == first
    document = json.loads(first)
    assert set(document) == TOP and all(set(t) == TRAMO for t in document["tramos"])
    assert set(document["osm"]) == {
        "base_osm", "licencia", "atribucion", "solo_uso_interno", "descargas",
    }  # fmt: skip
    assert document["osm"]["solo_uso_interno"] is True and len(document["osm"]["descargas"]) == 9
    assert document["umbrales"]["validados"] is True
    assert document["umbrales"]["nota"] == "umbrales validados por el fundador el 2026-12-26"
    assert document["recuento"]["vial"] == 1 and document["recuento"]["sin_datos"] == 1
    assert document["recuento"]["por_clase"]["track"] == 1
    assert document["recuento"]["por_motivo"]["sin_linea"] == 1
    assert first.endswith(b"\n")


def test_sin_osm_escribe_null_y_el_lector_lo_recupera(tmp_path: Path) -> None:
    JsonOsmRoadOverlapWriter(tmp_path).write([_assessment(with_osm=False)], D1)
    stored = JsonOsmRoadOverlapReader(tmp_path).read("28043")
    assert stored is not None and stored.base_osm is None
    assert stored.computed_on == D1 and stored.collection_fingerprint == H
    assert [s.status for s in stored.stretches] == ["vial", "no", "sin_datos"]
    assert stored.stretches[0].dominant_class == "track"
    assert JsonOsmRoadOverlapReader(tmp_path).read("28044") is None


def test_todo_o_nada_y_rutas_prohibidas(tmp_path: Path) -> None:
    bad = RoadOverlapAssessment(
        "28044", H, None, (no_data_stretch("no-valido", H, "sin_cache", 1.0),)
    )
    with pytest.raises(OsmRoadOverlapWriteError):
        JsonOsmRoadOverlapWriter(tmp_path).write([_assessment(), bad], D1)
    assert not list(tmp_path.iterdir())
    for forbidden in (Path("site/datos/x"), Path("curated/x")):
        with pytest.raises(OsmRoadOverlapWriteError):
            JsonOsmRoadOverlapWriter(forbidden).write([_assessment()], D1)
        assert not forbidden.exists()
    with pytest.raises(OsmRoadOverlapWriteError):
        JsonOsmRoadOverlapWriter(tmp_path).write([_assessment(), _assessment()], D1)


def test_texto_nunca_lleva_geometria_ni_ids() -> None:
    text = overlap_to_json_text(_assessment(), D1)
    for forbidden in ("coordinates", "geometry", '"id"', "ti-", "nombre", "refcat"):
        assert forbidden not in text


def test_lector_rechaza_claves_de_mas_y_valores_fuera_de_rango(tmp_path: Path) -> None:
    JsonOsmRoadOverlapWriter(tmp_path).write([_assessment()], D1)
    path = tmp_path / "28043.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    reader = JsonOsmRoadOverlapReader(tmp_path)

    def broken(mutate) -> None:  # type: ignore[no-untyped-def]
        document = json.loads(json.dumps(original))
        mutate(document)
        path.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(OsmRoadOverlapFileError):
            reader.read("28043")

    broken(lambda d: d.update(geometria=[]))
    broken(lambda d: d["tramos"][0].update(geometria=[]))
    broken(lambda d: d["tramos"][0].update(estado="otra"))
    broken(lambda d: d["tramos"][0].update(clase=None))
    broken(lambda d: d["tramos"][0].update(fraccion=1.5))
    broken(lambda d: d["tramos"][0].update(huella="corta"))
    broken(lambda d: d.update(municipio="28044"))
    path.write_text("no es json", encoding="utf-8")
    with pytest.raises(OsmRoadOverlapFileError):
        reader.read("28043")
    with pytest.raises(OsmRoadOverlapFileError):
        reader.read("../x")
