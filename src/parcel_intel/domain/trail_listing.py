"""Lista de las vías por municipio para «Las vías» (historia #1132, ADR 0182).

Lógica pura: qué vías salen en la página de cada municipio, en qué orden, con qué km y con qué
enlace al mapa. Falla cerrado ante cualquier incoherencia: nunca se publica una lista parcial.
Los mensajes de error no repiten ningún valor de los datos (ni nombres ni ids).
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE

FEATURED_TRAIL_IDS: Final = ("vp-2804303", "vp-2801301")
"""Vías destacadas arriba en `/vias/` como relatos: la Vereda de la Mesa y el Cordel de la Senda
Galiana. Sus entradillas son textos fijos de `domain/trail_listing_page.py`."""


INE_RE: Final = re.compile(r"^\d{5}$")
PIECE_ID_RE: Final = re.compile(r"^[0-9A-Z]{7}(?:,\d{1,2})?$")
"""Formas que admite el enlace del visor (`site/enlace.js`, `INE` y `TRAMO`): un enlace con otra
forma se ignoraría en el mapa, así que se rechaza aquí."""


@dataclass(frozen=True)
class PublishedTrailPiece:
    piece_id: str  # trozos[].id, p. ej. "2805203,1"
    municipality: str  # INE
    splinter: bool  # trozos[].astilla
    share: float  # trozos[].parte_del_tramo


@dataclass(frozen=True)
class PublishedTrailSummary:
    trail_id: str  # "vp-…"
    name: str
    kind: str  # tipo
    municipalities: tuple[str, ...]
    idem_length_m: float
    pieces: tuple[PublishedTrailPiece, ...]


@dataclass(frozen=True)
class TrailListingInput:
    trails: tuple[PublishedTrailSummary, ...]
    municipality_names: Mapping[str, str]  # INE -> nombre (indice.json)
    relato_trail_ids: frozenset[str]  # claves de relatos.json["vias"]


@dataclass(frozen=True)
class ListedTrail:
    trail_id: str
    name: str
    kind: str
    municipality_names: tuple[str, ...]
    km_text: str  # "14,1"
    has_relato: bool
    link_municipality: str
    link_piece_id: str


@dataclass(frozen=True)
class MunicipalityListing:
    ine: str
    name: str
    trails: tuple[ListedTrail, ...]  # orden alfabético


@dataclass(frozen=True)
class TrailListing:
    municipalities: tuple[MunicipalityListing, ...]  # orden por nombre, solo con vías
    featured: tuple[ListedTrail, ...]  # orden de FEATURED_TRAIL_IDS

    @property
    def trail_count(self) -> int:
        return len({t.trail_id for m in self.municipalities for t in m.trails})


class InvalidTrailListingError(Exception):
    """Los datos no permiten una lista completa. `location` y `detail` no repiten valores."""

    def __init__(self, location: str, detail: str) -> None:
        super().__init__(f"{location}: {detail}")
        self.location = location
        self.detail = detail


def sort_key(text: str) -> str:
    """Clave de orden sin tildes y en minúsculas; no depende de la configuración regional."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def km_text(length_m: float) -> str:
    return f"{length_m / 1000:.1f}".replace(".", ",")


def _check_text(location: str, field: str, text: str) -> None:
    if not text.strip():
        raise InvalidTrailListingError(location, f"campo {field}: vacío")
    if banned_words_in(text):
        raise InvalidTrailListingError(location, f"campo {field}: lleva una palabra vetada")
    if CADASTRAL_REFERENCE_RE.search(text):
        raise InvalidTrailListingError(
            location, f"campo {field}: algo con forma de referencia catastral"
        )


def _main_piece(
    trail: PublishedTrailSummary, location: str, municipality: str | None
) -> PublishedTrailPiece:
    """Trozo no astilla de la vía en `municipality` (o, con None, el de mayor parte del tramo).
    A igualdad, el primero en el orden de `vias.json`."""
    candidates = [
        p
        for p in trail.pieces
        if not p.splinter and (municipality is None or p.municipality == municipality)
    ]
    if not candidates:
        where = "en un municipio suyo" if municipality is not None else "en ningún municipio"
        raise InvalidTrailListingError(location, f"la vía no tiene trozo no astilla {where}")
    best = candidates[0]
    for piece in candidates[1:]:
        if piece.share > best.share:
            best = piece
    if not PIECE_ID_RE.match(best.piece_id):
        raise InvalidTrailListingError(location, "campo trozos[].id: forma no válida")
    return best


def _listed(
    trail: PublishedTrailSummary,
    location: str,
    names: Mapping[str, str],
    relatos: frozenset[str],
    piece: PublishedTrailPiece,
) -> ListedTrail:
    return ListedTrail(
        trail_id=trail.trail_id,
        name=trail.name,
        kind=trail.kind,
        municipality_names=tuple(names[m] for m in trail.municipalities),
        km_text=km_text(trail.idem_length_m),
        has_relato=trail.trail_id in relatos,
        link_municipality=piece.municipality,
        link_piece_id=piece.piece_id,
    )


def _order(trails: list[ListedTrail]) -> tuple[ListedTrail, ...]:
    return tuple(sorted(trails, key=lambda t: (sort_key(t.name), t.trail_id)))


def build_trail_listing(data: TrailListingInput) -> TrailListing:
    names = data.municipality_names
    for position, (ine, name) in enumerate(names.items()):
        location = f"indice.json: municipio en la posición {position}"
        if not INE_RE.match(ine):
            raise InvalidTrailListingError(location, "campo ine: forma no válida")
        _check_text(location, "nombre", name)
    by_id: dict[str, tuple[int, PublishedTrailSummary]] = {}
    per_municipality: dict[str, list[ListedTrail]] = {}
    for position, trail in enumerate(data.trails):
        location = f"vias.json: vía en la posición {position}"
        if trail.trail_id in by_id:
            raise InvalidTrailListingError(location, "campo id: repetido")
        by_id[trail.trail_id] = (position, trail)
        _check_text(location, "nombre", trail.name)
        _check_text(location, "tipo", trail.kind)
        if not trail.idem_length_m > 0:
            raise InvalidTrailListingError(location, "campo longitud_idem_m: no es positivo")
        if len(set(trail.municipalities)) != len(trail.municipalities):
            raise InvalidTrailListingError(location, "campo municipios: repetido")
        for ine in trail.municipalities:
            if ine not in names:
                raise InvalidTrailListingError(
                    location, "campo municipios: un municipio no está en indice.json"
                )
        for ine in trail.municipalities:
            piece = _main_piece(trail, location, ine)
            per_municipality.setdefault(ine, []).append(
                _listed(trail, location, names, data.relato_trail_ids, piece)
            )
    if not per_municipality:
        raise InvalidTrailListingError("vias.json", "ninguna vía tiene municipio")
    featured: list[ListedTrail] = []
    for featured_position, trail_id in enumerate(FEATURED_TRAIL_IDS):
        location = f"vía destacada {featured_position + 1}"
        found = by_id.get(trail_id)
        if found is None:
            raise InvalidTrailListingError(location, "no está en vias.json")
        position, trail = found
        if trail_id not in data.relato_trail_ids:
            raise InvalidTrailListingError(location, "no tiene relato en relatos.json")
        if not trail.municipalities:
            raise InvalidTrailListingError(location, "no tiene municipios")
        piece = _main_piece(trail, f"vias.json: vía en la posición {position}", None)
        if piece.municipality not in trail.municipalities:
            raise InvalidTrailListingError(
                location, "su trozo principal no es de un municipio suyo"
            )
        featured.append(_listed(trail, location, names, data.relato_trail_ids, piece))
    municipalities = [
        MunicipalityListing(ine=ine, name=names[ine], trails=_order(trails))
        for ine, trails in per_municipality.items()
    ]
    municipalities.sort(key=lambda m: (sort_key(m.name), m.ine))
    return TrailListing(municipalities=tuple(municipalities), featured=tuple(featured))
