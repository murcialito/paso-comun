import copy
import json
from datetime import datetime

import pytest

from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.rule_candidate_report import (
    BARRIER_FAILED,
    REPORT_FORMAT,
    EntryReport,
    render_report,
    reviews_fingerprint,
    rule_candidate_report_document,
    validate_report_document,
)
from parcel_intel.domain.rule_mining import (
    ACTIVE_RULES,
    TARGET_REJECTED,
    MiningThresholds,
    ReviewAccounting,
    RuleMiningError,
    evaluate_active_rule,
    mine_target,
    target_names,
)
from tests.fixtures.indicios_revision import ID_A, INDICIO_AB
from tests.rule_mining_support import records

HASH = "a" * 64


def _document() -> dict[str, object]:
    rows = records(
        [("rejected", {"confianza": "baja"}, ())] * 6
        + [("approved", {"confianza": "alta"}, ("desplazado_transitable",))] * 6
        + [("proposed", {"confianza": "baja"}, ())] * 2
    )
    limits = MiningThresholds()
    results = [mine_target(name, rows, limits) for name in target_names()]
    entry = EntryReport(
        "actual",
        ("28043",),
        {"28043": HASH},
        HASH,
        ReviewAccounting(read=3, united=3),
        rows,
    )
    evaluations = [evaluate_active_rule(rule, "actual", rows, results[0]) for rule in ACTIVE_RULES]
    return rule_candidate_report_document([entry], results, evaluations, limits)


def test_el_informe_pasa_su_propia_barrera_y_lleva_su_formato() -> None:
    document = _document()
    validate_report_document(document)
    assert document["formato"] == REPORT_FORMAT
    assert "no activas" in str(document["aviso"])


def test_cada_candidata_lleva_impacto_por_entrada_y_estado_no_activa() -> None:
    document = _document()
    objective = document["objetivos"][0]  # type: ignore[index]
    (candidate,) = objective["candidatas"]
    assert candidate["estado"] == "candidata_no_activa"
    assert candidate["impacto"]["actual"] == {
        "cambiarian_de_estado": 2,
        "rechazos_que_coinciden": 6,
        "aprobados_que_se_perderian": 0,
        "pendientes_afectados": 2,
    }
    assert objective["objetivo"] == TARGET_REJECTED and objective["motivo_vacio"] is None


def test_un_objetivo_sin_casos_suficientes_sale_vacio_con_motivo() -> None:
    document = _document()
    empty = document["objetivos"][1]  # type: ignore[index]
    assert empty["candidatas"] == [] and empty["motivo_vacio"] == "pocos_casos"


def test_sin_fecha_y_misma_entrada_mismos_bytes() -> None:
    first, second = render_report(_document()), render_report(_document())
    assert first == second and first.endswith("}\n")
    assert json.loads(first) == json.loads(second)
    assert not any(key in first for key in ("fecha", "generado"))


def test_las_reglas_activas_nunca_se_omiten() -> None:
    document = _document()
    (rule,) = list(document["reglas_activas"])  # type: ignore[call-overload]
    assert rule["metodo"] == "cruce_cauce@1"
    assert rule["resultados"]["actual"]["resultado"] == "no_medible"
    assert rule["resultados"]["actual"]["motivo"] == "sin_senal"


# --- Barrera: un documento envenenado no pasa -----------------------------------------------


def _poisoned(path: list[str | int], value: object) -> dict[str, object]:
    document = copy.deepcopy(_document())
    target: object = document
    for step in path[:-1]:
        target = target[step]  # type: ignore[index]
    target[path[-1]] = value  # type: ignore[index]
    return document


POISON = [
    "a1b2c3d4e5f60718",  # id de tramo o de indicio
    "a1b2c3d4e5f60718-2",
    "ti-0001",  # id de trozo
    "x 40.4167 -3.7033 y",  # coordenadas
    "40,4167; -3,7033",
    "28043A00100012",  # referencia catastral rústica
    "1234567VK1234N0001AB",  # referencia catastral urbana
    "data/derived/x.json",  # ruta
    "c:\\datos\\x",
    HASH,  # un sha256 fuera de una huella
]


@pytest.mark.parametrize("value", POISON)
@pytest.mark.parametrize(
    "path",
    [
        ["aviso"],
        ["objetivos", 0, "candidatas", 0, "descripcion"],
        ["objetivos", 0, "candidatas", 0, "condicion", 0, "valor"],
        ["senales_no_usadas", 0, "motivo"],
        ["procedencia", "licencia"],
    ],
)
def test_la_barrera_rechaza_ids_coordenadas_referencias_rutas_y_hashes(
    path: list[str | int], value: str
) -> None:
    with pytest.raises(RuleMiningError) as error:
        validate_report_document(_poisoned(path, value))
    assert str(error.value) == BARRIER_FAILED
    assert value not in str(error.value)


def test_una_clave_fuera_de_la_lista_blanca_no_pasa() -> None:
    document = _document()
    document["tramos"] = ["a1b2c3d4e5f60718"]
    with pytest.raises(RuleMiningError):
        validate_report_document(document)
    document = _poisoned(["objetivos", 0, "candidatas", 0, "tramo_id"], "x")
    with pytest.raises(RuleMiningError):
        validate_report_document(document)


def test_una_clave_dinamica_con_forma_de_id_no_pasa() -> None:
    document = _poisoned(["recuento_decisiones", "a1b2c3d4e5f60718"], {"leidas": 1})
    with pytest.raises(RuleMiningError):
        validate_report_document(document)
    document = _poisoned(["procedencia", "entradas", 0, "huella_publicacion", HASH[:5]], HASH)
    with pytest.raises(RuleMiningError):
        validate_report_document(document)


def test_un_documento_que_no_pasa_no_se_renderiza() -> None:
    with pytest.raises(RuleMiningError):
        render_report(_poisoned(["aviso"], "ti-77"))


def test_un_hash_solo_vale_en_las_huellas_de_la_procedencia() -> None:
    document = _poisoned(["procedencia", "entradas", 0, "huella_revisiones"], "b" * 64)
    validate_report_document(document)
    with pytest.raises(RuleMiningError):
        validate_report_document(
            _poisoned(["procedencia", "entradas", 0, "huella_revisiones"], "no-es-un-hash")
        )


# --- Huella de las revisiones ----------------------------------------------------------------


def _review(note: str | None) -> IndicioReview:
    return IndicioReview(
        tramo_id=ID_A,
        indicio=INDICIO_AB,
        status="rejected",
        reviewed_by="ana",
        reviewed_at=datetime.fromisoformat("2026-12-03T10:00:00+01:00"),
        review_note=note,
    )


def test_la_huella_de_revisiones_no_depende_de_la_nota() -> None:
    one = reviews_fingerprint([IndicioReviewSet((_review("Una nota."),))])
    other = reviews_fingerprint([IndicioReviewSet((_review("Otra nota distinta."),))])
    assert one == other and len(one) == 64
    assert reviews_fingerprint([IndicioReviewSet()]) != one
