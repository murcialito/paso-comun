"""Historia #249: modelo de solicitud del inventario de caminos (Ley 19/2013)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import inventory_request_template as tpl
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.public_card import BANNED_WORDS
from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = pytest.mark.acceptance

BODY = "\n".join(tpl.BODY_PARAGRAPHS)


def _run(*argv: str) -> int:
    args = cli._build_parser().parse_args(["publicar-solicitud-inventario", *argv])
    code: int = args.func(args)
    return code


def _review(tmp_path: Path, **fields: object) -> Path:
    path = tmp_path / "revision_juridica.json"
    document = {"revisado": True, "fecha": "2026-12-20", "huella_texto": tpl.text_hash()}
    document.update(fields)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_ca1_texto_con_huecos_ley_y_solo_inventario() -> None:
    """CA1. Dado el texto modelo, cuando se comprueba, entonces contiene los huecos
    (ayuntamiento, firmante, fecha), cita la Ley 19/2013 y pide solo el epígrafe de caminos del
    inventario y su cartografía."""
    for placeholder in tpl.PLACEHOLDERS:
        assert placeholder in BODY
    assert "Ley 19/2013" in BODY
    assert "epígrafe de caminos del inventario general de bienes" in BODY
    assert "cartografía" in BODY
    assert len(re.findall(r"^\d\. ", BODY, re.MULTILINE)) == 3


def test_ca2_texto_sin_referencias_ni_nombres_ni_palabras_vetadas() -> None:
    """CA2. Dado el texto modelo, cuando se comprueba, entonces no contiene referencias
    catastrales, nombres propios de personas o sociedades, ninguna palabra de `BANNED_WORDS` ni
    referencia a un tramo o finca concretos."""
    assert tpl.text_problems() == ()
    text = tpl.text_fingerprint().lower()
    assert not any(word in text for word in BANNED_WORDS)
    assert not CADASTRAL_REFERENCE_RE.search(tpl.text_fingerprint())
    assert tpl.text_problems("la finca de Fulano, S.L.")


def test_ca3_sin_revision_o_no_revisado_no_hay_pagina(tmp_path: Path) -> None:
    """CA3. Dado que no existe `revision_juridica.json` o tiene `revisado: false`, cuando se
    construye el sitio, entonces no se genera la página del modelo ni el enlace desde el visor."""
    out = tmp_path / "site"
    assert _run("--revision", str(tmp_path / "no_existe.json"), "--salida", str(out)) == 0
    assert not (out / tpl.PAGE_FILENAME).exists()
    assert _run("--revision", str(_review(tmp_path, revisado=False)), "--salida", str(out)) == 0
    assert not (out / tpl.PAGE_FILENAME).exists()
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert re.search(r"solicitudInventario: Object\.freeze\(\{\s*publicado: false,", config)


def test_ca4_revisado_con_huella_vigente_genera_pagina_autosuficiente(tmp_path: Path) -> None:
    """CA4. Dado `revisado: true` con la huella igual a la del texto vigente, cuando se
    construye el sitio, entonces se genera `site/modelo-solicitud-inventario.html` autosuficiente
    (sin red, sin formulario, imprimible) con un aviso visible de que es un modelo, de que lo
    presenta la asociación en su nombre y de que el proyecto no presenta ni registra nada."""
    out = tmp_path / "site"
    assert _run("--revision", str(_review(tmp_path)), "--salida", str(out)) == 0
    page = (out / "modelo-solicitud-inventario.html").read_text(encoding="utf-8")
    assert "<form" not in page and "<script" not in page
    assert not re.search(r"(src|href)=", page)
    assert "@media print" in page
    assert "Esto es un modelo" in page
    assert "en su propio nombre" in page
    assert "no presenta ni registra ninguna solicitud" in page
    for placeholder in tpl.PLACEHOLDERS:
        assert placeholder in page


def test_ca5_huella_distinta_falla_con_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado `revisado: true` pero con la huella distinta de la del texto vigente, cuando
    se construye, entonces falla con el motivo («texto modificado tras la revisión») y no genera
    la página."""
    out = tmp_path / "site"
    assert (
        _run("--revision", str(_review(tmp_path, huella_texto="a" * 64)), "--salida", str(out)) == 1
    )
    assert "texto modificado tras la revisión" in capsys.readouterr().err
    assert not (out / tpl.PAGE_FILENAME).exists()


def test_ca6_ficha_del_inventario_enlaza_solo_si_la_pagina_existe(tmp_path: Path) -> None:
    """CA6. Dado que la página existe, cuando se abre el visor, entonces la ficha del inventario
    de #238 la enlaza; si no existe, no hay enlace roto."""
    assert_node_tests_pass("H249 CA6", tmp_path)
    config = (SITE / "config.js").read_text(encoding="utf-8")
    match = re.search(r"solicitudInventario: Object\.freeze\(\{\s*publicado: (true|false),", config)
    assert match is not None
    assert (match.group(1) == "true") == (SITE / tpl.PAGE_FILENAME).exists()
    assert tpl.LINK_LABEL in config


def test_ca7_sin_datos_personales_y_con_atribucion_y_licencia(tmp_path: Path) -> None:
    """CA7. Dado cualquier salida, cuando se inspecciona, entonces no contiene datos personales
    ni titularidad y la página lleva atribución y licencia abierta del proyecto."""
    out = tmp_path / "site"
    assert _run("--revision", str(_review(tmp_path)), "--salida", str(out)) == 0
    page = (out / tpl.PAGE_FILENAME).read_text(encoding="utf-8")
    assert "CC BY 4.0" in page and "https://pasocomun.org/" in page
    assert not CADASTRAL_REFERENCE_RE.search(page)
    assert not any(word in page.lower() for word in BANNED_WORDS)
    assert not re.search(r"[\w.]+@[\w.]+", page)
