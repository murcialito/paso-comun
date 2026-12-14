"""Lector de texto de los PDF del boletín completo con `pypdf` (ADR 0141 §6).

`pypdf` solo se importa aquí (contrato de `import-linter`). No se cambian sus límites: un PDF
que los rebasa (`LimitReachedError`) o que no se puede leer queda como ilegible, con el nombre
de la clase de error como motivo.
"""

from io import BytesIO

import pypdf

from parcel_intel.ports.bocm_historic import UnreadablePdfError


class PypdfBulletinReader:
    @property
    def name(self) -> str:
        return f"pypdf {pypdf.__version__}"

    def pages(self, data: bytes) -> tuple[str, ...]:
        try:
            reader = pypdf.PdfReader(BytesIO(data))
            return tuple((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # cualquier fallo de pypdf deja el PDF como ilegible
            raise UnreadablePdfError(type(exc).__name__) from exc
