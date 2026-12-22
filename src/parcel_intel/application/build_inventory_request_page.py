"""Caso de uso: publicar la página del modelo de solicitud del inventario (historia #249).

Solo se genera con `revisado: true` y la huella del texto vigente. En cualquier otro caso no se
genera y se retira la que hubiera; con huella distinta falla con el motivo.
"""

from parcel_intel.domain.inventory_request_template import is_publishable, text_problems
from parcel_intel.ports.inventory_request import LegalReviewSource, RequestPageSink


class InventoryRequestTextInvalidError(Exception):
    pass


class BuildInventoryRequestPageUseCase:
    def __init__(self, source: LegalReviewSource, sink: RequestPageSink) -> None:
        self._source = source
        self._sink = sink

    def execute(self) -> str | None:
        """Ruta de la página generada, o `None` si no procede publicar."""
        problems = text_problems()
        if problems:
            raise InventoryRequestTextInvalidError("; ".join(problems))
        try:
            publishable = is_publishable(self._source.load())
        except Exception:
            self._sink.withdraw()
            raise
        if not publishable:
            self._sink.withdraw()
            return None
        return self._sink.publish()
