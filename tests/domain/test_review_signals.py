import copy
from typing import get_args

import pytest

from parcel_intel.domain.convergence import ConvergenceValue
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_package import ReviewableIndicio, reviewable_indicios
from parcel_intel.domain.legal_status import TRAIL_LEGAL_STATES
from parcel_intel.domain.public_card import ConfidenceLevel
from parcel_intel.domain.review_signals import (
    CONVERGENCE_SOURCES,
    SIGNAL_CATALOGUE,
    SIGNAL_NAMES,
    UNUSABLE_VALUES,
    describe_condition,
    feature_signals,
    signal_spec,
)
from parcel_intel.domain.trail import SourceKind
from tests.fixtures.backoffice_indicios import generar
from tests.fixtures.indicios_revision import ID_A, ID_B, ID_C, ID_D, published_file, reviewables
from tests.rule_mining_support import document, indicio_id
from tests.union_support import united_document


def _item(tweak: object = None, doc: dict[str, object] | None = None) -> ReviewableIndicio:
    built = doc if doc is not None else document(1, tweak)  # type: ignore[arg-type]
    return reviewable_indicios(published_file(built))[0]


def test_el_catalogo_sale_de_los_literales_del_dominio() -> None:
    assert signal_spec("confianza").values == get_args(ConfidenceLevel)
    assert signal_spec("tipo").values == tuple(k.lower() for k in get_args(DiscrepancyKind))
    legal = signal_spec("estado_juridico").values
    assert set(TRAIL_LEGAL_STATES) <= set(legal) and {"ninguno", "varios"} <= set(legal)
    assert set(CONVERGENCE_SOURCES) >= set(get_args(SourceKind))
    for source in CONVERGENCE_SOURCES:
        assert set(get_args(ConvergenceValue)) <= set(signal_spec(f"conv_{source}").values)
    assert len(set(SIGNAL_NAMES)) == len(SIGNAL_NAMES)


def test_cada_valor_tiene_etiqueta_sin_ruta_ni_id() -> None:
    for spec in SIGNAL_CATALOGUE:
        assert spec.label and "/" not in spec.label
        for value in spec.values:
            assert spec.label_of(value) and "/" not in spec.label_of(value)


def test_las_senales_de_un_tramo_son_las_del_catalogo_y_sus_valores() -> None:
    for item in reviewables():
        signals = feature_signals(item)
        assert tuple(signals) == SIGNAL_NAMES
        for spec in SIGNAL_CATALOGUE:
            assert signals[spec.name] in {*spec.values, "otro"}


def test_valor_fuera_de_lista_sale_otro() -> None:
    by_id = {i.tramo_id: i for i in reviewables()}
    assert feature_signals(by_id[ID_A])["tipo"] == "otro"  # `solape_parcial` no es de la lista


def test_estado_juridico_ninguno_uno_o_varios() -> None:
    by_id = {i.tramo_id: i for i in reviewables()}
    assert feature_signals(by_id[ID_A])["estado_juridico"] == "deslindada"
    assert feature_signals(by_id[ID_B])["estado_juridico"] == "ninguno"

    def two(_: int, properties: dict[str, object]) -> None:
        legal = copy.deepcopy(generar._legal())
        legal.append({**legal[0], "estado": "deslinde_en_tramitacion"})
        properties["estado_juridico"] = legal

    assert feature_signals(_item(two))["estado_juridico"] == "varios"

    def unknown(_: int, properties: dict[str, object]) -> None:
        properties["estado_juridico"] = [{**generar._legal()[0], "estado": "inventado"}]

    assert feature_signals(_item(unknown))["estado_juridico"] == "otro"


@pytest.mark.parametrize(
    ("meters", "expected"),
    [
        (0, "menos_50"),
        (49.99, "menos_50"),
        (50, "50_150"),
        (149, "50_150"),
        (150, "150_500"),
        (499, "150_500"),
        (500, "500_o_mas"),
        (5000, "500_o_mas"),
    ],
)
def test_longitud_en_intervalos_cerrados_por_la_izquierda(meters: float, expected: str) -> None:
    def set_length(_: int, properties: dict[str, object]) -> None:
        stretch = properties["tramo"]
        assert isinstance(stretch, dict)
        stretch["longitud_m"] = meters

    assert feature_signals(_item(set_length))["longitud"] == expected


def test_sin_longitud_es_sin_dato_y_no_forma_condiciones() -> None:
    def drop(_: int, properties: dict[str, object]) -> None:
        stretch = properties["tramo"]
        assert isinstance(stretch, dict)
        del stretch["longitud_m"]

    value = feature_signals(_item(drop))["longitud"]
    assert value == "sin_dato" and value in UNUSABLE_VALUES


def test_tramo_sin_eje_y_eje_secundario() -> None:
    by_id = {i.tramo_id: i for i in reviewables()}
    signals = feature_signals(by_id[ID_C])
    assert (signals["estado_tramo"], signals["eje"], signals["muy_corto"]) == (
        "sin_eje",
        "sin_dato",
        "sin_dato",
    )
    assert feature_signals(by_id[ID_B])["muy_corto"] == "si"
    assert feature_signals(by_id[ID_B])["eje"] == "principal"

    def secondary(_: int, properties: dict[str, object]) -> None:
        stretch = properties["tramo"]
        assert isinstance(stretch, dict)
        stretch["eje"] = {"n": 2, "tipo": "ramal", "sale_de": 1, "km_empalme_m": 10.0}

    assert feature_signals(_item(secondary))["eje"] == "secundario"


def test_convergencia_por_fuente_e_imagenes_resumidas() -> None:
    def rows(_: int, properties: dict[str, object]) -> None:
        convergence = properties["convergencia"]
        assert isinstance(convergence, dict)
        base = convergence["filas"][0]
        convergence["filas"] = [
            {**base, "fuente": "catastro_vt", "tipo_evidencia": "trazado", "valor": "aparece"},
            {**base, "fuente": "ortofoto:2023", "tipo_evidencia": "imagen",
             "valor": "imagen_disponible"},
            {**base, "fuente": "mtn50_historico", "tipo_evidencia": "trazado",
             "valor": "algo_nuevo"},
        ]  # fmt: skip

    signals = feature_signals(_item(rows))
    assert signals["conv_catastro_vt"] == "aparece"
    assert signals["conv_mtn50_historico"] == "otro"
    assert signals["conv_via_pecuaria_oficial"] == "ausente"
    assert signals["imagenes"] == "disponible"


def test_union_y_resto_son_senales_distintas() -> None:
    united = {i.tramo_id: feature_signals(i) for i in reviewables(united_document())}
    assert (united[ID_D]["unida"], united[ID_D]["resto_union"]) == ("si", "no")

    def rest(_: int, properties: dict[str, object]) -> None:
        properties["resto_union"] = {
            "metodo": "resto_union@1",
            "origen": {
                "tramo": "ee00000000000001",
                "indicio": indicio_id(0),
                "huella_sha256": "a" * 64,
            },
        }

    signals = feature_signals(_item(rest))
    assert (signals["unida"], signals["resto_union"]) == ("no", "si")


SENTINELS = ("ZZCENTINELAZZ", "QQSECRETOQQ")


def test_ningun_texto_libre_llega_a_las_senales() -> None:
    """Los textos, rótulos, avisos, etiquetas, evidencias y URL no se leen nunca."""

    def poison(_: int, properties: dict[str, object]) -> None:
        for key in ("texto", "etiqueta", "aviso", "descripcion_criterio", "aviso_omision"):
            properties[key] = SENTINELS[0]
        stretch = properties["tramo"]
        assert isinstance(stretch, dict)
        stretch["rotulo"] = SENTINELS[1]
        stretch["aviso"] = SENTINELS[1]
        for entry in properties["evidencia"]:  # type: ignore[attr-defined]
            entry["origen"] = SENTINELS[0]
            entry["url"] = f"https://example.org/{SENTINELS[1]}"
        convergence = properties["convergencia"]
        assert isinstance(convergence, dict)
        for row in convergence["filas"]:
            row["rotulo"] = SENTINELS[0]
            row["texto"] = SENTINELS[1]
            row["enlaces"] = [f"https://example.org/{SENTINELS[0]}"]

    signals = feature_signals(_item(poison))
    text = " ".join([*signals, *signals.values()])
    assert not any(word in text for word in SENTINELS)
    assert not any(
        word in describe_condition(((n, v),)) for n, v in signals.items() for word in SENTINELS
    )


def test_describe_condition_usa_etiquetas_fijas() -> None:
    text = describe_condition((("longitud", "menos_50"), ("muy_corto", "si")))
    assert text == "longitud del tramo: menos de 50 m y tramo muy corto: sí"
