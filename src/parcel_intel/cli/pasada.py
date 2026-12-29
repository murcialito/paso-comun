"""Composition root de los pasos de `pasada-publicacion` (historia #1096).

`CliPublicationSteps` monta cada paso sobre los casos de uso y composition roots de `cli/main.py`
con las rutas por defecto de cada comando (se leen de su parser). Sus salidas se descartan: la
pasada solo imprime INE, recuentos y ficheros de `site/datos`."""

import argparse
import contextlib
import io
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.private_data.publication_input_files import LocalPublicationInputFiles
from parcel_intel.adapters.published_tree import FilePublicationInputSource, FilePublishedTree
from parcel_intel.application.republish_decisions import RepublishDecisionsUseCase
from parcel_intel.application.upload_evidence_packages import MunicipalUpload
from parcel_intel.application.upload_publication_inputs import stage_publication_input
from parcel_intel.cli import main
from parcel_intel.cli.republicacion import CommandPublicationRehearsal, drop_candidates
from parcel_intel.domain.published_candidate import CANDIDATE_PUBLISHABLE_MUNICIPALITIES
from parcel_intel.domain.republication import required_input_members
from parcel_intel.ports.publication_pass import EvidenceOutcome, UploadOutcome

_FAILED_CODE_RE = re.compile(r"^ERROR ([0-9]{5}):", re.MULTILINE)


def _defaults(*argv: str) -> argparse.Namespace:
    return main._build_parser().parse_args(list(argv))


def _outcome(result: MunicipalUpload) -> UploadOutcome:
    label = result.municipality_code
    if result.status == "subido":
        return UploadOutcome(label, "subido")
    if result.status == "sin_cambios":
        return UploadOutcome(label, "sin_cambios")
    return UploadOutcome(label, "fallo", result.reason)


class CliPublicationSteps:
    def publish_discrepancies(self, codes: Sequence[str]) -> tuple[str, ...]:
        args = _defaults("publicar-discrepancias", *_municipalities(codes))
        errors = io.StringIO()
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                status = main._publicar_discrepancias(args)
        except Exception:  # noqa: BLE001 - el mensaje puede llevar rutas internas
            return tuple(codes)
        if status == 0:
            return ()
        named = set(_FAILED_CODE_RE.findall(errors.getvalue()))
        return tuple(code for code in codes if code in named) or tuple(codes)

    def publish_candidates(self, code: str) -> bool:
        args = _defaults("publicar-candidatos", "--municipio", code)
        # Sin candidatos que publicar, como en el ensayo de `republicar-decisiones`.
        if (
            code not in CANDIDATE_PUBLISHABLE_MUNICIPALITIES
            or not (args.entrada / f"{code}.geojson").is_file()
        ):
            return True
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                use_case = main.build_publish_candidates_use_case(
                    args.medicion,
                    args.entrada,
                    args.curated,
                    args.comparacion,
                    args.serie,
                    args.salida,
                    args.capas,
                    main.build_historic_coverage_source(
                        args.curated_historico, args.cache_historico
                    ),
                )
                result = use_case.execute([code])
                if result.measurement_error is not None:
                    return False
                if not result.failures:
                    return True
                if not all(failure.no_approved for failure in result.failures):
                    return False
                if (args.salida / "candidatos" / f"{code}.geojson").is_file():
                    drop_candidates(code, args.salida)
        except Exception:  # noqa: BLE001 - el mensaje puede llevar rutas internas
            return False
        return True

    def build_evidence_packages(self, codes: Sequence[str]) -> dict[str, EvidenceOutcome]:
        args = _defaults("paquete-evidencia", *_municipalities(codes))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                use_case = main.build_evidence_packages_use_case(
                    args.entrada,
                    args.discrepancias,
                    args.capas,
                    args.comparacion,
                    args.medicion,
                    args.prioridad,
                    args.curated,
                    args.curated_anchuras,
                    main.build_historic_coverage_source(
                        args.curated_historico, args.cache_historico
                    ),
                    args.publicado,
                    args.salida,
                    args.parcela_franja,
                    args.ocupacion,
                )
                results = use_case.execute(codes, main._evidence_livestock_layers(args.cache))
        except Exception:  # noqa: BLE001
            return {code: "fallo" for code in codes}
        return {result.municipality_code: result.outcome for result in results}

    def check_assembly(self, candidate_codes: Sequence[str]) -> tuple[str, ...]:
        """El armado de `preparar-despliegue-backoffice --indicios-ambito` sobre un temporal: no
        toca el despliegue ni los paquetes de indicios locales."""
        args = _defaults("preparar-despliegue-backoffice", "--indicios-ambito")
        try:
            with tempfile.TemporaryDirectory(prefix="pasada-armado-") as work:
                use_case = main.build_prepare_backoffice_release(
                    args.publicado,
                    args.paquetes,
                    Path(work) / "paquetes_indicios",
                    args.worker,
                    Path(work) / "despliegue",
                    None,
                    args.cruces,
                    args.paquetes_franjas,
                    revisables_dir=args.revisables,
                    curated_dir=args.curated,
                )
                result = use_case.execute(tuple(candidate_codes), tuple(main.AMBITO_HITO_INE))
        except Exception:  # noqa: BLE001
            return ("armado",)
        if result.phase == "ok":
            return ()
        if result.phase == "generacion":
            return (f"generacion {result.failed_municipality}",)
        return tuple(
            f"armado {failure.kind} {failure.municipality_code}".rstrip()
            for failure in result.arming_failures
        ) or ("armado",)

    def has_indicios(self, code: str) -> bool:
        args = _defaults("datos-privados", "subir-entrada-publicacion", "--municipio", code)
        published = args.publicado / "discrepancias" / f"{code}.geojson"
        return bool(published.is_file() or (Path("curated") / "indicios" / code).is_dir())

    def rehearse(self, code: str, commit: str) -> str | None:
        args = _defaults("datos-privados", "subir-entrada-publicacion", "--municipio", code)
        files = LocalPublicationInputFiles(args.derivados, args.publicado, args.cache_historico)
        curated = Path("curated")
        try:
            present = files.present_members(code)
            if not set(required_input_members(code)) <= set(present):
                return "entrada_incompleta"
            with tempfile.TemporaryDirectory(prefix="pasada-ensayo-") as work:
                entries = Path(work) / "entradas"
                site = Path(work) / "site"
                stage_publication_input(
                    files, code, present, entries / code, main._upload_today(), commit
                )
                # Sobre una copia: el ensayo nunca escribe en `site/datos`.
                shutil.copytree(args.publicado, site)
                result = RepublishDecisionsUseCase(
                    FilePublicationInputSource(entries),
                    FilePublishedTree(site),
                    CommandPublicationRehearsal(entries, site, args.cache_historico, curated),
                    CuratedIndicioReviewFiles(
                        curated / "indicios", curated / "candidatos" / "revisoras.json"
                    ),
                ).execute([code])
        except Exception:  # noqa: BLE001
            return "publicacion_fallida"
        item = result.municipalities[0]
        if item.status == "sin_cambios":
            return None
        return item.reason or "cambiaria_lo_publicado"

    def has_crossings(self, code: str) -> bool:
        args = _defaults("datos-privados", "subir-cruces", "--municipio", code)
        return bool((args.cruces / f"{code}.json").is_file())

    def upload_packages(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        args = _defaults("datos-privados", "subir-paquetes", *_municipalities(codes))
        results = main.run_package_upload(
            args.paquetes, args.paquetes_franjas, tuple(codes), commit
        )
        return tuple(_outcome(result) for result in results)

    def upload_crossings(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        args = _defaults("datos-privados", "subir-cruces", *_municipalities(codes))
        results = main.run_crossing_upload(args.cruces, tuple(codes), commit)
        return tuple(_outcome(result) for result in results)

    def upload_inputs(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        args = _defaults("datos-privados", "subir-entrada-publicacion", *_municipalities(codes))
        results = main.run_publication_input_upload(
            args.derivados, args.publicado, args.cache_historico, tuple(codes), commit
        )
        return tuple(_outcome(result) for result in results)

    def upload_historic(self, commit: str) -> UploadOutcome:
        args = _defaults("datos-privados", "subir-entrada-publicacion", "--historico")
        results = main.run_publication_input_upload(
            args.derivados, args.publicado, args.cache_historico, (), commit, historic=True
        )
        return _outcome(results[-1])


def _municipalities(codes: Sequence[str]) -> list[str]:
    return [part for code in codes for part in ("--municipio", code)]
