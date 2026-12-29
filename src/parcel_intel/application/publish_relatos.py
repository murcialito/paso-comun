"""Caso de uso: publicar los relatos con marca vigente (historia #1111, ADR 0180).

Todo o nada: cualquier error se propaga sin llamar al sink.
"""

from dataclasses import dataclass

from parcel_intel.domain.relato import PublishedRelatosFile, select_publishable
from parcel_intel.ports.relatos import CuratedRelatoSource, PublishedTrailIds, RelatoSink


@dataclass(frozen=True)
class PublishRelatosResult:
    published: PublishedRelatosFile
    unmarked: tuple[str, ...]


class PublishRelatosUseCase:
    def __init__(
        self, source: CuratedRelatoSource, trail_ids: PublishedTrailIds, sink: RelatoSink
    ) -> None:
        self._source = source
        self._trail_ids = trail_ids
        self._sink = sink

    def execute(self) -> PublishRelatosResult:
        relatos, marks = self._source.load()
        selection = select_publishable(relatos, marks, self._trail_ids.trail_ids())
        published = self._sink.publish(selection.relatos, marks, selection.data_date)
        return PublishRelatosResult(published, selection.unmarked)
