"""Fixtures SINTÉTICAS de la ficha del candidato del backoffice (historia #394). Nada es real.

Son paquetes `paquete@1` y su índice producidos por el **código real** de `paquete-evidencia`
(`BuildEvidencePackagesUseCase` de #393, con los adapters de la composición) sobre la fixture
sintética de #393 (`tests/fixtures/backoffice/`), lección de #427. Regenerar con:

    uv run python -m tests.fixtures.backoffice_ficha.generar

Dos conjuntos, cada uno en `<conjunto>/28043/`:

- `completa`: todos los bloques que `paquete@1` admite con datos salen `con_datos` (todos salvo
  `parcelas_camino.historia` y `hojas_renovacion`). Lo que la fixture de #393 no trae se añade en
  un directorio temporal: observaciones por vuelo del candidato `dos_partes` (intervalo de
  desaparición) y la anchura legal casada de todas las vías (ayudante `legal_width_match`).
  Incluye el candidato multiparte (`dos_partes`) y el de zona omitida (`catastro`).
- `faltan`: sin comparación, medición, prioridad, discrepancias, capas ni publicado: todos los
  bloques salen `sin_datos` con el motivo que pone el productor.

Un test compara lo versionado con lo que genera este módulo; otro pasa
`package_document_problems` a cada fichero.
"""

import json
import shutil
import tempfile
from pathlib import Path

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.domain.disappearance import comparison_series, vintage_label
from parcel_intel.domain.orthophoto import HistoricalVintage
from tests.fixtures.backoffice import generar as base
from tests.fixtures.backoffice.ayudantes import FakeLegalWidths, legal_width_match, use_case

DIRECTORY = Path(__file__).resolve().parent
INE = base.INE
SETS = ("completa", "faltan")

TRAIL_CODES = ("VP-BO-1", "VP-BO-U", "VP-BO-3", "VP-BO-4", "VP-BO-LEJOS")
"""`CD_VP` sintéticos de las vías de `tests/fixtures/backoffice/capas/vias_pecuarias/`."""

OBSERVED = "dos_partes"
REVIEWER = "revisora-sintetica"
REVIEWED_AT = "2026-11-28T10:00:00+01:00"
STATES: tuple[tuple[HistoricalVintage, str], ...] = (
    ("OLISTAT", "visible"),
    (2006, "visible"),
    (2017, "no_visible"),
    (2023, "no_visible"),
)


def observations_document() -> dict[str, object]:
    """Visible en OLISTAT y 2006, no visible en 2017 y 2023: intervalo «2006 → 2017»."""
    candidate = base.candidates()[OBSERVED]
    manifest = JsonComparisonManifestReader(base.DIRECTORY / "comparacion").get_manifest(INE)
    assert manifest is not None
    comparison = manifest.stretch(candidate.candidate_id)
    assert comparison is not None
    huellas = {e.vintage: e.fingerprint for e in comparison_series(candidate.stretch, comparison)}
    return {
        "municipio": INE,
        "observaciones": [
            {
                "candidate_id": candidate.candidate_id,
                "vuelo": vintage_label(vintage),
                "estado": state,
                "reviewed_by": REVIEWER,
                "reviewed_at": REVIEWED_AT,
                "imagen_sha256": huellas[vintage],
            }
            for vintage, state in STATES
        ],
    }


def _generate(work: Path, name: str) -> dict[str, bytes]:
    out = work / name
    if name == "completa":
        curated = work / "curated"
        (curated / INE).mkdir(parents=True)
        (curated / INE / "observaciones.json").write_text(
            json.dumps(observations_document(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        case = use_case(
            work,
            legal_widths=FakeLegalWidths([legal_width_match(c) for c in TRAIL_CODES]),
            curated=curated,
            salida=out,
        )
    else:
        missing = work / "no_existe"
        case = use_case(
            work,
            comparacion=missing,
            medicion=missing / "medicion.json",
            prioridad=missing,
            discrepancias=missing,
            capas=missing,
            publicado=missing,
            salida=out,
        )
    results = case.execute([INE], ())
    assert results[0].outcome == "escrito", results
    return {p.name: p.read_bytes() for p in sorted((out / INE).glob("*.json"))}


def files() -> dict[Path, bytes]:
    """Ruta relativa a este directorio → bytes, de los dos conjuntos."""
    found: dict[Path, bytes] = {}
    with tempfile.TemporaryDirectory() as temporary:
        for name in SETS:
            work = Path(temporary) / name
            work.mkdir()
            for filename, data in _generate(work, name).items():
                found[Path(name) / INE / filename] = data
    return found


def main() -> None:
    for name in SETS:
        shutil.rmtree(DIRECTORY / name, ignore_errors=True)
    for relative, data in files().items():
        path = DIRECTORY / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


if __name__ == "__main__":
    main()
