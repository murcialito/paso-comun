"""Tests de aceptación de la historia #191: comprobaciones de seguridad de texto del dossier.

Sin red ni base de datos. Los HTML «a mano» llevan el aviso y la línea fija; la fixture
sintética de #190 sirve para CA10.
"""

import ast
import base64
import html
from pathlib import Path

import pytest

from parcel_intel.domain import dossier_checks
from parcel_intel.domain.dossier import DOSSIER_SITE_URL, DOSSIER_SUPPORT_LINE
from parcel_intel.domain.dossier_checks import (
    DOSSIER_RULES,
    DossierViolation,
    check_dossier,
)
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.public_card import BANNED_WORDS, WARNING
from tests.fixtures.dossier.sintetico import (
    dossier_sintetico,
    identificacion_sintetica,
    mapa_sintetico,
    normativa_sintetica,
    serie_sintetica,
)

pytestmark = pytest.mark.acceptance


def _html(body: str = "", *, warning: int = 1, line: int = 1) -> str:
    header = (
        f'<header><a href="{DOSSIER_SITE_URL}">{DOSSIER_SITE_URL}</a>'
        + "".join(f"<p>{html.escape(DOSSIER_SUPPORT_LINE)}</p>" for _ in range(line))
        + "</header>"
    )
    aviso = "".join(f"<p>{html.escape(WARNING)}</p>" for _ in range(warning))
    return f"<!doctype html><html><body>{header}<main>{body}</main>{aviso}</body></html>"


def _rules(result: tuple[DossierViolation, ...]) -> dict[str, int]:
    return {v.rule: v.count for v in result if v.rule != "palabra_vetada"}


def test_ca1_html_valido_sin_violaciones() -> None:
    """Dado un HTML válido construido a mano (aviso y línea fija presentes, sin nada
    prohibido) cuando se llama a `check_dossier` entonces devuelve una tupla vacía."""
    assert check_dossier(_html("<p>Tramo de 300 m en 2023, código 28043.</p>")) == ()


def test_ca2_palabras_vetadas() -> None:
    """Dado un HTML que contiene cada término de `BANNED_WORDS`, también con mayúsculas o
    sin tildes («USURPACION»), y «incumple», «infringe», «incumplimiento» cuando se
    comprueba entonces hay una violación `palabra_vetada` por término distinto, con su
    recuento; y esos términos dentro de un atributo también se detectan."""
    extra = ("incumple", "infringe", "incumplimiento")
    body = "".join(f"<p>{w.upper()} y {w}</p>" for w in (*BANNED_WORDS, *extra))
    body = body.replace("USURPACIÓN", "USURPACION")
    found = {v.term: v.count for v in check_dossier(_html(body)) if v.rule == "palabra_vetada"}
    assert set(found) == {*BANNED_WORDS, *extra}
    assert found["delito"] == 2
    attr = [v.term for v in check_dossier(_html('<p class="propietario">x</p>'))]
    assert "propietario" in attr
    sin_tilde = [v.term for v in check_dossier(_html("<p>USURPACION</p>"))]
    assert "usurpación" in sin_tilde


@pytest.mark.parametrize(
    "reference",
    [
        "99043A90100001",
        "99043A901000010001WX",
        "9872023VH5797S0001WX",
        "9872023VH5797S",
        "99043 A 901 00001",
        "99043-A-901-00001",
        "9872023-VH5797S-0001-WX",
        "99043A901 00001",
    ],
)
def test_ca3_referencia_catastral(reference: str) -> None:
    """Dado un HTML con una referencia catastral de 14 caracteres (rústica), una de 20
    (urbana), y esas mismas con espacios o guiones intercalados cuando se comprueba
    entonces hay violación `referencia_catastral` en cada caso."""
    result = check_dossier(_html(f"<p>Ref {reference} fin</p>"))
    assert _rules(result).get("referencia_catastral", 0) >= 1


def test_ca3_sin_falsos_positivos() -> None:
    """…y no la hay con el id público de 16 hexadecimales, con años («2023») ni con el
    código de municipio de 5 dígitos."""
    body = (
        "<p><code>5ad0c0ffee15b00b</code> 2023 28043 Colmenar de Oreja (28043) "
        '<time datetime="2026-11-28">28/11/2026</time></p>'
    )
    assert check_dossier(_html(body)) == ()


@pytest.mark.parametrize(
    "text",
    [
        "titularidad",
        "Propiedad de la finca",
        "a nombre de otro",
        '<h2 id="titular">x</h2>',
        '<dl class="titular"><dt>x</dt></dl>',
    ],
)
def test_ca4_titularidad(text: str) -> None:
    """Dado un HTML con `titularidad`, `propiedad de`, `a nombre de` o una sección/clave de
    titular cuando se comprueba entonces hay violación `titularidad`."""
    assert _rules(check_dossier(_html(f"<p>{text}</p>" if "<" not in text else text))).get(
        "titularidad", 0
    )


def test_ca4_la_linea_fija_no_dispara() -> None:
    """…y la línea fija «…quien lo presente lo hace en su nombre» no dispara la regla."""
    assert "titularidad" not in _rules(check_dossier(_html()))
    assert "en su nombre" in DOSSIER_SUPPORT_LINE


def test_ca5_cadenas_prohibidas() -> None:
    """Dado `forbidden_strings=("GARCIA LOPEZ JUAN",)` y un HTML que contiene «García López
    Juan» cuando se comprueba entonces hay violación `cadena_prohibida` sin repetir la
    cadena; las de menos de 4 caracteres se ignoran y sin parámetro no hay violación."""
    page = _html("<p>García López  Juan</p>")
    result = check_dossier(page, forbidden_strings=("GARCIA LOPEZ JUAN",))
    assert _rules(result) == {"cadena_prohibida": 1}
    assert "garcia" not in repr(result).lower()
    assert check_dossier(page) == ()
    assert check_dossier(_html("<p>Ana</p>"), forbidden_strings=("Ana", "")) == ()


@pytest.mark.parametrize(
    "text, rule",
    [
        ("juan@example.org", "correo"),
        ("+34 600 123 456", "telefono"),
        ("912 345 678", "telefono"),
        ("600-123-456", "telefono"),
        ("0034600123456", "telefono"),
    ],
)
def test_ca6_contacto(text: str, rule: str) -> None:
    """Dado un HTML con un correo, un teléfono cuando se comprueba entonces hay
    violaciones `correo` / `telefono`."""
    assert _rules(check_dossier(_html(f"<p>{text}</p>"))).get(rule, 0) == 1


def test_ca6_numeros_que_no_son_telefono() -> None:
    """…y no la hay con un número que no es teléfono (coordenadas, años, un sha256)."""
    sha = "a" * 20 + "612345678" + "b" * 35
    body = f'<svg><path d="M612.3,456.7 L612345678.5,1"/></svg><p>2023 1956-1957 {sha}</p>'
    assert check_dossier(_html(body)) == ()


@pytest.mark.parametrize(
    "body",
    [
        "<script>x()</script>",
        '<p onclick="x()">a</p>',
        '<img src="https://example.org/a.png" alt="x">',
        '<link rel="stylesheet" href="a.css">',
        "<style>a{background:url(http://example.org/a.png)}</style>",
        '<iframe src="x"></iframe>',
        '<a href="https://example.org/">otro</a>',
        f'<a href="{DOSSIER_SITE_URL}">dos</a>',
        '<form action="//x.org"></form>',
        "<style>@import 'a.css';</style>",
    ],
)
def test_ca7_recursos_externos(body: str) -> None:
    """Dado un HTML con `<script>`, `onclick=`, `<img src="https://…">`, `<link>`,
    `url(http…)`, `<iframe>` o un enlace distinto del sitio cuando se comprueba entonces
    hay violación `recurso_externo`."""
    assert _rules(check_dossier(_html(body))).get("recurso_externo", 0) >= 1


def test_ca7_permitidos() -> None:
    """…y no la hay con `<img src="data:image/png;base64,…">` ni con el único enlace a la
    URL del sitio en la cabecera."""
    data = base64.b64encode(b"\x89PNG" + b"x" * 30).decode()
    assert check_dossier(_html(f'<img src="data:image/png;base64,{data}" alt="a">')) == ()


@pytest.mark.parametrize("warning, line, rule", [(0, 1, "falta_aviso"), (1, 0, "falta_linea_fija")])
def test_ca8_faltan(warning: int, line: int, rule: str) -> None:
    """Dado un HTML sin el `WARNING`, o sin la línea fija cuando se comprueba entonces hay
    violación `falta_aviso` / `falta_linea_fija`."""
    assert _rules(check_dossier(_html(warning=warning, line=line))) == {rule: 0}


@pytest.mark.parametrize("warning, line, rule", [(2, 1, "falta_aviso"), (1, 2, "falta_linea_fija")])
def test_ca8_repetidos(warning: int, line: int, rule: str) -> None:
    """…o con alguno repetido (la repetición cuenta como violación de la misma regla)."""
    assert _rules(check_dossier(_html(warning=warning, line=line))) == {rule: 2}


def test_ca9_el_resultado_no_contiene_el_texto() -> None:
    """Dado cualquier HTML con una violación de cualquier regla cuando se inspecciona el
    objeto devuelto (`repr` y campos) entonces no contiene ningún fragmento del texto de
    entrada que activó la regla salvo, en `palabra_vetada`, el término de la lista propia."""
    secretos = {
        "99043A90100001": "referencia_catastral",
        "Xyzzyplugh Qwerty": "cadena_prohibida",
        "zorro.secreto@example.org": "correo",
        "611 222 333": "telefono",
        "a nombre de Quuxbaz": "titularidad",
        "https://evil.example.net/zzz": "recurso_externo",
    }
    body = "".join(f"<p>{s}</p>" for s in secretos) + f'<img src="{list(secretos)[-1]}">'
    result = check_dossier(_html(body), forbidden_strings=("Xyzzyplugh Qwerty",))
    assert {v.rule for v in result} >= set(secretos.values())
    dump = repr(result) + " ".join(str(vars(v)) for v in result)
    for secreto in ("99043", "Xyzzy", "zorro", "611 222", "Quuxbaz", "evil.example", "zzz"):
        assert secreto not in dump
    assert all(v.rule in DOSSIER_RULES for v in result)
    assert all(not v.term for v in result if v.rule != "palabra_vetada")


def test_ca10_fixture_de_190() -> None:
    """Dado el dossier de la fixture de #190 (datos sintéticos) cuando se comprueba entonces
    la tupla es vacía; y con la misma fixture más una referencia catastral inyectada, hay
    exactamente una violación `referencia_catastral`."""
    dossier = dossier_sintetico(
        identification=identificacion_sintetica(map=mapa_sintetico()),
        images=serie_sintetica(),
        normative=normativa_sintetica(),
    )
    page = render_dossier(dossier)
    assert check_dossier(page) == ()
    assert check_dossier(render_dossier(dossier_sintetico())) == ()
    injected = page.replace("Fecha de generación:", "99043A90100001 Fecha de generación:", 1)
    assert [v for v in check_dossier(injected)] == [DossierViolation("referencia_catastral", 1)]


def test_ca10_data_uri_con_azar_no_dispara() -> None:
    """Las imágenes incrustadas se excluyen de las reglas de texto: un base64 con
    `AAAA1234567890` y `612345678` no activa ninguna regla."""
    value = "iVBOR" + "AAAA1234567890" + "612345678" + "ABCDEFGHIJKLM1" + "Propietario"
    assert check_dossier(_html(f'<img src="data:image/png;base64,{value}" alt="a">')) == ()


def test_ca11_solo_stdlib_y_dominio() -> None:
    """El módulo solo importa stdlib y `domain`; es determinista y no hace E/S."""
    tree = ast.parse(Path(dossier_checks.__file__).read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module)
    allowed_std = {"html", "re", "unicodedata", "collections.abc", "dataclasses"}
    assert {r for r in roots if not r.startswith("parcel_intel.domain")} <= allowed_std
    page = _html("<p>ilegal</p>")
    assert check_dossier(page) == check_dossier(page)
