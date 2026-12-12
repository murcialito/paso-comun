"""Mundo sintético de la publicación de indicios de franja (historia #538).

Parte del mundo de la revisión (#534, `tests/strip_review_support.py`) y añade a la capa
derivada de vías pecuarias el nombre del municipio (lo exige la publicación, como en #84).
Todo sintético: ninguna geometría, referencia ni uso SIGPAC es real.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.withdrawn_pieces_files import JsonWithdrawnPiecesSink
from parcel_intel.cli import main as cli
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD
from parcel_intel.domain.withdrawn_pieces import MunicipalWithdrawnPieces, WithdrawnPieceRecord
from tests.strip_review_support import (
    INE,
    OCCUPATION,
    PIECES,
    WIDTH,
    World,
    current_fingerprints,
    layer_text,
    make_world,
    review_entry,
    width_text,
)

MUNICIPALITY_NAME = "Colmenar de Oreja"
ALL_WIDTH: dict[str, tuple[str, float | None, float | None]] = {
    "2804301": ("indicio", 0.2, 0.48),
    "2804302-1": ("indicio", 0.004, 0.79),
    "2804302-2": ("indicio", 0.125, 0.3),
    "2804303": ("indicio", 0.1, 0.64),
}
"""Las cuatro piezas `via` con indicio de estrechamiento (caso no trivial de CA11)."""

__all__ = [
    "ALL_WIDTH",
    "INE",
    "MUNICIPALITY_NAME",
    "OCCUPATION",
    "PIECES",
    "WIDTH",
    "World",
    "approve",
    "make_publication_world",
    "published_of",
    "run",
    "site_of",
    "withdrawn_of",
    "write_withdrawn",
    "width_text",
]


def publication_layer_text() -> str:
    collection = json.loads(layer_text())
    collection["properties"]["nombre_municipio"] = MUNICIPALITY_NAME
    return json.dumps(collection)


def make_publication_world(tmp_path: Path, width: dict[str, Any] | None = None) -> World:
    world = make_world(tmp_path)
    world.write_layer(publication_layer_text())
    if width is not None:
        world.write_width(width_text(width))
    return world


def site_of(world: World) -> Path:
    return world.root / "site" / "datos"


def withdrawn_of(world: World) -> Path:
    """Directorio del fichero interno de trozos retirados (#772)."""
    return world.root / "retirados"


def published_of(world: World) -> Path:
    """Raíz de las capas ya publicadas que lee `publicar-franja --publicado` (#772); distinta de
    la salida para no crear `site_of(world)` antes de tiempo."""
    return world.root / "publicado"


def write_published_discrepancies(world: World, municipality: str = INE) -> None:
    """Colección `discrepancias` publicada sin ningún tramo (su huella es la de la lista vacía)."""
    directory = published_of(world) / "discrepancias"
    directory.mkdir(parents=True, exist_ok=True)
    document = {
        "type": "FeatureCollection",
        "properties": {
            "municipio": municipality,
            "formato": "indicios_por_tramo@1",
            "nombre_municipio": MUNICIPALITY_NAME,
        },
        "features": [],
    }
    (directory / f"{municipality}.geojson").write_text(json.dumps(document), encoding="utf-8")


def write_withdrawn(
    world: World,
    pieces: tuple[WithdrawnPieceRecord, ...] = (),
    *,
    method: str = WITHDRAWAL_METHOD,
    fingerprint: str | None = None,
    municipality: str = INE,
) -> None:
    """Deja coherentes la colección publicada (vacía) y el fichero de trozos retirados con los
    `pieces` dados; `method` o `fingerprint` los rompen a propósito."""
    write_published_discrepancies(world, municipality)
    JsonWithdrawnPiecesSink(withdrawn_of(world)).write(
        [
            MunicipalWithdrawnPieces(
                municipality_code=municipality,
                method=method,
                publication_fingerprint=fingerprint or publication_fingerprint(()),
                pieces=pieces,
            )
        ]
    )


def approve(
    world: World,
    reviewer: str,
    signal: str,
    piece: str,
    at: str = "2026-12-03T10:00:00+01:00",
) -> dict[str, Any]:
    fingerprint = current_fingerprints(world)[(signal, piece)]
    return review_entry(signal, piece, "aprobado", reviewer, at, fingerprint=fingerprint)


def run(
    world: World,
    capsys: pytest.CaptureFixture[str],
    *extra: str,
    municipio: bool = True,
    withdrawn: bool = True,
) -> tuple[int, str, str]:
    """`withdrawn`: deja antes un fichero de trozos retirados vacío y coherente (#772); con
    `False` no escribe nada y el test se ocupa de los ficheros."""
    if withdrawn and not (withdrawn_of(world) / f"{INE}.json").exists():
        write_withdrawn(world)
    argv = [
        "publicar-franja",
        "--retirados",
        str(withdrawn_of(world)),
        "--publicado",
        str(published_of(world)),
        "--curated",
        str(world.curated),
        "--revisoras",
        str(world.roster),
        "--capas",
        str(world.derived),
        "--estrechamiento",
        str(world.width),
        "--ocupacion",
        str(world.occupation),
        "--parcela-franja",
        str(world.parcel_strip),
        "--salida",
        str(site_of(world)),
    ]
    if municipio:
        argv += ["--municipio", INE]
    args = cli._build_parser().parse_args([*argv, *extra])
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err
