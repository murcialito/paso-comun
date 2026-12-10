from typing import Protocol


class PlanningLayerDigest(Protocol):
    """Capacidad: sha256 de la capa derivada de planeamiento de hoy de un municipio (#398),
    para comprobar que el informe de planeamiento por trozo se calculó con ella (ADR 0096 §1,
    historia #416)."""

    def sha256(self, municipality_code: str) -> str | None:
        """Hexadecimal en minúscula de los bytes del fichero; `None` si no hay fichero."""
        ...
