"""Historia #548: precisión con casos de campo por municipio en `medir-candidatos` y
`calibrar-parcela-franja` (ADR 0142). Datos sintéticos; sin red ni LLM."""

import builtins
import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers.measurement_report import parse_measurement
from parcel_intel.application.measure_field_precision import (
    FieldPrecisionMeasurement,
    MunicipalFieldPrecisionOutcome,
)
from parcel_intel.cli import main
from parcel_intel.domain.candidate_evaluation import (
    MATCH_CRITERION_V1,
    SAMPLE_STEP_M,
    EvaluableCandidate,
)
from parcel_intel.domain.field_case import EXCLUSION_REASONS, FIELD_CASE_CIRCULARITY
from parcel_intel.domain.field_precision import (
    FIELD_PRECISION_COLLECTIONS,
    NO_FIELD_CASES,
    NOT_ENOUGH_FIELD_CASES,
    MunicipalFieldPrecision,
    case_overlap_fraction,
    is_flagged,
    measure_field_precision,
    merge_field_precision,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from tests.calibrar_parcela_franja_support import calibrar, escribir_senal
from tests.field_precision_support import (
    EJE_COLMENAR,
    INE,
    caso,
    caso_indicio,
    casos_candidatos,
    escenario_ca9,
    escribir_campo,
    escribir_publicado,
    fichero,
    medir_con_campo,
    opciones_campo,
)
from tests.medir_candidatos_support import escribir_candidatos, escribir_casos

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]


def _informe(ruta: Path) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    return datos


def _bloque(*municipios: MunicipalFieldPrecision, sin_fichero: int = 0) -> dict[str, Any]:
    outcomes = [
        MunicipalFieldPrecisionOutcome(m.municipality_code, "medido", m) for m in municipios
    ]
    outcomes += [
        MunicipalFieldPrecisionOutcome(f"2890{i}", "sin_fichero") for i in range(sin_fichero)
    ]
    total = tuple(
        (c, merge_field_precision(m.collection(c) for m in municipios))
        for c in FIELD_PRECISION_COLLECTIONS
    )
    measurement = FieldPrecisionMeasurement(tuple(outcomes), total)
    block: dict[str, Any] = main.build_field_precision_block(measurement, MATCH_CRITERION_V1)
    return block


def _ca9(con_positivo_extra: bool, codigo: str = INE) -> MunicipalFieldPrecision:
    file, actual, medidos = escenario_ca9(con_positivo_extra)
    precision = measure_field_precision(file, actual, medidos, MATCH_CRITERION_V1)
    return MunicipalFieldPrecision(codigo, precision.by_collection)


class _Escena:
    """Medir-candidatos con un caso de cada colección, ambos vigentes y señalados."""

    def __init__(self, tmp_path: Path, con_campo: bool = True) -> None:
        self.casos = escribir_casos(tmp_path / "validacion")
        self.entrada = tmp_path / "candidatos"
        escribir_candidatos(self.entrada)
        self.publicado = tmp_path / "site"
        escribir_publicado(self.publicado)
        self.campo = tmp_path / "campo"
        self.salida = tmp_path / "out" / "medicion.json"
        self.casos_campo = [caso_indicio(EJE_COLMENAR), *casos_candidatos(self.entrada)]
        if con_campo:
            escribir_campo(self.campo, fichero(self.casos_campo))

    def medir(self, entrada: Path | None = None, salida: Path | None = None) -> int:
        return medir_con_campo(
            self.casos,
            entrada or self.entrada,
            salida or self.salida,
            *opciones_campo(self.campo, self.publicado, self.entrada),
        )

    def ids(self) -> list[str]:
        return [c.element_id for c in self.casos_campo]


def test_ca1_precision_con_diez_evaluables_y_recuentos() -> None:
    """Dado un municipio y una colección (`indicios` o `candidatos`) con >= 10 casos evaluables
    (no caducados y señalados hoy por el método medido, positivos + negativos), cuando se mide,
    entonces el informe da la precisión de campo = verdaderos positivos / (verdaderos + falsos
    positivos), con sus recuentos (casos, positivos, negativos, verdaderos y falsos positivos,
    evaluables)."""
    entrada = _bloque(_ca9(True))["colecciones"]["indicios"]["municipios"][INE]
    assert entrada["precision"] == 0.7
    assert "nota" not in entrada
    assert {k: entrada[k] for k in ("casos", "positivos", "negativos")} == {
        "casos": 13,
        "positivos": 9,
        "negativos": 4,
    }
    assert (entrada["verdaderos_positivos"], entrada["falsos_positivos"]) == (7, 3)
    assert entrada["evaluables"] == 10


def test_ca2_menos_de_diez_no_cifra_y_total_con_el_mismo_minimo() -> None:
    """Dado un municipio con menos de 10 evaluables en una colección, entonces el informe dice
    «no hay casos suficientes para cifrar» y muestra solo los recuentos; el total del piloto de
    cada colección se calcula igual (sumando todos los municipios, con el mismo mínimo) y lleva
    su recuento."""
    solo = _bloque(_ca9(False))["colecciones"]["indicios"]
    for entrada in (solo["municipios"][INE], solo["total"]):
        assert entrada["precision"] is None
        assert entrada["nota"] == NOT_ENOUGH_FIELD_CASES
        assert entrada["evaluables"] == 9
    dos = _bloque(_ca9(False), _ca9(False, "28001"))["colecciones"]["indicios"]
    assert all(e["precision"] is None for e in dos["municipios"].values())
    assert dos["total"]["evaluables"] == 18
    assert dos["total"]["precision"] == round(12 / 18, 4)


def test_ca3_cuenta_fuera_por_motivo_cerrado_sin_ids() -> None:
    """Dado el informe, entonces cuenta cuántos tramos quedaron fuera y por motivo cerrado: los
    del fichero (`en_disputa`, `revision_caducada`, `pendiente_segunda_revision`,
    `sin_revision`, `sin_geometria_lineal`, `geometria_no_publicable`, `no_comprobable`,
    `sin_campo`, `sin_comprobar`, todos con su 0), más `caso_caducado` (huella cambiada o
    elemento inexistente en la referencia, vía `stale_field_cases`) y `ya_no_senalado` (el
    método medido ya no lo señala); sin ids."""
    file, actual, medidos = escenario_ca9(False)
    file = fichero(file.cases, fuera={"sin_campo": 2, "en_disputa": 1})
    medido = measure_field_precision(file, actual, medidos, MATCH_CRITERION_V1)
    block = _bloque(medido)
    entrada = block["colecciones"]["indicios"]["municipios"][INE]
    assert list(entrada["fuera"]) == list(EXCLUSION_REASONS)
    assert entrada["fuera"]["sin_campo"] == 2 and entrada["fuera"]["en_disputa"] == 1
    assert entrada["fuera"]["sin_revision"] == 0
    assert (entrada["caso_caducado"], entrada["ya_no_senalado"]) == (1, 2)
    candidatos = block["colecciones"]["candidatos"]["municipios"][INE]
    assert candidatos["casos"] == 0 and list(candidatos["fuera"]) == list(EXCLUSION_REASONS)
    texto = json.dumps(block)
    assert not any(c.element_id in texto for c in file.cases)


def test_ca4_cabecera_con_la_frase_de_circularidad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado el informe y la consola, entonces la cabecera del bloque `campo` lleva la frase fija
    `FIELD_CASE_CIRCULARITY` tal como está en `domain/field_case.py` (la misma que imprime
    `casos-campo`). Es texto interno, no se publica: no lleva marca del fundador (ver Diseño §6).
    Test: el valor de `campo.aviso` es exactamente la constante."""
    escena = _Escena(tmp_path)
    assert escena.medir() == 0
    assert _informe(escena.salida)["campo"]["aviso"] == FIELD_CASE_CIRCULARITY
    assert FIELD_CASE_CIRCULARITY in capsys.readouterr().out.splitlines()


def test_ca5_la_cobertura_sale_solo_de_casos_independientes(tmp_path: Path) -> None:
    """Dada la cobertura, entonces se calcula solo con los casos independientes de
    `casos.json`; nunca se da una cobertura calculada con casos de campo. Test: con casos de
    campo añadidos, `cobertura` y `precision` del bloque independiente no cambian (igualdad del
    informe sin la clave `campo`)."""
    con = _Escena(tmp_path / "con")
    sin = _Escena(tmp_path / "sin", con_campo=False)
    assert con.medir() == 0 and sin.medir() == 0
    informe_con, informe_sin = _informe(con.salida), _informe(sin.salida)
    assert informe_con["campo"]["colecciones"]["indicios"]["total"]["casos"] == 1
    assert informe_sin["campo"]["colecciones"]["indicios"]["total"]["casos"] == 0
    informe_con.pop("campo")
    informe_sin.pop("campo")
    assert informe_con == informe_sin
    campo = _informe(con.salida)["campo"]
    for coleccion in campo["colecciones"].values():
        assert "cobertura" not in coleccion["total"]


def test_ca6_fichero_no_valido_falla_sin_escribir_y_es_reproducible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un fichero de campo no válido, entonces falla ese municipio sin repetir valores,
    sin escribir el informe y sale con 1; sin red ni LLM; reproducible byte a byte; sin ids de
    caso ni de candidato en la salida (ni en el informe ni en consola)."""
    escena = _Escena(tmp_path)
    assert escena.medir() == 0
    primera = escena.salida.read_bytes()
    salida2 = tmp_path / "out2" / "medicion.json"
    assert escena.medir(salida=salida2) == 0
    assert salida2.read_bytes() == primera
    out = capsys.readouterr().out
    candidatos_ids = ["abababababababab"]
    for identificador in [*escena.ids(), *candidatos_ids]:
        assert identificador not in primera.decode("utf-8")
        assert identificador not in out

    roto = escena.campo / f"{INE}.json"
    valor_raro = "zzzz-valor-rechazado"
    datos = json.loads(roto.read_text(encoding="utf-8"))
    datos["casos"][0]["huella_sha256"] = valor_raro
    roto.write_text(json.dumps(datos), encoding="utf-8")
    salida3 = tmp_path / "out3" / "medicion.json"
    assert escena.medir(salida=salida3) == 1
    assert not salida3.exists()
    err = capsys.readouterr().err
    assert f"FALLO {INE}:" in err
    assert "No se ha escrito el informe." in err
    assert valor_raro not in err
    assert not any(identificador in err for identificador in escena.ids())


def test_ca7_sin_ficheros_de_campo_ceros_y_no_lee_nada_mas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un directorio de campo ausente o sin ficheros, entonces el bloque `campo` sale con
    ceros y la frase «no hay casos de campo», sin error, sin leer ni lo publicado ni la
    referencia de candidatos (espía de `Path.open`, lección de #547) y sin cambiar el resto del
    informe."""
    escena = _Escena(tmp_path, con_campo=False)
    referencia = tmp_path / "referencia"
    escribir_candidatos(referencia)
    opened: list[str] = []
    original_open = Path.open
    real_open = builtins.open

    def spy_path_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(self))
        return original_open(self, *args, **kwargs)

    def spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_path_open)
    monkeypatch.setattr(builtins, "open", spy_open)
    code = medir_con_campo(
        escena.casos,
        escena.entrada,
        escena.salida,
        *opciones_campo(escena.campo, escena.publicado, referencia),
    )
    monkeypatch.undo()
    assert code == 0
    assert not any(name.startswith(str(escena.publicado)) for name in opened)
    assert not any(name.startswith(str(referencia)) for name in opened)
    campo = _informe(escena.salida)["campo"]
    assert campo["nota"] == NO_FIELD_CASES
    assert campo["municipios_sin_fichero"] > 0
    for coleccion in FIELD_PRECISION_COLLECTIONS:
        entrada = campo["colecciones"][coleccion]
        assert entrada["municipios"] == {}
        assert entrada["total"]["casos"] == 0 and entrada["total"]["precision"] is None
    assert NO_FIELD_CASES in capsys.readouterr().out.splitlines()

    # Directorio que existe pero vacío: lo mismo.
    escena.campo.mkdir()
    salida2 = tmp_path / "vacio.json"
    assert escena.medir(salida=salida2) == 0
    assert _informe(salida2)["campo"] == campo


def test_ca8_calibrar_mide_con_sus_piezas_con_indicio(tmp_path: Path) -> None:
    """Dado `calibrar-parcela-franja`, entonces su informe incluye el mismo bloque `campo`
    calculado con sus piezas con indicio (no con los candidatos), con el mismo criterio de
    emparejamiento."""
    casos = escribir_casos(tmp_path / "validacion")
    senal = tmp_path / "senal"
    escribir_senal(senal)
    referencia = tmp_path / "candidatos"
    escribir_candidatos(referencia)
    publicado = tmp_path / "site"
    escribir_publicado(publicado)
    campo = tmp_path / "campo"
    # Indicio sobre la pieza con indicio; candidatos: `acierto` (sobre la pieza) y `lejano`
    # (donde la franja no tiene pieza con indicio aunque sí haya un candidato).
    escribir_campo(campo, fichero([caso_indicio(EJE_COLMENAR), *casos_candidatos(referencia)]))
    salida = tmp_path / "parcela_franja.json"
    assert calibrar(casos, senal, salida, *opciones_campo(campo, publicado, referencia)) == 0
    bloque = _informe(salida)["campo"]
    assert bloque["aviso"] == FIELD_CASE_CIRCULARITY
    assert bloque["criterio_casamiento"] == {
        "identificador": MATCH_CRITERION_V1.identifier,
        "version": MATCH_CRITERION_V1.version,
    }
    indicios = bloque["colecciones"]["indicios"]["municipios"][INE]
    candidatos = bloque["colecciones"]["candidatos"]["municipios"][INE]
    assert indicios["verdaderos_positivos"] == 1
    assert (candidatos["verdaderos_positivos"], candidatos["ya_no_senalado"]) == (1, 1)


def test_ca9_doce_casos_y_uno_mas() -> None:
    """[caso no trivial] Dado un municipio con 12 casos de una colección: 6 positivos señalados
    hoy, 3 negativos señalados hoy, 1 negativo que el método ya no señala, 1 positivo que el
    método ya no señala y 1 caso con huella cambiada, entonces evaluables = 9 (menos de 10: «no
    hay casos suficientes»), `ya_no_senalado` = 2 y `caso_caducado` = 1; con un positivo más
    señalado, entonces cifra 7/10 = 70 %."""
    doce = _bloque(_ca9(False))["colecciones"]["indicios"]["municipios"][INE]
    assert doce["casos"] == 12
    assert doce["evaluables"] == 9
    assert doce["nota"] == NOT_ENOUGH_FIELD_CASES and doce["precision"] is None
    assert (doce["ya_no_senalado"], doce["caso_caducado"]) == (2, 1)
    trece = _bloque(_ca9(True))["colecciones"]["indicios"]["municipios"][INE]
    assert (trece["verdaderos_positivos"], trece["evaluables"], trece["precision"]) == (
        7,
        10,
        0.7,
    )


@pytest.mark.integration
def test_ca10_ficheros_reales_de_main_sin_ficheros_de_campo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[integración] Dados los ficheros reales de `main`, `medir-candidatos` corre sin error
    aunque no haya ficheros de campo."""
    monkeypatch.chdir(REPO)
    salida = tmp_path / "medicion.json"
    args = main._build_parser().parse_args(
        ["medir-candidatos", "--sin-red", "--salida", str(salida)]
    )
    assert args.func(args) == 0
    campo = _informe(salida)["campo"]
    assert campo["aviso"] == FIELD_CASE_CIRCULARITY
    if not any((REPO / "curated" / "validacion" / "campo").glob("*.json")):
        assert campo["nota"] == NO_FIELD_CASES


def test_ca11_referencia_frente_a_metodo_medido(tmp_path: Path) -> None:
    """Dado un caso cuyo elemento sigue en la referencia con la misma huella, cuando se mide un
    `--entrada` distinto (umbrales nuevos) que ya no tiene un candidato a menos de 30 m de la
    mitad de su tramo, entonces cuenta como `ya_no_senalado`, no como `caso_caducado`. Con
    `--entrada` igual a la referencia, un caso de `candidatos` vigente siempre sale señalado."""
    escena = _Escena(tmp_path)
    vacia = tmp_path / "umbrales-nuevos"
    vacia.mkdir()
    salida = tmp_path / "nuevos.json"
    assert escena.medir(entrada=vacia, salida=salida) == 0
    nuevos = _informe(salida)["campo"]["colecciones"]["candidatos"]["total"]
    assert (nuevos["ya_no_senalado"], nuevos["caso_caducado"]) == (2, 0)

    assert escena.medir() == 0
    mismos = _informe(escena.salida)["campo"]["colecciones"]["candidatos"]["total"]
    assert (mismos["ya_no_senalado"], mismos["caso_caducado"]) == (0, 0)
    assert (mismos["verdaderos_positivos"], mismos["falsos_positivos"]) == (1, 1)


def test_ca12_colecciones_por_separado(tmp_path: Path) -> None:
    """Dadas las dos colecciones, entonces el informe da sus cifras por separado (`indicios` y
    `candidatos`) y nunca una precisión que mezcle las dos."""
    escena = _Escena(tmp_path)
    assert escena.medir() == 0
    campo = _informe(escena.salida)["campo"]
    assert list(campo["colecciones"]) == ["indicios", "candidatos"]
    assert "precision" not in campo and "total" not in campo
    assert campo["colecciones"]["indicios"]["total"]["casos"] == 1
    assert campo["colecciones"]["candidatos"]["total"]["casos"] == 2


def test_ca13_multilinea_ponderada_por_longitud() -> None:
    """Dado un caso cuya geometría tiene varias líneas, entonces la fracción cubierta se
    pondera por la longitud de cada línea (una línea larga cubierta y una corta sin cubrir
    casan; al revés, no)."""
    larga = ((460000.0, 4436000.0), (460090.0, 4436000.0))
    corta = ((470000.0, 4436000.0), (470010.0, 4436000.0))
    geometria = MultiLineGeometry((larga, corta), 25830)
    c = caso(1, geometria=geometria)
    sobre_larga = EvaluableCandidate("1" * 16, INE, MultiLineGeometry((larga,), 25830))
    sobre_corta = EvaluableCandidate("2" * 16, INE, MultiLineGeometry((corta,), 25830))
    assert case_overlap_fraction(geometria, sobre_larga.shape, 30.0, SAMPLE_STEP_M) == (
        pytest.approx(0.9)
    )
    assert is_flagged(c, [sobre_larga], MATCH_CRITERION_V1, INE)
    assert not is_flagged(c, [sobre_corta], MATCH_CRITERION_V1, INE)


def test_ca14_publicar_candidatos_lee_igual_con_el_bloque_campo(tmp_path: Path) -> None:
    """Dado un `medicion.json` con el bloque `campo`, entonces `publicar-candidatos` lo sigue
    leyendo igual (el lector ignora claves nuevas)."""
    escena = _Escena(tmp_path)
    assert escena.medir() == 0
    informe = _informe(escena.salida)
    assert "campo" in informe
    sin_campo = {k: v for k, v in informe.items() if k != "campo"}
    assert parse_measurement(informe) == parse_measurement(sin_campo)
