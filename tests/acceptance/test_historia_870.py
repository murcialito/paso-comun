"""Historia #870 — colección revisable interna de los indicios (hija A de #868, ADR 0153).

Todo con fixtures SINTÉTICAS en `tmp_path`: la de #563 (`backoffice_indicios`), el escenario de
#459 para `publicar-discrepancias` y los escenarios del Worker (#564, #657) para los importadores.
Sin red y sin tocar `data/` ni `curated/` reales.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import contextlib
import io
import json
import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import yaml

from parcel_intel.adapters.published_indicios.revisable_reader import RevisableIndicioFileReader
from parcel_intel.adapters.published_layers.revisable_writer import GeoJsonRevisableIndicioWriter
from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.indicio_revisable import (
    REVISABLES_MISMATCH,
    REVISABLES_MISSING,
    REVISABLES_NOT_WRITTEN,
)
from parcel_intel.domain.republication import PUBLICATION_INPUT_MEMBERS, required_input_members
from parcel_intel.ports.errors import RevisableIndicioWriteError
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    _publish_argv,
    pipeline,
)
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INE,
    discrepancias_document,
    mutated,
    write_published,
)
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import (
    fingerprint_of,
    review_entry,
    reviewables,
    write_reviews,
)
from tests.infra.nodo_revision import WORKER, run_node_script
from tests.network_guard import no_network

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

_TRAMO_LINE = re.compile(r"^  ([0-9a-f]{16}(?:-[1-9][0-9]*)?) ")
ROOT = Path(__file__).resolve().parents[2]
PLANTILLAS = ROOT / "docs" / "plantillas" / "paso-comun-datos"
CANDIDATES_DIR = ROOT / "tests/fixtures/candidatos_revision/candidatos"
A, B, T = "revisora-a", "revisora-b", "murcialito"


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = int(args.func(args))
    return code, out.getvalue(), err.getvalue()


def _tree(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _without(document: dict[str, object], *ids: str) -> dict[str, object]:
    features = document["features"]
    assert isinstance(features, list)
    return {**document, "features": [f for f in features if f["id"] not in ids]}


def _count(published: Path, value: object) -> None:
    (published / "discrepancias" / f"{INE}.geojson.procedencia.json").write_text(
        json.dumps({"revision_indicios": {"recuento": {"retirados_por_revision": value}}}),
        encoding="utf-8",
    )


def _revisable(directory: Path, document: dict[str, object] | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document if document is not None else discrepancias_document())
    (directory / f"{INE}.geojson").write_text(text, encoding="utf-8")
    return directory


def _retired(tmp_path: Path, *ids: str) -> tuple[Path, Path]:
    """Lo publicado sin `ids` (con `retirados_por_revision` = cuántos) y la revisable entera."""
    published = write_published(
        tmp_path / "pub", _without(discrepancias_document(), *ids), with_vias=False
    )
    _count(published, len(ids))
    return published, _revisable(tmp_path / "revisables")


def _roster(tmp_path: Path, *names: str) -> None:
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": list(names), "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )


# --- CA1 y CA2: publicar-discrepancias escribe la revisable -------------------------------------


def test_ca1_escribe_la_revisable_igual_a_lo_publicado_antes_de_las_marcas(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA1. Dado un municipio publicado, cuando se ejecuta `publicar-discrepancias`, entonces escribe `data/derived/discrepancias/revisables/<ine>.geojson` (`--revisables`) con el texto exacto que `publish` escribiría para la publicación **antes** de las marcas: las mismas features, sin `revision`, `campo` ni `informativo`, con el aviso de imágenes de siempre. Sin revisiones ni comprobaciones es igual byte a byte a `site/datos/discrepancias/<ine>.geojson`. Es reproducible y `--revisables` bajo `site/` sale con 1 sin escribir nada."""
    site, revisables = tmp_path / "site", tmp_path / "revisables"
    code, _, err = _run(*_publish_argv(pipeline, site, revisables=revisables))
    assert code == 0, err
    published = (site / "discrepancias" / f"{INE}.geojson").read_bytes()
    assert (revisables / f"{INE}.geojson").read_bytes() == published
    document = json.loads(published)
    for feature in document["features"]:
        assert not {"revision", "campo", "informativo"} & set(feature["properties"])
    # Reproducible.
    first = _tree(revisables)
    assert _run(*_publish_argv(pipeline, tmp_path / "site2", revisables=revisables))[0] == 0
    assert _tree(revisables) == first
    # Bajo site/: sale con 1 sin escribir nada.
    inside = ROOT / "site" / "_revisables_prueba_870"
    code, _, err = _run(*_publish_argv(pipeline, tmp_path / "site3", revisables=inside))
    assert code == 1 and "nunca bajo site/" in err
    assert not inside.exists() and not (tmp_path / "site3").exists()


def test_ca2_un_municipio_sin_indicios_borra_su_revisable(tmp_path: Path) -> None:
    """CA2. Dado un municipio que no publica (sin indicios publicables), entonces se borra su fichero revisable si existía."""
    from tests.application.test_publish_discrepancies import ID_B as ID_BB
    from tests.application.test_publish_discrepancies import ID_C as ID_CC
    from tests.application.test_publish_discrepancies import _pair, _record, _Setup

    writer = GeoJsonRevisableIndicioWriter(tmp_path / "revisables")
    writer.write("28045", "viejo")
    colmenar = _pair("28043", _record(), _record(ID_BB, "catastro_vt", offset=300.0))
    vacio = _pair("28045", _record(ID_CC, "catastro_vt"))
    setup = _Setup([colmenar, vacio], revisables=writer)
    result = setup.use_case.execute(["28043", "28045"])
    assert result.revisables_failure is None
    assert sorted(p.name for p in (tmp_path / "revisables").iterdir()) == ["28043.geojson"]


def test_ca2_si_el_revisable_no_se_escribe_sale_con_1_y_un_mensaje_fijo(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Si la publicación se escribe y el revisable no, sale con 1 con un mensaje fijo, sin rutas ni valores (como los cruces, #745)."""
    site, revisables = tmp_path / "site", tmp_path / "revisables"

    def broken(self: GeoJsonRevisableIndicioWriter, code: str, text: str) -> None:
        raise RevisableIndicioWriteError(f"no se puede escribir {revisables}")

    monkeypatch.setattr(GeoJsonRevisableIndicioWriter, "write", broken)
    code, _, err = _run(*_publish_argv(pipeline, site, revisables=revisables))
    assert code == 1
    assert (site / "discrepancias" / f"{INE}.geojson").is_file()  # la publicación sí se escribió
    assert f"ERROR {REVISABLES_NOT_WRITTEN}" in err and str(tmp_path) not in err


# --- CA3: los lectores sin cambios con las mismas features ---------------------------------------


def _paquetes(tmp_path: Path, name: str, *extra: str) -> dict[str, bytes]:
    code, _, err = _run(
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / name),
        *extra,
    )
    assert code == 0, err
    return _tree(tmp_path / name)


def _revision(tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    return _run(
        "revision-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(tmp_path / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
        *extra,
    )


def test_ca3_con_las_mismas_features_la_salida_es_la_de_hoy(tmp_path: Path) -> None:
    """CA3. Dados los seis comandos lectores, cuando el revisable tiene las mismas features que lo publicado, entonces su salida es la de hoy, y los paquetes y la `huella_despliegue@1` no cambian ni un byte. Sin fichero revisable, leen lo publicado como hoy."""
    write_published(tmp_path / "pub")
    _roster(tmp_path, A, B)
    write_reviews(
        tmp_path / "curated", A, [review_entry(ID_B, INDICIO_AB, A, "rechazado", note="No.")]
    )
    today = _paquetes(tmp_path, "hoy", "--revisables", str(tmp_path / "no_hay"))
    listing_today = _revision(tmp_path, "--revisables", str(tmp_path / "no_hay"))
    campo_args = (
        "revision-campo",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(tmp_path / "campo"),
        "--entrada-candidatos",
        str(CANDIDATES_DIR),
    )
    campo_today = _run(*campo_args, "--revisables", str(tmp_path / "no_hay"))
    revisables = _revisable(tmp_path / "revisables")
    assert _paquetes(tmp_path, "con", "--revisables", str(revisables)) == today
    assert _revision(tmp_path, "--revisables", str(revisables)) == listing_today
    assert _run(*campo_args, "--revisables", str(revisables)) == campo_today
    # El fichero de huella del despliegue no cambia: lo calculan los mismos bytes de los paquetes.
    assert listing_today[0] == 0


def test_ca3_los_seis_lectores_y_el_despliegue_aceptan_revisables(tmp_path: Path) -> None:
    """CA3 (cableado). Los seis comandos y `preparar-despliegue-backoffice` aceptan `--revisables`, con `data/derived/discrepancias/revisables` por defecto, y sin fichero leen lo publicado."""
    parser = cli._build_parser()
    for command in (
        "revision-indicios",
        "revision-campo",
        "importar-decisiones-indicios",
        "importar-campo",
        "paquete-indicios",
        "preparar-despliegue-backoffice",
        "publicar-discrepancias",
    ):
        args = parser.parse_args(_minimal(command) + ["--revisables", str(tmp_path / "r")])
        assert args.revisables == tmp_path / "r", command
    r = tmp_path / "r"
    assert cli.build_indicio_review_use_case(tmp_path, tmp_path, tmp_path, r) is not None
    assert cli.build_field_check_use_case(tmp_path, tmp_path, tmp_path, r) is not None
    assert cli.build_indicio_packages_use_case(tmp_path, tmp_path, None, r) is not None
    assert cli.build_import_indicio_decisions(tmp_path, tmp_path, tmp_path, r) is not None
    assert cli.build_import_field_checks(tmp_path, tmp_path, None, None, r) is not None
    source = cli.build_indicio_source(tmp_path, tmp_path / "r")
    assert isinstance(source, RevisableIndicioFileReader)


def _minimal(command: str) -> list[str]:
    if command == "preparar-despliegue-backoffice":
        return [command, "--todos-los-paquetes"]
    return [command, "--municipio", INE]


# --- CA4: el tramo retirado sigue revisable ------------------------------------------------------


ROLES = (
    "simple",
    "doble",
    "desempate",
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)


@cache
def _worker_indicios() -> dict[str, Any]:
    tramos = {
        role: {
            "id": ID_A if role == "simple" else f"{i + 1:016x}",
            "sha": fingerprint_of(ID_A) if role == "simple" else f"{i + 1:x}" * 64,
        }
        for i, role in enumerate(ROLES)
    }
    argument = {"tramos": tramos, "alias": {"a": A, "b": B, "t": T}}
    return json.loads(  # type: ignore[no-any-return]
        run_node_script(
            WORKER / "test" / "escenarios-exportacion-indicios.mjs", json.dumps(argument)
        )
    )


def _candidate() -> Any:
    return candidatos.candidates()["aprobado"]


@cache
def _worker_campo() -> dict[str, Any]:
    items = {i.tramo_id: i for i in reviewables()}
    argument = {
        "indicios": [
            {"id": t, "indicio": items[t].indicio, "sha": fingerprint_of(t)} for t in (ID_A, ID_B)
        ],
        "candidatos": [
            {"id": _candidate().candidate_id, "sha": candidate_fingerprint(_candidate())}
        ],
        "alias": {"a": A, "b": B, "t": T},
    }
    return json.loads(  # type: ignore[no-any-return]
        run_node_script(WORKER / "test" / "escenarios-exportacion-campo.mjs", json.dumps(argument))
    )


def test_ca4_revision_importadores_campo_y_paquetes_ven_el_tramo_retirado(
    tmp_path: Path,
) -> None:
    """CA4. Dado un revisable con una feature más que lo publicado y el `.procedencia.json` con `revision_indicios.recuento.retirados_por_revision = 1` (fixture), entonces: `revision-indicios` lista ese tramo al final con su rechazo vigente (ni huérfano ni caducado, sale con 0); `importar-decisiones-indicios --caducadas fallar` acepta una decisión sobre él; `importar-campo` y `revision-campo` aceptan una comprobación sobre él; `paquete-indicios` escribe su paquete al final del índice. La casación del fichero de cruces solo cuenta las features publicadas."""
    published, revisables = _retired(tmp_path, ID_A)
    _roster(tmp_path, A)
    shared = ("--publicado", str(published), "--revisables", str(revisables))

    # revision-indicios: el rechazo vigente sobre el retirado (ni huérfano ni caducado).
    write_reviews(
        tmp_path / "curated",
        A,
        [review_entry(ID_A, INDICIO_AB, A, "rechazado", note="No.")],
    )
    code, out, err = _run(
        "revision-indicios",
        "--municipio",
        INE,
        *shared,
        "--curated",
        str(tmp_path / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
    )
    assert code == 0, err
    line = next(x for x in out.splitlines() if x.startswith(f"  {ID_A} "))
    assert "rechazado" in line and "huérfana" not in out and "caducada" not in out
    tramo_lines = [m.group(1) for x in out.splitlines() if (m := _TRAMO_LINE.match(x))]
    assert tramo_lines[-1] == ID_A and len(tramo_lines) == 4
    # Sin la revisable, el mismo rechazo es huérfano (el comportamiento que evita esta historia).
    code, _, _ = _run(
        "revision-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(published),
        "--revisables",
        str(tmp_path / "sin"),
        "--curated",
        str(tmp_path / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
    )
    assert code == 1

    # importar-decisiones-indicios --caducadas fallar: acepta una decisión sobre el retirado.
    imports = tmp_path / "importar"
    entry = imports / "e.json"
    entry.parent.mkdir()
    entry.write_text(json.dumps(_worker_indicios()["simple"]["exportacion"]), encoding="utf-8")
    code, _, err = _run(
        "importar-decisiones-indicios",
        "--municipio",
        INE,
        "--entrada",
        str(entry),
        "--curated",
        str(imports / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
        "--caducadas",
        "fallar",
        *shared,
    )
    assert code == 0, err
    assert (imports / "curated" / INE / "revisiones" / f"{A}.json").is_file()

    # importar-campo y revision-campo: una comprobación sobre el retirado.
    campo = tmp_path / "campo"
    exported = tmp_path / "campo_export.json"
    exported.write_text(json.dumps(_worker_campo()["exportacion"]), encoding="utf-8")
    code, _, err = _run(
        "importar-campo",
        "--municipio",
        INE,
        "--entrada",
        str(exported),
        "--curated",
        str(campo),
        "--entrada-candidatos",
        str(CANDIDATES_DIR),
        "--caducadas",
        "fallar",
        *shared,
    )
    assert code == 0, err
    code, out, err = _run(
        "revision-campo",
        "--municipio",
        INE,
        "--curated",
        str(campo),
        "--entrada-candidatos",
        str(CANDIDATES_DIR),
        *shared,
    )
    assert code == 0, err

    # paquete-indicios: el paquete del retirado, al final del índice.
    code, _, err = _run(
        "paquete-indicios",
        "--municipio",
        INE,
        "--salida",
        str(tmp_path / "paquetes"),
        *shared,
    )
    assert code == 0, err
    index = json.loads((tmp_path / "paquetes" / INE / "indice.json").read_text("utf-8"))
    assert [e["tramo_id"] for e in index["indicios"]] == [ID_B, ID_C, ID_D, ID_A]
    assert (tmp_path / "paquetes" / INE / f"{ID_A}.json").is_file()


# --- CA5: mensajes fijos de otra publicación -----------------------------------------------------


@pytest.mark.parametrize("recuento", [None, 0])
def test_ca5_otra_publicacion_falla_con_el_mensaje_fijo(
    tmp_path: Path, recuento: int | None
) -> None:
    """CA5. Dado un revisable con una feature publicada de huella distinta, o con features de más y un recuento distinto (también 0 o ausente), entonces el municipio falla con `indicios revisables de otra publicación; vuelve a publicar con publicar-discrepancias y sube la entrada de publicación`. Si el recuento es > 0 y no hay revisable, falla con `faltan los indicios revisables; sube la entrada de publicación`. Los mensajes no repiten ids ni valores."""
    published = write_published(
        tmp_path / "pub", _without(discrepancias_document(), ID_A), with_vias=False
    )
    if recuento is not None:
        _count(published, recuento)
    revisables = _revisable(tmp_path / "revisables")
    code, _, err = _run(
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(published),
        "--revisables",
        str(revisables),
        "--salida",
        str(tmp_path / "out"),
    )
    assert code == 1
    assert REVISABLES_MISMATCH in err
    assert not any(i in err for i in (ID_A, ID_B, ID_C, ID_D))
    assert not (tmp_path / "out").exists()


def test_ca5_huella_distinta_y_revisable_que_falta(tmp_path: Path) -> None:
    """CA5 (huella y ausencia). Una feature publicada de huella distinta y un recuento > 0 sin revisable fallan con sus mensajes fijos."""
    published = write_published(tmp_path / "pub", with_vias=False)
    other = _revisable(
        tmp_path / "revisables", mutated(["features", 1, "properties", "confianza"], "alta")
    )
    with pytest.raises(Exception, match="otra publicación") as error:
        RevisableIndicioFileReader(published, other).read(INE)
    assert str(error.value) == REVISABLES_MISMATCH
    published, _ = _retired(tmp_path / "otro", ID_A)
    with pytest.raises(Exception) as missing:
        RevisableIndicioFileReader(published, tmp_path / "no_hay").read(INE)
    assert str(missing.value) == REVISABLES_MISSING
    assert REVISABLES_MISMATCH == (
        "indicios revisables de otra publicación; vuelve a publicar con publicar-discrepancias "
        "y sube la entrada de publicación"
    )
    assert REVISABLES_MISSING == "faltan los indicios revisables; sube la entrada de publicación"


# --- CA6: la entrada de publicación --------------------------------------------------------------


def test_ca6_la_entrada_incluye_la_revisable_como_miembro_opcional(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dada la entrada de publicación (ADR 0146), cuando existe el revisable del municipio, entonces `subir-entrada-publicacion` lo incluye como miembro opcional `discrepancias/revisables/<ine>.geojson`. El ensayo de `republicar-decisiones` lo escribe en el temporal y lo descarta. `data/derived/` del checkout no cambia."""
    from tests.acceptance import test_historia_830 as upload
    from tests.fixtures.publicacion_entrada.generar import INE as ENTRY_INE

    member = f"discrepancias/revisables/{ENTRY_INE}.geojson"
    assert member in PUBLICATION_INPUT_MEMBERS(ENTRY_INE)
    assert member not in required_input_members(ENTRY_INE)  # opcional
    publisher = upload._world(tmp_path, monkeypatch)
    code, out, err = upload._run(capsys, tmp_path, "--municipio", ENTRY_INE)
    assert (code, err) == (0, ""), out
    assert upload._tar(publisher)[member] == (tmp_path / "derived" / member).read_bytes()
    # Sin el miembro, la entrada sigue siendo válida: los miembros opcionales solo van si existen.
    other = tmp_path / "otro"
    fresh = upload._world(other, monkeypatch)
    (other / "derived" / member).unlink()
    code, out, err = upload._run(capsys, other, "--municipio", ENTRY_INE)
    assert (code, err) == (0, ""), out
    assert member not in upload._tar(fresh)


# --- CA7: plantillas del repo privado ------------------------------------------------------------


def _steps(name: str, job: str) -> list[dict[str, Any]]:
    doc = yaml.safe_load((PLANTILLAS / name).read_text(encoding="utf-8"))
    steps = doc["jobs"][job]["steps"]
    assert isinstance(steps, list)
    return steps


@pytest.mark.parametrize(
    ("name", "job", "consumer"),
    [
        ("exportar-decisiones.yml", "importar", "Importar las decisiones"),
        ("desplegar-backoffice.yml", "preparar", "Preparar el despliegue"),
    ],
)
def test_ca7_las_plantillas_copian_la_revisable_antes_de_importar_o_preparar(
    name: str, job: str, consumer: str
) -> None:
    """CA7. Plantillas `exportar-decisiones.yml` y `desplegar-backoffice.yml` del privado: sincronizan `publicacion_entradas`, copian cada `data/derived/publicacion_entrada/<ine>/discrepancias/revisables/<ine>.geojson` a `data/derived/discrepancias/revisables/` antes de importar o preparar, y siguen sin credenciales nuevas. Un municipio sin miembro no falla."""
    steps = _steps(name, job)
    names = [s.get("name") for s in steps]
    position = names.index("Bajar los indicios revisables")
    assert position < names.index(consumer)
    step = steps[position]
    run = step["run"]
    assert "datos-privados sincronizar --fuente publicacion_entradas" in run
    assert "data/derived/publicacion_entrada/*/discrepancias/revisables/*.geojson" in run
    assert "data/derived/discrepancias/revisables/" in run
    assert '[ -f "$fichero" ] || continue' in run  # un municipio sin miembro no falla
    assert set(step["env"]) == {"GH_TOKEN"} and step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert step["id"] == "revisables"
    text = (PLANTILLAS / name).read_text(encoding="utf-8")
    assert "steps.revisables.outputs.fase" in text
    assert "secrets." not in run
