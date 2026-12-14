# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #784: trozos retirados por #416 en la API, la cola y la ficha de franjas del
backoffice (ADR 0138 §5). La API y la interfaz son JavaScript en `infra/revision-worker/`: sus casos
de Node (`H784 CA<n>: …`, en `test/retirados-api.test.mjs` y `test/retirados-ficha.test.mjs`) se
lanzan por nombre con `node --test`, sin red, y se exige que pase cada nombre escrito (lección de
#208). Los paquetes que leen son los del código real de `paquete-franjas --retirados`
(`tests/fixtures/backoffice_franjas/paquetes_retirados/`, datos sintéticos)."""

import argparse
import json
import shutil
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import strip_review_texts as review_texts
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS
from parcel_intel.domain.strip_review_texts import (
    STRIP_REVIEW_TEXTS,
    compute_strip_review_text_hash,
    strip_review_text_problems,
)
from parcel_intel.domain.withdrawn_pieces import WithdrawnPieceRecord
from parcel_intel.domain.withdrawn_strip_review import WITHDRAWN_STRIP_REASON_TEXTS
from tests.fixtures.backoffice_franjas.generar import DESTINO_RETIRADOS, approved_mark
from tests.infra.nodo_revision import (
    ROOT,
    WORKER,
    assert_node_tests_pass,
    node_eval_json,
    written_case_names,
)
from tests.strip_publication_support import published_of, withdrawn_of, write_withdrawn
from tests.strip_review_support import (
    INE,
    VIA_IDS,
    make_world,
    parcel_strip_report,
    width_text,
)

pytestmark = pytest.mark.acceptance

HISTORIA = 784
PUBLIC = WORKER / "public"
JS = PUBLIC / "js"


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert escritos, f"no hay casos H784 CA{criterio} escritos"
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args: argparse.Namespace = cli._build_parser().parse_args(list(argv))
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_ca1_la_api_guarda_lista_y_exporta_un_trozo_con_las_reglas_de_una_franja() -> None:
    """CA1. `POST /api/franjas/decisiones` acepta un `franja_id` `retirado/<pieza>/<k>` con la huella del índice desplegado y lo guarda en `decisiones-franjas/<ine>/retirado/<pieza>/<k>/<alias>/<momento>-<hash16>.json`. `mis-decisiones`, `mi-nota` y `exportar` lo devuelven con las mismas reglas que una franja (dos decisiones, nota obligatoria al rechazar, sin `dudoso`)."""
    _casos(1)


def test_ca2_caso_no_trivial_retirado_2804301_2_3_2() -> None:
    """CA2. **Caso no trivial obligatorio:** `retirado/2804301,2-3/2` se guarda, se lista y se exporta; una lista de `decisiones-franjas/<ine>/parcela_en_franja/` no ve los objetos de `retirado/` ni a la inversa; un `retirado/<pieza>/0` o con más de 4 cifras se rechaza sin repetir el valor."""
    _casos(2)
    # La expresión del Worker es la del dominio (#773 CA6 la compara con casos de los dos lados).
    js = node_eval_json(
        "import { WITHDRAWN_STRIP_ID_RE } from './src/colecciones.js';\n"
        "process.stdout.write(JSON.stringify(WITHDRAWN_STRIP_ID_RE.test('retirado/2804301,2-3/2')));"
    )
    assert js is True


def test_ca3_la_cola_muestra_los_trozos_con_su_motivo_y_una_marca_de_origen() -> None:
    """CA3. `/franjas?municipio=<ine>` muestra los trozos retirados en el orden del índice con su motivo visible (`motivo` del índice) y una marca de origen distinta de las franjas."""
    _casos(3)
    indice = json.loads((DESTINO_RETIRADOS / INE / "indice.json").read_text(encoding="utf-8"))
    retirados = [e for e in indice["franjas"] if e.get("origen") == "retirado"]
    assert retirados and all(
        e["motivo"] in WITHDRAWN_STRIP_REASON_TEXTS.values() for e in retirados
    )


def test_ca4_la_ficha_pinta_la_pieza_el_trozo_las_senales_y_los_dos_botones() -> None:
    """CA4. `/ficha-franja?municipio=<ine>&id=retirado/<pieza>/<k>` pinta la pieza y, resaltado, el trozo retirado; el motivo; longitud y km; cada señal que lo califica con su confianza y evidencia; procedencia; el cuadro de imágenes; y dos botones con los textos «La señal de franja es real (a comprobar en campo)» (`aprobado`) y «Es calle urbana» (`rechazado`, nota obligatoria). Un texto visible deja claro que la decisión no publica nada."""
    _casos(4)
    assert (JS / "vista-ficha-retirado.js").is_file()
    assert (JS / "paquete-retirado.js").is_file()
    assert STRIP_REVIEW_TEXTS["boton_aprobar_retirado"] == (
        "La señal de franja es real (a comprobar en campo)"
    )
    assert STRIP_REVIEW_TEXTS["boton_rechazar_retirado"] == "Es calle urbana"
    assert "no publica nada" in STRIP_REVIEW_TEXTS["aviso_sin_publicar"]
    # Las claves del paquete son la lista blanca del dominio.
    from parcel_intel.domain.strip_package import WITHDRAWN_STRIP_PACKAGE_KEYS

    claves = node_eval_json(
        "import { CLAVES_PAQUETE_RETIRADO, CLAVES_SENAL_RETIRADO } from './public/js/paquete-retirado.js';\n"
        "process.stdout.write(JSON.stringify({ paquete: CLAVES_PAQUETE_RETIRADO, senal: CLAVES_SENAL_RETIRADO }));"
    )
    assert isinstance(claves, dict)
    assert set(claves["paquete"]) == set(WITHDRAWN_STRIP_PACKAGE_KEYS)
    senales = WITHDRAWN_STRIP_PACKAGE_KEYS["senales"]
    assert isinstance(senales, list) and set(claves["senal"]) == set(senales[0])


def test_ca5_textos_con_copia_fiel_y_puerta_de_la_marca(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Los textos nuevos (botones, aviso, motivos de `WITHDRAWN_STRIP_REASON_TEXTS`) entran en `STRIP_REVIEW_TEXTS`, con su copia en `config.js` y el test que las compara; `armar-backoffice --municipio-franjas` sigue saliendo con 1 sin la marca vigente del fundador."""
    copia = node_eval_json(
        "import { TEXTOS_FRANJAS } from './public/js/config.js';\n"
        "process.stdout.write(JSON.stringify(TEXTOS_FRANJAS));"
    )
    assert copia == STRIP_REVIEW_TEXTS
    assert strip_review_text_problems() == ()
    for reason in WITHDRAWAL_REASONS:
        assert STRIP_REVIEW_TEXTS[f"motivo_{reason}"] == WITHDRAWN_STRIP_REASON_TEXTS[reason]
    # Las vistas nuevas solo usan claves que existen en la copia.
    import re

    for nombre in ("paquete-retirado.js", "vista-ficha-retirado.js", "vista-cola-franjas.js"):
        fuente = (JS / nombre).read_text(encoding="utf-8")
        for clave in re.findall(r"(?:nuevos|TEXTOS_FRANJAS)\.([a-z_]+)", fuente):
            assert clave in STRIP_REVIEW_TEXTS, (nombre, clave)
    # La marca vigente es None o cubre estos textos; sin marca, armar sale con 1 sin escribir nada.
    mark = review_texts.STRIP_REVIEW_TEXT_VALIDATION
    assert mark is None or mark.text_hash == compute_strip_review_text_hash()
    paquetes = tmp_path / "franjas"
    shutil.copytree(DESTINO_RETIRADOS, paquetes)
    despliegue = tmp_path / "despliegue"
    argv = (
        "armar-backoffice",
        "--paquetes-franjas", str(paquetes),
        "--paquetes", str(paquetes / "no-hay-candidatos"),
        "--worker", str(WORKER),
        "--salida", str(despliegue),
        "--municipio-franjas", INE,
    )  # fmt: skip
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", None)
    code, out, err = _run(capsys, *argv)
    assert code == 1 and "sin marca de validación" in err and out == ""
    assert not despliegue.exists()
    assert not any(text in err for text in STRIP_REVIEW_TEXTS.values())
    # Con la huella vigente arma y copia los paquetes de trozo (con su subdirectorio) byte a byte.
    monkeypatch.setattr(review_texts, "STRIP_REVIEW_TEXT_VALIDATION", approved_mark())
    code, _, err = _run(capsys, *argv)
    assert code == 0, err
    copiado = despliegue / "public" / "paquetes-franjas" / INE
    assert _tree(copiado) == _tree(DESTINO_RETIRADOS / INE)
    assert (copiado / "retirado" / "2804302-2" / "1.json").is_file()


def _trozo(x0: float, x1: float) -> WithdrawnPieceRecord:
    return WithdrawnPieceRecord(
        via="vp-2804302",
        reason="suelo_urbano",
        length_m=x1 - x0,
        km=((x0 - 465000.0, x1 - 465000.0),),
        line=((x0, 4441010.0), (x1, 4441010.0)),
    )


def test_ca6_paquete_franjas_usa_por_defecto_retirados_y_publicado(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. `paquete-franjas` pasa a usar por defecto `--retirados data/derived/retirada/interno` y `--publicado site/datos/discrepancias`; `--sin-retirados` vuelve al comportamiento de la hija A (#783) sin ellos. (El valor por defecto de `--publicado` es la raíz `site/datos`, que contiene `discrepancias/<ine>.geojson`: es la que lee `PublishedIndicioFileReader`, la misma de `publicar-franja`.)"""
    world = make_world(tmp_path / "mundo")
    width: dict[str, tuple[str, float | None, float | None]] = {
        piece: ("sin_indicio", 0.9, None) for piece in VIA_IDS
    }
    world.write_width(width_text(width))
    world.write_parcel_strip(parcel_strip_report({"2804302-2": 0.3}))
    write_withdrawn(world, (_trozo(465350.0, 465450.0),))
    # Los valores por defecto, en el directorio de trabajo.
    trabajo = tmp_path / "trabajo"
    shutil.copytree(withdrawn_of(world), trabajo / "data" / "derived" / "retirada" / "interno")
    shutil.copytree(published_of(world), trabajo / "site" / "datos")
    monkeypatch.chdir(trabajo)
    # `conftest.py` apunta los dos valores por defecto a directorios temporales; aquí se devuelven
    # los literales del código, que se comprueban contra su fuente.
    fuente = (ROOT / "src" / "parcel_intel" / "cli" / "main.py").read_text(encoding="utf-8")
    assert 'DEFAULT_WITHDRAWN_DIR = Path("data/derived/retirada/interno")' in fuente
    assert 'DEFAULT_STRIP_PUBLISHED_DIR = Path("site/datos")' in fuente
    monkeypatch.setattr(cli, "DEFAULT_WITHDRAWN_DIR", Path("data/derived/retirada/interno"))
    monkeypatch.setattr(cli, "DEFAULT_STRIP_PUBLISHED_DIR", Path("site/datos"))
    base = (
        "paquete-franjas",
        "--curated", str(world.curated),
        "--revisoras", str(world.roster),
        "--capas", str(world.derived),
        "--estrechamiento", str(world.width),
        "--parcela-franja", str(world.parcel_strip),
        "--municipio", INE,
    )  # fmt: skip
    parser = cli._build_parser()
    por_defecto = parser.parse_args(["paquete-franjas", "--municipio", INE])
    assert por_defecto.retirados == Path("data/derived/retirada/interno")
    assert por_defecto.publicado == Path("site/datos")
    assert por_defecto.sin_retirados is False
    # Sin opciones: los trozos entran.
    code, out, err = _run(capsys, *base, "--salida", str(tmp_path / "con"))
    assert code == 0, err
    assert (tmp_path / "con" / INE / "retirado" / "2804302-2" / "1.json").is_file()
    assert "1 en cola" in out
    # `--sin-retirados`: solo franjas, y sin tocar los ficheros de trozos.
    code, out, err = _run(capsys, *base, "--salida", str(tmp_path / "sin"), "--sin-retirados")
    assert code == 0, err
    assert not (tmp_path / "sin" / INE / "retirado").exists()
    assert "trozos retirados" not in out
    indice = json.loads((tmp_path / "sin" / INE / "indice.json").read_text(encoding="utf-8"))
    assert all("origen" not in e for e in indice["franjas"])
    # Con `--sin-retirados` no se admiten las opciones que pedirían lo contrario.
    for opcion in ("--retirados", "--publicado"):
        code, _, err = _run(
            capsys, *base, "--salida", str(tmp_path / "x"), "--sin-retirados", opcion, "otro"
        )
        assert code == 2 and "--sin-retirados" in err
    assert not (tmp_path / "x").exists()
    # Sin ninguno de los dos ficheros, un municipio sale solo con franjas (ADR 0138 §6).
    shutil.rmtree(trabajo / "data")
    shutil.rmtree(trabajo / "site")
    code, out, err = _run(capsys, *base, "--salida", str(tmp_path / "nada"))
    assert code == 0, err
    assert "sin discrepancias publicadas; solo franjas" in out


def test_ca7_las_demas_respuestas_y_paginas_no_cambian() -> None:
    """CA7. Las respuestas de `candidatos`, `indicios`, `campo` y de las franjas sin trozos retirados siguen igual byte a byte (los tests de #773 y #774 pasan sin cambiar una aserción salvo la lista de ids admitidos, explicada en la PR). El test de pytest de CA6 de #773 compara también la expresión de `retirado`."""
    for historia in (417, 464, 567, 656, 747, 760, 773, 774):
        escritos = [n for c in range(1, 25) for n in written_case_names(c, historia)]
        if not escritos:
            continue
        resultado = assert_node_tests_pass(rf"^H{historia} CA", len(escritos))
        faltan = [n for n in escritos if n not in set(resultado.passed)]
        assert not faltan, (historia, faltan)
    # Las páginas de las otras colas no llevan nada del trozo retirado.
    marcas = ("retirado", "paquete-retirado", "vista-ficha-retirado")
    for nombre in ("ficha.html", "indicios.html", "ficha-indicio.html", "index.html"):
        texto = (PUBLIC / nombre).read_text(encoding="utf-8")
        assert not any(marca in texto for marca in marcas), nombre
    for nombre in ("cola.js", "cola-indicios.js", "vista-cola.js", "vista-ficha.js", "campo.js"):
        fuente = (JS / nombre).read_text(encoding="utf-8")
        assert not any(marca in fuente for marca in marcas), nombre


def test_ca8_capturas_en_un_navegador_real() -> None:
    """CA8. Capturas en un navegador real de la cola con un trozo retirado y de su ficha, adjuntas a la PR."""
    guion = (WORKER / "test" / "capturar-franja.mjs").read_text(encoding="utf-8")
    assert "--retirados" in guion and "paquetes_retirados" in guion
    assert (ROOT / "tests" / "fixtures" / "backoffice_franjas" / "generar.py").is_file()
    capturas = ROOT / "docs" / "diseno" / "capturas" / "ficha-retirado-backoffice"
    nombres = {p.name for p in capturas.glob("*.png")}
    assert {
        "ficha-retirado-backoffice-cola-escritorio-claro.png",
        "ficha-retirado-backoffice-ficha-escritorio-claro.png",
    } <= nombres
