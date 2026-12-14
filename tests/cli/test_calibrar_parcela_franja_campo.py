"""`calibrar-parcela-franja` con casos de campo (historia #548, ADR 0142). Sintético; sin red."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.field_case import FIELD_CASE_CIRCULARITY
from parcel_intel.domain.field_precision import NO_FIELD_CASES
from tests.calibrar_parcela_franja_support import calibrar, escribir_senal
from tests.field_precision_support import (
    EJE_COLMENAR,
    EJE_LEJANO,
    INE,
    caso_indicio,
    escribir_campo,
    escribir_publicado,
    fichero,
    opciones_campo,
)
from tests.medir_candidatos_support import escribir_candidatos, escribir_casos


def _informe(ruta: Path) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    return datos


def _preparar(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    casos = escribir_casos(tmp_path / "validacion")
    senal = tmp_path / "senal"
    escribir_senal(senal)
    escribir_candidatos(tmp_path / "candidatos")
    escribir_publicado(tmp_path / "site")
    return casos, senal, tmp_path / "campo", tmp_path / "salida.json"


def _opciones(tmp_path: Path) -> list[str]:
    return opciones_campo(tmp_path / "campo", tmp_path / "site", tmp_path / "candidatos")


def test_indicio_sobre_pieza_con_indicio_acierta_y_lejos_ya_no_senalado(tmp_path: Path) -> None:
    casos, senal, campo, salida = _preparar(tmp_path)
    escribir_campo(campo, fichero([caso_indicio(EJE_COLMENAR)]))
    assert calibrar(casos, senal, salida, *_opciones(tmp_path)) == 0
    acierta = _informe(salida)["campo"]["colecciones"]["indicios"]["municipios"][INE]
    assert acierta["verdaderos_positivos"] == 1

    escribir_campo(campo, fichero([caso_indicio(EJE_LEJANO, "negativo")]))
    assert calibrar(casos, senal, salida, *_opciones(tmp_path)) == 0
    lejos = _informe(salida)["campo"]["colecciones"]["indicios"]["municipios"][INE]
    assert (lejos["ya_no_senalado"], lejos["falsos_positivos"]) == (1, 0)


def test_sin_campo_bloque_a_cero_y_consola(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    casos, senal, _, salida = _preparar(tmp_path)
    assert calibrar(casos, senal, salida, *_opciones(tmp_path)) == 0
    campo = _informe(salida)["campo"]
    assert campo["aviso"] == FIELD_CASE_CIRCULARITY
    assert campo["nota"] == NO_FIELD_CASES
    assert campo["municipios_sin_fichero"] == 1
    lineas = capsys.readouterr().out.splitlines()
    assert FIELD_CASE_CIRCULARITY in lineas and NO_FIELD_CASES in lineas


def test_fichero_de_campo_roto_sale_con_1_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    casos, senal, campo, salida = _preparar(tmp_path)
    campo.mkdir()
    (campo / f"{INE}.json").write_text("{no es json", encoding="utf-8")
    assert calibrar(casos, senal, salida, *_opciones(tmp_path)) == 1
    assert not salida.exists()
    err = capsys.readouterr().err
    assert f"FALLO {INE}:" in err and "No se ha escrito el informe." in err
    assert "no es json" not in err
