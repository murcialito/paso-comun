"""Historia #468 — convergencia de parcela en la franja (Catastro y SIGPAC) en el paquete de
evidencia del backoffice (`paquete@2`; enmienda del ADR 0080).

Todo sintético y sin red, sobre la fixture de #393 (`tests/fixtures/backoffice/`): `dos_partes`
(pieza `VP-BO-1`: indicio en las dos fuentes → convergente), `simple` (`VP-BO-4`: solo Catastro),
`sin_prioridad` (`VP-BO-3`: Catastro sin datos) y `catastro` (sin pieza de vía pecuaria). CA8 es
`pendiente-local`: lo pasa el fundador con sus datos reales.
"""

import argparse
import copy
import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.evidence_package import (
    NO_DISCREPANCY_REPORT,
    NO_LIVESTOCK_PIECES,
    PACKAGE_KEYS,
    STRIP_PARCELS_PACKAGE_NOTICE,
    STRIP_PARCELS_PACKAGE_TITLE,
    _Block,
    _Obj,
    package_document_problems,
)
from parcel_intel.domain.strip_parcel_sources import Coincidence, SourceValue
from tests.fixtures.backoffice import generar as base
from tests.fixtures.backoffice.ayudantes import FIXTURE, load, options, run
from tests.infra.nodo_revision import (
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
INE = base.INE
FIXTURE_FICHA = REPO / "tests" / "fixtures" / "backoffice_ficha"
FORBIDDEN_KEYS = {
    "geometria",
    "usos",
    "id_recinto",
    "referencia_catastral",
    "numero_parcelas",
    "parcelas_no_camino",
    "piece_id",
    "trail_id",
}


def _candidate_id(role: str) -> str:
    return base.candidates()[role].candidate_id


def _generate(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, **overrides: Path
) -> tuple[int, str, Path]:
    code, _, err = run(capsys, tmp_path, **overrides)
    return code, err, tmp_path / "paquetes" / INE


def _block(directory: Path, role: str) -> dict[str, Any]:
    block = load(directory / f"{_candidate_id(role)}.json")["parcelas_franja"]
    assert isinstance(block, dict)
    return block


def _walk_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _walk_keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _walk_keys(v)}
    return set()


def test_ca1_bloque_convergente_sin_geometria_ni_identificadores(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un candidato cuyo registro base toca una pieza con `indicio` en #443 y en #241,
    cuando se construye el paquete, entonces el bloque `parcelas_franja` lleva `estado`
    `con_datos`, `coincidencia` `convergente` y esa pieza con `coincidencia` `convergente`. No
    lleva geometría, usos SIGPAC, identificadores de recinto o de parcela, referencias
    catastrales ni número de parcelas. La lista blanca de `PACKAGE_KEYS` y
    `package_document_problems` rechazan un paquete con cualquiera de ellos (test con un
    paquete hostil)."""
    code, err, directory = _generate(capsys, tmp_path)
    assert code == 0, err
    block = _block(directory, "dos_partes")
    assert block["estado"] == "con_datos"
    assert block["coincidencia"] == "convergente"
    assert block["titulo"] == STRIP_PARCELS_PACKAGE_TITLE
    assert block["aviso"] == STRIP_PARCELS_PACKAGE_NOTICE
    [piece] = block["piezas"]
    assert piece["coincidencia"] == "convergente"
    assert piece["codigo_via"] == base.trail_code("VP-BO-1")
    assert piece["catastro"]["valor"] == "indicio" and piece["sigpac"]["valor"] == "indicio"
    assert piece["catastro"]["fraccion_nucleo"] == 0.4
    assert piece["sigpac"]["fraccion_agricola"] == 0.6
    assert not _walk_keys(block) & FORBIDDEN_KEYS
    text = json.dumps(block)
    assert "VP-BO-1" not in text  # el id de pieza no sale, solo el CD_VP
    assert block["procedencia_catastro"][0]["cita"] == "Dirección General del Catastro, 26/11/2026"
    assert block["procedencia_sigpac"][0]["fuente"] == "sigpac"
    # El paquete entero pasa la última barrera.
    document = load(directory / f"{_candidate_id('dos_partes')}.json")
    assert package_document_problems(document, "paquete") == ()
    # Paquete hostil: cualquier clave de más, o una referencia catastral, se rechaza.
    for extra in (
        {"geometria": {"type": "Point", "coordinates": [0, 0]}},
        {"usos": [{"codigo": "TA"}]},
        {"id_recinto": "1"},
        {"numero_parcelas": 3},
    ):
        hostile = copy.deepcopy(document)
        hostile["parcelas_franja"]["piezas"][0].update(extra)  # type: ignore[index]
        assert package_document_problems(hostile, "paquete"), extra
    hostile = copy.deepcopy(document)
    hostile["parcelas_franja"]["piezas"][0]["via"] = "9872023VH5797S0001WX"  # type: ignore[index]
    assert any("referencia catastral" in p for p in package_document_problems(hostile, "paquete"))
    hostile = copy.deepcopy(document)
    hostile["parcelas_franja"]["piezas"][0]["catastro"]["geometria"] = {}  # type: ignore[index]
    assert package_document_problems(hostile, "paquete")
    schema = PACKAGE_KEYS
    assert isinstance(schema, _Obj) and isinstance(schema.fields["parcelas_franja"], _Block)


def test_ca2_sin_piezas_y_sin_informe_sin_datos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado un candidato sin piezas `via`, entonces `parcelas_franja` es
    `{"estado": "sin_datos", "motivo": NO_LIVESTOCK_PIECES}`. Sin informe de discrepancias,
    sale `sin_datos` con el mismo motivo que el bloque `discrepancias`."""
    code, err, directory = _generate(capsys, tmp_path)
    assert code == 0, err
    assert _block(directory, "catastro") == {
        "estado": "sin_datos",
        "motivo": NO_LIVESTOCK_PIECES,
    }
    other = tmp_path / "otro"
    other.mkdir()
    code, _, err = run(capsys, other, discrepancias=other / "no_existe")
    assert code == 0, err
    for role in ("dos_partes", "catastro"):
        document = load(other / "paquetes" / INE / f"{_candidate_id(role)}.json")
        assert document["parcelas_franja"] == document["discrepancias"]
        assert document["parcelas_franja"] == {
            "estado": "sin_datos",
            "motivo": NO_DISCREPANCY_REPORT,
        }


def test_ca3_pieza_sin_datos_o_sin_fichero_es_sin_cobertura(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dada una pieza `sin_datos` en #443 o sin fichero de #443, entonces la lectura de
    Catastro de la pieza es `valor` `sin_cobertura` con su motivo, nunca `sin_indicio`. Sin
    fichero de #241, la lectura de SIGPAC es `sin_cobertura` y la coincidencia,
    `no_comparable`."""
    code, err, directory = _generate(capsys, tmp_path)
    assert code == 0, err
    [piece] = _block(directory, "sin_prioridad")["piezas"]
    assert piece["catastro"]["valor"] == "sin_cobertura" and piece["catastro"]["motivo"]
    assert piece["coincidencia"] == "no_comparable"
    # Sin ningún fichero de #443 ni de #241.
    empty = tmp_path / "sin_ficheros"
    empty.mkdir()
    sub = tmp_path / "b"
    sub.mkdir()
    code, _, err = run(capsys, sub, parcela_franja=empty, ocupacion=empty)
    assert code == 0, err
    for role in ("dos_partes", "simple", "sin_prioridad"):
        block = _block(sub / "paquetes" / INE, role)
        [piece] = block["piezas"]
        for source in ("catastro", "sigpac"):
            assert piece[source]["valor"] == "sin_cobertura", (role, source)
            assert piece[source]["motivo"]
        assert piece["coincidencia"] == "no_comparable"
        assert block["coincidencia"] == "no_convergente"
        assert block["metodo_catastro"] is None and block["metodo_sigpac"] is None
        assert block["procedencia_catastro"] == [] and block["procedencia_sigpac"] == []
    # Solo sin fichero de #241: Catastro sigue leyéndose.
    only = tmp_path / "c"
    only.mkdir()
    code, _, err = run(capsys, only, ocupacion=empty)
    assert code == 0, err
    [piece] = _block(only / "paquetes" / INE, "dos_partes")["piezas"]
    assert piece["catastro"]["valor"] == "indicio"
    assert piece["sigpac"]["valor"] == "sin_cobertura"
    assert piece["coincidencia"] == "no_comparable"


def test_ca4_fichero_no_valido_falla_el_municipio_sin_tocar_lo_anterior(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado un fichero de #443 o #241 no válido o que no casa con la capa, entonces stderr
    dice `FALLO <ine>: parcelas en la franja: <motivo>` (sin ids, nombres ni rutas). Ese
    municipio no se escribe y su directorio anterior queda intacto, el lote sigue y el comando
    sale con 1."""
    code, err, directory = _generate(capsys, tmp_path)
    assert code == 0, err
    before = {p.name: p.read_bytes() for p in sorted(directory.glob("*.json"))}
    for option, text in (
        ("parcela_franja", "no es json"),
        ("ocupacion", "{}"),
    ):
        broken = tmp_path / f"roto_{option}"
        broken.mkdir()
        (broken / f"{INE}.geojson").write_text(text, encoding="utf-8")
        argv = ["--municipio", "28044"]
        code, _, err = run(capsys, tmp_path, *argv, **{option: broken})
        assert code == 1
        assert f"FALLO {INE}: parcelas en la franja: " in err, err
        assert "28044: sin candidatos" not in err  # el lote sigue; sale por stdout
        for forbidden in ("VP-BO", "CD-BO", "Vereda", str(broken), str(tmp_path)):
            assert forbidden not in err
        assert {p.name: p.read_bytes() for p in sorted(directory.glob("*.json"))} == before
    # Un fichero que no casa con la capa (otra pieza): también falla.
    mismatch = tmp_path / "no_casa"
    mismatch.mkdir()
    document = json.loads((FIXTURE / "parcela_franja" / f"{INE}.geojson").read_text("utf-8"))
    document["features"] = document["features"][:2]
    (mismatch / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    code, _, err = run(capsys, tmp_path, parcela_franja=mismatch)
    assert code == 1 and f"FALLO {INE}: parcelas en la franja: " in err
    assert {p.name: p.read_bytes() for p in sorted(directory.glob("*.json"))} == before


def _js(expression: str) -> Any:
    return node_eval_json(
        "import * as config from './public/js/config.js';\n"
        "import * as paquete from './public/js/paquete.js';\n"
        f"process.stdout.write(JSON.stringify({expression}));"
    )


def test_ca5_paquete_2_y_ficha(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA5. El paquete y el índice llevan `paquete@2`. En la ficha, `ESQUEMA_PAQUETE` es
    `paquete@2` y `SECCIONES` incluye `parcelas_franja` justo después de `convergencia` (el
    test que cruza `SECCIONES` con `PACKAGE_KEYS` sigue en verde). La ficha pinta una fila por
    pieza con la vía, el valor, la confianza de cada fuente y la coincidencia, y el aviso del
    bloque. Un paquete `paquete@1` se rechaza con el mensaje fijo de esquema que ya existe. Hay
    tests `node --test` lanzados desde pytest."""
    code, err, directory = _generate(capsys, tmp_path)
    assert code == 0, err
    for role in ("dos_partes", "catastro"):
        assert load(directory / f"{_candidate_id(role)}.json")["esquema"] == "paquete@2"
    # El índice conserva su propio esquema (su forma no cambia), con la huella de cada candidato.
    index = load(directory / "indice.json")
    assert index["esquema"] == "indice_paquetes@1"
    assert package_document_problems(index, "indice") == ()
    assert _js("paquete.ESQUEMA_PAQUETE") == "paquete@2"
    sections = _js("paquete.SECCIONES")
    assert sections.index("parcelas_franja") == sections.index("convergencia") + 1
    schema = PACKAGE_KEYS
    assert isinstance(schema, _Obj)
    cabecera = _js("paquete.CABECERA")
    opcionales = _js("paquete.CLAVES_OPCIONALES_PAQUETE")  # #840, ADR 0158
    assert set(sections) | set(cabecera) | set(opcionales) == set(schema.fields)
    # Los rótulos de la ficha cubren los valores y coincidencias del dominio.
    valores = _js("Object.keys(config.TEXTOS.franja.valores)")
    assert sorted(valores) == sorted(get_args(SourceValue))
    coincidencias = _js("Object.keys(config.TEXTOS.franja.coincidencias)")
    assert sorted(coincidencias) == sorted([*get_args(Coincidence), "no_convergente"])
    names = written_case_names(5, historia=468)
    assert len(names) >= 5
    result = assert_node_tests_pass("^H468 CA5:", len(names))
    assert not [n for n in names if n not in set(result.passed)]


def test_ca5_las_fixtures_de_la_ficha_llevan_paquete_2_con_un_convergente_y_un_sin_datos() -> None:
    """CA5 (fixtures). `tests/fixtures/backoffice_ficha/` se regenera con su `generar.py`, con un
    candidato `convergente` y otro `sin_datos`."""
    estados = set()
    for conjunto in ("completa", "faltan"):
        for path in sorted((FIXTURE_FICHA / conjunto / INE).glob("*.json")):
            document = load(path)
            if path.name == "indice.json":
                continue
            assert document["esquema"] == "paquete@2"
            assert package_document_problems(document, "paquete") == ()
            block = document["parcelas_franja"]
            assert isinstance(block, dict)
            estados.add((conjunto, block["estado"], block.get("coincidencia")))
    assert ("completa", "con_datos", "convergente") in estados
    assert ("completa", "sin_datos", None) in estados


def test_ca6_reproducible_y_revision_ciega(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. Dadas las mismas entradas, entonces los paquetes son idénticos byte a byte. Sin red
    ni reloj. La revisión sigue siendo ciega: no se lee ningún fichero de revisiones."""
    poisoned = tmp_path / "curated" / INE
    poisoned.mkdir(parents=True)
    for name in ("revision.json", "revisoras.json", "inventario.json"):
        (poisoned / name).write_text("no es json: si se lee, falla", encoding="utf-8")
    (poisoned / "revisiones").mkdir()
    (poisoned / "revisiones" / "alguien.json").write_text("{", encoding="utf-8")
    first = tmp_path / "uno"
    second = tmp_path / "dos"
    first.mkdir()
    second.mkdir()
    for target in (first, second):
        code, _, err = run(capsys, target, curated=tmp_path / "curated")
        assert code == 0, err
    a = {p.name: p.read_bytes() for p in sorted((first / "paquetes" / INE).glob("*.json"))}
    b = {p.name: p.read_bytes() for p in sorted((second / "paquetes" / INE).glob("*.json"))}
    assert a == b and len(a) == 5


def test_ca7_opciones_con_su_valor_por_defecto_y_documentadas() -> None:
    """CA7. `paquete-evidencia` acepta `--parcela-franja` (por defecto
    `data/derived/parcela_franja/interno`) y `--ocupacion` (por defecto
    `data/derived/ocupacion/interno`). Todos los tests y ayudantes que invocan el comando
    (`grep -rn "paquete-evidencia\\|_build_evidence_packages" tests`) pasan directorios
    explícitos de la fixture o de `tmp_path` (lección de #315)."""
    parser = cli._build_parser()
    args = parser.parse_args(["paquete-evidencia", "--municipio", INE])
    assert args.parcela_franja == Path("data/derived/parcela_franja/interno")
    assert args.ocupacion == Path("data/derived/ocupacion/interno")
    subparsers = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    parser_options = {
        o
        for a in subparsers.choices["paquete-evidencia"]._actions
        for o in a.option_strings
        if o.startswith("--") and o != "--help"
    }
    assert {"--parcela-franja", "--ocupacion"} <= parser_options
    # El ayudante de los tests da una ruta explícita a cada opción, también a las dos nuevas.
    paths = options(Path("/tmp/no_existe_468"))
    assert paths["--parcela-franja"] == FIXTURE / "parcela_franja"
    assert paths["--ocupacion"] == FIXTURE / "ocupacion"
    assert {o for o in parser_options if o != "--municipio" and o != "--ambito"} == set(paths)
    claude = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    line = next(
        entry
        for entry in claude.splitlines()
        if entry.startswith("uv run python -m parcel_intel.cli.main paquete-evidencia")
    )
    assert "--parcela-franja" in line and "--ocupacion" in line
    assert re.search(r"paquete@2", claude)


def test_ca8_pendiente_local_recuento_con_datos_reales() -> None:
    """CA8. [integración, `pendiente-local`] El fundador ejecuta en local `parcela-en-franja
    --ambito`, `ocupacion-franja --ambito` y `paquete-evidencia --municipio 28043`, y pega en la
    issue el recuento de candidatos por `coincidencia` del tramo y de piezas por `coincidencia`.
    Solo recuentos: ni ids ni nombres."""
    pytest.skip(
        "pendiente-local: lo pasa el fundador con sus datos reales de 28043 y anota solo los "
        "recuentos en la issue (Catastro rechaza las conexiones desde Actions)"
    )


def test_la_fixture_versionada_es_la_que_genera_su_modulo() -> None:
    """Lección de #295: lo versionado en `tests/fixtures/backoffice/` (con las dos señales de
    franja) es lo que da `generar.py`."""
    texts = base.texts()
    assert Path("parcela_franja") / f"{INE}.geojson" in texts
    assert Path("ocupacion") / f"{INE}.geojson" in texts
    for relative, text in texts.items():
        assert (FIXTURE / relative).read_text(encoding="utf-8") == text, relative
