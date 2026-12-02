"""Clasificación del final de una ejecución del agente (`.github/scripts/causa_fallo_agente.py`).

Mejora del flujo del 2026-12-02: sin cuota de Claude, Desarrollar contaba cada intento como fallo
del agente, subía la talla de las historias S y, al tercero, las pasaba al fundador. El script
distingue «sin cuota» y «error transitorio» de un fallo real, mirando solo el mensaje final del CLI
y el último mensaje del asistente. Se ejecuta como proceso, igual que en el workflow.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "causa_fallo_agente.py"


def causa(tmp_path: Path, mensajes: Any) -> str:
    ruta = tmp_path / "claude-execution-output.json"
    ruta.write_text(json.dumps(mensajes) if not isinstance(mensajes, str) else mensajes)
    resultado = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(ruta)],
        capture_output=True,
        text=True,
        check=True,
    )
    return resultado.stdout.strip()


def asistente(texto: str) -> dict[str, Any]:
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": texto}]}}


def final(texto: str, *, error: bool = True) -> dict[str, Any]:
    subtipo = "error_during_execution" if error else "success"
    return {"type": "result", "subtype": subtipo, "is_error": error, "result": texto}


def test_limite_de_uso_en_el_mensaje_final_es_cuota(tmp_path: Path) -> None:
    assert causa(tmp_path, [final("Claude AI usage limit reached|1796256000")]) == "cuota"


def test_limite_de_cinco_horas_en_el_ultimo_mensaje_es_cuota(tmp_path: Path) -> None:
    mensajes = [
        asistente("Empiezo por leer la historia."),
        asistente("5-hour limit reached ∙ resets 9pm"),
        final("", error=False),
    ]
    assert causa(tmp_path, mensajes) == "cuota"


def test_limite_semanal_es_cuota(tmp_path: Path) -> None:
    assert causa(tmp_path, [final("Weekly limit reached · resets Mon 9am")]) == "cuota"


def test_error_529_en_una_ejecucion_fallida_es_transitorio(tmp_path: Path) -> None:
    mensajes = [
        asistente('API Error: 529 {"type":"error","error":{"type":"overloaded_error"}}'),
        final(""),
    ]
    assert causa(tmp_path, mensajes) == "transitorio"


def test_error_de_api_en_una_ejecucion_que_termino_bien_no_cuenta(tmp_path: Path) -> None:
    # El agente reintentó y acabó: no hay nada que atender.
    mensajes = [
        asistente("API Error: 529 overloaded_error"),
        asistente("PR abierta."),
        final("Hecho.", error=False),
    ]
    assert causa(tmp_path, mensajes) == "agente"


def test_el_agente_hablando_de_limites_de_un_servicio_externo_no_es_cuota(tmp_path: Path) -> None:
    mensajes = [
        asistente(
            "Catastro devuelve rate limit exceeded y corta la conexión; reintento con pausa."
        ),
        final("El agente no pudo terminar: los tests de integración fallan."),
    ]
    assert causa(tmp_path, mensajes) == "agente"


def test_el_agente_que_menciona_la_frase_del_limite_no_desactiva_nada(tmp_path: Path) -> None:
    # Revisión de #543: la frase en mitad de un mensaje del agente no es el aviso del CLI.
    mensajes = [
        asistente(
            "El servicio del IGN respondió «usage limit reached» a mitad de la descarga; "
            "dejo la historia sin terminar y lo anoto en la PR."
        ),
        final("", error=False),
    ]
    assert causa(tmp_path, mensajes) == "agente"


def test_el_resumen_de_una_ejecucion_que_termino_bien_no_cuenta(tmp_path: Path) -> None:
    # Revisión de #543: si la ejecución termina bien, `result` es el resumen del agente.
    mensajes = [
        asistente("Dejo la historia en borrador."),
        final(
            "El WMS respondió «spending limit» y «usage limit reached»; queda a medias.",
            error=False,
        ),
    ]
    assert causa(tmp_path, mensajes) == "agente"


def test_errores_como_lista_de_cadenas(tmp_path: Path) -> None:
    mensajes = [
        {
            "type": "result",
            "subtype": "error",
            "is_error": True,
            "errors": ["Weekly limit reached · resets Mon"],
        }
    ]
    assert causa(tmp_path, mensajes) == "cuota"


def test_fallo_normal_del_agente(tmp_path: Path) -> None:
    assert (
        causa(tmp_path, [asistente("No consigo que pase CA3."), final("Reached max turns")])
        == "agente"
    )


def test_transcripcion_ausente_o_ilegible_es_fallo_del_agente(tmp_path: Path) -> None:
    assert causa(tmp_path, "no es json") == "agente"
    assert causa(tmp_path, {"no": "es una lista"}) == "agente"
    resultado = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(tmp_path / "no-existe.json")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert resultado.stdout.strip() == "agente"
