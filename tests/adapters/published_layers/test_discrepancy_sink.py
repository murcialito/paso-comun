"""Sink de indicios publicados (historias #94, #316 y #456): lista blanca, tabla de
convergencia, imágenes «antes y ahora», barreras de referencias y palabras vetadas, umbral
de peso e índice compartido. Datos SINTÉTICOS."""

import dataclasses
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers import (
    GeoJsonPublishedDiscrepancySink,
    PublishedLayerError,
)
from parcel_intel.adapters.published_layers.convergence import (
    SIDECAR_KEYS,
    TABLE_KEYS,
    convergence_document,
)
from parcel_intel.adapters.published_layers.discrepancy_sink import (
    IMAGES_BLOCK_KEYS,
    STREET_SIDECAR_KEYS,
)
from parcel_intel.domain.discrepancy import Discrepancy, Measurement, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.discrepancy_report import DiscrepancyRecord, MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGE_SLOTS,
    INDICIO_IMAGES_WARNING,
    IndicioImages,
)
from parcel_intel.domain.legal_status import ActScope, LegalAct
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_comparison import NOT_AVAILABLE_TEXT, SERVED_BY_TEXT
from parcel_intel.domain.published_discrepancy import (
    DiscrepancyLayerPublication,
    build_discrepancy_layer,
)
from parcel_intel.domain.published_legal_status import (
    LEGAL_STATUS_TEXT_VALIDATION,
    LegalStatusUnit,
    legal_status_notes,
    publish_legal_statuses,
)
from parcel_intel.domain.street_directory import STREET_DIRECTORY_ATTRIBUTION
from parcel_intel.domain.street_directory_citation import (
    STREET_CITATION_TEXT,
    publish_street_citation,
    street_citation_notes,
)
from tests.convergence_support import (
    empty_street_layer,
    indicio_images,
    indicio_tables,
    no_axis_stretches,
)

REPO = "https://example.invalid/repo"


def _publication(url: str = "https://example.invalid/vias") -> DiscrepancyLayerPublication:
    prov = Provenance("SINTÉTICO vías", url, date(2026, 11, 20), "SINT", Redistribution.PUBLIC)
    other = Provenance(
        "SINTÉTICO ign",
        "https://example.invalid/ign",
        date(2026, 11, 22),
        "SINT",
        Redistribution.PUBLIC,
    )
    discrepancy = Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=Geometry(
            rings=(
                ((465000.0, 4440300.0), (465100.0, 4440300.0), (465100.0, 4440310.0)),
                ((465200.0, 4440300.0), (465300.0, 4440300.0), (465300.0, 4440310.0)),
            ),
            srid=25830,
        ),
        subject=TrailRef("VP-2", SourceRef("via_pecuaria_oficial", prov, date(2014, 1, 1))),
        counterpart_source=SourceRef("ign_red_transporte", other, date(2025, 3, 15)),
        counterpart_trails=(),
        confidence=0.7,
        evidence=(Measurement("radio_busqueda_m", 33.541, "m"),),
        criterion=CRITERION,
    )
    report = MunicipalDiscrepancyReport(
        "28043",
        "discrepancia_trazados@5",
        (),
        (DiscrepancyRecord("00000000000000a1", discrepancy, (), False),),
        True,
        "Colmenar de Oreja",
    )
    images, notes = indicio_images(report)
    publication = build_discrepancy_layer(
        report,
        indicio_tables(report),
        images=images,
        images_notes=notes,
        stretches=no_axis_stretches(report),
    ).publication
    assert publication is not None
    return publication


def _load(path: Path) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_publica_la_lista_blanca_con_anillos_cerrados_y_procedencia(tmp_path: Path) -> None:
    (published,) = GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication()])
    assert published.path == "discrepancias/28043.geojson"
    assert published.layer_id == "discrepancias"
    assert not published.over_threshold and published.simplification is None
    document = _load(tmp_path / published.path)
    assert "crs" not in document
    props = document["properties"]
    assert isinstance(props, dict)
    assert props["procedencia"] == {
        "fuente": "Paso Común, tramos por comprobar entre trazados",
        "url": REPO,
        # La más reciente entre la evidencia (2026-11-22) y las imágenes publicadas (#456).
        "fecha_descarga": "2026-11-27",
        "licencia": "CC BY 4.0",
        "redistribucion": "publicable",
    }
    assert props["criterio"] == "discrepancia_trazados v5"
    assert props["comparacion"] == {
        "politica": "imagenes_comparacion v2",
        "seleccion": "ventana_antes_ahora v2",  # v2 desde #459
        "servidas_por": SERVED_BY_TEXT,
        "no_disponible": NOT_AVAILABLE_TEXT,
    }
    features = document["features"]
    assert isinstance(features, list)
    (feature,) = features
    geometry = feature["geometry"]
    assert geometry["type"] == "MultiPolygon" and len(geometry["coordinates"]) == 2
    for polygon in geometry["coordinates"]:
        assert polygon[0][0] == polygon[0][-1]  # anillo cerrado
    assert set(feature["properties"]) == {
        "tipo",
        "etiqueta",
        "texto",
        "aviso",
        "confianza",
        "evidencia",
        "criterio",
        "descripcion_criterio",
        "aviso_omision",
        "convergencia",  # #316
        "imagenes_comparacion",  # #456
        "indicio",  # #459
        "ids_anteriores",  # #459
        "tramo",  # #459
    }
    publication = _publication()
    (item,) = publication.content.items
    assert feature["properties"]["convergencia"] == convergence_document(item.convergence)
    block = feature["properties"]["imagenes_comparacion"]
    assert set(block) == set(IMAGES_BLOCK_KEYS)
    assert block["aviso"] == INDICIO_IMAGES_WARNING and block["no_disponible"] is None
    (window,) = block["ventanas"]
    assert [i["franja"] for i in window["imagenes"]] == list(INDICIO_IMAGE_SLOTS)
    assert set(feature["properties"]["convergencia"]) == set(TABLE_KEYS)
    text = (tmp_path / published.path).read_text(encoding="utf-8")
    # La confianza (0.7) no sale; un «410.7» de una coordenada del tramo no cuenta (#846).
    assert "VP-2" not in text and "33.541" not in text
    assert not re.search(r"(?<![\d.])0\.7(?!\d)", text)
    assert "00000000000000a1" not in text  # el record_id no sale
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    assert sidecar["redistribucion"] == "publicable"
    # Dos de la evidencia y una por vuelo publicado (AMS y PNOA 2023, #456).
    assert len(sidecar["fuentes"]) == 4  # type: ignore[arg-type]
    images_block = sidecar["imagenes_comparacion"]
    assert isinstance(images_block, dict)
    assert images_block["franjas"] == list(INDICIO_IMAGE_SLOTS)
    assert images_block["periodos"] == ["1956-1957", "2023"]
    assert images_block["aviso"] == INDICIO_IMAGES_WARNING
    assert images_block["alojadas_en_el_sitio"] is False
    assert images_block["atribucion"] == [
        "Obra derivada de Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es",
        "Obra derivada de PNOA 2023 CC-BY 4.0 scne.es",
    ]
    block = sidecar["convergencia"]
    assert isinstance(block, dict) and set(block) == set(SIDECAR_KEYS)
    assert block["umbral_aparece"] == 0.5
    # La atribución de la capa suma las de las filas de la tabla, ordenada y sin repetir.
    assert publication.convergence_notes is not None
    rows = {a for _, attributions, _ in publication.convergence_notes.sources for a in attributions}
    assert rows
    for attributions in (props["atribucion"], sidecar["atribucion"]):
        assert isinstance(attributions, list)
        assert rows <= set(attributions)
        assert attributions == sorted(set(attributions))


@pytest.mark.parametrize(
    "url",
    [
        "https://example.invalid/x?ref=99043A00109001",
        "https://example.invalid/x?Poligono=1&Parcela=9001",
    ],
)
def test_barrera_de_referencias_no_escribe_nada(tmp_path: Path, url: str) -> None:
    with pytest.raises(PublishedLayerError, match="referencia o localizador de parcela"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication(url)])
    assert list(tmp_path.iterdir()) == []


def test_sin_publicaciones_no_escribe(tmp_path: Path) -> None:
    assert GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([]) == ()
    assert list(tmp_path.iterdir()) == []


def test_el_indice_conserva_las_capas_de_trazados(tmp_path: Path) -> None:
    existing = {
        "type": "FeatureCollection",
        "properties": {
            "nombre_municipio": "Colmenar de Oreja",
            "procedencia": {"fecha_descarga": "2026-11-26"},
        },
        "features": [
            {"geometry": {"type": "LineString", "coordinates": [[-3.5, 40.1], [-3.4, 40.2]]}}
        ],
    }
    for layer in ("vias_pecuarias", "camino_actual"):
        (tmp_path / layer).mkdir()
        (tmp_path / layer / "28043.geojson").write_text(json.dumps(existing), encoding="utf-8")
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication()])
    index = json.loads((tmp_path / "indice.json").read_text(encoding="utf-8"))
    (entry,) = index["municipios"]
    assert set(entry["capas"]) == {"camino_actual", "discrepancias", "vias_pecuarias"}


def test_fichero_publicado_ilegible_de_otra_capa_no_escribe_nada(tmp_path: Path) -> None:
    (tmp_path / "vias_pecuarias").mkdir()
    (tmp_path / "vias_pecuarias" / "28045.geojson").write_text("{", encoding="utf-8")
    with pytest.raises(PublishedLayerError, match="ilegible"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication()])
    assert not (tmp_path / "discrepancias").exists()


def test_por_encima_del_umbral_falla_sin_escribir_nada(tmp_path: Path) -> None:
    """#316 (ADR 0057 §8): ya no se marca `over_threshold`; falla antes de escribir."""
    with pytest.raises(PublishedLayerError, match="por encima del umbral de 10"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO, size_threshold_bytes=10).publish(
            [_publication()]
        )
    assert list(tmp_path.iterdir()) == []
    (published,) = GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication()])
    assert published.over_threshold is False


def test_tabla_no_validada_no_escribe_nada(tmp_path: Path) -> None:
    publication = _publication()
    (item,) = publication.content.items
    broken = dataclasses.replace(
        item, convergence=dataclasses.replace(item.convergence, title="Otro título")
    )
    content = dataclasses.replace(publication.content, items=(broken,))
    with pytest.raises(
        PublishedLayerError,
        match="discrepancias/28043: tabla de convergencia: el título no es el validado",
    ):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish(
            [dataclasses.replace(publication, content=content)]
        )
    assert list(tmp_path.iterdir()) == []


def _with_images(
    publication: DiscrepancyLayerPublication, images: IndicioImages
) -> DiscrepancyLayerPublication:
    (item,) = publication.content.items
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, images=images),)
    )
    return dataclasses.replace(publication, content=content)


def _bypassed(images: IndicioImages, **changes: object) -> IndicioImages:
    """Un bloque que se salta las invariantes de la entidad (para probar la última barrera)."""
    broken = object.__new__(IndicioImages)
    for name in ("window", "warning", "not_available"):
        object.__setattr__(broken, name, changes.get(name, getattr(images, name)))
    return broken


def test_bloque_de_imagenes_con_otro_aviso_no_escribe_nada(tmp_path: Path) -> None:
    publication = _publication()
    (item,) = publication.content.items
    broken = _bypassed(item.images, warning="Otro aviso")
    with pytest.raises(
        PublishedLayerError,
        match="discrepancias/28043: imágenes de comparación: el aviso de las imágenes no tiene",
    ) as error:
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_with_images(publication, broken)])
    assert "Otro aviso" not in str(error.value)
    assert list(tmp_path.iterdir()) == []


def test_bloque_de_imagenes_con_otra_franja_no_escribe_nada(tmp_path: Path) -> None:
    publication = _publication()
    (item,) = publication.content.items
    window = item.images.window
    assert window is not None
    image = dataclasses.replace(window.images[0], slot="1997-2003")
    broken = _bypassed(
        item.images, window=dataclasses.replace(window, images=(image, window.images[1]))
    )
    with pytest.raises(PublishedLayerError, match="imágenes de comparación: bloque de imágenes"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_with_images(publication, broken)])
    assert list(tmp_path.iterdir()) == []


def test_indicio_demasiado_largo_publica_el_bloque_sin_ventanas(tmp_path: Path) -> None:
    publication = _publication()
    too_long = IndicioImages(None, INDICIO_IMAGES_WARNING, NOT_AVAILABLE_TEXT)
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_with_images(publication, too_long)])
    document = _load(tmp_path / "discrepancias" / "28043.geojson")
    features = document["features"]
    assert isinstance(features, list)
    (feature,) = features
    assert feature["properties"]["imagenes_comparacion"] == {
        "aviso": INDICIO_IMAGES_WARNING,
        "ventanas": [],
        "no_disponible": NOT_AVAILABLE_TEXT,
    }
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    block = sidecar["imagenes_comparacion"]
    assert isinstance(block, dict)
    assert block["servidores"] == [] and block["atribucion"] == []
    assert len(sidecar["fuentes"]) == 2  # type: ignore[arg-type]


def _with_legal_status(publication: DiscrepancyLayerPublication) -> DiscrepancyLayerPublication:
    """La publicación con un estado jurídico sintético en su indicio (#399)."""
    bopm = Provenance("SINTÉTICO BOPM", "https://example.invalid/bopm", date(2026, 11, 29), "SINT")
    act = LegalAct(
        kind="antecedente_acuerdo_municipal",
        act_date=date(1913, 2, 1),
        date_precision="mes",
        scope=ActScope("via_completa"),
        identifier="BOPM-19130531-p3",
        bulletin="BOPM",
        url="https://example.invalid/bopm/1913",
        published_on=date(1913, 5, 31),
        page=3,
        section_description=None,
        provenance=bopm,
    )
    statuses = publish_legal_statuses(
        [LegalStatusUnit("Vereda de la Mesa", "antecedente_sin_deslinde_aprobado", (act,))]
    )
    (item,) = publication.content.items
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, legal_status=statuses),)
    )
    return dataclasses.replace(
        publication, content=content, legal_status_notes=legal_status_notes([statuses])
    )


def test_estado_juridico_en_la_feature_y_en_la_procedencia(tmp_path: Path) -> None:
    """#399: la propiedad y el bloque solo salen si el indicio lo lleva, con su lista blanca."""
    GeoJsonPublishedDiscrepancySink(tmp_path / "sin", REPO).publish([_publication()])
    plain = (tmp_path / "sin" / "discrepancias" / "28043.geojson").read_text(encoding="utf-8")
    plain_sidecar = tmp_path / "sin" / "discrepancias" / "28043.geojson.procedencia.json"
    assert "estado_juridico" not in plain
    assert "estado_juridico" not in plain_sidecar.read_text(encoding="utf-8")

    GeoJsonPublishedDiscrepancySink(tmp_path / "con", REPO).publish(
        [_with_legal_status(_publication())]
    )
    layer = _load(tmp_path / "con" / "discrepancias" / "28043.geojson")
    features = layer["features"]
    assert isinstance(features, list)
    assert features[0]["properties"]["estado_juridico"] == [
        {
            "via": "Vereda de la Mesa",
            "estado": "antecedente_sin_deslinde_aprobado",
            "texto": "acuerdo municipal de deslindar (1913); sin deslinde aprobado localizado",
            "actos": [
                {
                    "tipo": "antecedente_acuerdo_municipal",
                    "fecha": "1913-02",
                    "cita": "BOPM de 31-05-1913, p. 3",
                    "url": "https://example.invalid/bopm/1913",
                }
            ],
        }
    ]
    sidecar = _load(tmp_path / "con" / "discrepancias" / "28043.geojson.procedencia.json")
    block = sidecar["estado_juridico"]
    assert isinstance(block, dict)
    assert block["disposiciones"] == [
        {
            "boletin": "BOPM",
            "cita": "BOPM de 31-05-1913, p. 3",
            "origen": "SINTÉTICO BOPM",
            "url": "https://example.invalid/bopm/1913",
            "fecha_descarga": "2026-11-29",
            "licencia": "SINT",
        }
    ]
    assert block["textos"]["huella"] == LEGAL_STATUS_TEXT_VALIDATION.text_hash
    # Lo demás del .procedencia.json, igual.
    del sidecar["estado_juridico"]
    assert sidecar == json.loads(plain_sidecar.read_text(encoding="utf-8"))


def test_estado_juridico_no_validado_no_escribe_nada(tmp_path: Path) -> None:
    publication = _with_legal_status(_publication())
    (item,) = publication.content.items
    (status,) = item.legal_status
    broken = dataclasses.replace(status, text="acuerdo municipal de deslindar (1999); otro")
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, legal_status=(broken,)),)
    )
    with pytest.raises(
        PublishedLayerError,
        match="discrepancias/28043: estado jurídico: texto que no tiene la forma aprobada",
    ):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish(
            [dataclasses.replace(publication, content=content)]
        )
    assert list(tmp_path.iterdir()) == []


def test_palabra_vetada_en_el_fichero_no_escribe_nada(tmp_path: Path) -> None:
    publication = dataclasses.replace(_publication(), municipality_name="Villa Ilegal")
    with pytest.raises(PublishedLayerError, match="palabras vetadas"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([publication])
    assert list(tmp_path.iterdir()) == []


def test_barreras_tambien_en_el_indice(tmp_path: Path) -> None:
    """Un fichero ya publicado de otra capa con una palabra vetada o una referencia llega al
    índice: no se escribe nada."""
    for name, match in (
        ("Villa Ilegal", "indice.json: contiene palabras vetadas"),
        ("Villa 99043A00109001", "indice.json: contiene algo con forma de referencia"),
    ):
        site = tmp_path / name.replace(" ", "_")
        existing = {
            "type": "FeatureCollection",
            "properties": {
                "nombre_municipio": name,
                "procedencia": {"fecha_descarga": "2026-11-26"},
            },
            "features": [
                {"geometry": {"type": "LineString", "coordinates": [[-3.5, 40.1], [-3.4, 40.2]]}}
            ],
        }
        (site / "vias_pecuarias").mkdir(parents=True)
        (site / "vias_pecuarias" / "28045.geojson").write_text(
            json.dumps(existing), encoding="utf-8"
        )
        with pytest.raises(PublishedLayerError, match=match):
            GeoJsonPublishedDiscrepancySink(site, REPO).publish([_publication()])
        assert not (site / "discrepancias").exists()
        assert not (site / "indice.json").exists()


# --- Cita del callejero oficial (historia #625) ----------------------------------------


def _with_citation() -> DiscrepancyLayerPublication:
    """`_publication()` con la cita del callejero en su única feature."""
    publication = _publication()
    snapshot = empty_street_layer()
    citation = publish_street_citation(snapshot)
    items = tuple(
        dataclasses.replace(item, street_citation=citation) for item in publication.content.items
    )
    return dataclasses.replace(
        publication,
        content=dataclasses.replace(publication.content, items=items),
        street_citation_notes=street_citation_notes(snapshot, len(items), 0),
    )


def test_cita_del_callejero_al_final_de_la_tabla_y_bloque_callejero(tmp_path: Path) -> None:
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_with_citation()])
    document: Any = _load(tmp_path / "discrepancias" / "28043.geojson")
    (feature,) = document["features"]
    rows = feature["properties"]["convergencia"]["filas"]
    assert rows[-1]["fuente"] == "callejero_oficial"
    assert rows[-1]["texto"] == STREET_CITATION_TEXT
    assert STREET_DIRECTORY_ATTRIBUTION in document["properties"]["atribucion"]
    sidecar: Any = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    assert set(sidecar["callejero"]) == set(STREET_SIDECAR_KEYS)
    assert sidecar["fecha_descarga"] == "2026-12-05"  # la capa del callejero es la más reciente


def test_cita_del_callejero_con_otro_texto_no_escribe_nada(tmp_path: Path) -> None:
    publication = _with_citation()
    item = publication.content.items[0]
    assert item.street_citation is not None
    altered = dataclasses.replace(
        item.street_citation, text=STREET_CITATION_TEXT.replace("Prueba", "Prveba")
    )
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, street_citation=altered),)
    )
    with pytest.raises(PublishedLayerError, match="callejero oficial: un texto de la cita"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish(
            [dataclasses.replace(publication, content=content)]
        )
    assert list(tmp_path.iterdir()) == []


def test_sin_notas_del_callejero_no_hay_bloque(tmp_path: Path) -> None:
    """Sin notas del callejero (llamadores antiguos) no hay bloque `callejero`."""
    GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([_publication()])
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    assert "callejero" not in sidecar


# --- Marca de revisión y de campo (historia #735, ADR 0129) -----------------------------------


def _marked(
    monkeypatch: pytest.MonkeyPatch,
    review: str | None = "revisado",
    field: bool = False,
) -> DiscrepancyLayerPublication:
    from parcel_intel.domain import indicio_public_review_texts as review_texts
    from parcel_intel.domain.field_check_texts import PublicFieldMark
    from parcel_intel.domain.indicio_public_marks import (
        IndicioPublicMarking,
        IndicioPublicMarks,
        IndicioReviewNotes,
        PublicReviewMark,
    )
    from parcel_intel.domain.public_card import TextValidation
    from parcel_intel.domain.published_discrepancy import with_review_marks

    validation = TextValidation(
        date(2026, 12, 9),
        "https://example.invalid/sintetico",
        review_texts.compute_indicio_public_review_text_hash(),
    )
    monkeypatch.setattr(review_texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", validation)
    publication = _publication()
    (item,) = publication.content.items
    review_mark = (
        PublicReviewMark("revisado", review_texts.REVIEWED_MARK_TEXT)
        if review == "revisado"
        else None
    )
    field_mark = (
        PublicFieldMark(
            "comprobado_en_campo", "2026-12", "Comprobado sobre el terreno, diciembre de 2026"
        )
        if field
        else None
    )
    notes = IndicioReviewNotes(
        1 if review == "revisado" else 0,
        1 if review == "retirado" else 0,
        0,
        1 if field else 0,
        validation if review == "revisado" else None,
    )
    if review == "retirado":  # #871, ADR 0153: se retira, sin marca
        return with_review_marks(publication, IndicioPublicMarking((), (item.public_id,), notes))
    mark = IndicioPublicMarks(item.public_id, review_mark, field_mark)
    return with_review_marks(publication, IndicioPublicMarking((mark,), (), notes))


def test_735_feature_con_revision_y_campo_y_bloque_del_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.domain.indicio_public_review_texts import INDICIO_IMAGES_WARNING_REVIEWED

    publication = _marked(monkeypatch, field=True)
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    rendered = sink.render(publication)
    (feature,) = rendered.features
    assert feature.properties["revision"] == {
        "estado": "revisado",
        "texto": "Revisado por una persona.",
    }
    assert feature.properties["campo"] == {
        "valor": "comprobado_en_campo",
        "mes": "2026-12",
        "texto": "Comprobado sobre el terreno, diciembre de 2026",
    }
    images = feature.properties["imagenes_comparacion"]
    assert isinstance(images, dict) and images["aviso"] == INDICIO_IMAGES_WARNING_REVIEWED
    assert list(tmp_path.iterdir()) == []  # render no escribe
    sink.publish([publication])
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    block = sidecar["revision_indicios"]
    assert isinstance(block, dict)
    assert set(block) == {"metodo", "criterio", "textos", "recuento"}
    assert block["metodo"] == "marca_revision_indicio@2"
    assert block["recuento"] == {
        "revisados": 1,
        "retirados_por_revision": 0,
        "sin_marca": 0,
        "comprobados_en_campo": 1,
    }
    assert isinstance(block["textos"], dict) and len(block["textos"]["huella"]) == 64


def test_735_sin_marcas_el_documento_no_cambia(tmp_path: Path) -> None:
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    (feature,) = sink.render(_publication()).features
    assert "revision" not in feature.properties and "campo" not in feature.properties
    sink.publish([_publication()])
    assert "revision_indicios" not in _load(
        tmp_path / "discrepancias" / "28043.geojson.procedencia.json"
    )


def test_735_marca_sin_visto_bueno_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.domain import indicio_public_review_texts as review_texts

    publication = _marked(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", None)
    with pytest.raises(PublishedLayerError, match="visto bueno"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([publication])
    assert list(tmp_path.iterdir()) == []


def test_735_marca_con_otro_texto_o_aviso_incoherente_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publication = _marked(monkeypatch)
    (item,) = publication.content.items
    assert item.review_mark is not None
    altered = dataclasses.replace(item.review_mark, texto="Revisado y bien.")
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, review_mark=altered),)
    )
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    with pytest.raises(PublishedLayerError, match="claves fuera de la lista cerrada"):
        sink.publish([dataclasses.replace(publication, content=content)])
    no_mark = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, review_mark=None),)
    )
    with pytest.raises(PublishedLayerError, match="aviso de imágenes incoherente"):
        sink.publish([dataclasses.replace(publication, content=no_mark)])
    assert list(tmp_path.iterdir()) == []


def test_871_estado_sin_confirmar_ya_no_se_publica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publication = _marked(monkeypatch)
    (item,) = publication.content.items
    assert item.review_mark is not None
    old = dataclasses.replace(
        item.review_mark,
        estado="sin_confirmar",  # type: ignore[arg-type]
        texto="Revisado por una persona: sin confirmar.",
    )
    content = dataclasses.replace(
        publication.content, items=(dataclasses.replace(item, review_mark=old),)
    )
    with pytest.raises(PublishedLayerError, match="revisión de indicios"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish(
            [dataclasses.replace(publication, content=content)]
        )
    assert list(tmp_path.iterdir()) == []


def test_871_retirado_no_se_escribe_y_los_agregados_no_cambian(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Colección vacía sin entrada en el índice (ADR 0128 §4); `procedencia`, `atribucion`,
    `fuentes` e `imagenes_comparacion` como sin la retirada (ADR 0153 §3)."""
    unmarked = _publication()
    retired = _marked(monkeypatch, review="retirado")
    assert retired.content.items == () and len(retired.withdrawn_by_review) == 1
    before_dir, after_dir = tmp_path / "antes", tmp_path / "despues"
    GeoJsonPublishedDiscrepancySink(before_dir, REPO).publish([unmarked])
    GeoJsonPublishedDiscrepancySink(after_dir, REPO).publish([retired])
    layer_before = _load(before_dir / "discrepancias" / "28043.geojson")
    layer_after = _load(after_dir / "discrepancias" / "28043.geojson")
    assert layer_after["features"] == []
    assert layer_after["properties"] == layer_before["properties"]
    sidecar_before = _load(before_dir / "discrepancias" / "28043.geojson.procedencia.json")
    sidecar_after = _load(after_dir / "discrepancias" / "28043.geojson.procedencia.json")
    block = sidecar_after.pop("revision_indicios")
    assert sidecar_after == sidecar_before
    assert isinstance(block, dict) and block["textos"] is None
    assert block["recuento"] == {
        "revisados": 0,
        "retirados_por_revision": 1,
        "sin_marca": 0,
        "comprobados_en_campo": 0,
    }
    index = _load(after_dir / "indice.json")
    assert "discrepancias" not in json.dumps(index)


def test_871_recuento_de_retirados_incoherente_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    retired = _marked(monkeypatch, review="retirado")
    assert retired.review_notes is not None
    wrong = dataclasses.replace(
        retired, review_notes=dataclasses.replace(retired.review_notes, withdrawn=0)
    )
    with pytest.raises(PublishedLayerError, match="retirada incoherente"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([wrong])
    assert list(tmp_path.iterdir()) == []


# --- Capa informativa (historia #825, ADR 0145) ---------------------------------------------


def _informative(
    monkeypatch: pytest.MonkeyPatch, textos: tuple[str, ...] | None = None
) -> DiscrepancyLayerPublication:
    from parcel_intel.domain import indicio_informative_texts as informative
    from parcel_intel.domain.indicio_public_marks import PublicInformativeMark

    publication = _marked(monkeypatch)
    (item,) = publication.content.items
    chosen = textos or (informative.INFORMATIVE_CARD_TEXTS["desplazado_transitable"],)
    notes = publication.review_notes
    assert notes is not None
    content = dataclasses.replace(
        publication.content,
        items=(dataclasses.replace(item, informative_mark=PublicInformativeMark(chosen)),),
    )
    return dataclasses.replace(
        publication,
        content=content,
        review_notes=dataclasses.replace(
            notes,
            informative=1,
            informative_validation=informative.INDICIO_INFORMATIVE_TEXT_VALIDATION,
        ),
    )


def test_825_feature_con_informativo_y_bloque_del_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.domain import indicio_informative_texts as informative

    publication = _informative(monkeypatch)
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    (feature,) = sink.render(publication).features
    assert feature.properties["informativo"] == {
        "textos": [informative.INFORMATIVE_CARD_TEXTS["desplazado_transitable"]]
    }
    sink.publish([publication])
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    block = sidecar["indicios_informativos"]
    mark = informative.INDICIO_INFORMATIVE_TEXT_VALIDATION
    assert mark is not None
    assert block == {
        "metodo": "capa_informativa_indicio@1",
        "textos": {
            "validado_por_fundador": mark.validated_by_founder.isoformat(),
            "url": mark.validation_url,
            "huella": mark.text_hash,
        },
        "recuento": 1,
    }


def test_825_sin_informativos_no_hay_clave_ni_bloque(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publication = _marked(monkeypatch)
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    (feature,) = sink.render(publication).features
    assert "informativo" not in feature.properties
    sink.publish([publication])
    sidecar = _load(tmp_path / "discrepancias" / "28043.geojson.procedencia.json")
    assert "indicios_informativos" not in sidecar


@pytest.mark.parametrize(
    "textos",
    [
        ("Informativo: un texto que no es el aprobado.",),
        (
            "Informativo: el camino se ha ido desdibujando con el tiempo; no se observa ocupación.",
            "Informativo: trazado desplazado respecto al oficial, transitable.",
        ),
    ],
)
def test_825_texto_no_aprobado_o_fuera_de_orden_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, textos: tuple[str, ...]
) -> None:
    publication = _informative(monkeypatch, textos)
    with pytest.raises(PublishedLayerError, match="indicios informativos"):
        GeoJsonPublishedDiscrepancySink(tmp_path, REPO).publish([publication])
    assert list(tmp_path.iterdir()) == []


def test_825_sin_la_marca_de_los_textos_o_sin_revisado_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.domain import indicio_informative_texts as informative

    publication = _informative(monkeypatch)
    (item,) = publication.content.items
    unconfirmed = dataclasses.replace(  # forma antigua: ya no se publica (#871)
        publication.content,
        items=(
            dataclasses.replace(
                item,
                review_mark=dataclasses.replace(
                    item.review_mark,  # type: ignore[type-var]
                    estado="sin_confirmar",
                    texto="Revisado por una persona: sin confirmar.",
                ),
            ),
        ),
    )
    sink = GeoJsonPublishedDiscrepancySink(tmp_path, REPO)
    with pytest.raises(PublishedLayerError, match="revisión de indicios"):
        sink.publish([dataclasses.replace(publication, content=unconfirmed)])
    monkeypatch.setattr(informative, "INDICIO_INFORMATIVE_TEXT_VALIDATION", None)
    with pytest.raises(PublishedLayerError, match="indicios informativos"):
        sink.publish([publication])
    assert list(tmp_path.iterdir()) == []
