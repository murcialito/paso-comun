"""Historia #651 — `preparar-despliegue-backoffice` (paquetes de indicios, armado y huella sin
desplegar) y ADR del despliegue automático (hija A de #649).

Fixtures SINTÉTICAS (`tests/fixtures/backoffice_indicios` y `tests/fixtures/backoffice`) en
`tmp_path`; el Worker es el real y solo se lee. Un fixture autouse quita `CI`,
`GITHUB_ACTIONS` y `GITHUB_REPOSITORY`; los tests de la guarda los vuelven a poner.
"""

import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.backoffice_release import deployment_fingerprint
from parcel_intel.domain.evidence_package import PACKAGE_MAX_BYTES
from parcel_intel.ports.errors import PrivateDataUnavailable
from tests.fixtures.backoffice.ayudantes import REPO
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.preparar import (
    SENTINEL,
    WORKER,
    clear_env,
    fingerprint_of,
    prepare,
    ready,
    tree,
    valid_state,
    write_state,
)

pytestmark = pytest.mark.acceptance

HEX64 = re.compile(r"huella: [0-9a-f]{64}\n")


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _candidate_files(tmp_path: Path) -> list[Path]:
    return sorted(
        p for p in (tmp_path / "paquetes" / INE).glob("*.json") if p.name != "indice.json"
    )


def test_ca1_prepara_arma_e_imprime_huella(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Dados `site/datos/discrepancias/<ine>.geojson` publicados (fixture
    `indicios_por_tramo@1`) y paquetes de candidatos de fixture, cuando se ejecuta
    `preparar-despliegue-backoffice --todos-los-paquetes --indicios-ambito`, entonces genera los
    paquetes de indicios, arma `--salida` con `AssembleBackofficeDeploymentUseCase` sin cambios
    y sale con 0. Imprime `huella: <64 hex>`, `cambios: si`, los municipios por tipo y los
    totales. Los municipios `sin indicios publicados` se dejan fuera del armado sin fallar."""
    ready(capsys, tmp_path, monkeypatch)
    code, out, err = prepare(capsys, tmp_path)
    assert code == 0, err
    assert HEX64.match(out)
    assert "cambios: si" in out
    assert f"candidatos: {INE} (5 ficheros)" in out
    assert f"indicios: {INE} (5 ficheros)" in out
    assert re.search(r"sin indicios publicados: 28\d{3}(,28\d{3})+", out)
    assert "total: 10 ficheros," in out
    deployed = tree(tmp_path / "despliegue")
    assert any(n.startswith(f"public/paquetes/{INE}/") for n in deployed)
    assert any(n.startswith(f"public/paquetes-indicios/{INE}/") for n in deployed)
    assert len([n for n in deployed if n.startswith("public/paquetes-indicios/")]) == 5
    for name, data in tree(WORKER / "src").items():
        assert deployed[f"src/{name}"] == data


def test_ca2_fallos_de_armado_salen_con_4_sin_fugas(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Dados un paquete de candidatos no válido (barrera de `package_document_problems`),
    un índice que no casa o un paquete que pasa el tope, cuando se prepara, entonces sale con
    **4**. En stderr solo aparecen `FALLO armado: <N> problemas en candidatos|indicios de <ine>`
    y que el despliegue anterior queda intacto. **Ni nombres de fichero, ni `candidate_id`, ni
    rutas de clave, ni valores**: un test busca el id y un centinela en stdout y stderr. La
    `--salida` anterior no cambia."""
    ready(capsys, tmp_path, monkeypatch)
    assert prepare(capsys, tmp_path)[0] == 0
    before = tree(tmp_path / "despliegue")
    files = _candidate_files(tmp_path)
    first = files[0]
    candidate_id = first.stem
    original = first.read_bytes()
    index = tmp_path / "paquetes" / INE / "indice.json"
    index_original = index.read_bytes()

    def check(expected_kind: str) -> None:
        code, out, err = prepare(capsys, tmp_path)
        assert code == 4
        assert re.fullmatch(
            rf"FALLO armado: \d+ problemas en {expected_kind} de {INE}\n"
            r"El despliegue anterior queda intacto\.\n",
            err,
        ), err
        for text in (out, err):
            assert candidate_id not in text
            assert SENTINEL not in text
            assert ".json" not in text
        assert tree(tmp_path / "despliegue") == before

    # Paquete no válido: una clave de más con el centinela.
    document = json.loads(original)
    document["record_id"] = SENTINEL
    first.write_text(json.dumps(document), encoding="utf-8")
    check("candidatos")
    # Paquete por encima del tope.
    first.write_text(original.decode("utf-8") + " " * (PACKAGE_MAX_BYTES + 1), encoding="utf-8")
    check("candidatos")
    first.write_bytes(original)
    # Índice que no casa: falta un paquete que el índice lista.
    first.unlink()
    check("candidatos")
    first.write_bytes(original)
    index.write_bytes(index_original)
    # Activos de origen que ya traen paquetes: problema del despliegue, no de un municipio.
    worker = tmp_path / "worker"
    shutil.copytree(WORKER, worker, ignore=shutil.ignore_patterns("node_modules", ".wrangler"))
    (worker / "public" / "paquetes").mkdir()
    code, out, err = prepare(capsys, tmp_path, worker=worker)
    assert code == 4
    assert re.fullmatch(
        r"FALLO armado: \d+ problemas en el despliegue\nEl despliegue anterior queda intacto\.\n",
        err,
    ), err
    assert tree(tmp_path / "despliegue") == before


def test_ca3_publicado_ilegible_o_anterior_sale_con_3(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un fichero publicado ilegible o en el formato anterior, cuando se prepara,
    entonces sale con **3** (`FALLO generacion <ine>`) sin armar."""
    ready(capsys, tmp_path, monkeypatch)
    published = tmp_path / "pub" / "discrepancias" / f"{INE}.geojson"
    good = published.read_text(encoding="utf-8")
    published.write_text("{no es json", encoding="utf-8")
    code, out, err = prepare(capsys, tmp_path)
    assert code == 3
    assert err.startswith(f"FALLO generacion {INE}")
    assert not (tmp_path / "despliegue").exists()
    old = good.replace("indicios_por_tramo@1", "indicios@0")
    assert old != good
    published.write_text(old, encoding="utf-8")
    code, out, err = prepare(capsys, tmp_path)
    assert code == 3
    assert err.startswith(f"FALLO generacion {INE}")
    assert not (tmp_path / "despliegue").exists()


def test_ca4_huella_reproducible_y_sensible(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dados el mismo commit (mismo `site/datos` y `infra/revision-worker`) y los mismos
    paquetes de candidatos, cuando se prepara dos veces en directorios distintos, entonces los
    árboles armados son idénticos byte a byte y la huella es la misma. La huella es
    `deployment_fingerprint` (`huella_despliegue@1`: sha256 de `"<ruta>\\t<sha256>\\n"`
    ordenadas) y no incluye `.wrangler/`. Si cambia un byte de un paquete o del Worker, cambia
    la huella."""
    ready(capsys, tmp_path, monkeypatch)
    code, out_a, err = prepare(capsys, tmp_path, name="A")
    assert code == 0, err
    code, out_b, err = prepare(capsys, tmp_path, name="B")
    assert code == 0, err
    assert tree(tmp_path / "despliegueA") == tree(tmp_path / "despliegueB")
    assert fingerprint_of(out_a) == fingerprint_of(out_b)
    # Es la huella del árbol armado, sin `.wrangler/`.
    directory = FileBackofficeDeploymentDirectory(
        tmp_path / "paquetes",
        WORKER,
        tmp_path / "despliegueA",
        tmp_path / "indiciosA",
    )
    digests = directory.assembled_file_digests()
    assert deployment_fingerprint(digests) == fingerprint_of(out_a)
    (tmp_path / "despliegueA" / ".wrangler").mkdir()
    (tmp_path / "despliegueA" / ".wrangler" / "estado.json").write_text("{}", encoding="utf-8")
    assert directory.assembled_file_digests() == digests
    # Un byte de un paquete de candidatos.
    package = _candidate_files(tmp_path)[0]
    package.write_bytes(package.read_bytes() + b"\n")
    code, out_c, err = prepare(capsys, tmp_path, name="C")
    assert code == 0, err
    assert fingerprint_of(out_c) != fingerprint_of(out_a)
    # Un byte del Worker.
    worker = tmp_path / "worker"
    shutil.copytree(WORKER, worker, ignore=shutil.ignore_patterns("node_modules", ".wrangler"))
    code, out_d, err = prepare(capsys, tmp_path, worker=worker, name="D")
    assert code == 0, err
    assert fingerprint_of(out_d) == fingerprint_of(out_c)
    source = next(p for p in sorted((worker / "src").rglob("*")) if p.is_file())
    source.write_bytes(source.read_bytes() + b"\n")
    code, out_e, err = prepare(capsys, tmp_path, worker=worker, name="E")
    assert code == 0, err
    assert fingerprint_of(out_e) != fingerprint_of(out_d)


def test_ca5_estado_con_la_misma_huella_no_tiene_cambios(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado `--estado` con un `estado_backoffice@1` válido cuya huella es la actual,
    cuando se prepara, entonces sale con 0 e imprime `cambios: no`, y `--resumen`
    (`preparacion_backoffice@1`, JSON canónico) lleva `sin_cambios: true`. Con otra huella, o
    sin fichero de estado, `cambios: si`."""
    ready(capsys, tmp_path, monkeypatch)
    code, out, err = prepare(capsys, tmp_path)
    assert code == 0, err
    fingerprint = fingerprint_of(out)
    state = write_state(tmp_path / "estado.json", valid_state(fingerprint))
    code, out, err = prepare(capsys, tmp_path, "--estado", str(state))
    assert code == 0, err
    assert "cambios: no" in out
    text = (tmp_path / "resumen.json").read_text(encoding="utf-8")
    document = json.loads(text)
    assert document["esquema"] == "preparacion_backoffice@1"
    assert document["sin_cambios"] is True
    assert document["huella_despliegue"] == fingerprint
    assert text == json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    write_state(state, valid_state("b" * 64))
    code, out, err = prepare(capsys, tmp_path, "--estado", str(state))
    assert code == 0, err
    assert "cambios: si" in out
    assert json.loads((tmp_path / "resumen.json").read_text("utf-8"))["sin_cambios"] is False
    code, out, err = prepare(capsys, tmp_path, "--estado", str(tmp_path / "no_existe.json"))
    assert code == 0, err
    assert "cambios: si" in out


@pytest.mark.parametrize(
    "mutation",
    ["ilegible", "clave_de_mas", "clave_de_menos", "commit_mal", "huella_mal", "esquema_mal"],
)
def test_ca6_estado_no_valido_sale_con_5(
    mutation: str,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA6. Dado un `--estado` ilegible, con una clave de más o de menos, o con un
    `commit_publico` o una huella mal formados, cuando se prepara, entonces sale con **5**
    (`FALLO estado: <campo>: <motivo>`) sin repetir el valor."""
    ready(capsys, tmp_path, monkeypatch)
    document = valid_state("c" * 64)
    path = tmp_path / "estado.json"
    if mutation == "ilegible":
        path.write_text("{" + SENTINEL, encoding="utf-8")
    else:
        if mutation == "clave_de_mas":
            document["extra"] = SENTINEL
        elif mutation == "clave_de_menos":
            del document["version_worker"]
        elif mutation == "commit_mal":
            document["commit_publico"] = SENTINEL
        elif mutation == "huella_mal":
            document["huella_despliegue"] = SENTINEL
        else:
            document["esquema"] = SENTINEL
        write_state(path, document)
    code, out, err = prepare(capsys, tmp_path, "--estado", str(path))
    assert code == 5
    assert re.fullmatch(r"FALLO estado: [a-z_]+: [^\n]+\n", err), err
    assert SENTINEL not in out + err


class _Sync:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, data_root: Path) -> "_Sync":
        self.calls += 1
        return self

    def execute(self, sources: object) -> object:
        raise PrivateDataUnavailable()


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
@pytest.mark.parametrize(
    "repository",
    [None, "murcialito/paso-comun", "MURCIALITO/PASO-COMUN-DATOS", " murcialito/paso-comun-datos"],
)
def test_ca7_guarda_del_sincronizador_solo_cede_al_repo_privado(
    variable: str,
    repository: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA7. Dado `datos-privados sincronizar` con `CI` o `GITHUB_ACTIONS` definidas, cuando
    `GITHUB_REPOSITORY` no es exactamente `murcialito/paso-comun-datos` (ausente,
    `murcialito/paso-comun`, en mayúsculas o con espacios), entonces se niega como hoy. Si es
    exactamente ese, sigue. `importar-decisiones` e `importar-decisiones-indicios` se niegan
    con `CI` aunque `GITHUB_REPOSITORY` sea el privado."""
    sync = _Sync()
    monkeypatch.setattr(cli, "build_private_data_sync", sync)
    monkeypatch.setenv(variable, "true")
    if repository is not None:
        monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    args = cli._build_parser().parse_args(
        ["datos-privados", "sincronizar", "--datos", str(tmp_path)]
    )
    assert args.func(args) == 1
    assert capsys.readouterr().err == cli.PRIVATE_DATA_REFUSAL + "\n"
    assert sync.calls == 0
    # Exactamente el privado: sigue (el doble no tiene acceso y termina con 0).
    monkeypatch.setenv("GITHUB_REPOSITORY", "murcialito/paso-comun-datos")
    assert args.func(args) == 0
    assert sync.calls == 1
    assert capsys.readouterr().out.strip() == cli.PRIVATE_DATA_NO_ACCESS
    # Las importaciones siguen cerradas aunque el repositorio sea el privado.
    for argv, refusal in (
        (
            ["importar-decisiones", "--municipio", INE, "--entrada", "x.json"],
            cli.IMPORT_DECISIONS_REFUSAL,
        ),
        (
            ["importar-decisiones-indicios", "--municipio", INE, "--entrada", "x.json"],
            cli.IMPORT_INDICIO_DECISIONS_REFUSAL,
        ),
    ):
        parsed = cli._build_parser().parse_args(argv)
        assert parsed.func(parsed) == 1
        assert capsys.readouterr().err == refusal + "\n"


@pytest.mark.parametrize(
    "case",
    [
        "sin_tipo",
        "todos_con_municipio",
        "ambito_con_municipio_indicios",
        "codigo_corto",
        "codigo_indicios_corto",
        "salida_en_site",
        "salida_en_infra",
        "resumen_en_site",
    ],
)
def test_ca8_comprobaciones_de_uso_salen_con_1_sin_leer(
    case: str,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA8. Comprobaciones de uso, que salen con 1 sin leer paquetes: sin tipo de paquete;
    `--todos-los-paquetes` con `--municipio`; `--indicios-ambito` con `--municipio-indicios`;
    un código que no tiene 5 dígitos; `--salida` bajo `site/` o dentro de `infra/`;
    `--resumen` bajo `site/`."""

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("no debe leer nada")

    monkeypatch.setattr(cli, "build_prepare_backoffice_release", forbidden)
    extra: dict[str, list[str]] = {
        "sin_tipo": [],
        "todos_con_municipio": ["--todos-los-paquetes", "--municipio", INE],
        "ambito_con_municipio_indicios": ["--indicios-ambito", "--municipio-indicios", INE],
        "codigo_corto": ["--municipio", "2804"],
        "codigo_indicios_corto": ["--municipio-indicios", "280430"],
        "salida_en_site": ["--indicios-ambito", "--salida", "site/despliegue"],
        "salida_en_infra": ["--indicios-ambito", "--salida", "infra/despliegue"],
        "resumen_en_site": ["--indicios-ambito", "--resumen", "site/resumen.json"],
    }
    argv = ["preparar-despliegue-backoffice", *extra[case]]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.strip()


def test_ca9_adr_y_documentacion() -> None:
    """CA9. El ADR existe con el borrador de #649 §6 (contexto, opciones, decisión §1–§6,
    consecuencias, «No verificado») y anota su número y la correspondencia «el ADR de #649».
    La documentación del comando y de la excepción del sincronizador está en
    `docs/comandos.md`, citando solo esta historia y los ADR (lección de #393; desde el
    ADR 0118 `CLAUDE.md` ya no lista los comandos). `lint-imports`, `mypy` y `ruff` en
    verde se comprueban en el flujo."""
    adr = next((REPO / "docs" / "adr").glob("0122-despliegue-automatico-del-backoffice-*.md"))
    text = adr.read_text(encoding="utf-8")
    for heading in (
        "## Contexto",
        "## Opciones",
        "## Decisión",
        "### 1. ",
        "### 2. ",
        "### 3. ",
        "### 4. ",
        "### 5. ",
        "### 6. ",
        "## Consecuencias",
        "## No verificado",
    ):
        assert heading in text, heading
    assert "el ADR de #649" in text
    assert "0122" in text
    commands = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    block_start = commands.index("preparar-despliegue-backoffice")
    block = commands[block_start - 3000 : block_start + 300]
    assert "#651" in block
    assert "GITHUB_REPOSITORY" in commands
    assert "murcialito/paso-comun-datos" in commands
    sync_block = commands[commands.index("datos-privados sincronizar") - 2500 :][:2800]
    assert "GITHUB_REPOSITORY" in sync_block
