"""Tests del lector de geometrías curadas de validación (historia #540). Datos sintéticos."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.casos_json import (
    apply_curated_lines,
    parse_validation_cases,
)
from parcel_intel.adapters.validation_cases.geometrias_curadas import (
    ErrorGeometriasCuradas,
    GeometriasCuradas,
    cargar_geometrias_curadas,
    huella_caso,
)
from tests.geometrias_validacion_support import (
    CASO_A,
    CASO_B,
    CASO_COLMENAR,
    LINEA_A,
    LINEA_B,
    FakeBoundaries,
    casos_crudos,
    copiar_casos,
    entrada,
    entrada_de,
    escribir_geometrias,
)


def _cargar(tmp_path: Path, entradas: list[dict[str, object]]) -> GeometriasCuradas:
    casos = copiar_casos(tmp_path)
    carpeta = escribir_geometrias(tmp_path, [entrada_de(casos, e) for e in entradas])
    return cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())


def test_huella_es_estable_e_independiente_del_orden_de_claves() -> None:
    assert huella_caso({"a": 1, "b": "ñ"}) == huella_caso({"b": "ñ", "a": 1})
    assert huella_caso({"a": 1}) != huella_caso({"a": 2})


def test_aplica_la_linea_aprobada_y_combina_sin_tocar_los_demas(tmp_path: Path) -> None:
    resultado = _cargar(tmp_path, [{"caso_id": CASO_A, "linea": LINEA_A}])
    assert resultado.warnings == ()
    assert set(resultado.lines) == {CASO_A}
    casos = parse_validation_cases({"casos": casos_crudos(copiar_casos(tmp_path))})
    combinados = apply_curated_lines(casos, resultado.lines)
    assert combinados[0].line is not None
    assert combinados[0].line.points[0] == (445000.0, 4415000.0)
    assert combinados[0].line.srid == 25830
    assert combinados[1:] == casos[1:]


def test_sin_directorio_no_es_fallo(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    resultado = cargar_geometrias_curadas(tmp_path / "nada", casos_crudos(casos), None)
    assert resultado.lines == {}
    assert resultado.warnings == ()


def test_no_toca_el_limite_si_no_hay_nada_aplicable(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    carpeta = escribir_geometrias(
        tmp_path, [entrada(casos, CASO_A, LINEA_A, reviewed_by=None, reviewed_at=None)]
    )
    limites = FakeBoundaries()
    resultado = cargar_geometrias_curadas(carpeta, casos_crudos(casos), limites)
    assert resultado.lines == {}
    assert limites.calls == 0


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"linea": [[445000.0, 4415000.0]]}, "linea"),
        ({"linea": [[445000.0, 4415000.0], [445100.0, 4415000.0], [445000.0, 4415000.0]]}, "linea"),
        ({"linea": [[445000.0, 4415000.0], [float("nan"), 4415000.0]]}, "linea"),
        ({"linea": [[445000.0, 4415000.0], ["a", 4415000.0]]}, "linea"),
        ({"linea": [[445000.0, 4415000.0], [446500.0, 4415000.0]]}, "linea"),  # > 1.000 m
        ({"linea": [[445000.0, 4415000.0], [460000.0, 4415000.0]]}, "linea"),  # fuera del término
        ({"linea": [[1.0, 1.0], [2.0, 2.0]]}, "linea"),  # fuera del rango de EPSG:25830
        ({"metodo": "a_ojo"}, "metodo"),
        ({"fuente_descripcion": "ref 12345A12345678"}, "fuente_descripcion"),
        ({"fuente_descripcion": "ver 12345678Z"}, "fuente_descripcion"),
        ({"fuente_descripcion": "escribir a alguien@example.org"}, "fuente_descripcion"),
        ({"fuente_descripcion": "finca de EJEMPLO S.L."}, "fuente_descripcion"),
        ({"fuente_descripcion": "el propietario cerró"}, "fuente_descripcion"),
        ({"reviewed_by": "alguien@example.org"}, "reviewed_by"),
        ({"huella_caso": "no-es-sha"}, "huella_caso"),
        ({"caso_id": "no-existe"}, "caso_id"),
        ({"caso_id": CASO_COLMENAR}, "caso_id"),  # otro municipio
    ],
)
def test_desviaciones_fallan_con_campo_y_sin_repetir_el_valor(
    tmp_path: Path, cambios: dict[str, object], campo: str
) -> None:
    base: dict[str, object] = {"caso_id": CASO_A, "linea": LINEA_A}
    base.update(cambios)
    with pytest.raises(ErrorGeometriasCuradas) as error:
        _cargar(tmp_path, [base])
    mensaje = str(error.value)
    assert f"campo '{campo}'" in mensaje
    for valor in ("12345A12345678", "12345678Z", "alguien@", "EJEMPLO", "no-existe", "a_ojo"):
        assert valor not in mensaje


def test_clave_fuera_de_la_lista_y_caso_repetido_fallan(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    extra = {**entrada(casos, CASO_A, LINEA_A), "titular": "x"}
    carpeta = escribir_geometrias(tmp_path, [extra])
    with pytest.raises(ErrorGeometriasCuradas, match="titular"):
        cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())
    carpeta = escribir_geometrias(
        tmp_path, [entrada(casos, CASO_A, LINEA_A), entrada(casos, CASO_A, LINEA_B)]
    )
    with pytest.raises(ErrorGeometriasCuradas, match="repetido"):
        cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())


def test_fichero_con_formato_o_municipio_incorrectos_o_clave_extra_falla(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    for fichero in ({"formato": "otro@9"}, {"municipio": "28043"}, {"extra": 1}):
        carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)], fichero=fichero)
        with pytest.raises(ErrorGeometriasCuradas):
            cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())
    (carpeta / "28013.json").write_text("{no es json", encoding="utf-8")
    with pytest.raises(ErrorGeometriasCuradas, match="JSON"):
        cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())


def test_el_caso_que_ya_trae_linea_en_casos_json_falla(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    datos = json.loads(casos.read_text(encoding="utf-8"))
    datos["casos"][0]["tramo_linea"] = LINEA_B
    casos.write_text(json.dumps(datos), encoding="utf-8")
    carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
    with pytest.raises(ErrorGeometriasCuradas, match="ya trae"):
        cargar_geometrias_curadas(carpeta, casos_crudos(casos), FakeBoundaries())


@pytest.mark.parametrize(
    "cambios",
    [{"reviewed_by": None}, {"reviewed_at": None}, {"reviewed_at": "2026-12-02T10:00:00"}],
)
def test_sin_aprobacion_valida_no_se_aplica_y_se_avisa(
    tmp_path: Path, cambios: dict[str, object]
) -> None:
    resultado = _cargar(tmp_path, [{"caso_id": CASO_A, "linea": LINEA_A, **cambios}])
    assert resultado.lines == {}
    assert len(resultado.warnings) == 1
    assert "sin aprobar" in resultado.warnings[0]
    assert CASO_A not in resultado.warnings[0]


def test_huella_caducada_no_se_aplica_y_se_avisa(tmp_path: Path) -> None:
    resultado = _cargar(tmp_path, [{"caso_id": CASO_A, "linea": LINEA_A, "huella_caso": "0" * 64}])
    assert resultado.lines == {}
    assert "caducada" in resultado.warnings[0]
    assert CASO_A not in resultado.warnings[0]


def test_sin_limite_del_termino_no_se_aplica_y_se_avisa(tmp_path: Path) -> None:
    casos = copiar_casos(tmp_path)
    carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
    for limites in (FakeBoundaries(available=False), None):
        resultado = cargar_geometrias_curadas(carpeta, casos_crudos(casos), limites)
        assert resultado.lines == {}
        assert "límite del término" in resultado.warnings[0]


def test_la_aprobada_se_aplica_aunque_otra_este_caducada(tmp_path: Path) -> None:
    resultado = _cargar(
        tmp_path,
        [
            {"caso_id": CASO_A, "linea": LINEA_A},
            {"caso_id": CASO_B, "linea": LINEA_B, "huella_caso": "f" * 64},
        ],
    )
    assert set(resultado.lines) == {CASO_A}
    assert len(resultado.warnings) == 1
