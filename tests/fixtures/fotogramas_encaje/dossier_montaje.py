"""Montaje SINTÉTICO del dossier con fotogramas (historia #628): las entradas del dossier de
#192/#381 más el derivado de `fotogramas-candidatos` (manifiesto de #626 y encajes de #627
producidos con el propio comando). Todo en un directorio temporal; nada real."""

import json
import shutil
from datetime import date
from pathlib import Path

from parcel_intel.adapters.curated_frames.files import CuratedFrameFiles
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.dossier_frames import compute_historic_frames_text_hash
from parcel_intel.domain.historic_frame import FRAME_FLIGHT_ORDER
from parcel_intel.domain.historic_frame_fit import build_frame_fit_report
from parcel_intel.domain.public_card import TextValidation
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha
from tests.fixtures.fotogramas_encaje import montaje as m

INE = m.INE
CANDIDATE = m.CANDIDATE
CANDIDATE_ID = m.CANDIDATE_ID


def approved_mark() -> TextValidation:
    """Marca de visto bueno SIMULADA de los textos de hoy (solo para tests)."""
    return TextValidation(
        validated_by_founder=date(2026, 12, 7),
        validation_url="https://example.invalid/sintetico",
        text_hash=compute_historic_frames_text_hash(),
    )


class DossierMontaje:
    def __init__(self, base: Path) -> None:
        self.base = base
        comparacion.write_inputs(base, CANDIDATE)
        shutil.copytree(generar.DIRECTORY / "candidatos", base / "candidatos")
        shutil.copytree(generar.DIRECTORY / "curated", base / "curated", dirs_exist_ok=True)
        ficha.write_ficha_inputs(base, with_code=False)
        self.derived = base / "derivado"
        self.frames = base / "curated_fotogramas"
        self.shas: dict[str, str] = {}

    def encajar(self, flights: tuple[str, ...] = FRAME_FLIGHT_ORDER) -> None:
        """Manifiesto de #626, puntos y aprobación de #627 y `fotogramas-candidatos encaje`."""
        self.shas = m.write_manifest(self.derived, only=tuple(f for f in flights))
        for flight in flights:
            m.write_unit(self.frames, flight, self.shas[flight])
            read = next(
                r for r in CuratedFrameFiles(self.frames).units(INE) if r.flight_dir == flight
            )
            assert read.unit is not None, read.error
            unit = read.unit
            fingerprint = build_frame_fit_report(
                unit.spec,
                m.WINDOW,
                candidate_fingerprint(CANDIDATE),
                CANDIDATE.stretch,
                unit.control_points,
                unit.check_points,
                unit.approval,
            ).fingerprint
            approval = self.frames / INE / CANDIDATE_ID / flight / "aprobacion.json"
            approval.write_text(json.dumps(m.approval_document(fingerprint)), encoding="utf-8")
        argv = ["fotogramas-candidatos", "encaje", "--municipio", INE]
        argv += [
            "--entrada",
            str(self.base / "candidatos"),
            "--curated",
            str(self.base / "curated"),
        ]
        argv += ["--curated-fotogramas", str(self.frames), "--derivado", str(self.derived)]
        args = main._build_parser().parse_args(argv)
        assert args.func(args) == 0

    def encaje_file(self, flight: str) -> Path:
        return self.derived / INE / "encajes" / f"{CANDIDATE_ID}-{flight}.encaje.json"

    def evidence_file(self, flight: str) -> Path:
        return self.derived / INE / "encajes" / f"{CANDIDATE_ID}-{flight}.evidencia.jpg"

    def dossier(self, *extra: str, with_frames_dir: bool = True) -> tuple[int, Path]:
        base = self.base
        argv = [
            "dossier",
            "--entrada",
            str(base / "candidatos"),
            "--curated",
            str(base / "curated"),
        ]
        argv += ["--salida", str(base / "salida")]
        argv += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
        argv += ficha.ficha_args(base)
        if with_frames_dir:
            argv += ["--fotogramas", str(self.derived)]
        argv += ["--tramo", CANDIDATE_ID, *extra]
        args = main._build_parser().parse_args(argv)
        code: int = args.func(args)
        return code, base / "salida" / INE / f"{CANDIDATE_ID}.html"
