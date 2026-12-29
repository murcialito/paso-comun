"""Historia #1106: `pasada-publicacion` llega al final.

Todo sintético y sin red: paquetes de fixture, pasos y publicador falsos y un `gh` falso en
memoria. Los docstrings copian los criterios.
"""

import base64
import hashlib
import json
import shutil
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from parcel_intel.adapters.private_data import CommandResult
from parcel_intel.adapters.private_data.gh_publisher import GhCliPrivateDataPublisher
from parcel_intel.application.private_catalog_write import parse_blob
from parcel_intel.cli import main as cli
from parcel_intel.cli import pasada
from parcel_intel.domain.geometry import Geometry, polygon_area
from parcel_intel.domain.package_upload import (
    CANDIDATE_PACKAGES,
    INFRASTRUCTURE_CROSSINGS,
    PUBLICATION_HISTORIC,
    UploadKind,
    build_package_upload,
)
from parcel_intel.domain.scope import published_codes
from parcel_intel.ports.errors import PrivateDataStoreError, PrivateDataWriteConflictError
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.ayudantes import options, package_files, use_case
from tests.fixtures.backoffice.generar import INE
from tests.publication_pass_doubles import FakeGit, FakeLauncher, FakeSteps

pytestmark = pytest.mark.acceptance

REPO = "propietario-sintetico/repo-sintetico"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REAL_STEPS = pasada.CliPublicationSteps


# --- CA1 y CA2: paquetes -------------------------------------------------------------------


def _injected_packages(tmp_path: Path, capas: Path | None = None) -> dict[str, bytes]:
    """Los paquetes que escribe `paquete-evidencia` con el recortador que él inyecta."""
    overrides: dict[str, Path] = {}
    if capas is not None:
        # Sin parcelas en franja: su fichero va ligado a las vías de la fixture.
        overrides = {"capas": capas, "parcela_franja": tmp_path / "sin_parcela_franja"}
    argv = ["paquete-evidencia", "--municipio", INE]
    for option, value in options(tmp_path, **overrides).items():
        argv += [option, str(value)]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    return package_files(tmp_path / "paquetes" / INE)


def _pieces(packages: dict[str, bytes], name: str) -> list[list[Any]]:
    """Los polígonos de la vía `name` en cada paquete que la lleva."""
    found: list[list[Any]] = []
    for content in packages.values():
        layer = json.loads(content).get("capas", {}).get("vias_pecuarias", {})
        for item in layer.get("elementos", []):
            if item["nombre"] == name:
                shape = item["geometria"]
                many = shape["type"] == "MultiPolygon"
                found.append(shape["coordinates"] if many else [shape["coordinates"]])
    return found


def _area(polygons: list[Any]) -> float:
    total = 0.0
    for polygon in polygons:
        # Relativo al primer vértice: en grados, el área absoluta pierde precisión.
        x0, y0 = polygon[0][0]
        ring = tuple((x - x0, y - y0) for x, y in polygon[0])
        total += polygon_area(Geometry((ring,), 4326))
    return total


def test_ca1_una_via_en_anillo_sale_partida_sin_rellenar_el_hueco(tmp_path: Path) -> None:
    """CA1. Dada una vía pecuaria sintética en anillo cuya ventana de paquete deja un hueco,
    cuando se arman los paquetes con el recortador que inyecta `paquete-evidencia`, entonces el
    municipio no falla y la vía sale como polígonos sin anillos interiores cuya área total es la
    del recorte real (el hueco no se rellena)."""
    base = options(tmp_path)["--capas"]
    capas = tmp_path / "capas"
    shutil.copytree(base, capas)
    path = next((capas / "vias_pecuarias").glob(f"{INE}*.geojson"))
    document = json.loads(path.read_text(encoding="utf-8"))
    template = document["features"][0]
    x0, y0 = template["geometry"]["coordinates"][0][0][:2]

    def box(left: float, bottom: float, width: float, height: float) -> list[list[float]]:
        points = [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]
        return [[x0 + left + dx, y0 + bottom + dy] for dx, dy in points]

    def feature(identifier: str, name: str, *boxes: list[list[float]]) -> dict[str, Any]:
        made: dict[str, Any] = json.loads(json.dumps(template))
        made["id"] = identifier
        made["properties"]["nombre"] = name
        made["geometry"] = {"type": "MultiPolygon", "coordinates": [[ring] for ring in boxes]}
        return made

    # Cuatro bandas que se solapan: un marco de 100 m con un hueco de 40 m.
    frame = (box(0, 0, 100, 30), box(0, 70, 100, 30), box(0, 0, 30, 100), box(70, 0, 30, 100))
    document["features"] += [
        feature("VP-BO-ANILLO", "anillo", *frame),
        feature("VP-BO-MACIZA", "maciza", box(0, -150, 100, 100)),  # referencia de área
    ]
    path.write_text(json.dumps(document), encoding="utf-8")

    packages = _injected_packages(tmp_path, capas)

    rings, solids = _pieces(packages, "anillo"), _pieces(packages, "maciza")
    assert rings and len(rings[0]) > 1
    assert all(len(polygon) == 1 for pieces in rings for polygon in pieces)
    assert _area(rings[0]) == pytest.approx(0.84 * _area(solids[0]), rel=1e-3)


def test_ca2_sin_huecos_el_paquete_es_identico(tmp_path: Path) -> None:
    """CA2. Dada una vía sin huecos, el paquete es idéntico al que se generaba antes."""
    before = use_case(tmp_path / "antes")
    before.execute([INE], None)
    expected = package_files(tmp_path / "antes" / "paquetes" / INE)
    assert expected
    assert _injected_packages(tmp_path / "ahora") == expected


# --- CA3 y CA4: municipios sin indicios ----------------------------------------------------


class _Steps(FakeSteps):
    """Pasos falsos, salvo el criterio de salto, que es el real."""

    def has_indicios(self, code: str) -> bool:
        return REAL_STEPS().has_indicios(code)


def _pass(
    monkeypatch: pytest.MonkeyPatch, root: Path, steps: _Steps, git: FakeGit, *codes: str
) -> tuple[int, FakeLauncher]:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    launcher = FakeLauncher()
    monkeypatch.setattr(cli, "build_publication_git", lambda: git)
    monkeypatch.setattr(cli, "build_republication_launcher", lambda: launcher)
    monkeypatch.setattr(pasada, "CliPublicationSteps", lambda: steps)
    monkeypatch.chdir(root)
    argv = ["pasada-publicacion"]
    for code in codes:
        argv += ["--municipio", code]
    args = cli._build_parser().parse_args(argv)
    return int(args.func(args)), launcher


def test_ca3_un_municipio_sin_indicios_se_salta(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dados unos municipios entre los que hay uno sin `site/datos/discrepancias/<ine>
    .geojson` ni directorio `curated/indicios/<ine>/`, cuando corre la pasada, entonces ese
    municipio no se ensaya ni se sube su entrada de publicación, se imprime `<ine>: sin indicios
    publicados, no se sube entrada` y la pasada sigue con los demás hasta lanzar la
    republicación (código 0). Publicar sí se ejecuta para él, y si crea ficheros en `site/datos`
    sale con 3 como hoy."""
    with_data, without = published_codes()[:2]
    published = tmp_path / "site" / "datos" / "discrepancias"
    published.mkdir(parents=True)
    (published / f"{with_data}.geojson").write_text("{}", encoding="utf-8")

    steps = _Steps()
    code, launcher = _pass(monkeypatch, tmp_path, steps, FakeGit(), with_data, without)

    assert code == 0 and launcher.launched == 1
    assert f"{without}: sin indicios publicados, no se sube entrada" in capsys.readouterr().out
    assert ("candidatos", (without,)) in steps.calls
    assert [c for name, c in steps.calls if name == "ensayo"] == [(with_data,)]
    assert ("subir-entradas", (with_data,)) in steps.calls

    git = FakeGit()
    git.site_changes = (f"site/datos/discrepancias/{without}.geojson",)
    assert _pass(monkeypatch, tmp_path, _Steps(), git, with_data, without)[0] == 3


def test_ca4_con_indicios_curados_y_sin_publicado_se_ensaya(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA4. Dado un municipio con `curated/indicios/<ine>/` cuyo fichero publicado falta,
    entonces no se salta: se ensaya como hoy."""
    municipality = published_codes()[0]
    (tmp_path / "curated" / "indicios" / municipality).mkdir(parents=True)
    steps = _Steps()
    steps.rehearsal[municipality] = "publicacion_fallida"

    code, launcher = _pass(monkeypatch, tmp_path, steps, FakeGit(), municipality)

    assert code == 1 and launcher.launched == 0
    assert ("ensayo", (municipality,)) in steps.calls and not steps.uploads()


# --- CA5 a CA8: publicador sobre gh ----------------------------------------------------------


class _Gh:
    """`gh` falso en memoria: releases y ficheros del repo privado."""

    def __init__(self) -> None:
        self.releases: dict[str, dict[str, object]] = {}
        self.files: dict[str, bytes] = {}
        self.calls: list[tuple[str, ...]] = []
        self.pauses: list[float] = []
        self.put_error = b""

    def publisher(self) -> GhCliPrivateDataPublisher:
        return GhCliPrivateDataPublisher(
            REPO, runner=self, which=lambda name: "/gh", sleep=self.pauses.append
        )

    def writes(self) -> list[tuple[str, ...]]:
        return [c for c in self.calls if "PUT" in c or c[2] in ("create", "upload", "edit")]

    def __call__(
        self, args: Sequence[str], *, timeout: float | None, stdout: BinaryIO | None
    ) -> CommandResult:
        argv = tuple(args)
        self.calls.append(argv)
        ok = CommandResult(0, b"", b"")
        if argv[1] == "release":
            verb, tag = argv[2], argv[3]
            if verb == "view":
                if tag not in self.releases:
                    return CommandResult(1, b"", b"release not found")
                return CommandResult(0, json.dumps(self.releases[tag]).encode(), b"")
            if verb == "create":
                self.releases[tag] = {"isDraft": True, "assets": []}
            elif verb == "upload":
                self.releases[tag]["assets"] = [_asset(Path(argv[4]))]
            else:
                self.releases[tag]["isDraft"] = False
            return ok
        if "PUT" in argv:
            path = argv[4].split("/contents/")[1]
            fields = dict(a.split("=", 1) for a in argv if "=" in a)
            if self.put_error:
                return CommandResult(1, b"", self.put_error)
            if path in self.files and "sha" not in fields:
                return CommandResult(1, b"", b'gh: "sha" wasn\'t supplied. (HTTP 422)')
            self.files[path] = base64.b64decode(fields["content"])
            return ok
        content = self.files.get(argv[-1].split("/contents/")[1])
        if content is None:
            return CommandResult(1, b"", b"HTTP 404")
        body = {"sha": "x", "content": base64.b64encode(content).decode()}
        return CommandResult(0, json.dumps(body).encode(), b"")


def _asset(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    return {
        "name": path.name,
        "size": len(data),
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
    }


def _payload(tmp_path: Path) -> Path:
    payload = tmp_path / "t.tar.gz"
    payload.write_bytes(b"adjunto sintetico")
    return payload


def test_ca5_una_release_publicada_con_el_mismo_adjunto_se_retoma(tmp_path: Path) -> None:
    """CA5. Dada una release ya publicada con la etiqueta de la entrada y un único adjunto del
    mismo nombre, tamaño y sha256 (`digest` de `gh release view --json assets`), cuando se
    repite la subida, entonces no se crea ni se sube nada a la release, se escriben los ficheros
    que falten y el resultado es `subido`."""
    payload = _payload(tmp_path)
    gh = _Gh()
    gh.releases["t"] = {"isDraft": False, "assets": [_asset(payload)]}
    gh.publisher().publish_release_asset("t", payload.name, payload)
    assert gh.writes() == []
    # El resultado `subido` del caso de uso, en test_ca10.


def test_ca6_una_release_con_otro_adjunto_falla(tmp_path: Path) -> None:
    """CA6. Dada una release con esa etiqueta cuyo adjunto difiere en nombre, tamaño o sha256,
    o no trae `digest`, la subida falla con un texto fijo y no escribe procedencia ni
    catálogo."""
    payload = _payload(tmp_path)
    good = _asset(payload)
    variants: list[list[dict[str, object]]] = [
        [{**good, "name": "otro"}],
        [{**good, "size": 1}],
        [{**good, "digest": "sha256:" + "0" * 64}],
        [{k: v for k, v in good.items() if k != "digest"}],
        [good, {**good, "name": "otro"}],
        [],
    ]
    for draft in (False, True):
        for assets in variants:
            if draft and not assets:
                continue  # borrador sin adjunto: CA7
            gh = _Gh()
            gh.releases["t"] = {"isDraft": draft, "assets": assets}
            with pytest.raises(PrivateDataStoreError) as raised:
                gh.publisher().publish_release_asset("t", payload.name, payload)
            assert raised.value.reason == "la etiqueta de la release ya existe con otro contenido"
            assert gh.writes() == []


@pytest.mark.parametrize("uploaded", [False, True])
def test_ca7_un_borrador_se_completa(tmp_path: Path, uploaded: bool) -> None:
    """CA7. Dada una release en borrador con esa etiqueta, sin adjunto o con el adjunto
    correcto, la subida la completa y la publica."""
    payload = _payload(tmp_path)
    gh = _Gh()
    gh.releases["t"] = {"isDraft": True, "assets": [_asset(payload)] if uploaded else []}
    gh.publisher().publish_release_asset("t", payload.name, payload)
    assert gh.releases["t"] == {"isDraft": False, "assets": [_asset(payload)]}
    assert [c[2] for c in gh.writes()] == (["edit"] if uploaded else ["upload", "edit"])


def test_ca8_procedencia_ya_escrita(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CA8. Dado que la procedencia ya existe en el repo privado con los mismos bytes,
    escribirla no falla; con bytes distintos, falla y no escribe el catálogo."""
    gh = _Gh()
    gh.files["procedencia/x.json"] = b"igual"
    gh.publisher().commit_file("procedencia/x.json", b"igual", None, "m")
    with pytest.raises(PrivateDataStoreError):
        gh.publisher().commit_file("procedencia/x.json", b"otra", None, "m")
    assert gh.files == {"procedencia/x.json": b"igual"}

    class Differs(FakePrivateDataPublisher):
        def commit_file(
            self, path: str, content: bytes, expected_blob: str | None, message: str
        ) -> None:
            if not path.startswith("catalogo/"):
                raise PrivateDataWriteConflictError()
            super().commit_file(path, content, expected_blob, message)

    publisher = Differs()
    assert _upload(monkeypatch, tmp_path, publisher, "cruces")[0] == "fallo"
    assert publisher.catalog is None


def test_ca9_conflicto_del_catalogo_en_el_adapter() -> None:
    """CA9. Dado un conflicto al escribir el catálogo (HTTP 409 o sha que no casa), la subida
    vuelve a leer el catálogo, reconstruye la entrada sobre lo leído y reintenta, hasta 3
    intentos en total con una pausa entre ellos; no se pierde ninguna entrada que hubiera
    escrito otro. Al tercer conflicto devuelve `fallo` con texto fijo. Otros errores no se
    reintentan."""
    for error in (b"HTTP 409", b"is at a but expected b: sha does not match"):
        gh = _Gh()
        gh.put_error = error
        with pytest.raises(PrivateDataWriteConflictError):
            gh.publisher().commit_file("catalogo/x.json", b"1", "blob", "m")
        assert len(gh.pauses) == 1
    gh = _Gh()
    gh.put_error = b"HTTP 500"
    with pytest.raises(PrivateDataStoreError) as raised:
        gh.publisher().commit_file("catalogo/x.json", b"1", "blob", "m")
    assert not isinstance(raised.value, PrivateDataWriteConflictError) and not gh.pauses


# --- CA9 y CA10: las tres subidas -----------------------------------------------------------


class _Contended(FakePrivateDataPublisher):
    """Otro escribe el catálogo justo antes de cada uno de los primeros `conflicts` intentos."""

    def __init__(self, kind: UploadKind, conflicts: int, error: Exception | None = None) -> None:
        super().__init__()
        self.kind = kind
        self.conflicts = conflicts
        self.error = error
        self.others: list[str] = []

    def commit_file(
        self, path: str, content: bytes, expected_blob: str | None, message: str
    ) -> None:
        if path.startswith("catalogo/") and self.conflicts:
            self.conflicts -= 1
            self.calls.append("catalog")
            if self.error is not None:
                raise self.error
            self._other_writes()
            raise PrivateDataWriteConflictError()
        super().commit_file(path, content, expected_blob, message)

    def _other_writes(self) -> None:
        number = len(self.others)
        existing = None
        if self.catalog is not None:
            existing = parse_blob(self.kind, (self.catalog, self.blob))
        other = build_package_upload(
            existing=existing,
            municipality_code=f"2899{number}",
            day=cli._upload_today(),
            commit=COMMIT,
            repository_url="https://example.invalid/r",
            sha256=str(number) * 64,
            size_bytes=1,
            package_count=1,
            kind=self.kind,
        )
        self.others.append(other.entry_id)
        self.catalog = other.catalog
        self.blob = f"blob-ajeno-{number}"


def _upload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, publisher: FakePrivateDataPublisher, kind: str
) -> tuple[str, str]:
    """(estado, motivo) de la subida de una familia, con los casos de uso de la composición."""
    monkeypatch.setattr(cli, "build_package_publisher", lambda: publisher)
    code = INE
    if kind == "paquetes":
        root = tmp_path / "paquetes"
        if not (root / code).is_dir():
            _injected_packages(tmp_path)
        result = cli.run_package_upload(root, tmp_path / "franjas", (code,), COMMIT)[0]
    elif kind == "cruces":
        from tests.acceptance.test_historia_748 import _write

        _write(tmp_path / "cruces", code)
        result = cli.run_crossing_upload(tmp_path / "cruces", (code,), COMMIT)[0]
    else:
        historic = tmp_path / "historico"
        historic.mkdir(exist_ok=True)
        (historic / "hoja.bin").write_bytes(b"sintetico")
        result = cli.run_publication_input_upload(
            tmp_path / "derivados", tmp_path / "publicado", historic, (), COMMIT, historic=True
        )[-1]
    return result.status, result.reason


FAMILIES = [
    ("paquetes", CANDIDATE_PACKAGES),
    ("cruces", INFRASTRUCTURE_CROSSINGS),
    ("publicacion", PUBLICATION_HISTORIC),
]


@pytest.mark.parametrize(("family", "kind"), FAMILIES)
def test_ca10_las_tres_subidas_se_retoman_y_reintentan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, family: str, kind: UploadKind
) -> None:
    """CA10. CA5 a CA9 valen para entradas de publicación (y caché histórica), paquetes
    (candidatos, franjas y revisión) y cruces."""
    # Franjas, revisión y entradas municipales son los mismos casos de uso con otro `kind`.
    monkeypatch.setattr(cli, "_upload_today", lambda: date(2026, 12, 29))

    contended = _Contended(kind, 2)
    assert _upload(monkeypatch, tmp_path, contended, family) == ("subido", "")
    assert contended.catalog is not None
    ids = [entry["id"] for entry in json.loads(contended.catalog)["entradas"]]
    assert set(contended.others) < set(ids) and len(ids) == 3

    exhausted = _Contended(kind, 3)
    assert _upload(monkeypatch, tmp_path, exhausted, family) == (
        "fallo",
        "conflicto al escribir en el repo privado",
    )
    assert exhausted.calls.count("catalog") == 3

    other = _Contended(kind, 3, PrivateDataStoreError("otro error"))
    assert _upload(monkeypatch, tmp_path, other, family) == ("fallo", "otro error")
    assert other.calls.count("catalog") == 1

    # La release quedó publicada sin catálogo: repetir la retoma.
    half = FakePrivateDataPublisher(fail_on="catalog")
    assert _upload(monkeypatch, tmp_path, half, family)[0] == "fallo"
    half.fail_on = None
    assert _upload(monkeypatch, tmp_path, half, family) == ("subido", "")
    assert half.catalog is not None
