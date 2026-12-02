"""Clasifica por qué terminó mal una ejecución del agente en un workflow.

Lee la transcripción que deja `anthropics/claude-code-action` (`claude-execution-output.json`, una
lista de mensajes) y escribe en stdout una de estas palabras:

- `cuota`: se acabó la cuota de uso de Claude, porque el CLI dice que se alcanzó el límite. No es
  culpa del agente ni de la historia: hasta que vuelva la cuota, cualquier intento fallará igual.
- `transitorio`: el servicio de Claude respondió con un error de servidor, sobrecarga o límite de
  ritmo. Reintentar más tarde puede bastar.
- `agente`: cualquier otra cosa, incluida una transcripción ausente o ilegible. Es el caso de
  siempre, que el workflow cuenta como fallo del agente.

Solo mira dos sitios:
- el mensaje final `result`, y solo si la ejecución terminó en error, porque entonces lo escribe el
  CLI; si terminó bien, es el resumen del propio agente y no se mira;
- el último mensaje del asistente, y en él solo el aviso del CLI tal cual (corto y empezando por
  la frase del límite) o un «API Error:» al principio.

Así, una historia que trata de los límites de un servicio externo (Catastro, el IGN) no se confunde
con un problema de cuota.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

# Texto del CLI cuando se agota la cuota de la suscripción. Hay variantes según la versión: «Claude
# AI usage limit reached|<epoch>», «5-hour limit reached ∙ resets 6pm», «weekly limit reached», etc.
CUOTA = re.compile(
    r"usage limit reached"
    r"|(?:5-hour|weekly|session|opus|daily)\s+limit reached"
    r"|limit reached\s*[∙·|]"
    r"|limit will reset"
    r"|out of extra usage"
    r"|credit balance is too low"
    r"|spending limit",
    re.IGNORECASE,
)
# En el último mensaje del asistente solo cuenta si el mensaje ES el aviso del CLI: corto y
# empezando por él. Así no lo dispara un agente que mencione esas palabras al hablar de un servicio
# externo (desactivaría Desarrollar sin motivo).
CUOTA_ASISTENTE = re.compile(
    r"\s*(?:Claude AI usage limit reached"
    r"|(?:5-hour|weekly|session|opus|daily|usage)\s+limit reached"
    r"|You've hit your (?:usage |session |weekly )?limit)",
    re.IGNORECASE,
)
MAX_AVISO_CLI = 300
# Errores de la API tal como los escribe el CLI («API Error: 529 …», «overloaded_error», etc.).
TRANSITORIO = re.compile(
    r"^\s*API Error:\s*(?:429|5\d\d)\b"
    r"|overloaded_error"
    r"|rate_limit_error"
    r"|api_error",
    re.IGNORECASE,
)


def _texto(contenido: Any) -> str:
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        partes = []
        for bloque in contenido:
            if isinstance(bloque, str):
                partes.append(bloque)
            elif isinstance(bloque, dict) and isinstance(bloque.get("text"), str):
                partes.append(bloque["text"])
        return "\n".join(partes)
    return ""


def clasificar(mensajes: Any) -> str:
    if not isinstance(mensajes, list):
        return "agente"
    resultado = next(
        (m for m in reversed(mensajes) if isinstance(m, dict) and m.get("type") == "result"), None
    )
    asistente = next(
        (m for m in reversed(mensajes) if isinstance(m, dict) and m.get("type") == "assistant"),
        None,
    )
    texto_resultado = ""
    if resultado is not None:
        texto_resultado = " ".join(
            _texto(resultado.get(clave)) for clave in ("result", "error", "errors")
        )
    texto_asistente = ""
    if asistente is not None:
        mensaje = asistente.get("message")
        if isinstance(mensaje, dict):
            texto_asistente = _texto(mensaje.get("content"))

    # El `result` solo es texto del CLI si la ejecución terminó en error; si terminó bien, es el
    # resumen del agente y puede citar límites de servicios externos.
    fallida = (
        resultado is None
        or bool(resultado.get("is_error"))
        or (resultado.get("subtype") not in (None, "success"))
    )
    texto_cli = texto_resultado if fallida else ""
    aviso_cli = texto_asistente.strip()
    if CUOTA.search(texto_cli) or (
        len(aviso_cli) <= MAX_AVISO_CLI and CUOTA_ASISTENTE.match(aviso_cli)
    ):
        return "cuota"
    # Un error de API solo cuenta si el CLI dio la ejecución por fallida: si terminó bien, el agente
    # pudo reintentar y seguir, y no hay nada que atender.
    if fallida and (TRANSITORIO.search(texto_cli) or TRANSITORIO.match(texto_asistente)):
        return "transitorio"
    return "agente"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("uso: causa_fallo_agente.py <claude-execution-output.json>", file=sys.stderr)
        return 2
    try:
        mensajes = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mensajes = None
    print(clasificar(mensajes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
