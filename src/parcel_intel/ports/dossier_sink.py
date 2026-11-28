from typing import Protocol


class DossierSink(Protocol):
    """Capacidad: escribir el HTML de un dossier de un tramo (historia #192).

    Devuelve la ruta escrita. Escribe de forma atómica y solo bajo su directorio de
    salida. Un fallo de escritura lanza `DossierSinkError`."""

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str: ...
