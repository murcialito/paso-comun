"""Historia #989 — una tanda en revisión llega al despliegue del backoffice por el repo privado
(hija 3 de #970, ADR 0168).

Datos SINTÉTICOS en `tmp_path`, publicador de doble: nada llama a `gh` ni a git. La tabla del
ámbito se sustituye con `monkeypatch.setattr` como en #988.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import re
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yaml

from parcel_intel.cli import main as cli
from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain.package_upload import REVIEW_PACKAGES
from parcel_intel.domain.private_catalog import CatalogDocument, parse_catalog
from parcel_intel.domain.scope import ScopeBatch, ScopeMunicipality, ScopeStage
from tests.acceptance.test_historia_988 import (
    BATCH,
    INE_OTHER,
    INE_REVIEW,
    _entry,
    _parse,
    _write_review_packages,
)
from tests.application.fake_private_data_publisher import FakePrivateDataPublisher
from tests.fixtures.backoffice.subir import clear_env, patch_world

pytestmark = pytest.mark.acceptance

TEMPLATES = Path("docs/plantillas/paso-comun-datos")
DEPLOY = (TEMPLATES / "desplegar-backoffice.yml").read_text(encoding="utf-8")
EXPORT = (TEMPLATES / "exportar-decisiones.yml").read_text(encoding="utf-8")
SOURCE = "backoffice_paquetes_revision"


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _table(monkeypatch: pytest.MonkeyPatch, stage: ScopeStage) -> None:
    """Piloto publicado + `lote-prueba` en `stage` con dos municipios sintéticos."""
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        (*scope.SCOPE_BATCHES, ScopeBatch(BATCH, stage, date(2026, 12, 25), "prueba")),
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_MUNICIPALITIES",
        (
            *scope.SCOPE_MUNICIPALITIES,
            ScopeMunicipality(BATCH, _entry(INE_REVIEW, "Sintético")),
            ScopeMunicipality(BATCH, _entry(INE_OTHER, "Otro")),
        ),
    )
    monkeypatch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", ())


def _table_stage(monkeypatch: pytest.MonkeyPatch, stage: ScopeStage) -> None:
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        tuple(replace(b, stage=stage) if b.batch_id == BATCH else b for b in scope.SCOPE_BATCHES),
    )


def _run(*argv: str) -> int:
    args = _parse("datos-privados", "subir-paquetes-revision", *argv)
    return int(args.func(args))


def test_ca1_sube_un_adjunto_por_municipio_de_la_tanda_en_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dada una tanda en `revision` con `revision-tanda` ya ejecutado, cuando se ejecuta `datos-privados subir-paquetes-revision --tanda <id>` (en tests, con el publicador de doble), entonces sube un adjunto por municipio a la fuente `backoffice_paquetes_revision` con destino `derived/backoffice/paquetes_indicios_revision/<ine>` y su procedencia (fuente, fecha, licencia y restricciones de uso «solo uso interno», «solo para desplegar el backoffice»), tras validar cada directorio con la misma barrera que `armar-backoffice`. Con una tanda que no está en `revision` sale con 2; con `--municipio` no existe la opción."""
    _table(monkeypatch, ScopeStage.REVIEW)
    publisher = patch_world(monkeypatch)
    assert isinstance(publisher, FakePrivateDataPublisher)
    root = tmp_path / "paquetes"
    _write_review_packages(root, INE_REVIEW)
    _write_review_packages(root, INE_OTHER)

    assert _run("--tanda", BATCH, "--paquetes-indicios-revision", str(root)) == 0
    out = capsys.readouterr().out
    assert out.count(": subido ") == 2
    catalog = parse_catalog(CatalogDocument(f"{SOURCE}.json", publisher.catalog or b""))
    assert {e.municipality_code for e in catalog.entries} == {INE_REVIEW, INE_OTHER}
    for entry in catalog.entries:
        assert entry.source == SOURCE
        assert entry.destination == (
            f"derived/backoffice/paquetes_indicios_revision/{entry.municipality_code}"
        )
        assert entry.use_restrictions == (
            "solo uso interno",
            "solo para desplegar el backoffice (ADR 0078)",
        )
        assert entry.downloaded_on is not None and entry.license
    assert len(publisher.assets) == 2
    assert len(publisher.files) == 2
    assert all(f"procedencia/{SOURCE}/" in path for path in publisher.files)

    # La barrera de armar-backoffice: un paquete roto en un municipio no se sube.
    (root / INE_OTHER / "indice.json").write_text("no es json", encoding="utf-8")
    publisher2 = patch_world(monkeypatch)
    assert isinstance(publisher2, FakePrivateDataPublisher)
    assert _run("--tanda", BATCH, "--paquetes-indicios-revision", str(root)) == 1
    captured = capsys.readouterr()
    assert "FALLO " + INE_OTHER in captured.err
    assert len(publisher2.assets) == 1

    # Una tanda que no está en revisión sale con 2, sin llamar al publicador.
    _table_stage(monkeypatch, ScopeStage.PREPARATION)
    publisher3 = patch_world(monkeypatch)
    assert isinstance(publisher3, FakePrivateDataPublisher)
    assert _run("--tanda", BATCH, "--paquetes-indicios-revision", str(root)) == 2
    assert publisher3.calls == []

    # No hay `--municipio`.
    with pytest.raises(SystemExit):
        _parse(
            "datos-privados", "subir-paquetes-revision", "--tanda", BATCH, "--municipio", "28043"
        )
    assert "datos-privados subir-paquetes-revision" in cli.REVIEW_DEPLOYMENT_COMMANDS
    assert REVIEW_PACKAGES.source == SOURCE


def test_ca2_la_plantilla_de_despliegue_incluye_la_fuente_sin_credenciales_nuevas() -> None:
    """CA2. Dada la plantilla `desplegar-backoffice.yml`, cuando se lee, entonces baja la fuente `backoffice_paquetes_revision` solo si existe su catálogo, la incluye en `paths` y en la clave del intento, y pasa `--tandas-revision --paquetes-indicios-revision data/derived/backoffice/paquetes_indicios_revision` a `preparar-despliegue-backoffice`; `estado/backoffice.json` gana `municipios_revision`. Ningún secreto, variable ni permiso nuevo: un test compara el conjunto de `secrets.*`, `vars.*` y `permissions` con el de `main` antes de esta historia."""
    assert "      - catalogo/backoffice_paquetes_revision.json\n" in DEPLOY
    assert re.search(
        r"if \[ -f \.\./privado/catalogo/backoffice_paquetes_revision\.json \]; then\n"
        r"\s+uv run python -m parcel_intel\.cli\.main datos-privados sincronizar "
        r"--fuente backoffice_paquetes_revision\n",
        DEPLOY,
    )
    assert 'clave="$clave revision:$revision"' in DEPLOY
    assert (
        "--tandas-revision --paquetes-indicios-revision "
        "data/derived/backoffice/paquetes_indicios_revision"
    ) in DEPLOY
    assert "municipios_revision: (.municipios_revision | sort | unique)" in DEPLOY
    # Conjuntos de `main` antes de esta historia.
    assert set(re.findall(r"secrets\.[A-Z_]+", DEPLOY)) == {
        "secrets.CLOUDFLARE_ACCOUNT_ID",
        "secrets.CLOUDFLARE_API_TOKEN",
    }
    assert set(re.findall(r"vars\.[A-Z_]+", DEPLOY)) == {"vars.BACKOFFICE_URL"}
    assert DEPLOY.count("permissions: {}") == 1
    assert Counter(re.findall(r"^\s+(\w+: (?:read|write))$", DEPLOY, re.MULTILINE)) == Counter(
        {"contents: read": 2, "contents: write": 1, "issues: write": 1}
    )
    assert re.findall(r"^  (\w+):$", DEPLOY.split("\njobs:\n")[1], re.MULTILINE) == [
        "preparar",
        "desplegar",
        "registrar",
        "avisar",
    ]


def test_ca3_exportar_decisiones_no_lee_las_tandas_en_revision() -> None:
    """CA3. Dada la plantilla `exportar-decisiones.yml`, cuando se lee, entonces no lee `municipios_revision`, y un test lo comprueba; las decisiones de una tanda en revisión se quedan en el Worker hasta que la tanda pase a `publicada` (otra historia)."""
    code = "\n".join(line for line in EXPORT.splitlines() if not line.lstrip().startswith("#"))
    # Desde #1082 solo el modo `cerrar_tanda` (pasos `cierre_*`) lee `municipios_revision`; el
    # modo normal sigue sin leerlo y los textos fijos de la issue de aviso solo lo nombran.
    doc = yaml.safe_load(EXPORT)
    normales = [
        paso["run"]
        for nombre, job in doc["jobs"].items()
        if nombre != "avisar"
        for paso in job["steps"]
        if "run" in paso and paso.get("id") not in ("cierre_estado", "cierre_exportacion")
    ]
    assert normales and not any("municipios_revision" in run for run in normales)
    assert ".municipios_indicios" in code


def test_ca4_documentacion() -> None:
    """CA4. Dada la documentación, cuando se termina, entonces `docs/runbook-backoffice.md` tiene una sección «Tanda en revisión» con el orden exacto (rama con la tanda en `revision`, `revision-tanda`, `subir-paquetes-revision`, fusión por el fundador, copia de las plantillas al privado en una sesión que él pida) y `docs/comandos.md` documenta `datos-privados subir-paquetes-revision`."""
    runbook = Path("docs/runbook-backoffice.md").read_text(encoding="utf-8")
    start = runbook.index("Tanda en revisión")
    section = runbook[start:]
    positions = [
        section.index(text)
        for text in (
            "`revision`",
            "revision-tanda",
            "subir-paquetes-revision",
            "Fusiona el fundador",
            "plantillas",
        )
    ]
    assert positions == sorted(positions)
    commands = Path("docs/comandos.md").read_text(encoding="utf-8")
    assert "datos-privados subir-paquetes-revision" in commands
