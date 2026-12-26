"""Las constantes de `traslados_tanda@1` del Worker repiten las de `domain/tanda_transfer.py`
(historia #1045, ADR 0175)."""

from typing import Any

from parcel_intel.domain.review_transfer import TRANSFER_METHOD
from parcel_intel.domain.tanda_transfer import (
    TANDA_NO_TRANSFER_REASONS,
    TANDA_TRANSFER_MAX_BYTES,
    TANDA_TRANSFER_MAX_CHAIN,
    TANDA_TRANSFER_MAX_ITEMS,
    TANDA_TRANSFER_SCHEMA,
)
from tests.infra.nodo_revision import node_eval_json


def test_constantes_del_worker_coinciden_con_las_de_python() -> None:
    js: Any = node_eval_json(
        """
        import * as d from "./src/decisiones.js";
        process.stdout.write(JSON.stringify({
          esquema: d.ESQUEMA_TRASLADOS_TANDA,
          bytes: d.MAX_TRASLADOS_TANDA,
          cadena: d.MAX_CADENA_TANDA,
          elementos: d.MAX_ELEMENTOS_TANDA,
          metodo: d.METODO_TRASLADO_TANDA,
          motivos: d.MOTIVOS_SIN_TRASLADO_TANDA,
        }));
        """
    )
    assert js["esquema"] == TANDA_TRANSFER_SCHEMA
    assert js["bytes"] == TANDA_TRANSFER_MAX_BYTES
    assert js["cadena"] == TANDA_TRANSFER_MAX_CHAIN
    assert js["elementos"] == TANDA_TRANSFER_MAX_ITEMS
    assert js["metodo"] == TRANSFER_METHOD
    assert tuple(js["motivos"]) == TANDA_NO_TRANSFER_REASONS
