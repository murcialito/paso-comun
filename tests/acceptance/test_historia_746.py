"""Historia #746: `paquete-indicios` y `armar-backoffice` llevan los cruces con infraestructura
al despliegue (`cruces.json`, ADR 0131).

Todo sintético, en `tmp_path`. El fichero interno de cruces lo escribe el sink real de #745 con la
huella de lo publicado de la fixture de #563.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from parcel_intel.adapters.infrastructure_crossing_files import JsonInfrastructureCrossingSink
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import to_metric
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.indicio_crossings_document import (
    INDICIO_CROSSINGS_MAX_BYTES,
    INDICIO_CROSSINGS_SCHEMA,
    crossings_index_problems,
    indicio_crossings_problems,
)
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.infrastructure_crossing import (
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
    publication_fingerprint,
)
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD
from tests.fixtures.backoffice.preparar import clear_env, tree
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    INDICIO_AB,
    INE,
    approved_mark,
    write_published,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
WORKER = REPO / "infra" / "revision-worker"
WHOLE = "ee00ee00ee00ee00"  # indicio retirado entero: sin feature publicada
POINT = to_metric(((-3.3790, 40.1005),))[0]
CATASTRAL = "9872023VH5797S0001WX"
FIXED_MISSING = "sin fichero de cruces"
FIXED_OTHER = "cruces de otra publicación; vuelve a publicar con publicar-discrepancias"


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _records() -> tuple[InfrastructureCrossingRecord, ...]:
    return (
        InfrastructureCrossingRecord(INDICIO_AB, "vp-28001", ((1200.4, 1264.2),), 63.8, POINT),
        InfrastructureCrossingRecord(WHOLE, None, (), 40.0, POINT),
    )


def _fingerprint(tmp_path: Path) -> str:
    file = PublishedIndicioFileReader(tmp_path / "pub").read(INE)
    assert file is not None
    return publication_fingerprint(reviewable_indicios(file))


def _internal(
    tmp_path: Path,
    records: tuple[InfrastructureCrossingRecord, ...] | None = None,
    fingerprint: str | None = None,
    name: str = "cruces",
) -> Path:
    """Escribe el fichero interno con el sink real de #745."""
    write_published(tmp_path / "pub")
    directory = tmp_path / name
    JsonInfrastructureCrossingSink(directory).write(
        [
            MunicipalInfrastructureCrossings(
                INE,
                WITHDRAWAL_METHOD,
                fingerprint if fingerprint is not None else _fingerprint(tmp_path),
                0,
                _records() if records is None else records,
            )
        ]
    )
    return directory


def _packages(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    name: str = "out",
    cruces: Path | None = None,
) -> tuple[int, str, str]:
    write_published(tmp_path / "pub")
    return _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / name),
        "--cruces",
        str(cruces if cruces is not None else tmp_path / "cruces"),
    )


def _load(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _document(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    _internal(tmp_path)
    code, _, err = _packages(capsys, tmp_path)
    assert code == 0, err
    return _load(tmp_path / "out" / INE / "cruces.json")


def test_ca1_cruces_json_con_los_cruces_de_lo_publicado(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un municipio con cruces cuyo fichero interno casa con lo publicado (`huella_publicacion` igual a `publication_fingerprint` del fichero publicado de hoy), cuando se ejecuta `paquete-indicios`, entonces se escribe `<salida>/<ine>/cruces.json` (`esquema: cruces_backoffice@1`) con `municipio`, `nombre_municipio`, `regla` y un elemento por cruce: `indicio`, `via`, `km` (metros enteros, `floor(x + 0,5)`), `metros` (entero), `punto` (`[lon, lat]`, 6 decimales) y `tramos` (los `tramo_id` publicados de ese indicio, en el orden del fichero publicado)."""
    document = _document(tmp_path, capsys)
    assert document["esquema"] == INDICIO_CROSSINGS_SCHEMA == "cruces_backoffice@1"
    assert document["municipio"] == INE and document["nombre_municipio"] == "Colmenar de Oreja"
    rule = document["regla"]
    assert isinstance(rule, dict) and rule["metodo"] == WITHDRAWAL_METHOD
    assert rule["umbral_m"] == 25.0
    assert rule["clases_planeamiento"] == ["Suelo No Urbanizable Protegido. Infraestructuras"]
    crossings = document["cruces"]
    assert isinstance(crossings, list) and len(crossings) == 2
    first = crossings[0]
    assert first["indicio"] == INDICIO_AB and first["via"] == "vp-28001"
    assert first["km"] == [[1200, 1264]]  # floor(x + 0,5): 1200,4 -> 1200; 1264,2 -> 1264
    assert first["metros"] == 64 and isinstance(first["metros"], int)  # 63,8 -> 64
    lon, lat = first["punto"]
    assert abs(lon + 3.3790) < 1e-3 and abs(lat - 40.1005) < 1e-3
    assert all(round(v, 6) == v for v in (lon, lat))
    assert first["tramos"] == [ID_A, ID_B]
    assert indicio_crossings_problems(document) == []
    assert (tmp_path / "out" / INE / "indice.json").is_file()
    _validated_by_the_worker(tmp_path / "out" / INE / "cruces.json")


def _validated_by_the_worker(path: Path) -> None:
    """El formato casa con `validarCruces` de #747 (`infra/revision-worker/public/js/cruces.js`)."""
    node = shutil.which("node")
    if node is None:
        return
    module = WORKER / "public" / "js" / "cruces.js"
    script = (
        f"import {{ validarCruces }} from '{module}';"
        "import { readFileSync } from 'node:fs';"
        f"const r = validarCruces(JSON.parse(readFileSync(process.argv[1], 'utf8')), '{INE}');"
        "process.exit(r.ok ? 0 : 3);"
    )
    done = subprocess.run(
        [node, "--input-type=module", "-e", script, str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def test_ca2_cruce_de_indicio_sin_feature_publicada_sale_con_tramos_vacios(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Un cruce de un indicio sin ninguna feature publicada sale con `tramos: []`."""
    document = _document(tmp_path, capsys)
    whole = document["cruces"][1]  # type: ignore[index]
    assert whole["indicio"] == WHOLE and whole["tramos"] == [] and whole["km"] == []
    assert whole["via"] is None


def test_ca3_barrera_de_lista_blanca_antes_de_escribir_y_al_armar(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. La barrera `indicio_crossings_problems` (lista blanca de claves y tipos en todos los niveles; en toda cadena, ninguna referencia catastral, localizador, DNI/NIE/NIF, id `ti-…` ni palabra vetada; `indicio` y `tramos` con `TRAMO_ID_RE`; `km` con inicio < fin; `punto` dentro de la caja de la península; tope de 2.000.000 bytes) se pasa antes de escribir y en `armar-backoffice`. Un test inyecta una referencia catastral en `via`, un `ti-…`, una clave de más y un polígono, y comprueba que se rechaza y que el mensaje nombra la ruta, nunca el valor."""
    document = _document(tmp_path, capsys)
    assert indicio_crossings_problems(document) == []

    def with_crossing(**changes: object) -> dict[str, object]:
        copy = json.loads(json.dumps(document))
        copy["cruces"][0].update(changes)
        return copy  # type: ignore[no-any-return]

    cases = {
        "cruces[0].via": with_crossing(via=CATASTRAL),
        "cruces[0].tramos[0]": with_crossing(tramos=["ti-0123456789abcdef"]),
        "cruces[0].extra": with_crossing(extra=1),
        "cruces[0].punto": with_crossing(punto=[[[-3.4, 40.1], [-3.3, 40.1], [-3.4, 40.1]]]),
        "cruces[0].km[0]": with_crossing(km=[[1264, 1200]]),
        "cruces[0].punto ": with_crossing(punto=[40.1, -3.4]),  # fuera de la caja
        "cruces[0].indicio": with_crossing(indicio="no-es-un-id"),
    }
    for path, bad in cases.items():
        problems = indicio_crossings_problems(bad)
        assert any(p.startswith(path.strip()) for p in problems), (path, problems)
        text = " ".join(problems)
        assert CATASTRAL not in text and "ti-0123456789abcdef" not in text
    # Una clave colada con un valor secreto en su nombre no sale en el mensaje.
    leaked = with_crossing(**{CATASTRAL: 1})
    assert CATASTRAL not in " ".join(indicio_crossings_problems(leaked))

    # Antes de escribir: el sink rechaza y deja el directorio anterior intacto.
    from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
    from parcel_intel.ports.errors import IndicioPackageRejectedError

    before = tree(tmp_path / "out")
    sink = JsonIndicioPackageSink(tmp_path / "out")
    index = _load(tmp_path / "out" / INE / "indice.json")
    with pytest.raises(IndicioPackageRejectedError) as raised:
        sink.write(INE, {"indice.json": index, "cruces.json": cases["cruces[0].via"]})
    assert CATASTRAL not in " ".join(raised.value.problems)
    assert any("cruces.json: cruces[0].via" in p for p in raised.value.problems)
    assert tree(tmp_path / "out") == before
    huge = json.loads(json.dumps(document))
    huge["regla"]["clases_planeamiento"] = ["a" * 100] * (INDICIO_CROSSINGS_MAX_BYTES // 100 + 1)
    with pytest.raises(IndicioPackageRejectedError) as big:
        sink.write(INE, {"indice.json": index, "cruces.json": huge})
    assert any("tope" in p for p in big.value.problems)

    # Al armar: un cruces.json que no pasa la barrera se rechaza y no se arma nada.
    target = tmp_path / "out" / INE / "cruces.json"
    target.write_text(json.dumps(cases["cruces[0].via"]), encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path)
    assert code == 1 and "cruces.json: cruces[0].via" in err and CATASTRAL not in err
    assert not (tmp_path / "despliegue").exists()


def _oracle(tmp_path: Path) -> Path | None:
    """`main` en un `git worktree` aparte (lección «oráculo byte a byte»); `None` si no se puede."""
    path = tmp_path / "oraculo"
    done = subprocess.run(
        ["git", "worktree", "add", "--detach", str(path), "origin/main"],
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    return path if done.returncode == 0 else None


def _oracle_run(oracle: Path, tmp_path: Path) -> Path:
    env = {**os.environ, "PYTHONPATH": str(oracle / "src")}
    shown = subprocess.run(
        [sys.executable, "-c", "import parcel_intel; print(parcel_intel.__file__)"],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert str(oracle) in shown
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "parcel_intel.cli.main",
            "paquete-indicios",
            "--municipio",
            INE,
            "--publicado",
            str(tmp_path / "pub"),
            "--salida",
            str(tmp_path / "oraculo_out"),
        ],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return tmp_path / "oraculo_out"


def _without_centre(files: dict[str, bytes]) -> dict[str, object]:
    found: dict[str, object] = dict(files)
    if "indice.json" in files:
        index = json.loads(files["indice.json"])
        for entry in index.get("indicios", []):
            entry.pop("centro", None)
        found["indice.json"] = index
    return found


def test_ca4_sin_cruces_sin_fichero_o_de_otra_publicacion_todo_igual_que_en_main(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Sin cruces (fichero interno con `cruces: []`), sin fichero interno o con un fichero de otra publicación, los paquetes y el índice salen byte a byte iguales que en `main` (oráculo con `git worktree`) y no hay `cruces.json`; en los dos últimos casos la salida avisa con un texto fijo («sin fichero de cruces» / «cruces de otra publicación; vuelve a publicar con publicar-discrepancias») y el municipio sale `escrito`, no `fallo`."""
    write_published(tmp_path / "pub")
    oracle = _oracle(tmp_path)
    if oracle is None:
        pytest.skip("no hay origin/main para el oráculo")
    try:
        expected = tree(_oracle_run(oracle, tmp_path))
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(oracle)], cwd=REPO, check=False)
    cases = {
        "vacío": (_internal(tmp_path, records=(), name="c_vacio"), None),
        "sin fichero": (tmp_path / "no_existe", FIXED_MISSING),
        "otra publicación": (_internal(tmp_path, fingerprint="0" * 64, name="c_otra"), FIXED_OTHER),
    }
    for name, (directory, warning) in cases.items():
        out_name = f"out_{name.replace(' ', '_')}"
        code, out, err = _packages(capsys, tmp_path, out_name, directory)
        assert code == 0, err
        assert f"{INE}: 4 paquetes" in out  # `escrito`, no `fallo`
        got = tree(tmp_path / out_name / INE)
        assert not any(n.endswith("cruces.json") for n in got)
        oracle_files = {n.split("/", 1)[1]: d for n, d in expected.items()}
        # #760 (ADR 0134 §2) añade `centro` a cada entrada del índice; mientras `main` no lo
        # lleve, el índice se compara sin esa clave. Los paquetes, byte a byte.
        assert _without_centre(got) == _without_centre(oracle_files), name
        if warning is None:
            assert "AVISO" not in out
        else:
            assert f"AVISO {INE}: {warning}" in out


def _arm(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str, packages: str = "out"
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / packages),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / "despliegue"),
        "--municipio-indicios",
        INE,
        *extra,
    )


def test_ca5_armar_copia_cruces_y_rechaza_los_que_no_casan(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA5. `armar-backoffice --municipio-indicios <ine>` copia `cruces.json` a `public/paquetes-indicios/<ine>/cruces.json` y rechaza, sin armar nada, uno que no pase la barrera, de otro `municipio` o con un `tramos` que no esté en el índice. `cruces.json` no cuenta como paquete en la casación índice ↔ paquetes."""
    document = _document(tmp_path, capsys)
    code, _, err = _arm(capsys, tmp_path)
    assert code == 0, err  # no cuenta como paquete: no sale «sobra: no está en el índice»
    deployed = tree(tmp_path / "despliegue")
    source = (tmp_path / "out" / INE / "cruces.json").read_bytes()
    assert deployed[f"public/paquetes-indicios/{INE}/cruces.json"] == source
    before = tree(tmp_path / "despliegue")
    target = tmp_path / "out" / INE / "cruces.json"
    bad_municipality = json.loads(json.dumps(document))
    bad_municipality["municipio"] = "28001"
    bad_tramos = json.loads(json.dumps(document))
    bad_tramos["cruces"][0]["tramos"] = ["ffffffffffffffff"]
    for bad, expected in (
        (bad_municipality, "municipio: no casa con el del índice"),
        (bad_tramos, "cruces[0].tramos[0]: no está en el índice"),
    ):
        target.write_text(json.dumps(bad), encoding="utf-8")
        code, _, err = _arm(capsys, tmp_path)
        assert code == 1 and expected in err
        assert tree(tmp_path / "despliegue") == before  # nada armado
    target.write_text("{no es json", encoding="utf-8")
    code, _, err = _arm(capsys, tmp_path)
    assert code == 1 and "cruces.json: no es un JSON legible" in err
    assert tree(tmp_path / "despliegue") == before
    assert crossings_index_problems(document, _load(tmp_path / "out" / INE / "indice.json")) == []


def test_ca6_preparar_acepta_cruces_y_su_huella_cambia_con_ellos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. `preparar-despliegue-backoffice` acepta `--cruces` (por defecto `data/derived/backoffice/cruces_infraestructura`, destino de la sincronización de la hija 4) y su `huella_despliegue@1` cambia cuando cambia `cruces.json`."""
    write_published(tmp_path / "pub")
    parser = cli._build_parser()
    defaults = parser.parse_args(["preparar-despliegue-backoffice", "--municipio-indicios", INE])
    assert defaults.cruces == Path("data/derived/backoffice/cruces_infraestructura")

    def fingerprint(directory: Path, name: str) -> str:
        code, out, err = _prepare_indicios(capsys, tmp_path, directory, name)
        assert code == 0, err
        line = next(row for row in out.splitlines() if row.startswith("huella: "))
        return line.removeprefix("huella: ")

    first = fingerprint(_internal(tmp_path), "a")
    assert (
        tmp_path / "despliegue_a" / "public" / "paquetes-indicios" / INE / "cruces.json"
    ).is_file()
    assert fingerprint(tmp_path / "cruces", "b") == first  # reproducible
    other = _internal(tmp_path, records=_records()[:1], name="c_uno")
    assert fingerprint(other, "c") != first
    assert fingerprint(tmp_path / "no_existe", "d") not in (first,)


def _prepare_indicios(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, cruces: Path, name: str
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "preparar-despliegue-backoffice",
        "--municipio-indicios",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--paquetes-indicios",
        str(tmp_path / f"indicios_{name}"),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / f"despliegue_{name}"),
        "--cruces",
        str(cruces),
    )


def test_ca7_las_salidas_solo_dan_recuentos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA7. Ninguna salida de los tres comandos imprime ids, km ni nombres de fichero de cruces: solo recuentos."""
    _internal(tmp_path)
    outputs: list[str] = []
    code, out, err = _packages(capsys, tmp_path)
    assert code == 0
    outputs += [out, err]
    code, out, err = _arm(capsys, tmp_path)
    assert code == 0
    outputs += [out, err]
    code, out, err = _prepare_indicios(capsys, tmp_path, tmp_path / "cruces", "x")
    assert code == 0
    outputs += [out, err]
    assert "2 cruces" in outputs[0]
    for text in outputs:
        for forbidden in (INDICIO_AB, WHOLE, "vp-28001", "1200", "1264", "cruces.json"):
            assert forbidden not in text, forbidden
