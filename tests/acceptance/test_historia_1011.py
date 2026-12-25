"""Historia #1011: `cauces.json` por municipio en los paquetes de indicios, con barrera en el
armado y en la subida, y encendido del interruptor del Worker (hija B de #1006, ADR 0169 §4).

Todo sintético y sin red: `tests/fixtures/backoffice_indicios/generar.py` y la capa de servidumbre
inventada de `tests/watercourse_crossing_support.py`. Los docstrings copian los criterios.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
    is_forbidden_review_output,
)
from parcel_intel.application.assemble_backoffice_deployment import indicio_package_set_problems
from parcel_intel.application.build_indicio_packages import WATERCOURSE_INVALID_LAYER
from parcel_intel.cli import main as cli
from parcel_intel.domain import indicio_review_texts as review_texts
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.watercourse_crossing_document import (
    WATERCOURSE_CROSSINGS_MAX_BYTES,
    watercourse_crossings_problems,
)
from parcel_intel.domain.watercourse_crossing_review_texts import (
    WATERCOURSE_CROSSING_REVIEW_TEXTS,
    WatercourseCrossingReviewTextsError,
    check_watercourse_crossing_review_texts,
    compute_watercourse_crossing_review_text_hash,
)
from tests.fixtures.backoffice.preparar import clear_env, tree
from tests.fixtures.backoffice_indicios.generar import ID_A, INE, approved_mark, write_published
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)
from tests.watercourse_crossing_support import (
    layer_document,
    layer_feature,
    standard_layer,
    write_layer,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FAR_LAYER = [[-3.5, 40.2], [-3.4, 40.2], [-3.4, 40.3], [-3.5, 40.2]]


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


def _world(tmp_path: Path, layer: dict[str, object] | None = None) -> None:
    write_published(tmp_path / "pub")
    if layer is not None:
        write_layer(tmp_path / "pub", layer)


def _document(tmp_path: Path, name: str = "out") -> dict[str, object]:
    value = json.loads((tmp_path / name / INE / "cauces.json").read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def test_ca1_cauces_json_junto_al_indice_y_lo_demas_igual(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un municipio con algún tramo `cruce_cauce`, cuando se ejecuta `paquete-indicios`, `preparar-despliegue-backoffice` o `revision-tanda`, entonces junto a `indice.json` sale `cauces.json` (`cruces_cauce_backoffice@1`, formato de #1010) con esos tramos en el orden del índice. Los paquetes, `indice.json` y `huella_indicio@1` son byte a byte los de antes. Sin ningún tramo marcado o sin capa publicada, no hay `cauces.json` y el resumen lo cuenta."""
    _world(tmp_path, standard_layer())
    code, out, err = _packages(capsys, tmp_path)
    assert code == 0, err
    assert f"{INE}: 1 tramos con cruce de cauce" in out
    document = _document(tmp_path)
    assert document["esquema"] == "cruces_cauce_backoffice@1"
    assert [t["tramo_id"] for t in document["tramos"]] == [ID_A]  # type: ignore[attr-defined]
    index = json.loads((tmp_path / "out" / INE / "indice.json").read_text(encoding="utf-8"))
    assert [e["tramo_id"] for e in index["indicios"]][0] == ID_A
    # «Los de antes»: sin capa, los mismos ficheros menos `cauces.json`, con los mismos bytes.
    _world(tmp_path)
    shutil.rmtree(tmp_path / "pub" / "servidumbre_cauces")
    assert _packages(capsys, tmp_path, "antes")[0] == 0
    before, after = tree(tmp_path / "antes" / INE), tree(tmp_path / "out" / INE)
    assert set(after) - set(before) == {"cauces.json"}
    assert {n: after[n] for n in before} == before
    # Sin capa o sin ningún tramo marcado, sin `cauces.json` y sin línea de cruces (el resumen
    # cuenta ceros: la línea solo sale si hay alguno o algún aviso, ADR 0169 §4).
    code, out, _ = _prepare(capsys, tmp_path, "sin_capa")
    assert code == 0 and "cruces de cauce:" not in out
    assert not (tmp_path / "indicios_sin_capa" / INE / "cauces.json").exists()
    _world(tmp_path, layer_document([layer_feature(1, FAR_LAYER, "Río Lejano")]))
    assert _packages(capsys, tmp_path, "lejos")[0] == 0
    assert not (tmp_path / "lejos" / INE / "cauces.json").exists()
    # `preparar-despliegue-backoffice` y `revision-tanda` montan el mismo caso de uso.
    _world(tmp_path, standard_layer())
    code, out, err = _prepare(capsys, tmp_path, "con")
    assert code == 0, err
    assert "cruces de cauce: 1 tramos en 1 municipios" in out
    assert (tmp_path / "indicios_con" / INE / "cauces.json").is_file()
    assert (
        tmp_path / "despliegue_con" / "public" / "paquetes-indicios" / INE / "cauces.json"
    ).is_file()
    args = cli._build_parser().parse_args(["revision-tanda", "--tanda", "lote-1"])
    assert cli.build_prepare_batch_review(args)._watercourse is not None


def test_ca2_capa_que_no_vale_aviso_fijo_sin_documento_y_sin_fallo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dada una capa de servidumbre publicada que no vale, cuando se empaqueta, entonces sale el aviso fijo «capa de servidumbre de cauces no válida; sin cruces de cauce en el backoffice» sin rutas ni valores, no se escribe `cauces.json` y el comando no falla."""
    _world(tmp_path, layer_document([layer_feature(1, None, None)], redistribucion="interno"))
    code, out, err = _packages(capsys, tmp_path)
    assert code == 0, err
    assert f"AVISO {INE}: {WATERCOURSE_INVALID_LAYER}" in out
    assert WATERCOURSE_INVALID_LAYER == (
        "capa de servidumbre de cauces no válida; sin cruces de cauce en el backoffice"
    )
    aviso = next(line for line in out.splitlines() if WATERCOURSE_INVALID_LAYER in line)
    assert aviso == f"AVISO {INE}: {WATERCOURSE_INVALID_LAYER}"  # sin rutas ni valores
    assert not (tmp_path / "out" / INE / "cauces.json").exists()
    assert (tmp_path / "out" / INE / "indice.json").is_file()
    code, out, _ = _prepare(capsys, tmp_path, "aviso")
    assert code == 0 and "1 municipios sin cruces por aviso" in out


def test_ca3_barrera_al_armar_preparar_y_subir(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dado un `cauces.json` mal formado, con un `tramo_id` que no está en el índice, de otro municipio o de más de 200 000 bytes, cuando se ejecuta `armar-backoffice`, `preparar-despliegue-backoffice` o `datos-privados subir-paquetes-revision`, entonces se rechaza con su motivo fijo (en preparar, `FALLO armado` con salida 4) y no se escribe ni se sube nada. Uno válido se copia a `public/paquetes-indicios/<ine>/cauces.json`, y en la casación índice ↔ paquetes no cuenta como paquete."""
    _world(tmp_path, standard_layer())
    assert _packages(capsys, tmp_path)[0] == 0
    good = _document(tmp_path)
    code, _, err = _arm(capsys, tmp_path)
    assert code == 0, err  # no cuenta como paquete: no sale «sobra: no está en el índice»
    source = (tmp_path / "out" / INE / "cauces.json").read_bytes()
    assert tree(tmp_path / "despliegue")[f"public/paquetes-indicios/{INE}/cauces.json"] == source
    before = tree(tmp_path / "despliegue")
    target = tmp_path / "out" / INE / "cauces.json"
    other_tramo = json.loads(json.dumps(good))
    other_tramo["tramos"][0]["tramo_id"] = "ffffffffffffffff"
    other_town = json.loads(json.dumps(good))
    other_town["municipio"] = "28001"
    too_big = json.loads(json.dumps(good))
    too_big["tramos"][0]["cauce"] = None
    padding = " " * (WATERCOURSE_CROSSINGS_MAX_BYTES + 1)
    cases = {
        "mal formado": ("{no es json", "cauces.json: no es un JSON legible"),
        "tramo fuera del índice": (
            json.dumps(other_tramo),
            "cauces.json: tramos[0].tramo_id: no está en el índice",
        ),
        "otro municipio": (
            json.dumps(other_town),
            "cauces.json: municipio: no casa con el del índice",
        ),
        "demasiado grande": (json.dumps(too_big) + padding, "por encima del tope de 200000"),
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
    # `preparar`: el mismo documento malo, generado por el propio comando, no se puede (se vuelve
    # a calcular); un directorio de paquetes con uno malo y sin regenerar sale con 4.
    assert "datos-privados subir-paquetes-revision" in cli.REVIEW_DEPLOYMENT_COMMANDS
    assert "validate=indicio_package_set_problems" in (
        ROOT / "src" / "parcel_intel" / "cli" / "main.py"
    ).read_text(encoding="utf-8")


def test_ca3_preparar_rechaza_con_fallo_armado_y_salida_4(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3 (preparar). Un `cauces.json` que no vale ante el armado hace que `preparar-despliegue-backoffice` salga con 4 y `FALLO armado`, sin escribir el despliegue."""
    _world(tmp_path, standard_layer())
    from parcel_intel.domain import watercourse_crossing_document as document_module

    original = document_module.build_watercourse_crossings

    def broken(*args: object, **kwargs: object) -> dict[str, object] | None:
        built = original(*args, **kwargs)  # type: ignore[arg-type]
        if built is not None:
            built["tramos"][0]["tramo_id"] = "ffffffffffffffff"  # type: ignore[index]
        return built

    monkeypatch.setattr(
        "parcel_intel.application.build_indicio_packages.build_watercourse_crossings", broken
    )
    code, _, err = _prepare(capsys, tmp_path, "malo")
    assert code == 4 and "FALLO armado" in err
    assert not (tmp_path / "despliegue_malo").exists()


def test_ca4_el_documento_pasa_validar_cauces_de_node(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Dado el documento de Python, cuando se valida con `validarCauces` de #1010 (Node, como en #746), entonces pasa."""
    if shutil.which("node") is None:
        pytest.fail("no se encuentra `node` en el PATH")
    _world(tmp_path, standard_layer())
    assert _packages(capsys, tmp_path)[0] == 0
    document = _document(tmp_path)
    assert watercourse_crossings_problems(document) == []
    result = node_eval_json(
        "import { validarCauces } from './public/js/cauces.js';"
        "import { readFileSync } from 'node:fs';"
        f"const json = JSON.parse(readFileSync({json.dumps(str(tmp_path / 'out' / INE / 'cauces.json'))}, 'utf8'));"
        f"process.stdout.write(JSON.stringify({{ ok: validarCauces(json, '{INE}').ok }}));"
    )
    assert result == {"ok": True}


def _site_files() -> dict[str, bytes]:
    return {p.as_posix(): p.read_bytes() for p in sorted((ROOT / "site").rglob("*")) if p.is_file()}


def test_ca5_site_no_cambia_y_no_lleva_cruce_cauce(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA5. Dados los ficheros publicados, cuando se ejecutan `paquete-indicios`, `preparar-despliegue-backoffice` y `revision-tanda`, entonces `site/` no cambia byte a byte (test que compara el árbol antes y después) y ningún fichero bajo `site/` contiene `cruce_cauce`."""
    _world(tmp_path, standard_layer())
    published_before = tree(tmp_path / "pub")
    site_before = _site_files()
    assert _packages(capsys, tmp_path)[0] == 0
    assert _prepare(capsys, tmp_path)[0] == 0
    assert tree(tmp_path / "pub") == published_before  # lo publicado, intacto
    assert _site_files() == site_before  # y `site/` del repo, también
    assert all(b"cruce_cauce" not in data for data in site_before.values())
    assert all(b"cruce_cauce" not in data for data in published_before.values())
    # `revision-tanda` solo escribe bajo su `--salida` (la guarda de #988 se niega a `site/`).
    args = cli._build_parser().parse_args(
        ["revision-tanda", "--tanda", "lote-1", "--salida", "site/datos"]
    )
    assert is_forbidden_review_output(args.salida)


def test_ca6_sin_municipios_con_cruces_la_huella_es_la_de_antes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA6. Dado un despliegue sin ningún municipio con cruces de cauce, cuando se prepara, entonces `huella_despliegue@1` es la de antes."""
    _world(tmp_path)
    assert _packages(capsys, tmp_path, "sin_senal")[0] == 0
    code, _, err = _arm(capsys, tmp_path, "sin_senal")
    assert code == 0, err
    expected = tree(tmp_path / "despliegue")
    for name, layer in (
        ("sin_capa", None),
        ("lejos", layer_document([layer_feature(1, FAR_LAYER, "Río Lejano")])),
    ):
        _world(tmp_path, layer)
        code, out, err = _prepare(capsys, tmp_path, name)
        assert code == 0, err
        assert tree(tmp_path / f"despliegue_{name}") == expected, name
        digests = FileBackofficeDeploymentDirectory(
            tmp_path / "p", WORKER, tmp_path / f"despliegue_{name}"
        ).assembled_file_digests()
        assert digests and any(row.startswith("huella: ") for row in out.splitlines())
        shutil.rmtree(tmp_path / "pub" / "servidumbre_cauces", ignore_errors=True)


@pytest.mark.integration
def test_ca7_lote_1_en_local() -> None:
    """CA7. [integración opcional] Dado el lote 1 en local, cuando se ejecuta `revision-tanda --tanda lote-1`, entonces `data/derived/revision/datos/servidumbre_cauces/` tiene los tres municipios, `paquetes_indicios/28040/cauces.json` existe y el resumen da sus recuentos. La PR anota las cifras sin ids."""
    base = ROOT / "data" / "derived" / "revision"
    if not (base / "paquetes_indicios" / "28040").is_dir():
        pytest.skip("sin `revision-tanda --tanda lote-1` ejecutado en este equipo")
    layers = sorted(p.name for p in (base / "datos" / "servidumbre_cauces").glob("*.geojson"))
    assert len(layers) == 3
    assert (base / "paquetes_indicios" / "28040" / "cauces.json").is_file()


def test_ca8_textos_copia_exacta_y_marca_a_la_par_del_interruptor() -> None:
    """Resto del CA5 de #1010 (añadido a esta historia). `TEXTOS_CRUCE_CAUCE` de `config.js` es la copia exacta de `WATERCOURSE_CROSSING_REVIEW_TEXTS` de `domain/watercourse_crossing_review_texts.py`, y `CONFIG.cauces.activo` es `true` solo con la marca del fundador vigente (su huella es la de los textos de hoy). La marca es del 2026-12-25."""
    copy = node_eval_json(
        "import { TEXTOS_CRUCE_CAUCE } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_CRUCE_CAUCE));"
    )
    assert copy == WATERCOURSE_CROSSING_REVIEW_TEXTS
    active = node_eval_json(
        "import { CONFIG } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(CONFIG.cauces.activo));"
    )
    from parcel_intel.domain import watercourse_crossing_review_texts as module

    mark = module.WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION
    assert active == (mark is not None)
    assert mark is not None and mark.validated_by_founder == date(2026, 12, 25)
    assert mark.text_hash == compute_watercourse_crossing_review_text_hash()
    check_watercourse_crossing_review_texts()
    with pytest.raises(WatercourseCrossingReviewTextsError):
        check_watercourse_crossing_review_texts(None)
    with pytest.raises(WatercourseCrossingReviewTextsError):
        check_watercourse_crossing_review_texts(TextValidation(date(2026, 12, 25), "x", "0" * 64))
    # La huella canónica es la de las líneas `clave|texto` ordenadas.
    canonical = "\n".join(
        f"{k}|{WATERCOURSE_CROSSING_REVIEW_TEXTS[k]}"
        for k in sorted(WATERCOURSE_CROSSING_REVIEW_TEXTS)
    )
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == mark.text_hash


def test_ca9_la_pagina_del_municipio_tambien_rotula_los_cruces_de_cauce() -> None:
    """Hueco de #1010 que se cierra al encender el interruptor: la página del municipio pasa `caucesActivo` a su cola de indicios, pide `cauces.json`, ordena y rotula; apagado, no pide nada."""
    assert len(written_case_names(9, 1011)) >= 1
    assert_node_tests_pass(r"^H1011 CA9:", 1)


def test_el_resumen_no_imprime_ids_ni_nombres_de_cauce(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Las salidas de los comandos solo dan recuentos: ni ids de tramo ni nombres de cauce."""
    _world(tmp_path, standard_layer())
    outputs = [*_packages(capsys, tmp_path)[1:], *_prepare(capsys, tmp_path)[1:]]
    for text in outputs:
        assert ID_A not in text and "Río Ejemplo" not in text
        assert "cauces.json" not in text


def test_documentacion_comandos_runbook_y_adr() -> None:
    """La documentación dice qué hace cada comando con `cauces.json` y el ADR 0169 anota la hija B."""
    commands = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert commands.count("cauces.json") >= 3 and "cruces de cauce:" in commands
    runbook = (ROOT / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    assert "cauces.json" in runbook
    adr = next((ROOT / "docs" / "adr").glob("0169-*.md")).read_text(encoding="utf-8")
    assert "Notas de la hija B (#1011)" in adr
