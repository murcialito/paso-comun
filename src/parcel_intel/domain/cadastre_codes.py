"""Códigos de Catastro de los municipios del ámbito (historia #511; enmiendas de los ADR 0028
y 0048 §7).

Catastro tiene su propia numeración de municipios (Madrid capital es `28900`, no el INE
`28079`), así que nada debe suponer que el código de Catastro coincide con el INE. Esta tabla
guarda, por municipio del ámbito (`HITO_MUNICIPALITY_CODES`), el INE, el código de Catastro,
el nombre del límite del IGN, el nombre de Catastro (para `Consulta_DNPPP`), el estado de
verificación y una procedencia corta; el detalle está en `REGISTRY.md`, «Códigos de Catastro
del ámbito (#511)».

Solo un municipio `verificado` publica candidatos. Pasar uno a `verificado` es una PR del
fundador tras la comprobación local contra el WFS y `Consulta_DNPPP` (CA6 de #511), sin tocar
código. Las funciones leen la global del módulo en cada llamada (un test la puede sustituir con
`monkeypatch.setattr`). Solo stdlib.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES

_FIVE_DIGITS = re.compile(r"\d{5}")


class CadastreCodeStatus(Enum):
    VERIFIED = "verificado"
    PENDING_LOCAL = "pendiente_local"
    UNKNOWN = "desconocido"


@dataclass(frozen=True)
class CadastreMunicipality:
    """Código de Catastro de un municipio del ámbito (historia #511; enmienda del ADR 0048 §7)."""

    ine_code: str  # 5 dígitos (INE)
    cadastre_code: str | None  # 5 dígitos de Catastro; None si desconocido
    name: str  # nombre del límite del IGN (el del índice del visor)
    cadastre_name: str | None  # nombre de Catastro (título del feed ATOM), para Consulta_DNPPP
    status: CadastreCodeStatus
    evidence: str  # procedencia corta; el detalle está en REGISTRY.md

    def __post_init__(self) -> None:
        if not _FIVE_DIGITS.fullmatch(self.ine_code):
            raise ValueError("código INE de 5 dígitos esperado")
        if self.cadastre_code is not None and not _FIVE_DIGITS.fullmatch(self.cadastre_code):
            raise ValueError(f"{self.ine_code}: código de Catastro de 5 dígitos esperado")
        unknown = self.status is CadastreCodeStatus.UNKNOWN
        if unknown != (self.cadastre_code is None):
            raise ValueError(
                f"{self.ine_code}: un código `desconocido` no lleva código de Catastro y "
                "uno con código no puede ser `desconocido`"
            )
        if not self.name.strip():
            raise ValueError(f"{self.ine_code}: falta el nombre del límite del IGN")


CADASTRE_MUNICIPALITIES: tuple[CadastreMunicipality, ...] = (
    CadastreMunicipality(
        ine_code="28043",
        cadastre_code="28043",
        name="Colmenar de Oreja",
        cadastre_name="COLMENAR DE OREJA",
        status=CadastreCodeStatus.VERIFIED,
        evidence="WFS y Consulta_DNPPP, historia #37, ADR 0028",
    ),
    CadastreMunicipality(
        ine_code="28013",
        cadastre_code="28013",
        name="Aranjuez",
        cadastre_name="ARANJUEZ",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
    CadastreMunicipality(
        ine_code="28052",
        cadastre_code="28052",
        name="Chinchón",
        cadastre_name="CHINCHON",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
    CadastreMunicipality(
        ine_code="28019",
        cadastre_code="28019",
        name="Belmonte de Tajo",
        cadastre_name="BELMONTE DE TAJO",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
    CadastreMunicipality(
        ine_code="28170",
        cadastre_code="28170",
        name="Villaconejos",
        cadastre_name="VILLACONEJOS",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
    CadastreMunicipality(
        ine_code="28180",
        cadastre_code="28180",
        name="Villarejo de Salvanés",
        cadastre_name="VILLAREJO DE SALVANES",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
    CadastreMunicipality(
        ine_code="28157",
        cadastre_code="28157",
        name="Valdelaguna",
        cadastre_name="VALDELAGUNA",
        status=CadastreCodeStatus.PENDING_LOCAL,
        evidence="feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03",
    ),
)


class CadastreMunicipalityNotFoundError(ValueError):
    """El INE no está en la tabla de códigos de Catastro del ámbito."""

    def __init__(self, ine_code: str) -> None:
        self.ine_code = ine_code
        known = ", ".join(entry.ine_code for entry in CADASTRE_MUNICIPALITIES)
        super().__init__(
            f"municipio {ine_code} fuera de la tabla de códigos de Catastro del ámbito ({known})"
        )


class CadastreCodeUnknownError(ValueError):
    """La entrada existe pero su código de Catastro es `desconocido`."""

    def __init__(self, ine_code: str) -> None:
        self.ine_code = ine_code
        super().__init__(f"código de Catastro de {ine_code} desconocido; ver REGISTRY.md")


CADASTRE_CODE_UNVERIFIED_WARNING = (
    "aviso {ine} {nombre}: código de Catastro {codigo} sin verificar (pendiente_local); "
    "se usa el de la tabla. Ver REGISTRY.md, «Códigos de Catastro del ámbito»."
)


def check_cadastre_table(entries: Sequence[CadastreMunicipality]) -> None:
    """`ValueError` si la tabla no cubre exactamente el ámbito, repite un INE o un código de
    Catastro, o una entrada con código no lleva nombre de Catastro ni procedencia."""
    ines = [entry.ine_code for entry in entries]
    if len(set(ines)) != len(ines):
        raise ValueError("tabla de códigos de Catastro: código INE repetido")
    missing = sorted(set(HITO_MUNICIPALITY_CODES) - set(ines))
    extra = sorted(set(ines) - set(HITO_MUNICIPALITY_CODES))
    if missing:
        raise ValueError(f"tabla de códigos de Catastro: faltan {', '.join(missing)}")
    if extra:
        raise ValueError(f"tabla de códigos de Catastro: sobran {', '.join(extra)}")
    codes = [entry.cadastre_code for entry in entries if entry.cadastre_code is not None]
    if len(set(codes)) != len(codes):
        raise ValueError("tabla de códigos de Catastro: código de Catastro repetido")
    for entry in entries:
        if entry.status is CadastreCodeStatus.UNKNOWN:
            continue
        if not (entry.cadastre_name or "").strip():
            raise ValueError(f"{entry.ine_code}: falta el nombre de Catastro")
        if not entry.evidence.strip():
            raise ValueError(f"{entry.ine_code}: falta la procedencia")


check_cadastre_table(CADASTRE_MUNICIPALITIES)


def cadastre_municipality(ine_code: str) -> CadastreMunicipality:
    for entry in CADASTRE_MUNICIPALITIES:
        if entry.ine_code == ine_code:
            return entry
    raise CadastreMunicipalityNotFoundError(ine_code)


def cadastre_code_for(ine_code: str) -> str:
    entry = cadastre_municipality(ine_code)
    if entry.cadastre_code is None:
        raise CadastreCodeUnknownError(ine_code)
    return entry.cadastre_code


def ine_for_cadastre_code(cadastre_code: str) -> str | None:
    for entry in CADASTRE_MUNICIPALITIES:
        if entry.cadastre_code == cadastre_code:
            return entry.ine_code
    return None


def verified_municipality_names() -> Mapping[str, str]:
    """`{ine: nombre del límite del IGN}` de los municipios `verificado`."""
    return MappingProxyType(
        {
            entry.ine_code: entry.name
            for entry in CADASTRE_MUNICIPALITIES
            if entry.status is CadastreCodeStatus.VERIFIED
        }
    )
