# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #776 — los paquetes de franjas viajan al repo privado y al despliegue automático.

Publicador, commit y fecha FALSOS sobre la fixture sintética de franjas de #771 copiada en
`tmp_path`. Nada llama a `gh` ni al repo privado."""

import argparse
import hashlib
import json
import re
import shutil
import tarfile
from io import BytesIO
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import strip_review_texts as review_texts
from parcel_intel.domain.private_catalog import (
    CatalogDocument,
    EntryLayout,
    ReleaseAsset,
    parse_catalog,
)
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.ayudantes import run as run_candidate_packages
from tests.fixtures.backoffice.subir import COMMIT, TODAY, clear_env, patch_world
from tests.fixtures.backoffice_franjas.generar import DESTINO, approved_mark
from tests.infra.nodo_revision import WORKER
from tests.strip_review_support import INE

pytestmark = pytest.mark.acceptance

LINE = re.compile(
    rf"^{INE}: subido (backoffice-franjas-{INE}-20261207-[0-9a-f]{{8}}) "
    r"\((\d+) paquetes, (\d+) bytes\)\n$"
)


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", approved_mark())


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _franjas(tmp_path: Path) -> Path:
    target = tmp_path / "franjas"
    shutil.copytree(DESTINO, target)
    return target


def _subir(capsys: pytest.CaptureFixture[str], franjas: Path) -> tuple[int, str, str]:
    return _run(
        capsys,
        *("datos-privados", "subir-paquetes", "--fuente", "franjas", "--municipio", INE),
        *("--paquetes-franjas", str(franjas)),
    )


def _huella(text: str) -> str:
    return next(line for line in text.splitlines() if line.startswith("huella:"))


def _preparar(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str
) -> tuple[int, str, str]:
    (tmp_path / "pub").mkdir(exist_ok=True)
    return _run(
        capsys,
        "preparar-despliegue-backoffice",
        *("--municipio-indicios", INE),
        *("--publicado", str(tmp_path / "pub")),
        *("--paquetes", str(tmp_path / "paquetes")),
        *("--paquetes-indicios", str(tmp_path / "indicios")),
        *("--worker", str(WORKER)),
        *("--salida", str(tmp_path / "despliegue")),
        *extra,
    )


def test_ca1_sube_valida_y_cataloga_las_franjas(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. `datos-privados subir-paquetes --fuente franjas --municipio <ine> [--paquetes-franjas DIR]` valida los paquetes con la barrera de #774 y sube `backoffice-franjas-<ine>-<AAAAMMDD>-<sha8>` con catálogo `catalogo/backoffice_franjas.json` y destino `derived/backoffice/paquetes_franjas/<ine>/`. Con el mismo sha256 imprime `<ine>: sin cambios`."""
    franjas = _franjas(tmp_path)
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    code, out, err = _subir(capsys, franjas)
    assert code == 0, err
    match = LINE.match(out)
    assert match is not None, out
    entry_id = match.group(1)
    assert publisher.calls == ["catalog_blob", "release", "provenance", "catalog"]
    asset = publisher.assets[f"{entry_id}/{entry_id}.tar.gz"]
    assert hashlib.sha256(asset).hexdigest()[:8] == entry_id[-8:]
    with tarfile.open(fileobj=BytesIO(asset), mode="r:gz") as archive:
        names = archive.getnames()
    assert names == sorted(names) and "indice.json" in names
    assert any("/" in name for name in names)  # una subcarpeta por señal
    assert int(match.group(2)) == len(names) - 1
    catalog = parse_catalog(CatalogDocument("backoffice_franjas.json", publisher.catalog or b""))
    (entry,) = catalog.entries
    assert entry.layout is EntryLayout.TAR
    assert entry.destination == f"derived/backoffice/paquetes_franjas/{INE}"
    assert entry.storage == ReleaseAsset(entry_id, f"{entry_id}.tar.gz")
    assert entry.url == f"https://github.com/murcialito/paso-comun/tree/{COMMIT}"
    assert entry.downloaded_on == TODAY and entry.source == "backoffice_franjas"
    assert entry.municipality_code == INE and entry.replaced_by is None
    assert json.loads(publisher.catalog or b"")["entradas"][0]["publicable"] is False
    assert list(publisher.files) == [f"procedencia/backoffice_franjas/{entry_id}.procedencia.json"]
    # Mismo contenido, otro día: sin cambios y sin publicar nada más.
    calls = len(publisher.calls)
    code, out, err = _subir(capsys, franjas)
    assert code == 0, err
    assert out == f"{INE}: sin cambios\n"
    assert publisher.calls[calls:] == ["catalog_blob"]


def test_ca1_paquete_que_no_vale_no_sube_y_las_guardas_siguen(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1 (guardas). Mismas guardas que hoy: se niega con `CI`/`GITHUB_ACTIONS`, y un paquete que no pasa la barrera no se sube."""
    franjas = _franjas(tmp_path)
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    monkeypatch.setenv("CI", "true")
    code, out, err = _subir(capsys, franjas)
    assert code == 1 and out == "" and publisher.calls == []
    assert err == cli.PRIVATE_UPLOAD_REFUSAL + "\n"
    monkeypatch.delenv("CI")
    victim = next(p for p in sorted((franjas / INE).rglob("*.json")) if p.name != "indice.json")
    document = json.loads(victim.read_text(encoding="utf-8"))
    document["propietario"] = "dato que no debe estar"
    victim.write_text(json.dumps(document), encoding="utf-8")
    code, out, err = _subir(capsys, franjas)
    assert code == 1 and out == ""
    assert re.fullmatch(rf"FALLO {INE}: \d+ problemas en los paquetes\n", err), err
    assert "release" not in publisher.calls and "catalog" not in publisher.calls


def test_ca2_preparar_incluye_las_franjas_y_sin_directorio_es_como_antes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. `preparar-despliegue-backoffice --paquetes-franjas DIR` incluye todos los municipios con índice bajo ese directorio. Sin directorio, la huella y la salida son las de antes. Con franjas imprime `franjas: <ine,…> (<n> ficheros)`."""
    franjas = _franjas(tmp_path)
    code, _, err = run_candidate_packages(capsys, tmp_path)
    assert code == 0, err
    capsys.readouterr()
    code, base_out, err = _preparar(
        capsys, tmp_path, "--todos-los-paquetes", "--paquetes-franjas", str(tmp_path / "no-hay")
    )
    assert code == 0, err
    assert "franjas:" not in base_out
    code, out, err = _preparar(
        capsys, tmp_path, "--todos-los-paquetes", "--paquetes-franjas", str(franjas)
    )
    assert code == 0, err
    line = next(item for item in out.splitlines() if item.startswith("franjas:"))
    assert re.fullmatch(rf"franjas: {INE} \(\d+ ficheros\)", line), line
    assert (tmp_path / "despliegue/public/paquetes-franjas" / INE / "indice.json").is_file()
    assert _huella(out) != _huella(base_out)


def test_ca2_paquete_de_franjas_que_no_vale_sale_con_4(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Un paquete que no vale sale con 4 (`FALLO armado: <N> problemas en franjas de <ine>`)."""
    franjas = _franjas(tmp_path)
    victim = next(p for p in sorted((franjas / INE).rglob("*.json")) if p.name != "indice.json")
    victim.write_text("{}", encoding="utf-8")
    code, out, err = _preparar(capsys, tmp_path, "--paquetes-franjas", str(franjas))
    assert code == 4, err
    assert re.search(rf"FALLO armado: \d+ problemas en franjas de {INE}\n", err), err


def test_ca3_municipio_con_franjas_y_sin_indicios_publicados_se_arma(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Un municipio con franjas y sin indicios publicados se arma (las franjas no dependen de lo publicado)."""
    franjas = _franjas(tmp_path)
    code, out, err = _preparar(capsys, tmp_path, "--paquetes-franjas", str(franjas))
    assert code == 0, err
    assert f"sin indicios publicados: {INE}" in out
    assert f"franjas: {INE} (" in out
    assert "candidatos: ninguno" in out


def test_ca4_el_runbook_pide_sincronizar_backoffice_franjas() -> None:
    """CA4. El runbook del backoffice documenta que el workflow privado debe sincronizar la fuente `backoffice_franjas`."""
    text = (Path(__file__).parents[2] / "docs" / "runbook-backoffice.md").read_text("utf-8")
    assert "backoffice_franjas" in text
    assert "subir-paquetes --fuente franjas" in text


def test_plantilla_del_workflow_privado_sincroniza_y_pasa_las_franjas() -> None:
    """Complemento de CA4: la plantilla `desplegar-backoffice.yml` del repo privado baja la fuente
    `backoffice_franjas` y pasa `--paquetes-franjas` solo cuando hay catálogo de franjas."""
    text = (
        Path(__file__).parents[2]
        / "docs"
        / "plantillas"
        / "paso-comun-datos"
        / "desplegar-backoffice.yml"
    ).read_text("utf-8")
    assert "datos-privados sincronizar --fuente backoffice_franjas" in text
    assert "--paquetes-franjas data/derived/backoffice/paquetes_franjas" in text
    assert text.count("if [ -f ../privado/catalogo/backoffice_franjas.json ]") == 2
    assert "catalogo/backoffice_franjas.json" in text.split("workflow_dispatch:")[0]
