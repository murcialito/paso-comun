"""Historia #709 — importación tolerante a decisiones caducadas, resumen y cuerpo de la PR de
decisiones (hija A2 de #707; ADR 0127).

Todo por la CLI, con `--curated` y las entradas en `tmp_path` (lección de #315), sin red
(`no_network`) y sin las variables de la guarda de entorno. Las exportaciones de indicios y de
campo salen del propio Worker (como en #566 y #658); la de candidatos es la fixture de #708.
"""

import argparse
import copy
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.backoffice_export.import_summary_json import ImportSummaryFiles
from parcel_intel.cli import main as cli
from parcel_intel.domain.decision_pr_body import (
    InvalidDecisionPrBodyError,
    decision_pr_body,
    pr_body_problems,
)
from parcel_intel.domain.import_summary import (
    ImportSummary,
    InvalidImportSummaryError,
    MunicipalSummary,
    parse_summary,
    summary_document,
)
from parcel_intel.ports.errors import ImportSummaryFileError
from tests.acceptance import test_historia_566 as indicios
from tests.acceptance import test_historia_658 as campo
from tests.fixtures.backoffice.exportaciones import generar_exportaciones as gen
from tests.fixtures.indicios_revision import ID_A, ID_B, ID_C
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
DOBLE = ROOT / "tests" / "fixtures" / "backoffice" / "exportaciones" / "doble.json"
INE = gen.INE
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BAD = "f" * 64
GHOST = "00000000000000ff"
STALE_CANDIDATE, MISSING_CANDIDATE, CURRENT_CANDIDATE = (
    "12b804770c6c38bd",
    "7107a7aa44addbb3",
    "cb30d538bb5ea601",
)


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in (*cli.PRIVATE_DATA_ENV_GUARD, "GITHUB_REPOSITORY"):
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


@dataclass
class Scenario:
    """Un importador con su exportación mezclada (vigente, caducada y ausente)."""

    command: str
    importer: str
    list_key: str
    sha_key: str
    root: Path
    curated: Path
    entry: Path
    run_args: Callable[[Path, tuple[str, ...]], list[str]]
    expected_stale: tuple[str, ...]
    expected_missing: tuple[str, ...]

    def run(
        self, capsys: pytest.CaptureFixture[str], *extra: str, entry: Path | None = None
    ) -> tuple[int, str, str]:
        args: argparse.Namespace = cli._build_parser().parse_args(
            self.run_args(entry or self.entry, extra)
        )
        code = int(args.func(args))
        out, err = capsys.readouterr()
        return code, out, err

    def document(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.entry.read_text("utf-8"))
        return loaded

    def with_document(self, name: str, document: dict[str, Any]) -> Path:
        return _write(self.root / "raw" / name, document)


def _candidatos(tmp_path: Path) -> Scenario:
    document = json.loads(DOBLE.read_text("utf-8"))
    for decision in document["decisiones"]:
        if decision["candidate_id"] == STALE_CANDIDATE:
            decision["candidate_sha256"] = BAD
        elif decision["candidate_id"] == MISSING_CANDIDATE:
            decision["candidate_id"] = GHOST
    document["resumen"]["decisiones_exportadas"] = len(document["decisiones"])
    entry = _write(tmp_path / "raw" / "export.json", document)
    curated = tmp_path / "curated"
    _write(
        curated / "revisoras.json",
        {"revisoras": [gen.REVIEWER_A, gen.REVIEWER_B], "vigente_desde": "2026-12-01"},
    )

    def run_args(path: Path, extra: tuple[str, ...]) -> list[str]:
        return [
            "importar-decisiones", "--municipio", INE, "--entrada", str(path),
            "--curated", str(curated), "--entrada-candidatos", str(CANDIDATES), *extra,
        ]  # fmt: skip

    return Scenario(
        "importar-decisiones", "candidatos", "decisiones", "candidate_sha256", tmp_path,
        curated, entry, run_args, (STALE_CANDIDATE,), (GHOST,),
    )  # fmt: skip


def _indicios(tmp_path: Path) -> Scenario:
    curated = indicios._setup(tmp_path, indicios.A, indicios.B)
    document = copy.deepcopy(indicios._worker()["doble"]["exportacion"])
    originals = list(document["decisiones"])
    for n, (tramo, sha) in enumerate(((ID_C, BAD), (GHOST, BAD)), start=1):
        for decision in originals:
            copied = dict(decision)
            copied["tramo_id"] = tramo
            copied["tramo_sha256"] = sha
            copied["decision_id"] = f"{n:x}" + decision["decision_id"][1:]
            document["decisiones"].append(copied)
    document["resumen"]["decisiones_exportadas"] = len(document["decisiones"])
    document["resumen"]["tramos_exportados"] = 3
    document["resumen"]["tramos_con_decisiones"] = 3
    entry = _write(tmp_path / "raw" / "export.json", document)

    def run_args(path: Path, extra: tuple[str, ...]) -> list[str]:
        return [
            "importar-decisiones-indicios", "--municipio", INE, "--entrada", str(path),
            "--curated", str(curated), "--publicado", str(tmp_path / "pub"),
            "--revisoras", str(tmp_path / "revisoras.json"), *extra,
        ]  # fmt: skip

    return Scenario(
        "importar-decisiones-indicios", "indicios", "decisiones", "tramo_sha256", tmp_path,
        curated, entry, run_args, (ID_C,), (GHOST,),
    )  # fmt: skip


def _campo(tmp_path: Path) -> Scenario:
    curated = campo._setup(tmp_path)
    export = campo._export()
    cid = campo._candidate().candidate_id
    for record in export["registros"]:
        if record["coleccion"] == "candidatos" or record["id"] == ID_B:
            record["huella"] = BAD
    ghost = copy.deepcopy(next(r for r in export["registros"] if r["id"] == ID_A))
    ghost["id"] = GHOST
    export["registros"].append(ghost)
    export["resumen"]["registros_exportados"] += 1
    export["resumen"]["registros_leidos"] += 1
    entry = campo._entry(tmp_path, export)

    def run_args(path: Path, extra: tuple[str, ...]) -> list[str]:
        return campo._argv(tmp_path, curated, path, extra=extra)

    return Scenario(
        "importar-campo", "campo", "registros", "huella", tmp_path, curated, entry, run_args,
        tuple(sorted((f"candidatos/{cid}", f"indicios/{ID_B}"))), (f"indicios/{GHOST}",),
    )  # fmt: skip


BUILDERS = {"candidatos": _candidatos, "indicios": _indicios, "campo": _campo}
ALL = pytest.mark.parametrize("importer", sorted(BUILDERS))


def _summary_of(path: Path) -> ImportSummary:
    return ImportSummaryFiles().read(path)


# --- CA1 ---------------------------------------------------------------------------------------


@ALL
def test_ca1_informar_importa_las_vigentes_y_lista_las_otras(
    importer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un fichero con decisiones caducadas, ausentes y vigentes mezcladas, con
    `--caducadas informar`, entonces se importan las vigentes, no se escribe ninguna caducada y
    el resumen las lista ordenadas, sin huellas. Vale para los tres importadores."""
    s = BUILDERS[importer](tmp_path)
    summary_path = tmp_path / "out" / "resumen.json"
    code, out, err = s.run(capsys, "--caducadas", "informar", "--resumen", str(summary_path))
    assert code == 0, err
    (municipal,) = _summary_of(summary_path).municipalities
    assert municipal.status == "importado" and municipal.code == INE
    assert municipal.stale == s.expected_stale and municipal.missing == s.expected_missing
    assert municipal.new >= 1 and municipal.files >= 1
    assert f"  caducadas={len(s.expected_stale)} ausentes={len(s.expected_missing)}" in out
    written = b"".join(_tree(s.curated).values()).decode("utf-8", "replace")
    for element in (*s.expected_stale, *s.expected_missing):
        assert element.split("/")[-1] not in written
    assert BAD not in summary_path.read_text("utf-8") + out + err


@ALL
def test_ca1_sin_la_opcion_la_salida_es_la_de_hoy(
    importer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1 (complemento). Sin la opción, la salida y el código de salida son los de hoy, byte a
    byte: `fallar` por defecto y explícito dan lo mismo, falla el municipio entero sin escribir
    y sin la línea de caducadas."""
    s = BUILDERS[importer](tmp_path)
    default = s.run(capsys)
    explicit = s.run(capsys, "--caducadas", "fallar")
    assert default == explicit
    code, out, err = default
    assert code == 1 and out == "" and f"FALLO {INE}: " in err
    assert "caducadas=" not in out + err
    assert not any(p.suffix == ".json" and "revisiones" in str(p) for p in s.curated.rglob("*"))


# --- CA2 ---------------------------------------------------------------------------------------


def _extra_key_with_at(document: dict[str, Any], key: str) -> None:
    document[key][0]["nota"] = "alguien@ejemplo.org"


def _bad_instant(document: dict[str, Any], key: str) -> None:
    field = "registrado_en" if key == "registros" else "decidido_en"
    document[key][0][field] = "ayer"


@ALL
@pytest.mark.parametrize("mutate", [_extra_key_with_at, _bad_instant])
def test_ca2_cualquier_otro_fallo_de_validacion_falla_el_municipio_entero(
    importer: str,
    mutate: Callable[[dict[str, Any], str], None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA2. Dado cualquier otro fallo de validación (`@`, nota, forma de referencia catastral,
    esquema, instante, choque con una heredada), el municipio falla entero sin escribir, también
    con `informar`."""
    s = BUILDERS[importer](tmp_path)
    document = s.document()
    mutate(document, s.list_key)
    before = _tree(s.curated)
    summary_path = tmp_path / "out" / "resumen.json"
    code, _out, err = s.run(
        capsys,
        "--caducadas",
        "informar",
        "--resumen",
        str(summary_path),
        entry=s.with_document("malo.json", document),
    )
    assert code == 1 and "alguien@ejemplo.org" not in err
    assert _tree(s.curated) == before
    (municipal,) = _summary_of(summary_path).municipalities
    assert municipal == MunicipalSummary(INE, "fallo")


# --- CA3 ---------------------------------------------------------------------------------------


@ALL
def test_ca3_todo_caducado_se_importa_con_cero_ficheros(
    importer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un fichero en el que todas las decisiones están caducadas, con `informar` el
    municipio sale `importado` con 0 ficheros y todas listadas."""
    s = BUILDERS[importer](tmp_path)
    document = s.document()
    for element in document[s.list_key]:
        element[s.sha_key] = BAD
    for element in document[s.list_key]:
        if importer == "candidatos" and element["candidate_id"] == GHOST:
            element["candidate_id"] = MISSING_CANDIDATE
    before = _tree(s.curated)
    summary_path = tmp_path / "out" / "resumen.json"
    code, _out, err = s.run(
        capsys,
        "--caducadas",
        "informar",
        "--resumen",
        str(summary_path),
        entry=s.with_document("todo-caducado.json", document),
    )
    assert code == 0, err
    (municipal,) = _summary_of(summary_path).municipalities
    assert municipal.status == "importado" and municipal.files == 0
    assert municipal.new == municipal.updated == municipal.unchanged == municipal.kept == 0
    listed = len(municipal.stale) + len(municipal.missing)
    assert listed >= 1
    assert _tree(s.curated) == before


# --- CA4 ---------------------------------------------------------------------------------------


def _summary(importer: str = "candidatos", **kw: Any) -> ImportSummary:
    fields: dict[str, Any] = {"new": 2, "updated": 1, "unchanged": 0, "kept": 0, "files": 2}
    fields.update(kw)
    return ImportSummary(importer, (MunicipalSummary(INE, "importado", **fields),))  # type: ignore[arg-type]


def test_ca4_el_cuerpo_solo_lleva_recuentos_ids_y_texto_fijo() -> None:
    """CA4. Dados unos resúmenes, el cuerpo solo contiene recuentos, ids y texto fijo."""
    body = decision_pr_body(
        [
            _summary(stale=(STALE_CANDIDATE,), missing=(MISSING_CANDIDATE,)),
            ImportSummary("indicios", (MunicipalSummary("28099", "fallo"),)),
        ],
        COMMIT,
    )
    assert pr_body_problems(body) == ()
    assert STALE_CANDIDATE in body and MISSING_CANDIDATE in body
    assert "28099" in body and body.rstrip().endswith(COMMIT)
    assert "solo el fundador" in body


@pytest.mark.parametrize(
    "injected",
    [
        "alguien@ejemplo.org",
        "28043A00100005",
        "?poligono=3&parcela=5",
        "Nota: el camino cruza la finca",
        "IMG_1234.jpg",
    ],
)
def test_ca4_nada_inyectado_llega_al_cuerpo(injected: str) -> None:
    """CA4. Un test falla si aparece `@`, una forma de referencia catastral o de localizador, un
    texto de nota o un nombre de foto (se inyectan en un resumen y `parse_summary` o la barrera
    lo rechazan)."""
    document = summary_document(_summary(stale=(STALE_CANDIDATE,)))
    document["municipios"][0]["caducadas"] = [injected]
    with pytest.raises(InvalidImportSummaryError) as error:
        parse_summary(document)
    assert injected not in str(error.value)
    document = summary_document(_summary())
    document["municipios"][0]["nota"] = injected
    with pytest.raises(InvalidImportSummaryError):
        parse_summary(document)
    if not injected.startswith("Nota"):  # un texto llano solo lo frena parse_summary
        assert pr_body_problems(f"Texto {injected}") != ()
    with pytest.raises(InvalidDecisionPrBodyError):
        decision_pr_body([_summary()], injected)


# --- CA5 ---------------------------------------------------------------------------------------


def test_ca5_mas_de_200_ids_se_cortan_en_200_con_y_n_mas() -> None:
    """CA5. Dados más de 200 ids caducados, el cuerpo corta la lista en 200 y añade «y N
    más». El cuerpo nunca pasa de 60.000 caracteres."""
    ids = tuple(f"{n:016x}" for n in range(250))
    body = decision_pr_body([_summary(stale=ids)], COMMIT)
    assert f"{ids[199]}" in body and ids[200] not in body
    assert "y 50 más" in body and len(body) <= 60_000


def test_ca5_el_cuerpo_nunca_pasa_de_60000_caracteres() -> None:
    """CA5 (complemento). Con tres importadores, siete municipios y miles de ids, el cuerpo
    recorta las listas hasta caber."""
    summaries = []
    for importer in ("candidatos", "indicios"):
        municipalities = tuple(
            MunicipalSummary(
                f"2804{n}",
                "importado",
                stale=tuple(f"{n:04x}{m:012x}" for m in range(900)),
            )
            for n in range(7)
        )
        summaries.append(ImportSummary(importer, municipalities))
    body = decision_pr_body(summaries, COMMIT)
    assert len(body) <= 60_000 and "más" in body and pr_body_problems(body) == ()


# --- CA6 ---------------------------------------------------------------------------------------


@ALL
@pytest.mark.parametrize("where", ["site", "curated"])
def test_ca6_resumen_bajo_site_o_curated_sale_con_1_sin_leer(
    importer: str,
    where: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. `--resumen` bajo `site/` o `curated/` sale con 1 sin leer."""
    s = BUILDERS[importer](tmp_path)

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("no debe construir nada")

    for name in ("build_import_decisions", "build_import_indicio_decisions",
                 "build_import_field_checks"):  # fmt: skip
        monkeypatch.setattr(cli, name, forbidden)
    target = ROOT / where / "resumen709.json" if where == "site" else s.curated / "resumen.json"
    code, _out, err = s.run(capsys, "--resumen", str(target))
    assert code == 1 and cli.SUMMARY_UNDER_PROTECTED in err
    assert not target.exists()


@ALL
def test_ca6_un_uso_mal_no_escribe_resumen(
    importer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6 (complemento). Un uso mal (sin `--entrada`, municipio no válido) no escribe resumen;
    un fallo de municipio sí lo escribe."""
    s = BUILDERS[importer](tmp_path)
    summary_path = tmp_path / "out" / "resumen.json"
    argv = s.run_args(s.entry, ("--resumen", str(summary_path)))
    for bad in (
        [a for a in argv if a not in ("--entrada", str(s.entry))],
        [("abc" if a == INE else a) for a in argv],
    ):
        args = cli._build_parser().parse_args(bad)
        assert args.func(args) == 1
        capsys.readouterr()
        assert not summary_path.exists()
    code, _out, _err = s.run(capsys, "--resumen", str(summary_path))
    assert code == 1
    (municipal,) = _summary_of(summary_path).municipalities
    assert municipal == MunicipalSummary(INE, "fallo")


def test_ca6_cuerpo_pr_decisiones_por_la_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """El comando `cuerpo-pr-decisiones` lee los resúmenes y escribe el cuerpo; sale con 1 si un
    resumen no vale o el `--salida` cae bajo `site/` o `curated/`."""
    first = tmp_path / "a.json"
    ImportSummaryFiles().write(_summary(stale=(STALE_CANDIDATE,)), first)
    out = tmp_path / "cuerpo.md"

    def run(*argv: str) -> int:
        args = cli._build_parser().parse_args(["cuerpo-pr-decisiones", *argv])
        code = int(args.func(args))
        capsys.readouterr()
        return code

    assert run("--resumen", str(first), "--commit", COMMIT, "--salida", str(out)) == 0
    assert STALE_CANDIDATE in out.read_text("utf-8")
    broken = _write(tmp_path / "b.json", {"formato": "otro"})
    assert run("--resumen", str(broken), "--commit", COMMIT, "--salida", str(out)) == 1
    assert run("--resumen", str(first), "--commit", "xyz", "--salida", str(out)) == 1
    site_out = ROOT / "site" / "cuerpo709.md"
    assert run("--resumen", str(first), "--commit", COMMIT, "--salida", str(site_out)) == 1
    assert not site_out.exists()
    with pytest.raises(ImportSummaryFileError):
        ImportSummaryFiles().read(broken)


# --- Revisión de #715: la pareja (id, huella) decide, no solo el id -----------------------------


def _element_id(importer: str, element: dict[str, Any]) -> str:
    if importer == "candidatos":
        return str(element["candidate_id"])
    if importer == "indicios":
        return str(element["tramo_id"])
    return f"{element['coleccion']}/{element['id']}"


@ALL
def test_dos_revisoras_con_huellas_distintas_solo_importa_la_vigente(
    importer: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un elemento decidido por dos revisoras, una con la huella actual y otra con una
    caducada, con `informar` solo se importa la de la huella actual y el elemento se lista como
    caducado."""
    s = BUILDERS[importer](tmp_path)
    document = s.document()
    skipped = set(s.expected_stale) | set(s.expected_missing)
    by_id: dict[str, list[dict[str, Any]]] = {}
    for element in document[s.list_key]:
        by_id.setdefault(_element_id(importer, element), []).append(element)
    target = next(
        i
        for i, group in by_id.items()
        if i not in skipped and len({e["revisora"] for e in group}) >= 2
    )
    group = by_id[target]
    group[1][s.sha_key] = BAD
    stale_alias = group[1]["revisora"]
    summary_path = tmp_path / "out" / "resumen.json"
    code, _out, err = s.run(
        capsys,
        "--caducadas",
        "informar",
        "--resumen",
        str(summary_path),
        entry=s.with_document("dos-huellas.json", document),
    )
    assert code == 0, err
    (municipal,) = _summary_of(summary_path).municipalities
    assert target in municipal.stale
    written = {p.name for p in s.curated.rglob("*.json")}
    assert f"{stale_alias}.json" not in written
    assert f"{group[0]['revisora']}.json" in written
