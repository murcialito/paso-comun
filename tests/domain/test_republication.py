"""Tests del dominio de la entrada de publicación y la huella de lo publicado (historia #830)."""

import json
from datetime import date

import pytest

from parcel_intel.domain.indicio_public_review_texts import INDICIO_IMAGES_WARNING_REVIEWED
from parcel_intel.domain.republication import (
    LEGACY_PUBLISHED_FINGERPRINT_METHOD,
    PUBLICATION_INPUT_MEMBERS,
    PublicationInputError,
    PublicationInputManifest,
    normalize_published,
    optional_input_members,
    published_fingerprint,
    published_paths,
    required_input_members,
)
from tests.fixtures.publicacion_entrada.generar import (
    INE,
    candidates,
    discrepancies,
    discrepancies_provenance,
    index,
)

SHA = "a" * 64
COMMIT = "c" * 40


def _files(**changes: object) -> dict[str, bytes | None]:
    documents: dict[str, object] = {
        f"candidatos/{INE}.geojson": candidates(),
        f"candidatos/{INE}.geojson.procedencia.json": {"fuente": "x", "revision": 1},
        f"discrepancias/{INE}.geojson": discrepancies(),
        f"discrepancias/{INE}.geojson.procedencia.json": discrepancies_provenance(),
        "indice.json": index(),
    }
    documents.update({key.replace("__", "/"): value for key, value in changes.items()})
    return {
        path: None if value is None else json.dumps(value).encode()
        for path, value in documents.items()
    }


def _fingerprint(**changes: object) -> str:
    return published_fingerprint(INE, _files(**changes))


def test_miembros_son_los_obligatorios_mas_los_opcionales() -> None:
    members = PUBLICATION_INPUT_MEMBERS(INE)
    assert members == required_input_members(INE) + optional_input_members(INE)
    assert len(members) == len(set(members)) == 18
    assert all(INE in member or member == "validacion/medicion.json" for member in members)
    with pytest.raises(PublicationInputError):
        PUBLICATION_INPUT_MEMBERS("1234")


def test_rutas_publicadas() -> None:
    assert published_paths(INE)[-1] == "indice.json" and len(published_paths(INE)) == 5


def test_lo_que_depende_de_las_decisiones_no_cambia_la_huella() -> None:
    base = _fingerprint()
    reviewed = discrepancies(review=True, warning=INDICIO_IMAGES_WARNING_REVIEWED)
    changes = {
        f"discrepancias__{INE}.geojson": reviewed,
        f"discrepancias__{INE}.geojson.procedencia.json": discrepancies_provenance(
            review=True, warning=INDICIO_IMAGES_WARNING_REVIEWED
        ),
        f"candidatos__{INE}.geojson": candidates(approved=3),
        f"candidatos__{INE}.geojson.procedencia.json": {"fuente": "x", "revision": 7},
        "indice.json": index(other_layer="cambiada", with_candidates=True),
    }
    for path, document in changes.items():
        assert _fingerprint(**{path: document}) == base, path


def test_lo_que_no_depende_de_las_decisiones_cambia_la_huella() -> None:
    base = _fingerprint()
    provenance = discrepancies_provenance()
    provenance["fecha_descarga"] = "2026-12-06"  # una fecha_consulta o de descarga
    collection = discrepancies()
    collection["properties"]["municipio"] = "otro"  # type: ignore[index]
    for path, document in {
        f"discrepancias__{INE}.geojson.procedencia.json": provenance,
        f"discrepancias__{INE}.geojson": collection,
    }.items():
        assert _fingerprint(**{path: document}) != base, path


def test_huella_2_no_cuenta_las_features_de_los_indicios_y_la_1_si() -> None:
    """#871, ADR 0153 §4: con `@2` una retirada por revisión no desactualiza la entrada; `@1`
    (entradas antiguas) sigue contando las features."""
    geometry = discrepancies()
    geometry["features"][0]["geometry"]["coordinates"][0][0] = -3.6  # type: ignore[index]
    indicio = discrepancies()
    indicio["features"][0]["properties"]["indicio"] = "otro"  # type: ignore[index]
    other_warning = discrepancies(warning="Texto no aprobado")
    removed = discrepancies()
    removed["features"] = removed["features"][:1]  # type: ignore[index]
    path = f"discrepancias__{INE}.geojson"
    legacy = LEGACY_PUBLISHED_FINGERPRINT_METHOD
    base_1 = published_fingerprint(INE, _files(), legacy)
    assert base_1 != _fingerprint()
    for document in (geometry, indicio, other_warning, removed):
        assert _fingerprint(**{path: document}) == _fingerprint()
        assert published_fingerprint(INE, _files(**{path: document}), legacy) != base_1


def test_una_capa_ausente_no_es_lo_mismo_que_una_presente() -> None:
    assert _fingerprint(**{f"candidatos__{INE}.geojson": None}) != _fingerprint()


def test_normalizar_rechaza_lo_que_no_es_json_con_texto_fijo() -> None:
    for content in (b"no es json", b"[1]", b"\xff\xfe"):
        with pytest.raises(PublicationInputError) as error:
            normalize_published(f"discrepancias/{INE}.geojson", INE, content)
        assert str(error.value).startswith("fichero publicado")
    with pytest.raises(ValueError):
        normalize_published("otro.json", INE, b"{}")


def test_manifiesto_ida_y_vuelta_y_validacion_estricta() -> None:
    members = tuple(sorted((path, SHA, 3) for path in required_input_members(INE)))
    manifest = PublicationInputManifest(INE, COMMIT, date(2026, 12, 17), members, SHA)
    document = json.loads(manifest.to_json())
    assert document["esquema"] == "entrada_publicacion@1"
    assert PublicationInputManifest.from_mapping(document) == manifest
    bad_documents = [
        {**document, "extra": 1},
        {**document, "esquema": "otro@1"},
        {**document, "fecha": "17/12/2026"},
        {**document, "commit": "abc"},
        {**document, "huella_publicado": "x"},
        {**document, "miembros": [{"ruta": "../x", "sha256": SHA, "tamano_bytes": 1}]},
        {**document, "miembros": [{"ruta": members[0][0], "sha256": SHA}]},
        {**document, "miembros": list(reversed(document["miembros"]))},
    ]
    for bad in bad_documents:
        with pytest.raises(PublicationInputError):
            PublicationInputManifest.from_mapping(bad)
    with pytest.raises(PublicationInputError):
        PublicationInputManifest.from_mapping([])
