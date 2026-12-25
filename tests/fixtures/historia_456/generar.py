"""Oráculo de CA9 de la historia #456: lo que publica `publicar-candidatos` (bytes).

`publish_candidates(salida, trabajo)` publica dos casos con el productor real y entradas
SINTÉTICAS ya versionadas (nada de red):

- `base/`: la fixture de #170/#172/#315 (`tests/fixtures/candidatos_publicar/`), con sus
  capas, revisión, medición y manifiesto;
- `idem/`: el caso de dos ventanas con imágenes de la IDEM (1975 y 1991, con `aviso_fuente`)
  de #208 (`generar_idem.py`).

Los ficheros versionados en `esperado/` se generaron con este mismo módulo sobre el código
de `main` ANTES de #456 (commit 22133d6), así:

    git worktree add /tmp/main 22133d6
    PYTHONPATH=/tmp/main/src:/tmp/main uv run --no-sync python -m \
        tests.fixtures.historia_456.generar tests/fixtures/historia_456/esperado

(desde la raíz de este repo, con este fichero copiado en el árbol de `/tmp/main`). El test de
CA9 los regenera con el código actual y compara byte a byte.

Historia #542 (ADR 0102): el criterio de discrepancia pasó a `discrepancia_trazados@2` y la
etiqueta de la tabla de convergencia pasa sola a «discrepancia_trazados v2». Se regeneraron
con el código de la rama (`... generar tests/fixtures/historia_456/esperado`); el único cambio
es esa etiqueta, la serialización de las ventanas no cambia. Lo mismo con la historia #703
(ADR 0126): `discrepancia_trazados@3`, etiqueta «discrepancia_trazados v3», y con la #846
(ADR 0147): `discrepancia_trazados@5`, etiqueta «discrepancia_trazados v5».
"""

import shutil
import sys
import tempfile
from pathlib import Path

from parcel_intel.adapters.comparison_files import (
    JsonComparisonManifestReader,
    JsonComparisonSeriesWriter,
)
from parcel_intel.cli import main
from tests.fixtures.candidatos_publicar import generar, generar_idem
from tests.series_support import derive_series

INE = "28043"
FILES = (f"candidatos/{INE}.geojson", f"candidatos/{INE}.geojson.procedencia.json")


def _run(args: list[str]) -> None:
    parsed = main._build_parser().parse_args(args)
    code = parsed.func(parsed)
    assert code == 0, f"publicar-candidatos salió con {code}"


def publish_candidates(salida: Path, trabajo: Path) -> None:
    """Publica los dos casos y deja solo los dos ficheros de cada uno en `salida/<caso>/`."""
    site = trabajo / "site_base"
    # #879: el v3 sintético derivado del v2 (la fixture no pide la serie completa).
    manifest = JsonComparisonManifestReader(generar.DIRECTORY / "comparacion").get_manifest(INE)
    assert manifest is not None
    JsonComparisonSeriesWriter(trabajo / "serie_base").write(derive_series(manifest))
    _run(
        [
            "publicar-candidatos",
            "--municipio",
            INE,
            "--medicion",
            str(generar.DIRECTORY / "medicion.json"),
            "--entrada",
            str(generar.DIRECTORY / "candidatos"),
            "--curated",
            str(generar.DIRECTORY / "curated"),
            "--comparacion",
            str(generar.DIRECTORY / "comparacion"),
            "--serie",
            str(trabajo / "serie_base"),
            "--salida",
            str(site),
            "--capas",
            str(generar.DIRECTORY / "capas"),
            "--curated-historico",
            str(trabajo / "sin_curated_historico"),
            "--cache-historico",
            str(trabajo / "sin_cache_historico"),
        ]
    )
    idem_base = generar_idem.write_inputs(trabajo / "entradas_idem")
    idem_site = trabajo / "site_idem"
    _run(generar_idem.publish_args(idem_base, idem_site))
    for case, source in (("base", site), ("idem", idem_site)):
        for name in FILES:
            target = salida / case / Path(name).name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, target)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        publish_candidates(Path(sys.argv[1]), Path(work))
