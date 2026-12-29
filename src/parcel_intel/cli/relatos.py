"""`publicar-relatos` (historia #1111, ADR 0180): sin red, sin LLM y sin `data/`."""

import argparse
import sys
from pathlib import Path

from parcel_intel.adapters.curated_relatos.files import CuratedRelatoFiles
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.relatos_sink import RelatosJsonSink
from parcel_intel.adapters.published_layers.vias_ids import PublishedTrailIdsFile
from parcel_intel.application.publish_relatos import PublishRelatosUseCase
from parcel_intel.domain.relato import InvalidRelatoError
from parcel_intel.ports.relatos import RelatoFileError


def _publicar_relatos(args: argparse.Namespace) -> int:
    use_case = PublishRelatosUseCase(
        CuratedRelatoFiles(args.curated_relatos),
        PublishedTrailIdsFile(args.vias),
        RelatosJsonSink(args.out),
    )
    try:
        result = use_case.execute()
    except (RelatoFileError, InvalidRelatoError) as error:
        print(
            f"ERROR: relatos: {error.location}: {error.detail}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (PublishedLayerError, OSError) as error:
        motive = "no se puede escribir" if isinstance(error, OSError) else str(error)
        print(f"ERROR: relatos: {args.out}: {motive}; no se ha publicado nada", file=sys.stderr)
        return 1
    published = result.published
    network = "sí" if published.network else "no"
    total = published.trail_count + int(published.network)
    print(f"publicados: {total} (red: {network}, vías: {published.trail_count})")
    for key in result.unmarked:
        print(f"sin marca vigente: {key}")
    return 0


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "publicar-relatos",
        help="Publicar en site/datos/relatos.json los relatos de curated/relatos/ con marca "
        "vigente (historia #1111, ADR 0180). Sin red y determinista",
    )
    parser.add_argument("--curated-relatos", type=Path, default=Path("curated/relatos"))
    parser.add_argument("--vias", type=Path, default=Path("site/datos/vias.json"))
    parser.add_argument("--out", type=Path, default=Path("site/datos"))
    parser.set_defaults(func=_publicar_relatos)
