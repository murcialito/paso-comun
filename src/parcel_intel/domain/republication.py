"""Entrada de publicación por municipio y huella de lo publicado (historia #830, hija A de #823;
ADR 0146).

Solo stdlib. La entrada es un espejo de `data/derived/` con los ficheros de un municipio que
leen `publicar-candidatos` y `publicar-discrepancias`; su manifiesto `entrada_publicacion@1`
lleva la huella `huella_publicado@1`: el sha256 de lo publicado en `site/datos` sin lo que
depende de las decisiones (revisión, campo, informativo, aviso de imágenes entre sus dos textos
aprobados y los bloques de revisión de la procedencia). Los mensajes de error son fijos.
"""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from parcel_intel.domain.indicio_images import INDICIO_IMAGES_WARNING
from parcel_intel.domain.indicio_package import (
    REVIEW_OUTPUT_KEYS,
    InvalidIndicioError,
    PublishedIndicioFeature,
    PublishedIndicioFile,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_public_review_texts import INDICIO_IMAGES_WARNING_REVIEWED
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint

PUBLISHED_FINGERPRINT_METHOD: Final = "huella_publicado@1"
INPUT_MANIFEST_SCHEMA: Final = "entrada_publicacion@1"
MANIFEST_NAME: Final = "manifiesto.json"
INDEX_PATH: Final = "indice.json"
IMAGES_WARNING_TOKEN: Final = "<aviso-de-imagenes>"
BLOCKS_OUT_OF_REVIEW: Final = ("revision_indicios", "indicios_informativos")
INDEX_LAYERS_OUT: Final = ("candidatos", "discrepancias")

_MUNICIPALITY_RE: Final = re.compile(r"^\d{5}$")
_SHA256_RE: Final = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE: Final = re.compile(r"^[0-9a-f]{40}$")
_MANIFEST_KEYS: Final = frozenset(
    {"esquema", "municipio", "commit", "fecha", "miembros", "huella_publicado"}
)
_MEMBER_KEYS: Final = frozenset({"ruta", "sha256", "tamano_bytes"})
_APPROVED_WARNINGS: Final = (INDICIO_IMAGES_WARNING, INDICIO_IMAGES_WARNING_REVIEWED)


class PublicationInputError(ValueError):
    """Entrada o fichero publicado no válido; el texto es fijo y nunca lleva valores."""


def required_input_members(municipality_code: str) -> tuple[str, ...]:
    """Miembros que tiene que haber para que la entrada esté completa."""
    code = _checked(municipality_code)
    return (
        f"discrepancias/publicable/{code}.geojson",
        f"discrepancias/interno/{code}.geojson",
        f"tramos_indicio/interno/{code}.json",
        f"zona_edificada/interno/{code}.json",
        f"planeamiento_trozos/interno/{code}.json",
        f"comparacion_indicios/{code}.json",
        f"comparacion_serie_indicios/{code}.json",  # #880, ADR 0155 §8
        f"vias_pecuarias/{code}.geojson",
        f"camino_actual/{code}.geojson",
        f"camino_asfaltado/{code}.geojson",
        f"catastro_caminos/{code}.geojson",
        f"planeamiento/{code}.geojson",
        f"callejero_caminos/{code}.geojson",
    )


def optional_input_members(municipality_code: str) -> tuple[str, ...]:
    """Miembros que solo van si existen (municipio con candidatos o con medición)."""
    code = _checked(municipality_code)
    return (
        f"candidatos/interno/{code}.geojson",
        f"comparacion/{code}.json",
        f"comparacion_serie/{code}.json",
        "validacion/medicion.json",
        f"discrepancias/revisables/{code}.geojson",  # #870, ADR 0153
    )


def PUBLICATION_INPUT_MEMBERS(municipality_code: str) -> tuple[str, ...]:  # noqa: N802
    """La lista cerrada de miembros posibles de la entrada de un municipio, rutas relativas a
    `data/derived/` (ADR 0146 §1). Una prueba de completitud la vigila (hija B)."""
    return required_input_members(municipality_code) + optional_input_members(municipality_code)


def _checked(municipality_code: str) -> str:
    if not _MUNICIPALITY_RE.fullmatch(municipality_code):
        raise PublicationInputError("código INE no válido")
    return municipality_code


def published_paths(municipality_code: str) -> tuple[str, ...]:
    """Ficheros de `site/datos` que cuenta la huella, relativos a esa carpeta."""
    code = _checked(municipality_code)
    return (
        f"candidatos/{code}.geojson",
        f"candidatos/{code}.geojson.procedencia.json",
        f"discrepancias/{code}.geojson",
        f"discrepancias/{code}.geojson.procedencia.json",
        INDEX_PATH,
    )


def _normalize_images_warning(value: object) -> object:
    """Cambia el aviso de imágenes por una marca solo si es uno de los dos textos aprobados."""
    if isinstance(value, dict):
        result: dict[str, object] = {}
        for key, item in value.items():
            if (
                key == "imagenes_comparacion"
                and isinstance(item, dict)
                and item.get("aviso") in _APPROVED_WARNINGS
            ):
                result[key] = {**item, "aviso": IMAGES_WARNING_TOKEN}
            else:
                result[key] = _normalize_images_warning(item)
        return result
    if isinstance(value, list):
        return [_normalize_images_warning(item) for item in value]
    return value


def _without(
    mapping: Mapping[str, object], keys: tuple[str, ...] | frozenset[str]
) -> dict[str, object]:
    return {key: value for key, value in mapping.items() if key not in keys}


def _normalize_collection(document: dict[str, object], *, drop_features: bool) -> dict[str, object]:
    result = dict(document)
    features = result.get("features")
    if drop_features:
        result.pop("features", None)
        properties = result.get("properties")
        if isinstance(properties, dict):
            result["properties"] = _without(properties, ("revision",))
    elif isinstance(features, list):
        cleaned: list[object] = []
        for feature in features:
            if isinstance(feature, dict) and isinstance(feature.get("properties"), dict):
                feature = {
                    **feature,
                    "properties": _without(feature["properties"], REVIEW_OUTPUT_KEYS),
                }
            cleaned.append(feature)
        result["features"] = cleaned
    return result


def _normalize_index(document: dict[str, object], municipality_code: str) -> dict[str, object]:
    """Solo la entrada del municipio, sin las capas que dependen de las decisiones ni su `bbox`
    (la caja une todas las capas: un tramo a verificar nuevo la cambia; historia #831)."""
    result = dict(document)
    municipalities = result.get("municipios")
    if isinstance(municipalities, list):
        own: list[object] = []
        for item in municipalities:
            if isinstance(item, dict) and item.get("ine") == municipality_code:
                layers = item.get("capas")
                item = _without(item, ("bbox",))
                if isinstance(layers, dict):
                    item = {**item, "capas": _without(layers, INDEX_LAYERS_OUT)}
                own.append(item)
        result["municipios"] = own
    return result


def normalize_published(relative_path: str, municipality_code: str, content: bytes) -> bytes:
    """JSON canónico del fichero publicado sin lo que depende de las decisiones (ADR 0146).
    `PublicationInputError` con texto fijo si no es JSON."""
    code = _checked(municipality_code)
    try:
        document = json.loads(content)
    except (ValueError, UnicodeDecodeError):
        raise PublicationInputError("fichero publicado no es JSON") from None
    if not isinstance(document, dict):
        raise PublicationInputError("fichero publicado no es un objeto JSON")
    if relative_path == f"discrepancias/{code}.geojson":
        normalized = _normalize_collection(document, drop_features=False)
    elif relative_path == f"discrepancias/{code}.geojson.procedencia.json":
        normalized = _without(document, BLOCKS_OUT_OF_REVIEW)
    elif relative_path == f"candidatos/{code}.geojson":
        normalized = _normalize_collection(document, drop_features=True)
    elif relative_path == f"candidatos/{code}.geojson.procedencia.json":
        normalized = _without(document, ("revision",))
    elif relative_path == INDEX_PATH:
        normalized = _normalize_index(document, code)
    else:
        raise PublicationInputError("fichero publicado no contemplado")
    return _canonical(_normalize_images_warning(normalized))


def _canonical(document: object) -> bytes:
    return json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def published_fingerprint(municipality_code: str, files: Mapping[str, bytes | None]) -> str:
    """`huella_publicado@1`: sha256 del JSON canónico de los ficheros publicados normalizados.
    Un fichero ausente (o `None`) cuenta como ausente."""
    parts: dict[str, object] = {}
    for path in published_paths(municipality_code):
        content = files.get(path)
        parts[path] = (
            None
            if content is None
            else hashlib.sha256(normalize_published(path, municipality_code, content)).hexdigest()
        )
    document = {"metodo": PUBLISHED_FINGERPRINT_METHOD, "ficheros": parts}
    return hashlib.sha256(_canonical(document)).hexdigest()


@dataclass(frozen=True)
class PublicationInputManifest:
    """`manifiesto.json` de la entrada (`entrada_publicacion@1`)."""

    municipality_code: str
    commit: str
    date: date
    members: tuple[tuple[str, str, int], ...]  # (ruta, sha256, bytes)
    published_fingerprint: str

    def __post_init__(self) -> None:
        allowed = set(PUBLICATION_INPUT_MEMBERS(self.municipality_code))
        paths = [path for path, _, _ in self.members]
        if (
            not _COMMIT_RE.fullmatch(self.commit)
            or not _SHA256_RE.fullmatch(self.published_fingerprint)
            or paths != sorted(set(paths))
            or any(path not in allowed for path in paths)
            or any(not _SHA256_RE.fullmatch(sha) or size < 0 for _, sha, size in self.members)
        ):
            raise PublicationInputError("manifiesto de entrada no válido")

    def to_json(self) -> bytes:
        document = {
            "esquema": INPUT_MANIFEST_SCHEMA,
            "municipio": self.municipality_code,
            "commit": self.commit,
            "fecha": self.date.isoformat(),
            "miembros": [
                {"ruta": path, "sha256": sha, "tamano_bytes": size}
                for path, sha, size in self.members
            ],
            "huella_publicado": self.published_fingerprint,
        }
        return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
            "utf-8"
        )

    @classmethod
    def from_mapping(cls, data: object) -> "PublicationInputManifest":
        """Validación estricta; `PublicationInputError` de texto fijo si algo no casa."""
        fail = PublicationInputError("manifiesto de entrada no válido")
        if (
            not isinstance(data, dict)
            or set(data) != _MANIFEST_KEYS
            or data["esquema"] != INPUT_MANIFEST_SCHEMA
            or not isinstance(data["municipio"], str)
            or not isinstance(data["commit"], str)
            or not isinstance(data["fecha"], str)
            or not isinstance(data["huella_publicado"], str)
            or not isinstance(data["miembros"], list)
        ):
            raise fail
        members: list[tuple[str, str, int]] = []
        for item in data["miembros"]:
            if (
                not isinstance(item, dict)
                or set(item) != _MEMBER_KEYS
                or not isinstance(item["ruta"], str)
                or not isinstance(item["sha256"], str)
                or not isinstance(item["tamano_bytes"], int)
                or isinstance(item["tamano_bytes"], bool)
            ):
                raise fail
            members.append((item["ruta"], item["sha256"], item["tamano_bytes"]))
        try:
            return cls(
                municipality_code=data["municipio"],
                commit=data["commit"],
                date=date.fromisoformat(data["fecha"]),
                members=tuple(members),
                published_fingerprint=data["huella_publicado"],
            )
        except ValueError:
            raise fail from None


# --- Guarda de la republicación (historia #831, hija B de #823; ADR 0146 §2) -----------------

INDEX_PROVENANCE_PATH: Final = "indice.json.procedencia.json"
"""Procedencia del índice: se compara aparte (solo puede cambiar su `fecha_descarga`)."""
REPUBLICATION_SUMMARY_SCHEMA: Final = "republicacion@1"

RepublicationReason = Literal[
    "entrada_ausente",
    "entrada_incompleta",
    "entrada_desactualizada",
    "publicacion_fallida",
    "huella_distinta",
    "fuera_de_lista_blanca",
    "fecha_consulta",
    "reloj",
]
REPUBLICATION_REASONS: Final[tuple[str, ...]] = (
    "entrada_ausente",
    "entrada_incompleta",
    "entrada_desactualizada",
    "publicacion_fallida",
    "huella_distinta",
    "fuera_de_lista_blanca",
    "fecha_consulta",
    "reloj",
)

_DATE_KEYS: Final = frozenset({"fecha_consulta"})
_SOURCE_BLOCKS: Final = frozenset({"fuente", "fuentes"})


@dataclass(frozen=True)
class PublishedChange:
    relative_path: str  # relativa a `site/datos`
    before: bytes | None  # None = no existía
    after: bytes | None  # None = se borra


@dataclass(frozen=True)
class RepublicationVerdict:
    allowed: bool
    reason: RepublicationReason | None


@dataclass(frozen=True)
class RepublicationCounts:
    """Recuentos de lo ensayado. Solo números: ni ids ni rutas."""

    reviewed: int = 0
    unconfirmed: int = 0
    informative: int = 0
    field_marks: int = 0
    stretches: int = 0  # tramos a verificar publicados


def _load(content: bytes | None) -> object:
    if content is None:
        return None
    try:
        return json.loads(content)
    except (ValueError, UnicodeDecodeError):
        raise PublicationInputError("fichero publicado no es JSON") from None


def _differing_paths(
    before: object, after: object, prefix: tuple[str, ...] = ()
) -> list[tuple[str, ...]]:
    """Rutas de clave (sin posiciones de lista) donde dos documentos difieren."""
    if isinstance(before, dict) and isinstance(after, dict):
        found: list[tuple[str, ...]] = []
        for key in sorted(set(before) | set(after)):
            if key not in before or key not in after:
                found.append((*prefix, str(key)))
            else:
                found += _differing_paths(before[key], after[key], (*prefix, str(key)))
        return found
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        found = []
        for left, right in zip(before, after, strict=True):
            found += _differing_paths(left, right, prefix)
        return found
    return [] if before == after else [prefix]


def _is_date_difference(paths: Sequence[tuple[str, ...]], *, sidecar: bool) -> bool:
    for path in paths:
        for segment in path:
            if segment in _DATE_KEYS:
                return True
            if sidecar and (segment.startswith("fecha_") or segment in _SOURCE_BLOCKS):
                return True
    return False


def _canonical_equal(left: bytes, right: bytes) -> bool:
    return left == right


def _indicio_fingerprint(municipality_code: str, content: bytes) -> str | None:
    """Huella de publicación de los indicios (`[tramo_id, huella_indicio@1]`, #745) de un
    fichero publicado; `None` si no se puede leer como tal."""
    try:
        document = json.loads(content)
        raw = document["features"]
        features = tuple(
            PublishedIndicioFeature(
                identifier=item.get("id") if isinstance(item.get("id"), str) else None,
                geometry=item.get("geometry"),
                properties=item["properties"],
            )
            for item in raw
        )
        file = PublishedIndicioFile(
            municipality_code=municipality_code,
            municipality_name="",
            format=None,
            notice="",
            attribution=(),
            provenance={},
            features=features,
        )
        return publication_fingerprint(reviewable_indicios(file))
    except (InvalidIndicioError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _check_discrepancies(
    code: str, path: str, change: PublishedChange, *, sidecar: bool
) -> RepublicationReason | None:
    if change.before is None or change.after is None:
        return "fuera_de_lista_blanca"
    try:
        before = normalize_published(path, code, change.before)
        after = normalize_published(path, code, change.after)
    except PublicationInputError:
        return "fuera_de_lista_blanca"
    if _canonical_equal(before, after):
        return None
    diff = _differing_paths(json.loads(before), json.loads(after))
    return (
        "fecha_consulta" if _is_date_difference(diff, sidecar=sidecar) else "fuera_de_lista_blanca"
    )


def _features_by_id(document: object) -> dict[str, object] | None:
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        return None
    result: dict[str, object] = {}
    for position, item in enumerate(document["features"]):
        key = item.get("id") if isinstance(item, dict) and isinstance(item.get("id"), str) else None
        result[key if key is not None else f"#{position}"] = item
    return result


def _strip_review(feature: object) -> object:
    if isinstance(feature, dict) and isinstance(feature.get("properties"), dict):
        return {**feature, "properties": _without(feature["properties"], ("revision",))}
    return feature


def _check_candidates(
    code: str, path: str, change: PublishedChange, no_approved: bool, *, sidecar: bool
) -> RepublicationReason | None:
    if change.after is None:
        return None if no_approved else "fuera_de_lista_blanca"
    if change.before is None:
        return None  # primera aprobación
    try:
        before = normalize_published(path, code, change.before)
        after = normalize_published(path, code, change.after)
    except PublicationInputError:
        return "fuera_de_lista_blanca"
    if before != after:
        diff = _differing_paths(json.loads(before), json.loads(after))
        return (
            "fecha_consulta"
            if _is_date_difference(diff, sidecar=sidecar)
            else "fuera_de_lista_blanca"
        )
    if sidecar:
        return None
    old = _features_by_id(_load(change.before))
    new = _features_by_id(_load(change.after))
    if old is None or new is None:
        return "fuera_de_lista_blanca"
    for key in old.keys() & new.keys():
        if _strip_review(old[key]) != _strip_review(new[key]):
            return "fuera_de_lista_blanca"
    return None


def _check_index(
    code: str, change: PublishedChange, candidates_changed: bool
) -> RepublicationReason | None:
    if change.before is None or change.after is None:
        return "fuera_de_lista_blanca"
    try:
        before, after = _load(change.before), _load(change.after)
    except PublicationInputError:
        return "fuera_de_lista_blanca"
    if not isinstance(before, dict) or not isinstance(after, dict):
        return "fuera_de_lista_blanca"
    if _without(before, ("municipios",)) != _without(after, ("municipios",)):
        return "fuera_de_lista_blanca"
    old, new = before.get("municipios"), after.get("municipios")
    if not isinstance(old, list) or not isinstance(new, list):
        return "fuera_de_lista_blanca"

    def others(items: list[object]) -> list[object]:
        return [i for i in items if not (isinstance(i, dict) and i.get("ine") == code)]

    def own(items: list[object]) -> list[dict[str, object]]:
        return [i for i in items if isinstance(i, dict) and i.get("ine") == code]

    if others(old) != others(new):
        return "fuera_de_lista_blanca"
    old_own, new_own = own(old), own(new)
    if len(old_own) != 1 or len(new_own) != 1:
        return "fuera_de_lista_blanca"
    try:
        old_norm = _normalize_index({"municipios": old_own}, code)
        new_norm = _normalize_index({"municipios": new_own}, code)
    except PublicationInputError:
        return "fuera_de_lista_blanca"
    if old_norm != new_norm:
        return "fuera_de_lista_blanca"
    if old_own[0].get("bbox") != new_own[0].get("bbox") and not candidates_changed:
        return "fuera_de_lista_blanca"
    return None


def _check_index_provenance(change: PublishedChange) -> RepublicationReason | None:
    if change.before is None or change.after is None:
        return "fuera_de_lista_blanca"
    try:
        before, after = _load(change.before), _load(change.after)
    except PublicationInputError:
        return "fuera_de_lista_blanca"
    if not isinstance(before, dict) or not isinstance(after, dict):
        return "fuera_de_lista_blanca"
    if _without(before, ("fecha_descarga",)) != _without(after, ("fecha_descarga",)):
        return "fuera_de_lista_blanca"
    return None


_PRIORITY: Final[tuple[RepublicationReason, ...]] = (
    "huella_distinta",
    "fecha_consulta",
    "fuera_de_lista_blanca",
)


def check_republication(
    municipality_code: str, changes: Sequence[PublishedChange], no_approved_candidates: bool
) -> RepublicationVerdict:
    """Lista blanca de la guarda (ADR 0146 §2): solo pasa lo que depende de las decisiones.
    Primero la huella de los indicios; después, por fichero, la diferencia que no está en la
    lista (`fecha_consulta` si es una fecha de fuente, `fuera_de_lista_blanca` si no)."""
    code = _checked(municipality_code)
    by_path: dict[str, PublishedChange] = {}
    for change in changes:
        by_path[change.relative_path] = change
    known = {*published_paths(code), INDEX_PROVENANCE_PATH}
    if any(path not in known for path in by_path):
        return RepublicationVerdict(False, "fuera_de_lista_blanca")
    disc_path = f"discrepancias/{code}.geojson"
    disc = by_path.get(disc_path)
    if disc is not None and disc.before is not None and disc.after is not None:
        if _indicio_fingerprint(code, disc.before) != _indicio_fingerprint(code, disc.after):
            return RepublicationVerdict(False, "huella_distinta")
    candidates_path = f"candidatos/{code}.geojson"
    candidates_changed = (
        candidates_path in by_path or f"{candidates_path}.procedencia.json" in by_path
    )
    found: list[RepublicationReason] = []
    for path, change in sorted(by_path.items()):
        reason: RepublicationReason | None
        if path == disc_path:
            reason = _check_discrepancies(code, path, change, sidecar=False)
        elif path == f"{disc_path}.procedencia.json":
            reason = _check_discrepancies(code, path, change, sidecar=True)
        elif path == candidates_path:
            reason = _check_candidates(code, path, change, no_approved_candidates, sidecar=False)
        elif path == f"{candidates_path}.procedencia.json":
            reason = _check_candidates(code, path, change, no_approved_candidates, sidecar=True)
        elif path == INDEX_PATH:
            reason = _check_index(code, change, candidates_changed)
        else:
            reason = _check_index_provenance(change)
        if reason is not None:
            found.append(reason)
    for reason in _PRIORITY:
        if reason in found:
            return RepublicationVerdict(False, reason)
    return RepublicationVerdict(True, None)


def _count(document: object, *keys: str) -> int:
    current = document
    for key in keys:
        if not isinstance(current, dict):
            return 0
        current = current.get(key)
    return current if isinstance(current, int) and not isinstance(current, bool) else 0


def count_published(
    municipality_code: str, files: Mapping[str, bytes | None]
) -> RepublicationCounts:
    """Recuentos de lo que dejarían los dos comandos, leídos de los ficheros ensayados."""
    code = _checked(municipality_code)

    def load(path: str) -> object:
        try:
            return _load(files.get(path))
        except PublicationInputError:
            return None

    sidecar = load(f"discrepancias/{code}.geojson.procedencia.json")
    candidates = load(f"candidatos/{code}.geojson")
    features = candidates.get("features") if isinstance(candidates, dict) else None
    return RepublicationCounts(
        reviewed=_count(sidecar, "revision_indicios", "recuento", "revisados"),
        unconfirmed=_count(sidecar, "revision_indicios", "recuento", "sin_confirmar"),
        informative=_count(sidecar, "indicios_informativos", "recuento"),
        field_marks=_count(sidecar, "revision_indicios", "recuento", "comprobados_en_campo"),
        stretches=len(features) if isinstance(features, list) else 0,
    )
