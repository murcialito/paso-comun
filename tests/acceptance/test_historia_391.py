"""Historia #391: ADR del backoffice de revisión (alojamiento, login, decisiones y datos).

Historia de documentación: los tests leen el ADR nuevo de `docs/adr/` (buscado por sufijo, no por
número, lección de #43), la sección «Backoffice de revisión» de `docs/proceso.md` y la viñeta de
`CLAUDE.md`. Sin red.
"""

import re
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
ADR_DIR = REPO / "docs" / "adr"
SUFIJO = "-backoffice-de-revision-worker-con-access-decisiones-en-r2-e-importacion-a-curated.md"
PROCESO = REPO / "docs" / "proceso.md"
CLAUDE_MD = REPO / "CLAUDE.md"
FECHA_LECTURA = "2026-11-29"


def _ruta_adr() -> Path:
    adrs = sorted(ADR_DIR.glob(f"*{SUFIJO}"))
    assert len(adrs) == 1, f"debe existir exactamente un ADR con el sufijo {SUFIJO}"
    return adrs[0]


def _adr() -> str:
    return _ruta_adr().read_text(encoding="utf-8")


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _seccion(titulo: str, texto: str, nivel: str = "###") -> str:
    """Texto de una sección `<nivel> titulo` (título incluido), hasta la siguiente del mismo nivel
    o superior."""
    lineas = texto.splitlines()
    inicio = next(i for i, linea in enumerate(lineas) if linea.startswith(f"{nivel} {titulo}"))
    resto = lineas[inicio + 1 :]
    cortes = ("## ",) if nivel == "##" else ("## ", "### ")
    fin = next(
        (i for i, linea in enumerate(resto) if linea.startswith(cortes)),
        len(resto),
    )
    return "\n".join([lineas[inicio], *resto[:fin]])


def _tabla(seccion: str) -> tuple[list[str], list[list[str]]]:
    filas = []
    for linea in seccion.splitlines():
        if linea.startswith("| ") and "---" not in linea:
            filas.append([c.strip() for c in linea.strip().strip("|").split("|")])
    assert filas, "la sección no tiene tabla"
    cabecera, datos = filas[0], filas[1:]
    for fila in datos:
        assert len(fila) == len(cabecera), fila
    return cabecera, datos


def _seccion_proceso() -> str:
    return _seccion("Backoffice de revisión", PROCESO.read_text(encoding="utf-8"), nivel="##")


def _vineta_claude() -> str:
    lineas = [
        linea
        for linea in CLAUDE_MD.read_text(encoding="utf-8").splitlines()
        if linea.startswith("- Backoffice de revisión")
    ]
    assert len(lineas) == 1, "CLAUDE.md debe tener una única viñeta del backoffice de revisión"
    return lineas[0]


def test_ca1_tres_opciones_con_coste_limites_riesgo_y_recomendacion() -> None:
    """CA1. El ADR compara al menos tres opciones de alojamiento y login con coste mensual
    estimado, límites del plan gratuito y riesgo de pausa o cierre, y recomienda una."""
    opciones = _seccion("Opciones de alojamiento y login", _adr(), nivel="##")
    cabecera, datos = _tabla(opciones)
    for columna in (
        "Coste mensual estimado",
        "Límites del plan gratuito",
        "Riesgo de pausa o cierre",
    ):
        assert columna in cabecera, columna
    filas = {fila[0]: fila for fila in datos}
    for opcion in ("A", "B", "C", "D"):
        assert opcion in filas, opcion
        for celda in filas[opcion]:
            assert celda, (opcion, filas[opcion])
    coste = cabecera.index("Coste mensual estimado")
    assert "0 €" in filas["A"][coste]
    assert "0 €" in filas["B"][coste] and "$25/month" in filas["B"][coste]
    assert "0 €" in filas["C"][coste]
    assert "5,49 €/mes" in filas["D"][coste]
    # Cifras con su URL primaria y la fecha de lectura.
    assert FECHA_LECTURA in opciones
    for url in (
        "https://www.cloudflare.com/plans/sase-zero-trust.md",
        "https://developers.cloudflare.com/workers/platform/limits/",
        "https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/",
        "https://developers.cloudflare.com/pages/platform/limits/",
        "https://supabase.com/pricing",
        "https://docs.github.com/en/enterprise-cloud@latest/pages/",
    ):
        assert url in opciones, url
    assert "Free projects are paused after 1 week of inactivity" in opciones
    assert "**Recomendación: A.**" in opciones


def test_ca2_decisiones_en_r2_notas_privadas_y_trazabilidad() -> None:
    """CA2. Decide dónde se guardan las decisiones de revisión (Worker con almacenamiento, o
    commits en `curated/`) y dice qué pasa con las notas, dado que `curated/` es público; mantiene
    la huella `candidate_sha256` y la trazabilidad quién/cuándo/sobre qué huella."""
    adr = _adr()
    donde = _plano(_seccion("4. Dónde se guardan las decisiones", adr))
    assert "bucket R2 privado `paso-comun-revision`, con jurisdicción `eu`" in donde
    assert "nunca se sobrescribe" in donde
    assert '"candidate_sha256"' in donde
    assert "409 huella_caducada" in donde
    llegada = _plano(_seccion("5. Cómo llegan las decisiones", adr))
    assert "`importar-decisiones`" in llegada
    assert "**no salen a `curated/`**, que es público" in llegada
    assert "Motivo en el registro privado del backoffice (decisión <decision_id>)." in llegada
    assert "`reviewed_by` es el alias" in llegada
    assert "`reviewed_at` es `decidido_en`" in llegada
    assert "`candidate_sha256` es la huella" in llegada
    assert "Ningún agente ejecuta la importación" in llegada


def test_ca3_backoffice_no_lee_el_repo_privado_y_lo_despliega_el_fundador() -> None:
    """CA3. Decide de dónde lee el backoffice y quién lo construye respecto al repo privado de
    datos, manteniendo que ningún agente ni workflow del repo público accede a él."""
    seccion = _plano(_seccion("6. De dónde lee el backoffice", _adr()))
    assert "**No lee el repo privado** `paso-comun-datos`" in seccion
    assert "**Lo construye y lo despliega el fundador en su portátil**" in seccion
    assert "Ningún workflow lo despliega" in seccion
    assert (
        "Ningún agente ni workflow del repo público accede al repo privado (ADR 0055 §5)" in seccion
    )


def test_ca4_datos_personales_minimos_donde_cuanto_y_alta_baja() -> None:
    """CA4. Fija los datos personales mínimos de quien revisa (identificador y email del
    proveedor), dónde viven, cuánto tiempo y cómo se dan de alta y de baja personas una a una."""
    seccion = _seccion("3. Datos personales de quien revisa", _adr())
    plano = _plano(seccion)
    assert "el correo con el que entra" in plano and "un **alias**" in plano
    for apartado in ("**Qué se guarda**", "**Dónde**", "**Cuánto tiempo**"):
        assert apartado in plano, apartado
    assert "**Alta, una a una**" in plano
    assert "**Baja**" in plano
    assert "revocar sus sesiones en Zero Trust" in plano
    assert "hasta 24 h" in plano
    assert "No hay registro abierto ni formulario de alta." in plano


def test_ca5_politica_de_datos_aplicada_y_sin_visor_publico() -> None:
    """CA5. Aplica la política de datos de #319: qué entra (transformado), qué solo por WMS
    oficial, qué solo para socios de la asociación y nunca titularidad; el backoffice no sirve
    datos al visor público."""
    seccion = _seccion("7. Política de datos aplicada", _adr())
    _, datos = _tabla(seccion)
    filas = [_plano(" ".join(fila)) for fila in datos]
    assert any("obra transformada" in f for f in filas)
    assert any("Solo el WMS oficial" in f for f in filas)
    assert any("Solo socios de la asociación" in f for f in filas)
    assert any("(HC, RP, FP)" in f and "**Nunca**" in f for f in filas)
    assert "El backoffice **no sirve datos al visor público**" in _plano(seccion)


def test_ca6_fases_e_historias_hijas_con_acciones_del_fundador() -> None:
    """CA6. Define las fases (la primera, ficha y cola de Colmenar con datos transformados y WMS,
    no necesita la asociación) y propone el reparto en historias hijas, con las acciones externas
    que debe hacer el fundador (cuentas, dominio)."""
    adr = _adr()
    cabecera, datos = _tabla(_seccion("9. Fases", adr))
    assert "Acciones externas del fundador" in cabecera
    fases = {fila[0]: fila for fila in datos}
    assert set(fases) == {"1", "2", "3"}
    asociacion = cabecera.index("¿Necesita la asociación?")
    acciones = cabecera.index("Acciones externas del fundador")
    assert fases["1"][asociacion] == "No"
    assert "Colmenar de Oreja (28043)" in fases["1"][1]
    assert "WMS oficiales" in fases["1"][1]
    assert "Zero Trust Free" in fases["1"][acciones]
    assert "Sin dominio nuevo" in fases["1"][acciones]
    assert fases["2"][asociacion].startswith("**Sí**")
    reparto = _seccion("10. Reparto en historias", adr)
    for hija in ("#417", "#393", "#394", "#396", "#418"):
        assert f"**{hija}**" in reparto or f"- **{hija}**" in reparto, hija


def test_ca7_consulta_a_la_dgc_como_recomendacion() -> None:
    """CA7. Marca como recomendación, no como hecho, la consulta escrita a la DGC antes de dar el
    original a terceros."""
    parrafo = next(linea for linea in _adr().splitlines() if "DGC una consulta escrita" in linea)
    assert parrafo.startswith("**Recomendación, no hecho**")
    assert "ni la DGC lo ha confirmado" in parrafo


def test_ca8_sin_palabras_vetadas_en_el_adr_ni_en_el_texto_anadido() -> None:
    """CA8 (añadido por el arquitecto). Dado el ADR nuevo en `docs/adr/`, cuando se pasa
    `banned_words_in` de `domain/public_card.py` sobre su texto completo y sobre el nombre del
    fichero, entonces no encuentra ninguna palabra vetada. La búsqueda es por subcadena (lección
    de #104): el ADR habla de «datos de quién posee las fincas (HC, RP, FP)», nunca con una
    palabra de `BANNED_WORDS`. Lo mismo vale para el texto que se añade a `docs/proceso.md` y a
    `CLAUDE.md`."""
    ruta = _ruta_adr()
    assert banned_words_in(ruta.name) == ()
    assert banned_words_in(_adr()) == ()
    assert "datos de quién posee las fincas" in _adr()
    assert banned_words_in(_seccion_proceso()) == ()
    assert banned_words_in(_vineta_claude()) == ()


REGLAS = (
    re.compile(r"ninguna credencial de cloudflare en (los secretos de )?github"),
    # Historia #653 (ADR 0122): «del repo público» y la frase nueva del despliegue; el ADR 0078
    # conserva «solo el fundador despliega», que sigue valiendo para su propio §8.
    re.compile(r"ningún workflow (del repo público )?despliega el backoffice"),
    re.compile(r"solo el fundador despliega|lo despliega el workflow `?desplegar-backoffice`?"),
    re.compile(r"ningún agente (figura )?en la política de access"),
)


def test_ca9_reglas_de_acceso_en_proceso_y_claude_md() -> None:
    """CA9 (añadido por el arquitecto). Dados `docs/proceso.md` y `CLAUDE.md`, cuando se leen,
    entonces recogen las reglas de acceso del §8 del ADR: ninguna credencial de Cloudflare en los
    secretos de GitHub, ningún workflow despliega el backoffice, solo el fundador despliega desde
    su equipo y ningún agente figura en la política de Access. El test de aceptación
    `tests/acceptance/test_historia_391.py` comprueba CA1–CA9 sobre el texto:
      - busca el ADR por sufijo de nombre, no por número;
      - exige las opciones A, B, C y D con su coste;
      - exige las URL primarias y la fecha de lectura;
      - exige la palabra «recomendación» junto a la consulta a la DGC."""
    adr_ref = _ruta_adr().name
    seccion = _seccion_proceso()
    vineta = _vineta_claude()
    assert adr_ref in seccion
    assert _ruta_adr().name[:4] in vineta  # «ADR 0078» sin fijar el número en el test
    for texto in (seccion, vineta):
        plano = _plano(texto).casefold()
        for regla in REGLAS:
            assert regla.search(plano), (regla.pattern, texto[:80])
        assert "desde su equipo" in plano
    # Las reglas son las del §8 del ADR.
    seccion8 = _plano(_seccion("8. Reglas de acceso", _adr())).casefold()
    for regla in REGLAS:
        assert regla.search(seccion8), regla.pattern
