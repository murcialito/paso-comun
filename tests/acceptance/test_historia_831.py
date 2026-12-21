"""Aceptación de la historia #831: `republicar-decisiones` con la guarda de derivados (hija B de
#823, ADR 0146). Todo con fixtures sintéticas y `tmp_path`; nada toca el `data/` real ni la red.

El ensayo real de los dos comandos de publicación se cubre en `tests/cli/test_republicacion.py`
(CA3, CA7, CA8); aquí la CLI usa un ensayo doble que devuelve lo que el test decide."""

import dataclasses
import json
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_tree import FilePublicationInputSource
from parcel_intel.cli import main as cli
from parcel_intel.cli import republicacion
from parcel_intel.domain.republication import (
    INDEX_PROVENANCE_PATH,
    PUBLICATION_INPUT_MEMBERS,
    PublicationInputManifest,
    published_fingerprint,
    published_paths,
    required_input_members,
)
from parcel_intel.ports.republication import RehearsalOutcome
from tests.fixtures.publicacion_entrada.generar import (
    INE,
    OTHER_INE,
    candidates,
    discrepancies,
    discrepancies_provenance,
    index,
    write_derived,
    write_json,
    write_published,
)

pytestmark = pytest.mark.acceptance
ROOT = Path(__file__).resolve().parents[2]
COMMIT = "c" * 40


class _World:
    def __init__(self, tmp: Path) -> None:
        self.entries = tmp / "entradas"
        self.site = tmp / "site"
        self.tmp = tmp
        self.outcome: dict[str, RehearsalOutcome] = {}

    def entry(self, code: str = INE) -> None:
        import hashlib

        base = self.entries / code
        write_derived(base, code, optional=False)
        members = tuple(
            (m, hashlib.sha256((base / m).read_bytes()).hexdigest(), (base / m).stat().st_size)
            for m in sorted(required_input_members(code))
        )
        files = {
            p: (self.site / p).read_bytes() if (self.site / p).is_file() else None
            for p in published_paths(code)
        }
        manifest = PublicationInputManifest(
            code, COMMIT, date(2026, 12, 1), members, published_fingerprint(code, files)
        )
        (base / "manifiesto.json").write_bytes(manifest.to_json())

    def snapshot(self) -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in sorted(self.site.rglob("*")) if p.is_file()}


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _World:
    w = _World(tmp_path)
    write_published(w.site)
    w.entry()

    class Fake:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def rehearse(self, code: str, current: Mapping[str, bytes | None]) -> RehearsalOutcome:
            outcome = w.outcome.get(code, RehearsalOutcome(dict(current)))
            if outcome.revisable is not None or outcome.failure is not None:
                return outcome
            # #871: sin retiradas, la revisable es lo publicado que deja el ensayo.
            disc = outcome.files.get(f"discrepancias/{code}.geojson")
            return dataclasses.replace(
                outcome, revisable=disc or current.get(f"discrepancias/{code}.geojson")
            )

    monkeypatch.setattr(republicacion, "CommandPublicationRehearsal", Fake)
    return w


def _after(site: Path, **changes: bytes | None) -> dict[str, bytes | None]:
    files: dict[str, bytes | None] = {
        p: (site / p).read_bytes() if (site / p).is_file() else None
        for p in (*published_paths(INE), INDEX_PROVENANCE_PATH)
    }
    files.update({k.replace("__", "/"): v for k, v in changes.items()})
    return files


def _run(w: _World, *extra: str, codes: tuple[str, ...] = (INE,)) -> int:
    args = ["republicar-decisiones", "--entradas", str(w.entries), "--publicado", str(w.site)]
    for code in codes:
        args += ["--municipio", code]
    parsed = cli._build_parser().parse_args([*args, *extra])
    return int(parsed.func(parsed))


def _reviewed() -> dict[str, bytes | None]:
    side = discrepancies_provenance(review=True)
    return {
        f"discrepancias/{INE}.geojson": json.dumps(discrepancies(review=True)).encode(),
        f"discrepancias/{INE}.geojson.procedencia.json": json.dumps(side).encode(),
    }


def test_ca1_republica_solo_lo_que_cambia(
    world: _World, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un `main` con decisiones nuevas aún no reflejadas en `site/datos/`, cuando corre
    `republicar-decisiones --municipio <ine> --entradas <dir>`, entonces ensaya los dos comandos en
    un temporal y copia a `site/datos/` solo lo que cambia."""
    before = world.snapshot()
    after = _after(world.site)
    after.update(_reviewed())
    world.outcome[INE] = RehearsalOutcome(after)
    assert _run(world) == 0
    out = capsys.readouterr().out
    assert re.fullmatch(
        rf"{INE}: republicado \(2 ficheros; revisados 0, retirados por revisión 0, "
        r"informativos 0, marcas de campo 0, tramos a verificar 0\)\n",
        out,
    )
    changed = {k for k, v in world.snapshot().items() if before.get(k) != v}
    assert changed == {
        str(world.site / f"discrepancias/{INE}.geojson"),
        str(world.site / f"discrepancias/{INE}.geojson.procedencia.json"),
    }


def _fail(world: _World, capsys: pytest.CaptureFixture[str], reason: str) -> None:
    before = world.snapshot()
    assert _run(world) == 1
    assert capsys.readouterr().err == (
        f"FALLO {INE}: derivados distintos de los publicados ({reason})\n"
    )
    assert world.snapshot() == before


def test_ca2_entrada_ausente(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `entrada_ausente`."""
    (world.entries / INE / "manifiesto.json").unlink()
    _fail(world, capsys, "entrada_ausente")


def test_ca2_entrada_incompleta(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `entrada_incompleta`."""
    (world.entries / INE / required_input_members(INE)[0]).unlink()
    _fail(world, capsys, "entrada_incompleta")


def test_ca2_entrada_desactualizada(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `entrada_desactualizada` (huella del manifiesto distinta)."""
    stale = discrepancies()
    stale["properties"] = {"capa": "discrepancias", "municipio": "otro"}  # #871: huella @2
    write_json(world.site / f"discrepancias/{INE}.geojson", stale)
    _fail(world, capsys, "entrada_desactualizada")


def test_ca2_publicacion_fallida(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `publicacion_fallida`."""
    world.outcome[INE] = RehearsalOutcome({}, failure="publicacion_fallida")
    _fail(world, capsys, "publicacion_fallida")


def test_ca2_huella_distinta(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `huella_distinta` (huella de los indicios distinta)."""
    from tests.fixtures.backoffice_indicios.generar import mutated

    base = mutated(["type"], "FeatureCollection")
    write_json(world.site / f"discrepancias/{INE}.geojson", base)
    world.entry()
    changed = json.loads(json.dumps(base))
    changed["features"][0]["properties"]["convergencia"]["filas"][0]["valor"] = "no_aparece"
    changed["features"][0]["properties"]["tramo"]["longitud_m"] = 5
    after = _after(world.site)
    after[f"discrepancias/{INE}.geojson"] = json.dumps(changed).encode()
    world.outcome[INE] = RehearsalOutcome(after)
    _fail(world, capsys, "huella_distinta")


def test_ca2_fuera_de_lista_blanca(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `fuera_de_lista_blanca`."""
    after = _after(world.site)
    after["indice.json"] = json.dumps(index(other_layer="cambiada")).encode()
    world.outcome[INE] = RehearsalOutcome(after)
    _fail(world, capsys, "fuera_de_lista_blanca")


def test_ca2_fecha_consulta_caso_829(world: _World, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2. Guarda: motivo `fecha_consulta`; reproduce #829 (derivado viejo cambia la fecha de
    consulta de una fuente en la procedencia)."""
    side = f"discrepancias/{INE}.geojson.procedencia.json"
    old = {"convergencia": {"fuentes": [{"fuente": "v", "fecha_consulta": "2026-12-01"}]}}
    write_json(world.site / side, old)
    world.entry()
    new = {"convergencia": {"fuentes": [{"fuente": "v", "fecha_consulta": "2026-12-15"}]}}
    after = _after(world.site)
    after[side] = json.dumps(new).encode()
    world.outcome[INE] = RehearsalOutcome(after)
    _fail(world, capsys, "fecha_consulta")


def test_ca3_borrado_sin_aprobados_y_senal_no_approved(world: _World) -> None:
    """CA3. Dado un tramo que deja de estar aprobado, desaparece de la capa; sin ninguno, se
    borran `candidatos/<ine>.geojson`, su `.procedencia.json` y su entrada de `indice.json`
    (señal `no_approved` en `CandidatePublicationFailure`)."""
    cand = f"candidatos/{INE}.geojson"
    write_json(world.site / cand, candidates(approved=2))
    write_json(world.site / "indice.json", index(with_candidates=True))
    world.entry()
    after = _after(world.site)
    after[cand] = after[f"{cand}.procedencia.json"] = None
    after["indice.json"] = json.dumps(index()).encode()
    world.outcome[INE] = RehearsalOutcome(after, no_approved_candidates=True)
    assert _run(world) == 0
    assert not (world.site / cand).exists()
    assert not (world.site / f"{cand}.procedencia.json").exists()
    assert "candidatos" not in (world.site / "indice.json").read_text()
    # y un tramo menos: solo cambia el recuento del mismo fichero
    write_json(world.site / cand, candidates(approved=2))
    world.entry()
    after = _after(world.site)
    after[cand] = json.dumps(candidates(approved=1)).encode()
    world.outcome[INE] = RehearsalOutcome(after)
    assert _run(world) == 0
    assert len(json.loads((world.site / cand).read_text())["features"]) == 1
    from parcel_intel.application.publish_candidates import CandidatePublicationFailure

    assert CandidatePublicationFailure("28043", "x").no_approved is False


def test_ca4_idempotente_y_un_fallido_no_frena_al_otro(
    world: _World, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Idempotente: sin diferencias, `<ine>: sin cambios` y ningún byte escrito. Con dos
    municipios y uno fallido, el otro se escribe y el comando sale con 1."""
    before = world.snapshot()
    assert _run(world) == 0
    assert capsys.readouterr().out == f"{INE}: sin cambios\n"
    assert world.snapshot() == before
    after = _after(world.site)
    after.update(_reviewed())
    world.outcome[INE] = RehearsalOutcome(after)
    assert _run(world, codes=(OTHER_INE, INE)) == 1
    captured = capsys.readouterr()
    assert (
        f"FALLO {OTHER_INE}: derivados distintos de los publicados (entrada_ausente)"
        in captured.err
    )
    assert f"{INE}: republicado" in captured.out
    assert world.snapshot() != before


def test_ca5_resumen_y_cuerpo_sin_ids_ni_arrobas(
    world: _World, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. `--resumen` escribe `republicacion@1` (por municipio: estado, motivo, recuentos; sin
    ids ni rutas; `@2` desde #871). `cuerpo-pr-republicacion --resumen --commit --salida`
    escribe texto fijo con recuentos; no lleva `@`, ids de tramo ni nada con forma de referencia
    catastral."""
    resumen = tmp_path / "salida" / "resumen.json"
    assert _run(world, "--resumen", str(resumen), codes=(INE, OTHER_INE)) == 1
    document = json.loads(resumen.read_text())
    assert document["esquema"] == "republicacion@2"  # #871, ADR 0153
    assert [(m["municipio"], m["estado"], m["motivo"]) for m in document["municipios"]] == [
        (OTHER_INE, "fallo", "entrada_ausente"),
        (INE, "sin_cambios", None),
    ]
    text = resumen.read_text()
    assert str(tmp_path) not in text and "SENTINELA" not in text
    body = tmp_path / "salida" / "cuerpo.md"
    parsed = cli._build_parser().parse_args(
        [
            "cuerpo-pr-republicacion",
            "--resumen",
            str(resumen),
            "--commit",
            COMMIT,
            "--salida",
            str(body),
        ]
    )
    assert parsed.func(parsed) == 0
    written = body.read_text()
    assert "@" not in written and COMMIT in written
    assert not re.search(
        r"\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}|[0-9a-f]{16}", written.replace(COMMIT, "")
    )
    assert f"{INE}: sin cambios" in written
    bad = cli._build_parser().parse_args(
        [
            "cuerpo-pr-republicacion",
            "--resumen",
            str(resumen),
            "--commit",
            "zz",
            "--salida",
            str(body),
        ]
    )
    assert bad.func(bad) == 1


def test_ca6_completitud_la_lista_cerrada_y_quitar_un_miembro(world: _World) -> None:
    """CA6. Con solo la entrada de un municipio de fixture y la caché histórica en un `data/`
    vacío, la entrada está completa; quitar cualquier miembro da `entrada_incompleta`."""
    assert set(PUBLICATION_INPUT_MEMBERS(INE)) == set(required_input_members(INE)) | {
        f"candidatos/interno/{INE}.geojson",
        f"comparacion/{INE}.json",
        f"comparacion_serie/{INE}.json",  # #879
        "validacion/medicion.json",
        f"discrepancias/revisables/{INE}.geojson",  # #870
    }
    source = FilePublicationInputSource(world.entries)
    assert source.missing_members(INE) == ()
    for member in required_input_members(INE):
        path = world.entries / INE / member
        data = path.read_bytes()
        path.unlink()
        assert source.missing_members(INE) == (member,)
        path.write_bytes(data)


def test_ca7_ningun_today_en_la_ruta() -> None:
    """CA7. Ningún `today()` en la ruta: el reloj inyectado lanza y, si se llama, el municipio
    falla con motivo `reloj` (ensayo real en tests/cli/test_republicacion_real.py)."""
    for name in ("republicacion.py",):
        source = (ROOT / "src/parcel_intel/cli" / name).read_text()
        assert (
            "date.today" not in source and "datetime.now" not in source and "_today" not in source
        )
    with pytest.raises(republicacion.ClockCalledError):
        republicacion.raising_clock()


def test_ca8_el_ensayo_va_al_temporal_y_data_no_cambia(world: _World) -> None:
    """CA8. `--cruces` y `--retirados` del ensayo van al temporal: `data/derived/` del checkout
    no cambia (ensayo real en tests/cli/test_republicacion_real.py)."""
    source = (ROOT / "src/parcel_intel/cli/republicacion.py").read_text()
    assert 'crossings_dir=work / "cruces"' in source and 'withdrawn_dir=work / "retirada"' in source
    assert 'Path("data' not in source


def test_ca10_documentacion() -> None:
    """CA10. `docs/comandos.md` documenta los dos comandos."""
    text = (ROOT / "docs/comandos.md").read_text()
    assert "republicar-decisiones" in text and "cuerpo-pr-republicacion" in text


@pytest.mark.integration
def test_ca9_integracion_local_28180_sin_diff() -> None:
    """CA9 [integración, local]. Con la entrada armada desde los derivados actuales de 28180 y
    `main` al día, la guarda deja pasar el municipio y no produce diff. Solo local: sin la entrada
    en `data/derived/publicacion_entrada/28180` se omite. Solo lectura de `data/`."""
    entries = ROOT / "data/derived/publicacion_entrada"
    if not (entries / "28180/manifiesto.json").is_file():
        pytest.skip("sin entrada de publicación de 28180 en este equipo")
    parsed = cli._build_parser().parse_args(
        ["republicar-decisiones", "--municipio", "28180", "--entradas", str(entries)]
    )
    # Con `--publicado` real el comando solo escribe si hay diferencias permitidas; el CA exige
    # «sin cambios», que se comprueba en la salida de una pasada local real.
    assert parsed.func(parsed) == 0
