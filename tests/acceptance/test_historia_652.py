"""Historia #652 — `datos-privados subir-paquetes` (hija B de #649): sube los paquetes de
evidencia de los candidatos al repo privado.

Todo con publicador, ejecutor de `gh` y almacén FALSOS sobre la fixture SINTÉTICA de #393 en
`tmp_path`. Nada llama a `gh` ni al repo privado. Un fixture autouse quita `CI`,
`GITHUB_ACTIONS` y `GITHUB_REPOSITORY`; los tests de la negativa los vuelven a poner.
"""

import gzip
import hashlib
import json
import os
import re
import shutil
import tarfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import BinaryIO

import pytest

from parcel_intel.adapters.private_data import CommandResult, LocalPrivateDataArea
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.adapters.private_data.package_archive import ReproducibleTarArchiver
from parcel_intel.application.sync_private_data import SyncPrivateDataUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain.private_catalog import (
    CatalogDocument,
    EntryLayout,
    ReleaseAsset,
    SyncOutcome,
    find_ownership_markers,
    parse_catalog,
)
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.application.fake_private_data_store import FakePrivateDataStore
from tests.fixtures.backoffice.generar import INE
from tests.fixtures.backoffice.subir import (
    COMMIT,
    SENTINEL,
    TODAY,
    OtherBytesArchiver,
    catalog_of,
    clear_env,
    gh_publisher,
    patch_world,
    ready,
    upload,
)

pytestmark = pytest.mark.acceptance

OTHER_INE = "28044"
LINE = re.compile(
    rf"^{INE}: subido (backoffice-paquetes-{INE}-20261207-[0-9a-f]{{8}}) "
    r"\((\d+) paquetes, (\d+) bytes\)\n$"
)
FAKE_REPO = "propietario-sintetico/repo-sintetico"


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _published(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, FakePrivateDataPublisher]:
    packages = ready(capsys, tmp_path)
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    return packages, publisher


def test_ca1_sube_valida_empaqueta_publica_y_anota(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Dados paquetes válidos en `data/derived/backoffice/paquetes/<ine>/` y un
    publicador falso, cuando se ejecuta `datos-privados subir-paquetes --municipio <ine>`,
    entonces el comando valida con la misma barrera que `armar-backoffice`, arma
    `<id>.tar.gz` con `id = backoffice-paquetes-<ine>-<AAAAMMDD>-<sha8>`, publica la release
    `<id>` con ese adjunto, escribe `procedencia/backoffice_paquetes/<id>.procedencia.json` y
    después `catalogo/backoffice_paquetes.json`, con la entrada nueva y `sustituido_por` en la
    anterior del municipio. La entrada valida con `parse_catalog` y lleva `formato: tar`,
    `destino: derived/backoffice/paquetes/<ine>`, `publicable: false`, licencia, restricciones
    y `url` = árbol del commit público. Imprime `<ine>: subido <id> (<N> paquetes, <bytes>
    bytes)`."""
    packages, publisher = _published(capsys, tmp_path, monkeypatch)
    code, out, err = upload(capsys, packages)
    assert code == 0, err
    match = LINE.match(out)
    assert match is not None, out
    entry_id = match.group(1)
    assert int(match.group(2)) == len(list(packages.glob(f"{INE}/*.json"))) - 1
    assert publisher.calls == ["catalog_blob", "release", "provenance", "catalog"]
    asset = publisher.assets[f"{entry_id}/{entry_id}.tar.gz"]
    assert hashlib.sha256(asset).hexdigest()[:8] == entry_id[-8:]
    assert int(match.group(3)) == len(asset)
    assert list(publisher.files) == [f"procedencia/backoffice_paquetes/{entry_id}.procedencia.json"]
    assert publisher.expected_blobs == [None, None]  # procedencia nueva y catálogo nuevo
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", publisher.catalog or b""))
    (entry,) = catalog.entries
    assert entry.layout is EntryLayout.TAR
    assert entry.destination == f"derived/backoffice/paquetes/{INE}"
    assert entry.storage == ReleaseAsset(entry_id, f"{entry_id}.tar.gz")
    assert entry.url == f"https://github.com/murcialito/paso-comun/tree/{COMMIT}"
    assert entry.downloaded_on == TODAY
    assert entry.license.startswith("Obra transformada propia (paquete@2, ADR 0080)")
    assert "solo uso interno" in entry.use_restrictions
    assert entry.municipality_code == INE and entry.replaced_by is None
    assert catalog_of(publisher)["entradas"][0]["publicable"] is False  # type: ignore[index]

    # Una versión nueva (otro sha256) sustituye a la vigente en el mismo commit del catálogo.
    monkeypatch.setattr(cli, "ReproducibleTarArchiver", OtherBytesArchiver)
    code, out, err = upload(capsys, packages)
    assert code == 0, err
    second = parse_catalog(CatalogDocument("backoffice_paquetes.json", publisher.catalog or b""))
    old, new = second.entries
    assert old.entry_id == entry_id and old.replaced_by == new.entry_id
    assert new.replaced_by is None and new.entry_id != entry_id


def test_ca2_tar_reproducible_y_sincronizar_lo_coloca_igual(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Dado el mismo directorio, cuando se empaqueta dos veces, entonces el `.tar.gz` es
    idéntico byte a byte: miembros en la raíz, ordenados, `mtime=0`, `uid=gid=0`, sin nombres
    de usuario, modo `0o644` y gzip sin nombre ni fecha. Además, `datos-privados sincronizar`
    (con un almacén falso) lo coloca en `data/derived/backoffice/paquetes/<ine>/` con los mismos
    bytes que el origen. Ese sha256 es el del catálogo."""
    packages, publisher = _published(capsys, tmp_path, monkeypatch)
    source = packages / INE
    first, second = tmp_path / "uno.tar.gz", tmp_path / "dos.tar.gz"
    sha_one, size_one = ReproducibleTarArchiver().archive(source, first)
    sha_two, _ = ReproducibleTarArchiver().archive(source, second)
    assert first.read_bytes() == second.read_bytes() and sha_one == sha_two
    assert size_one == first.stat().st_size
    raw = first.read_bytes()
    assert raw[4:8] == b"\0\0\0\0" and not raw[3] & 0x08  # sin fecha ni nombre en gzip
    with tarfile.open(first) as archive:
        members = archive.getmembers()
    names = [m.name for m in members]
    assert names == sorted(names) and all("/" not in n for n in names)
    assert names == sorted(p.name for p in source.iterdir())
    for member in members:
        assert member.isfile() and member.mode == 0o644 and member.mtime == 0
        assert (member.uid, member.gid, member.uname, member.gname) == (0, 0, "", "")
    assert gzip.decompress(raw)  # gzip válido

    code, out, err = upload(capsys, packages)
    assert code == 0, err
    entry_id = LINE.match(out).group(1)  # type: ignore[union-attr]
    catalog = parse_catalog(CatalogDocument("backoffice_paquetes.json", publisher.catalog or b""))
    (entry,) = catalog.entries
    assert entry.sha256 == sha_one and entry.size_bytes == size_one

    repo = tmp_path / "repo"
    (repo / "catalogo").mkdir(parents=True)
    (repo / "catalogo" / "backoffice_paquetes.json").write_bytes(publisher.catalog or b"")
    (repo / entry.provenance.path).parent.mkdir(parents=True)
    (repo / entry.provenance.path).write_bytes(publisher.files[entry.provenance.path])
    assets = tmp_path / "adjuntos" / entry_id
    assets.mkdir(parents=True)
    (assets / f"{entry_id}.tar.gz").write_bytes(publisher.assets[f"{entry_id}/{entry_id}.tar.gz"])
    store = FakePrivateDataStore(repo_dir=repo, assets_dir=tmp_path / "adjuntos")
    summary = SyncPrivateDataUseCase(
        store=store, area=LocalPrivateDataArea(tmp_path / "data")
    ).execute(None)
    assert [r.outcome for r in summary.results] == [SyncOutcome.DOWNLOADED], summary
    placed = tmp_path / "data" / "derived" / "backoffice" / "paquetes" / INE
    assert {p.name: p.read_bytes() for p in placed.iterdir()} == {
        p.name: p.read_bytes() for p in source.iterdir()
    }


def test_ca3_paquete_no_valido_falla_el_municipio_y_el_lote_sigue(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado un paquete no válido, cuando se sube, entonces ese municipio falla
    (`FALLO <ine>: …` sin nombres de fichero ni `candidate_id`), no se crea release ni se
    escribe nada en el privado, el lote sigue y sale con 1."""
    packages, publisher = _published(capsys, tmp_path, monkeypatch)
    shutil.copytree(packages / INE, packages / OTHER_INE)
    names = sorted(p.name for p in (packages / OTHER_INE).glob("*.json"))
    broken = next(n for n in names if n != "indice.json")
    (packages / OTHER_INE / broken).write_text('{"roto": true}', encoding="utf-8")
    code, out, err = upload(capsys, packages, OTHER_INE, INE)
    assert code == 1
    assert re.fullmatch(rf"FALLO {OTHER_INE}: \d+ problemas en los paquetes\n", err), err
    assert LINE.match(out), out  # el lote sigue con el municipio bueno
    assert publisher.calls.count("release") == 1  # solo el bueno
    assert all(OTHER_INE not in path for path in publisher.files)
    assert broken not in err and broken.removesuffix(".json") not in err + out
    assert ".json" not in err


def test_ca4_sin_cambios_no_llama_al_publicador(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4 (añadido por el arquitecto). Dado que el sha256 del tar coincide con el de la
    entrada vigente del municipio en el catálogo, cuando se sube, entonces imprime
    `<ine>: sin cambios` y no llama al publicador."""
    packages, publisher = _published(capsys, tmp_path, monkeypatch)
    assert upload(capsys, packages)[0] == 0
    publisher.calls.clear()
    before = publisher.catalog
    code, out, err = upload(capsys, packages)
    assert (code, out, err) == (0, f"{INE}: sin cambios\n", "")
    assert publisher.calls == ["catalog_blob"]  # solo la lectura del catálogo
    assert publisher.catalog == before


class _ScriptedGh:
    """`gh` falso que atiende las llamadas de la publicación en orden y las registra."""

    def __init__(self, tag_exists: bool = False, uploaded_size: int | None = None) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.tag_exists = tag_exists
        self.uploaded_size = uploaded_size
        self.size = 0

    def __call__(
        self, args: Sequence[str], *, timeout: float | None, stdout: BinaryIO | None
    ) -> CommandResult:
        argv = tuple(args)
        self.calls.append(argv)
        if argv[1:3] == ("release", "upload"):
            self.size = Path(argv[4]).stat().st_size
        if argv[1:3] == ("release", "view") and argv[-1] == "assets":
            size = self.size if self.uploaded_size is None else self.uploaded_size
            name = Path(self.calls[-2][4]).name
            listing = json.dumps({"assets": [{"name": name, "size": size}]})
            return CommandResult(0, listing.encode(), b"")
        if argv[1:3] == ("release", "view"):
            if self.tag_exists:  # publicada con otro contenido
                return CommandResult(0, b'{"isDraft": false, "assets": []}', b"")
            return CommandResult(1, b"", b"release not found")
        if argv[1:3] == ("api", "--method") and argv[-1].endswith("backoffice_paquetes.json"):
            return CommandResult(1, b"", b"gh: Not Found (HTTP 404)")
        if argv[1:3] == ("api", "--method"):
            return CommandResult(0, b"{}", b"")  # el repo es accesible
        return CommandResult(0, b"", b"")


def _kinds(calls: Sequence[tuple[str, ...]]) -> list[str]:
    kinds = []
    for argv in calls:
        if argv[1:3] == ("release", "view"):
            kinds.append("view-assets" if argv[-1] == "assets" else "view")
        elif argv[1] == "release":
            kinds.append(argv[2] + (":draft" if "--draft" in argv else ""))
        elif "PUT" in argv:
            kinds.append("put:" + argv[argv.index("PUT") + 1].rsplit("/", 1)[-1])
        else:
            kinds.append("get")
    return kinds


def test_ca5_orden_de_escritura_y_fallos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5 (añadido por el arquitecto). El orden de escritura es release en borrador →
    adjunto → publicar → procedencia → catálogo. Así, el `push` del catálogo (que dispara el
    workflow) llega cuando el adjunto ya existe. Lo comprueba un publicador falso que registra
    las llamadas. Si una llamada falla, no se hacen las siguientes, el mensaje es de texto fijo
    y sale con 1. Una etiqueta que ya existe es fallo y nunca se sobrescribe ni se borra. Si el
    blob del catálogo cambió entre la lectura y la escritura (`expected_blob` no casa), es
    fallo."""
    packages = ready(capsys, tmp_path)
    runner = _ScriptedGh()
    monkeypatch.setattr(cli, "build_package_publisher", lambda: gh_publisher(runner, FAKE_REPO))
    monkeypatch.setattr(cli, "_upload_head_commit", lambda: COMMIT)
    monkeypatch.setattr(cli, "_upload_today", lambda: TODAY)
    code, out, err = upload(capsys, packages)
    assert code == 0, err
    kinds = _kinds(runner.calls)
    # El orden relevante: borrador, adjunto, comprobación, publicar, procedencia, catálogo.
    order = ["create:draft", "upload", "view-assets", "edit"]
    assert [k for k in kinds if k in order] == order
    assert kinds.index("edit") < len(kinds) - 2
    assert kinds[-1] == "put:backoffice_paquetes.json"
    assert kinds[-2].endswith(".procedencia.json")
    assert not any("delete" in k for k in kinds)

    # Etiqueta que ya existe: fallo, sin crear ni subir ni escribir nada.
    existing = _ScriptedGh(tag_exists=True)
    monkeypatch.setattr(cli, "build_package_publisher", lambda: gh_publisher(existing, FAKE_REPO))
    code, out, err = upload(capsys, packages)
    assert (
        code == 1
        and err == f"FALLO {INE}: la etiqueta de la release ya existe con otro contenido\n"
    )
    assert _kinds(existing.calls) == ["get", "get", "view"]  # catálogo, acceso, etiqueta

    # Adjunto con otro tamaño: no se publica ni se escribe nada más.
    short = _ScriptedGh(uploaded_size=1)
    monkeypatch.setattr(cli, "build_package_publisher", lambda: gh_publisher(short, FAKE_REPO))
    code, _, err = upload(capsys, packages)
    assert code == 1 and "FALLO" in err
    short_kinds = _kinds(short.calls)
    assert "edit" not in short_kinds and not any(k.startswith("put") for k in short_kinds)

    # Fallos de cada paso del publicador falso: no se hacen las siguientes llamadas.
    for failing, expected in (
        ("release", ["catalog_blob", "release"]),
        ("provenance", ["catalog_blob", "release", "provenance"]),
        ("catalog", ["catalog_blob", "release", "provenance", "catalog"]),
    ):
        fake = FakePrivateDataPublisher(fail_on=failing)
        patch_world(monkeypatch, fake)
        code, out, err = upload(capsys, packages)
        assert code == 1 and err == f"FALLO {INE}: fallo simulado\n" and out == ""
        assert fake.calls == expected

    # El blob del catálogo cambió entre la lectura y la escritura.
    class Stale(FakePrivateDataPublisher):
        def commit_file(
            self, path: str, content: bytes, expected_blob: str | None, message: str
        ) -> None:
            if path.startswith("catalogo/"):
                self.blob = "blob-que-cambio"
            super().commit_file(path, content, expected_blob, message)

    stale = Stale(catalog=_seed_catalog(capsys, tmp_path, monkeypatch, packages))
    patch_world(monkeypatch, stale)
    monkeypatch.setattr(cli, "ReproducibleTarArchiver", OtherBytesArchiver)
    code, _, err = upload(capsys, packages)
    assert code == 1 and err.startswith(f"FALLO {INE}: ")
    assert stale.catalog != b"" and stale.calls[-1] == "catalog"


def _seed_catalog(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    packages: Path,
) -> bytes:
    seed = patch_world(monkeypatch)
    assert isinstance(seed, FakePrivateDataPublisher)
    assert upload(capsys, packages)[0] == 0
    assert seed.catalog is not None
    return seed.catalog


def _found(path: str | None) -> Callable[[str], str | None]:
    return lambda _name: path


def test_ca6_guarda_sin_acceso_y_sin_fugas(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) se niega y sale con 1 sin
    excepción por `GITHUB_REPOSITORY` y sin llamar a `gh`. Sin acceso (sin `gh`, sin sesión)
    imprime el texto genérico, sin nombrar el repo, y sale con 1. Un ejecutor falso cuyo stderr
    lleva el nombre del repo y un centinela prueba que ninguno de los dos llega a stdout ni a
    stderr (lección de #295). Un test estático del adapter prohíbe `shell=True`, `env=` y la
    palabra «token»."""
    packages = ready(capsys, tmp_path)

    def forbidden() -> object:
        raise AssertionError("no debe construirse el publicador")

    monkeypatch.setattr(cli, "build_package_publisher", forbidden)
    monkeypatch.setattr(cli, "_upload_head_commit", forbidden)
    for name in ("CI", "GITHUB_ACTIONS"):
        for repository in (None, cli.PRIVATE_DATA_REPO):
            monkeypatch.setenv(name, "")
            if repository is not None:
                monkeypatch.setenv("GITHUB_REPOSITORY", repository)
            code, out, err = upload(capsys, packages)
            assert (code, out) == (1, "")
            assert err == cli.PRIVATE_UPLOAD_REFUSAL + "\n"
            monkeypatch.delenv(name)
            monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)

    monkeypatch.setattr(cli, "_upload_head_commit", lambda: COMMIT)
    leak = f"{FAKE_REPO} {cli.PRIVATE_DATA_REPO} {SENTINEL}".encode()
    for stderr, which in (
        (b"HTTP 401 " + leak, "/usr/bin/gh"),
        (b"", None),
    ):

        def failing(
            args: Sequence[str],
            *,
            timeout: float | None,
            stdout: BinaryIO | None,
            reply: bytes = stderr,
        ) -> CommandResult:
            return CommandResult(1, b"", reply)

        publisher = GhCliPrivateDataPublisher(FAKE_REPO, runner=failing, which=_found(which))
        monkeypatch.setattr(cli, "build_package_publisher", lambda p=publisher: p)
        code, out, err = upload(capsys, packages)
        assert code == 1 and out == ""
        assert err == cli.PRIVATE_UPLOAD_NO_ACCESS + "\n"
        assert FAKE_REPO not in err and cli.PRIVATE_DATA_REPO not in err and SENTINEL not in err

    other = b"HTTP 500 " + leak

    def broken(
        args: Sequence[str], *, timeout: float | None, stdout: BinaryIO | None
    ) -> CommandResult:
        return CommandResult(1, b"", other)

    publisher = gh_publisher(_ScriptedGh(), FAKE_REPO)
    publisher._runner = broken
    monkeypatch.setattr(cli, "build_package_publisher", lambda: publisher)
    code, out, err = upload(capsys, packages)
    assert code == 1 and out == ""
    assert FAKE_REPO not in err + out and SENTINEL not in err + out
    assert cli.PRIVATE_DATA_REPO not in err + out

    adapters = Path(cli.__file__).parents[1] / "adapters" / "private_data"
    for name in ("gh_publisher.py", "package_archive.py"):
        text = (adapters / name).read_text(encoding="utf-8")
        assert "shell=True" not in text and "env=" not in text
        assert "token" not in text.lower()


def test_ca7_ni_procedencia_ni_catalogo_llevan_ids_ni_nombres(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. La procedencia y el catálogo no llevan `candidate_id`, nombres de fichero de
    paquete, referencias catastrales ni campos de titularidad (`find_ownership_markers` y una
    búsqueda de los ids de la fixture)."""
    packages, publisher = _published(capsys, tmp_path, monkeypatch)
    assert upload(capsys, packages)[0] == 0
    texts = [publisher.catalog or b"", *publisher.files.values()]
    stems = {p.stem for p in (packages / INE).glob("*.json")} - {"indice"}
    ids: set[str] = set(stems)
    for path in (packages / INE).glob("*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and isinstance(document.get("candidate_id"), str):
            ids.add(document["candidate_id"])
    assert ids
    for raw in texts:
        text = raw.decode("utf-8")
        assert find_ownership_markers(json.loads(text), "") == ()
        assert not CADASTRAL_REFERENCE_RE.search(text)
        assert not any(identifier in text for identifier in ids)
        assert "candidate_id" not in text and "indice.json" not in text


@pytest.mark.integration
@pytest.mark.fuera_de_ci
@pytest.mark.skipif(
    any(name in os.environ for name in cli.PRIVATE_DATA_ENV_GUARD)
    or os.environ.get("PASO_COMUN_DATOS_PRIVADOS") != "1"
    or not os.environ.get("PASO_COMUN_PAQUETES_REALES")
    or not os.environ.get("PASO_COMUN_MUNICIPIO_SUBIDA"),
    reason=(
        "solo a mano, por el fundador (pendiente-local): PASO_COMUN_DATOS_PRIVADOS=1, "
        "PASO_COMUN_PAQUETES_REALES=<directorio> y PASO_COMUN_MUNICIPIO_SUBIDA=<ine>"
    ),
)
def test_ca8_subida_real_al_repo_privado(capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. [integración, `fuera_de_ci`] Una subida real a `murcialito/paso-comun-datos` con
    `PASO_COMUN_DATOS_PRIVADOS=1`, en local y a petición del fundador (`pendiente-local`),
    anotada en REGISTRY.md (solo id, recuento y bytes).

        PASO_COMUN_DATOS_PRIVADOS=1 PASO_COMUN_PAQUETES_REALES=data/derived/backoffice/paquetes \\
        PASO_COMUN_MUNICIPIO_SUBIDA=<ine> uv run pytest -m "acceptance and integration" \\
        tests/acceptance/test_historia_652.py

    Usa los paquetes reales del fundador (nunca los de fixture: el workflow los desplegaría).
    """
    ine = os.environ["PASO_COMUN_MUNICIPIO_SUBIDA"]
    code, out, err = upload(capsys, Path(os.environ["PASO_COMUN_PAQUETES_REALES"]), ine)
    assert code == 0, err
    uploaded = (
        rf"subido backoffice-paquetes-{ine}-\d{{8}}-[0-9a-f]{{8}} \(\d+ paquetes, \d+ bytes\)"
    )
    assert re.match(rf"^{ine}: ({uploaded}|sin cambios)\n$", out)


def test_ca9_documentacion_y_runbook(tmp_path: Path) -> None:
    """CA9. Se documenta el comando junto a `datos-privados sincronizar` (CLAUDE.md no se toca
    desde el ADR 0118: va en `docs/comandos.md`). `docs/runbook-piloto-candidatos.md` añade el
    paso `datos-privados subir-paquetes` tras `paquete-evidencia`, y su test de órdenes (lección
    de #512) lo pasa por el analizador del CLI."""
    root = Path(cli.__file__).parents[3]
    commands = (root / "docs" / "comandos.md").read_text(encoding="utf-8")
    sync = commands.index("datos-privados sincronizar [--datos")
    subir = commands.index("datos-privados subir-paquetes --municipio")
    assert 0 < subir - sync < 6000
    assert "#652" in commands[sync:subir] and "ADR 0122" in commands[sync:subir]
    runbook = (root / "docs" / "runbook-piloto-candidatos.md").read_text(encoding="utf-8")
    assert (
        runbook.index("paquete-evidencia --ambito")
        < runbook.index("datos-privados subir-paquetes --municipio")
        < runbook.index("armar-backoffice --municipio")
    )
    from tests.docs import test_runbook_piloto

    test_runbook_piloto.test_orden_de_subir_paquetes_la_acepta_el_parser()
