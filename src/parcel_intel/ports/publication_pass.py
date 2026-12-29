"""Ports de `pasada-publicacion` (historia #1096): el estado de git, los pasos de la pasada (que
el composition root monta sobre los casos de uso existentes) y el lanzamiento de la republicación
en el repo privado. Ningún resultado lleva ids de candidato ni rutas internas."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

EvidenceOutcome = Literal["escrito", "sin_candidatos", "fallo"]
UploadStatus = Literal["subido", "sin_cambios", "fallo"]


class GitWorkspace(Protocol):
    """Errores: `GitWorkspaceError`."""

    def fetch(self) -> None:
        """Actualiza `origin/main`."""
        ...

    def current_branch(self) -> str: ...

    def head_commit(self) -> str: ...

    def remote_main_commit(self) -> str:
        """El commit de `origin/main` tras el último `fetch`."""
        ...

    def pending_changes(self, paths: Sequence[str]) -> tuple[str, ...]:
        """Ficheros bajo `paths` que difieren de `HEAD`, incluidos los sin seguimiento."""
        ...


class RepublicationLauncher(Protocol):
    command: str
    """El comando, para lanzarlo a mano si falla."""

    def launch(self) -> bool: ...


@dataclass(frozen=True)
class UploadOutcome:
    label: str  # INE o `histórico`
    status: UploadStatus
    reason: str = ""  # texto fijo


class PublicationSteps(Protocol):
    """Los pasos de la pasada. Las subidas dejan salir `PrivateDataUnavailable`."""

    def publish_discrepancies(self, codes: Sequence[str]) -> tuple[str, ...]:
        """Los municipios que fallan; vacío si todo se ha publicado."""
        ...

    def publish_candidates(self, code: str) -> bool:
        """`False` si falla; un municipio sin candidatos aprobados no es un fallo."""
        ...

    def build_evidence_packages(self, codes: Sequence[str]) -> dict[str, EvidenceOutcome]: ...

    def check_assembly(self, candidate_codes: Sequence[str]) -> tuple[str, ...]:
        """Problemas como `generacion 28043` o `candidatos 28043`; vacío si el armado vale."""
        ...

    def has_indicios(self, code: str) -> bool:
        """`False` solo sin fichero de indicios publicado ni `curated/indicios/<ine>/`: no hay
        entrada de publicación que ensayar ni subir (historia #1106)."""
        ...

    def rehearse(self, code: str, commit: str) -> str | None:
        """Motivo fijo si `republicar-decisiones` no dejaría `sin cambios`; `None` si sí."""
        ...

    def has_crossings(self, code: str) -> bool: ...

    def upload_packages(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]: ...

    def upload_crossings(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]: ...

    def upload_inputs(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]: ...

    def upload_historic(self, commit: str) -> UploadOutcome: ...
