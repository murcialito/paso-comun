"""`publicar-metadatos-sitio` (historia #1134, ADR 0183): sin red, sin LLM y sin `data/`."""

import argparse
import sys
from pathlib import Path

from parcel_intel.adapters.published_layers.site_metadata_files import (
    PublishedSiteFiles,
    SiteRootFiles,
)
from parcel_intel.application.publish_site_metadata import PublishSiteMetadataUseCase
from parcel_intel.domain.site_metadata import InvalidSiteMetadataError
from parcel_intel.ports.site_metadata import SiteMetadataFileError

COMMAND = "publicar-metadatos-sitio"


def _publicar_metadatos_sitio(args: argparse.Namespace) -> int:
    use_case = PublishSiteMetadataUseCase(PublishedSiteFiles(args.sitio), SiteRootFiles(args.sitio))
    try:
        result = use_case.execute()
    except (SiteMetadataFileError, InvalidSiteMetadataError) as error:
        print(
            f"ERROR: metadatos-sitio: {error.location}: {error.detail}; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError):
        print(
            f"ERROR: metadatos-sitio: {args.sitio}: no se puede escribir; no se ha publicado nada",
            file=sys.stderr,
        )
        return 1
    print(
        "publicados: sitemap.xml, llms.txt e index.html "
        f"(municipios: {result.municipality_count}, páginas en el sitemap: {result.page_count})"
    )
    return 0


def register(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        COMMAND,
        help="Publicar sitemap.xml, llms.txt y los metadatos de la portada desde "
        "site/datos/indice.json y el árbol de site/ (historia #1134, ADR 0183). Sin red y "
        "determinista",
    )
    parser.add_argument("--sitio", type=Path, default=Path("site"))
    parser.set_defaults(func=_publicar_metadatos_sitio)
