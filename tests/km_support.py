"""Intervalos de km del eje principal para los tests anteriores a #904 (ADR 0160)."""

from parcel_intel.domain.indicio_stretches import KmInterval


def k0(*pairs: tuple[float, float]) -> tuple[KmInterval, ...]:
    """Los (inicio, fin) dados, como `KmInterval` del eje 0 (principal)."""
    return tuple(KmInterval(0, a, b) for a, b in pairs)


def pairs(intervals: tuple[KmInterval, ...]) -> tuple[tuple[float, float], ...]:
    """(inicio, fin) de unos intervalos que deben ser todos del eje 0."""
    assert all(i.axis == 0 for i in intervals)
    return tuple((i.start, i.end) for i in intervals)
