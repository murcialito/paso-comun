"""Registro de retirada de un aviso (historia #373, ADR 0058 «Conservación y borrado»).

`retiradas/<código>.json` en el bucket privado: la única huella que queda de un aviso borrado
a petición o retirado porque su tramo ya no se publica. Sin foto, contacto, punto ni correo.
Funciones puras, sin reloj. Solo stdlib.
"""

import json
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final

from parcel_intel.domain.notice import NOTICE_CODE_RE

WITHDRAWAL_PREFIX: Final = "retiradas/"
WITHDRAWAL_CONTRACT: Final = "retirada-aviso@1"


class WithdrawalReason(StrEnum):
    A_PETICION = "a_peticion"
    TRAMO_NO_PUBLICADO = "tramo_no_publicado"


class WithdrawalError(ValueError):
    """`retiradas/<código>.json` no válido; sin repetir valores."""


@dataclass(frozen=True)
class WithdrawalDocument:
    code: str
    withdrawn_on: date
    reason: WithdrawalReason

    def __post_init__(self) -> None:
        if not NOTICE_CODE_RE.fullmatch(self.code):
            raise WithdrawalError("Código de aviso con formato no válido.")


def withdrawal_key(code: str) -> str:
    if not NOTICE_CODE_RE.fullmatch(code):
        raise ValueError("Código de aviso con formato no válido.")
    return f"{WITHDRAWAL_PREFIX}{code}.json"


def serialize_withdrawal(document: WithdrawalDocument) -> bytes:
    payload = {
        "contrato": WITHDRAWAL_CONTRACT,
        "codigo": document.code,
        "retirado_en": document.withdrawn_on.isoformat(),
        "motivo": document.reason.value,
    }
    return (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def parse_withdrawal(raw: bytes) -> WithdrawalDocument:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise WithdrawalError("retirada: no es JSON válido.") from None
    if not isinstance(obj, dict) or set(obj) != {"contrato", "codigo", "retirado_en", "motivo"}:
        raise WithdrawalError("retirada: las claves no son las del contrato.")
    code, day, reason = obj["codigo"], obj["retirado_en"], obj["motivo"]
    if obj["contrato"] != WITHDRAWAL_CONTRACT or not isinstance(code, str):
        raise WithdrawalError("retirada: el contrato no es el esperado.")
    try:
        if not isinstance(day, str):
            raise ValueError
        return WithdrawalDocument(code, date.fromisoformat(day), WithdrawalReason(reason))
    except ValueError:
        raise WithdrawalError("retirada: la fecha o el motivo no son válidos.") from None
