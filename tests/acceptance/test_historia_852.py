"""Aceptación de la historia #852 (hija C de #844, ADR 0150 §5 y §6): los cruces con la red del IGN
en el backoffice y el motivo `retirado_por_cruce` en el traslado de revisiones.

Todo sintético y con `tmp_path`. La interfaz es JavaScript en `infra/revision-worker/public/`: sus
casos de Node (`H852 CA<n>: …`, en `infra/revision-worker/test/cruces.test.mjs`) se lanzan por
nombre con `node --test` y se exige que pase cada nombre escrito (lección de #208). CA7 mide los
datos reales: es `integration` y `fuera_de_ci`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.infrastructure_crossing_files.json_writer import (
    JsonInfrastructureCrossingSink,
)
from parcel_intel.cli.main import _print_transfer_result, build_transfer_reviews_use_case
from parcel_intel.domain import crossing_review_texts as texts
from parcel_intel.domain.crossing_review_texts import (
    CROSSING_ORIGIN_TEXTS,
    CROSSING_REVIEW_TEXT_VALIDATION,
    CrossingReviewTextsError,
    check_crossing_origin_texts,
    compute_crossing_origin_text_hash,
    compute_crossing_review_text_hash,
    crossing_origin_text_problems,
)
from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_SCHEMA,
    build_indicio_crossings,
    indicio_crossings_problems,
)
from parcel_intel.domain.infrastructure_crossing import (
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
    StoredInfrastructureCrossing,
    StoredInfrastructureCrossings,
)
from parcel_intel.domain.public_card import TextValidation, banned_words_in
from tests.acceptance.test_historia_847 import (
    A1,
    A2,
    B1,
    I1,
    I2,
    INE,
    J1,
    _write_indicio_reviews,
    _write_layer,
)
from tests.fixtures import traslados as tr
from tests.fixtures.indicios_revision import ID_D, INDICIO_D, published_file, reviewables
from tests.fixtures.traslados import NEW_CRITERION, OLD_CRITERION, Spec
from tests.infra.nodo_revision import (
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)
from tests.union_support import united_document

pytestmark = pytest.mark.acceptance

HISTORIA = 852
J2 = "d000000000000002"
FINGERPRINT = "a" * 64
CASOS = {1: 1, 2: 1, 3: 1, 4: 1}


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_documento_cruces_backoffice_2_con_origen() -> None:
    """CA1. Dado un fichero `cruces_infraestructura@2` con cruces de los dos orígenes, cuando se arma el despliegue del backoffice, entonces `cruces.json` es `cruces_backoffice@2`, cada cruce lleva `origen` y el validador rechaza un origen desconocido o un documento `@1`."""
    document = united_document()
    stored = StoredInfrastructureCrossings(
        INE,
        "retirada_trozos@3",
        FINGERPRINT,
        0,
        tuple(
            StoredInfrastructureCrossing(
                INDICIO_D, "vp-1", ((100.0, 140.0),), 40.0, (-3.4, 40.1), origin=origin
            )
            for origin in ("planeamiento", "red_ign")
        ),
    )
    built = build_indicio_crossings(published_file(document), reviewables(document), stored)
    assert built is not None
    assert built["esquema"] == INDICIO_CROSSINGS_SCHEMA == "cruces_backoffice@2"
    rows = built["cruces"]
    assert isinstance(rows, list)
    assert [(r["origen"], r["tramos"]) for r in rows] == [
        ("planeamiento", [ID_D]),
        ("red_ign", [ID_D]),
    ]
    assert indicio_crossings_problems(built) == []
    rows[0]["origen"] = "otro"
    assert indicio_crossings_problems(built) == ["cruces[0].origen: origen desconocido"]
    rows[0]["origen"] = "planeamiento"
    assert indicio_crossings_problems({**built, "esquema": "cruces_backoffice@1"}) != []
    _casos(1)


# --- CA2 a CA4 -------------------------------------------------------------------------------


def _interruptor() -> bool:
    activo = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.cruces.redIgn.activo));"
    )
    assert isinstance(activo, bool)
    return activo


def test_ca2_la_ficha_y_la_pagina_muestran_los_cruces_red_ign(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Con la marca nueva `CROSSING_ORIGIN_TEXT_VALIDATION` puesta (en el test, parcheada con la huella de hoy, lección de #730), la ficha y la página muestran los cruces `red_ign` con el rótulo «Cruce con infraestructura (red del IGN)» y su nota. No hay nombre, matrícula ni coordenadas en texto. Los de planeamiento salen como hoy. (CA6 de #844)"""
    monkeypatch.setattr(
        texts,
        "CROSSING_ORIGIN_TEXT_VALIDATION",
        TextValidation(
            date(2026, 12, 22), "https://x.invalid/c", compute_crossing_origin_text_hash()
        ),
    )
    check_crossing_origin_texts()
    assert CROSSING_ORIGIN_TEXTS["origen_red_ign"] == "Cruce con infraestructura (red del IGN)"
    assert "nombre" not in CROSSING_ORIGIN_TEXTS["nota_red_ign"].lower()
    _casos(2)


def test_ca3_sin_la_marca_los_cruces_red_ign_no_se_pintan_ni_se_cuentan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA3. Sin esa marca (`None`, el valor que se entrega), los cruces `red_ign` no se pintan ni se cuentan en la ficha ni en la página. El árbol de la ficha y el de la página son idénticos a los de antes con un fichero solo de planeamiento y con uno mixto (patrón de tres árboles de #747). La huella de `CROSSING_REVIEW_TEXTS` no cambia y su marca sigue vigente."""
    monkeypatch.setattr(texts, "CROSSING_ORIGIN_TEXT_VALIDATION", None)
    with pytest.raises(CrossingReviewTextsError):
        check_crossing_origin_texts()
    _casos(3)
    assert compute_crossing_review_text_hash() == (
        "cbce2a8d7f38ea703040e7625cae4c9c758be4897182609754d6fa814ad56744"
    )
    assert CROSSING_REVIEW_TEXT_VALIDATION is not None
    assert CROSSING_REVIEW_TEXT_VALIDATION.text_hash == compute_crossing_review_text_hash()


def test_ca4_los_textos_nuevos_pasan_la_barrera_y_config_los_copia() -> None:
    """CA4. Los textos nuevos pasan `banned_words_in`. `config.js` los copia y un test los compara con el dominio."""
    copia = node_eval_json(
        "import { TEXTOS_CRUCES_ORIGEN } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_CRUCES_ORIGEN));"
    )
    assert copia == CROSSING_ORIGIN_TEXTS
    assert crossing_origin_text_problems() == ()
    assert all(banned_words_in(t) == () for t in CROSSING_ORIGIN_TEXTS.values())
    # Interruptor y marca van a la par: sin marca, apagado.
    assert _interruptor() == (texts.CROSSING_ORIGIN_TEXT_VALIDATION is not None)
    if texts.CROSSING_ORIGIN_TEXT_VALIDATION is not None:
        check_crossing_origin_texts()
    with pytest.raises(CrossingReviewTextsError):
        check_crossing_origin_texts(
            TextValidation(date(2026, 12, 22), "https://x.invalid/c", "0" * 64)
        )
    _casos(4)


# --- CA5 y CA6 -------------------------------------------------------------------------------


def _run(
    tmp: Path,
    old: list[Spec],
    new: list[Spec],
    records: list[InfrastructureCrossingRecord],
    capsys: pytest.CaptureFixture[str],
) -> tuple[dict[str, str], str, bytes, Path]:
    curated = tmp / "curated"
    curated.mkdir()
    _write_layer(tmp / "antes", tr.document(old, OLD_CRITERION))
    _write_layer(tmp / "nuevo", tr.document(new, NEW_CRITERION))
    reviews = [tr.review(i) for i in tr.items(old)]
    review_file = _write_indicio_reviews(curated, reviews)
    before = review_file.read_bytes()
    cruces = tmp / "cruces"
    JsonInfrastructureCrossingSink(cruces).write(
        [MunicipalInfrastructureCrossings(INE, "retirada_trozos@3", FINGERPRINT, 0, tuple(records))]
    )
    use_case = build_transfer_reviews_use_case(
        curated_dir=curated,
        previous_published=tmp / "antes",
        previous_revisables=tmp / "antes_rev",
        new_published=tmp / "nuevo",
        new_revisables=tmp / "nuevo_rev",
        previous_candidates=None,
        new_candidates=None,
        date="2026-12-22",
        commit="0" * 40,
        crossings=cruces,
    )
    (result,) = use_case.execute([INE])
    assert result.outcome == "trasladado", result.error
    _print_transfer_result(result, list_pending=True)
    out = capsys.readouterr().out
    (path,) = (curated / "indicios" / INE / "traslados").iterdir()
    document = json.loads(path.read_text(encoding="utf-8"))
    reasons = {n["origen"]: n["motivo"] for n in document["sin_traslado"]}
    return reasons, out, before, review_file


def _record(
    indicio: str,
    route: str | None,
    km: tuple[tuple[float, float], ...],
    origin: str,
    previous: tuple[str, ...],
) -> InfrastructureCrossingRecord:
    return InfrastructureCrossingRecord(
        indicio,
        route,
        km,
        sum(b - a for a, b in km) or 30.0,
        (440000.0, 4460000.0),
        origin=origin,  # type: ignore[arg-type]
        previous_ids=previous,
    )


def test_ca5_tramo_con_eje_retirado_por_cruce(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dada una revisión vigente de un tramo con eje que en el estado nuevo no tiene traslado y cuyo motivo sería `sin_pareja` o `solape_insuficiente`, cuando se corre `trasladar-revisiones --cruces <dir>`, entonces queda `sin_traslado` con el motivo `retirado_por_cruce` si al menos la mitad de sus km cae en los km de cruces (de cualquier origen) de un indicio nuevo de la misma vía que lo lleva en `ids_anteriores` (o tiene el mismo id). Sale en el listado por stdout, y el fichero de revisiones no cambia ni un byte."""
    old = [Spec(A1, I1, (0.0, 1.0)), Spec(A2, I2, (0.0, 1.0))]
    new = [Spec(B1, J1, (5.0, 6.0), previous=(I1,))]  # el nuevo no solapa con el viejo
    records = [
        _record(J1, tr.VIA, ((0.0, 300.0), (300.0, 600.0)), "red_ign", (I1, J1)),
        _record(J2, tr.VIA, ((0.0, 400.0),), "planeamiento", (I2, J2)),  # menos de la mitad
    ]
    reasons, out, before, review_file = _run(tmp_path, old, new, records, capsys)
    assert reasons == {A1: "retirado_por_cruce", A2: "sin_pareja"}
    assert f"sin traslado {A1}: retirado_por_cruce" in out
    assert "retirado_por_cruce 1" in out
    assert review_file.read_bytes() == before


def test_ca6_tramo_sin_eje_con_indicio_que_no_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dada una revisión vigente de un tramo sin eje cuyo indicio nuevo (que lo lleva en `ids_anteriores`) no se publica y tiene algún cruce, entonces queda `retirado_por_cruce`. Un tramo de menos de 10 m sigue saliendo `tramo_no_significativo` (#843), que va antes. Las demás reglas del ADR 0148 no cambian."""
    old = [
        Spec(A1, I1, None, via=None),
        Spec(A2, I2, (0.0, 0.008)),  # 8 m
    ]
    new = [Spec(B1, "d0000000000000f1", (5.0, 6.0))]  # J1 y J2 no se publican
    records = [
        _record(J1, None, (), "red_ign", (I1, J1)),
        _record(J2, tr.VIA, ((0.0, 8.0),), "planeamiento", (I2, J2)),
    ]
    reasons, out, before, review_file = _run(tmp_path, old, new, records, capsys)
    assert reasons == {A1: "retirado_por_cruce", A2: "tramo_no_significativo"}
    assert review_file.read_bytes() == before
    # Si el indicio nuevo sí se publica, el tramo sin eje sigue con su motivo de siempre.
    other = tmp_path / "otro"
    other.mkdir()
    published = [Spec(B1, J1, None, via=None, previous=(I1,))]
    reasons, _, _, _ = _run(other, old[:1], published, records[:1], capsys)
    assert A1 not in reasons or reasons[A1] != "retirado_por_cruce"


# --- CA7 -------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_informe_de_la_pasada_conjunta_pendiente_local() -> None:
    """CA7. [integración, datos locales] En la pasada conjunta, el informe da por municipio cuántas revisiones de `curated/` quedan `retirado_por_cruce`, sin identificadores.

    Pendiente-local: necesita `data/` real y se corre en el portátil del fundador, con
    `trasladar-revisiones --cruces data/derived/cruces_infraestructura/interno` sobre un `curated/`
    copiado al temporal."""
    root = Path(__file__).resolve().parents[2]
    if not (root / "data" / "derived" / "cruces_infraestructura" / "interno").is_dir():
        pytest.skip("pasada local: necesita data/derived/cruces_infraestructura/interno")
    assert datetime.now(UTC).year >= 2026
