"""Historia #104: ADR de coste y alojamiento de los avisos con foto (opciones y estimación).

Historia de documentación: los tests leen el ADR nuevo de `docs/adr/` (buscado por sufijo, no por
número, lección de #43) y el ADR de privacidad de #102 (también por sufijo). Sin red.
"""

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS, banned_words_in

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
ADR_DIR = REPO / "docs" / "adr"
SUFIJO = "-coste-y-alojamiento-de-los-avisos-con-foto.md"
SUFIJO_PRIVACIDAD = "-privacidad-y-moderacion-de-avisos-con-foto.md"

OPCIONES = ["a1", "a2", "a3", "b1", "b2", "b3", "c1", "c2"]
URL_RE = re.compile(r"https://\S+")
FECHA_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _unico(sufijo: str) -> Path:
    adrs = sorted(ADR_DIR.glob(f"*{sufijo}"))
    assert len(adrs) == 1, f"debe existir exactamente un ADR con el sufijo {sufijo}"
    return adrs[0]


def _adr() -> str:
    return _unico(SUFIJO).read_text(encoding="utf-8")


def _seccion(titulo: str, texto: str | None = None) -> str:
    """Texto de una sección `### titulo` (título incluido), hasta el siguiente `### ` o `## `."""
    lineas = (_adr() if texto is None else texto).splitlines()
    inicio = next(i for i, linea in enumerate(lineas) if linea.startswith(f"### {titulo}"))
    resto = lineas[inicio + 1 :]
    fin = next(
        (i for i, linea in enumerate(resto) if linea.startswith("### ") or linea.startswith("## ")),
        len(resto),
    )
    return "\n".join([lineas[inicio], *resto[:fin]])


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _tabla(seccion: str) -> tuple[list[str], list[list[str]]]:
    """Cabecera y filas de datos de la primera tabla de una sección."""
    filas = []
    for linea in seccion.splitlines():
        if linea.startswith("| ") and "---" not in linea:
            filas.append([c.strip() for c in linea.strip().strip("|").split("|")])
    assert filas, "la sección no tiene tabla"
    cabecera = filas[0]
    datos = [f for f in filas[1:] if f != cabecera]
    for fila in datos:
        assert len(fila) == len(cabecera), fila
    return cabecera, datos


def _por_id(seccion: str) -> dict[str, list[str]]:
    _, datos = _tabla(seccion)
    return {fila[0]: fila for fila in datos}


def test_ca1_opciones_de_recepcion_con_datos_de_terceros() -> None:
    """Dado el ADR, cuando se lee la comparativa, entonces recoge al menos estas opciones de
    recepción: (a) sin backend, aviso como issue o formulario con envío por correo o por un canal
    público; (b) formulario estático con servicio gratuito de terceros; (c) backend mínimo propio.
    Cada una con qué datos de terceros toca."""
    cabecera, datos = _tabla(_seccion("Opciones de recepción"))
    assert "Datos de terceros" in cabecera
    columna = cabecera.index("Datos de terceros")
    ids = [fila[0] for fila in datos]
    assert ids == OPCIONES
    for familia in "abc":
        assert any(i.startswith(familia) for i in ids), familia
    for fila in datos:
        assert fila[columna], fila[0]
    filas = {fila[0]: _plano(" ".join(fila)) for fila in datos}
    assert "Issue de GitHub" in filas["a1"]
    assert "Correo" in filas["a2"] and "`mailto:`" in filas["a2"]
    assert "Canal público" in filas["a3"]
    assert "Tally" in filas["b1"]
    assert "Backend mínimo" in filas["c1"]


def test_ca2_coste_mensual_con_supuestos_y_tres_escenarios() -> None:
    """Dado el ADR, cuando se lee la comparativa, entonces para cada opción da una estimación de
    coste mensual con supuestos explícitos (avisos al mes, tamaño medio de foto, tráfico) en tres
    escenarios (pocos, base, muchos) y los límites de la capa gratuita con la fuente primaria
    consultada y su fecha."""
    supuestos = _seccion("Supuestos")
    # Confirmados por el fundador: la subsección ya no dice «(a revisar con el fundador)».
    assert supuestos.splitlines()[0] == "### Supuestos"
    assert "Confirmados por el fundador" in supuestos
    cabecera, datos = _tabla(supuestos)
    assert cabecera == ["Supuesto", "pocos", "base", "muchos"]
    nombres = [fila[0] for fila in datos]
    assert "Avisos al mes" in nombres
    assert any(n.startswith("Foto original") for n in nombres)
    assert "Visitas al visor al mes" in nombres
    valores = {fila[0]: fila[1:] for fila in datos}
    assert valores["Avisos al mes"] == ["5", "30", "300"]
    assert "Tráfico de fotos publicadas al mes" in supuestos

    cabecera, datos = _tabla(_seccion("Coste mensual por escenario"))
    assert cabecera[:4] == ["Id", "pocos", "base", "muchos"]
    assert [fila[0] for fila in datos] == OPCIONES
    for fila in datos:
        assert all(celda for celda in fila[1:4]), fila[0]
    filas = {fila[0]: fila for fila in datos}
    # Corrección del arquitecto para b2 y cuota del buzón para a2 (comentarios de la issue).
    assert filas["b2"][1:4] == [
        "0 € sin fotos; 15 $ con fotos",
        "0 € sin fotos; 15 $ con fotos",
        "> 15 $ (300 envíos superan los 50 gratis y los 200 de Personal)",
    ]
    assert "15 GB" in filas["a2"][4] and "7 meses" in filas["a2"][4]

    # Los volúmenes derivados salen de los supuestos.
    assert round(300 * 2 * 3.5 / 1000, 1) == 2.1
    assert round(300 * 12 * 0.7 * 2 * 0.15) == 756
    assert round(50_000 * 3 * 0.15 / 1000, 1) == 22.5
    assert "| Publicadas acumuladas al año | 13 MB | 76 MB | 756 MB |" in supuestos


def test_ca3_almacenamiento_coste_licencia_historial_y_borrado() -> None:
    """Dado el ADR, cuando se lee la sección de almacenamiento, entonces compara dónde viven las
    fotos (repo, almacenamiento de objetos, no se guardan: solo se publican reducidas) con coste y
    consecuencias para licencia, historial de git y borrado."""
    cabecera, datos = _tabla(_seccion("Almacenamiento"))
    for columna in ("Coste", "Licencia", "Historial de git", "Borrado"):
        assert columna in cabecera, columna
    donde = [fila[0] for fila in datos]
    assert "repo" in donde
    assert any(d.startswith("objetos") for d in donde)
    assert "no se guardan" in donde
    for fila in datos:
        assert all(fila), fila[0]
    # R4 del ADR 0058: solo el almacenamiento de objetos cumple.
    r4 = cabecera.index("R4 (ADR 0058)")
    veredictos = {fila[0].split(" ", 1)[0]: fila[r4] for fila in datos}
    assert veredictos["objetos"] == "cumple"
    assert veredictos["repo"] == "incumple"


def test_ca4_moderacion_minutos_horas_y_sin_llm() -> None:
    """Dado el ADR, cuando se lee la sección de moderación, entonces estima el esfuerzo humano por
    aviso y cómo escala, sin LLM en la consulta del usuario."""
    moderacion = _seccion("Moderación")
    assert "Sin LLM" in moderacion
    assert "Escala lineal" in moderacion
    cabecera, datos = _tabla(moderacion)
    assert cabecera == [
        "Id",
        "Minutos por aviso (estimación)",
        "pocos (h/mes)",
        "base (h/mes)",
        "muchos (h/mes)",
    ]
    assert [fila[0] for fila in datos] == OPCIONES
    avisos = (5, 30, 300)
    for fila in datos:
        minutos = re.match(r"(\d+)–(\d+)", fila[1])
        assert minutos, fila[0]
        bajo, alto = int(minutos.group(1)), int(minutos.group(2))
        for celda, n in zip(fila[2:], avisos, strict=True):
            esperado = f"{_h(n * bajo)}–{_h(n * alto)}"
            assert celda == esperado, (fila[0], celda, esperado)


def _h(minutos: int) -> str:
    """Horas con un decimal y coma decimal, sin ',0' (formato de la tabla del ADR)."""
    horas = round(minutos / 60, 1)
    texto = f"{horas:.1f}".replace(".", ",")
    return texto.removesuffix(",0")


def test_ca5_riesgos_abuso_spam_caida_dependencia_y_capa_gratuita() -> None:
    """Dado el ADR, cuando se lee la sección de riesgos, entonces recoge abuso y spam, caída del
    servicio gratuito, dependencia de un proveedor y qué pasa si se supera la capa gratuita."""
    riesgos = _plano(_seccion("Riesgos")).casefold()
    for tema in ("abuso", "spam", "caída", "dependencia", "capa gratuita"):
        assert tema in riesgos, tema
    assert "nunca activa un plan de pago sola" in riesgos


def test_ca6_recomendacion_y_decision_pendiente_del_fundador() -> None:
    """Dado el ADR, cuando se lee la recomendación, entonces propone una opción con su porqué y
    deja la decisión **pendiente del fundador**; el estado del ADR no pasa a aceptado hasta que él
    responda."""
    adr = _adr()
    cabecera = adr.split("## Contexto", 1)[0]
    estado = next(linea for linea in cabecera.splitlines() if linea.startswith("- Estado: "))
    decision = re.compile(
        r"https://github\.com/murcialito/paso-comun/issues/104#issuecomment-\d+"
    )
    recomendacion = _seccion("Recomendación")
    assert "**pendiente del fundador**" in recomendacion
    propuestas = re.findall(r"^1\. \*\*(\w\d)", recomendacion, flags=re.MULTILINE)
    assert propuestas and propuestas[0] in OPCIONES
    if estado == "- Estado: propuesta (pendiente del fundador)":
        assert "Decisión del fundador: pendiente" in recomendacion
    else:
        # El fundador respondió: estado aceptada con enlace a su comentario, y la opción
        # elegida es la que se propuso.
        assert estado.startswith("- Estado: aceptada"), estado
        assert decision.search(estado)
        linea = next(
            linea for linea in recomendacion.splitlines()
            if linea.startswith("Decisión del fundador: aceptada")
        )
        assert f"opción {propuestas[0]}" in linea
        assert decision.search(linea)


def _restricciones_privacidad() -> list[str]:
    texto = _unico(SUFIJO_PRIVACIDAD).read_text(encoding="utf-8")
    seccion = texto.split("## Restricciones para las historias del flujo de avisos", 1)[1]
    seccion = seccion.split("\n## ", 1)[0]
    return re.findall(r"^- (R\d+)\.", seccion, flags=re.MULTILINE)


def test_ca7_cada_opcion_cumple_o_dice_que_incumple() -> None:
    """Dado el ADR, cuando se contrasta con la política de privacidad de la feature #97, entonces
    cada opción cumple sus restricciones o dice cuál incumple."""
    restricciones = _restricciones_privacidad()
    assert restricciones == [f"R{k}" for k in range(1, 11)]
    cabecera, datos = _tabla(_seccion("Cumplimiento de privacidad"))
    assert cabecera == ["Id", *restricciones]
    assert [fila[0] for fila in datos] == OPCIONES
    for fila in datos:
        for celda in fila[1:]:
            assert celda == "cumple" or celda.startswith("incumple"), (fila[0], celda)
    # La recomendada cumple todas.
    recomendada = re.findall(r"^1\. \*\*(\w\d)", _seccion("Recomendación"), flags=re.MULTILINE)[0]
    fila = _por_id(_seccion("Cumplimiento de privacidad"))[recomendada]
    assert set(fila[1:]) == {"cumple"}


def test_ca8_cifras_con_url_primaria_y_fecha_y_no_verificado() -> None:
    """Dado el ADR, cuando se lee cada cifra de capa gratuita o de precio, entonces lleva la URL de
    la página primaria del proveedor y la fecha de consulta, y la que no se pudo verificar en una
    página primaria aparece como «no verificado» y no entra en la tabla como hecho (lecciones de
    0019 y 0021)."""
    cabecera, datos = _tabla(_seccion("Capas gratuitas consultadas"))
    fuente = cabecera.index("Fuente primaria")
    fecha = cabecera.index("Consultada")
    assert len(datos) >= 10
    for fila in datos:
        assert URL_RE.search(fila[fuente]), fila[0]
        assert FECHA_RE.fullmatch(fila[fecha]), fila[0]
    no_verificado = _seccion("No verificado")
    assert no_verificado.count("\n- ") >= 3
    plano = _plano(no_verificado)
    assert "Netlify" in plano and "Google Forms" in plano
    assert "OVH" in plano  # el «incluido con el dominio» no está en la página primaria


def test_ca9_cumplimiento_cita_el_adr_de_102_por_seccion() -> None:
    """Dado el ADR, cuando se contrasta con el ADR de privacidad aceptado de #102, entonces la
    tabla de cumplimiento cita sus restricciones por número de sección de ese ADR y no por los
    criterios de la issue #102."""
    privacidad = _unico(SUFIJO_PRIVACIDAD)
    numero = privacidad.name.split("-", 1)[0]
    seccion = _plano(_seccion("Cumplimiento de privacidad"))
    assert f"`{privacidad.name}`" in seccion
    assert f"ADR {numero}" in seccion
    assert "«Restricciones para las historias del flujo de avisos»" in seccion
    texto_privacidad = privacidad.read_text(encoding="utf-8")
    titulos = re.findall(r"^## (.+)$", texto_privacidad, flags=re.MULTILINE)
    # Cada restricción R1–R10 cita la sección del ADR 0058 que la desarrolla, por su título.
    lista = re.findall(r"^- (R\d+), (.+)$", _seccion("Cumplimiento de privacidad"), re.MULTILINE)
    assert [r for r, _ in lista] == [f"R{k}" for k in range(1, 11)]
    for restriccion, texto in lista:
        citadas = re.findall(r"«([^»]+)»", texto)
        assert citadas, restriccion
        for titulo in citadas:
            assert titulo in titulos, (restriccion, titulo)
    assert "CA7 de #102" not in seccion and "criterios de #102" not in seccion


def test_lenguaje_sin_palabras_vetadas() -> None:
    """El ADR no usa palabras vetadas de `BANNED_WORDS` (como el test de #120)."""
    assert BANNED_WORDS
    assert banned_words_in(_adr()) == ()
