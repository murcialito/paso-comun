"""Lectura y escritura de los metadatos del sitio en `site/` (historia #1134, ADR 0183)."""

import os
from collections.abc import Mapping
from html.parser import HTMLParser
from pathlib import Path

from pydantic import BaseModel, ValidationError

from parcel_intel.domain.site_metadata import CoveredMunicipality, SiteMetadataInput, SitePage
from parcel_intel.ports.site_metadata import SiteMetadataFileError


class _Municipality(BaseModel):
    ine: str
    nombre: str


class _Index(BaseModel):
    municipios: list[_Municipality]


class _Robots(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_head = False
        self.noindex = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "head":
            self.in_head = True
        values = {key: (value or "") for key, value in attrs}
        if self.in_head and tag == "meta" and values.get("name", "").lower() == "robots":
            self.noindex = self.noindex or "noindex" in values.get("content", "").lower()

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self.in_head = False


class PublishedSiteFiles:
    def __init__(self, site: Path) -> None:
        self._site = site

    def load(self) -> SiteMetadataInput:
        text = self._read("datos/indice.json", "indice.json")
        try:
            index = _Index.model_validate_json(text)
        except ValidationError:
            raise SiteMetadataFileError("indice.json", "no tiene el formato esperado") from None
        return SiteMetadataInput(
            municipalities=tuple(
                CoveredMunicipality(ine=m.ine, name=m.nombre) for m in index.municipios
            ),
            pages=self._pages(),
            index_html=self._read("index.html", "index.html"),
        )

    def _read(self, relative: str, location: str) -> str:
        try:
            # Bytes decodificados a mano: sin traducir finales de línea (CA9).
            return (self._site / relative).read_bytes().decode("utf-8")
        except FileNotFoundError:
            raise SiteMetadataFileError(location, "falta") from None
        except (OSError, UnicodeDecodeError):
            raise SiteMetadataFileError(location, "no se puede leer") from None

    def _pages(self) -> tuple[SitePage, ...]:
        pages: list[SitePage] = []
        for path in sorted(self._site.rglob("*.html")):
            relative = path.relative_to(self._site).as_posix()
            if relative.startswith("vendor/"):
                continue
            parser = _Robots()
            parser.feed(self._read(relative, "páginas del sitio"))
            parser.close()
            pages.append(SitePage(path=relative, noindex=parser.noindex))
        return tuple(pages)


class SiteRootFiles:
    def __init__(self, site: Path) -> None:
        self._site = site

    def write_all(self, files: Mapping[str, str]) -> None:
        """Primero todos los temporales y después los reemplazos: un fallo al escribir no
        cambia ningún fichero."""
        written: list[tuple[Path, Path]] = []
        try:
            for name, content in files.items():
                temporary = self._site / f".{name}.tmp"
                written.append((temporary, self._site / name))
                temporary.write_bytes(content.encode("utf-8"))
            for temporary, target in written:
                os.replace(temporary, target)
        finally:
            for temporary, _ in written:
                if not temporary.is_dir():
                    temporary.unlink(missing_ok=True)
