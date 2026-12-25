"""`PrepareBatchReviewUseCase` (historia #988, ADR 0168): capas -> discrepancias -> paquetes por
municipio, con un fallo en una fase que no sigue a la siguiente."""

from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

from parcel_intel.application.prepare_batch_review import PrepareBatchReviewUseCase


class _Layers:
    def __init__(self, failing: set[str] = frozenset(), raising: set[str] = frozenset()) -> None:  # type: ignore[assignment]
        self.failing, self.raising, self.calls = failing, raising, []  # type: ignore[var-annotated]

    def execute(self, codes: Sequence[str]) -> Any:
        (code,) = codes
        self.calls.append(code)
        if code in self.raising:
            raise OSError("secreto")
        failures = (SimpleNamespace(layer_id="camino_actual", reason="sin capa"),)
        return SimpleNamespace(failures=failures if code in self.failing else ())


class _Discrepancies:
    def __init__(self, empty: set[str] = frozenset(), failing: set[str] = frozenset()) -> None:  # type: ignore[assignment]
        self.empty, self.failing, self.calls = empty, failing, []  # type: ignore[var-annotated]

    def execute(self, codes: Sequence[str]) -> Any:
        (code,) = codes
        self.calls.append(code)
        return SimpleNamespace(
            failures=("x",) if code in self.failing else (),
            published=() if code in self.empty or code in self.failing else ("f",),
        )


class _Packages:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def execute(self, codes: Sequence[str]) -> Any:
        (code,) = codes
        self.calls.append(code)
        outcome = "fallo" if code == "28003" else "escrito"
        return (SimpleNamespace(outcome=outcome, packages=4),)


def _use_case(layers: Any, discrepancies: Any, packages: Any) -> PrepareBatchReviewUseCase:
    return PrepareBatchReviewUseCase(layers, discrepancies, packages)


def test_encadena_las_tres_fases_por_municipio() -> None:
    packages = _Packages()
    result = _use_case(_Layers(), _Discrepancies(), packages).execute("lote", ("28001", "28002"))
    assert result.failures == ()
    assert dict(result.indicios) == {"28001": 4, "28002": 4}
    assert packages.calls == ["28001", "28002"]


def test_un_fallo_de_fase_no_sigue_a_la_siguiente_y_no_filtra_valores() -> None:
    layers = _Layers(failing={"28001"}, raising={"28002"})
    discrepancies = _Discrepancies(failing={"28004"})
    packages = _Packages()
    result = _use_case(layers, discrepancies, packages).execute(
        "lote", ("28001", "28002", "28003", "28004")
    )
    reasons = dict(result.failures)
    assert reasons["28001"] == "capas: camino_actual: sin capa"
    assert reasons["28002"] == "capas: OSError"
    assert reasons["28003"] == "paquetes: no se han podido escribir"
    assert reasons["28004"] == "discrepancias: no se han podido preparar"
    assert "secreto" not in str(result.failures)
    assert discrepancies.calls == ["28003", "28004"]
    assert packages.calls == ["28003"]


def test_sin_indicios_publicables_no_hay_paquetes_pero_no_falla() -> None:
    packages = _Packages()
    result = _use_case(_Layers(), _Discrepancies(empty={"28001"}), packages).execute(
        "lote", ("28001",)
    )
    assert result.failures == () and dict(result.indicios) == {"28001": 0}
    assert packages.calls == []
