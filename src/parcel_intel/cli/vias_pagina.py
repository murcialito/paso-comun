"""`publicar-pagina-vias` (historia #1132, ADR 0182): sin red, sin LLM y sin `data/`."""

import argparse
import sys
from pathlib import Path

from parcel_intel.adapters.published_layers.trail_listing_pages import StaticPageDirectory
from parcel_intel.adapters.published_layers.trail_listing_source import (
    PublishedTrailListingFiles,
)
from parcel_intel.application.publish_trail_listing import PublishTrailListingUseCase
from parcel_intel.domain.trail_listing import InvalidTrailListingError
from parcel_intel.ports.trail_listing import TrailListingFileError

COMMAND = "publicar-pagina-vias"


def _publicar_pagina_vias(args: argparse.Namespace) -> int:
    use_case = PublishTrailListingUseCase(
        PublishedTrailListingFiles(args.datos), StaticPageDirectory(args.salida)
    )
    try:
        result = use_case.execute()
    except (TrailListingFileError, InvalidTrailListingError) as error:
        print(
            f"ERROR: pagina-vias: {error.location}: {error.detail}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError):
        print(
            f"ERROR: pagina-vias: {args.salida}: no se puede escribir; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    pages = len(result.pages)
    print(
        f"publicadas: {pages} páginas (municipios: {result.municipality_count}, "
        f"vías: {result.trail_count})"
    )
    return 0


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        COMMAND,
        help="Publicar en site/vias/ «Las vías» por municipio desde vias.json, indice.json y "
        "relatos.json de site/datos/ (historia #1132, ADR 0182). Sin red y determinista",
    )
    parser.add_argument("--datos", type=Path, default=Path("site/datos"))
    parser.add_argument("--salida", type=Path, default=Path("site/vias"))
    parser.set_defaults(func=_publicar_pagina_vias)
