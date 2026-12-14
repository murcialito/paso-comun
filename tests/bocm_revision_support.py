"""Ayudas de los tests de la revisión del BOCM histórico (historia #810). Todo sintético:
ids `bh-9NN`, boletín y URL inventados (sin texto del BOCM, sin vías ni coordenadas reales)."""

import copy
import json
from datetime import date
from pathlib import Path

from parcel_intel.domain.bocm_historic import (
    FINDINGS_FORMAT,
    HISTORIC_LICENSE,
    HISTORIC_SOURCE,
    REVIEWED_FORMAT,
    HistoricFinding,
    finding_fingerprint,
    parse_findings,
)
from parcel_intel.domain.legal_status import BOCM_LICENSE
from parcel_intel.domain.public_card import TextValidation
from tests.legal_status_support import acts, document, trails, write_both

__all__ = [
    "AMOJONAMIENTO",
    "CLASIFICACION",
    "OCUPACION",
    "estado_con_bocm",
    "finding",
    "findings_document",
    "reviewed_document",
    "write_historic",
]

AMOJONAMIENTO = "bh-901"
CLASIFICACION = "bh-902"
OCUPACION = "bh-903"
_PDF = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/05/00300.pdf"


def finding(
    finding_id: str, act: str, ine: str = "28180", via: str | None = "Vía Sintética"
) -> dict[str, object]:
    return {
        "id": finding_id,
        "boletin": "bocm-19900105-3",
        "pagina": 12,
        "url": _PDF,
        "ine": ine,
        "acto": act,
        "via": via,
        "organismo": "comunidad_madrid",
    }


def findings_document() -> dict[str, object]:
    return {
        "formato": FINDINGS_FORMAT,
        "fuente": HISTORIC_SOURCE,
        "licencia": HISTORIC_LICENSE,
        "hallazgos": [
            finding(AMOJONAMIENTO, "amojonamiento"),
            finding(CLASIFICACION, "referencia_clasificacion"),
            finding(OCUPACION, "ocupacion_temporal"),
        ],
    }


def parsed(document_: dict[str, object] | None = None) -> tuple[HistoricFinding, ...]:
    return parse_findings(document_ or findings_document())


def reviewed_document(*ids: str) -> dict[str, object]:
    by_id = {f.finding_id: f for f in parsed()}
    return {
        "formato": REVIEWED_FORMAT,
        "revisados": [{"id": i, "huella": finding_fingerprint(by_id[i])} for i in ids],
    }


def write_historic(directory: Path, *reviewed: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "hallazgos.json").write_text(
        json.dumps(findings_document(), ensure_ascii=False), encoding="utf-8"
    )
    (directory / "revisados.json").write_text(
        json.dumps(reviewed_document(*reviewed), ensure_ascii=False), encoding="utf-8"
    )
    return directory


def disposition(finding_id: str) -> dict[str, object]:
    return {
        "id": finding_id,
        "origen": "bocm_historico",
        "fecha_descarga": "2026-12-14",
        "licencia": BOCM_LICENSE,
    }


def estado_con_bocm(amojonamiento: bool = True, clasificacion: bool = True) -> dict[str, object]:
    """El documento sintético de 28180 con una cita de amojonamiento sobre su primera vía y,
    en una vía nueva, la referencia a la orden de clasificación."""
    doc = copy.deepcopy(document())
    dispositions = doc["disposiciones"]
    assert isinstance(dispositions, list)
    if amojonamiento:
        dispositions.append(disposition(AMOJONAMIENTO))
        acts(doc, 0).append(
            {"tipo": "amojonamiento", "disposicion": AMOJONAMIENTO, "alcance": "via_completa"}
        )
    if clasificacion:
        dispositions.append(disposition(CLASIFICACION))
        # También sobre una vía con un estado más fuerte: solo añade la cita.
        acts(doc, 0).append(
            {
                "tipo": "referencia_clasificacion",
                "disposicion": CLASIFICACION,
                "alcance": "via_completa",
            }
        )
        trails(doc).append(
            {
                "nombre": "Vía Sintética Dos",
                "numero_tramos": 1,
                "actos": [
                    {
                        "tipo": "referencia_clasificacion",
                        "disposicion": CLASIFICACION,
                        "alcance": "via_completa",
                    }
                ],
            }
        )
    return doc


def approved_mark(text_hash: str) -> TextValidation:
    """Marca de aprobación **de prueba** (solo para monkeypatch en los tests)."""
    return TextValidation(date(2026, 12, 14), "https://example.invalid/prueba", text_hash)


__all__ += ["approved_mark", "disposition", "parsed", "write_both"]
