"""Historia #1044 — el mapa `traslados_tanda@1` viaja al despliegue del backoffice con su barrera
(hija B de #1037, ADR 0175).

Datos SINTÉTICOS en `tmp_path` (`tests/fixtures/traslados_tanda`), publicador de doble: nada
llama a red, `gh` ni git.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import io
import json
import re
import shutil
import tarfile
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
    BackofficeTransferSources,
)
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.backoffice_release import deployment_fingerprint
from parcel_intel.domain.backoffice_transfers import BackofficeTransfers
from parcel_intel.domain.tanda_transfer import TANDA_TRANSFER_FILE_NAME, TANDA_TRANSFER_MAX_BYTES
from parcel_intel.ports.backoffice_deployment import MunicipalPackageFiles
from parcel_intel.ports.errors import BackofficeDeploymentRejectedError
from tests.acceptance.test_historia_988 import _prepare, _prepare_argv, _tree
from tests.acceptance.test_historia_1043 import (
    OTHER_INE,
    _parse,
    _run,
    _table,
    _write_sides,
)
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures import traslados_tanda as fx
from tests.fixtures.backoffice.subir import clear_env, patch_world
from tests.fixtures.backoffice_indicios.generar import approved_mark
from tests.infra.nodo_revision import WORKER

pytestmark = pytest.mark.acceptance

MAP = TANDA_TRANSFER_FILE_NAME


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())


def _ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Tanda en revisión con paquetes nuevos y su mapa ya escrito; devuelve el directorio."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    assert _run(old, new, tmp_path=tmp_path) == 0
    return new


def _arm(tmp_path: Path, review: Path, *extra: str, name: str = "") -> tuple[int, str]:
    args = _parse(
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / "indicios"),
        "--paquetes-indicios-revision",
        str(review),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / f"despliegue{name}"),
        "--curated",
        str(tmp_path / "sin_curated"),
        *extra,
    )
    return int(args.func(args)), ""


def _arm_tanda(
    tmp_path: Path, review: Path, capsys: pytest.CaptureFixture[str], *, name: str = ""
) -> tuple[int, str, str]:
    capsys.readouterr()
    code, _ = _arm(tmp_path, review, "--tanda", fx.BATCH, name=name)
    out, err = capsys.readouterr()
    return code, out, err


def _transfer_path(tmp_path: Path, name: str = "") -> Path:
    return tmp_path / f"despliegue{name}" / "public" / "traslados" / "tanda" / f"{fx.INE}.json"


def test_ca1_el_mapa_va_a_public_traslados_tanda_con_los_mismos_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un directorio de paquetes de una tanda en `revision` con un `traslados_tanda.json` válido, `armar-backoffice --tanda` deja el mapa en `public/traslados/tanda/<ine>.json` con los mismos bytes y no en `public/paquetes-indicios/<ine>/`; `assembled_file_digests` lo incluye."""
    review = _ready(tmp_path, monkeypatch)
    code, out, err = _arm_tanda(tmp_path, review, capsys)
    assert code == 0, err
    target = _transfer_path(tmp_path)
    assert target.read_bytes() == (review / fx.INE / MAP).read_bytes()
    assert not (tmp_path / "despliegue" / "public" / "paquetes-indicios" / fx.INE / MAP).exists()
    assert (
        tmp_path / "despliegue" / "public" / "paquetes-indicios" / fx.INE / "indice.json"
    ).is_file()
    directory = FileBackofficeDeploymentDirectory(
        tmp_path / "paquetes", WORKER, tmp_path / "despliegue", tmp_path / "indicios"
    )
    paths = {d.path for d in directory.assembled_file_digests()}
    assert f"public/traslados/tanda/{fx.INE}.json" in paths
    assert "municipios con traslados de tanda: 1" in out
    # Un mapa nuevo cambia la huella (se despliega solo).
    (review / fx.INE / MAP).unlink()
    code, _, err = _arm_tanda(tmp_path, review, capsys, name="sin")
    assert code == 0, err
    assert not _transfer_path(tmp_path, "sin").exists()
    with_map = deployment_fingerprint(directory.assembled_file_digests())
    without = deployment_fingerprint(
        FileBackofficeDeploymentDirectory(
            tmp_path / "paquetes", WORKER, tmp_path / "desplieguesin", tmp_path / "indicios"
        ).assembled_file_digests()
    )
    assert with_map != without


def _mutations(document: dict[str, Any]) -> dict[str, bytes]:
    def edited(change: Any) -> bytes:
        copy: dict[str, Any] = json.loads(json.dumps(document))
        change(copy)
        return json.dumps(copy).encode()

    def extra_key(d: dict[str, Any]) -> None:
        d["clave_extra"] = 1

    def other_town(d: dict[str, Any]) -> None:
        d["municipio"] = "28999"

    def repeated_origin(d: dict[str, Any]) -> None:
        d["pares"][1]["origenes"] = d["pares"][0]["origenes"]

    def outside_index(d: dict[str, Any]) -> None:
        d["pares"][0]["destino"]["tramo_id"] = "f" * 16

    return {
        "mal formado": b"{no es json",
        "clave de mas": edited(extra_key),
        "otro municipio": edited(other_town),
        "origen repetido": edited(repeated_origin),
        "destino fuera del indice": edited(outside_index),
        "por encima del tope": json.dumps(document).encode() + b" " * TANDA_TRANSFER_MAX_BYTES,
    }


def test_ca2_mapa_invalido_hace_fallar_el_armado_y_la_subida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Con un mapa mal formado, con claves de más, de otro municipio, con un origen repetido, con un destino fuera del índice o por encima del tope, `armar-backoffice` falla con un mensaje fijo sin valores y el despliegue anterior queda intacto. Lo mismo `datos-privados subir-paquetes-revision`, que no sube nada (doble del publicador que falla si se le llama)."""
    review = _ready(tmp_path, monkeypatch)
    good = (review / fx.INE / MAP).read_bytes()
    document = json.loads(good)
    code, _, err = _arm_tanda(tmp_path, review, capsys)
    assert code == 0, err
    before = _tree(tmp_path / "despliegue")
    for label, data in _mutations(document).items():
        (review / fx.INE / MAP).write_bytes(data)
        code, _, err = _arm_tanda(tmp_path, review, capsys)
        assert code == 1, label
        assert f"{MAP}:" in err, label
        assert "No se ha escrito nada" in err, label
        assert re.search(r"[0-9a-f]{16}", err) is None, label
        assert "28999" not in err, label
        assert _tree(tmp_path / "despliegue") == before, label
        publisher = patch_world(monkeypatch)
        assert isinstance(publisher, FakePrivateDataPublisher)
        args = _parse(
            "datos-privados", "subir-paquetes-revision", "--tanda", fx.BATCH,
            "--paquetes-indicios-revision", str(review),
        )  # fmt: skip
        assert int(args.func(args)) != 0, label
        capsys.readouterr()
        assert publisher.calls == [] and publisher.assets == {}, label


class _Directory:
    """Directorio de despliegue de doble: candidatos y revisión del mismo municipio."""

    def __init__(self, files: MunicipalPackageFiles) -> None:
        self._files = files

    def source_problems(self) -> tuple[str, ...]:
        return ()

    def read_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return MunicipalPackageFiles(index=None, documents={}, sizes={})

    def read_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return None

    def read_review_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return self._files

    def review_indicio_package_municipalities(self) -> tuple[str, ...]:
        return ()

    def assemble(self, *args: object, **kwargs: object) -> tuple[object, ...]:
        raise AssertionError("no debe armar")


def test_ca3_mapa_en_municipio_publicado_o_con_traslados_hace_fallar_el_armado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Un mapa en los paquetes de un municipio publicado, o junto a un `traslados_backoffice@1` del mismo municipio, hace fallar el armado."""
    review = _ready(tmp_path, monkeypatch)
    # Publicado: paquetes de un municipio de la tanda publicada, con el mapa copiado.
    published = tmp_path / "indicios"
    fx.write(published, fx.new_tramos(), fx.NEW_CRITERION, code=OTHER_INE)
    shutil.copyfile(review / fx.INE / MAP, published / OTHER_INE / MAP)
    capsys.readouterr()
    code, _ = _arm(tmp_path, tmp_path / "sin_revision", "--municipio-indicios", OTHER_INE)
    _, err = capsys.readouterr()
    assert code == 1, err
    assert f"FALLO indicios {OTHER_INE}/{MAP}: solo vale en una tanda en revisión" in err
    assert "No se ha escrito nada" in err
    assert not (tmp_path / "despliegue").exists()
    # Con `traslados_backoffice@1` del mismo municipio.
    directory = FileBackofficeDeploymentDirectory(
        tmp_path / "paquetes",
        WORKER,
        tmp_path / "despliegue2",
        tmp_path / "sin_indicios",
        review_indicio_packages_dir=review,
    )
    files = directory.read_review_indicio_packages(fx.INE)
    assert files is not None
    use_case = AssembleBackofficeDeploymentUseCase(
        _Directory(files),  # type: ignore[arg-type]
        BackofficeTransferSources(None, None, None),  # type: ignore[arg-type]
    )
    monkeypatch.setattr(
        "parcel_intel.application.assemble_backoffice_deployment.candidate_package_problems",
        lambda code, found: [],
    )
    monkeypatch.setattr(
        use_case,
        "_transfers",
        lambda collection, code, found: (BackofficeTransfers(collection, code, (), ()), []),
    )
    with pytest.raises(BackofficeDeploymentRejectedError) as raised:
        use_case.execute((fx.INE,), (), (), (fx.BATCH,))
    assert any(MAP in p and "traslados_backoffice@1" in p for p in raised.value.problems)
    assert not (tmp_path / "despliegue2").exists()


def _extract(publisher: FakePrivateDataPublisher, into: Path) -> None:
    for payload in publisher.assets.values():
        with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
            archive.extractall(into, filter="data")  # noqa: S202


def test_ca4_el_mapa_viaja_de_punta_a_punta_sin_red(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Un test sigue el mapa de punta a punta sin red: `trasladar-tanda` sobre fixtures → `subir-paquetes-revision` con publicador doble (el tar lleva el mapa) → extracción en un directorio temporal → `preparar-despliegue-backoffice --tandas-revision` → el mapa está en `public/traslados/tanda/<ine>.json`."""
    review = _ready(tmp_path, monkeypatch)
    sent = (review / fx.INE / MAP).read_bytes()
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    args = _parse(
        "datos-privados", "subir-paquetes-revision", "--tanda", fx.BATCH,
        "--paquetes-indicios-revision", str(review),
    )  # fmt: skip
    assert int(args.func(args)) == 0
    capsys.readouterr()
    extracted = tmp_path / "revision"
    _extract(publisher, extracted / fx.INE)
    assert (extracted / fx.INE / MAP).is_file()  # el tar lleva el mapa
    code, out, err = _prepare(capsys, _prepare_argv(tmp_path))
    assert code == 0, err
    target = tmp_path / "despliegue" / "public" / "traslados" / "tanda" / f"{fx.INE}.json"
    assert target.read_bytes() == sent
    assert "municipios con traslados de tanda: 1" in out


def test_ca5_sin_mapa_el_armado_y_la_huella_no_cambian(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Sin mapa, el armado y la huella del despliegue no cambian respecto a hoy (test con las fixtures existentes)."""
    review = _ready(tmp_path, monkeypatch)
    (review / fx.INE / MAP).unlink()
    code, out, err = _arm_tanda(tmp_path, review, capsys)
    assert code == 0, err
    assert "traslados de tanda" not in out
    root = tmp_path / "despliegue" / "public"
    assert not (root / "traslados").exists()
    expected = {p.name for p in (review / fx.INE).iterdir()}
    assert {p.name for p in (root / "paquetes-indicios" / fx.INE).iterdir()} == expected
    again, _, err = _arm_tanda(tmp_path, review, capsys, name="2")
    assert again == 0, err
    assert _tree(tmp_path / "despliegue") == _tree(tmp_path / "despliegue2")
