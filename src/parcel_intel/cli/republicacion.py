"""Composition root de `republicar-decisiones` (historia #831, hija B de #823; ADR 0146).

`CommandPublicationRehearsal` ensaya `publicar-candidatos` y `publicar-discrepancias` de un
municipio sobre una COPIA de `site/datos` en un temporal, con los `build_*` de `cli/main.py`
apuntados a `<entradas>/<ine>/` (espejo de `data/derived/`). `--cruces`, `--retirados` y
`--revisables` van al temporal: `data/derived/` del checkout no cambia. La colección revisable
del ensayo se devuelve a la guarda (#871, ADR 0153 §4) y después se descarta. El
reloj es inyectado y lanza si se llama (un `today()` escondido cambiaría una fecha
publicada): el municipio falla con motivo `reloj`. Única excepción: la fecha de procedencia
de una cobertura histórica vacía, constante y que no llega a lo publicado. Sin red, sin LLM,
sin PostGIS."""

import shutil
import tempfile
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from parcel_intel.adapters.road_layer_files.common import write_atomic
from parcel_intel.domain.published_candidate import CANDIDATE_PUBLISHABLE_MUNICIPALITIES
from parcel_intel.domain.republication import (
    INDEX_PROVENANCE_PATH,
    count_published,
    published_paths,
)
from parcel_intel.ports.historic_coverage import HistoricCoverageSource
from parcel_intel.ports.republication import RehearsalOutcome


class ClockCalledError(RuntimeError):
    """Algo de la ruta de publicación pidió la fecha de hoy."""


# Fecha de la procedencia de una cobertura histórica VACÍA (documento sin unidades aceptadas).
# Constante y fuera del reloj vigilado: esa fecha no llega a nada publicado (la tabla de
# convergencia solo lee unidades y trazados) y, si llegara, la guarda de derivados lo vería.
EMPTY_COVERAGE_DATE = date(1970, 1, 1)


def _empty_coverage_date() -> date:
    return EMPTY_COVERAGE_DATE


def raising_clock() -> date:
    raise ClockCalledError("reloj no permitido en la republicación")


class _Failed(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class CommandPublicationRehearsal:
    def __init__(self, entries: Path, published: Path, historic_cache: Path, curated: Path) -> None:
        self._entries = entries
        self._published = published
        self._cache = historic_cache
        self._curated = curated
        self.clock: Callable[[], date] = raising_clock
        self.clock_called = False

    def _clock(self) -> date:
        self.clock_called = True
        return self.clock()

    def rehearse(
        self, municipality_code: str, current: Mapping[str, bytes | None]
    ) -> RehearsalOutcome:
        self.clock_called = False
        with tempfile.TemporaryDirectory(prefix="republicacion-") as name:
            work = Path(name)
            site = work / "site"
            if self._published.is_dir():
                shutil.copytree(self._published, site)
            else:
                site.mkdir()
            for path, content in current.items():
                target = site / path
                if content is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
            try:
                no_approved = self._run(municipality_code, work, site)
            except _Failed as error:
                return RehearsalOutcome({}, failure=error.reason)
            files: dict[str, bytes | None] = {}
            for path in (*published_paths(municipality_code), INDEX_PROVENANCE_PATH):
                target = site / path
                files[path] = target.read_bytes() if target.is_file() else None
            revisable = work / "revisables" / f"{municipality_code}.geojson"
            return RehearsalOutcome(
                files,
                no_approved_candidates=no_approved,
                counts=count_published(municipality_code, files),
                revisable=revisable.read_bytes() if revisable.is_file() else None,
            )

    def _run(self, code: str, work: Path, site: Path) -> bool:
        from parcel_intel.cli import main

        mirror = self._entries / code
        historic = main.build_historic_coverage_source(
            self._curated / "historico",
            self._cache,
            self._clock,
            empty_coverage_clock=_empty_coverage_date,
        )
        no_approved = False
        try:
            if (
                code in CANDIDATE_PUBLISHABLE_MUNICIPALITIES
                and (mirror / "candidatos" / "interno" / f"{code}.geojson").is_file()
            ):
                no_approved = self._candidates(code, mirror, site, historic)
            self._discrepancies(code, mirror, work, site, historic)
        except _Failed as error:
            raise _Failed("reloj" if self.clock_called else error.reason) from None
        except Exception:  # noqa: BLE001 - cualquier fallo del ensayo es un motivo fijo
            raise _Failed("reloj" if self.clock_called else "publicacion_fallida") from None
        if self.clock_called:
            raise _Failed("reloj")
        return no_approved

    def _candidates(
        self, code: str, mirror: Path, site: Path, historic: HistoricCoverageSource
    ) -> bool:
        from parcel_intel.cli import main

        use_case = main.build_publish_candidates_use_case(
            mirror / "validacion" / "medicion.json",
            mirror / "candidatos" / "interno",
            self._curated / "candidatos",
            mirror / "comparacion",
            mirror / "comparacion_serie",
            site,
            mirror,
            historic,
        )
        result = use_case.execute([code])
        if result.measurement_error is not None:
            raise _Failed("publicacion_fallida")
        if result.failures:
            if all(failure.no_approved for failure in result.failures):
                self._drop_candidates(code, site)
                return True
            raise _Failed("publicacion_fallida")
        return False

    def _drop_candidates(self, code: str, site: Path) -> None:
        from parcel_intel.adapters.published_layers.geojson_sink import (
            dump_compact,
            dump_provenance,
        )
        from parcel_intel.adapters.published_layers.index import (
            INDEX_FILENAME,
            PROVENANCE_SUFFIX,
            build_index,
            read_existing_entries,
        )
        from parcel_intel.cli import main

        for suffix in ("", PROVENANCE_SUFFIX):
            (site / "candidatos" / f"{code}.geojson{suffix}").unlink(missing_ok=True)
        entries = read_existing_entries(site, skip=set())
        index, provenance = build_index(entries, main.REPOSITORY_URL)
        write_atomic(site, INDEX_FILENAME, dump_compact(index))
        write_atomic(site, INDEX_FILENAME + PROVENANCE_SUFFIX, dump_provenance(provenance))

    def _discrepancies(
        self, code: str, mirror: Path, work: Path, site: Path, historic: HistoricCoverageSource
    ) -> None:
        from parcel_intel.cli import main

        use_case = main.build_publish_discrepancies_use_case(
            mirror / "discrepancias" / "publicable",
            mirror / "discrepancias" / "interno",
            mirror / "comparacion_indicios",
            site,
            mirror,
            historic,
            self._curated / "vias_pecuarias",
            stretches_dir=mirror / "tramos_indicio" / "interno",
            built_zone_dir=mirror / "zona_edificada" / "interno",
            planning_stretches_dir=mirror / "planeamiento_trozos" / "interno",
            road_crossings_dir=mirror / "red_ign_trozos" / "interno",
            indicio_reviews_dir=self._curated / "indicios",
            roster_path=self._curated / "candidatos" / "revisoras.json",
            field_dir=self._curated / "campo",
            crossings_dir=work / "cruces",
            withdrawn_dir=work / "retirada",
            revisables_dir=work / "revisables",
            series_dir=mirror / "comparacion_serie_indicios",
        )
        result = use_case.execute([code])
        if result.failures:
            raise _Failed("publicacion_fallida")
