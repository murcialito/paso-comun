"""Fixture SINTÉTICA de la entrada de publicación (historia #830): derivados y lo publicado de
un municipio inventado, escritos en `tmp_path`. Nada sale de datos reales."""

import json
from pathlib import Path

from parcel_intel.domain.indicio_images import INDICIO_IMAGES_WARNING
from parcel_intel.domain.republication import PUBLICATION_INPUT_MEMBERS, required_input_members

INE = "28999"
OTHER_INE = "28998"
SENTINEL_ID = "SENTINELA-CANDIDATO-830"
SENTINEL_REF = "9999999VK9999S0001XX"


def write_json(path: Path, document: object) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(data)
    return data


def write_derived(root: Path, code: str = INE, *, optional: bool = True) -> None:
    members = PUBLICATION_INPUT_MEMBERS(code) if optional else required_input_members(code)
    for member in members:
        write_json(
            root / member,
            {"municipio": code, "miembro": member, "id": SENTINEL_ID, "ref": SENTINEL_REF},
        )


def feature(
    feature_id: str, *, review: bool = False, warning: str | None = None
) -> dict[str, object]:
    properties: dict[str, object] = {
        "tramo": feature_id,
        "indicio": "estrechamiento",
        "imagenes_comparacion": {
            "aviso": warning or INDICIO_IMAGES_WARNING,
            "ventanas": [{"alto_px": 1024}],
        },
    }
    if review:
        properties["revision"] = {"estado": "revisado", "texto": "Revisado a mano."}
        properties["campo"] = {"resultado": "comprobado", "mes": "2026-11"}
        properties["informativo"] = True
    return {
        "type": "Feature",
        "id": feature_id,
        "geometry": {"type": "LineString", "coordinates": [[-3.5, 40.1], [-3.4, 40.2]]},
        "properties": properties,
    }


def discrepancies(*, review: bool = False, warning: str | None = None) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "features": [feature("t1", review=review, warning=warning), feature("t2")],
        "properties": {"capa": "discrepancias", "municipio": INE},
    }


def discrepancies_provenance(
    *, review: bool = False, warning: str | None = None
) -> dict[str, object]:
    document: dict[str, object] = {
        "fuente": "Paso Común",
        "fecha_descarga": "2026-12-05",
        "imagenes_comparacion": {"aviso": warning or INDICIO_IMAGES_WARNING, "franjas": ["a"]},
    }
    if review:
        document["revision_indicios"] = {"recuento": {"revisados": 1}}
        document["indicios_informativos"] = {"recuento": 1}
    return document


def candidates(*, approved: int = 1) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "id": f"c{i}", "geometry": None, "properties": {"revision": "x"}}
            for i in range(approved)
        ],
        "properties": {"capa": "candidatos", "revision": {"revision_simple": approved}},
    }


def index(*, other_layer: str = "otra", with_candidates: bool = False) -> dict[str, object]:
    layers: dict[str, str] = {"discrepancias": f"discrepancias/{INE}.geojson", "planeamiento": "p"}
    if with_candidates:
        layers["candidatos"] = f"candidatos/{INE}.geojson"
    return {
        "municipios": [
            {"ine": OTHER_INE, "nombre": "Otro", "capas": {"discrepancias": other_layer}},
            {"ine": INE, "nombre": "Sintético", "bbox": [1, 2, 3, 4], "capas": layers},
        ]
    }


def write_published(root: Path, code: str = INE) -> None:
    """`site/datos` sintético: discrepancias, su procedencia, candidatos y el índice."""
    write_json(root / f"discrepancias/{code}.geojson", discrepancies())
    write_json(root / f"discrepancias/{code}.geojson.procedencia.json", discrepancies_provenance())
    write_json(root / f"candidatos/{code}.geojson", candidates())
    write_json(root / f"candidatos/{code}.geojson.procedencia.json", {"fuente": "x", "revision": 1})
    write_json(root / "indice.json", index())
