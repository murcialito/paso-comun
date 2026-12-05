"""Puerto del espacio local de moderación `data/avisos/` (historia #428, ADR 0099).

Fuera de git. Aquí viven las fotos y el `aviso.json` (con el punto marcado) mientras la
moderadora trabaja, y después solo la propuesta de registro y, si hay contacto, `comunicar.txt`.
Las fotos se identifican por su nombre en el bucket (`foto-1.jpg`, `foto-2.jpg`).
"""

from pathlib import Path
from typing import Protocol


class WorkspaceMissing(Exception):
    """El aviso no se ha revisado (no hay copia local) o falta un fichero de ella."""


class ModerationWorkspace(Protocol):
    def save_received(
        self, code: str, notice_json: bytes, photos: dict[str, bytes], previews: dict[str, bytes]
    ) -> Path:
        """Guarda `aviso.json`, las fotos y la cuadrícula PNG de cada una (se pueden repetir)."""
        ...

    def ensure_editable(self, code: str, checklist: str, photo_names: tuple[str, ...]) -> None:
        """Crea la lista de comprobación y un fichero de zonas vacío por foto si no existen;
        nunca sobrescribe lo que la moderadora ya haya editado."""
        ...

    def read_received(self, code: str) -> tuple[bytes, dict[str, bytes]]:
        """`aviso.json` y las fotos recibidas. `WorkspaceMissing` si no se revisó."""
        ...

    def read_checklist(self, code: str) -> str: ...

    def read_zones(self, code: str, photo: str) -> str: ...

    def save_redacted(self, code: str, outputs: dict[str, bytes], manifest: bytes) -> None:
        """Escribe las copias tapadas y `tapado.json`; todo o nada."""
        ...

    def read_redacted(self, code: str) -> tuple[dict[str, bytes], bytes]:
        """Las copias tapadas por nombre de foto y el manifiesto."""
        ...

    def write_proposal(self, municipality: str, record_id: str, data: bytes) -> Path:
        """`propuestas/<ine>/<id>.json`; sin código de aviso."""
        ...

    def write_message(self, code: str, text: str) -> Path:
        """`comunicar.txt` con permisos 0600."""
        ...

    def clear(self, code: str) -> None:
        """Borra todo el espacio del aviso salvo `comunicar.txt`."""
        ...
