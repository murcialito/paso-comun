"""Términos de titularidad vetados en los textos (historia #191; módulo hoja desde #399).

Vivían en `dossier_checks`, que los sigue reexportando. Se movieron aquí porque
`legal_status` (#390) los usa y `published_discrepancy` importa ya, a través de
`published_legal_status` (#399), ese módulo: desde `dossier_checks` se formaba un ciclo
de imports (`dossier_checks` → `dossier` → … → `published_discrepancy`; lección de #316).
Solo stdlib, sin imports de otros módulos del dominio.
"""

OWNERSHIP_TERMS: tuple[str, ...] = (
    "titularidad",
    "propiedad de",
    "a nombre de",
    "parcela de",
    "titular",
    "propietario",
    "dueño",
)
"""Términos de titularidad propios de esta comprobación (no tocan `BANNED_WORDS`)."""
