# ruff: noqa: E501
"""Historia #533: bloqueos de IPs de Cloudflare durante los partidos (ADR 0109).

Historia de documentación y decisión: los tests leen el ADR, los runbooks y
CLAUDE.md, sin red.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS, banned_words_in

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
ADR = (
    RAIZ
    / "docs"
    / "adr"
    / "0109-bloqueos-de-ips-de-cloudflare-formulario-resistente-y-riesgo-documentado.md"
)
RUNBOOK_AVISOS = RAIZ / "docs" / "runbook-avisos.md"
RUNBOOK_BACKOFFICE = RAIZ / "docs" / "runbook-backoffice.md"
CLAUDE_MD = RAIZ / "docs" / "comandos.md"  # la referencia de comandos salió de CLAUDE.md (ADR 0116)

TITULO_AVISOS = "El receptor no responde durante un partido (posible bloqueo de IPs)"
TITULO_BACKOFFICE = "El backoffice no carga durante un partido (posible bloqueo de IPs)"
FRASE_LEGALIDAD = "No se opina sobre la legalidad de los bloqueos"
FRASE_541 = (
    "Tampoco se enciende hasta que esté cerrada "
    "[#541](https://github.com/murcialito/paso-comun/issues/541) "
    "(formulario resistente a un receptor inalcanzable, ADR 0109)."
)
LINEA_CLAUDE = (
    "# Bloqueos de IPs de Cloudflare en partidos (historia #533, ADR 0109): "
    "síntoma y qué hacer en el runbook; el formulario resistente es #541."
)


def _texto(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _seccion(texto: str, cabecera: str, nivel: str = "## ") -> str:
    """Texto de la sección cuyo título termina en `cabecera`, hasta la siguiente del mismo nivel."""
    lineas = texto.splitlines()
    inicio = next(
        i
        for i, linea in enumerate(lineas)
        if linea.startswith(nivel) and linea.rstrip().endswith(cabecera)
    )
    fin = next(
        (
            j
            for j in range(inicio + 1, len(lineas))
            if lineas[j].startswith(nivel) and not lineas[j].startswith(nivel + "#")
        ),
        len(lineas),
    )
    return "\n".join(lineas[inicio:fin])


def _filas_tabla(seccion: str) -> list[list[str]]:
    filas = [
        [celda.strip() for celda in linea.strip().strip("|").split("|")]
        for linea in seccion.splitlines()
        if linea.strip().startswith("|")
    ]
    return [f for f in filas if not all(re.fullmatch(r"-+", c or "-") for c in f)]


def _textos_propuestos(adr: str) -> list[str]:
    seccion = _seccion(adr, "Textos propuestos", nivel="### ")
    return re.findall(r"^- `\w+`[^:]*: «(.+)»$", seccion, flags=re.MULTILINE)


def test_ca1_adr_con_opciones_coste_privacidad_y_decision() -> None:
    """CA1. Dado el ADR nuevo, cuando se lee, entonces recoge el hecho observado (con la salvedad de que no está confirmado el bloqueo), las cuatro opciones (formulario resistente al fallo; dominio propio para el Worker, p. ej. `avisos.pasocomun.org`, comprobando si cambia o no los rangos de IP; receptor de respaldo en otro proveedor; aceptar y documentar), el coste recurrente de cada una (CLAUDE.md: todo coste recurrente requiere ADR con estimación), sus efectos sobre la privacidad (ADR 0058 y 0064, en particular guardar una foto en el dispositivo y su caducidad/borrado) y una decisión razonada, con lo que se descarta y por qué."""
    adr = _texto(ADR)
    assert "ERR_CONNECTION_TIMED_OUT" in adr
    assert "188.114.96.5" in adr and "188.114.97.5" in adr
    assert "No está confirmado" in adr or "no está confirmado" in adr
    for titulo in (
        "### Opción 1 — Formulario resistente al fallo",
        "### Opción 2 — Dominio propio para el Worker",
        "### Opción 3 — Receptor de respaldo en otro proveedor",
        "### Opción 4 — Aceptar y documentar",
    ):
        assert titulo in adr, titulo
    assert "avisos.pasocomun.org" in adr
    for n in range(1, 5):
        opcion = _seccion(
            adr,
            next(t for t in adr.splitlines() if t.startswith(f"### Opción {n} "))[4:],
            nivel="### ",
        )
        assert "Coste recurrente" in opcion, n
        assert "Privacidad" in opcion, n
    resumen = _filas_tabla(_seccion(adr, "Resumen de coste y privacidad", nivel="### "))
    cabecera = resumen[0]
    assert "Coste recurrente" in cabecera and "Privacidad" in cabecera
    assert len(resumen) == 5
    assert any("0 €" in fila[1] for fila in resumen[1:])
    assert "ADR 0058" in adr and "0064" in adr
    assert "Política del borrador" in adr
    decision = _seccion(adr, "Decisión")
    assert "opción 1 y la 4" in decision
    assert "**Descartadas**" in decision
    assert "Opción 2:" in decision and "Opción 3:" in decision


def test_ca2_comprobacion_del_dominio_propio() -> None:
    """CA2. Dado el ADR, cuando se comprueba la opción de dominio propio, entonces consta qué se verificó (resolución DNS desde la propia red, si el dominio propio cae en los mismos rangos que `workers.dev`) y qué no se pudo verificar; un canal no leído no equivale a «no hay» (lección de #26)."""
    adr = _texto(ADR)
    filas = _filas_tabla(_seccion(adr, "Comprobaciones"))
    cabecera = filas[0]
    assert "Hecha" in cabecera and "Resultado" in cabecera
    hecha = cabecera.index("Hecha")
    assert any(f[hecha] == "no" for f in filas[1:])
    assert any("workers.dev" in f[0] and f[hecha] == "sí" for f in filas[1:])
    dominio = [f for f in filas[1:] if "avisos.pasocomun.org" in f[0]]
    assert dominio and dominio[0][hecha] == "no"
    assert "mismos rangos que `workers.dev`" in dominio[0][0]
    assert "Un canal no leído no equivale a «no hay» (lección de #26)" in adr


def test_ca3_runbooks_con_sintoma_comprobacion_y_que_hacer() -> None:
    """CA3. Dados `docs/runbook-avisos.md` y `docs/runbook-backoffice.md`, cuando se leen, entonces explican el síntoma (tiempo agotado en `workers.dev` durante partidos mientras otras webs responden), cómo comprobarlo (consultar el monitor público, probar otra red o una VPN, comparar con una IP de Cloudflare distinta) y qué hacer (esperar, cambiar de red o usar VPN). El del backoffice añade que puede esperar y que el equipo no pierde decisiones por ello."""
    avisos = _seccion(_texto(RUNBOOK_AVISOS), TITULO_AVISOS)
    backoffice = _seccion(_texto(RUNBOOK_BACKOFFICE), TITULO_BACKOFFICE)
    for seccion in (avisos, backoffice):
        bajo = " ".join(seccion.split()).casefold()
        for termino in (
            "hayahora.futbol",
            "curl",
            "vpn",
            "otra red",
            "esperar",
            "workers.dev",
            "pasocomun.org",
            "síntoma",
            "cómo comprobarlo",
            "qué hacer",
        ):
            assert termino in bajo, termino
        assert "otra ip de cloudflare" in bajo or "login de access" in bajo
    assert "no se pierde ninguna decisión registrada" in " ".join(backoffice.split()).casefold()
    assert "## Registro de pruebas manuales" in _texto(RUNBOOK_AVISOS).split(TITULO_AVISOS, 1)[1]


def test_ca4_hija_541_y_politica_del_borrador() -> None:
    """CA4. Dado que la decisión sea la opción 1 (formulario resistente), cuando se cierra esta historia, entonces existe una historia hija (`estado:refinar`, sub-issue de #7 o de #108) con su diseño y criterios que exigen: ningún aviso se pierde, la persona sabe siempre qué ha pasado (mensaje claro de «ahora no se puede enviar»), y el borrador guardado en el dispositivo respeta el ADR 0064 (caducidad, borrado tras el envío, sin enviarse sin consentimiento). Si se elige otra opción con trabajo de código o de coste recurrente, igual: hija o ADR explícito. Si solo se acepta el riesgo, el ADR dice que no hay hija y por qué."""
    adr = _texto(ADR)
    assert "#541" in adr
    politica = _seccion(adr, "Política del borrador (la aplica #541)", nivel="### ")
    for termino in ("7 días", "correo", "«Enviar»", "201", "solo si la persona lo pide"):
        assert termino in politica, termino
    assert "No hay hija para el backoffice" in adr


def test_ca5_textos_propuestos_neutros_y_con_marca_de_validacion() -> None:
    """CA5. Dado el formulario, cuando el ADR decida que se avise del riesgo, entonces el texto público (que habla de la disponibilidad del servicio, no de fincas ni propietarios) se propone en el ADR y **requiere el visto bueno del fundador** antes de publicarse (marca de validación de textos como en otros ADR)."""
    adr = _texto(ADR)
    assert "### Textos propuestos" in adr
    assert "AVISOS_TEXTOS_VALIDACION" in adr
    assert "requieren el visto bueno del fundador" in adr
    textos = _textos_propuestos(adr)
    assert len(textos) == 13
    for texto in textos:
        bajo = texto.casefold()
        for vetada in ("laliga", "fútbol", "futbol", "partido", "bloqueo", "finca"):
            assert vetada not in bajo, (vetada, texto)
        assert not banned_words_in(texto), texto
    assert BANNED_WORDS


def test_ca6_sin_opinion_legal_ni_proveedor_nuevo() -> None:
    """CA6. Dado el ADR, cuando se revisa, entonces no opina sobre la legalidad de los bloqueos y no introduce proveedor ni coste sin ADR propio y estimación."""
    adr = _texto(ADR)
    assert FRASE_LEGALIDAD in adr
    resto = adr.replace(FRASE_LEGALIDAD, "").casefold()
    for vetada in ("ilegal", "legal", "ilegítim"):
        assert vetada not in resto, vetada
    consecuencias = _seccion(adr, "Consecuencias")
    assert "ningún proveedor nuevo" in consecuencias
    assert "Coste: 0 €" in consecuencias
    assert "necesita su propio ADR con estimación" in adr


def test_ca7_interruptor_atado_a_541_y_claude_md() -> None:
    """CA7 (añadido por el arquitecto). Dado el ADR y `docs/runbook-avisos.md` §8, cuando se leen, entonces dicen que `AVISOS_ABIERTOS` no se enciende hasta que esté cerrada la hija #541 (formulario resistente), igual que con #440; y `CLAUDE.md` enlaza el ADR desde el bloque del receptor de avisos y del backoffice."""
    adr = _texto(ADR)
    assert "Los avisos no se abren hasta que esté cerrada #541" in adr
    seccion8 = _seccion(_texto(RUNBOOK_AVISOS), "Prueba del formulario del visor")
    assert "#440" in seccion8
    assert FRASE_541 in seccion8
    claude = _texto(CLAUDE_MD)
    assert claude.count(LINEA_CLAUDE) == 2
    lineas = claude.splitlines()
    posiciones = [i for i, linea in enumerate(lineas) if linea == LINEA_CLAUDE]
    bloque_avisos = next(
        i
        for i, linea in enumerate(lineas)
        if linea.startswith("# Receptor de avisos con foto (historia #368")
    )
    bloque_backoffice = next(
        i
        for i, linea in enumerate(lineas)
        if linea.startswith("# Backoffice de revisión, esqueleto (historia #417")
    )
    assert any(0 < p - bloque_avisos < 6 for p in posiciones)
    assert any(0 < p - bloque_backoffice < 6 for p in posiciones)


def test_ca8_tabla_de_comprobaciones_con_fecha_origen_y_lectura_parcial() -> None:
    """CA8 (añadido por el arquitecto). Dado el ADR, cuando se lee, entonces su tabla de comprobaciones tiene una fila por comprobación con «hecha» o «no hecha», fecha, desde dónde (entorno del agente en GitHub Actions, no una red de España) y resultado literal, y separa lo leído entero de lo leído en parte (el `data.json` del monitor se leyó solo en parte)."""
    adr = _texto(ADR)
    filas = _filas_tabla(_seccion(adr, "Comprobaciones"))
    cabecera = filas[0]
    for columna in ("Comprobación", "Hecha", "Fecha", "Desde dónde", "Resultado"):
        assert columna in cabecera, columna
    hecha, fecha, desde = (cabecera.index(c) for c in ("Hecha", "Fecha", "Desde dónde"))
    for fila in filas[1:]:
        assert len(fila) == len(cabecera), fila
        assert fila[hecha] in {"sí", "no", "en parte"}, fila
        if fila[hecha] != "no":
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", fila[fecha]), fila
            assert fila[desde] == "entorno del agente en GitHub Actions", fila
    data_json = [f for f in filas[1:] if "data.json" in f[0]]
    assert data_json and data_json[0][hecha] == "en parte"
    assert {f[hecha] for f in filas[1:]} == {"sí", "no", "en parte"}
    assert "no una red de España" in adr
