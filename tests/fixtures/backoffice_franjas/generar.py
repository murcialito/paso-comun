"""Genera los paquetes de franjas SINTÉTICOS de la fixture (historia #774) con el código real.

Uso, desde la raíz: `uv run python -m tests.fixtures.backoffice_franjas.generar`. Reescribe
`tests/fixtures/backoffice_franjas/paquetes/28043/` con `paquete-franjas` sobre el mundo
sintético de `tests/strip_review_support.py` (nada es real). Los tests de Node la leen.
"""

import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from parcel_intel.cli import main as cli
from tests.strip_review_support import INE, WIDTH, make_world, parcel_strip_report, width_text

if TYPE_CHECKING:
    from parcel_intel.domain.public_card import TextValidation

DESTINO = Path(__file__).parent / "paquetes"
RESULTADOS: dict[str, tuple[str, float | None, float | None]] = {
    "2804301": ("indicio", 0.2, 0.79),
    "2804302-1": ("indicio", 0.5, 0.48),
    "2804302-2": ("sin_indicio", 0.9, None),
    "2804303": ("indicio", 0.1, 0.1),
}


def generar(destino: Path = DESTINO) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        world = make_world(Path(tmp))
        world.write_width(width_text(RESULTADOS))
        world.write_parcel_strip(parcel_strip_report({"2804301": 0.6, "2804302-2": 0.3}))
        salida = world.root / "paquetes"
        argv = [
            "paquete-franjas", "--curated", str(world.curated), "--revisoras", str(world.roster),
            "--capas", str(world.derived), "--estrechamiento", str(world.width),
            "--parcela-franja", str(world.parcel_strip), "--salida", str(salida),
            "--municipio", INE,
        ]  # fmt: skip
        args = cli._build_parser().parse_args(argv)
        if args.func(args) != 0:
            raise SystemExit("paquete-franjas ha fallado")
        if destino.exists():
            shutil.rmtree(destino)
        shutil.copytree(salida, destino)


if __name__ == "__main__":
    generar()
    print(f"{INE} ({WIDTH}): escrito en {DESTINO}")


def approved_mark() -> "TextValidation":
    """Una marca de validación de los textos de las franjas (#774) con la huella vigente, solo para
    los tests que arman franjas; la marca real la pone el fundador."""
    from datetime import date

    from parcel_intel.domain.public_card import TextValidation
    from parcel_intel.domain.strip_review_texts import compute_strip_review_text_hash

    return TextValidation(
        validated_by_founder=date(2026, 12, 12),
        validation_url="https://github.com/murcialito/paso-comun/issues/774#issuecomment-0",
        text_hash=compute_strip_review_text_hash(),
    )
