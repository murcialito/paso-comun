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
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Final

from parcel_intel.domain.indicio_images import INDICIO_IMAGES_WARNING
from parcel_intel.domain.indicio_package import REVIEW_OUTPUT_KEYS
from parcel_intel.domain.indicio_public_review_texts import INDICIO_IMAGES_WARNING_REVIEWED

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
        "validacion/medicion.json",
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
    """Solo la entrada del municipio y sin las capas que dependen de las decisiones."""
    result = dict(document)
    municipalities = result.get("municipios")
    if isinstance(municipalities, list):
        own: list[object] = []
        for item in municipalities:
            if isinstance(item, dict) and item.get("ine") == municipality_code:
                layers = item.get("capas")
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
