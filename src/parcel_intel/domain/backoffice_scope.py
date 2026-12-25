"""Ámbito del backoffice como dato: `ambito.json` (historia #987, ADR 0168).

El armado del despliegue escribe `public/ambito.json` (`ambito@1`), derivado de `domain/scope.py`:
las tandas incluidas, en el orden de la tabla, y por municipio solo lo que el Worker muestra (INE,
nombre del límite del IGN, provincia, comunidad y colecciones desplegadas). Lista blanca exacta, con
un tope de bytes. La misma validación vive en `infra/revision-worker/public/js/ambito.js` y los
motivos son los mismos (un fichero de formas rotas compartido los compara). Nunca lleva datos de
personas, referencias, códigos de Catastro, fechas de decisión ni procedencia. Solo stdlib
y `domain.scope`.
"""

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from parcel_intel.domain import scope

BACKOFFICE_SCOPE_SCHEMA: Final = "ambito@1"
BACKOFFICE_SCOPE_FILE_NAME: Final = "ambito.json"
BACKOFFICE_SCOPE_MAX_BYTES: Final = 65_536
NAME_MAX_CHARS: Final = 80
DeployedCollection = Literal["candidatos", "indicios", "franjas"]
COLLECTIONS: Final[tuple[DeployedCollection, ...]] = ("candidatos", "indicios", "franjas")
DEPLOYED_STAGES: Final = ("publicada", "revision")
OUT_OF_SCOPE_MESSAGE: Final = "fuera del ámbito del despliegue"

# Provincia y comunidad por prefijo INE. Un municipio de otra provincia exige su fila aquí.
_PROVINCES: Final = {"28": ("Madrid", "Comunidad de Madrid")}

_Add = Callable[[str], None]
_INE = re.compile(r"[0-9]{5}")
_BATCH_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")  # el patrón de `scope._BATCH_ID`

_DOCUMENT_KEYS: Final = frozenset({"esquema", "tandas"})
_BATCH_KEYS: Final = frozenset({"tanda", "estado", "municipios"})
_MUNICIPALITY_KEYS: Final = frozenset({"ine", "nombre", "provincia", "comunidad", "colecciones"})


@dataclass(frozen=True)
class DeployedMunicipality:
    ine_code: str
    name: str  # CadastreMunicipality.name (límite del IGN)
    province: str
    community: str
    collections: tuple[DeployedCollection, ...]  # en el orden de COLLECTIONS; puede ser ()


@dataclass(frozen=True)
class DeployedBatch:
    batch_id: str
    stage: scope.ScopeStage  # publicada (o revisión); nunca preparación
    municipalities: tuple[DeployedMunicipality, ...]


@dataclass(frozen=True)
class BackofficeScope:
    batches: tuple[DeployedBatch, ...]

    def codes(self) -> tuple[str, ...]:
        return tuple(m.ine_code for b in self.batches for m in b.municipalities)

    def review_codes(self) -> tuple[str, ...]:
        return tuple(
            m.ine_code
            for b in self.batches
            if b.stage.value == "revision"
            for m in b.municipalities
        )


class OutOfBackofficeScopeError(ValueError):
    """Códigos con paquetes que no están en ninguna tanda incluida del despliegue."""

    def __init__(self, codes: Sequence[str]) -> None:
        self.codes = tuple(codes)
        super().__init__(OUT_OF_SCOPE_MESSAGE)


def backoffice_scope(
    review_batches: Sequence[str],
    deployed: Mapping[str, frozenset[DeployedCollection]],
) -> BackofficeScope:
    """Todas las tandas `publicada` y las de `review_batches` (cada una en `revision`; si no,
    `ScopeBatchNotInReviewError`), en el orden de la tabla. `deployed`: colecciones copiadas por
    INE; un INE de `deployed` fuera de las tandas incluidas lanza
    `OutOfBackofficeScopeError`. Una tanda en `preparacion` nunca entra, ni sus nombres."""
    requested = set(review_batches)
    for batch_id in requested:
        stage = scope.scope_batch(batch_id).stage
        if stage is not scope.ScopeStage.REVIEW:
            raise scope.ScopeBatchNotInReviewError(batch_id, stage)
    batches: list[DeployedBatch] = []
    for batch in scope.SCOPE_BATCHES:
        if batch.stage is scope.ScopeStage.PUBLISHED:
            pass
        elif batch.batch_id not in requested:
            continue
        municipalities: list[DeployedMunicipality] = []
        for entry in scope.SCOPE_MUNICIPALITIES:
            if entry.batch_id != batch.batch_id:
                continue
            province = _PROVINCES.get(entry.ine_code[:2])
            if province is None:
                raise ValueError(f"{entry.ine_code}: falta su provincia en el ámbito")
            present = deployed.get(entry.ine_code, frozenset())
            municipalities.append(
                DeployedMunicipality(
                    entry.ine_code,
                    entry.cadastre.name,
                    province[0],
                    province[1],
                    tuple(c for c in COLLECTIONS if c in present),
                )
            )
        batches.append(DeployedBatch(batch.batch_id, batch.stage, tuple(municipalities)))
    included = {m.ine_code for b in batches for m in b.municipalities}
    outside = [code for code in deployed if code not in included]
    if outside:
        raise OutOfBackofficeScopeError(sorted(outside))
    return BackofficeScope(tuple(batches))


def backoffice_scope_document(scope_: BackofficeScope) -> dict[str, object]:
    """`ambito@1`: solo esas claves, en ese orden."""
    return {
        "esquema": BACKOFFICE_SCOPE_SCHEMA,
        "tandas": [
            {
                "tanda": b.batch_id,
                "estado": b.stage.value,
                "municipios": [
                    {
                        "ine": m.ine_code,
                        "nombre": m.name,
                        "provincia": m.province,
                        "comunidad": m.community,
                        "colecciones": list(m.collections),
                    }
                    for m in b.municipalities
                ],
            }
            for b in scope_.batches
        ],
    }


def render_backoffice_scope(document: Mapping[str, object]) -> bytes:
    """Los bytes de `ambito.json`: siempre los mismos para el mismo documento."""
    text = json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"
    return text.encode("utf-8")


def _is_text(value: object) -> bool:
    """Texto de 1 a 80 caracteres, sin control y con algo más que espacios."""
    if not isinstance(value, str) or not 0 < len(value) <= NAME_MAX_CHARS:
        return False
    if value.replace(" ", "") == "":
        return False
    return not any(ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F for c in value)


def backoffice_scope_problems(document: object, size_bytes: int) -> list[str]:
    """Lista blanca exacta por nivel (clave de más o de menos = problema); `ine` de 5 dígitos;
    `nombre`, `provincia` y `comunidad` de 1 a 80 caracteres y sin control; `estado` en
    {publicada, revision}; `tanda` con el patrón de id de `scope.py`; colecciones conocidas y sin
    repetir; INE sin repetir entre tandas; tope de bytes. Mensajes fijos, sin valores y sin
    repetir, en orden de aparición."""
    found: list[str] = []

    def add(message: str) -> None:
        if message not in found:
            found.append(message)

    if size_bytes > BACKOFFICE_SCOPE_MAX_BYTES:
        add("documento: supera el tope de 64 KiB")
    if not isinstance(document, dict):
        add("documento: no es un objeto")
        return found
    _check_keys(document, _DOCUMENT_KEYS, "documento", add)
    if document.get("esquema") != BACKOFFICE_SCOPE_SCHEMA:
        add("documento: esquema distinto de ambito@1")
    batches = document.get("tandas")
    if not isinstance(batches, list):
        add("documento: tandas no es una lista")
        return found
    seen_batches: set[str] = set()
    seen_codes: set[str] = set()
    for batch in batches:
        if not isinstance(batch, dict):
            add("tanda: no es un objeto")
            continue
        _check_keys(batch, _BATCH_KEYS, "tanda", add)
        batch_id = batch.get("tanda")
        if not isinstance(batch_id, str) or not _BATCH_ID.fullmatch(batch_id):
            add("tanda: id no válido")
        elif batch_id in seen_batches:
            add("tanda: id repetido")
        else:
            seen_batches.add(batch_id)
        if batch.get("estado") not in DEPLOYED_STAGES:
            add("tanda: estado fuera de publicada/revision")
        municipalities = batch.get("municipios")
        if not isinstance(municipalities, list):
            add("tanda: municipios no es una lista")
            continue
        for municipality in municipalities:
            _check_municipality(municipality, seen_codes, add)
    return found


def _check_keys(item: dict[str, object], allowed: frozenset[str], level: str, add: _Add) -> None:
    keys = set(item)
    if keys - allowed:
        add(f"{level}: clave no permitida")
    if allowed - keys:
        add(f"{level}: falta una clave")


def _check_municipality(item: object, seen_codes: set[str], add: _Add) -> None:
    if not isinstance(item, dict):
        add("municipio: no es un objeto")
        return
    _check_keys(item, _MUNICIPALITY_KEYS, "municipio", add)
    ine = item.get("ine")
    if not isinstance(ine, str) or not _INE.fullmatch(ine):
        add("municipio: ine no son cinco dígitos")
    elif ine in seen_codes:
        add("municipio: ine repetido")
    else:
        seen_codes.add(ine)
    for key in ("nombre", "provincia", "comunidad"):
        if not _is_text(item.get(key)):
            add(f"municipio: {key} no válido")
    collections = item.get("colecciones")
    if not isinstance(collections, list):
        add("municipio: colecciones no es una lista")
        return
    names: set[str] = set()
    for name in collections:
        if not isinstance(name, str) or name not in COLLECTIONS:
            add("municipio: colección desconocida")
        elif name in names:
            add("municipio: colección repetida")
        else:
            names.add(name)
