"""Historia #748 — `datos-privados subir-cruces` (hija 4 de #737, ADR 0131 §4): los cruces con
infraestructura viajan al repo privado como adjunto de release y catálogo, dentro de la pasada de
publicación de la sesión local. Publicador falso, fichero SINTÉTICO en `tmp_path`: nada llama a
`gh` ni al repo privado."""

import re
from pathlib import Path

import pytest

from parcel_intel.adapters.infrastructure_crossing_files.json_writer import (
    JsonInfrastructureCrossingSink,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import package_upload
from parcel_intel.domain.infrastructure_crossing import (
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
)
from parcel_intel.domain.private_catalog import (
    CatalogDocument,
    EntryLayout,
    parse_catalog,
    validate_catalog_set,
)
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.subir import clear_env, patch_world, ready
from tests.fixtures.backoffice.subir import upload as upload_packages

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PUBLIC_ID = "0123456789abcdef"
FINGERPRINT = "a" * 64
LINE = re.compile(
    rf"^{INE}: subido (backoffice-cruces-{INE}-20261207-[0-9a-f]{{8}}) "
    r"\((\d+) cruces, (\d+) bytes\)\n$"
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _write(directory: Path, code: str = INE, length: float = 40.0) -> Path:
    record = InfrastructureCrossingRecord(
        PUBLIC_ID, "vp-1", ((10.0, 10.0 + length),), length, (440000.0, 4460000.0)
    )
    JsonInfrastructureCrossingSink(directory).write(
        [MunicipalInfrastructureCrossings(code, "metodo-sintetico", FINGERPRINT, 0, (record,))]
    )
    return directory / f"{code}.json"


def _run(capsys: pytest.CaptureFixture[str], directory: Path, *codes: str) -> tuple[int, str, str]:
    argv = ["datos-privados", "subir-cruces", "--cruces", str(directory)]
    for code in codes or (INE,):
        argv += ["--municipio", code]
    args = cli._build_parser().parse_args(argv)
    result = int(args.func(args))
    out, err = capsys.readouterr()
    return result, out, err


def _fake(monkeypatch: pytest.MonkeyPatch) -> FakePrivateDataPublisher:
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    return publisher


def test_ca1_sube_el_fichero_como_adjunto_y_luego_sin_cambios(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un municipio con fichero interno válido de #745, cuando se ejecuta
    `datos-privados subir-cruces --municipio <ine>` y su sha256 no es el de la entrada vigente en
    `catalogo/backoffice_cruces.json`, entonces valida el fichero con el lector de #745, publica
    la release con el fichero como adjunto (`disposicion: fichero`, destino
    `derived/backoffice/cruces_infraestructura/<ine>.json`), escribe la procedencia y, el último,
    el catálogo. Con el mismo sha256 sale `sin_cambios` y no escribe nada."""
    publisher = _fake(monkeypatch)
    source = _write(tmp_path / "cruces")
    code, out, _ = _run(capsys, tmp_path / "cruces")
    assert code == 0
    assert LINE.fullmatch(out) is not None
    assert publisher.calls == ["catalog_blob", "release", "provenance", "catalog"]
    assert list(publisher.assets.values()) == [source.read_bytes()]
    assert next(iter(publisher.assets)).endswith(".json")
    assert publisher.catalog is not None
    catalog = parse_catalog(CatalogDocument("backoffice_cruces.json", publisher.catalog))
    (entry,) = catalog.entries
    assert entry.layout is EntryLayout.FILE
    assert entry.destination == f"derived/backoffice/cruces_infraestructura/{INE}.json"
    assert len(publisher.files) == 1
    before = list(publisher.calls)
    code, out, _ = _run(capsys, tmp_path / "cruces")
    assert (code, out) == (0, f"{INE}: sin cambios\n")
    assert publisher.calls == [*before, "catalog_blob"]


def test_ca2_sin_fichero_o_no_valido_falla_y_los_demas_siguen(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin fichero interno, o con uno no válido, el municipio sale `fallo` con un motivo fijo y
    los demás siguen."""
    _fake(monkeypatch)
    directory = tmp_path / "cruces"
    _write(directory, "28044")
    (directory / "28045.json").write_text("{no es json", encoding="utf-8")
    code, out, err = _run(capsys, directory, "28043", "28045", "28044")
    assert code == 1
    assert "FALLO 28043: no hay fichero interno de cruces" in err
    assert "FALLO 28045: el fichero interno de cruces no es válido" in err
    assert "28044: subido " in out
    assert "no es json" not in err


def test_ca3_se_niega_en_ci_y_no_filtra(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se niega con `CI` o `GITHUB_ACTIONS`, como `subir-paquetes`, y ninguna salida lleva ids,
    km ni rutas de `data/`: solo recuentos y el id de entrada."""
    publisher = _fake(monkeypatch)
    directory = tmp_path / "cruces"
    _write(directory)
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.setenv(name, "")
        code, out, err = _run(capsys, directory)
        monkeypatch.delenv(name)
        assert (code, out) == (1, "")
        assert err
    assert publisher.calls == []
    code, out, err = _run(capsys, directory)
    assert code == 0
    for leak in (PUBLIC_ID, "vp-1", "data/", str(tmp_path), "440000"):
        assert leak not in out + err


def test_ca4_el_catalogo_valida_junto_al_de_paquetes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`catalogo/backoffice_cruces.json` valida con `parse_catalog` y con `validate_catalog_set`
    junto a los demás catálogos (los destinos no se pisan con `backoffice_paquetes`)."""
    packages = _fake(monkeypatch)
    root = ready(capsys, tmp_path)
    assert upload_packages(capsys, root)[0] == 0
    crossings = FakePrivateDataPublisher()
    monkeypatch.setattr(cli, "build_package_publisher", lambda: crossings)
    _write(tmp_path / "cruces")
    assert _run(capsys, tmp_path / "cruces")[0] == 0
    assert packages.catalog is not None and crossings.catalog is not None
    parsed = [
        parse_catalog(CatalogDocument("backoffice_paquetes.json", packages.catalog)),
        parse_catalog(CatalogDocument("backoffice_cruces.json", crossings.catalog)),
    ]
    assert len(validate_catalog_set(parsed)) == 2


def test_ca5_la_plantilla_sincroniza_y_pasa_los_cruces() -> None:
    """La plantilla `desplegar-backoffice.yml` se dispara también con un `push` de
    `catalogo/backoffice_cruces.json`, sincroniza `--fuente backoffice_cruces` solo si ese
    catálogo existe (sin él, el despliegue sigue sin cruces) y pasa
    `--cruces data/derived/backoffice/cruces_infraestructura` a `preparar-despliegue-backoffice`."""
    text = (ROOT / "docs/plantillas/paso-comun-datos/desplegar-backoffice.yml").read_text(
        encoding="utf-8"
    )
    assert "- catalogo/backoffice_cruces.json" in text.split("workflow_dispatch:")[0]
    guard = "if [ -f ../privado/catalogo/backoffice_cruces.json ]; then"
    assert guard in text
    assert text.index(guard) < text.index("datos-privados sincronizar --fuente backoffice_cruces")
    command = text[text.index("preparar-despliegue-backoffice \\") :]
    assert "--cruces data/derived/backoffice/cruces_infraestructura" in command.split("\n\n")[0]
    assert "steps.cruces.outputs.fase" in text


def test_ca6_la_subida_reutiliza_la_de_paquetes_parametrizada() -> None:
    """La subida reutiliza la de `subir-paquetes` parametrizada por fuente (lección de #567:
    valores por defecto de los candidatos); los tests de #652 pasan sin tocar sus aserciones."""
    assert package_upload.INFRASTRUCTURE_CROSSINGS.source == "backoffice_cruces"
    assert package_upload.CANDIDATE_PACKAGES.source == "backoffice_paquetes"
    text = (ROOT / "src/parcel_intel/application/upload_infrastructure_crossings.py").read_text(
        encoding="utf-8"
    )
    assert "build_package_upload(" in text
    assert "kind=_KIND" in text


def _section(text: str, title: str) -> str:
    start = text.index(title)
    end = text.find("\n### ", start + 1)
    return text[start : end if end != -1 else len(text)]


def test_ca7_la_subida_es_paso_de_la_sesion_local_no_del_fundador() -> None:
    """Sin pasos manuales del fundador: `docs/comandos.md` y `docs/runbook-backoffice.md`
    documentan `subir-cruces` como paso obligatorio de la pasada de publicación que ejecuta la
    sesión local de Claude Code cuando el fundador pide publicar, y no como acción del
    fundador."""
    runbook = (ROOT / "docs/runbook-backoffice.md").read_text(encoding="utf-8")
    section = _section(runbook, "### Subir los cruces con infraestructura")
    assert "datos-privados subir-cruces" in section
    assert "paso obligatorio de la pasada de" in section
    assert "sesión local de Claude Code" in section
    assert "publicar-discrepancias" in section
    comandos = (ROOT / "docs/comandos.md").read_text(encoding="utf-8")
    start = comandos.index("# Subir los cruces con infraestructura al repo privado")
    block = comandos[start : comandos.index("subir-cruces --municipio 28043", start)]
    assert "PASO OBLIGATORIO de la pasada de publicación" in block
    assert "sesión local de Claude Code" in block
    for text in (section, block):
        assert not re.search(r"(?i)lo (lanza|ejecuta|sube) el fundador", text)
        assert not re.search(r"(?i)el fundador (lanza|ejecuta|sube) ", text)


def test_ca8_el_runbook_da_a_la_sesion_local_la_instruccion_de_copia() -> None:
    """Dado que el fundador pide en la sesión local copiar la plantilla al repo privado,
    entonces el runbook da a esa sesión la instrucción exacta (qué fichero va a qué ruta del
    repo privado y con qué `gh`/git local), redactada para la sesión local, no como tarea del
    fundador."""
    runbook = (ROOT / "docs/runbook-backoffice.md").read_text(encoding="utf-8")
    section = _section(runbook, "### Copiar la plantilla al repo privado")
    template = "docs/plantillas/paso-comun-datos/"
    assert "instrucción para la sesión local" in section
    assert "Cuando el fundador pide en la sesión local" in section
    assert f"`{template}desplegar-backoffice.yml` a `.github/workflows/" in section
    assert f"`{template}comprobar-cierre.sh` a `.github/scripts/" in section
    assert "gh repo clone" in section
    assert "git push" in section
    assert "Nunca lo hace un" in section
    assert "El fundador copia" not in runbook
    header = (ROOT / template / "desplegar-backoffice.yml").read_text(encoding="utf-8")
    assert "El fundador lo copia" not in header


def test_ca9_ningun_workflow_publico_toca_el_repo_privado() -> None:
    """Ningún workflow de `.github/workflows/` referencia `subir-cruces` ni el repo
    `paso-comun-datos` con `gh` (ADR 0055 §5 y CLAUDE.md)."""
    for path in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
        text = path.read_text(encoding="utf-8")
        assert "subir-cruces" not in text, path.name
        for line in text.splitlines():
            if "paso-comun-datos" in line:
                assert "gh " not in line, path.name
