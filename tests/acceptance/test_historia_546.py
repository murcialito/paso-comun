# ruff: noqa: E501
"""Historia #546: licencia de los recintos SIGPAC (solo documentación).

Las docstrings copian el criterio literal y pasan de 100 columnas.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
CONSULTA = ROOT / "docs" / "consulta-fega-sigpac.md"
HEADER = "## SIGPAC de la Comunidad de Madrid: recintos, atributos, licencia y uso (historia #216)"
CONCLUSION = re.compile(
    r"^Conclusión de licencia \(#546\): (confirmado|descartado|sin resolver)\s*$", re.M
)


def _section() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index(HEADER)
    end = text.find("\n## ", start + len(HEADER))
    return text[start:] if end == -1 else text[start:end]


def _subsection() -> str:
    sec = _section()
    return sec[sec.index("### Licencia: investigación de #546") :]


def test_ca1_canales_consultados() -> None:
    """Dado que el Acuerdo de Distribución del FEGA es el documento al que remite el `<rights>` del feed, cuando se busca en BOE, sede del FEGA, mapa.gob.es, IDE de la Comunidad de Madrid y datos.gob.es, entonces REGISTRY.md anota, por cada canal, la URL consultada, la fecha de consulta y si se pudo leer."""
    sub = _subsection()
    assert "2026-12-02" in sub
    for canal in ("BOE", "FEGA", "mapa.gob.es", "IDE de la Comunidad de Madrid", "datos.gob.es"):
        assert canal in sub
    assert "https://" in sub and "No" in sub and "Sí" in sub


def test_ca2_cita_literal_del_acuerdo() -> None:
    """Dado el Acuerdo leído en su fuente primaria, cuando se documenta, entonces REGISTRY.md cita literalmente lo que diga sobre reutilización, redistribución y obra derivada, con URL y fecha de consulta. Si no se localiza el texto, se dice y se explica qué se intentó."""
    sub = _subsection()
    assert (
        "La redistribución o comercialización de información geoespacial se autoriza, exclusivamente"
        in sub
    )
    assert "https://data.source.coop/fiboa/es-md/LICENSE.pdf" in sub
    assert "no** localizado en fuente primaria" in sub


def test_ca3_reglamento_2023_138() -> None:
    """Dado el Reglamento de Ejecución (UE) 2023/138, cuando se lee, entonces REGISTRY.md dice, con cita literal, si obliga a la capa de recintos con CC BY 4.0 o equivalente y si ese deber alcanza a la Comunidad de Madrid o solo al FEGA/Estado."""
    sub = _subsection()
    assert (
        "licencia Creative Commons BY 4.0 o de cualquier licencia abierta equivalente o menos restrictiva"
        in sub
    )
    assert "no nombra" in sub


def test_ca4_otras_republicaciones() -> None:
    """Dadas otras administraciones o proyectos que republican SIGPAC, cuando se buscan, entonces REGISTRY.md lista los que se encontraron con la licencia que citan y URL, o dice que no hay ninguno útil."""
    sub = _subsection()
    assert "CA4" in sub and "fiboa" in sub and "inspire-geoportal.ec.europa.eu" in sub


def test_ca5_conclusion_unica_y_valida() -> None:
    """Dadas las pruebas de CA1–CA4, cuando se concluye, entonces la sección SIGPAC recoge una de tres conclusiones: confirmado, descartado o sin resolver; no puede ser confirmado si el único respaldo es una inferencia sin enlace explícito."""
    encontradas = CONCLUSION.findall(_section())
    assert len(encontradas) == 1
    # El enlace entre el <rights> de Madrid y el Acuerdo es una inferencia por título.
    assert encontradas[0] == "sin resolver"


def test_ca6_borrador_de_consulta_si_sin_resolver() -> None:
    """Dado `sin resolver`, cuando se termina, entonces hay en `docs/` un borrador de consulta al FEGA, con las preguntas concretas, para que lo envíe el fundador."""
    if CONCLUSION.findall(_section())[0] != "sin resolver":
        pytest.skip("solo aplica a sin resolver")
    texto = CONSULTA.read_text(encoding="utf-8")
    assert "sin enviar" in texto
    assert "obra derivada" in texto and "atribución" in texto and "licencia" in texto


def test_ca7_no_se_enciende_nada() -> None:
    """Dado cualquier resultado, entonces el agente no escribe la marca de redistribución publicable ni toca SIGPAC_REDISTRIBUTION_CONFIRMATION."""
    assert "redistribucion: publicable" not in _section()
    for fichero in (ROOT / "src").rglob("*.py"):
        if "SIGPAC_REDISTRIBUTION_CONFIRMATION" in fichero.read_text(encoding="utf-8"):
            assert re.search(
                r"SIGPAC_REDISTRIBUTION_CONFIRMATION\s*(:[^=]+)?=\s*None",
                fichero.read_text(encoding="utf-8"),
            )


def test_ca8_seccion_sigpac_coherente() -> None:
    """Un test de aceptación comprueba que la sección SIGPAC contiene una línea `Conclusión de licencia (#546): confirmado|descartado|sin resolver`, que no contiene `redistribucion: publicable` y que, si es `sin resolver`, existe el borrador de consulta."""
    sec = _section()
    assert CONCLUSION.search(sec)
    assert "redistribucion: publicable" not in sec
    assert CONSULTA.exists()
