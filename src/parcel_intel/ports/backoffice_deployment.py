"""Port del directorio de despliegue del backoffice (historia #436, ADR 0078 §6)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

from parcel_intel.domain.backoffice_release import FileDigest


@dataclass(frozen=True)
class MunicipalPackageFiles:
    """Lo leído del directorio de paquetes de un municipio. `index` es `None` si falta o no es
    un JSON legible; en `documents` va cada otro fichero (`None` si no es un JSON legible);
    `sizes` da los bytes de cada fichero, índice incluido."""

    index: Mapping[str, object] | None
    documents: Mapping[str, Mapping[str, object] | None]
    sizes: Mapping[str, int]
    crossings: Mapping[str, object] | None = None
    """`cruces.json` (#746) ya leído, si es legible; no cuenta como paquete en `documents`."""
    crossings_state: Literal["ausente", "legible", "ilegible"] = "ausente"
    crossings_size: int = 0
    watercourse_crossings: Mapping[str, object] | None = None
    """`cauces.json` (#1011) ya leído, si es legible; no cuenta como paquete en `documents`."""
    watercourse_crossings_state: Literal["ausente", "legible", "ilegible"] = "ausente"
    watercourse_crossings_size: int = 0
    groups: Mapping[str, object] | None = None
    """`grupos.json` (#1024) ya leído, si es legible; no cuenta como paquete en `documents`."""
    groups_state: Literal["ausente", "legible", "ilegible"] = "ausente"
    groups_size: int = 0
    tanda_transfers: Mapping[str, object] | None = None
    """`traslados_tanda.json` (#1044) ya leído, si es legible; no cuenta como paquete en
    `documents`."""
    tanda_transfers_state: Literal["ausente", "legible", "ilegible"] = "ausente"
    tanda_transfers_size: int = 0


@dataclass(frozen=True)
class MunicipalDeployment:
    municipality_code: str
    files: int
    size_bytes: int
    kind: str = "candidatos"  # "candidatos", "indicios" (historia #563) o "franjas" (#774)


class BackofficeDeploymentDirectory(Protocol):
    """Capacidad: leer los paquetes y armar el directorio de despliegue, todo o nada."""

    def source_problems(self) -> tuple[str, ...]:
        """Problemas de los activos de origen (p. ej. ya traen `paquetes/` o `ambito.json`); sin
        valores."""
        ...

    def read_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        """Los ficheros del municipio, o `None` si no tiene directorio de paquetes."""
        ...

    def read_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        """Los ficheros de paquetes de indicios del municipio (historia #563), o `None` si no
        tiene directorio."""
        ...

    def read_strip_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        """Los ficheros de paquetes de franjas del municipio (historia #774), o `None` si no tiene
        directorio. Los nombres de `documents` y `sizes` son rutas relativas con barra
        (`<señal>/<pieza>.json`); `indice.json` va en `index`."""
        ...

    def package_municipalities(self) -> tuple[str, ...]:
        """Códigos de 5 dígitos con `indice.json` bajo el directorio de paquetes de candidatos
        (historia #651), ordenados. Sin directorio, `()`."""
        ...

    def strip_package_municipalities(self) -> tuple[str, ...]:
        """Como `package_municipalities`, para los paquetes de franjas (historia #776)."""
        ...

    def read_review_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        """Los ficheros de paquetes de indicios de una tanda en revisión (historia #988, ADR
        0168), o `None` si el municipio no tiene directorio."""
        ...

    def review_indicio_package_municipalities(self) -> tuple[str, ...]:
        """Códigos de 5 dígitos con `indice.json` bajo el directorio de paquetes de indicios en
        revisión (#988), ordenados. Sin directorio, `()`."""
        ...

    def assembled_file_digests(self) -> tuple[FileDigest, ...]:
        """sha256 de cada fichero del directorio armado (sin `.wrangler/`), ordenados por
        ruta (historia #651)."""
        ...

    def assemble(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
        transfers: Mapping[tuple[str, str], Mapping[str, object]] = {},  # noqa: B006
        *,
        scope_document: Mapping[str, object],
        review_indicio_codes: tuple[str, ...] = (),
    ) -> tuple[MunicipalDeployment, ...]:
        """Arma el despliegue en una zona de preparación, comprueba los límites y sustituye el
        directorio entero. Lanza `BackofficeDeploymentRejectedError` (nada escrito, el
        despliegue anterior intacto). Copia también `public/paquetes-indicios/<ine>/` de cada
        código de `indicio_codes` y `public/paquetes-franjas/<ine>/` (con sus subcarpetas por
        señal) de cada código de `strip_codes`; devuelve primero los de candidatos, después los
        de indicios y al final los de franjas. `transfers` (#942, ADR 0164) trae los documentos
        `traslados_backoffice@1` ya validados, por (colección, ine); cada uno va a
        `public/traslados/<colección>/<ine>.json`, en la misma sustitución todo o nada.
        `scope_document` (#987, ADR 0168) es el `ambito@1` ya validado: se escribe como
        `public/ambito.json`, siempre con los mismos bytes, y entra en `assembled_file_digests`.
        `review_indicio_codes` (#988) son los municipios de tandas en revisión: sus paquetes de
        indicios se copian al mismo sitio que los de `indicio_codes`
        (`public/paquetes-indicios/<ine>/`); si un código está en los dos conjuntos, es un
        problema de armado. Se devuelven con `kind="indicios"`, tras los de `indicio_codes`."""
        ...
