"""Serialización del estado jurídico publicado de los indicios (historia #399, ADR 0088).

Lista blanca cerrada: cada elemento lleva `via`, `estado`, `texto` y `actos`; cada acto,
`tipo`, `fecha`, `cita` y `url` (solo datos de cita). El bloque `estado_juridico` del
`.procedencia.json` lleva la marca de validación de los textos, el aviso de uso y, por
disposición citada, boletín, cita, origen, URL canónica, fecha de descarga y licencia
literal. Nada de `CD_VP`, ids de trazado ni `tramo_descrito`.

Desde #618 (ADR 0113), una disposición del inventario de la Comunidad de Madrid lleva otras
claves (`SIDECAR_INVENTORY_DISPOSITION_KEYS`: `origen` = `inventario_comunidad`, cita, fuente,
URL de la hoja, fecha de extracción, licencia literal, la mención que exige su aviso legal y
un aviso de que no es una disposición oficial) y el bloque gana `textos_inventario`. Sin
actos de inventario, el bloque es el de antes byte a byte.

Desde #810 (ADR 0141), una disposición del BOCM histórico lleva las claves de un boletín
(`boletin` = BOCM, `origen` = la fuente del canal histórico, URL del PDF, fecha de descarga y
licencia literal de la procedencia) y el bloque gana `textos_bocm_historico` con la marca de su
cita. Sin actos del BOCM histórico, el bloque es el de antes byte a byte.
"""

from collections.abc import Sequence

from parcel_intel.domain.legal_status import HISTORIC_SOURCE, INVENTORY_SOURCE
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_legal_status import (
    LEGAL_STATUS_INVENTORY_NOTICE,
    LEGAL_STATUS_USE_NOTICE,
    LegalStatusNotes,
    PublishedLegalAct,
    PublishedLegalStatus,
    inventory_source_mention,
)

ITEM_KEYS = ("via", "estado", "texto", "actos")
ACT_KEYS = ("tipo", "fecha", "cita", "url")
SIDECAR_KEYS = ("textos", "uso", "disposiciones")
SIDECAR_INVENTORY_TEXTS_KEY = "textos_inventario"
SIDECAR_BOCM_HISTORIC_TEXTS_KEY = "textos_bocm_historico"
SIDECAR_BOCM_REFERENCE_TEXTS_KEY = "textos_bocm_referencia"
SIDECAR_TEXT_KEYS = ("validado_por_fundador", "url", "huella")
SIDECAR_DISPOSITION_KEYS = ("boletin", "cita", "origen", "url", "fecha_descarga", "licencia")
SIDECAR_INVENTORY_DISPOSITION_KEYS = (
    "origen",
    "cita",
    "fuente",
    "url",
    "fecha_extraccion",
    "licencia",
    "mencion",
    "aviso",
)
INVENTORY_ORIGIN = "inventario_comunidad"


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


def _texts(validation: TextValidation) -> dict[str, object]:
    return {
        "validado_por_fundador": validation.validated_by_founder.isoformat(),
        "url": validation.validation_url,
        "huella": validation.text_hash,
    }


def _disposition(act: PublishedLegalAct) -> dict[str, object]:
    if act.origin == INVENTORY_ORIGIN:
        extracted_on = act.provenance.retrieved_at
        return {
            "origen": INVENTORY_ORIGIN,
            "cita": act.citation,
            "fuente": INVENTORY_SOURCE,
            "url": act.url,
            "fecha_extraccion": extracted_on.isoformat(),
            "licencia": act.provenance.license,
            "mencion": inventory_source_mention(act.identifier, extracted_on),
            "aviso": LEGAL_STATUS_INVENTORY_NOTICE,
        }
    return {
        "boletin": act.bulletin,
        "cita": act.citation,
        "origen": act.provenance.source,
        "url": act.url,
        "fecha_descarga": act.provenance.retrieved_at.isoformat(),
        "licencia": act.provenance.license,
    }


def check_legal_status_sidecar_block(block: dict[str, object], keys: frozenset[str]) -> None:
    """Lista blanca del bloque `estado_juridico` (`ValueError` sin valores): sus claves son
    `keys`, o `keys` más `textos_inventario` si alguna disposición es de inventario; cada
    disposición tiene exactamente las claves de boletín o las de inventario según su
    `origen` (#618)."""
    dispositions = block.get("disposiciones")
    if not isinstance(dispositions, list):
        raise ValueError("claves del bloque estado_juridico fuera de la lista blanca")
    inventory = False
    historic = False
    for disposition in dispositions:
        if not isinstance(disposition, dict):
            raise ValueError("claves de una disposición citada fuera de la lista blanca")
        if disposition.get("origen") == INVENTORY_ORIGIN:
            inventory = True
            expected = set(SIDECAR_INVENTORY_DISPOSITION_KEYS)
        elif disposition.get("origen") == HISTORIC_SOURCE:
            historic = True
            expected = set(SIDECAR_DISPOSITION_KEYS)
        else:
            expected = set(SIDECAR_DISPOSITION_KEYS)
        if set(disposition) != expected:
            raise ValueError("claves de una disposición citada fuera de la lista blanca")
    allowed = set(keys)
    if inventory:
        allowed.add(SIDECAR_INVENTORY_TEXTS_KEY)
    if historic:
        allowed.add(SIDECAR_BOCM_HISTORIC_TEXTS_KEY)
    if SIDECAR_BOCM_REFERENCE_TEXTS_KEY in block:
        allowed.add(SIDECAR_BOCM_REFERENCE_TEXTS_KEY)
    if set(block) != allowed:
        raise ValueError("claves del bloque estado_juridico fuera de la lista blanca")


def legal_status_sidecar(notes: LegalStatusNotes) -> dict[str, object]:
    """El bloque `estado_juridico` del `.procedencia.json`."""
    block: dict[str, object] = {
        "textos": _texts(notes.validation),
        "uso": LEGAL_STATUS_USE_NOTICE,
        "disposiciones": [_disposition(act) for act in notes.dispositions],
    }
    if notes.inventory_validation is not None:
        block[SIDECAR_INVENTORY_TEXTS_KEY] = _texts(notes.inventory_validation)
    if notes.bocm_reference_validation is not None:
        block[SIDECAR_BOCM_REFERENCE_TEXTS_KEY] = _texts(notes.bocm_reference_validation)
    if notes.bocm_historic_validation is not None:
        block[SIDECAR_BOCM_HISTORIC_TEXTS_KEY] = _texts(notes.bocm_historic_validation)
    return block
