from datetime import date

import pytest

from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.sigpac_enclosure import (
    EnclosurePart,
    MunicipalSigpacEnclosures,
    SigpacDiscard,
    SigpacDiscardReason,
    SigpacEnclosure,
)

SQUARE = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0))
PART = EnclosurePart(exterior=SQUARE)
PROVENANCE = Provenance(
    source="sigpac", url="https://idem.comunidad.madrid/x.zip", retrieved_at=date(2026, 11, 29)
)


def enclosure(number: int, use: str = "TA", **kwargs: object) -> SigpacEnclosure:
    return SigpacEnclosure(record_number=number, use_code=use, parts=(PART,), srid=25830, **kwargs)  # type: ignore[arg-type]


def layer(
    enclosures: tuple[SigpacEnclosure, ...], discarded: tuple[SigpacDiscard, ...] = ()
) -> MunicipalSigpacEnclosures:
    return MunicipalSigpacEnclosures(
        ine_code="28043",
        name="COLMENAR DE OREJA",
        enclosures=enclosures,
        discarded=discarded,
        provenance=PROVENANCE,
        source_sha256="0" * 64,
        data_date="2025-12-15T15:00:00Z",
    )


def test_parte_exige_anillos_cerrados() -> None:
    with pytest.raises(ValueError, match="cerrado"):
        EnclosurePart(exterior=SQUARE[:-1])
    with pytest.raises(ValueError, match="cerrado"):
        EnclosurePart(exterior=SQUARE, holes=(((0.2, 0.2), (0.3, 0.3), (0.2, 0.2)),))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"record_number": 0}, "empieza en 1"),
        ({"parts": ()}, "no tiene partes"),
        ({"srid": 4258}, "EPSG:4258"),
        ({"use_code": " TA"}, "espacios"),
    ],
)
def test_recinto_rechaza_valores_no_validos(kwargs: dict[str, object], message: str) -> None:
    values: dict[str, object] = {
        "record_number": 1,
        "use_code": "TA",
        "parts": (PART,),
        "srid": 25830,
    }
    values.update(kwargs)
    with pytest.raises(ValueError, match=message):
        SigpacEnclosure(**values)  # type: ignore[arg-type]


def test_uso_conocido_y_huecos() -> None:
    holed = SigpacEnclosure(
        record_number=1,
        use_code="ZZ",
        parts=(
            EnclosurePart(
                exterior=SQUARE, holes=(((0.2, 0.2), (0.2, 0.4), (0.4, 0.4), (0.2, 0.2)),)
            ),
        ),
        srid=25830,
    )
    assert not holed.known_use and holed.has_holes
    assert enclosure(2, "CA").known_use and not enclosure(2).has_holes


def test_recuentos_de_la_capa() -> None:
    result = layer(
        (
            enclosure(1, repaired=True),
            enclosure(2, ""),
            enclosure(4, "ZZ"),
            enclosure(5, "FF"),
            enclosure(6, "ZZ"),
        ),
        (
            SigpacDiscard(3, SigpacDiscardReason.NULL_SHAPE),
            SigpacDiscard(7, SigpacDiscardReason.DELETED_RECORD),
        ),
    )
    assert result.repaired_count == 1
    assert result.empty_use_count == 1
    assert dict(result.unknown_use_counts) == {"FF": 1, "ZZ": 2}
    assert list(result.unknown_use_counts) == ["FF", "ZZ"]
    assert result.discarded_counts == {
        SigpacDiscardReason.NULL_SHAPE: 1,
        SigpacDiscardReason.DELETED_RECORD: 1,
    }
    assert result.with_holes_count == 0


def test_capa_vacia_es_valida() -> None:
    empty = layer(())
    assert empty.enclosures == () and empty.discarded_counts == {}


@pytest.mark.parametrize(
    ("enclosures", "discarded", "message"),
    [
        ((enclosure(2), enclosure(1)), (), "ordenados"),
        ((enclosure(1), enclosure(1)), (), "ordenados"),
        ((enclosure(1),), (SigpacDiscard(1, SigpacDiscardReason.NULL_SHAPE),), "a la vez"),
        (
            (),
            (
                SigpacDiscard(2, SigpacDiscardReason.NULL_SHAPE),
                SigpacDiscard(1, SigpacDiscardReason.NULL_SHAPE),
            ),
            "descartes",
        ),
    ],
)
def test_capa_rechaza_orden_o_registros_repetidos(
    enclosures: tuple[SigpacEnclosure, ...], discarded: tuple[SigpacDiscard, ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        layer(enclosures, discarded)


def test_capa_rechaza_codigo_ine_no_valido() -> None:
    with pytest.raises(ValueError, match="5 dígitos"):
        MunicipalSigpacEnclosures(
            ine_code="2804",
            name="X",
            enclosures=(),
            discarded=(),
            provenance=PROVENANCE,
            source_sha256="0" * 64,
            data_date="",
        )
