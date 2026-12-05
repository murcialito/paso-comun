"""Mundo sintético de la publicación de indicios de franja (historia #538).

Parte del mundo de la revisión (#534, `tests/strip_review_support.py`) y añade a la capa
derivada de vías pecuarias el nombre del municipio (lo exige la publicación, como en #84).
Todo sintético: ninguna geometría, referencia ni uso SIGPAC es real.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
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
    "run",
    "site_of",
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
    world: World, capsys: pytest.CaptureFixture[str], *extra: str, municipio: bool = True
) -> tuple[int, str, str]:
    argv = [
        "publicar-franja",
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
