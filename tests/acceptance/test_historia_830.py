"""Aceptación de la historia #830: subir la entrada de publicación al repo privado (hija A de
#823, ADR 0146). Todo con publicador falso, fixture sintética y `tmp_path`; nada llama a `gh`,
a git ni a la red, ni toca el `data/` real."""

import io
import json
import re
import tarfile
from collections.abc import Sequence
from pathlib import Path
from typing import BinaryIO

import pytest

from parcel_intel.adapters.private_data import CommandResult, LocalPrivateDataArea
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.application.sync_private_data import SyncPrivateDataUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain.package_upload import PUBLICATION_HISTORIC, PUBLICATION_INPUTS
from parcel_intel.domain.private_catalog import (
    CatalogDocument,
    EntryLayout,
    SyncOutcome,
    parse_catalog,
    validate_catalog_set,
)
from parcel_intel.domain.republication import (
    PUBLICATION_INPUT_MEMBERS,
    PublicationInputManifest,
    published_fingerprint,
    published_paths,
    required_input_members,
)
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.application.fake_private_data_store import FakePrivateDataStore
from tests.fixtures.backoffice.subir import COMMIT, clear_env, patch_world
from tests.fixtures.publicacion_entrada.generar import (
    INE,
    SENTINEL_ID,
    SENTINEL_REF,
    write_derived,
    write_json,
    write_published,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ENTRY_LINE = (
    rf"^{INE}: subido (publicacion-entrada-{INE}-20261207-[0-9a-f]{{8}}) "
    r"\((\d+) miembros, (\d+) bytes\)\n$"
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakePrivateDataPublisher:
    write_derived(tmp_path / "derived")
    write_published(tmp_path / "site")
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    return publisher


def _run(capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    argv = [
        "datos-privados",
        "subir-entrada-publicacion",
        "--derivados",
        str(tmp_path / "derived"),
        "--publicado",
        str(tmp_path / "site"),
        "--cache-historico",
        str(tmp_path / "historico"),
        *extra,
    ]
    args = cli._build_parser().parse_args(argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _tar(publisher: FakePrivateDataPublisher) -> dict[str, bytes]:
    (payload,) = publisher.assets.values()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        members = {}
        for info in archive.getmembers():
            handle = archive.extractfile(info)
            assert handle is not None
            members[info.name] = handle.read()
        return members


def test_ca1_arma_una_entrada_reproducible_con_manifiesto(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`datos-privados subir-entrada-publicacion --municipio <ine>` arma un `.tar.gz`
    reproducible (mismos bytes al repetir) cuyo árbol es espejo de `data/derived/` con
    exactamente los miembros de `PUBLICATION_INPUT_MEMBERS(<ine>)` presentes y `manifiesto.json`
    (`entrada_publicacion@1`: municipio, commit, fecha, miembros con sha256 y bytes,
    `huella_publicado`). Falta un miembro obligatorio → `FALLO <ine>: entrada incompleta` (texto
    fijo, sin rutas) y no sube nada."""
    publisher = _world(tmp_path, monkeypatch)
    # Un miembro opcional ausente: la entrada lleva solo los presentes.
    (tmp_path / "derived" / "validacion" / "medicion.json").unlink()
    code, out, err = _run(capsys, tmp_path, "--municipio", INE)
    assert (code, err) == (0, "")
    assert re.fullmatch(ENTRY_LINE, out) is not None
    members = _tar(publisher)
    expected = set(PUBLICATION_INPUT_MEMBERS(INE)) - {"validacion/medicion.json"}
    assert set(members) == expected | {"manifiesto.json"}
    for path in expected:
        assert members[path] == (tmp_path / "derived" / path).read_bytes()
    manifest = PublicationInputManifest.from_mapping(json.loads(members["manifiesto.json"]))
    assert manifest.municipality_code == INE and manifest.commit == COMMIT
    assert {path for path, _, _ in manifest.members} == expected
    assert manifest.published_fingerprint == published_fingerprint(
        INE, {p: (tmp_path / "site" / p).read_bytes() for p in published_paths(INE)}
    )
    # Reproducible: el mismo estado da los mismos bytes (misma entrada, sin cambios).
    before = list(publisher.calls)
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE)
    assert (code, out) == (0, f"{INE}: sin cambios\n")
    assert publisher.calls == [*before, "catalog_blob"]
    # Falta un miembro obligatorio: texto fijo, sin rutas y sin llamadas.
    fresh = FakePrivateDataPublisher()
    monkeypatch.setattr(cli, "build_package_publisher", lambda: fresh)
    missing = required_input_members(INE)[3]
    (tmp_path / "derived" / missing).unlink()
    code, out, err = _run(capsys, tmp_path, "--municipio", INE)
    assert (code, out) == (1, "")
    assert err == f"FALLO {INE}: entrada incompleta\n"
    assert fresh.calls == []


def test_ca3_sube_en_orden_sustituye_la_vigente_y_mismo_sha_no_escribe(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sube release, adjunto, procedencia y catálogo `publicacion_entradas` en el orden de
    `subir-paquetes`; la entrada vigente anterior pasa a `sustituido_por`; mismo sha256 →
    `<ine>: sin cambios`, sin escribir."""
    publisher = _world(tmp_path, monkeypatch)
    assert _run(capsys, tmp_path, "--municipio", INE)[0] == 0
    assert publisher.calls == ["catalog_blob", "release", "provenance", "catalog"]
    assert publisher.catalog is not None
    catalog = parse_catalog(CatalogDocument("publicacion_entradas.json", publisher.catalog))
    (entry,) = catalog.entries
    assert entry.source == "publicacion_entradas" == PUBLICATION_INPUTS.source
    assert entry.layout is EntryLayout.TAR
    assert entry.destination == f"derived/publicacion_entrada/{INE}"
    assert entry.municipality_code == INE and entry.replaced_by is None
    assert list(publisher.files) == [entry.provenance.path]
    provenance = json.loads(next(iter(publisher.files.values())))
    assert provenance["comando"] == "datos-privados subir-entrada-publicacion"
    assert provenance["municipio_ine"] == INE and provenance["commit_publico"] == COMMIT
    # Otro contenido: nueva entrada y la anterior queda sustituida.
    write_json(tmp_path / "derived" / required_input_members(INE)[0], {"cambia": 1})
    assert _run(capsys, tmp_path, "--municipio", INE)[0] == 0
    assert publisher.catalog.count(b"sustituido_por") == 1
    assert (
        len(parse_catalog(CatalogDocument("publicacion_entradas.json", publisher.catalog)).entries)
        == 2
    )


def test_ca4_historico_sube_la_cache_sin_municipio(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--historico` sube `data/raw/ign_planimetrias` como
    `publicacion-historico-<AAAAMMDD>-<sha8>.tar.gz`, catálogo `publicacion_historico`, destino
    `raw/ign_planimetrias`, sin `municipio_ine` (campo `scope` de `UploadKind`)."""
    publisher = _world(tmp_path, monkeypatch)
    cache = tmp_path / "historico"
    (cache / "serie").mkdir(parents=True)
    (cache / "serie" / "a.jpg").write_bytes(b"imagen-a")
    (cache / "b.jpg").write_bytes(b"imagen-b")
    code, out, err = _run(capsys, tmp_path, "--historico")
    assert (code, err) == (0, "")
    assert re.fullmatch(
        r"histórico: subido (publicacion-historico-20261207-[0-9a-f]{8}) "
        r"\(2 ficheros, \d+ bytes\)\n",
        out,
    )
    assert PUBLICATION_HISTORIC.scope == "todo"
    assert publisher.catalog is not None
    (entry,) = parse_catalog(
        CatalogDocument("publicacion_historico.json", publisher.catalog)
    ).entries
    assert entry.source == "publicacion_historico"
    assert entry.destination == "raw/ign_planimetrias" and entry.municipality_code is None
    assert b"municipio_ine" not in publisher.catalog
    (asset_key,) = publisher.assets
    assert asset_key.endswith(f"{entry.entry_id}.tar.gz")
    assert _run(capsys, tmp_path, "--historico")[1] == "histórico: sin cambios\n"
    # Sin caché: fallo de texto fijo.
    for path in sorted(cache.rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    code, _, err = _run(capsys, tmp_path, "--historico")
    assert (code, err) == (1, "FALLO histórico: no hay caché histórica\n")


def test_ca5_se_niega_en_ci_sin_acceso_generico_y_sin_fugas(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con `CI` o `GITHUB_ACTIONS` definidas se niega y sale con 1 sin llamar a `gh`, sin
    excepción por `GITHUB_REPOSITORY`. Sin acceso: mensaje genérico. Ninguna salida, etiqueta,
    nombre de adjunto ni campo del catálogo lleva `candidate_id`, referencias catastrales ni
    titularidad."""
    publisher = _world(tmp_path, monkeypatch)

    def forbidden() -> object:
        raise AssertionError("no debe construirse el publicador")

    monkeypatch.setattr(cli, "build_package_publisher", forbidden)
    for name in ("CI", "GITHUB_ACTIONS"):
        for repository in (None, cli.PRIVATE_DATA_REPO):
            monkeypatch.setenv(name, "")
            if repository is not None:
                monkeypatch.setenv("GITHUB_REPOSITORY", repository)
            code, out, err = _run(capsys, tmp_path, "--municipio", INE)
            assert (code, out) == (1, "")
            assert err == cli.PRIVATE_UPLOAD_REFUSAL + "\n"
            monkeypatch.delenv(name)
            monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    # Sin acceso: el stderr del ejecutor falso lleva centinelas y no llega a ninguna salida.
    leak = f"{cli.PRIVATE_DATA_REPO} {SENTINEL_ID} {SENTINEL_REF}".encode()

    def failing(
        args: Sequence[str], *, timeout: float | None, stdout: BinaryIO | None
    ) -> CommandResult:
        return CommandResult(1, b"", b"HTTP 401 " + leak)

    gh = GhCliPrivateDataPublisher("x/y", runner=failing, which=lambda name: "/usr/bin/gh")
    monkeypatch.setattr(cli, "build_package_publisher", lambda: gh)
    code, out, err = _run(capsys, tmp_path, "--municipio", INE)
    assert (code, out) == (1, "")
    assert err == cli.PRIVATE_UPLOAD_NO_ACCESS + "\n"
    # Éxito con el doble: nada de lo subido lleva ids ni referencias fuera de los ficheros.
    monkeypatch.setattr(cli, "build_package_publisher", lambda: publisher)
    code, out, err = _run(capsys, tmp_path, "--municipio", INE)
    assert code == 0
    visible = out + err + (publisher.catalog or b"").decode()
    visible += "".join(publisher.assets) + "".join(publisher.files)
    visible += "".join(content.decode() for content in publisher.files.values())
    for sentinel in (SENTINEL_ID, SENTINEL_REF, str(tmp_path)):
        assert sentinel not in visible


def test_ca6_sincronizar_coloca_la_entrada_en_derived(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`datos-privados sincronizar --fuente publicacion_entradas` coloca la entrada en
    `data/derived/publicacion_entrada/<ine>/` (almacén falso)."""
    publisher = _world(tmp_path, monkeypatch)
    assert _run(capsys, tmp_path, "--municipio", INE)[0] == 0
    repo, assets = tmp_path / "repo", tmp_path / "assets"
    assert publisher.catalog is not None
    (repo / "catalogo").mkdir(parents=True)
    (repo / "catalogo" / "publicacion_entradas.json").write_bytes(publisher.catalog)
    for path, content in publisher.files.items():
        write = repo / path
        write.parent.mkdir(parents=True, exist_ok=True)
        write.write_bytes(content)
    for key, payload in publisher.assets.items():
        target = assets / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
    data = tmp_path / "data"
    store = FakePrivateDataStore(repo_dir=repo, assets_dir=assets)
    summary = SyncPrivateDataUseCase(store, LocalPrivateDataArea(data)).execute(
        frozenset({"publicacion_entradas"})
    )
    assert [result.outcome for result in summary.results] == [SyncOutcome.DOWNLOADED]
    placed = data / "derived" / "publicacion_entrada" / INE
    assert (placed / "manifiesto.json").is_file()
    for member in required_input_members(INE):
        assert (placed / member).read_bytes() == (tmp_path / "derived" / member).read_bytes()
    # Los dos catálogos nuevos valen junto con `validate_catalog_set`.
    assert (
        len(
            validate_catalog_set(
                [parse_catalog(CatalogDocument("publicacion_entradas.json", publisher.catalog))]
            )
        )
        == 1
    )


def test_ca7_documentacion_adr_y_ningun_workflow_la_nombra() -> None:
    """`docs/comandos.md` documenta el subcomando como paso obligatorio de la pasada de
    publicación (de la sesión local, tras `publicar-*`, junto a `subir-cruces`); ADR 0146 creado
    tal cual del borrador de #823 §9; ADR 0055 gana la nota de enmienda de §4. Ningún workflow
    nombra `subir-entrada-publicacion`."""
    commands = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    start = commands.index("# Subir la entrada de publicación")
    block = commands[start : start + 4500]
    for word in (
        "obligatorio",
        "sesión local",
        "publicar-candidatos",
        "subir-cruces",
        "--historico",
    ):
        assert word in block, word
    (adr,) = (ROOT / "docs" / "adr").glob("0146-*.md")
    text = adr.read_text(encoding="utf-8")
    assert text.startswith("# ADR 0146")
    for part in (
        "entrada_publicacion@1",
        "huella_publicado@1",
        "Opciones",
        "Consecuencias",
        "No verificado",
    ):
        assert part in text, part
    amended = next((ROOT / "docs" / "adr").glob("0055-*.md")).read_text(encoding="utf-8")
    assert "ADR 0146" in amended and "Enmienda" in amended
    for workflow in (ROOT / ".github" / "workflows").iterdir():
        assert "subir-entrada-publicacion" not in workflow.read_text(encoding="utf-8")
