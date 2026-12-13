# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #774: cola y ficha de franjas en el backoffice y armado con `--municipio-franjas`
(ADR 0135 §5 y §7). La interfaz es JavaScript en `infra/revision-worker/public/`: sus casos de Node
(`H774 CA<n>: …`, en `infra/revision-worker/test/franjas-ficha.test.mjs`) se lanzan por nombre con
`node --test`, sin red, y se exige que pase cada nombre escrito (lección de #208). Los paquetes que
leen son los del código real de `paquete-franjas` (`tests/fixtures/backoffice_franjas/`)."""

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import strip_review_texts as review_texts
from parcel_intel.domain.strip_package import STRIP_PACKAGE_MAX_BYTES, queue_signals
from parcel_intel.domain.strip_review_texts import (
    STRIP_REVIEW_TEXTS,
    compute_strip_review_text_hash,
    strip_review_text_problems,
)
from tests.fixtures.backoffice_franjas.generar import DESTINO, approved_mark
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)
from tests.strip_review_support import INE

pytestmark = pytest.mark.acceptance

HISTORIA = 774
# Referencia catastral sintética compuesta en tiempo de test (no se escribe literal en el repo).
REFERENCE = "28043" + "A" + "00100001"
PUBLIC = WORKER / "public"
JS = PUBLIC / "js"
PAQUETES = DESTINO
NUEVOS_JS = (
    "paquete-franja.js",
    "cola-franjas.js",
    "vista-ficha-franja.js",
    "vista-cola-franjas.js",
    "pagina-ficha-franja.js",
    "pagina-cola-franjas.js",
    "ficha-franja.js",
    "inicio-franjas.js",
)
IDS = (
    "estrechamiento_via_pecuaria/2804301",
    "parcela_en_franja/2804301",
    "estrechamiento_via_pecuaria/2804302-1",
    "parcela_en_franja/2804302-2",
)


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert escritos, f"no hay casos H774 CA{criterio} escritos"
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _copy_packages(target: Path) -> Path:
    shutil.copytree(PAQUETES, target)
    return target


def _arm(
    capsys: pytest.CaptureFixture[str], packages: Path, output: Path, *extra: str
) -> tuple[int, str, str]:
    return _run(
        capsys,
        "armar-backoffice",
        "--paquetes-franjas", str(packages),
        "--paquetes", str(packages / "no-hay-candidatos"),
        "--worker", str(WORKER),
        "--salida", str(output),
        *extra,
    )  # fmt: skip


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_ca1_cola_de_franjas_en_el_orden_del_indice_con_su_estado() -> None:
    """CA1. `/franjas?municipio=<ine>` lista las franjas en el orden del índice, con nombre, señal, confianza en palabras y fracción afectada en porcentaje, y marca las ya decididas por la revisora (solo con `GET /api/franjas/mis-decisiones`, ciega a las demás). Desde la portada por municipio (ADR 0134) se llega a la cola de franjas cuando hay índice."""
    _casos(1)
    assert "inicio-franjas.js" in (PUBLIC / "franjas.html").read_text(encoding="utf-8")


def test_ca2_ficha_de_la_franja_con_dos_botones_y_la_huella_del_paquete() -> None:
    """CA2. `/ficha-franja?municipio=<ine>&id=<senal>/<pieza>` pinta la pieza sobre el mapa, la evidencia, la procedencia y el cuadro de imágenes de revisión, con dos botones (`aprobado` y `rechazado`, con nota obligatoria al rechazar). Envía a `POST /api/franjas/decisiones` con la huella del paquete. **Caso no trivial obligatorio:** un id con «,» se codifica en la URL y en la ruta del paquete y se abre bien."""
    _casos(2)
    assert "ficha-franja.js" in (PUBLIC / "ficha-franja.html").read_text(encoding="utf-8")
    # Las señales de la interfaz son las de la cola del dominio (CA2 de #773 las compara con el Worker).
    senales = node_eval_json(
        "import { SENALES_FRANJA } from './public/js/paquete-franja.js';\n"
        "process.stdout.write(JSON.stringify(SENALES_FRANJA));"
    )
    assert senales == list(queue_signals())


def test_ca3_textos_nuevos_con_marca_y_copia_fiel() -> None:
    """CA3. Los textos nuevos viven en `domain/strip_review_texts.py` (`STRIP_REVIEW_TEXTS`), con copia en `TEXTOS_FRANJAS` de `config.js` (un test compara las dos). `armar-backoffice --municipio-franjas` sale con 1 sin escribir nada mientras `STRIP_REVIEW_TEXT_VALIDATION` no lleve la huella vigente; los tests la simulan con `approved_mark()`."""
    copia = node_eval_json(
        "import { TEXTOS_FRANJAS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_FRANJAS));"
    )
    assert copia == STRIP_REVIEW_TEXTS
    assert strip_review_text_problems() == ()
    # Las vistas solo usan claves que existen en la copia.
    for nombre in NUEVOS_JS:
        fuente = (JS / nombre).read_text(encoding="utf-8")
        for clave in re.findall(r"(?:nuevos|TEXTOS_FRANJAS)\.([a-z_]+)", fuente):
            assert clave in STRIP_REVIEW_TEXTS, (nombre, clave)
    # Las claves que se componen (`senal_<señal>`, `confianza_<banda>`) también existen.
    for senal in queue_signals():
        assert f"senal_{senal}" in STRIP_REVIEW_TEXTS
    for banda in ("alta", "media", "baja"):
        assert f"confianza_{banda}" in STRIP_REVIEW_TEXTS
    # Las páginas estáticas repiten el «cargando» de la copia: han de coincidir.
    assert STRIP_REVIEW_TEXTS["cola_cargando"] in (PUBLIC / "franjas.html").read_text(
        encoding="utf-8"
    )
    assert STRIP_REVIEW_TEXTS["ficha_cargando"] in (PUBLIC / "ficha-franja.html").read_text(
        encoding="utf-8"
    )
    assert compute_strip_review_text_hash() == approved_mark().text_hash


def test_ca3_armar_franjas_exige_la_marca_vigente(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3 (puerta): sin la marca vigente, `armar-backoffice --municipio-franjas` sale con 1 sin escribir nada y sin repetir ningún texto; con la huella vigente arma; con otra huella, no."""
    paquetes = _copy_packages(tmp_path / "franjas")
    despliegue = tmp_path / "despliegue"
    argv = ("--municipio-franjas", INE)
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", None)
    code, out, err = _arm(capsys, paquetes, despliegue, *argv)
    assert code == 1 and "sin marca de validación" in err and out == ""
    assert not despliegue.exists()
    assert not any(text in err for text in STRIP_REVIEW_TEXTS.values())
    mark = approved_mark()
    monkeypatch.setattr(
        review_texts,
        "STRIP_REVIEW_TEXT_VALIDATION",
        type(mark)(mark.validated_by_founder, mark.validation_url, "0" * 64),
    )
    code, _, err = _arm(capsys, paquetes, despliegue, *argv)
    assert code == 1 and "visto bueno nuevo" in err
    assert not despliegue.exists()
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", mark)
    code, _, err = _arm(capsys, paquetes, despliegue, *argv)
    assert code == 0, err
    assert (despliegue / "public" / "paquetes-franjas" / INE / "indice.json").is_file()


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", approved_mark())


def test_ca4_copia_los_paquetes_de_franjas_byte_a_byte(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, marked: None
) -> None:
    """CA4. `armar-backoffice --municipio-franjas <ine> [--paquetes-franjas DIR]` copia `public/paquetes-franjas/<ine>/` en el mismo armado, todo o nada. Basta uno de `--municipio`, `--municipio-indicios` o `--municipio-franjas`."""
    paquetes = _copy_packages(tmp_path / "franjas")
    despliegue = tmp_path / "despliegue"
    code, out, err = _arm(capsys, paquetes, despliegue, "--municipio-franjas", INE)
    assert code == 0, err
    copiado = despliegue / "public" / "paquetes-franjas" / INE
    assert _tree(copiado) == _tree(paquetes / INE)
    assert {p.parent.name for p in copiado.rglob("*.json") if p.name != "indice.json"} == {
        "estrechamiento_via_pecuaria",
        "parcela_en_franja",
    }
    assert f"franjas {INE}: 5 ficheros" in out
    # Sin ninguno de los tres, sale con 1.
    code, _, err = _run(
        capsys, "armar-backoffice", "--worker", str(WORKER), "--salida", str(tmp_path / "x")
    )
    assert code == 1 and "--municipio-franjas" in err
    code, _, err = _arm(capsys, paquetes, tmp_path / "y", "--municipio-franjas", "2804")
    assert code == 1 and "5 dígitos" in err
    code, _, err = _arm(capsys, paquetes, tmp_path / "z", "--municipio-franjas", "28999")
    assert code == 1 and "ejecuta paquete-franjas" in err
    assert not (tmp_path / "z").exists()


def _edit(path: Path, change: Any) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def test_ca4_todo_o_nada_barrera_tope_y_casacion(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, marked: None
) -> None:
    """CA4. Antes pasa `strip_package_problems` a cada paquete y al índice, aplica el tope de 2.000.000 bytes y comprueba la casación índice ↔ paquetes (`franja_id`, `municipio`, `franja_sha256`, `fichero`)."""
    base = tmp_path / "base"
    despliegue = tmp_path / "despliegue"
    previo = despliegue / "public" / "paquetes-franjas"
    previo.mkdir(parents=True)
    (despliegue / "marca.txt").write_text("anterior", encoding="utf-8")
    antes = _tree(despliegue)
    fichero = f"{INE}/{IDS[0]}.json"

    def fresh() -> Path:
        if base.exists():
            shutil.rmtree(base)
        return _copy_packages(base)

    casos: list[tuple[str, Any]] = []

    def con_referencia(path: Path) -> None:
        _edit(path, lambda d: d.update(evidencia=f"Parcela {REFERENCE}"))

    def otra_huella(path: Path) -> None:
        _edit(path, lambda d: d.update(franja_sha256="f" * 64))

    def otro_id(path: Path) -> None:
        _edit(path, lambda d: d.update(franja_id=IDS[1]))

    def otro_municipio(path: Path) -> None:
        _edit(path, lambda d: d.update(municipio="28013"))

    def clave_extra(path: Path) -> None:
        _edit(path, lambda d: d.update(propietario="x"))

    def en_el_indice(path: Path) -> None:
        _edit(path, lambda d: d["franjas"][0].update(fichero="otro.json"))

    def indice_malo(path: Path) -> None:
        _edit(path, lambda d: d.update(esquema="indice_paquetes@1"))

    def indice_otra_huella(path: Path) -> None:
        _edit(path, lambda d: d["franjas"][0].update(franja_sha256="e" * 64))

    for etiqueta, quien, cambio in (
        ("referencia", fichero, con_referencia),
        ("huella", fichero, otra_huella),
        ("id", fichero, otro_id),
        ("municipio", fichero, otro_municipio),
        ("clave", fichero, clave_extra),
        ("fichero del indice", f"{INE}/indice.json", en_el_indice),
        ("esquema del indice", f"{INE}/indice.json", indice_malo),
        ("huella del indice", f"{INE}/indice.json", indice_otra_huella),
    ):
        casos.append((etiqueta, (quien, cambio)))
    for etiqueta, (quien, cambio) in casos:
        paquetes = fresh()
        cambio(paquetes / quien)
        code, out, err = _arm(capsys, paquetes, despliegue, "--municipio-franjas", INE)
        assert code == 1 and out == "", etiqueta
        assert "FALLO franjas" in err and "No se ha escrito nada" in err, etiqueta
        assert REFERENCE not in err, etiqueta
        assert _tree(despliegue) == antes, etiqueta
    # Sobra un paquete que el índice no lista, o falta el fichero que lista.
    paquetes = fresh()
    (paquetes / INE / "parcela_en_franja" / "2804301.json").unlink()
    code, _, err = _arm(capsys, paquetes, despliegue, "--municipio-franjas", INE)
    assert code == 1 and "el fichero no existe" in err
    paquetes = fresh()
    shutil.copy(
        paquetes / INE / fichero.split("/", 1)[1],
        paquetes / INE / "estrechamiento_via_pecuaria" / "extra.json",
    )
    code, _, err = _arm(capsys, paquetes, despliegue, "--municipio-franjas", INE)
    assert code == 1 and "no están en el índice" in err
    # Tope de 2.000.000 bytes por fichero.
    paquetes = fresh()
    _edit(paquetes / fichero, lambda d: d.update(evidencia="x" * (STRIP_PACKAGE_MAX_BYTES + 1)))
    code, _, err = _arm(capsys, paquetes, despliegue, "--municipio-franjas", INE)
    assert code == 1 and "por encima del tope de 2000000" in err
    assert _tree(despliegue) == antes


def test_ca5_las_paginas_de_candidatos_e_indicios_no_cambian() -> None:
    """CA5. Las páginas de candidatos e indicios no cambian: sus tests pasan sin tocar una aserción, salvo la lista de páginas y roots de los tests estáticos (lección de #567), explicada en la PR."""
    # Se lanzan los casos de Node de candidatos (H417 y H464), indicios (H567, H760) y cruces
    # (H747): solo `test_revision_worker.py` y `test_historia_394.py` cambian (listas de páginas y
    # de roots), y lo comprueba el revisor en el diff.
    for historia in (417, 464, 567, 747, 760):
        escritos = [n for c in range(1, 25) for n in written_case_names(c, historia)]
        if not escritos:
            continue
        resultado = assert_node_tests_pass(rf"^H{historia} CA", len(escritos))
        faltan = [n for n in escritos if n not in set(resultado.passed)]
        assert not faltan, (historia, faltan)
    # Las páginas de las otras colas no llevan nada de las franjas de esta historia.
    marcas = ("TEXTOS_FRANJAS", "paquetes-franjas", "ficha-franja.", "/franjas")
    for nombre in ("ficha.html", "indicios.html", "ficha-indicio.html", "index.html"):
        texto = (PUBLIC / nombre).read_text(encoding="utf-8")
        assert not any(marca in texto for marca in marcas), nombre
    for nombre in (
        "cola.js",
        "cola-indicios.js",
        "vista-cola.js",
        "vista-ficha.js",
        "vista-ficha-indicio.js",
    ):
        texto = (JS / nombre).read_text(encoding="utf-8")
        assert not any(marca in texto for marca in marcas), nombre


def test_ca6_capturas_en_un_navegador_real() -> None:
    """CA6. Capturas en un navegador real (`test/capturar-franja.mjs` o `preview_start`) de la cola y de la ficha, adjuntas a la PR."""
    guion = (WORKER / "test" / "capturar-franja.mjs").read_text(encoding="utf-8")
    assert "tests/fixtures/backoffice_franjas/paquetes" in guion
    assert (
        "/api/franjas/mis-decisiones" in guion and "/ficha-franja" in guion and "/franjas" in guion
    )
    assert (ROOT / "tests" / "fixtures" / "backoffice_franjas" / "generar.py").is_file()
