from collections.abc import Sequence
from typing import Protocol


class ReportSink(Protocol):
    """Capacidad: escribir un informe por (destinatario, municipio), con sus anexos, y el
    índice de un destinatario (historia #571).

    Atómico por informe: tras un fallo quedan el informe y los anexos anteriores de esa clave
    o ninguno, nunca una mezcla. Solo escribe bajo su directorio de salida. Devuelve la ruta
    del cuerpo o del índice. Un fallo lanza `ReportSinkError`."""

    def write_report(
        self,
        recipient_id: str,
        municipality_code: str,
        html: str,
        annexes: Sequence[tuple[str, str]],  # (file_name, html)
    ) -> str: ...

    def write_index(self, recipient_id: str, html: str) -> str: ...
