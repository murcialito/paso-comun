"""Mundo sintético de la revisión de indicios de franja (historia #534).

Escribe, en un directorio temporal, la capa derivada de vías pecuarias y los ficheros
internos de estrechamiento (#243) y ocupación (#241) de un municipio, y deja leer y escribir
revisiones humanas. Todo sintético: ninguna geometría, referencia ni uso SIGPAC es real.

Caso no trivial (lección de 0001–0002, CA10): la misma vía en dos piezas (`2804302-1`,
`2804302-2`), una pieza multipolígono (`2804303`), las dos señales sobre la misma pieza
(`2804301`) y un anejo (`2804304`) que no es revisable.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from parcel_intel.adapters.parcel_strip_files import GeoJsonParcelStripWriter
from parcel_intel.application.list_strip_reviews import ListStripReviewsUseCase
from parcel_intel.domain.parcel_strip import MunicipalParcelStripReport
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import StripIndicio, strip_fingerprint

INE = "28043"
PARCEL: StripSignalName = "parcela_en_franja"
WIDTH: StripSignalName = "estrechamiento_via_pecuaria"
OCCUPATION: StripSignalName = "ocupacion_franja_sigpac"
CRS = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}}


def _ring(x: float, y: float, w: float = 200.0, h: float = 20.0) -> list[list[float]]:
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]


# id → (CD_VP, nombre, DS_TIPO, geometría)
PIECES: dict[str, tuple[str, str, str, dict[str, Any]]] = {
    "2804301": (
        "2804301",
        "Vereda de la Sierra",
        "Vereda",
        {"type": "Polygon", "coordinates": [_ring(465000.0, 4440000.0)]},
    ),
    "2804302-1": (
        "2804302",
        "Cañada Real Alta (tramo 1)",
        "Cañada",
        {"type": "Polygon", "coordinates": [_ring(465000.0, 4441000.0)]},
    ),
    "2804302-2": (
        "2804302",
        "Cañada Real Alta (tramo 2)",
        "Cañada",
        {"type": "Polygon", "coordinates": [_ring(465300.0, 4441000.0)]},
    ),
    "2804303": (
        "2804303",
        "Colada del Arroyo",
        "Colada",
        {
            "type": "MultiPolygon",
            "coordinates": [[_ring(465000.0, 4442000.0)], [_ring(465400.0, 4442000.0)]],
        },
    ),
    "2804304": (
        "2804304",
        "Abrevadero del Pozo",
        "Abrevadero",
        {"type": "Polygon", "coordinates": [_ring(465000.0, 4443000.0)]},
    ),
}
VIA_IDS = ("2804301", "2804302-1", "2804302-2", "2804303")

PROVENANCE = {
    "fuente": "Fuente sintética",
    "url": "https://example.invalid/fuente",
    "fecha_descarga": "2026-12-01",
    "licencia": "licencia sintética",
    "redistribucion": "solo_uso_interno",
}
SIGPAC_PROVENANCE = {**PROVENANCE, "version": "2026", "sha256": "ab" * 32}


def layer_text(pieces: dict[str, tuple[str, str, str, dict[str, Any]]] = PIECES) -> str:
    features = []
    for piece_id, (code, name, kind, geometry) in pieces.items():
        features.append(
            {
                "type": "Feature",
                "id": piece_id,
                "geometry": geometry,
                "properties": {
                    "codigo_via": code,
                    "nombre": name,
                    "tipo": kind,
                    "papel": "anejo" if kind == "Abrevadero" else "via",
                    "municipio_tramo": INE,
                },
            }
        )
    collection = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "fuente": "via_pecuaria_oficial",
            "municipio": INE,
            "procedencia": {**PROVENANCE, "redistribucion": "publicable"},
        },
        "features": features,
    }
    return json.dumps(collection)


def width_text(
    results: dict[str, tuple[str, float | None, float | None]],
    municipality: str = INE,
    method: str = "estrechamiento_via_pecuaria@2",
) -> str:
    """`results`: pieza → (resultado, ratio, confianza numérica)."""
    features = []
    for piece_id, (outcome, ratio, confidence) in results.items():
        code, name, _, geometry = PIECES[piece_id]
        features.append(
            {
                "type": "Feature",
                "id": piece_id,
                "geometry": geometry,
                "properties": {
                    "codigo_via": code,
                    "nombre": name,
                    "resultado": outcome,
                    "ratio": ratio,
                    "confianza": confidence,
                    "motivo": "sin datos de la tesela" if outcome == "sin_datos" else None,
                    "evidencia": (
                        {
                            "tipo_via": "Vereda",
                            "anchura_oficial_m": 10.0,
                            "anchura_catastral_m": 2.0,
                            "parcelas_de_camino": 1,
                        }
                        if outcome == "indicio"
                        else None
                    ),
                },
            }
        )
    collection = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "municipio": municipality,
            "metodo": method,
            "procedencia_vias": [PROVENANCE],
            "procedencia_catastro": [PROVENANCE],
            "aviso": "Indicio a verificar; fichero interno.",
        },
        "features": features,
    }
    return json.dumps(collection)


def occupation_text(
    results: dict[str, tuple[float, str]],
    municipality: str = INE,
    method: str = "ocupacion_franja_sigpac@1",
) -> str:
    """`results`: pieza → (fracción agrícola, banda de confianza). Solo indicios."""
    features = []
    for piece_id, (fraction, band) in results.items():
        code, name, _, geometry = PIECES[piece_id]
        features.append(
            {
                "type": "Feature",
                "id": piece_id,
                "geometry": geometry,
                "properties": {
                    "senal": OCCUPATION,
                    "codigo_via": code,
                    "nombre": name,
                    "fraccion_agricola": fraction,
                    "usos": [{"codigo": "TA", "fraccion": fraction}],
                    "fraccion_no_agricola": 0.0,
                    "fraccion_sin_clasificar": 0.0,
                    "fraccion_sin_recinto": round(1 - fraction, 3),
                    "confianza": band,
                    "texto": "Indicio a verificar.",
                },
            }
        )
    collection = {
        "type": "FeatureCollection",
        "crs": CRS,
        "properties": {
            "municipio": municipality,
            "metodo": method,
            "umbrales": {
                "indicio": 0.5,
                "confianza_alta": 0.8,
                "confianza_media": 0.65,
                "area_minima_m2": 500.0,
            },
            "procedencia_vias": [PROVENANCE],
            "procedencia_sigpac": SIGPAC_PROVENANCE,
            "resumen": {
                "piezas": len(features),
                "indicio": len(features),
                "sin_indicio": 0,
                "no_evaluable": 0,
                "alta": 0,
                "media": 0,
                "baja": 0,
                "histograma": [0] * 10,
            },
            "redistribucion": "solo_uso_interno",
            "aviso": "Indicio a verificar; fichero interno.",
        },
        "features": features,
    }
    return json.dumps(collection)


# Estrechamiento: indicio en 2804301 (confianza 0,6 → «alta»? ver confidence_level) y en la
# multipolígono; una pieza sin indicio, otra sin parcela de camino. Ocupación: indicios en
# 2804301 (la misma pieza que el estrechamiento) y en 2804302-1.
DEFAULT_WIDTH: dict[str, tuple[str, float | None, float | None]] = {
    "2804301": ("indicio", 0.2, 0.48),
    "2804302-1": ("sin_indicio", 0.9, None),
    "2804302-2": ("sin_parcela_camino", None, None),
    "2804303": ("indicio", 0.1, 0.64),
}
DEFAULT_OCCUPATION: dict[str, tuple[float, str]] = {
    "2804301": (0.75, "media"),
    "2804302-1": (0.9, "alta"),
}


@dataclass(frozen=True)
class World:
    root: Path
    derived: Path
    width: Path
    occupation: Path
    parcel_strip: Path
    curated: Path
    roster: Path

    def write_width(self, text: str, municipality: str = INE) -> None:
        self.width.mkdir(parents=True, exist_ok=True)
        (self.width / f"{municipality}.geojson").write_text(text, encoding="utf-8")

    def write_occupation(self, text: str, municipality: str = INE) -> None:
        self.occupation.mkdir(parents=True, exist_ok=True)
        (self.occupation / f"{municipality}.geojson").write_text(text, encoding="utf-8")

    def write_parcel_strip(self, report: MunicipalParcelStripReport) -> None:
        """Escribe el fichero interno de #443 con el escritor real (#446)."""
        GeoJsonParcelStripWriter(self.parcel_strip).write(report)

    def write_layer(self, text: str, municipality: str = INE) -> None:
        directory = self.derived / "vias_pecuarias"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{municipality}.geojson").write_text(text, encoding="utf-8")

    def write_roster(self, reviewers: list[str], since: str = "2026-12-01") -> None:
        self.roster.parent.mkdir(parents=True, exist_ok=True)
        self.roster.write_text(
            json.dumps({"revisoras": reviewers, "vigente_desde": since}), encoding="utf-8"
        )

    def write_reviews(
        self, reviewer: str, reviews: list[dict[str, Any]], municipality: str = INE
    ) -> Path:
        directory = self.curated / municipality / "revisiones"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{reviewer}.json"
        path.write_text(
            json.dumps({"municipio": municipality, "revisiones": reviews}), encoding="utf-8"
        )
        return path

    def fingerprints(self) -> dict[tuple[str, str], str]:
        """Huellas actuales por (señal, pieza), tal como las lista el caso de uso."""
        return current_fingerprints(self)


def make_world(tmp_path: Path, build: Callable[[World], None] | None = None) -> World:
    world = World(
        root=tmp_path,
        derived=tmp_path / "derived",
        width=tmp_path / "estrechamiento",
        occupation=tmp_path / "ocupacion",
        parcel_strip=tmp_path / "parcela_franja",
        curated=tmp_path / "curated" / "franjas",
        roster=tmp_path / "curated" / "candidatos" / "revisoras.json",
    )
    world.write_layer(layer_text())
    world.write_width(width_text(DEFAULT_WIDTH))
    world.write_occupation(occupation_text(DEFAULT_OCCUPATION))
    if build is not None:
        build(world)
    return world


def review_entry(
    signal: str,
    piece: str,
    decision: str,
    reviewer: str,
    at: str = "2026-12-03T10:00:00+01:00",
    fingerprint: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "senal": signal,
        "pieza": piece,
        "review": decision,
        "reviewed_by": reviewer,
        "reviewed_at": at,
    }
    if fingerprint is not None:
        entry["huella_sha256"] = fingerprint
    if note is not None:
        entry["review_note"] = note
    return entry


def use_case(world: World) -> ListStripReviewsUseCase:
    from parcel_intel.cli.main import build_strip_review_use_case

    return build_strip_review_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
    )


def current_fingerprints(world: World) -> dict[tuple[str, str], str]:
    listing = use_case(world).execute([INE])[0]
    assert listing.state is not None, listing.error
    return {(i.indicio.signal, i.indicio.piece_id): i.fingerprint for i in listing.state.indicios}


def indicio_of(world: World, signal: str, piece: str) -> StripIndicio:
    listing = use_case(world).execute([INE])[0]
    assert listing.state is not None, listing.error
    for item in listing.state.indicios:
        if (item.indicio.signal, item.indicio.piece_id) == (signal, piece):
            assert strip_fingerprint(item.indicio) == item.fingerprint
            return item.indicio
    raise AssertionError("indicio no encontrado")


def parcel_strip_report(fractions: dict[str, float]) -> MunicipalParcelStripReport:
    """Informe de #443 con las piezas de tipo vía de `PIECES`: las de `fractions` salen con
    indicio (núcleo = esa fracción de 10 000 m²) y el resto, sin indicio. Sintético (#446)."""
    from parcel_intel.domain.geometry import Geometry
    from parcel_intel.domain.parcel_strip import (
        PARCEL_STRIP_METHOD,
        STRIP_SOURCE_IDEM,
        ParcelStripCover,
        PieceParcelStripResult,
        assess_parcel_strip,
    )
    from tests.cut_signal_support import CADASTRE
    from tests.parcel_strip_support import IDEM

    pieces = []
    for piece_id in VIA_IDS:
        code, name, _, geometry = PIECES[piece_id]
        polygons = (
            geometry["coordinates"]
            if geometry["type"] == "MultiPolygon"
            else [geometry["coordinates"]]
        )
        rings = tuple(tuple((x, y) for x, y in ring) for polygon in polygons for ring in polygon)
        core = round(fractions.get(piece_id, 0.0) * 10000)
        cover = ParcelStripCover(10000, 10000 - core, core, 0, core, core, 1 if core else 0)
        pieces.append(
            PieceParcelStripResult(
                piece_id, code, name, Geometry(rings, 25830), assess_parcel_strip(cover)
            )
        )
    return MunicipalParcelStripReport(
        INE, "evaluado", PARCEL_STRIP_METHOD, STRIP_SOURCE_IDEM, (IDEM,), (CADASTRE,), tuple(pieces)
    )
