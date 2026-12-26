"""Historia #1024: grupos de tramos contenidos en los paquetes de indicios (`tramo_contenido@1`,
`grupos.json`), hija A de #1018 (ADR 0172).

Todo sintético y sin red: `tests/indicio_containment_support.py` y la fixture de #563. Los
docstrings copian los criterios. El CA6 es de integración y lee la caché real si existe.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.adapters.published_layers.projection import PyprojMetricProjection
from parcel_intel.application.assemble_backoffice_deployment import indicio_package_set_problems
from parcel_intel.application.assess_indicio_containment import AssessIndicioContainmentUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.indicio_containment import (
    CONTAINMENT_MIN_SHORT_M,
    contained_pairs,
)
from parcel_intel.domain.indicio_groups_document import (
    INDICIO_GROUPS_MAX_BYTES,
    indicio_groups_problems,
)
from parcel_intel.domain.indicio_package import reviewable_indicios
from tests.fixtures.backoffice.preparar import clear_env, tree
from tests.fixtures.backoffice_indicios.generar import INE, approved_mark, write_published
from tests.indicio_containment_support import (
    contained_document,
    metric_line,
    published_file_of,
    reviewable,
    tramo_id,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "infra" / "revision-worker"


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _packages(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str = "out"
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / name),
    )


def _prepare(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str = "a"
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "preparar-despliegue-backoffice",
        "--municipio-indicios",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--paquetes-indicios",
        str(tmp_path / f"indicios_{name}"),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / f"despliegue_{name}"),
        "--cruces",
        str(tmp_path / "sin_cruces"),
    )


def _arm(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, packages: str = "out"
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / packages),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / "despliegue"),
        "--municipio-indicios",
        INE,
    )


def _document(tmp_path: Path, name: str = "out") -> dict[str, object]:
    value = json.loads((tmp_path / name / INE / "grupos.json").read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_ca1_el_par_contenido_sale_y_cada_condicion_que_falla_lo_quita() -> None:
    """CA1. Dados dos tramos de la colección revisable con la misma `tramo.via` no nula, solo líneas, contrapartes disjuntas y no vacías, el corto ≥ 50 m y ≥ 50 % del largo, y ≥ 90 % del corto a ≤ 10 m del largo en EPSG:25830, entonces `contained_pairs` da el par (largo, corto) con su fracción y sus longitudes. Con otra vía, vía nula, la misma contraparte, una unión que ya trae las dos contrapartes, un polígono, 49 m, 49 % u 89 %, no lo da."""
    assert CONTAINMENT_MIN_SHORT_M == 50.0
    items = [reviewable(1, counterparts=("IGN",)), reviewable(2)]
    result = contained_pairs("28043", items, [metric_line(0, 400), metric_line(50, 350, x=3.0)])
    (pair,) = result.pairs
    assert (pair.long_id, pair.short_id) == (tramo_id(1), tramo_id(2))
    assert pair.fraction == 1.0 and round(pair.long_m) == 400 and round(pair.short_m) == 300
    long_line = metric_line(0, 400)
    short = metric_line(50, 350, x=3.0)
    sin_par: dict[str, tuple[list, list]] = {  # type: ignore[type-arg]
        "otra vía": (
            [reviewable(1, counterparts=("IGN",)), reviewable(2, via="vp-9")],
            [long_line, short],
        ),
        "vía nula": (
            [reviewable(1, via=None, counterparts=("IGN",)), reviewable(2, via=None)],
            [long_line, short],
        ),
        "misma contraparte": ([reviewable(1), reviewable(2)], [long_line, short]),
        "unión con las dos": (
            [reviewable(1, counterparts=("IGN", "Catastro")), reviewable(2)],
            [long_line, short],
        ),
        "polígono": (
            [reviewable(1, counterparts=("IGN",)), reviewable(2, polygons=True)],
            [long_line, short],
        ),
        "49 m": (
            [reviewable(1, counterparts=("IGN",)), reviewable(2)],
            [metric_line(0, 90), metric_line(0, 49, x=1.0)],
        ),
        "49 %": (
            [reviewable(1, counterparts=("IGN",)), reviewable(2)],
            [metric_line(0, 200), metric_line(0, 98, x=1.0)],
        ),
    }
    for name, (many, shapes) in sin_par.items():
        assert contained_pairs("28043", many, shapes).pairs == (), name
    # 89 %: el corto mide 200 m y 22 m (11 %) quedan a 30 m del largo.
    from parcel_intel.domain.geometry import MultiLineGeometry

    off = MultiLineGeometry(
        lines=(((0.0, 0.0), (0.0, 178.0)), ((30.0, 178.0), (30.0, 200.0))), srid=25830
    )
    assert contained_pairs("28043", items, [long_line, off]).pairs == ()


def test_ca1_sobre_lo_publicado_con_la_proyeccion_real() -> None:
    """CA1 (de punta a punta sobre un fichero publicado). Dos tramos de la misma vía con contrapartes distintas, el corto a unos 0 m del largo, dan el par; con la misma contraparte, no."""
    for counterpart, expected in (("Catastro", 1), ("IGN", 0)):
        file = published_file_of(contained_document(counterpart_short=counterpart))
        result = AssessIndicioContainmentUseCase(PyprojMetricProjection()).assess(
            file, reviewable_indicios(file)
        )
        assert len(result.pairs) == expected


def test_ca2_un_tramo_con_dos_pares_no_se_agrupa_y_se_cuenta() -> None:
    """CA2. Dado un tramo que cumple con dos tramos, entonces ninguno de esos pares sale y `ambiguous` lo cuenta."""
    items = [
        reviewable(1, counterparts=("IGN",)),
        reviewable(2, counterparts=("Catastro",)),
        reviewable(3, counterparts=("Otra",)),
    ]
    shapes = [metric_line(0, 400), metric_line(50, 350, x=2.0), metric_line(60, 340, x=4.0)]
    result = contained_pairs("28043", items, shapes)
    assert result.pairs == ()
    assert result.ambiguous == 3


def test_ca3_grupos_json_junto_al_indice_y_lo_demas_igual(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dado un municipio con algún par, cuando se ejecuta `paquete-indicios`, `preparar-despliegue-backoffice` o `revision-tanda`, entonces junto a `indice.json` sale `grupos.json` (`grupos_tramos_backoffice@1`, claves del diseño, en el orden del índice del largo). Paquetes, `indice.json`, `cauces.json`, `cruces.json` y `huella_indicio@1` no cambian byte a byte. Sin pares, no hay `grupos.json` y `huella_despliegue@1` es la de antes. El resumen dice `grupos de tramos: <n> en <m> municipios (<k> ambiguos)` solo si hay alguno."""
    write_published(tmp_path / "pub", contained_document())
    code, out, err = _packages(capsys, tmp_path)
    assert code == 0, err
    assert f"{INE}: 1 grupos de tramos (0 ambiguos)" in out
    document = _document(tmp_path)
    assert document["esquema"] == "grupos_tramos_backoffice@1"
    assert set(document) == {
        "esquema",
        "municipio",
        "metodo",
        "umbrales",
        "tramos_ambiguos",
        "grupos",
    }
    assert [(g["largo"], g["corto"]) for g in document["grupos"]] == [(tramo_id(1), tramo_id(2))]  # type: ignore[attr-defined]
    # «Los de antes»: sin la regla (mismo publicado con la misma contraparte), los mismos
    # ficheros menos `grupos.json`, con los mismos bytes en los demás.
    both = contained_document(counterpart_short="IGN")
    write_published(tmp_path / "pub", both)
    assert _packages(capsys, tmp_path, "antes")[0] == 0
    assert not (tmp_path / "antes" / INE / "grupos.json").exists()
    code, out, _ = _prepare(capsys, tmp_path, "sin")
    assert code == 0 and "grupos de tramos" not in out
    sin_huella = [x for x in out.splitlines() if x.startswith("huella:")]
    write_published(tmp_path / "pub", contained_document())
    code, out, err = _prepare(capsys, tmp_path, "con")
    assert code == 0, err
    assert "grupos de tramos: 1 en 1 municipios (0 ambiguos)" in out
    assert [x for x in out.splitlines() if x.startswith("huella:")] != sin_huella
    assert (tmp_path / "indicios_con" / INE / "grupos.json").is_file()
    assert (
        tmp_path / "despliegue_con" / "public" / "paquetes-indicios" / INE / "grupos.json"
    ).is_file()
    args = cli._build_parser().parse_args(["revision-tanda", "--tanda", "lote-1"])
    assert cli.build_prepare_batch_review(args)._packages._containment is not None
    assert (
        cli.build_indicio_packages_use_case(tmp_path / "pub", tmp_path / "x")._containment
        is not None
    )


def test_ca3_los_paquetes_son_byte_a_byte_los_de_antes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3 (byte a byte). Con la regla apagada y encendida, los paquetes, `indice.json` y `huella_indicio@1` son los mismos."""
    write_published(tmp_path / "pub", contained_document())
    assert _packages(capsys, tmp_path)[0] == 0
    with_groups = tree(tmp_path / "out" / INE)
    # Misma colección con la misma contraparte en los dos: no hay par, y el resto es idéntico
    # salvo la contraparte del corto; comparar paquete a paquete exige la regla apagada.
    from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
    from parcel_intel.adapters.kit_campo import PublishedLayerFileReader
    from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
    from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase

    BuildIndicioPackagesUseCase(
        PublishedIndicioFileReader(tmp_path / "pub"),
        PublishedLayerFileReader(tmp_path / "pub"),
        JsonIndicioPackageSink(tmp_path / "apagada"),
    ).execute([INE])
    without = tree(tmp_path / "apagada" / INE)
    assert set(with_groups) - set(without) == {"grupos.json"}
    assert {name: with_groups[name] for name in without} == without


def test_ca4_barrera_al_armar_preparar_y_subir(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado un `grupos.json` mal formado, con un id fuera del índice, con `largo` igual a `corto`, con un tramo en dos grupos, de otro municipio o de más de 200 000 bytes, cuando se ejecuta `armar-backoffice`, `preparar-despliegue-backoffice` (`FALLO armado`, salida 4) o `datos-privados subir-paquetes-revision`, entonces se rechaza con su motivo fijo, sin valores, y no se escribe ni se sube nada. Uno válido se copia a `public/paquetes-indicios/<ine>/grupos.json` y no cuenta como paquete en la casación."""
    write_published(tmp_path / "pub", contained_document(extra=1))
    assert _packages(capsys, tmp_path)[0] == 0
    good = _document(tmp_path)
    code, _, err = _arm(capsys, tmp_path)
    assert code == 0, err  # no cuenta como paquete: no sale «sobra: no está en el índice»
    source = (tmp_path / "out" / INE / "grupos.json").read_bytes()
    assert tree(tmp_path / "despliegue")[f"public/paquetes-indicios/{INE}/grupos.json"] == source
    before = tree(tmp_path / "despliegue")
    target = tmp_path / "out" / INE / "grupos.json"

    def changed(mutate: object) -> str:
        value = json.loads(json.dumps(good))
        mutate(value)  # type: ignore[operator]
        return json.dumps(value)

    third = tramo_id(3)
    cases = {
        "mal formado": ("{no es json", "grupos.json: no es un JSON legible"),
        "id fuera del índice": (
            changed(lambda d: d["grupos"][0].update(corto="ffffffffffffffff")),
            "grupos.json: grupos[0].corto: no está en el índice",
        ),
        "largo igual a corto": (
            changed(lambda d: d["grupos"][0].update(corto=d["grupos"][0]["largo"])),
            "grupos.json: grupos[0].largo: no puede ser el mismo tramo que corto",
        ),
        "tramo en dos grupos": (
            changed(lambda d: d["grupos"].append({**d["grupos"][0], "largo": third})),
            "grupos.json: grupos[1].corto: tramo en más de un grupo",
        ),
        "otro municipio": (
            changed(lambda d: d.update(municipio="28001")),
            "grupos.json: municipio: no casa con el del índice",
        ),
        "demasiado grande": (
            json.dumps(good) + " " * (INDICIO_GROUPS_MAX_BYTES + 1),
            "por encima del tope de 200000",
        ),
    }
    for name, (text, expected) in cases.items():
        target.write_text(text, encoding="utf-8")
        code, _, err = _arm(capsys, tmp_path)
        assert code == 1 and expected in err, (name, err)
        assert tree(tmp_path / "despliegue") == before, name  # nada armado
        # La misma barrera en la subida de una tanda en revisión.
        root = tmp_path / "revision"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(tmp_path / "out", root)
        directory = FileBackofficeDeploymentDirectory(
            tmp_path / "sin-candidatos", WORKER, tmp_path / "x", review_indicio_packages_dir=root
        )
        files = directory.read_review_indicio_packages(INE)
        assert files is not None
        problems = indicio_package_set_problems(INE, files)
        assert any(expected in p for p in problems), (name, problems)
        assert all(p.startswith(f"indicios {INE}/") for p in problems)
    assert "datos-privados subir-paquetes-revision" in cli.REVIEW_DEPLOYMENT_COMMANDS


def test_ca4_preparar_rechaza_con_fallo_armado_y_salida_4(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4 (preparar). Un `grupos.json` que no vale ante el armado hace que `preparar-despliegue-backoffice` salga con 4 y `FALLO armado`, sin escribir el despliegue."""
    write_published(tmp_path / "pub", contained_document())
    original = cli.build_indicio_packages_use_case

    def fixed_corrupt(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        case = original(*args, **kwargs)  # type: ignore[arg-type]
        build = case._groups_document

        def broken(file, items):  # type: ignore[no-untyped-def]
            document, ambiguous, warning = build(file, items)
            assert document is not None
            groups: Any = document["grupos"]
            groups[0]["corto"] = "ffffffffffffffff"
            return document, ambiguous, warning

        setattr(case, "_groups_document", broken)  # noqa: B010
        return case

    monkeypatch.setattr(cli, "build_indicio_packages_use_case", fixed_corrupt)
    code, _, err = _prepare(capsys, tmp_path, "malo")
    assert code == 4 and "FALLO armado" in err
    assert not (tmp_path / "despliegue_malo").exists()


def _site_files() -> dict[str, bytes]:
    return {p.as_posix(): p.read_bytes() for p in sorted((ROOT / "site").rglob("*")) if p.is_file()}


def test_ca5_site_no_cambia_y_no_lleva_tramo_contenido(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA5. Dados los ficheros publicados, cuando se ejecutan los tres comandos, entonces `site/` no cambia byte a byte y ningún fichero bajo `site/` contiene `tramo_contenido`."""
    write_published(tmp_path / "pub", contained_document())
    published_before = tree(tmp_path / "pub")
    site_before = _site_files()
    assert _packages(capsys, tmp_path)[0] == 0
    assert _prepare(capsys, tmp_path)[0] == 0
    assert tree(tmp_path / "pub") == published_before  # lo publicado, intacto
    assert _site_files() == site_before  # y `site/` del repo, también
    assert all(b"tramo_contenido" not in data for data in site_before.values())
    assert all(b"tramo_contenido" not in data for data in published_before.values())
    from parcel_intel.adapters.evidence_packages.deployment_directory import (
        is_forbidden_review_output,
    )

    args = cli._build_parser().parse_args(
        ["revision-tanda", "--tanda", "lote-1", "--salida", "site/datos"]
    )
    assert is_forbidden_review_output(args.salida)
    assert indicio_groups_problems(_document(tmp_path)) == []


@pytest.mark.integration
def test_ca6_sobre_lo_publicado_del_piloto_salen_grupos_validos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. [integración] Sobre la caché real, `revision-tanda --tanda lote-1` y el empaquetado del piloto dan por municipio los recuentos de grupos y de ambiguos (se esperan unos 8 y 8), y el par de Ciempozuelos que vio el fundador sale agrupado. La PR anota las cifras sin ids ni coordenadas, y cuántos grupos tienen `tipo` distinto en sus dos tramos."""
    published = ROOT / "site" / "datos" / "discrepancias"
    codes = sorted(p.name.removesuffix(".geojson") for p in published.glob("*.geojson"))
    if not codes:
        pytest.skip("no hay lo publicado del piloto en site/datos")
    revisables = ROOT / "data" / "derived" / "discrepancias" / "revisables"
    if not all((revisables / f"{code}.geojson").is_file() for code in codes):
        pytest.skip("sin los indicios revisables de todo el piloto en esta máquina")
    args = ["paquete-indicios", "--publicado", str(ROOT / "site" / "datos")]
    for code in codes:
        args += ["--municipio", code]
    code_, out, err = _run(capsys, *args, "--salida", str(tmp_path / "piloto"))
    assert code_ == 0, err
    counts = {
        found.split(":")[0]: int(found.split(": ")[1].split(" ")[0])
        for found in out.splitlines()
        if "grupos de tramos" in found and not found.startswith("AVISO")
    }
    assert counts, "el piloto debería tener al menos un grupo de tramos"
    for code in counts:
        document = json.loads((tmp_path / "piloto" / code / "grupos.json").read_text("utf-8"))
        assert indicio_groups_problems(document) == []
