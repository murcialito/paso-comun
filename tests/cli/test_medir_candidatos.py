"""Subcomando `medir-candidatos` (historia #111): informe agregado, sin red."""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.medir_candidatos_support import escribir_candidatos, escribir_casos, medir


def _informe(ruta: Path) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    return datos


def test_cobertura_y_precision_con_recuentos(tmp_path: Path) -> None:
    casos = escribir_casos(tmp_path / "validacion")
    escribir_candidatos(tmp_path / "candidatos")
    salida = tmp_path / "out" / "medicion.json"
    assert medir(casos, tmp_path / "candidatos", salida) == 0
    informe = _informe(salida)
    assert informe["cobertura"]["valor"] == 1.0
    assert informe["cobertura"]["casos_senalados"] == 1
    assert informe["cobertura"]["casos_evaluables"] == 1
    assert informe["precision"]["valor"] == 0.5
    assert informe["precision"]["cota"] == "inferior"
    assert informe["precision"]["candidatos_acertados"] == 1
    assert informe["precision"]["candidatos_evaluables"] == 2
    assert informe["criterio_casamiento"]["identificador"] == "casamiento_candidato_caso"


def test_motivos_de_no_evaluables(tmp_path: Path) -> None:
    casos = escribir_casos(tmp_path / "validacion")
    escribir_candidatos(tmp_path / "candidatos")
    salida = tmp_path / "medicion.json"
    medir(casos, tmp_path / "candidatos", salida)
    no_eval = _informe(salida)["no_evaluables"]
    assert no_eval["total"] == 5
    assert no_eval["por_motivo"] == {"fuera_del_ambito": 3, "sin_capas": 1, "sin_geometria": 1}


def test_sin_ningun_fichero_de_candidatos_las_metricas_son_nulas(tmp_path: Path) -> None:
    casos = escribir_casos(tmp_path / "validacion")
    salida = tmp_path / "medicion.json"
    assert medir(casos, tmp_path / "vacio", salida) == 0
    informe = _informe(salida)
    assert informe["cobertura"]["valor"] is None
    assert informe["precision"]["valor"] is None
    assert informe["metodo_candidatos"] == []


def test_fichero_ilegible_sale_con_1_y_no_escribe(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    casos = escribir_casos(tmp_path / "validacion")
    entrada = tmp_path / "candidatos"
    entrada.mkdir()
    (entrada / "28043.geojson").write_text("no es json", encoding="utf-8")
    salida = tmp_path / "medicion.json"
    assert medir(casos, entrada, salida) == 1
    assert "28043.geojson" in capsys.readouterr().err
    assert not salida.exists()


def test_casos_que_no_pasan_el_validador_salen_con_1(tmp_path: Path) -> None:
    carpeta = tmp_path / "validacion"
    carpeta.mkdir()
    (carpeta / "casos.json").write_text('{"casos": [{"id": "x"}]}', encoding="utf-8")
    salida = tmp_path / "medicion.json"
    assert medir(carpeta / "casos.json", tmp_path / "c", salida) == 1
    assert not salida.exists()


def test_sin_congelado_el_conjunto_se_marca_no_congelado(tmp_path: Path) -> None:
    casos = escribir_casos(tmp_path / "validacion", congelar_conjunto=False)
    salida = tmp_path / "medicion.json"
    assert medir(casos, tmp_path / "c", salida) == 0
    informe = _informe(salida)
    assert informe["congelado"] is False
    assert informe["etiqueta"] is None


# --- Precisión con casos de campo (historia #548) -------------------------------------------


def _escena_campo(tmp_path: Path) -> tuple[Path, Path, list[str]]:
    from tests.field_precision_support import (
        EJE_COLMENAR,
        caso_indicio,
        casos_candidatos,
        escribir_campo,
        escribir_publicado,
        fichero,
        opciones_campo,
    )

    casos = escribir_casos(tmp_path / "validacion")
    escribir_candidatos(tmp_path / "candidatos")
    escribir_publicado(tmp_path / "site")
    escribir_campo(
        tmp_path / "campo",
        fichero([caso_indicio(EJE_COLMENAR), *casos_candidatos(tmp_path / "candidatos")]),
    )
    return (
        casos,
        tmp_path / "candidatos",
        opciones_campo(tmp_path / "campo", tmp_path / "site", tmp_path / "candidatos"),
    )


def test_consola_da_la_cifra_por_coleccion_sin_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from parcel_intel.domain import field_case
    from tests.field_precision_support import medir_con_campo

    monkeypatch.setattr(field_case, "FIELD_CASE_MIN_EVALUABLE", 1)
    casos, entrada, opciones = _escena_campo(tmp_path)
    salida = tmp_path / "medicion.json"
    assert medir_con_campo(casos, entrada, salida, *opciones) == 0
    lineas = capsys.readouterr().out.splitlines()
    assert "Campo indicios: 1/1 = 100.0 %" in lineas
    assert "Campo candidatos: 1/2 = 50.0 %" in lineas
    campo = _informe(salida)["campo"]
    assert campo["minimo_evaluables"] == 1
    assert campo["colecciones"]["candidatos"]["total"]["precision"] == 0.5
    assert "nota" not in campo


def test_publicado_en_otro_formato_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.field_precision_support import medir_con_campo

    casos, entrada, opciones = _escena_campo(tmp_path)
    publicado = tmp_path / "site" / "discrepancias" / "28043.geojson"
    datos = json.loads(publicado.read_text(encoding="utf-8"))
    datos["properties"]["formato"] = "otro@9"
    publicado.write_text(json.dumps(datos), encoding="utf-8")
    salida = tmp_path / "medicion.json"
    assert medir_con_campo(casos, entrada, salida, *opciones) == 1
    assert not salida.exists()
    err = capsys.readouterr().err
    assert "FALLO 28043: el fichero publicado no está en el formato" in err
    assert "otro@9" not in err
