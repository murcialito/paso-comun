"""Historia #1047: motivo de rechazo de lista cerrada en el backoffice (parte de #1040).

Sin red y sin tocar `curated/` real: el importador escribe en `tmp_path`. Los casos de Node
(`infra/revision-worker/test/motivo-rechazo.test.mjs`) se lanzan por nombre con `node --test`.
El cuerpo de la issue no tiene criterios numerados: los CA son los del diseño del refinador y las
respuestas del fundador (2026-12-25), en este orden: lista (CA1), clave opcional en la decisión, el
Worker y la exportación (CA2-CA3), obligatorio con interruptor (CA4), ficha (CA5), textos e
interruptor (CA6), importador y `curated/` (CA7), rechazos de antes y decisiones de grupo y
traslados (CA8) y documentación (CA9).
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import hashlib
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.backoffice_export.indicio_json_file import IndicioExportFiles
from parcel_intel.domain import indicio_rejection_reason_texts as texts
from parcel_intel.domain.indicio_review import (
    INDICIO_REJECTION_REASONS,
    IndicioReview,
    InvalidIndicioReviewError,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.errors import IndicioExportFileError
from tests.acceptance.test_historia_760 import _export, _import, _json, _roster, _sin_guarda  # noqa: F401
from tests.fixtures.indicios_revision import ID_A, fingerprint_of
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
INE = "28043"
LISTA = (
    "cruce_de_cauce",
    "via_o_carretera",
    "camino_desplazado",
    "tramos_solapados",
    "trozo_corto_o_artefacto",
    "zona_edificada_o_urbana",
    "trazado_no_coincide",
    "otro",
)


def _rechazo(motivo: str | None, decidido_en: str = "2027-01-15T08:00:02Z") -> dict[str, Any]:
    decision: dict[str, Any] = {
        "tramo_id": ID_A,
        "tramo_sha256": fingerprint_of(ID_A),
        "decision": "rechazado",
        "revisora": "revisora-a",
        "decidido_en": decidido_en,
        "decision_id": hashlib.sha256(decidido_en.encode()).hexdigest()[:16],
        "modalidad": "simple",
    }
    if motivo is not None:
        decision["motivo"] = motivo
    return decision


def _lee(tmp_path: Path, decision: dict[str, Any]) -> IndicioExportFileError | None:
    path = tmp_path / "export.json"
    path.write_text(json.dumps(_export([decision])), encoding="utf-8")
    try:
        IndicioExportFiles().read(str(path))
    except IndicioExportFileError as error:
        return error
    return None


def test_ca1_lista_cerrada_de_ocho_motivos_en_python_worker_y_front() -> None:
    """La lista cerrada de motivos de rechazo de un indicio tiene 8 motivos, en este orden: cruce de río o arroyo; va por carretera o vial; camino desplazado; tramos solapados o duplicados; trozo corto o artefacto del método; zona edificada o urbana; el trazado real no coincide con la vía y no sé por qué (para revisar a mano); y otro. Es la misma en el dominio, el Worker y el front. Solo la tienen los indicios."""
    assert INDICIO_REJECTION_REASONS == LISTA
    worker = node_eval_json(
        "import { MOTIVOS_RECHAZO_INDICIOS, CANDIDATOS, FRANJAS, INDICIOS } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify({ l: MOTIVOS_RECHAZO_INDICIOS, c: CANDIDATOS.motivosRechazo ?? null, f: FRANJAS.motivosRechazo ?? null, i: INDICIOS.motivosRechazo }));"
    )
    front = node_eval_json(
        "import { MOTIVOS_RECHAZO_INDICIOS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(MOTIVOS_RECHAZO_INDICIOS));"
    )
    assert worker == {"l": list(LISTA), "c": None, "f": None, "i": list(LISTA)}
    assert front == list(LISTA)
    assert len(written_case_names(1, 1047)) >= 1
    assert_node_tests_pass(r"^H1047 CA1:", 1)


def test_ca2_el_worker_guarda_el_motivo_con_la_decision_y_lo_exporta() -> None:
    """Un rechazo de indicio puede llevar una clave opcional `motivo` con un texto de la lista. El Worker lo guarda en la decisión (`decision_indicio@1`, sin versión nueva) y en los metadatos de R2, lo devuelve en `mis-decisiones` y `mi-nota` y lo exporta en `exportacion_indicios@1` sin versión nueva. Una decisión sin motivo no lleva la clave."""
    assert len(written_case_names(2, 1047)) >= 2
    assert_node_tests_pass(r"^H1047 CA2:", 2)


def test_ca3_solo_la_lista_solo_con_rechazado_y_solo_en_indicios() -> None:
    """El Worker rechaza con 400 un `motivo` que no está en la lista (texto libre, vacío, otra capitalización, lista o nulo), uno con «aprobado» y cualquiera en candidatos y franjas. No guarda nada. Las decisiones antiguas sin motivo se siguen leyendo; un metadato `motivo` roto descarta la entrada."""
    assert len(written_case_names(3, 1047)) >= 2
    assert_node_tests_pass(r"^H1047 CA3:", 2)


def test_ca4_motivo_obligatorio_al_rechazar_con_el_interruptor() -> None:
    """Con el interruptor encendido, rechazar un indicio sin motivo da 422 `motivo_obligatorio` y no guarda; aprobar no lo exige y candidatos y franjas tampoco. Con el interruptor apagado (como se despliega hasta la marca del fundador) no se exige y todo responde como antes."""
    assert len(written_case_names(4, 1047)) >= 2
    assert_node_tests_pass(r"^H1047 CA4:", 2)


def test_ca5_la_ficha_pinta_la_lista_solo_con_el_interruptor() -> None:
    """La ficha del indicio pinta, con el interruptor encendido, un grupo de ocho opciones con sus textos y exige elegir una para rechazar (texto fijo, sin enviar); al rechazar envía el motivo una vez y limpia la elección; al aprobar nunca lo envía. Con el interruptor apagado la ficha no pinta el grupo ni envía nada."""
    assert len(written_case_names(5, 1047)) >= 4
    assert_node_tests_pass(r"^H1047 CA5:", 4)


def test_ca6_textos_copia_exacta_marca_a_la_par_de_los_interruptores_y_apagados() -> None:
    """Los textos viven en `INDICIO_REJECTION_REASON_TEXTS` y `TEXTOS_MOTIVO_RECHAZO` de `config.js` es su copia exacta. Los interruptores del front (`CONFIG.motivoRechazo.activo`) y del Worker (`EXIGIR_MOTIVO_RECHAZO_INDICIOS`) van a la par de la marca del fundador (`INDICIO_REJECTION_REASON_TEXT_VALIDATION`): sin marca, apagados; con marca, solo si su huella es la de los textos de hoy. Sin la marca del fundador siguen apagados."""
    copy = node_eval_json(
        "import { TEXTOS_MOTIVO_RECHAZO } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_MOTIVO_RECHAZO));"
    )
    assert copy == texts.INDICIO_REJECTION_REASON_TEXTS
    switches = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "import { EXIGIR_MOTIVO_RECHAZO_INDICIOS } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify([CONFIG.motivoRechazo.activo, EXIGIR_MOTIVO_RECHAZO_INDICIOS]));"
    )
    mark = texts.INDICIO_REJECTION_REASON_TEXT_VALIDATION
    assert switches == [mark is not None, mark is not None]
    assert_node_tests_pass(r"^H1047 CA6:", 1)
    if mark is None:
        with pytest.raises(texts.IndicioRejectionReasonTextsError):
            texts.check_indicio_rejection_reason_texts()
    else:
        assert mark.text_hash == texts.compute_indicio_rejection_reason_text_hash()
        texts.check_indicio_rejection_reason_texts()
    with pytest.raises(texts.IndicioRejectionReasonTextsError):
        texts.check_indicio_rejection_reason_texts(
            TextValidation(date(2026, 12, 25), "x", "0" * 64)
        )
    assert texts.indicio_rejection_reason_text_problems() == ()
    assert [
        k.removeprefix("motivo.")
        for k in texts.INDICIO_REJECTION_REASON_TEXTS
        if k.startswith("motivo.")
    ] == list(LISTA)


def test_ca7_el_lector_acepta_solo_la_lista_y_solo_con_rechazado(tmp_path: Path) -> None:
    """El lector de `exportacion_indicios@1` acepta la clave `motivo` solo con «rechazado» y solo con un valor de la lista; cualquier otra cosa rechaza el fichero entero con un motivo fijo que no repite el valor. Sin la clave, el fichero se lee como siempre."""
    assert _lee(tmp_path, _rechazo(None)) is None
    for motivo in LISTA:
        assert _lee(tmp_path, _rechazo(motivo)) is None, motivo
    secreto = "Cruza la finca de CENTINELA1047"
    for malo in (secreto, "", "OTRO", "otro "):
        error = _lee(tmp_path, _rechazo(malo))
        assert error is not None and "motivo" in str(error)
        assert "CENTINELA1047" not in str(error)
    aprobado = {**_rechazo("otro"), "decision": "aprobado"}
    error = _lee(tmp_path, aprobado)
    assert error is not None and "motivo solo con una revisión rechazado" in str(error)
    for no_texto in (["otro"], 3, None):
        assert _lee(tmp_path, {**_rechazo("otro"), "motivo": no_texto}) is not None


def test_ca7_importar_lleva_el_motivo_a_curated_y_cuenta_por_motivo(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    _sin_guarda: None,  # noqa: F811
) -> None:
    """El importador (`importar-decisiones-indicios`) escribe el motivo en `curated/indicios/<ine>/revisiones/<alias>.json` como `motivo` junto al texto fijo `review_note`, sin texto libre. Un fichero de `curated/` sin la clave se lee igual. Volver a importar lo mismo da `sin_cambios`; añadir el motivo a un rechazo ya importado cuenta como cambio. El resumen cuenta los rechazos por motivo solo si hay alguno."""
    _roster(tmp_path)
    fichero = tmp_path / "curated" / INE / "revisiones" / "revisora-a.json"
    out = _import(tmp_path, _export([_rechazo(None)]), capsys)
    (entrada,) = _json(fichero)["revisiones"]
    assert "motivo" not in entrada and "motivo de rechazo" not in out
    despues = "2027-01-16T09:30:00Z"
    out = _import(tmp_path, _export([_rechazo("camino_desplazado", despues)]), capsys)
    assert "actualizadas=1" in out and "1 con motivo de rechazo camino_desplazado" in out
    (entrada,) = _json(fichero)["revisiones"]
    assert entrada["motivo"] == "camino_desplazado"
    assert entrada["review"] == "rechazado" and entrada["review_note"].startswith(
        "Motivo en el registro privado"
    )
    out = _import(tmp_path, _export([_rechazo("camino_desplazado", despues)]), capsys)
    assert "nuevas=0 actualizadas=0 sin_cambios=1" in out
    # El fichero de curated lo lee el lector normal (el de `publicar-*` y los listados).
    from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles

    reviews = CuratedIndicioReviewFiles(tmp_path / "curated", tmp_path / "revisoras.json").reviews(
        INE
    )
    assert [r.rejection_reason for r in reviews.reviews] == ["camino_desplazado"]


def test_ca8_los_rechazos_de_antes_quedan_sin_motivo_y_el_traslado_lo_lleva() -> None:
    """Los rechazos ya hechos no se reescriben: `IndicioReview` sin motivo es válido. Un motivo solo es válido con un rechazo y de la lista. El traslado de una revisión (ADR 0148) copia la revisión entera, motivo incluido, sin cambiar el traslado; la decisión de grupo (#1018) escribe dos decisiones normales con el mismo motivo, igual que la nota."""
    from datetime import UTC, datetime

    from parcel_intel.domain.indicio_review import IndicioReviewSet, transferred_indicio_reviews
    from parcel_intel.domain.review_transfer import ReviewTransfer

    at = datetime(2026, 12, 3, 10, tzinfo=UTC)
    nota = "Motivo en el registro privado del backoffice."
    origin_id, origin_indicio, target_indicio = (
        "a000000000000001",
        "c000000000000001",
        "aa00bb11cc22dd33",
    )
    antes = IndicioReview(origin_id, origin_indicio, "rejected", "revisora-a", at, None, nota)
    assert antes.rejection_reason is None
    con = replace(antes, rejection_reason="otro")
    assert con.rejection_reason == "otro"
    with pytest.raises(InvalidIndicioReviewError):
        replace(antes, rejection_reason="texto libre")  # type: ignore[arg-type]
    with pytest.raises(InvalidIndicioReviewError):
        IndicioReview(
            ID_A,
            target_indicio,
            "approved",
            "revisora-a",
            at,
            "a" * 64,
            None,
            rejection_reason="otro",
        )
    transfer = ReviewTransfer(
        "indicios", origin_id, origin_indicio, "1" * 64, ID_A, target_indicio, "2" * 64, 1.0
    )
    for review, expected in ((con, "otro"), (antes, None)):
        arrived = transferred_indicio_reviews(IndicioReviewSet((review,), transfers=(transfer,)))
        ((copy, root),) = arrived[ID_A]
        assert copy.tramo_id == ID_A and copy.rejection_reason == expected
        assert root.tramo_id == origin_id


def test_ca9_documentacion_adr_y_leccion() -> None:
    """La documentación dice qué hace cada pieza con el motivo: el ADR 0156 (patrón), el 0127 (la clave opcional en la exportación) y los comandos."""
    commands = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "motivo de rechazo" in commands
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    assert "motivo" in runbook and "#1047" in runbook
    lessons = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "#1047" in lessons
    assert WORKER.is_dir()
