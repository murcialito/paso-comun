"""Documento `cruces_cauce_backoffice@1` (historia #1011, ADR 0169 §4): construcción y barrera."""

import copy
from collections.abc import Callable
from datetime import date
from typing import Any, cast

import pytest

from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_package import ReviewableIndicio
from parcel_intel.domain.watercourse_crossing import (
    StretchWatercourseCrossing,
    WatercourseCrossingAssessment,
    WatercourseCrossingStatus,
    WatercourseZone,
    WatercourseZones,
)
from parcel_intel.domain.watercourse_crossing_document import (
    WATERCOURSE_CROSSINGS_SCHEMA,
    build_watercourse_crossings,
    watercourse_crossings_index_problems,
    watercourse_crossings_problems,
)

SHA = "a" * 64
INE = "28043"
IDS = ("a1b2c3d4e5f60718", "b2c3d4e5f6071829", "c3d4e5f607182930", "d4e5f60718293041")


def _items(*ids: str) -> list[ReviewableIndicio]:
    return cast(list[ReviewableIndicio], [_Item(i) for i in ids])


class _Item:
    """Lo único que lee el constructor de un `ReviewableIndicio`: su `tramo_id`."""

    def __init__(self, tramo_id: str) -> None:
        self.tramo_id = tramo_id


def _layer() -> WatercourseZones:
    part = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)), ())
    return WatercourseZones(
        INE, (WatercourseZone("Río X", (part,)),), SHA, "fuente", date(2026, 11, 29), "CC BY 4.0"
    )


def _stretch(
    tramo_id: str,
    status: WatercourseCrossingStatus = "cruce_cauce",
    inside: float = 352.4,
    name: str | None = "Río X",
) -> StretchWatercourseCrossing:
    return StretchWatercourseCrossing(
        tramo_id,
        status,
        None,
        380.4,
        inside,
        inside / 380.4,
        name if status == "cruce_cauce" else None,
        "a_lo_largo" if status == "cruce_cauce" else None,
        inside,
    )


def _assessment(
    *stretches: StretchWatercourseCrossing, layer: bool = True
) -> WatercourseCrossingAssessment:
    return WatercourseCrossingAssessment(INE, _layer() if layer else None, SHA, stretches)


def _build(*stretches: StretchWatercourseCrossing, layer: bool = True) -> dict[str, object] | None:
    return build_watercourse_crossings(
        _assessment(*stretches, layer=layer),
        _items(*IDS),
    )


def test_sin_cruces_o_sin_capa_no_hay_documento() -> None:
    assert _build(_stretch(IDS[0], "no")) is None
    assert _build(_stretch(IDS[0]), layer=False) is None


def test_el_documento_va_en_el_orden_del_indice_con_numeros_enteros_y_dos_decimales() -> None:
    document = _build(_stretch(IDS[2], inside=300.0), _stretch(IDS[0]), _stretch(IDS[1], "no"))
    assert document is not None
    assert document["esquema"] == WATERCOURSE_CROSSINGS_SCHEMA
    assert document["umbrales"] == {"fraccion_minima": 0.5, "metros_minimos": 50, "validados": True}
    assert document["capa"] == {"sha256": SHA, "fecha_descarga": "2026-11-29"}
    stretches = document["tramos"]
    assert isinstance(stretches, list)
    assert [s["tramo_id"] for s in stretches] == [IDS[0], IDS[2]]  # el del índice, no el de entrada
    first = stretches[0]
    assert (first["metros_dentro"], first["longitud_m"], first["cauce"]) == (352, 380, "Río X")
    assert first["fraccion"] == 0.93
    assert watercourse_crossings_problems(document) == []


def test_un_nombre_que_la_barrera_de_texto_rechazaria_sale_sin_nombre() -> None:
    document = _build(_stretch(IDS[0], name="Río de la 9872023VH5797S0001WX"))
    assert document is not None
    assert cast(list[dict[str, Any]], document["tramos"])[0]["cauce"] is None
    assert watercourse_crossings_problems(document) == []


def test_un_tramo_de_la_senal_fuera_del_indice_es_un_error() -> None:
    with pytest.raises(ValueError):
        build_watercourse_crossings(
            _assessment(_stretch("ffffffffffffffff")),
            _items(IDS[0]),
        )


def _valid() -> dict[str, Any]:
    document = _build(_stretch(IDS[0]), _stretch(IDS[1], name=None))
    assert document is not None
    return dict(document)


def test_la_barrera_rechaza_cada_violacion_de_la_lista_blanca() -> None:
    cases: dict[str, Callable[[dict[str, Any]], object]] = {
        "esquema": lambda d: d.update(esquema="otro"),
        "municipio": lambda d: d.update(municipio="28"),
        "metodo": lambda d: d.update(metodo="cruce_cauce@2"),
        "clave de más": lambda d: d.update(extra=1),
        "clave de menos": lambda d: d.pop("capa"),
        "umbrales de más": lambda d: d["umbrales"].update(x=1),
        "validados": lambda d: d["umbrales"].update(validados="sí"),
        "sha": lambda d: d["capa"].update(sha256="abc"),
        "fecha": lambda d: d["capa"].update(fecha_descarga="ayer"),
        "tramos vacío": lambda d: d.update(tramos=[]),
        "tramo repetido": lambda d: d["tramos"].append(dict(d["tramos"][0])),
        "tramo_id": lambda d: d["tramos"][0].update(tramo_id="xyz"),
        "fracción alta": lambda d: d["tramos"][0].update(fraccion=1.5),
        "fracción 3 decimales": lambda d: d["tramos"][0].update(fraccion=0.123),
        "metros no enteros": lambda d: d["tramos"][0].update(metros_dentro=3.5),
        "dentro mayor": lambda d: d["tramos"][0].update(metros_dentro=999),
        "cauce vacío": lambda d: d["tramos"][0].update(cauce=""),
        "cauce largo": lambda d: d["tramos"][0].update(cauce="x" * 121),
        "cauce vetado": lambda d: d["tramos"][0].update(cauce="Río del propietario"),
    }
    for name, change in cases.items():
        document = copy.deepcopy(_valid())
        change(document)
        assert watercourse_crossings_problems(document), name
    assert watercourse_crossings_problems([]) and watercourse_crossings_problems(None)


def test_los_mensajes_nunca_repiten_un_valor() -> None:
    secret = "9872023VH5797S0001WX"
    document = copy.deepcopy(_valid())
    document[secret] = 1
    document["tramos"][0]["cauce"] = secret
    assert secret not in " ".join(watercourse_crossings_problems(document))


def test_casacion_con_el_indice() -> None:
    index = {"municipio": INE, "indicios": [{"tramo_id": i} for i in IDS]}
    assert watercourse_crossings_index_problems(_valid(), index) == []
    other = {**index, "municipio": "28001"}
    assert watercourse_crossings_index_problems(_valid(), other) == [
        "cauces.json: municipio: no casa con el del índice"
    ]
    short = {"municipio": INE, "indicios": [{"tramo_id": IDS[0]}]}
    assert watercourse_crossings_index_problems(_valid(), short) == [
        "cauces.json: tramos[1].tramo_id: no está en el índice"
    ]


def _v2_stretch(
    tramo_id: str, kind: str, inside: float = 30.0, band: float = 260.0, length: float = 260.4
) -> StretchWatercourseCrossing:
    return StretchWatercourseCrossing(
        tramo_id,
        "cruce_cauce",
        None,
        length,
        inside,
        inside / length,
        "Río X",
        kind,  # type: ignore[arg-type]
        band,
    )


def test_con_un_transversal_sale_el_v2_con_todos_los_cruces_en_orden_del_indice() -> None:
    document = _build(_v2_stretch(IDS[2], "transversal"), _stretch(IDS[0]), _stretch(IDS[1], "no"))
    assert document is not None
    assert document["esquema"] == "cruces_cauce_backoffice@2"
    assert document["metodo"] == "cruce_cauce@2"
    assert document["umbrales"] == {
        "fraccion_minima": 0.5,
        "metros_minimos": 50,
        "banda_m": 150,
        "fraccion_banda_minima": 0.9,
        "longitud_minima_m": 100,
        "validados": True,
    }
    stretches = cast(list[dict[str, Any]], document["tramos"])
    assert [(s["tramo_id"], s["tipo"]) for s in stretches] == [
        (IDS[0], "a_lo_largo"),
        (IDS[2], "transversal"),
    ]
    assert list(stretches[1]) == [
        "tramo_id", "tipo", "fraccion", "metros_dentro", "metros_banda", "longitud_m", "cauce"
    ]  # fmt: skip
    assert stretches[1]["metros_banda"] == 260 and stretches[1]["fraccion"] == 0.12
    assert watercourse_crossings_problems(document) == []


def test_la_banda_redondeada_nunca_baja_de_los_metros_dentro() -> None:
    # 29,6 dentro redondea a 30 y 29,7 de banda también; con 29,4 y 29,6 la banda (30) pasaría
    # a los metros dentro (29): el armado la deja entre los dos enteros.
    document = _build(_v2_stretch(IDS[0], "transversal", inside=29.6, band=29.7))
    assert document is not None
    stretch = cast(list[dict[str, Any]], document["tramos"])[0]
    assert stretch["metros_dentro"] <= stretch["metros_banda"] <= stretch["longitud_m"]
    assert watercourse_crossings_problems(document) == []


def test_sin_transversales_sigue_siendo_el_v1() -> None:
    document = _build(_stretch(IDS[0]))
    assert document is not None and document["esquema"] == WATERCOURSE_CROSSINGS_SCHEMA


def _v2() -> dict[str, Any]:
    document = _build(_v2_stretch(IDS[0], "transversal"))
    assert document is not None
    return cast(dict[str, Any], document)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(extra=1),
        lambda d: d["umbrales"].update(extra=1),
        lambda d: d["tramos"][0].update(extra=1),
        lambda d: d["tramos"][0].update(tipo="diagonal"),
        lambda d: d["tramos"][0].update(metros_banda=29),
        lambda d: d["tramos"][0].update(metros_banda=261),
        lambda d: d["tramos"][0].update(metros_banda=True),
        lambda d: d.update(metodo="cruce_cauce@1"),
        lambda d: d["umbrales"].pop("banda_m"),
        lambda d: d["tramos"][0].pop("tipo"),
    ],
)
def test_el_v2_mal_formado_se_rechaza(mutate: Callable[[dict[str, Any]], object]) -> None:
    document = _v2()
    mutate(document)
    assert watercourse_crossings_problems(document) != []


def test_las_claves_de_un_esquema_no_valen_en_el_otro() -> None:
    v1 = copy.deepcopy(_build(_stretch(IDS[0])))
    assert v1 is not None
    cast(list[dict[str, Any]], v1["tramos"])[0]["tipo"] = "a_lo_largo"
    assert watercourse_crossings_problems(v1) != []
    v2 = _v2()
    v2["esquema"] = WATERCOURSE_CROSSINGS_SCHEMA
    v2["metodo"] = "cruce_cauce@1"
    assert watercourse_crossings_problems(v2) != []


def test_esquema_desconocido_se_rechaza() -> None:
    document = _v2()
    document["esquema"] = "cruces_cauce_backoffice@3"
    assert watercourse_crossings_problems(document) == [
        "esquema: debe ser cruces_cauce_backoffice@1 o cruces_cauce_backoffice@2"
    ]
