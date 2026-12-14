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
# Mismo mundo con dos trozos retirados por #416 asociados a la pieza `2804302-2` (#784).
DESTINO_RETIRADOS = Path(__file__).parent / "paquetes_retirados"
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
            "--sin-retirados", "--municipio", INE,
        ]  # fmt: skip
        args = cli._build_parser().parse_args(argv)
        if args.func(args) != 0:
            raise SystemExit("paquete-franjas ha fallado")
        if destino.exists():
            shutil.rmtree(destino)
        shutil.copytree(salida, destino)


def generar_con_retirados(destino: Path = DESTINO_RETIRADOS) -> None:
    """Como `generar`, con `--retirados`/`--publicado` y dos trozos sintéticos en la pieza
    `2804302-2` (parcela en la franja media): `retirado/2804302-2/1` y `retirado/2804302-2/2`."""
    from parcel_intel.domain.withdrawn_pieces import WithdrawnPieceRecord
    from tests.strip_publication_support import published_of, withdrawn_of, write_withdrawn

    def trozo(x0: float, x1: float, reason: str) -> WithdrawnPieceRecord:
        return WithdrawnPieceRecord(
            via="vp-2804302",
            reason=reason,  # type: ignore[arg-type]
            length_m=x1 - x0,
            km=((x0 - 465000.0, x1 - 465000.0),),
            line=((x0, 4441010.0), (x1, 4441010.0)),
        )

    with tempfile.TemporaryDirectory() as tmp:
        world = make_world(Path(tmp))
        world.write_width(width_text(RESULTADOS))
        world.write_parcel_strip(parcel_strip_report({"2804301": 0.6, "2804302-2": 0.3}))
        write_withdrawn(
            world,
            (
                trozo(465350.0, 465450.0, "suelo_urbano"),
                trozo(465450.0, 465500.0, "zona_edificada"),
            ),
        )
        salida = world.root / "paquetes"
        argv = [
            "paquete-franjas", "--curated", str(world.curated), "--revisoras", str(world.roster),
            "--capas", str(world.derived), "--estrechamiento", str(world.width),
            "--parcela-franja", str(world.parcel_strip), "--salida", str(salida),
            "--retirados", str(withdrawn_of(world)), "--publicado", str(published_of(world)),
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
    generar_con_retirados()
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
