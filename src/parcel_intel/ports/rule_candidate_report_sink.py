"""Port del informe interno de reglas candidatas — historia #1048, ADR de #1041 §6."""

from typing import Protocol


class RuleCandidateReportSink(Protocol):
    """Capacidad: escribir el informe ya validado, de una vez (temporal y `replace`), sin dejar
    medio fichero. Lanza `RuleCandidateReportWriteError` (texto fijo) si no puede."""

    def write(self, text: str) -> None: ...
