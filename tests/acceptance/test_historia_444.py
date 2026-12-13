"""Historia #444: calibrar y medir la señal «parcela en la franja». Sintético y sin red."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.candidate_evaluation import has_cadastral_reference_shape
from tests.calibrar_parcela_franja_support import calibrar, escribir_senal
from tests.medir_candidatos_support import escribir_casos
from tests.red_support import assert_exit_ok

pytestmark = pytest.mark.acceptance


def _preparar(tmp_path: Path, congelar: bool = True) -> tuple[Path, Path, Path]:
    casos = escribir_casos(tmp_path / "validacion", congelar_conjunto=congelar)
    entrada = tmp_path / "senal"
    escribir_senal(entrada)
    return casos, entrada, tmp_path / "salida" / "parcela_franja.json"


def _informe(ruta: Path) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    return datos


def test_ca1_histogramas_y_recuentos_sin_datos_de_parcela(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado el fichero interno de la señal de un municipio, cuando se pide el informe
    de calibración, entonces se imprime el histograma agregado de la fracción «en parcela que
    no es camino» por pieza (y el de las otras dos fracciones), con recuentos de indicio, sin
    indicio, `no_evaluable` y `sin_datos`, sin referencias catastrales, números de parcela ni
    titularidad (lista blanca)."""
    casos, entrada, salida = _preparar(tmp_path)
    assert calibrar(casos, entrada, salida) == 0
    out = capsys.readouterr().out
    assert "indicio=1, sin_indicio=1, no_evaluable=1, sin_datos=1" in out
    assert "histograma no camino" in out
    assert "histograma camino" in out and "histograma parcela otra" in out
    total = _informe(salida)["calibracion"]["total"]
    assert total["histograma_no_camino"][7] == 1 and total["histograma_no_camino"][0] == 1
    assert (total["indicio"], total["sin_indicio"], total["no_evaluable"], total["sin_datos"]) == (
        1,
        1,
        1,
        1,
    )
    texto = out + salida.read_text(encoding="utf-8")
    assert not has_cadastral_reference_shape(texto)
    assert "2804301" not in texto and "Cañada" not in texto


def test_ca2_cobertura_y_precision_con_metodo_propio(tmp_path: Path) -> None:
    """CA2. Dado el conjunto congelado (#110/#111) y los ficheros internos de la señal,
    cuando se mide, entonces se informa cobertura y precisión como cota inferior, con
    recuentos y casos no evaluables con motivo, la etiqueta, la huella del conjunto y la
    fecha. Se usa `evaluate_candidates` con `MATCH_CRITERION_V1` y el eje de cada pieza con
    indicio como línea candidata, con un método propio (`parcela_en_franja@1`) que no se
    mezcla con el de `medir-candidatos`."""
    casos, entrada, salida = _preparar(tmp_path)
    assert calibrar(casos, entrada, salida) == 0
    informe = _informe(salida)
    assert informe["metodo_candidatos"] == ["parcela_en_franja@1"]
    assert informe["criterio_casamiento"]["identificador"] == "casamiento_candidato_caso"
    assert informe["cobertura"]["casos_senalados"] == 1
    assert informe["cobertura"]["casos_evaluables"] == 1
    assert informe["precision"]["cota"] == "inferior"
    assert informe["precision"]["candidatos_acertados"] == 1
    assert informe["precision"]["candidatos_evaluables"] == 1
    assert informe["no_evaluables"]["total"] == 5
    assert informe["etiqueta"] and re.fullmatch(r"[0-9a-f]{64}", informe["sha256"])
    assert informe["fecha"] and informe["congelado"] is True
    assert informe["umbrales"]["validados"] is False


def test_ca3_conjunto_no_congelado_avisa_y_no_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un conjunto no congelado (huella distinta), cuando se mide, entonces se
    avisa en stderr y el informe se marca «conjunto no congelado»; no falla (como
    `medir-candidatos`)."""
    casos, entrada, salida = _preparar(tmp_path)
    datos = json.loads(casos.read_text(encoding="utf-8"))
    datos["casos"][3]["tramo_descripcion"] = "camino modificado"
    casos.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    assert calibrar(casos, entrada, salida) == 0
    assert "conjunto no congelado" in capsys.readouterr().err
    informe = _informe(salida)
    assert informe["congelado"] is False and informe["etiqueta"] is None
    assert "no congelado" in informe["aviso"]


def test_ca4_umbrales_y_banda_constan_en_el_informe_y_en_el_adr() -> None:
    """CA4. Dado un informe de medición, cuando se redacta la nota del ADR de #443, entonces
    consta el umbral, la banda de tolerancia y la confianza elegidos y los datos que los
    justifican; sin validar, se etiquetan «valores iniciales no validados» y se piden al
    fundador en la issue."""
    raiz = Path(__file__).resolve().parents[2]
    adr = next((raiz / "docs" / "adr").glob("0087-*.md")).read_text(encoding="utf-8")
    assert "Calibración (historia #444)" in adr
    assert "valores iniciales no validados" in adr
    for valor in ("0,15", "3 m", "0,30", "0,50"):
        assert valor in adr


def test_ca5_pieza_sin_datos_no_es_candidata_ni_entra_en_la_precision(tmp_path: Path) -> None:
    """CA5. Dada una pieza sin datos de Catastro (tesela ausente), cuando se mide, entonces
    cuenta como `sin_datos`, nunca como «sin indicio», y no entra en el denominador de la
    precisión."""
    casos, entrada, salida = _preparar(tmp_path)
    calibrar(casos, entrada, salida)
    informe = _informe(salida)
    total = informe["calibracion"]["total"]
    assert total["sin_datos"] == 1 and total["sin_indicio"] == 1
    # Solo el indicio es candidato: la precisión tiene un candidato evaluable, no cuatro.
    assert informe["precision"]["candidatos_evaluables"] == 1


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.red
def test_ca6_numeros_del_catastro_real_de_colmenar(capsys: pytest.CaptureFixture[str]) -> None:
    """CA6. [integración, `pendiente-local`] Los números salen del Catastro real de Colmenar
    de Oreja: se ejecuta `parcela-en-franja` y la medición sobre los 15 tramos y el conjunto
    congelado, y se pegan los informes agregados en la issue. Un runner de Actions no puede
    producirlos."""
    fichero = Path("data/derived/parcela_franja/interno/28043.geojson")
    if not fichero.is_file():
        pytest.skip("falta el fichero real de `parcela-en-franja` (se pasa en local)")
    casos = Path("docs/validacion/casos.json")
    salida = Path("data/derived/validacion/parcela_franja.json")
    assert_exit_ok(calibrar(casos, fichero.parent, salida), capsys.readouterr().err)
    assert salida.is_file()
