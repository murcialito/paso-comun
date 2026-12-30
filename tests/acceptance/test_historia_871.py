"""Aceptación de la historia #871 (hija B de #868, ADR 0153): los indicios con rechazo vigente no
se publican.

Todo con fixtures sintéticas y `tmp_path`: la publicación usa los dobles de
`tests/application/test_publish_discrepancies.py` (como #735) y la guarda la colección de
`tests/fixtures/backoffice_indicios/`. Nada toca el `data/` real ni la red. CA11 mide los datos
reales del piloto tras la republicación: es `integration` y `fuera_de_ci`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import copy
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import (
    PublishedIndicioFileReader,
    parse_published_indicio_document,
)
from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.adapters.published_layers.revisable_writer import GeoJsonRevisableIndicioWriter
from parcel_intel.application.republish_decisions import RepublishDecisionsUseCase
from parcel_intel.cli import main
from parcel_intel.domain import indicio_public_review_texts as review_texts
from parcel_intel.domain.candidate_review import ReviewerRoster
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.indicio_images import INDICIO_IMAGES_WARNING
from parcel_intel.domain.indicio_package import indicio_fingerprint, reviewable_indicios
from parcel_intel.domain.indicio_public_marks import IndicioReviewNotes
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.republication import (
    INDEX_PROVENANCE_PATH,
    LEGACY_PUBLISHED_FINGERPRINT_METHOD,
    PUBLISHED_FINGERPRINT_METHOD,
    IndicioWithdrawalCheck,
    PublicationInputManifest,
    PublishedChange,
    RepublicationCounts,
    check_republication,
    count_published,
    published_fingerprint,
    published_paths,
    required_input_members,
)
from parcel_intel.domain.republication_summary import (
    MunicipalRepublicationSummary,
    parse_summary,
    republication_pr_body,
    summary_document,
)
from parcel_intel.ports.republication import RehearsalOutcome
from tests.application.test_publish_discrepancies import (
    ID_B,
    ID_C,
    _approve,
    _checked,
    _Checks,
    _pair,
    _record,
    _Reviews,
    _Setup,
)
from tests.fixtures.backoffice_indicios import generar as bo
from tests.marcas import assert_referencia_aprobacion
from tests.site.nodo import ROOT, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

INE = "28043"
REPO = "https://example.invalid/repo"
ID_D = "00000000000000d4"
PAIRS = [
    _pair(
        INE,
        _record(),
        _record(ID_B, offset=300.0),
        _record(ID_C, offset=600.0),
        _record(ID_D, offset=900.0),
    )
]
ALIAS_A, ALIAS_B = "revisora-uno", "revisora-dos"
SECRET_NOTE = "NOTA-DE-MOTIVO-QUE-NO-DEBE-SALIR"
DISC = f"discrepancias/{INE}.geojson"
SIDE = f"{DISC}.procedencia.json"


class _Out:
    """Lo que escribe la publicación de un municipio, leído del disco."""

    def __init__(self, root: Path, result: Any) -> None:
        self.root = root
        self.site = root / "site"
        self.revisables = root / "revisables"
        self.result = result
        self.text = (self.site / DISC).read_text(encoding="utf-8")
        self.sidecar_text = (self.site / SIDE).read_text(encoding="utf-8")
        self.index_text = (self.site / "indice.json").read_text(encoding="utf-8")

    @property
    def layer(self) -> dict[str, Any]:
        document: dict[str, Any] = json.loads(self.text)
        return document

    @property
    def sidecar(self) -> dict[str, Any]:
        document: dict[str, Any] = json.loads(self.sidecar_text)
        return document

    def by_id(self) -> dict[str, dict[str, Any]]:
        return {f["id"]: f for f in self.layer["features"]}


def _publish(root: Path, reviews: Any = None, checks: Any = None) -> _Out:
    sink = GeoJsonPublishedDiscrepancySink(root / "site", REPO)
    writer = GeoJsonRevisableIndicioWriter(root / "revisables")
    setup = _Setup(PAIRS, reviews=reviews, field_checks=checks, sink=sink, revisables=writer)
    result = setup.use_case.execute([INE])
    assert result.failures == () and result.revisables_failure is None
    return _Out(root, result)


def _reject(item: Any, sha: str | None, reviewer: str = ALIAS_A) -> IndicioReview:
    return replace(
        _approve(item, sha=sha or "0" * 64, reviewer=reviewer),
        status="rejected",
        indicio_sha256=sha,
        review_note=SECRET_NOTE,
    )


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Publicación sin revisiones ni comprobaciones y sus cuatro tramos."""
    out = _publish(tmp_path_factory.mktemp("h871") / "base")
    file = PublishedIndicioFileReader(out.site).read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    assert len(items) == 4
    return {"out": out, "items": items}


# --- CA1 ---------------------------------------------------------------------------------


def test_ca1_rechazado_vigente_no_se_publica_y_solo_cambia_revision_indicios(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA1. Dado un tramo con revisión resuelta `rechazado`, sin conflicto de orígenes y con todas las decisiones sobre la huella actual (o la de su origen unido, ADR 0133 §8), cuando se ejecuta `publicar-discrepancias`, entonces no figura en `site/datos/discrepancias/<ine>.geojson`, y ni `indice.json`, ni el kit de campo, ni QField, ni el GPX, ni los informes, ni la capa informativa lo muestran o lo cuentan. Sí figura en el revisable de la hija A. *(Ajustado en diseño.)* Los bloques de método del `.procedencia.json` (`tramos`, `convergencia`, `imagenes_comparacion`, `fuentes`, `atribucion`, `callejero`, `planeamiento`, `estado_juridico`, `retirada`, `contexto_retirado` y `union_fuentes_contraste`) y la `atribucion` y la `procedencia` de la colección describen la tubería antes de la revisión y no cambian. La única huella pública es `retirados_por_revision`. Un test publica el mismo municipio con y sin el rechazo, y el `.procedencia.json` solo difiere en `revision_indicios`."""
    a, b, c, d = base["items"]
    out = _publish(
        tmp_path, reviews=_Reviews(IndicioReviewSet((_reject(b, indicio_fingerprint(b)),)))
    )
    ids = set(out.by_id())
    assert ids == {a.tramo_id, c.tramo_id, d.tramo_id}
    # Ni el id, ni el motivo, ni la revisora salen a ningún fichero publicado.
    for text in (out.text, out.sidecar_text, out.index_text):
        for secret in (b.tramo_id, SECRET_NOTE, ALIAS_A):
            assert secret not in text
    # Kit de campo, QField, GPX, informes y capa informativa leen lo publicado: no lo ven.
    published = PublishedIndicioFileReader(out.site).read(INE)
    assert published is not None and b.tramo_id not in {
        i.tramo_id for i in reviewable_indicios(published)
    }
    # La colección revisable interna sí lo tiene, y el lector de revisión lo marca retirado.
    revisable = json.loads((out.revisables / f"{INE}.geojson").read_text(encoding="utf-8"))
    assert [f["id"] for f in revisable["features"]] == [i.tramo_id for i in base["items"]]
    merged = RevisableIndicioFileReader(out.site, out.revisables).read(INE)
    assert merged is not None and merged.retired_by_review == frozenset({b.tramo_id})
    # Colección: `atribucion`, `procedencia` y el resto de propiedades, iguales.
    assert out.layer["properties"] == base["out"].layer["properties"]
    # Procedencia: solo difiere `revision_indicios`.
    before, after = dict(base["out"].sidecar), dict(out.sidecar)
    block = after.pop("revision_indicios")
    assert after == before
    assert block["recuento"]["retirados_por_revision"] == 1
    # Las features que siguen, byte a byte las de antes.
    previous = base["out"].by_id()
    for tramo_id, feature in out.by_id().items():
        assert json.dumps(feature, sort_keys=True) == json.dumps(previous[tramo_id], sort_keys=True)


def test_ca1_caso_no_trivial_retirado_junto_a_un_aprobado(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA1 (caso no trivial, lección de #736). Un retirado y un aprobado vecinos: se retira solo
    el rechazado y el aprobado conserva su marca."""
    a, b, *_ = base["items"]
    reviews = IndicioReviewSet((_approve(a), _reject(b, indicio_fingerprint(b))))
    out = _publish(tmp_path, reviews=_Reviews(reviews))
    by_id = out.by_id()
    assert b.tramo_id not in by_id
    assert by_id[a.tramo_id]["properties"]["revision"]["estado"] == "revisado"
    assert out.sidecar["revision_indicios"]["recuento"] == {
        "revisados": 1,
        "retirados_por_revision": 1,
        "sin_marca": 2,
        "comprobados_en_campo": 0,
    }


def test_ca1_si_se_retiran_todos_la_coleccion_queda_vacia_y_sin_entrada_en_el_indice(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA1 (ADR 0128 §4). Si se retiran todos, la colección queda vacía y sin entrada en
    `indice.json`; la revisable conserva los cuatro."""
    reviews = IndicioReviewSet(tuple(_reject(i, indicio_fingerprint(i)) for i in base["items"]))
    out = _publish(tmp_path, reviews=_Reviews(reviews))
    assert out.layer["features"] == []
    assert out.layer["properties"] == base["out"].layer["properties"]
    index = json.loads(out.index_text)
    assert all("discrepancias" not in m.get("capas", {}) for m in index["municipios"])
    revisable = json.loads((out.revisables / f"{INE}.geojson").read_text(encoding="utf-8"))
    assert len(revisable["features"]) == 4
    assert out.sidecar["revision_indicios"]["recuento"]["retirados_por_revision"] == 4


# --- CA2 / CA3 / CA4 --------------------------------------------------------------------


def test_ca2_rechazo_sobre_otra_huella_o_sin_huella_sigue_publicado_sin_marca(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA2. Dado un rechazo sobre una huella anterior (o sin huella), cuando se publica, entonces el tramo sigue publicado sin marca de revisión."""
    a, b, *_ = base["items"]
    reviews = IndicioReviewSet((_reject(a, "7" * 64), _reject(b, None)))
    out = _publish(tmp_path, reviews=_Reviews(reviews))
    by_id = out.by_id()
    for item in (a, b):
        assert "revision" not in by_id[item.tramo_id]["properties"]
    assert len(by_id) == 4
    assert out.sidecar["revision_indicios"]["recuento"]["retirados_por_revision"] == 0


def test_ca3_en_disputa_sigue_publicado_sin_marca(base: dict[str, Any], tmp_path: Path) -> None:
    """CA3. Dado un tramo `en_disputa`, cuando se publica, entonces sigue publicado sin marca."""
    c = base["items"][2]
    roster = ReviewerRoster((ALIAS_A, ALIAS_B))
    reviews = IndicioReviewSet(
        (_approve(c, reviewer=ALIAS_A), _reject(c, indicio_fingerprint(c), reviewer=ALIAS_B)),
        roster,
    )
    out = _publish(tmp_path, reviews=_Reviews(reviews))
    feature = out.by_id()[c.tramo_id]
    assert "revision" not in feature["properties"]
    assert json.dumps(feature, sort_keys=True) == json.dumps(
        base["out"].by_id()[c.tramo_id], sort_keys=True
    )


def test_ca4_aprobado_conserva_marca_aviso_e_informativo(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA4. Dado un tramo `aprobado` vigente, entonces conserva su marca `revisado`, su aviso de imágenes de revisado y los textos informativos de #825, sin cambios."""
    a, b, *_ = base["items"]
    qualified = replace(_approve(a), qualifiers=("desplazado_transitable",))
    reviews = IndicioReviewSet((qualified, _reject(b, indicio_fingerprint(b))))
    out = _publish(tmp_path, reviews=_Reviews(reviews))
    properties = out.by_id()[a.tramo_id]["properties"]
    assert properties["revision"] == {"estado": "revisado", "texto": "Revisado por una persona."}
    assert (
        properties["imagenes_comparacion"]["aviso"] == review_texts.INDICIO_IMAGES_WARNING_REVIEWED
    )
    assert properties["informativo"]["textos"]
    for other in base["items"][2:]:
        assert out.by_id()[other.tramo_id]["properties"]["imagenes_comparacion"]["aviso"] == (
            INDICIO_IMAGES_WARNING
        )


# --- CA5 / CA6 ---------------------------------------------------------------------------


def test_ca5_contrato_marca_revision_indicio_2_sin_sin_confirmar(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA5. Dado un municipio con rechazados retirados, entonces `revision_indicios` lleva `metodo = marca_revision_indicio@2` y `recuento = {revisados, retirados_por_revision, sin_marca, comprobados_en_campo}`, sin ids, motivo, nota, revisora ni fecha. `sin_confirmar` ya no está en el contrato publicado, ni en el resumen `republicacion@2`, ni en la salida de la CLI. `textos` es `null` si no hay ningún `revisado`."""
    b = base["items"][1]
    out = _publish(
        tmp_path, reviews=_Reviews(IndicioReviewSet((_reject(b, indicio_fingerprint(b)),)))
    )
    block = out.sidecar["revision_indicios"]
    assert block["metodo"] == "marca_revision_indicio@2"
    assert set(block["recuento"]) == {
        "revisados",
        "retirados_por_revision",
        "sin_marca",
        "comprobados_en_campo",
    }
    assert block["textos"] is None  # ningún «revisado»
    for text in (out.text, out.sidecar_text):
        assert "sin_confirmar" not in text and "sin confirmar" not in text
    serialized = json.dumps(block)
    for secret in (b.tramo_id, SECRET_NOTE, ALIAS_A, "T10:00"):
        assert secret not in serialized
    # Resumen de la republicación y cuerpo de la PR.
    counts = RepublicationCounts(reviewed=2, withdrawn=1)
    document = summary_document(
        [MunicipalRepublicationSummary(INE, "republicado", None, 2, counts)]
    )
    assert json.loads(document)["esquema"] == "republicacion@2"
    assert b"sin_confirmar" not in document and b"retirados_por_revision" in document
    assert parse_summary(document)[0].counts == counts
    body = republication_pr_body(parse_summary(document), "c" * 40)
    assert "retirados por revisión 1" in body and "sin confirmar" not in body
    # Línea de la CLI de `publicar-discrepancias`.
    (notes,) = (n for code, n in out.result.review_counts if code == INE)
    lines = main._review_summary(INE, notes)
    assert "retirados_por_revision=1" in lines[0] and "sin_confirmar" not in "".join(lines)


def test_ca6_huella_de_los_textos_intacta_y_sin_constantes_de_sin_confirmar() -> None:
    """CA6. La huella de los textos de la marca (`indicio_public_review_text_fingerprint`) no cambia ni un byte y la marca del fundador del 2026-12-09 sigue valiendo. Ya no existen `UNCONFIRMED_MARK_TEXT`, `FIELD_MARK_ON_UNCONFIRMED` ni el estado público `sin_confirmar`."""
    mark = review_texts.INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION
    # #880 (ADR 0155 §4): el aviso de imágenes de los revisados es el aprobado el 2026-12-21, y
    # la marca del conjunto es la de esa fecha. Los textos de la marca de revisión no cambian.
    assert mark is not None
    assert_referencia_aprobacion(mark.validation_url)
    assert review_texts.REVIEWED_MARK_TEXT == "Revisado por una persona."
    assert review_texts.indicio_public_review_text_fingerprint().splitlines()[0] == (
        "REVISADO|Revisado por una persona."
    )
    assert review_texts.compute_indicio_public_review_text_hash() == mark.text_hash
    assert review_texts.indicio_public_review_texts_approved()
    assert not hasattr(review_texts, "UNCONFIRMED_MARK_TEXT")
    assert not hasattr(review_texts, "FIELD_MARK_ON_UNCONFIRMED")
    from typing import get_args

    from parcel_intel.domain.indicio_public_marks import PublicReviewState

    assert get_args(PublicReviewState) == ("revisado",)
    assert "unconfirmed" not in IndicioReviewNotes.__dataclass_fields__


# --- CA7: guarda -------------------------------------------------------------------------


def _raw(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False, sort_keys=True).encode()


def _collection(ids: list[str], *, reviewed: tuple[str, ...] = ()) -> dict[str, Any]:
    document = bo.discrepancias_document()
    by_id = {f["id"]: f for f in document["features"]}  # type: ignore[attr-defined]
    features = [copy.deepcopy(by_id[i]) for i in ids]
    for feature in features:
        if feature["id"] in reviewed:
            feature["properties"]["revision"] = {"estado": "revisado", "texto": "Revisado por una persona."}
    document["features"] = features
    return document


def _sidecar(withdrawn: int) -> dict[str, Any]:
    return {
        "fuente": "Paso Común",
        "fecha_descarga": "2026-12-01",
        "revision_indicios": {"recuento": {"retirados_por_revision": withdrawn}},
    }


ALL = [bo.ID_A, bo.ID_B, bo.ID_C, bo.ID_D]


def _check(
    before: list[str],
    after: list[str],
    retired: set[str],
    *,
    withdrawn_before: int | None = None,
    withdrawn_after: int | None = None,
    revisable: dict[str, Any] | None = None,
    after_doc: dict[str, Any] | None = None,
) -> tuple[bool, str | None]:
    source = revisable or _collection(ALL)
    items = reviewable_indicios(parse_published_indicio_document(source, INE))
    check = IndicioWithdrawalCheck(
        revisable=tuple((i.tramo_id, indicio_fingerprint(i)) for i in items),
        retired=frozenset(retired),
        withdrawn_before=len(ALL) - len(before) if withdrawn_before is None else withdrawn_before,
        withdrawn_after=len(ALL) - len(after) if withdrawn_after is None else withdrawn_after,
    )
    changes = [
        PublishedChange(DISC, _raw(_collection(before)), _raw(after_doc or _collection(after)))
    ]
    verdict = check_republication(INE, changes, False, check)
    return verdict.allowed, verdict.reason


def test_ca7_guarda_admite_solo_la_retirada_de_un_rechazo_vigente() -> None:
    """CA7. Guarda (ADR 0153 §6). Dado un ensayo en el que desaparece un tramo con rechazo vigente según las revisiones de `curated/indicios` y la huella de su feature publicada, entonces se acepta. Se niega (`fuera_de_lista_blanca`) cuando: desaparece otro tramo; reaparece un tramo con rechazo vigente; o cambia una feature que sigue o su orden relativo. Se niega con `huella_distinta` cuando una feature publicada no está en el revisable del ensayo con la misma huella, o cuando no cuadra `publicadas + retirados_por_revision = revisables` antes o después. Si cambia el conjunto de features, se acepta que cambie el `bbox` del índice. Un tramo que reaparece porque su rechazo dejó de estar vigente se acepta."""
    # Se acepta: desaparece ID_B, con rechazo vigente (y vecino de ID_A, del mismo indicio).
    assert _check(ALL, [bo.ID_A, bo.ID_C, bo.ID_D], {bo.ID_B}) == (True, None)
    # Reaparece porque el rechazo dejó de estar vigente.
    assert _check([bo.ID_A, bo.ID_C, bo.ID_D], ALL, set()) == (True, None)
    # Desaparece otro tramo.
    assert _check(ALL, [bo.ID_A, bo.ID_C, bo.ID_D], set()) == (False, "fuera_de_lista_blanca")
    assert _check(ALL, [bo.ID_A, bo.ID_B, bo.ID_D], {bo.ID_B}, withdrawn_after=1) == (
        False,
        "fuera_de_lista_blanca",
    )
    # Reaparece (o sigue) un tramo con rechazo vigente.
    assert _check([bo.ID_A, bo.ID_C, bo.ID_D], ALL, {bo.ID_B}) == (False, "fuera_de_lista_blanca")
    # Cambia una feature que sigue.
    changed = _collection([bo.ID_A, bo.ID_C, bo.ID_D])
    changed["features"][0]["properties"]["confianza"] = "otra"
    assert _check(ALL, [], {bo.ID_B}, withdrawn_after=1, after_doc=changed)[1] in (
        "fuera_de_lista_blanca",
        "huella_distinta",
    )
    title = _collection([bo.ID_A, bo.ID_C, bo.ID_D])
    title["features"][0]["properties"]["imagenes_comparacion"]["ventana"] = None
    assert _check(ALL, [], {bo.ID_B}, withdrawn_after=1, after_doc=title) == (
        False,
        "fuera_de_lista_blanca",
    )
    # Cambia el orden relativo de las que siguen.
    assert _check(ALL, [bo.ID_C, bo.ID_A, bo.ID_D], {bo.ID_B}) == (False, "fuera_de_lista_blanca")
    # Una feature publicada que no está en la revisable con la misma huella.
    other = _collection(ALL)
    other["features"][0]["geometry"]["coordinates"][0][0] += 0.001
    assert _check(ALL, [bo.ID_A, bo.ID_C, bo.ID_D], {bo.ID_B}, revisable=other) == (
        False,
        "huella_distinta",
    )
    # No cuadra publicadas + retirados_por_revision = revisables, antes o después.
    assert _check(ALL, [bo.ID_A, bo.ID_C, bo.ID_D], {bo.ID_B}, withdrawn_after=0) == (
        False,
        "huella_distinta",
    )
    assert _check(ALL, [bo.ID_A, bo.ID_C, bo.ID_D], {bo.ID_B}, withdrawn_before=1) == (
        False,
        "huella_distinta",
    )


def test_ca7_guarda_admite_el_cambio_de_bbox_solo_si_cambia_el_conjunto() -> None:
    """CA7 (índice). Si cambia el conjunto de features, se acepta que cambie el `bbox`."""
    items = reviewable_indicios(parse_published_indicio_document(_collection(ALL), INE))
    revisable = tuple((i.tramo_id, indicio_fingerprint(i)) for i in items)

    def index(bbox: list[int]) -> bytes:
        layers = {"discrepancias": DISC}
        return _raw({"municipios": [{"ine": INE, "nombre": "S", "bbox": bbox, "capas": layers}]})

    bbox = PublishedChange("indice.json", index([0, 0, 1, 1]), index([0, 0, 2, 2]))
    retire = PublishedChange(DISC, _raw(_collection(ALL)), _raw(_collection(ALL[:1] + ALL[2:])))
    check = IndicioWithdrawalCheck(revisable, frozenset({bo.ID_B}), 0, 1)
    assert check_republication(INE, [retire, bbox], False, check).allowed
    same = IndicioWithdrawalCheck(revisable, frozenset(), 0, 0)
    mark = PublishedChange(
        DISC, _raw(_collection(ALL)), _raw(_collection(ALL, reviewed=(bo.ID_A,)))
    )
    verdict = check_republication(INE, [mark, bbox], False, same)
    assert (verdict.allowed, verdict.reason) == (False, "fuera_de_lista_blanca")


# --- CA8 ---------------------------------------------------------------------------------


def _site_files(features: list[str], withdrawn: int) -> dict[str, bytes | None]:
    return {
        DISC: _raw(_collection(features)),
        SIDE: _raw(_sidecar(withdrawn)),
        "indice.json": _raw({"municipios": [{"ine": INE, "nombre": "S", "capas": {}}]}),
        INDEX_PROVENANCE_PATH: _raw({"fecha_descarga": "2026-12-01"}),
    }


class _Inputs:
    def __init__(self, manifest: PublicationInputManifest) -> None:
        self._manifest = manifest

    def manifest(self, municipality_code: str) -> PublicationInputManifest | None:
        return self._manifest

    def missing_members(self, municipality_code: str) -> tuple[str, ...]:
        return ()


class _Tree:
    def __init__(self, files: dict[str, bytes | None]) -> None:
        self.files = dict(files)

    def read(self, relative_path: str) -> bytes | None:
        return self.files.get(relative_path)

    def write(self, changes: Any) -> None:
        for change in changes:
            self.files[change.relative_path] = change.after


class _Rehearsal:
    def __init__(self, files: dict[str, bytes | None], revisable: bytes | None) -> None:
        self._files, self._revisable = files, revisable

    def rehearse(self, municipality_code: str, current: Any) -> RehearsalOutcome:
        return RehearsalOutcome(
            self._files,
            counts=count_published(municipality_code, self._files),
            revisable=self._revisable,
        )


def _manifest(files: dict[str, bytes | None], method: str) -> PublicationInputManifest:
    members = tuple((m, "a" * 64, 1) for m in sorted(required_input_members(INE)))
    return PublicationInputManifest(
        INE, "b" * 40, date(2026, 12, 1), members, published_fingerprint(INE, files, method)
    )


def test_ca8_entradas_1_y_2_casan_y_la_2_sigue_casando_tras_retirar() -> None:
    """CA8. Dada una entrada subida antes de esta historia (huella `@1`), cuando `republicar-decisiones` la compara con `site/datos`, entonces la acepta si casa `huella_publicado@1` o `@2`. `subir-entrada-publicacion` escribe ya `@2`, que no cuenta las features de `discrepancias/<ine>.geojson`. Tras la primera republicación con tramos retirados, una entrada `@2` sigue casando."""
    assert PUBLISHED_FINGERPRINT_METHOD == "huella_publicado@2"
    current = _site_files(ALL, 0)
    after = _site_files([bo.ID_A, bo.ID_C, bo.ID_D], 1)
    revisable = _raw(_collection(ALL))
    reviews = _Reviews(
        IndicioReviewSet(
            tuple(
                _reject(item, indicio_fingerprint(item))
                for item in reviewable_indicios(
                    parse_published_indicio_document(json.loads(revisable), INE)
                )
                if item.tramo_id == bo.ID_B
            )
        )
    )
    for method in (LEGACY_PUBLISHED_FINGERPRINT_METHOD, PUBLISHED_FINGERPRINT_METHOD):
        tree = _Tree(current)
        use_case = RepublishDecisionsUseCase(
            _Inputs(_manifest(current, method)), tree, _Rehearsal(after, revisable), reviews
        )
        (item,) = use_case.execute([INE]).municipalities
        assert (item.status, item.reason, item.counts.withdrawn) == ("republicado", None, 1), method
    # `subir-entrada-publicacion` usa el método por defecto, `@2`: no cuenta las features, así
    # que tras la retirada lo publicado sigue casando con la entrada subida antes.
    assert published_fingerprint(INE, current) == published_fingerprint(
        INE, {**after, SIDE: current[SIDE]}
    )
    assert published_fingerprint(INE, current, LEGACY_PUBLISHED_FINGERPRINT_METHOD) != (
        published_fingerprint(
            INE, {**after, SIDE: current[SIDE]}, LEGACY_PUBLISHED_FINGERPRINT_METHOD
        )
    )
    # Sin la revisable del ensayo no se republica.
    use_case = RepublishDecisionsUseCase(
        _Inputs(_manifest(current, PUBLISHED_FINGERPRINT_METHOD)),
        _Tree(current),
        _Rehearsal(after, None),
        reviews,
    )
    assert use_case.execute([INE]).municipalities[0].reason == "publicacion_fallida"
    assert set(published_paths(INE)) >= {DISC, SIDE}


# --- CA9 ---------------------------------------------------------------------------------


def test_ca9_visor_sin_sin_confirmar_y_forma_antigua_sin_marca(tmp_path: Path) -> None:
    """CA9. Visor: no hay leyenda, estilo, filtro ni marca «sin confirmar», y desaparecen `REVISION_INDICIOS_VALIDACION` y su test. Un fichero antiguo con `revision.estado = sin_confirmar` se pinta como un tramo sin marca (forma desconocida, ADR 0129 §9), y los tests del visor lo fijan con `tests/fixtures/site/indicios_revision_28043.geojson`. Los tokens `indicioSinConfirmar` de las tres copias de `estilos-capas.js` no se tocan."""
    assert_node_tests_pass("H871 CA9:", tmp_path)
    fixture = json.loads(
        (ROOT / "tests" / "fixtures" / "site" / "indicios_revision_28043.geojson").read_text(
            encoding="utf-8"
        )
    )
    assert any(
        f["properties"].get("revision", {}).get("estado") == "sin_confirmar"
        for f in fixture["features"]
    )
    # Los tokens siguen en las copias que los tenían (la del sistema de diseño nunca los tuvo).
    for copy_path in (
        ROOT / "site" / "estilos-capas.js",
        ROOT / "infra" / "revision-worker" / "public" / "js" / "estilos-capas.js",
    ):
        assert "indicioSinConfirmar" in copy_path.read_text(encoding="utf-8"), copy_path
    assert (ROOT / "docs" / "design-system" / "site" / "js" / "estilos-capas.js").is_file()
    tests = (ROOT / "tests" / "site" / "visor.test.mjs").read_text(encoding="utf-8")
    assert "REVISION_INDICIOS_VALIDACION debe ser" not in tests


# --- CA10 --------------------------------------------------------------------------------


def test_ca10_recuento_por_municipio_y_sin_revisiones_ni_un_byte(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA10. Por municipio, el `.procedencia.json` y la línea de `publicar-discrepancias` dicen cuántos tramos se retiran. *(Ajustado en diseño.)* Un municipio sin revisiones ni comprobaciones no cambia ni un byte. Uno con revisiones y sin rechazos vigentes solo cambia en el bloque `revision_indicios`."""
    # Sin revisiones ni comprobaciones: ni un byte (otra publicación igual a la base).
    again = _publish(tmp_path / "otra")
    assert (again.text, again.sidecar_text) == (base["out"].text, base["out"].sidecar_text)
    assert "revision_indicios" not in again.sidecar
    # Con revisiones y sin rechazos vigentes: la procedencia solo gana `revision_indicios`.
    a, b, *_ = base["items"]
    stale = _publish(
        tmp_path / "caducada", reviews=_Reviews(IndicioReviewSet((_reject(b, "7" * 64),)))
    )
    sidecar = dict(stale.sidecar)
    block = sidecar.pop("revision_indicios")
    assert sidecar == base["out"].sidecar
    assert block["recuento"]["retirados_por_revision"] == 0
    assert stale.text == base["out"].text
    # Con un rechazo vigente, la procedencia y la línea de la CLI dicen cuántos se retiran.
    out = _publish(
        tmp_path / "retira",
        reviews=_Reviews(IndicioReviewSet((_reject(b, indicio_fingerprint(b)),))),
        checks=_Checks(FieldCheckSet((_checked(a),))),
    )
    assert out.sidecar["revision_indicios"]["recuento"]["retirados_por_revision"] == 1
    (notes,) = (n for code, n in out.result.review_counts if code == INE)
    assert main._review_summary(INE, notes)[0] == (
        f"{INE}: revisión: revisados=0 retirados_por_revision=1 marcas_campo=1"
    )


# --- CA11 --------------------------------------------------------------------------------

# Medido tras la regeneración `@4` del 2026-12-23 (PR #924). La cifra anterior (26, 13, 5 y 1)
# era de `@3`: esos indicios ya no tienen pareja en `@4` y no se publican.
STARTING_UNCONFIRMED = {"28013": 11, "28043": 9, "28052": 2, "28170": 1}


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca11_tras_la_republicacion_no_queda_ningun_sin_confirmar() -> None:
    """CA11. [integración] Con los datos reales del piloto, tras fusionar la hija A y hacer sus tres pasos, la republicación (workflow `republicar-decisiones` o la PR de datos del fundador) deja en cero los `sin_confirmar` publicados. El `retirados_por_revision` de cada municipio coincide con su `sin_confirmar` anterior (medida tras la regeneración `@4` del 2026-12-23: 11, 9, 2 y 1; la de `@3` era 26, 13, 5 y 1). Después, `exportar-decisiones` y `desplegar-backoffice` del privado siguen en verde."""
    datos = ROOT / "site" / "datos" / "discrepancias"
    for layer in sorted(datos.glob("*.geojson")):
        document = json.loads(layer.read_text(encoding="utf-8"))
        for feature in document["features"]:
            assert feature["properties"].get("revision", {}).get("estado") != "sin_confirmar"
    for code, expected in STARTING_UNCONFIRMED.items():
        sidecar = json.loads((datos / f"{code}.geojson.procedencia.json").read_text("utf-8"))
        block = sidecar["revision_indicios"]
        assert block["metodo"] == "marca_revision_indicio@2", code
        assert block["recuento"]["retirados_por_revision"] == expected, code
