"""Historia #1023: `cauces.json` `cruces_cauce_backoffice@2` con el tipo de cruce (hija B de
#1017, ADR 0170). Todo sintético y sin red. Los docstrings copian los criterios."""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import copy
import json
import shutil
from pathlib import Path
from typing import Any, cast

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.application.assemble_backoffice_deployment import indicio_package_set_problems
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.watercourse_crossing_document import (
    WATERCOURSE_CROSSINGS_MAX_BYTES,
    watercourse_crossings_problems,
)
from tests.fixtures.backoffice.preparar import clear_env, tree
from tests.fixtures.backoffice_indicios.generar import ID_A, INE, approved_mark, write_published
from tests.infra.nodo_revision import WORKER, node_eval_json
from tests.watercourse_crossing_support import (
    layer_document,
    layer_feature,
    rect,
    standard_layer,
    write_layer,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "cauces_dorado" / "cauces_v1_28043.json"
CROSSING_A = rect(-3.3791, 40.0995, -3.3789, 40.1015)
"""Franja estrecha que corta el tramo A de lado a lado (A mide unos 200 m)."""


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)
    monkeypatch.setattr(review_texts, "INDICIO_REVIEW_TEXT_VALIDATION", approved_mark())


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _packages(capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str = "out") -> int:
    return _run(
        capsys,
        "paquete-indicios",
        "--municipio",
        INE,
        "--publicado",
        str(tmp_path / "pub"),
        "--salida",
        str(tmp_path / name),
    )[0]


def _prepare(capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str) -> tuple[int, str, str]:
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


def _arm(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[int, str, str]:
    return _run(
        capsys,
        "armar-backoffice",
        "--paquetes",
        str(tmp_path / "paquetes"),
        "--paquetes-indicios",
        str(tmp_path / "out"),
        "--worker",
        str(WORKER),
        "--salida",
        str(tmp_path / "despliegue"),
        "--municipio-indicios",
        INE,
    )


def _world(tmp_path: Path, layer: dict[str, object] | None) -> None:
    write_published(tmp_path / "pub")
    if layer is not None:
        write_layer(tmp_path / "pub", layer)


def _transversal_layer() -> dict[str, object]:
    return layer_document([layer_feature(1, CROSSING_A, "Río Ejemplo")])


def _document(tmp_path: Path, name: str = "out") -> dict[str, object]:
    value = json.loads((tmp_path / name / INE / "cauces.json").read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_ca1_cauces_json_v2_con_transversales(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un municipio con algún tramo `transversal`, cuando se ejecuta `paquete-indicios`, `preparar-despliegue-backoffice` o `revision-tanda`, entonces `cauces.json` es `cruces_cauce_backoffice@2` (`metodo` `cruce_cauce@2`) con todos los `cruce_cauce` (de los dos tipos) en el orden del índice, cada uno con `tipo` y `metros_banda`, y `umbrales` con `banda_m`, `fraccion_banda_minima` y `longitud_minima_m`. También si solo hay transversales (antes no había documento)."""
    _world(tmp_path, _transversal_layer())
    assert _packages(capsys, tmp_path) == 0
    document = _document(tmp_path)
    assert document["esquema"] == "cruces_cauce_backoffice@2"
    assert document["metodo"] == "cruce_cauce@2"
    assert document["umbrales"] == {
        "fraccion_minima": 0.5,
        "metros_minimos": 50,
        "banda_m": 150,
        "fraccion_banda_minima": 0.9,
        "longitud_minima_m": 100,
        "validados": True,
    }
    (stretch,) = cast(list[dict[str, Any]], document["tramos"])
    assert stretch["tramo_id"] == ID_A and stretch["tipo"] == "transversal"
    assert stretch["metros_dentro"] <= stretch["metros_banda"] <= stretch["longitud_m"]
    assert watercourse_crossings_problems(document) == []
    code, out, err = _prepare(capsys, tmp_path, "con")
    assert code == 0, err
    prepared = json.loads((tmp_path / "indicios_con" / INE / "cauces.json").read_text("utf-8"))
    assert prepared == document
    args = cli._build_parser().parse_args(["revision-tanda", "--tanda", "lote-1"])
    assert cli.build_prepare_batch_review(args)._watercourse is not None  # mismo caso de uso


def test_ca2_sin_transversales_el_documento_es_el_de_antes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado un municipio sin ningún `transversal`, entonces su `cauces.json` (o su ausencia) es byte a byte el de antes (`@1`, comparado con un dorado generado antes del cambio) y `huella_despliegue@1` de un despliegue sin transversales no cambia."""
    _world(tmp_path, standard_layer())
    assert _packages(capsys, tmp_path) == 0
    assert (tmp_path / "out" / INE / "cauces.json").read_bytes() == GOLDEN.read_bytes()
    # Sin capa o sin cruces no hay documento, y el despliegue es el mismo con o sin capa lejana.
    expected = None
    shutil.rmtree(tmp_path / "pub" / "servidumbre_cauces")
    for name, layer in (
        ("sin_capa", None),
        (
            "lejos",
            layer_document(
                [layer_feature(1, [[-3.5, 40.2], [-3.4, 40.2], [-3.4, 40.3], [-3.5, 40.2]], "R")]
            ),
        ),
    ):
        _world(tmp_path, layer)
        assert _prepare(capsys, tmp_path, name)[0] == 0
        assert not (tmp_path / f"indicios_{name}" / INE / "cauces.json").exists()
        built = tree(tmp_path / f"despliegue_{name}")
        expected = expected or built
        assert built == expected
        shutil.rmtree(tmp_path / "pub" / "servidumbre_cauces", ignore_errors=True)
    # Con `@1` la huella del despliegue depende solo de los bytes, que son los del dorado.
    _world(tmp_path, standard_layer())
    assert _prepare(capsys, tmp_path, "v1")[0] == 0
    assert (tmp_path / "indicios_v1" / INE / "cauces.json").read_bytes() == GOLDEN.read_bytes()


def _mutated(good: dict[str, object], change: str) -> dict[str, object]:
    doc = copy.deepcopy(good)
    stretch: dict[str, int | str] = doc["tramos"][0]  # type: ignore[index]
    if change == "clave de documento":
        doc["extra"] = 1
    elif change == "clave de umbrales":
        doc["umbrales"]["extra"] = 1  # type: ignore[index]
    elif change == "clave de tramo":
        stretch["extra"] = 1
    elif change == "tipo desconocido":
        stretch["tipo"] = "diagonal"
    elif change == "banda menor que dentro":
        stretch["metros_banda"] = int(stretch["metros_dentro"]) - 1
    elif change == "banda mayor que longitud":
        stretch["metros_banda"] = int(stretch["longitud_m"]) + 1
    elif change == "metodo":
        doc["metodo"] = "cruce_cauce@1"
    elif change == "tramo fuera del índice":
        stretch["tramo_id"] = "ffffffffffffffff"
    elif change == "otro municipio":
        doc["municipio"] = "28001"
    return doc


MUTATIONS = {
    "clave de documento": "extra: clave fuera de la lista blanca",
    "clave de umbrales": "umbrales.extra: clave fuera de la lista blanca",
    "clave de tramo": "tramos[0].extra: clave fuera de la lista blanca",
    "tipo desconocido": "tramos[0].tipo: debe ser a_lo_largo o transversal",
    "banda menor que dentro": "tramos[0].metros_banda: debe estar entre metros_dentro y longitud_m",
    "banda mayor que longitud": "tramos[0].metros_banda: debe estar entre metros_dentro y longitud_m",
    "metodo": "metodo: no casa con el esquema",
    "tramo fuera del índice": "cauces.json: tramos[0].tramo_id: no está en el índice",
    "otro municipio": "cauces.json: municipio: no casa con el del índice",
}


def test_ca3_barrera_del_v2_al_armar_y_subir(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dado un `@2` mal formado (clave fuera de la lista blanca en cualquier nivel, `tipo` desconocido, `metros_banda` fuera de `metros_dentro <= metros_banda <= longitud_m`, `metodo` que no casa con el esquema, tramo fuera del índice, de otro municipio o de más de 200 000 bytes), cuando se arma, prepara o sube, entonces se rechaza con su motivo fijo, sin valores, y no se escribe ni se sube nada. Un `@1` válido sigue pasando."""
    _world(tmp_path, _transversal_layer())
    assert _packages(capsys, tmp_path) == 0
    good = _document(tmp_path)
    code, _, err = _arm(capsys, tmp_path)
    assert code == 0, err
    before = tree(tmp_path / "despliegue")
    target = tmp_path / "out" / INE / "cauces.json"
    cases = {
        name: (json.dumps(_mutated(good, name)), expected) for name, expected in MUTATIONS.items()
    }
    cases["demasiado grande"] = (
        json.dumps(good) + " " * (WATERCOURSE_CROSSINGS_MAX_BYTES + 1),
        "por encima del tope de 200000",
    )
    for name, (text, expected) in cases.items():
        target.write_text(text, encoding="utf-8")
        code, _, err = _arm(capsys, tmp_path)
        assert code == 1 and expected in err, (name, err)
        assert "ffffffffffffffff" not in err.replace(expected, ""), name  # sin valores
        assert tree(tmp_path / "despliegue") == before, name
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
    # Un `@1` válido sigue pasando.
    target.write_bytes(GOLDEN.read_bytes())
    assert watercourse_crossings_problems(json.loads(GOLDEN.read_text("utf-8"))) == []


def test_ca4_el_documento_v2_pasa_validar_cauces_de_node(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado el `@2` de Python, cuando se valida con `validarCauces` de #1022 (Node, como el CA4 de #1011), entonces pasa."""
    if shutil.which("node") is None:
        pytest.fail("no se encuentra `node` en el PATH")
    _world(tmp_path, _transversal_layer())
    assert _packages(capsys, tmp_path) == 0
    assert watercourse_crossings_problems(_document(tmp_path)) == []
    result = node_eval_json(
        "import { validarCauces } from './public/js/cauces.js';"
        "import { readFileSync } from 'node:fs';"
        f"const json = JSON.parse(readFileSync({json.dumps(str(tmp_path / 'out' / INE / 'cauces.json'))}, 'utf8'));"
        f"process.stdout.write(JSON.stringify({{ ok: validarCauces(json, '{INE}').ok }}));"
    )
    assert result == {"ok": True}


def _site_files() -> dict[str, bytes]:
    return {p.as_posix(): p.read_bytes() for p in sorted((ROOT / "site").rglob("*")) if p.is_file()}


def test_ca5_site_y_paquetes_no_cambian(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA5. `site/` no cambia byte a byte; `confianza`, `posicion`, los paquetes, `indice.json` y `huella_indicio@1` son los de antes (CA6 de la madre)."""
    _world(tmp_path, None)
    assert _packages(capsys, tmp_path, "antes") == 0
    _world(tmp_path, _transversal_layer())
    published = tree(tmp_path / "pub")
    site = _site_files()
    assert _packages(capsys, tmp_path) == 0
    assert tree(tmp_path / "pub") == published and _site_files() == site
    before, after = tree(tmp_path / "antes" / INE), tree(tmp_path / "out" / INE)
    assert set(after) - set(before) == {"cauces.json"}
    assert {n: after[n] for n in before} == before  # paquetes, índice y huellas, intactos
    assert all(b"cruce_cauce" not in data for data in site.values())


@pytest.mark.integration
def test_ca6_lote_1_en_local() -> None:
    """CA6. [integración opcional] Sobre el lote 1 en local, `revision-tanda --tanda lote-1` deja `28040/cauces.json` en `@2` con los transversales de #1021. La PR anota los recuentos, sin ids."""
    path = ROOT / "data" / "derived" / "revision" / "paquetes_indicios" / "28040" / "cauces.json"
    if not path.is_file():
        pytest.skip("sin `revision-tanda --tanda lote-1` ejecutado en este equipo")
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["esquema"] == "cruces_cauce_backoffice@2"
    assert watercourse_crossings_problems(document) == []
    assert any(t["tipo"] == "transversal" for t in document["tramos"])
