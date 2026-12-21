from typing import Protocol


class RevisableIndicioSink(Protocol):
    """Capacidad: guardar la colección revisable interna de un municipio (#870, ADR 0153): lo
    que se publicaría sin aplicar decisiones. INTERNA: nunca bajo `site/`."""

    def write(self, municipality_code: str, text: str) -> None:
        """Escribe el texto tal cual, de forma atómica. Un fallo de disco lanza
        `RevisableIndicioWriteError` (texto fijo)."""
        ...

    def remove(self, municipality_code: str) -> None:
        """Borra la colección del municipio si existía. Mismo error."""
        ...
