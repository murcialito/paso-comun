"""Tests del dominio del paquete de evidencia (historia #393, ADR 0080)."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.disappearance import (
    Inconclusive,
    InconclusiveReason,
    NoChange,
    NotObserved,
)
from parcel_intel.domain.dossier_inventory import InventoryConnection
from parcel_intel.domain.evidence_package import (
    CATASTRO_CITATION,
    CATASTRO_WMS_DATES,
    CATASTRO_WMS_URL,
    DISAPPEARANCE_NO_DATA,
    INDEX_KEYS,
    NO_LIVESTOCK_PIECES,
    NO_OBSERVATIONS,
    PACKAGE_LAYER_KEYS,
    RENOVATION_SHEETS_PENDING,
    ROAD_PARCEL_HISTORY,
    SURROUNDINGS_M,
    ZONE_OMITTED,
    EvidenceIndexEntry,
    InvalidEvidencePackageError,
    MunicipalEvidencePackages,
    NoData,
    PackageDiscrepancy,
    PackageLayer,
    PackageLayerElement,
    PackageLegalWidth,
    build_evidence_index,
    build_evidence_package,
    catastro_wms_links,
    disappearance_no_data,
    package_document_problems,
    package_provenance,
    package_window,
)
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.network_priority import no_data_priority, review_queue_key
from parcel_intel.domain.provenance import Provenance, Redistribution
from tests.fixtures.backoffice import generar

STRETCH = MultiLineGeometry((((460000.0, 4440000.0), (460300.0, 4440100.0)),), 25830)


def _no_layers() -> dict[str, NoData]:
    return {key: NoData(f"sin capa {key}") for key in PACKAGE_LAYER_KEYS}


def _package(role: str = "simple", **overrides: object):  # type: ignore[no-untyped-def]
    candidate = generar.candidates()[role]
    blocks: dict[str, object] = {
        "discrepancies": NoData("sin informe"),
        "layers": _no_layers(),
        "images": NoData("sin manifiesto"),
        "measurement": NoData("sin medición"),
        "convergence": NoData("sin tabla"),
        "strip_parcels": NoData(NO_LIVESTOCK_PIECES),
        "priority": NoData("sin prioridad"),
        "disappearance": NoData("sin observaciones"),
        "connections": NoData("sin capas publicadas"),
    }
    blocks.update(overrides)
    return build_evidence_package(candidate, **blocks)  # type: ignore[arg-type]


# --- WMS de Catastro --------------------------------------------------------------------


def test_wms_de_catastro_oraculo_del_diseno() -> None:
    links = catastro_wms_links(STRETCH)
    assert links[0].on_date is None
    assert links[0].url == (
        f"{CATASTRO_WMS_URL}?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetMap&LAYERS=PARCELA&STYLES="
        "&SRS=EPSG:25830&BBOX=459800,4439800,460500,4440300&WIDTH=1200&HEIGHT=857"
        "&FORMAT=image/png&TRANSPARENT=TRUE"
    )
    assert [link.on_date for link in links[1:]] == list(CATASTRO_WMS_DATES)
    for link in links[1:]:
        assert link.url == f"{links[0].url}&TIME={link.on_date.isoformat()}"  # type: ignore[union-attr]


def test_wms_de_catastro_redondea_hacia_fuera_y_tramo_vertical() -> None:
    vertical = MultiLineGeometry((((460000.4, 4440000.6), (460000.4, 4440500.2)),), 25830)
    url = catastro_wms_links(vertical)[0].url
    # bbox ± 200: x 459800,4..460200,4 → 459800..460201; y 4439800,6..4440700,2 → 4439800..4440701
    assert "BBOX=459800,4439800,460201,4440701" in url
    # lado largo vertical: alto 1200, ancho floor(1200 * 401 / 901 + 0,5) = 534
    assert "WIDTH=534&HEIGHT=1200" in url


def test_wms_sin_referencias_ni_localizadores() -> None:
    for link in catastro_wms_links(STRETCH):
        assert "refcat" not in link.url.casefold() and "parcela=" not in link.url.casefold()


def test_ventana_del_paquete() -> None:
    assert package_window(STRETCH) == (
        460000.0 - SURROUNDINGS_M,
        4440000.0 - SURROUNDINGS_M,
        460300.0 + SURROUNDINGS_M,
        4440100.0 + SURROUNDINGS_M,
    )


# --- Orden de la cola (CA9) -------------------------------------------------------------


def test_review_queue_key_oraculo() -> None:
    items = [(3, 0.4, "a" * 16), (3, 0.5, "b" * 16), (0, 0.9, "c" * 16), (None, 0.95, "d" * 16)]
    ordered = sorted(items, key=lambda item: review_queue_key(*item))
    assert [item[2][0] for item in ordered] == ["b", "a", "c", "d"]


def test_indice_en_orden_de_cola_y_huellas() -> None:
    found = generar.candidates()
    report = generar.priority_report()
    by_id = {p.candidate_id: p for p in report.priorities}
    packages = [_package(role) for role in sorted(found, key=lambda r: found[r].candidate_id)]
    packages.sort(key=lambda p: p.candidate_id)
    priorities = {p.candidate_id: by_id.get(p.candidate_id, NoData("no consta")) for p in packages}
    index = build_evidence_index(packages, priorities)
    assert [e.candidate_id for e in index] == [
        found[r].candidate_id for r in ("simple", "dos_partes", "catastro", "sin_prioridad")
    ]
    assert index[-1].score is None and index[-1].no_priority_reason == "no consta"
    for entry in index:
        candidate = next(c for c in found.values() if c.candidate_id == entry.candidate_id)
        assert entry.candidate_sha256 == candidate_fingerprint(candidate)
    MunicipalEvidencePackages("28043", packages[0].method, tuple(packages), index)
    with pytest.raises(InvalidEvidencePackageError, match="orden de cola"):
        MunicipalEvidencePackages("28043", packages[0].method, tuple(packages), index[::-1])


def test_indice_prioridad_sin_datos_va_al_final_con_su_motivo() -> None:
    candidate = generar.candidates()["simple"]
    package = _package("simple")
    index = build_evidence_index(
        [package], {candidate.candidate_id: no_data_priority(candidate, "x")}
    )
    assert index[0].score is None and index[0].no_priority_reason == "x"


def test_entrada_del_indice_lleva_puntuacion_o_motivo() -> None:
    with pytest.raises(InvalidEvidencePackageError):
        EvidenceIndexEntry("a" * 16, "b" * 64, 3, "motivo", 0.5, 10.0, ("dentro_de_cierre",))
    with pytest.raises(InvalidEvidencePackageError):
        EvidenceIndexEntry("a" * 16, "b" * 64, None, None, 0.5, 10.0, ("dentro_de_cierre",))


# --- Entidades --------------------------------------------------------------------------


def test_paquete_lleva_huella_y_bloques_fijos() -> None:
    candidate = generar.candidates()["catastro"]
    package = _package("catastro")
    assert package.candidate_sha256 == candidate_fingerprint(candidate)
    assert package.road_parcel_history == NoData(ROAD_PARCEL_HISTORY)
    assert package.renovation_sheets == NoData(RENOVATION_SHEETS_PENDING)
    assert package.subject_label == "Catastro, vías de dominio público"
    assert package.subject_provenance.citation == CATASTRO_CITATION.format(fecha="26/11/2026")
    assert all(p.citation is not None for s in package.signals for p in s.provenance)


def test_prioridad_de_otro_candidato_se_rechaza() -> None:
    other = generar.candidates()["catastro"]
    with pytest.raises(InvalidEvidencePackageError, match="otro candidato"):
        _package("simple", priority=no_data_priority(other, "x"))


def test_cita_solo_si_la_procedencia_es_de_catastro() -> None:
    ign = Provenance("ign_roadlink", "https://x.invalid", date(2026, 1, 2), "CC BY 4.0")
    assert package_provenance(ign).citation is None
    catastro = replace(ign, source="catastro_inspire")
    assert package_provenance(catastro).citation == "Dirección General del Catastro, 02/01/2026"


def test_no_data_exige_motivo() -> None:
    with pytest.raises(InvalidEvidencePackageError):
        NoData(" ")


def test_zona_y_zona_omitida_coherentes() -> None:
    zone = STRETCH
    PackageDiscrepancy("AUSENTE_EN_FUENTE", "d", 0.5, (), "x", None, zone, None)
    PackageDiscrepancy("AUSENTE_EN_FUENTE", "d", 0.5, (), "x", None, None, ZONE_OMITTED)
    with pytest.raises(InvalidEvidencePackageError):
        PackageDiscrepancy("AUSENTE_EN_FUENTE", "d", 0.5, (), "x", None, None, None)
    with pytest.raises(InvalidEvidencePackageError):
        PackageDiscrepancy("AUSENTE_EN_FUENTE", "d", 0.5, (), "x", None, zone, ZONE_OMITTED)


def test_capas_nunca_de_catastro_y_anchura_solo_en_vias() -> None:
    provenance = package_provenance(
        Provenance("idem", "https://x.invalid", date(2026, 1, 1), "l", Redistribution.PUBLIC)
    )
    polygon = Geometry((((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)),), 25830)
    via = PackageLayerElement("via", "n", "t", polygon, PackageLegalWidth("sin_casar", None, "r"))
    PackageLayer("via_pecuaria_oficial", False, (via,), provenance)
    with pytest.raises(InvalidEvidencePackageError, match="Catastro"):
        PackageLayer("catastro_vt", False, (), provenance)
    with pytest.raises(InvalidEvidencePackageError, match="anchura"):
        PackageLayer("ign_red_transporte", False, (via,), provenance)
    with pytest.raises(InvalidEvidencePackageError):
        PackageLayerElement("via", None, None, Geometry((), 25830), None)


def test_anchura_legal_coherente() -> None:
    PackageLegalWidth("casada", "10 m según la orden BOE-A-1970-1", None)
    PackageLegalWidth("ambigua", None, None)
    with pytest.raises(InvalidEvidencePackageError):
        PackageLegalWidth("casada", None, None)
    with pytest.raises(InvalidEvidencePackageError):
        PackageLegalWidth("sin_casar", None, None)


def test_desaparicion_sin_intervalo_mapa_cerrado() -> None:
    assert disappearance_no_data(NotObserved()) == NoData(NO_OBSERVATIONS)
    assert disappearance_no_data(NoChange("sin_cambio")) == NoData(
        DISAPPEARANCE_NO_DATA["sin_cambio"]
    )
    reasons: tuple[InconclusiveReason, ...] = (
        "una_sola_observacion",
        "sin_observaciones_concluyentes",
        "ano_sin_observar",
        "reaparece",
        "periodos_solapados",
    )
    for reason in reasons:
        assert disappearance_no_data(Inconclusive(reason)).reason


# --- Última barrera ---------------------------------------------------------------------


def _index_document() -> dict[str, object]:
    return {
        "esquema": "indice_paquetes@1",
        "aviso": "a",
        "municipio": "28043",
        "metodo": "candidato_corte@1",
        "orden": "o",
        "candidatos": [
            {
                "candidate_id": "a" * 16,
                "candidate_sha256": "b" * 64,
                "fichero": "a.json",
                "puntuacion": None,
                "sin_prioridad": "motivo",
                "confianza": 0.5,
                "longitud_m": 10,
                "condiciones": ["dentro_de_cierre"],
            }
        ],
    }


def test_indice_valido_no_tiene_problemas() -> None:
    assert INDEX_KEYS is not None
    assert package_document_problems(_index_document(), "indice") == ()


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d.update(revisora="ana"), "revisora: clave fuera de la lista blanca"),
        (lambda d: d.update(esquema="otro"), "esquema: no es el esquema esperado"),
        (
            lambda d: d["candidatos"][0].update(confianza="0,5"),
            "candidatos[0].confianza: tipo no admitido",
        ),
        (
            lambda d: d["candidatos"][0].update(sin_prioridad="X1234567A"),
            "candidatos[0].sin_prioridad: tiene la forma de un DNI, NIE o NIF",
        ),
        (
            lambda d: d["candidatos"][0].update(sin_prioridad="B1234567J"),
            "candidatos[0].sin_prioridad: tiene la forma de un DNI, NIE o NIF",
        ),
        (
            lambda d: d["candidatos"][0].update(reviewed_by="ana"),
            "candidatos[0].reviewed_by: clave fuera de la lista blanca",
        ),
        (lambda d: d.update(candidatos={}), "candidatos: debe ser una lista"),
    ],
)
def test_indice_hostil(mutate, expected: str) -> None:  # type: ignore[no-untyped-def]
    document = _index_document()
    mutate(document)
    problems = package_document_problems(document, "indice")
    assert expected in problems
    for secret in ("X1234567A", "B1234567J"):
        assert all(secret not in problem for problem in problems)


def test_bloque_sin_datos_exacto_y_geometria_solo_type_y_coordinates() -> None:
    document: dict[str, object] = {
        "esquema": "paquete@2",
        "medicion": {"estado": "sin_datos", "motivo": "m", "extra": 1},
        "conexiones": {"estado": "quizá"},
        "hojas_renovacion": {"estado": "sin_datos"},
        "tramo": {"geometria": {"type": "LineString", "coordinates": [[1, 2]], "crs": "x"}},
    }
    problems = package_document_problems(document, "paquete")
    assert "medicion.extra: clave fuera de la lista blanca" in problems
    assert "conexiones.estado: debe ser con_datos o sin_datos" in problems
    assert "hojas_renovacion.motivo: un bloque sin datos necesita su motivo" in problems
    assert "tramo.geometria.crs: clave fuera de la lista blanca" in problems
    tipo = {"tramo": {"geometria": {"type": "GeometryCollection", "coordinates": []}}}
    assert "tramo.geometria.type: tipo de geometría no admitido" in package_document_problems(
        {"esquema": "paquete@2", **tipo}, "paquete"
    )
    nan = {"tramo": {"geometria": {"type": "Point", "coordinates": [1, float("nan")]}}}
    assert "tramo.geometria.coordinates: coordenadas no válidas" in package_document_problems(
        {"esquema": "paquete@2", **nan}, "paquete"
    )


def test_760_centro_opcional_en_el_indice_de_candidatos() -> None:
    import json
    from pathlib import Path

    from parcel_intel.domain.evidence_package import package_document_problems

    path = Path("tests/fixtures/backoffice_ficha/completa/28043/indice.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    entries = document["candidatos"]
    assert all(len(e["centro"]) == 2 for e in entries)
    assert package_document_problems(document, "indice") == ()
    del entries[0]["centro"]  # los índices antiguos siguen valiendo
    assert package_document_problems(document, "indice") == ()
    entries[0]["centro"] = [0.0, 95.0]
    assert package_document_problems(document, "indice") == (
        "candidatos[0].centro: fuera de rango",
    )


# --- #840 (ADR 0158): texto de nota propuesto ----------------------------------------------


def _paved_layer(shape: MultiLineGeometry) -> PackageLayer:
    provenance = package_provenance(
        Provenance("ign_red_transporte", "https://x.invalid", date(2026, 1, 1), "CC BY 4.0")
    )
    element = PackageLayerElement("via", None, None, shape, None)
    return PackageLayer("ign_red_transporte", True, (element,), provenance)


def _with_paved(candidate_role: str) -> dict[str, object]:
    stretch = generar.candidates()[candidate_role].stretch
    layers: dict[str, object] = dict(_no_layers())
    layers["camino_asfaltado"] = _paved_layer(stretch)
    return layers


def test_840_paquete_lleva_nota_propuesta_sin_cambiar_la_huella() -> None:
    candidate = generar.candidates()["simple"]
    plain = _package("simple")
    paved = _package("simple", layers=_with_paved("simple"))
    assert plain.note_proposal is not None and paved.note_proposal is not None
    assert plain.note_proposal.reject_rule is None
    assert paved.note_proposal.reject_rule == "va_por_carretera"
    assert paved.note_proposal.rejected.startswith("Va por carretera: el 100 % del tramo")
    assert plain.candidate_sha256 == paved.candidate_sha256 == candidate_fingerprint(candidate)
    assert _package("simple") == plain  # determinista


def test_840_conexion_con_la_red_del_ign_solo_si_hay_datos() -> None:
    connection = InventoryConnection(kind="red_ign", description="Conecta con la red del IGN.")
    with_road = _package("simple", connections=(connection,))
    without = _package("simple")
    assert with_road.note_proposal is not None and without.note_proposal is not None
    length = next(m.value for m in with_road.evidence if m.name == "longitud_tramo_m")
    expected = "cruce_o_glorieta" if length <= 60 else None
    assert with_road.note_proposal.reject_rule == expected
    assert without.note_proposal.reject_rule != "cruce_o_glorieta"
