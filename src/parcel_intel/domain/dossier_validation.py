"""Error y comprobaciones de los datos del dossier (historias #190 y #289, ADR 0061 y 0070).

Módulo hoja: no importa ningún otro módulo de `domain/`, para que `dossier` y
`dossier_inventory` lo usen sin ciclo (`dossier` importa `dossier_inventory`, que necesita
`InvalidDossierError`). `dossier` reexporta `InvalidDossierError` y `MAX_SHORT_TEXT` con
alias explícito, así que `from parcel_intel.domain.dossier import InvalidDossierError`
sigue valiendo. Solo stdlib.

Los mensajes nombran el campo, su posición y el motivo; nunca el valor rechazado
(lección de #168).
"""

import math

MAX_SHORT_TEXT = 200


class InvalidDossierError(ValueError):
    """Un dato del dossier no es válido. Mensaje «dossier: <campo>: <motivo>».

    Nunca repite el valor rechazado (CA16): solo el campo, su posición y el motivo."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"dossier: {field}: {reason}")


def check_text(value: object, field: str, *, max_length: int | None = None) -> None:
    if not isinstance(value, str):
        raise InvalidDossierError(field, "no es un texto")
    if not value.strip():
        raise InvalidDossierError(field, "vacío")
    if max_length is not None and len(value) > max_length:
        raise InvalidDossierError(field, f"pasa de {max_length} caracteres")


def check_int(value: object, field: str, *, minimum: int, maximum: int | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidDossierError(field, "no es un entero")
    if value < minimum or (maximum is not None and value > maximum):
        limit = f"entre {minimum} y {maximum}" if maximum is not None else f">= {minimum}"
        raise InvalidDossierError(field, f"fuera de rango (debe estar {limit})")


def check_positive_float(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidDossierError(field, "no es un número")
    if not math.isfinite(value) or value <= 0:
        raise InvalidDossierError(field, "debe ser un número finito mayor que cero")


def check_lines(value: object, field: str) -> None:
    if not isinstance(value, tuple) or not value:
        raise InvalidDossierError(field, "debe tener al menos una parte")
    for k, part in enumerate(value, start=1):
        where = f"{field}, parte {k}"
        if not isinstance(part, tuple) or len(part) < 2:
            raise InvalidDossierError(where, "debe tener al menos dos puntos")
        for j, point in enumerate(part, start=1):
            if not isinstance(point, tuple) or len(point) != 2:
                raise InvalidDossierError(f"{where}, punto {j}", "no es un par (x, y)")
            for coordinate in point:
                if (
                    isinstance(coordinate, bool)
                    or not isinstance(coordinate, int | float)
                    or not math.isfinite(coordinate)
                ):
                    raise InvalidDossierError(f"{where}, punto {j}", "coordenada no finita")


def check_tuple(value: object, field: str, *, non_empty: bool) -> None:
    if not isinstance(value, tuple):
        raise InvalidDossierError(field, "debe ser una tupla")
    if non_empty and not value:
        raise InvalidDossierError(field, "vacío")
