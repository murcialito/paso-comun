"""Historia #1007: sin tramos de indicio de longitud nula en los paquetes del backoffice.

La retirada de trozos (ADR 0128 §2) aplica también el mínimo de 10 m del ADR 0149. Fixtures
sintéticas; CA6 es una pasada local sobre `data/`.
"""

# ruff: noqa: E501  (las docstrings copian el criterio literal)
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.discrepancy_sink import (
    WITHDRAWAL_COUNT_KEYS,
    withdrawal_sidecar,
)
from parcel_intel.application import withdrawn_pieces_check as check
from parcel_intel.cli.main import _withdrawal_summary
from parcel_intel.domain import piece_withdrawal as pw
from parcel_intel.domain.indicio_stretches import STRETCH_DISCARD_BELOW_M, stretch_id
from parcel_intel.domain.review_transfer import TransferElement, match_elements
from tests.application.test_withdrawn_pieces_check import _file as _published_file
from tests.application.test_withdrawn_pieces_check import _Published, _stored, _Withdrawn
from tests.domain import test_piece_withdrawal_road as road
from tests.domain.test_piece_withdrawal import R1, _built, _entry, _planning, _road, _w

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def _sources() -> pw.WithdrawalSources:
    return pw.withdrawal_sources(_built(), _planning(), _road())


def _spans(entry, withdrawal) -> list[tuple[float, float]]:  # type: ignore[no-untyped-def]
    return [
        (p.stretch.km_start, p.stretch.km_end) for p in pw.remaining_stretches(entry, withdrawal)
    ]


def _notes(entry, withdrawal) -> pw.WithdrawalNotes:  # type: ignore[no-untyped-def]
    return pw.withdrawal_notes({R1: withdrawal}, {R1: entry}, _sources())


def test_ca1_parte_corta_separada_o_pegada_no_se_publica() -> None:
    """CA1. Dado un tramo con una parte entre 0,01 m y 10 m (estricto) separada de lo retirado, cuando se aplica la retirada, entonces esa parte no se publica y ningún tramo de ningún paquete queda por debajo de 10 m. Test sobre el caso real (parte de 0,6 m a 13,7 m del corte) y sobre uno que toca lo retirado."""
    # Caso real: 0,6 m a 13,7 m del corte, más un trozo largo que se conserva.
    separated = _entry(((0.0, 500.0),), ((513.7, 514.3),), ((700.0, 1000.0),))
    assert _spans(separated, _w(0, n=3)) == [(700.0, 1000.0)]
    assert _notes(separated, _w(0, n=3)).parts_insignificant == 1
    # Pegada a lo retirado: sigue siendo residuo, sin contar dos veces.
    touching = _entry(((0.0, 500.0),), ((500.0, 504.0),), ((700.0, 1000.0),))
    notes = _notes(touching, _w(0, n=3))
    assert _spans(touching, _w(0, n=3)) == [(700.0, 1000.0)]
    assert (notes.slivers_withdrawn, notes.parts_insignificant) == (1, 0)
    for entry in (separated, touching):
        lengths = [s.stretch.length_m for s in pw.remaining_stretches(entry, _w(0, n=3))]
        assert all(length >= STRETCH_DISCARD_BELOW_M for length in lengths)


def test_ca2_diez_metros_o_mas_y_residuo_de_25_no_cambian() -> None:
    """CA2. Una parte de 10 m o más, o una de menos de 25 m que toca lo retirado, se trata como hasta ahora (el residuo de 25 m no cambia)."""
    ten = _entry(((0.0, 500.0),), ((513.7, 523.7),), ((700.0, 1000.0),))
    assert _spans(ten, _w(0, n=3)) == [(513.7, 523.7), (700.0, 1000.0)]
    assert _notes(ten, _w(0, n=3)).parts_insignificant == 0
    touching = _entry(((0.0, 500.0),), ((500.0, 520.0),), ((700.0, 1000.0),))
    assert _spans(touching, _w(0, n=3)) == [(700.0, 1000.0)]
    assert _notes(touching, _w(0, n=3)).slivers_withdrawn == 1
    assert pw.WITHDRAWAL_SLIVER_M == 25.0


def test_ca3_sin_tramos_el_indicio_no_sale_y_lo_que_sale_conserva_id() -> None:
    """CA3. Si tras el descarte un indicio con eje se queda sin tramos, no sale (ADR 0128 §4). Las partes y el indicio que sí salen conservan ids, km y huellas."""
    alone = _entry(((0.0, 500.0),), ((513.7, 514.3),))
    assert _spans(alone, _w(0, n=2)) == []
    assert not pw.indicio_kept(alone, _w(0, n=2))
    assert _notes(alone, _w(0, n=2)).indicios_withdrawn == 1
    both = _entry(((0.0, 500.0),), ((513.7, 514.3),), ((700.0, 1000.0),))
    assert pw.indicio_kept(both, _w(0, n=3))
    [part] = pw.remaining_stretches(both, _w(0, n=3))
    assert part.stretch.stretch_id == stretch_id(R1, "vp-1", 700.0, 1000.0)
    assert part.stretch.line[0][0] == 700.0 and part.original is both.stretches[0]


def test_ca4_recuento_por_municipio_sin_ids() -> None:
    """CA4. La salida de `publicar-discrepancias` y el bloque `retirada` del `.procedencia.json` cuentan por municipio las partes descartadas por no significativas con un motivo fijo distinto del residuo de 25 m, sin ids."""
    entry = _entry(((0.0, 500.0),), ((513.7, 514.3),), ((700.0, 1000.0),))
    notes = _notes(entry, _w(0, n=3))
    block = withdrawal_sidecar(notes)
    counts = block["recuento"]
    assert isinstance(counts, dict) and tuple(counts) == WITHDRAWAL_COUNT_KEYS
    keys = list(counts)
    assert keys.index("partes_no_significativas") == keys.index("residuos_retirados") + 1
    assert counts["partes_no_significativas"] == 1 and counts["residuos_retirados"] == 0
    assert isinstance(block["umbrales"], dict)
    assert block["umbrales"]["longitud_descarte_m"] == STRETCH_DISCARD_BELOW_M
    assert R1 not in json.dumps(block)
    line, _ = _withdrawal_summary("28043", notes)
    assert "0 residuos, 1 partes de menos de 10 m" in line


def test_ca5_tramo_viejo_con_decision_que_desaparece_se_lista() -> None:
    """CA5. Los tramos con decisión previa que desaparecen se listan en la salida del comando con el motivo `tramo_no_significativo`, sin tocar `curated/` (ADR 0149 §5)."""
    old = TransferElement(
        "a" * 16, "c" * 16, (), "SOLAPE", "vp-1", (607.43 - 0.6, 607.43), (), "f" * 64, 0.6
    )
    transfers, none = match_elements("indicios", [old], [], {old.element_id})
    assert transfers == ()
    assert [(n.origin_id, n.reason) for n in none] == [("a" * 16, "tramo_no_significativo")]


def test_ca7_cruce_que_deja_solo_partes_cortas_vacia_el_tramo_y_se_aplica() -> None:
    """CA7. La regla de cruces con la red del IGN (#844, `_apply_road_crossings`) usa la misma `_stretch_parts`: un cruce que hoy deja de un tramo solo partes de menos de 10 m ahora lo vacía y se aplica (cuenta en `cruces_red_ign`, no en `cruces_red_ign_parciales`). Test del caso."""
    assert pw._stretch_parts(0.0, 100.0, [(0.0, 100.0)], [(5.0, 100.0)]) == ([], 1, 0)
    entry = road._entry(100.0, (0.0, 100.0))
    withdrawal = road._withdrawal((100.0, (), ((0.0, 95.0),)))
    resolved = pw.resolve_crossings(withdrawal, entry, road._zone(100.0))
    notes = pw.withdrawal_notes({R1: resolved}, {R1: entry}, road._sources())
    assert (notes.road_crossings, notes.road_partial) == (1, 0)
    assert pw.remaining_stretches(entry, resolved) == ()


def test_ca8_metodo_cuatro_y_trozos_de_otro_metodo_rechazados() -> None:
    """CA8. `WITHDRAWAL_METHOD` pasa a `retirada_trozos@4`; el bloque `retirada` y los ficheros internos de trozos retirados y de cruces lo llevan. Un fichero de trozos retirados `@3` se rechaza con el motivo fijo de otro método (`REASON_WITHDRAWN_OTHER_METHOD`). Las huellas (`huella_indicio@1`) y los ids de los tramos que no cambian son idénticos a los de `@3`."""
    assert pw.WITHDRAWAL_METHOD == "retirada_trozos@4"
    entry = _entry(((0.0, 500.0),), ((700.0, 1000.0),))
    assert withdrawal_sidecar(_notes(entry, _w(0, n=2)))["metodo"] == "retirada_trozos@4"
    with pytest.raises(check.WithdrawnCheckError) as caught:
        check.checked_withdrawn_pieces(
            "28043", _Withdrawn(_stored("retirada_trozos@3")), _Published(_published_file())
        )
    assert caught.value.reason == check.REASON_WITHDRAWN_OTHER_METHOD
    [part] = pw.remaining_stretches(entry, _w(0, n=2))
    assert part.stretch.stretch_id == stretch_id(R1, "vp-1", 700.0, 1000.0)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_paquetes_regenerados_sin_tramos_de_menos_de_10_m() -> None:
    """CA6. [integración] Regenerar los paquetes de indicios de los municipios del piloto y del lote 1 con el método actual deja 0 tramos de menos de 10 m. Si quedara alguno por otro camino, la historia lo documenta con su origen. La regeneración es local y no sube nada al repo privado."""
    directory = ROOT / "data" / "derived" / "backoffice" / "paquetes_indicios"
    files = sorted(directory.glob("*/indice.json"))
    if not files:
        pytest.skip("sin paquetes locales: se mide en la pasada local (pendiente-local)")
    short: dict[str, int] = {}
    for path in files:
        document = json.loads(path.read_text(encoding="utf-8"))
        count = sum(
            1
            for item in document.get("indicios", ())
            if isinstance(item.get("longitud_m"), (int, float))
            and item["longitud_m"] < STRETCH_DISCARD_BELOW_M
        )
        if count:
            short[path.parent.name] = count
    assert not short, f"tramos de menos de 10 m por municipio: {short}; regenerar con @4"
