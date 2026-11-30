"""Serialización del estado jurídico publicado de los indicios (historia #399, ADR 0086).

Lista blanca cerrada: cada elemento lleva `via`, `estado`, `texto` y `actos`; cada acto,
`tipo`, `fecha`, `cita` y `url` (solo datos de cita). El bloque `estado_juridico` del
`.procedencia.json` lleva la marca de validación de los textos, el aviso de uso y, por
disposición citada, boletín, cita, origen, URL canónica, fecha de descarga y licencia
literal. Nada de `CD_VP`, ids de trazado ni `tramo_descrito`.
"""

from collections.abc import Sequence

from parcel_intel.domain.published_legal_status import (
    LEGAL_STATUS_USE_NOTICE,
    LegalStatusNotes,
    PublishedLegalAct,
    PublishedLegalStatus,
)

ITEM_KEYS = ("via", "estado", "texto", "actos")
ACT_KEYS = ("tipo", "fecha", "cita", "url")
SIDECAR_KEYS = ("textos", "uso", "disposiciones")
SIDECAR_TEXT_KEYS = ("validado_por_fundador", "url", "huella")
SIDECAR_DISPOSITION_KEYS = ("boletin", "cita", "origen", "url", "fecha_descarga", "licencia")


def _act(act: PublishedLegalAct) -> dict[str, object]:
    return {"tipo": act.kind, "fecha": act.date_text, "cita": act.citation, "url": act.url}


def legal_status_document(items: Sequence[PublishedLegalStatus]) -> list[dict[str, object]]:
    """La propiedad `estado_juridico` de una feature."""
    return [
        {
            "via": item.trail_name,
            "estado": item.state,
            "texto": item.text,
            "actos": [_act(act) for act in item.acts],
        }
        for item in items
    ]


def legal_status_sidecar(notes: LegalStatusNotes) -> dict[str, object]:
    """El bloque `estado_juridico` del `.procedencia.json`."""
    validation = notes.validation
    return {
        "textos": {
            "validado_por_fundador": validation.validated_by_founder.isoformat(),
            "url": validation.validation_url,
            "huella": validation.text_hash,
        },
        "uso": LEGAL_STATUS_USE_NOTICE,
        "disposiciones": [
            {
                "boletin": act.bulletin,
                "cita": act.citation,
                "origen": act.provenance.source,
                "url": act.url,
                "fecha_descarga": act.provenance.retrieved_at.isoformat(),
                "licencia": act.provenance.license,
            }
            for act in notes.dispositions
        ],
    }
