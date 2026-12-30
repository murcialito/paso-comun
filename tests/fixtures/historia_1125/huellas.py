"""Huellas de los tramos publicados antes de cambiar el vocabulario (historia #1125, CA5).

`discrepancias/`: `huella_indicio@1` (historia #819). `candidatos/`: geometría, confianza y
evidencia estructurada (sin textos). Generado desde `main` con `python -m ...huellas <dir>`.
"""

import hashlib
import json
import sys
from pathlib import Path

from tests.fixtures.historia_819.huellas import published_fingerprints


def _candidate(properties: dict[str, object], geometry: object) -> str:
    kept = {k: properties.get(k) for k in ("confianza", "convergencia", "desaparicion", "tramo")}
    text = json.dumps([geometry, kept], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def current(datos: Path) -> dict[str, dict[str, str]]:
    """Por fichero publicado, la huella de cada tramo."""
    result: dict[str, dict[str, str]] = {}
    for path in sorted((datos / "discrepancias").glob("*.geojson")):
        document = json.loads(path.read_text(encoding="utf-8"))
        result[f"discrepancias/{path.stem}"] = {
            k: v["huella"]  # type: ignore[index]
            for k, v in published_fingerprints(document, path.stem).items()
        }
    for path in sorted((datos / "candidatos").glob("*.geojson")):
        document = json.loads(path.read_text(encoding="utf-8"))
        result[f"candidatos/{path.stem}"] = {
            f["id"]: _candidate(f["properties"], f["geometry"]) for f in document["features"]
        }
    return result


if __name__ == "__main__":
    print(json.dumps(current(Path(sys.argv[1])), indent=1, sort_keys=True))
