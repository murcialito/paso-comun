# ruff: noqa: E501  (las docstrings copian el criterio literal; no se parten)
"""Historia #284: borrador de la solicitud al Fondo Documental de Vías Pecuarias (MITECO).

Son tests de documentación: leen `docs/solicitud-fondo-documental-vias-pecuarias.md` y
comprueban cada criterio sobre el texto. No llaman a red ni envían nada.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs" / "solicitud-fondo-documental-vias-pecuarias.md"

MUNICIPIOS = [
    "Colmenar de Oreja",
    "Chinchón",
    "Villarejo de Salvanés",
    "Villaconejos",
    "Aranjuez",
    "Belmonte de Tajo",
    "Valdelaguna",
]


def _texto() -> str:
    return DOC.read_text(encoding="utf-8")


def _seccion(texto: str, titulo: str) -> str:
    """Devuelve el texto desde el encabezado `titulo` hasta el siguiente encabezado de nivel 2."""
    inicio = texto.index(f"## {titulo}")
    resto = texto[inicio + len(titulo) + 3 :]
    fin = re.search(r"^## ", resto, flags=re.MULTILINE)
    return resto[: fin.start()] if fin else resto


def _linea_objeto_b(texto: str) -> str:
    """Línea del fin (b) dentro de «Objeto de la consulta»."""
    objeto = _seccion(texto, "Objeto de la consulta")
    lineas = [linea for linea in objeto.splitlines() if "(b)" in linea]
    assert len(lineas) == 1, "debe haber exactamente un fin (b)"
    return lineas[0]


def test_ca1_contiene_campos_objeto_documentacion_correo_y_respuesta() -> None:
    """CA1. Dado el repo tras la PR, cuando se abre el documento nuevo en `docs/`, entonces contiene los campos del formulario, el texto de «Objeto de la consulta» con los fines (a), (b) y (c), la «Documentación solicitada» para los 7 municipios (Colmenar de Oreja, Chinchón, Villarejo de Salvanés, Villaconejos, Aranjuez, Belmonte de Tajo, Valdelaguna), el correo a `fdm@miteco.es` con su asunto y la sección «Qué hacer con la respuesta», tal como en el borrador de #280."""
    texto = _texto()

    for campo in [
        "Nombre / Apellidos / DNI",
        "Ocupación/Cargo",
        "Organismo",
        "Teléfono / E-mail",
        "Fondo",
    ]:
        assert campo in texto, f"falta el campo del formulario «{campo}»"

    objeto = _seccion(texto, "Objeto de la consulta")
    for fin in ["(a)", "(b)", "(c)"]:
        assert fin in objeto, f"falta el fin {fin} en «Objeto de la consulta»"

    documentacion = _seccion(texto, "Documentación solicitada")
    for municipio in MUNICIPIOS:
        assert municipio in documentacion, f"falta {municipio} en «Documentación solicitada»"

    correo = _seccion(texto, "Correo")
    assert "**Para:** fdm@miteco.es" in correo
    assert "**Asunto:** Solicitud de información ambiental" in correo

    assert "## Qué hacer con la respuesta" in texto


def test_ca2_web_y_correo_de_contacto_del_proyecto() -> None:
    """CA2. Dado el documento, cuando se busca la web y el correo de contacto, entonces aparecen `https://pasocomun.org` y `contacto@pasocomun.org`, y no aparece `murcialito.github.io`."""
    texto = _texto()

    assert "https://pasocomun.org" in texto
    assert "contacto@pasocomun.org" in texto
    assert "murcialito.github.io" not in texto


def test_ca3_fin_b_pide_publicar_derivados_con_cita() -> None:
    """CA3. Dado el documento, cuando se lee el fin (b), entonces pide expresamente poder publicar trazado, nombre, clase y anchura legal derivados, citando «Fondo Documental de Vías Pecuarias, MITECO» y la orden de clasificación."""
    fin_b = _linea_objeto_b(_texto())

    assert "publicación" in fin_b
    for termino in ["trazado", "nombre", "clase", "anchura legal"]:
        assert termino in fin_b, f"el fin (b) no menciona «{termino}»"
    assert "Fondo Documental de Vías Pecuarias, MITECO" in fin_b
    assert "orden de clasificación" in fin_b


def test_ca4_datos_personales_solo_como_marcadores() -> None:
    """CA4. Dado el documento, cuando se buscan datos personales, entonces nombre, apellidos, DNI, teléfono y correo personal del fundador están solo como marcadores entre corchetes (`[del fundador]`, `[Nombre y apellidos]`…), y no hay nombres de propietarios ni de colindantes."""
    texto = _texto()

    assert "**Nombre / Apellidos / DNI:** [del fundador]" in texto
    assert "**Teléfono / E-mail:** [del fundador]" in texto
    assert "[Nombre y apellidos]" in texto

    # Ningún DNI/NIE ni teléfono móvil o fijo español escrito en claro.
    assert not re.search(r"\b\d{8}[A-Za-z]\b", texto), "hay un DNI en claro"
    assert not re.search(r"(?<!\d)[6789]\d{2}[ .-]?\d{3}[ .-]?\d{3}(?!\d)", texto), (
        "hay un teléfono en claro"
    )

    # Los únicos correos son el del Fondo y el del proyecto.
    correos = set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", texto))
    assert correos <= {"fdm@miteco.es", "contacto@pasocomun.org"}, (
        f"correos no permitidos: {correos}"
    )

    # Ningún nombre de propietario o colindante: las únicas menciones son la exclusión declarada.
    assert "colindantes o propietarios" in texto
    assert not re.search(r"\b(D\.|Dña\.|Sr\.|Sra\.)\s+[A-ZÁÉÍÓÚÑ]", texto), (
        "hay un tratamiento con nombre propio"
    )


def test_ca5_cabecera_no_enviado_y_reutilizacion() -> None:
    """CA5. Dado el documento, cuando se lee su cabecera, entonces dice que es un borrador **no enviado**, que el envío lo hace el fundador y que lleva un espacio para anotar fecha de envío y respuesta; y explica cómo reutilizarlo como modelo para otros organismos (qué partes cambian: organismo, destinatario, objeto, documentación)."""
    texto = _texto()
    cabecera = texto.split("\n## ", 1)[0]

    assert "**Borrador no enviado.**" in cabecera
    assert "El envío lo hace el fundador" in cabecera
    assert "Fecha de envío:" in cabecera
    assert "Respuesta del Fondo" in cabecera

    reutilizacion = _seccion(texto, "Cómo reutilizarlo para otro organismo")
    for parte in ["Organismo", "destinatario", "Objeto", "Documentación solicitada"]:
        assert parte in reutilizacion, f"la reutilización no menciona «{parte}»"
