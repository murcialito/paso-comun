"""Comprobación sin red de un lote de descarga manual (historia #981, ADR 0167): ¿cabe en el
repo privado sin titularidad y en el disco TTT? Solo lee `data/raw`; nada de `gh`."""

from parcel_intel.domain.raw_source import LotVerdict, RawSource, build_verdict, safe_path
from parcel_intel.ports.raw_source_directory import RawSourceDirectory


class CheckRawSourceUseCase:
    def __init__(self, directory: RawSourceDirectory) -> None:
        self._directory = directory

    def lots(self, source: RawSource) -> tuple[str, ...]:
        return self._directory.lots(source)

    def execute(self, source: RawSource, lots: tuple[str, ...]) -> tuple[LotVerdict, ...]:
        """Un veredicto por lote, ordenados por nombre. Sin `lots`, todos los de la fuente."""
        names = tuple(sorted(lots or self._directory.lots(source)))
        verdicts: list[LotVerdict] = []
        for lot in names:
            try:
                inspection = self._directory.inspect(source, lot)
            except ValueError as error:
                verdicts.append(LotVerdict(source.id, lot, (safe_path(str(error)),), 0, 0, 0, 0, 0))
                continue
            verdicts.append(build_verdict(source, lot, inspection))
        return tuple(verdicts)
