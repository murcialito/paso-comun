"""Códigos de Catastro de los municipios del ámbito (historia #511; enmiendas de los ADR 0028
y 0048 §7).

Catastro tiene su propia numeración de municipios (Madrid capital es `28900`, no el INE
`28079`), así que nada debe suponer que el código de Catastro coincide con el INE. Esta tabla
guarda, por municipio del ámbito (la tabla de `domain/scope.py`, ADR 0166; aquí, las tandas
publicadas), el INE, el código de Catastro,
el nombre del límite del IGN, el nombre de Catastro (para `Consulta_DNPPP`), el estado de
verificación y una procedencia corta; el detalle está en `REGISTRY.md`, «Códigos de Catastro
del ámbito (#511)».

`verified_municipality_names()` mira solo las tandas publicadas: un municipio en preparación
no se publica aunque esté `verificado`. Solo un municipio `verificado` publica candidatos.
Pasar uno a `verificado` es una PR del fundador tras la comprobación local contra el WFS y
`Consulta_DNPPP` (CA6 de #511), sin tocar código. Las funciones leen la global del módulo en
cada llamada (un test la puede sustituir con `monkeypatch.setattr`). Solo stdlib.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType

from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.scope import (
    SCOPE_BATCHES,
    SCOPE_MUNICIPALITIES,
    ScopeStage,
)
from parcel_intel.domain.scope import CadastreCodeStatus as CadastreCodeStatus
from parcel_intel.domain.scope import CadastreMunicipality as CadastreMunicipality

_PUBLISHED_BATCH_IDS = frozenset(
    b.batch_id for b in SCOPE_BATCHES if b.stage is ScopeStage.PUBLISHED
)

# Tandas publicadas (el piloto hoy) y tandas en preparación (ADR 0166).
CADASTRE_MUNICIPALITIES: tuple[CadastreMunicipality, ...] = tuple(
    e.cadastre for e in SCOPE_MUNICIPALITIES if e.batch_id in _PUBLISHED_BATCH_IDS
)
PREPARATION_CADASTRE_MUNICIPALITIES: tuple[CadastreMunicipality, ...] = tuple(
    e.cadastre for e in SCOPE_MUNICIPALITIES if e.batch_id not in _PUBLISHED_BATCH_IDS
)


def _all_entries() -> tuple[CadastreMunicipality, ...]:
    return (*CADASTRE_MUNICIPALITIES, *PREPARATION_CADASTRE_MUNICIPALITIES)


class CadastreMunicipalityNotFoundError(ValueError):
    """El INE no está en la tabla de códigos de Catastro del ámbito."""

    def __init__(self, ine_code: str) -> None:
        self.ine_code = ine_code
        known = ", ".join(entry.ine_code for entry in _all_entries())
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
    for entry in _all_entries():
        if entry.ine_code == ine_code:
            return entry
    raise CadastreMunicipalityNotFoundError(ine_code)


def cadastre_code_for(ine_code: str) -> str:
    entry = cadastre_municipality(ine_code)
    if entry.cadastre_code is None:
        raise CadastreCodeUnknownError(ine_code)
    return entry.cadastre_code


def ine_for_cadastre_code(cadastre_code: str) -> str | None:
    for entry in _all_entries():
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
