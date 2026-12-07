"""Historia #658 — `importar-campo`: importar a `curated/campo/` las comprobaciones de campo del
backoffice (`exportacion_campo@1`, #656; formato `campo@1`, #655; ADR 0123 §6; patrón de #418 y
#566).

Todo por la CLI, con `--curated`, `--publicado` y `--entrada-candidatos` en `tmp_path` o en las
fixtures (lección de #315: nunca los valores por defecto), sin red (`no_network`) y sin las
variables de la guarda de entorno (lección de #295). La exportación sale del propio Worker
(`escenarios-exportacion-campo.mjs`) sobre la fixture SINTÉTICA de #563 y los candidatos de #168.
Nunca se crea `curated/campo/` con datos reales.
"""

import argparse
import copy
import hashlib
import json
import os
import re
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.cli import main as cli
from parcel_intel.domain.archive_citation import _COMPANY_RE, _EMAIL_RE, archive_text_problem
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.evidence_package import TAX_ID_RE
from parcel_intel.domain.field_check import (
    FIELD_NOTE_MARKERS,
    MAX_FIELD_NOTE,
    MONTH_RE,
    PHOTO_NAME_RE,
)
from parcel_intel.domain.field_check_import import FIELD_NOT_EXPORTED_REASONS
from parcel_intel.domain.public_card import banned_words_in
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import ID_A, ID_B, INE, fingerprint_of, reviewables
from tests.infra.nodo_revision import WORKER, node_eval_json, run_node_script
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES_DIR = ROOT / "tests/fixtures/candidatos_revision/candidatos"
A, B, T = "revisora-a", "revisora-b", "murcialito"
SENTINEL = "CENTINELA658"
GHOST = "00000000000000ff"


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _candidate() -> Any:
    return candidatos.candidates()["aprobado"]


@cache
def _worker() -> dict[str, Any]:
    items = {i.tramo_id: i for i in reviewables()}
    argument = {
        "indicios": [
            {"id": t, "indicio": items[t].indicio, "sha": fingerprint_of(t)} for t in (ID_A, ID_B)
        ],
        "candidatos": [
            {"id": _candidate().candidate_id, "sha": candidate_fingerprint(_candidate())}
        ],
        "alias": {"a": A, "b": B, "t": T},
    }
    result: dict[str, Any] = json.loads(
        run_node_script(WORKER / "test" / "escenarios-exportacion-campo.mjs", json.dumps(argument))
    )
    return result


def _export() -> dict[str, Any]:
    return copy.deepcopy(_worker()["exportacion"])


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def _digest(directory: Path) -> str:
    sha = hashlib.sha256()
    for name, data in _tree(directory).items():
        sha.update(name.encode() + b"\0" + data + b"\0")
    return sha.hexdigest()


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _setup(tmp_path: Path) -> Path:
    write_published(tmp_path / "pub")
    return tmp_path / "curated" / "campo"


def _argv(
    tmp_path: Path,
    curated: Path,
    *entries: Path,
    municipios: tuple[str, ...] = (INE,),
    extra: tuple[str, ...] = (),
    candidates: Path = CANDIDATES_DIR,
) -> list[str]:
    argv = ["importar-campo"]
    for code in municipios:
        argv += ["--municipio", code]
    for entry in entries:
        argv += ["--entrada", str(entry)]
    argv += [
        "--curated",
        str(curated),
        "--publicado",
        str(tmp_path / "pub"),
        "--entrada-candidatos",
        str(candidates),
        *extra,
    ]
    return argv


def _run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, curated: Path, *entries: Path, **kw: Any
) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(
        _argv(tmp_path, curated, *entries, **kw)
    )
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _entry(tmp_path: Path, document: object | None = None, name: str = "export.json") -> Path:
    return _write(tmp_path / "raw" / name, document if document is not None else _export())


def _shift(export: dict[str, Any], seconds: int, mutate: Callable[[dict[str, Any]], None]) -> None:
    """Mueve `registrado_en` de los registros de `A` sobre indicios (y `exportado_en` para que
    siga delante) a partir de los instantes del propio fichero (lección de #566)."""
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    for record in export["registros"]:
        if record["revisora"] == A and record["coleccion"] == "indicios":
            moved = datetime.strptime(record["registrado_en"], fmt) + timedelta(seconds=seconds)
            record["registrado_en"] = moved.strftime(fmt)
            mutate(record)
    top = datetime.strptime(export["exportado_en"], fmt) + timedelta(hours=1)
    export["exportado_en"] = top.strftime(fmt)


def _reviewer_checks(curated: Path, alias: str) -> list[dict[str, Any]]:
    document = json.loads((curated / INE / f"{alias}.json").read_text("utf-8"))
    checks: list[dict[str, Any]] = document["comprobaciones"]
    return checks


# --- CA1 ----------------------------------------------------------------------------------------


def test_ca1_escribe_solo_los_ficheros_por_revisora_sin_nota_ni_fotos_ni_dia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un fichero `exportacion_campo@1` válido, cuando el fundador ejecuta
    `importar-campo --municipio <ine> --entrada <fichero>`, entonces escribe solo
    `curated/campo/<ine>/<alias>.json` (formato `campo@1`) con `registrado_en` = el exportado con
    `+00:00`, `indicio` tomado de la feature publicada actual y sin `nota`, `fotos`, nombres de
    foto ni `comprobado_en`."""
    curated = _setup(tmp_path)
    export = _export()
    entry = _entry(tmp_path)
    before = _tree(tmp_path)
    code, out, err = _run(capsys, tmp_path, curated, entry)
    assert (code, err) == (0, ""), out
    written = {p for p in _tree(tmp_path) if p not in before}
    assert written == {
        f"curated/campo/{INE}",
        f"curated/campo/{INE}/{A}.json",
        f"curated/campo/{INE}/{B}.json",
        "curated",
        "curated/campo",
    }
    assert {p: d for p, d in _tree(tmp_path).items() if p in before} == before
    items = {i.tramo_id: i for i in reviewables()}
    exported = {(r["revisora"], r["coleccion"], r["id"]): r for r in export["registros"]}
    for alias in (A, B):
        document = json.loads((curated / INE / f"{alias}.json").read_text("utf-8"))
        assert list(document) == ["formato", "municipio", "comprobaciones"]
        assert (document["formato"], document["municipio"]) == ("campo@1", INE)
        for check in document["comprobaciones"]:
            source = exported[(alias, check["coleccion"], check["id"])]
            assert check["registrado_en"] == source["registrado_en"].replace("Z", "+00:00")
            assert check["registrado_por"] == alias
            assert check["huella_sha256"] == source["huella"]
            assert (check["resultado"], check["mes"]) == (source["resultado"], source["mes"])
            assert check["registro_id"] == source["registro_id"]
            if check["coleccion"] == "indicios":
                assert check["indicio"] == items[check["id"]].indicio
            else:
                assert "indicio" not in check
    text = "".join((curated / INE / f"{a}.json").read_text("utf-8") for a in (A, B))
    for forbidden in ('"nota"', '"fotos"', '"comprobado_en"', "valla", "Portillo"):
        assert forbidden not in text
    assert not (curated / ".campo-importando").exists()
    assert not (curated / ".campo-anterior").exists()
    assert len(CuratedFieldCheckFiles(curated).checks(INE).checks) == 4
    # El registro privado sí guardó nota y fotos: lo que no sale es solo del Worker.
    assert any("nota" in d and "fotos" in d for d in _worker()["documentos"])


def test_ca1_todo_o_nada_con_vuelta_atras_y_zonas_temporales_borradas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Todo o nada por municipio con sustitución del directorio `<ine>/` y vuelta atrás
    (lección de #418; `.campo-importando/` se borra siempre; un `.campo-anterior/` sin destino es
    fallo que pide devolverlo a mano)."""
    curated = _setup(tmp_path)
    entry = _entry(tmp_path)
    assert _run(capsys, tmp_path, curated, entry)[0] == 0
    first = _digest(curated)
    # Una revisora más en el mismo municipio, luego un segundo `os.replace` que falla.
    other = _export()
    _shift(other, 60, lambda r: r.update(resultado="no_comprobable"))
    entry2 = _entry(tmp_path, other, "export2.json")
    real = os.replace
    calls: list[int] = []

    def flaky(src: Any, dst: Any) -> None:
        calls.append(1)
        if len(calls) == 2:
            raise OSError("fallo simulado")
        real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    code, _out, err = _run(capsys, tmp_path, curated, entry2)
    # Solo `os.replace`: `undo()` devolvería también `CI`/`GITHUB_ACTIONS` y saltaría la guarda.
    monkeypatch.setattr(os, "replace", real)
    assert code == 1 and "no se pudo escribir" in err
    assert _digest(curated) == first
    assert not (curated / ".campo-importando").exists()
    # `.campo-anterior/` sin su destino: se niega y pide devolverlo a mano.
    (curated / ".campo-anterior").mkdir()
    os.replace(curated / INE, curated / ".campo-anterior" / INE)
    code, _out, err = _run(capsys, tmp_path, curated, entry2)
    assert code == 1 and "devuélvelo a mano" in err
    assert not (curated / INE).exists()


# --- CA2 ----------------------------------------------------------------------------------------


def _bad(name: str, value: object, where: str = "record") -> Callable[[dict[str, Any]], None]:
    def mutate(export: dict[str, Any]) -> None:
        target = export["registros"][0] if where == "record" else export
        target[name] = value

    return mutate


def _without_indicio(export: dict[str, Any]) -> None:
    del next(r for r in export["registros"] if r["coleccion"] == "indicios")["indicio"]


def _candidate_with_indicio(export: dict[str, Any]) -> None:
    next(r for r in export["registros"] if r["coleccion"] == "candidatos")["indicio"] = ID_A


def _duplicate(export: dict[str, Any]) -> None:
    export["registros"].append(copy.deepcopy(export["registros"][0]))
    export["resumen"]["registros_exportados"] += 1
    export["resumen"]["registros_leidos"] += 1


def _summary_off(export: dict[str, Any]) -> None:
    export["resumen"]["registros_exportados"] += 1


CASOS_RECHAZADOS: dict[str, Callable[[dict[str, Any]], None]] = {
    "clave_nota": _bad("nota", SENTINEL),
    "clave_fotos": _bad("fotos", [SENTINEL + ".jpg"]),
    "clave_comprobado_en": _bad("comprobado_en", "2027-01-14T12:00:00+01:00"),
    "arroba_en_valor": _bad("revisora", f"{SENTINEL}@ejemplo"),
    "referencia_catastral": _bad("revisora", "99999A00109101"),
    "dni": _bad("revisora", "12345678Z"),
    "correo": _bad("revisora", f"{SENTINEL}@ejemplo.org"),
    "sociedad": _bad("revisora", f"{SENTINEL} S.L."),
    "resultado_fuera_de_lista": _bad("resultado", SENTINEL),
    "mes_sin_forma": _bad("mes", "2026-13"),
    "instante_con_zona": _bad("registrado_en", "2027-01-14T12:00:00+01:00"),
    "instante_sin_z": _bad("registrado_en", "2027-01-14T12:00:00"),
    "id_sin_forma": _bad("id", "XYZ"),
    "indicio_ausente": _without_indicio,
    "indicio_en_candidato": _candidate_with_indicio,
    "registro_repetido": _duplicate,
    "resumen_no_cuadra": _summary_off,
    "esquema_otro": _bad("esquema", "exportacion_campo@2", "top"),
    "clave_de_mas_en_la_cabecera": _bad("nota", SENTINEL, "top"),
}


@pytest.mark.parametrize("name", sorted(CASOS_RECHAZADOS))
def test_ca2_entrada_no_valida_falla_sin_escribir_ni_repetir_valores(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dada una entrada con claves fuera de la lista cerrada (también `nota`, `fotos`,
    `comprobado_en`), una `@` fuera del valor de `esquema`, una forma de referencia catastral,
    DNI/NIE/NIF, correo o sociedad en cualquier cadena, un resultado fuera de lista, un mes sin
    forma, un instante que no es `AAAA-MM-DDTHH:MM:SSZ`, un `id` sin la forma de su colección,
    `indicio` ausente en indicios o presente en candidatos, dos registros del mismo (revisora,
    colección, id) o un `resumen` que no cuadra, entonces falla sin escribir nada y sin repetir
    valores."""
    curated = _setup(tmp_path)
    export = _export()
    CASOS_RECHAZADOS[name](export)
    entry = _entry(tmp_path, export)
    code, out, err = _run(capsys, tmp_path, curated, entry)
    assert code == 1 and out == "", name
    assert not curated.exists()
    for value in (SENTINEL, "99999A00109101", "12345678Z", "2026-13", "XYZ", "ejemplo"):
        assert value not in err, (name, value)
    assert "FALLO entrada 1" in err


def test_ca2_tamano_utf8_claves_duplicadas_y_municipio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dada una entrada con más de 2.000.000 bytes, no UTF-8, claves duplicadas o un
    municipio que no casa, entonces falla sin escribir nada."""
    curated = _setup(tmp_path)
    raw = tmp_path / "raw"
    raw.mkdir()
    good = json.dumps(_export())
    cases = {
        "grande": (good + " " * 2_000_001).encode(),
        "no_utf8": good.encode() + b"\xff\xfe",
        "duplicada": good.replace('"municipio"', '"municipio": "28043", "municipio"', 1).encode(),
    }
    for name, data in cases.items():
        path = raw / f"{name}.json"
        path.write_bytes(data)
        code, out, err = _run(capsys, tmp_path, curated, path)
        assert code == 1 and out == "" and "FALLO entrada 1" in err, name
        assert not curated.exists(), name
    other = _export()
    other["municipio"] = "28001"
    code, out, err = _run(capsys, tmp_path, curated, _entry(tmp_path, other, "otro.json"))
    assert code == 1 and "municipio no coincide con --municipio" in err
    assert not curated.exists()


# --- CA3 ----------------------------------------------------------------------------------------


def test_ca3_huella_que_no_es_la_actual_o_elemento_que_ya_no_esta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un registro cuya huella no es la actual (`indicio_fingerprint` del fichero
    publicado de hoy; `candidate_fingerprint` del fichero interno) o cuyo elemento ya no está,
    entonces falla el municipio nombrando las parejas (colección, id) ordenadas, sin huellas, y
    pide «vuelve a armar el backoffice, registrar y exportar»."""
    curated = _setup(tmp_path)
    export = _export()
    stale = []
    for record in export["registros"]:
        if record["coleccion"] == "candidatos" or record["id"] == ID_B:
            stale.append(record["huella"])
            record["huella"] = "f" * 64
    ghost = copy.deepcopy(next(r for r in export["registros"] if r["id"] == ID_A))
    ghost["id"] = GHOST
    export["registros"].append(ghost)
    export["resumen"]["registros_exportados"] += 1
    export["resumen"]["registros_leidos"] += 1
    code, out, err = _run(capsys, tmp_path, curated, _entry(tmp_path, export))
    assert code == 1 and out == ""
    candidate_id = _candidate().candidate_id
    assert (
        f"huella distinta de la actual: candidatos/{candidate_id}, indicios/{ID_B}; "
        f"elementos que ya no están: indicios/{GHOST}; "
        "vuelve a armar el backoffice, registrar y exportar"
    ) in err
    assert "f" * 64 not in err and not any(h in err for h in stale)
    assert not curated.exists()


# --- CA4 ----------------------------------------------------------------------------------------


def test_ca4_reimportar_fusiona_por_instante_y_da_los_mismos_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado `curated/campo/<ine>/<alias>.json` existente, cuando se reimporta, entonces se
    fusiona por (colección, id) con `merge_by_instant` sobre `registrado_en`: `nueva`,
    `sin_cambios`, `actualizada`, `conservada` (con `aviso`); mismo instante y contenido
    distinto, fallo. Reimportar el mismo fichero da los mismos bytes."""
    curated = _setup(tmp_path)
    entry = _entry(tmp_path)
    code, out, _err = _run(capsys, tmp_path, curated, entry)
    assert code == 0 and "  nuevas=4 actualizadas=0 sin_cambios=0 conservadas=0" in out
    first = _digest(curated)
    code, out, _err = _run(capsys, tmp_path, curated, entry)
    assert code == 0 and "  nuevas=0 actualizadas=0 sin_cambios=4 conservadas=0" in out
    assert "0 ficheros" in out
    assert _digest(curated) == first
    # Posterior en la exportación: actualizada.
    later = _export()
    _shift(later, 60, lambda r: r.update(resultado="no_comprobable", mes="2027-02"))
    code, out, _err = _run(capsys, tmp_path, curated, _entry(tmp_path, later, "later.json"))
    assert code == 0 and "nuevas=0 actualizadas=1 sin_cambios=3 conservadas=0" in out
    assert "1 ficheros" in out
    updated = _reviewer_checks(curated, A)
    assert [c["resultado"] for c in updated if c["coleccion"] == "indicios"] == ["no_comprobable"]
    second = _digest(curated)
    # Anterior a lo que hay: conservada, con aviso y sin escribir.
    earlier = _export()
    _shift(earlier, -60, lambda r: r.update(resultado="comprobado_en_campo"))
    code, out, _err = _run(capsys, tmp_path, curated, _entry(tmp_path, earlier, "earlier.json"))
    assert code == 0 and "conservadas=1" in out
    assert f"aviso {INE}: indicios/{ID_A}: campo/{A}.json tiene una entrada posterior" in out
    assert _digest(curated) == second
    # Mismo instante y contenido distinto: fallo.
    clash = _export()
    _shift(clash, 60, lambda r: r.update(resultado="comprobado_en_campo", mes="2027-03"))
    code, out, err = _run(capsys, tmp_path, curated, _entry(tmp_path, clash, "clash.json"))
    assert code == 1 and "mismo instante" in err and "campo/" in err and "revisiones/" not in err
    assert _digest(curated) == second


# --- CA5 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_ca5_se_niega_con_ci_aunque_este_vacia_y_sin_leer_nada(
    variable: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA5. Dado `CI` o `GITHUB_ACTIONS` definidas (aunque vacías), entonces se niega con texto
    fijo y sale con 1 sin leer nada."""
    curated = _setup(tmp_path)
    monkeypatch.setenv(variable, "")
    read: list[Path] = []
    original = Path.read_bytes

    def spy(self: Path) -> bytes:
        read.append(self)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", spy)
    code, out, err = _run(capsys, tmp_path, curated, _entry(tmp_path))
    monkeypatch.undo()
    assert code == 1 and out == "" and err.strip() == cli.IMPORT_FIELD_CHECKS_REFUSAL
    assert read == [] and not curated.exists()


@pytest.mark.parametrize("name", ["candidatos", "indicios"])
def test_ca5_se_niega_si_curated_es_candidatos_o_indicios_o_esta_dentro(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Se niega también si `--curated` es o está dentro de un directorio `candidatos` o
    `indicios`, y nunca toca `curated/candidatos/` ni `curated/indicios/`."""
    _setup(tmp_path)
    entry = _entry(tmp_path)
    for curated in (tmp_path / "curated" / name, tmp_path / "curated" / name / "campo"):
        code, out, err = _run(capsys, tmp_path, curated, entry)
        assert code == 1 and out == "" and "no se escriben bajo" in err
        assert not curated.exists()


def test_ca5_no_toca_los_arboles_de_candidatos_ni_de_indicios(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Nunca toca `curated/candidatos/` ni `curated/indicios/`."""
    curated = _setup(tmp_path)
    for tree in ("candidatos", "indicios"):
        _write(tmp_path / "curated" / tree / INE / "revisiones" / "ana.json", {"municipio": INE})
    before = _tree(tmp_path / "curated")
    assert _run(capsys, tmp_path, curated, _entry(tmp_path))[0] == 0
    after = _tree(tmp_path / "curated")
    assert {p: d for p, d in after.items() if p.split("/")[0] != "campo"} == before


# --- CA6 ----------------------------------------------------------------------------------------


def test_ca6_imprime_el_resumen_y_el_aviso_de_fotos_sin_salir_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dada la exportación, cuando se importa, entonces imprime `<ine>: N registros, M
    ficheros -> <curated>/<ine>/`, `  nuevas=… actualizadas=… sin_cambios=… conservadas=…` y
    `  fotos: K registros con foto en el registro privado (umbral 50; ADR de #514 §7)`; con K ≥
    50 añade `  REVISAR el almacenamiento de las fotos (ADR de #514 §7)` sin salir con 1."""
    curated = _setup(tmp_path)
    export = _export()
    assert export["resumen"]["con_fotos"] == 1
    code, out, _err = _run(capsys, tmp_path, curated, _entry(tmp_path, export))
    assert code == 0
    assert out.splitlines() == [
        f"{INE}: 4 registros, 2 ficheros -> {curated / INE}/",
        "  nuevas=4 actualizadas=0 sin_cambios=0 conservadas=0",
        "  fotos: 1 registros con foto en el registro privado (umbral 50; ADR de #514 §7)",
    ]
    many = _export()
    many["resumen"]["registros_leidos"] = 60
    many["resumen"]["con_fotos"] = 50
    curated2 = tmp_path / "curated2"
    code, out, _err = _run(capsys, tmp_path, curated2, _entry(tmp_path, many, "many.json"))
    assert code == 0
    assert out.splitlines()[-1] == "  REVISAR el almacenamiento de las fotos (ADR de #514 §7)"
    assert "  fotos: 50 registros con foto" in out


# --- CA7 ----------------------------------------------------------------------------------------


def test_ca7_constantes_del_worker_iguales_a_las_de_python() -> None:
    """CA7. Dadas las constantes de `src/campo.js` del Worker, cuando se comparan con
    `node_eval_json` (lección de #463), entonces `MAX_NOTA_CAMPO`, `MARCAS_PERSONA_CAMPO`,
    `FOTO_RE`, `DNI_RE`, correo y sociedad, `RESULTADOS`, `MES_RE` y los motivos de la
    exportación son los de Python."""
    js = node_eval_json(
        'import * as c from "./src/campo.js";'
        "const f = (r) => [r.source, r.flags];"
        "process.stdout.write(JSON.stringify({max: c.MAX_NOTA_CAMPO,"
        " marcas: c.MARCAS_PERSONA_CAMPO,"
        " foto: f(c.FOTO_RE), dni: f(c.DNI_RE), correo: f(c.CORREO_RE), sociedad: f(c.SOCIEDAD_RE),"
        " mes: f(c.MES_RE), resultados: c.RESULTADOS}));"
    )
    assert isinstance(js, dict)
    assert js["max"] == MAX_FIELD_NOTE
    assert js["marcas"] == list(FIELD_NOTE_MARKERS)
    assert js["foto"] == [PHOTO_NAME_RE.pattern, "i"]
    assert js["mes"] == [MONTH_RE.pattern, ""]
    assert js["resultados"] == ["comprobado_en_campo", "no_comprobable"]
    assert js["dni"][0] == TAX_ID_RE.pattern
    assert js["correo"][0] == _EMAIL_RE.pattern
    assert js["sociedad"][0] == _COMPANY_RE.pattern
    api = (WORKER / "src" / "api.js").read_text("utf-8")
    assert re.search(r"huella_caducada: 0, fuera_del_indice: 0", api)
    assert FIELD_NOT_EXPORTED_REASONS == ("huella_caducada", "fuera_del_indice")


NOTAS = [
    "Portillo cerrado con alambre, se ve el camino al otro lado.",
    "Hay una valla nueva junto a 28043A00109101 y no se puede pasar.",
    "Llamar al 12345678Z por la puerta.",
    "Escribir a alguien@ejemplo.org sobre el portillo.",
    "Cerrado por Fincas del Sur S.L. con cadena.",
    "Finca de don Fulano con candado.",
    "Los herederos lo cerraron.",
    "La parcela se ve desde el camino y el paso está libre.",
    "   ",
]


def _python_problem(note: str) -> str | None:
    """Lo que dice Python de una nota con la misma barrera: `archive_text_problem` más palabras
    vetadas y marcas de persona (palabra entera, sin mayúsculas ni tildes)."""
    if not note.strip():
        return "vacia"
    if len(note) > MAX_FIELD_NOTE:
        return "larga"
    problem = archive_text_problem(note)
    if problem is not None and ("catastral" in problem or "localizador" in problem):
        return "referencia"
    if banned_words_in(note):
        return "vetada"
    if problem is not None:
        return "dni" if "DNI" in problem else "correo" if "correo" in problem else "sociedad"
    import unicodedata

    plain = "".join(
        ch for ch in unicodedata.normalize("NFD", note.lower()) if unicodedata.category(ch) != "Mn"
    )
    for marker in FIELD_NOTE_MARKERS:
        word = "".join(
            ch
            for ch in unicodedata.normalize("NFD", marker.lower())
            if unicodedata.category(ch) != "Mn"
        )
        if re.search(r"(?<![^\W_])" + re.escape(word) + r"(?![^\W_])", plain):
            return "marca"
    return None


def test_ca7_las_mismas_notas_dan_lo_mismo_en_node_y_en_python() -> None:
    """CA7. Y pasa las mismas notas de prueba por las dos implementaciones (lección de #463)."""
    js = node_eval_json(
        'import { notaCampoProblema } from "./src/campo.js";'
        f"const notas = {json.dumps(NOTAS + ['x' * (MAX_FIELD_NOTE + 1)])};"
        "process.stdout.write(JSON.stringify(notas.map((n) => notaCampoProblema(n))));"
    )
    expected = [_python_problem(n) for n in NOTAS + ["x" * (MAX_FIELD_NOTE + 1)]]
    assert js == expected
    assert expected[0] is None and expected[-1] == "larga" and "marca" in expected


def test_ca7_la_exportacion_sacada_del_worker_se_importa() -> None:
    """CA7. Y otro convierte una exportación sacada de un escenario del Worker (módulo
    `test/*.mjs` que no es test, `run_node_script`, instantes calculados desde los del propio
    fichero) y la importa: el escenario de CA1 y CA4 parte de ella."""
    export = _worker()["exportacion"]
    assert export["esquema"] == "exportacion_campo@1" and export["municipio"] == INE
    assert len(export["registros"]) == 4
    assert {r["revisora"] for r in export["registros"]} == {A, B}
    assert all(
        re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", r["registrado_en"])
        for r in export["registros"]
    )
    assert export["resumen"]["con_fotos"] == 1
    assert (WORKER / "test" / "escenarios-exportacion-campo.mjs").is_file()


# --- CA8 ----------------------------------------------------------------------------------------

REAL_EXPORT = ROOT / "data" / "raw" / "backoffice" / "exportacion_campo_28043.json"


@pytest.mark.integration
@pytest.mark.skipif(
    not REAL_EXPORT.is_file(), reason="sin exportación real en data/raw/backoffice/"
)
def test_ca8_integracion_local_con_un_registro_real(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. [integración local] Con un registro real hecho por el fundador en el backoffice, la
    importación llega a `curated/campo/28043/` en una PR suya; queda `pendiente-local` en la
    issue. Aquí se prueba contra un directorio temporal: el fundador lanza el comando real."""
    curated = tmp_path / "campo"
    args = cli._build_parser().parse_args(
        [
            "importar-campo",
            "--municipio",
            INE,
            "--entrada",
            str(REAL_EXPORT),
            "--curated",
            str(curated),
            "--publicado",
            str(ROOT / "site" / "datos"),
            "--entrada-candidatos",
            str(ROOT / "data" / "derived" / "candidatos" / "interno"),
        ]
    )
    assert args.func(args) == 0
    assert CuratedFieldCheckFiles(curated).checks(INE).checks
