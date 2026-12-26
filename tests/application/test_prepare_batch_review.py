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
        return (
            SimpleNamespace(
                outcome=outcome,
                packages=4,
                watercourse_crossings=0,
                watercourse_warning=None,
                groups=0,
                ambiguous_groups=0,
                groups_warning=None,
            ),
        )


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


# --- Cruces de cauce (historia #1011, ADR 0169) -------------------------------------------------


class _EasementLayers(_Layers):
    def __init__(self, easement_failing: bool = False) -> None:
        super().__init__()
        self.layer_ids: list[tuple[str, ...]] = []
        self.easement_failing = easement_failing

    def execute(self, codes: Sequence[str], layer_ids: Sequence[str] | None = None) -> Any:
        if layer_ids is None:
            return super().execute(codes)
        self.layer_ids.append(tuple(layer_ids))
        failures = (SimpleNamespace(layer_id="servidumbre_cauces", reason="x"),)
        return SimpleNamespace(failures=failures if self.easement_failing else ())


class _CrossingPackages:
    def __init__(self, crossings: int, warning: str | None = None) -> None:
        self.crossings, self.warning = crossings, warning

    def execute(self, codes: Sequence[str]) -> Any:
        return (
            SimpleNamespace(
                outcome="escrito",
                packages=4,
                watercourse_crossings=self.crossings,
                watercourse_warning=self.warning,
                groups=0,
                ambiguous_groups=0,
                groups_warning=None,
            ),
        )


class _Record:
    def __init__(self, outcome: str = "evaluado", raising: bool = False) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.outcome, self.raising = outcome, raising

    def execute(self, codes: Sequence[str]) -> Any:
        self.calls.append(tuple(codes))
        if self.raising:
            raise OSError("secreto")
        return (SimpleNamespace(outcome=self.outcome),)


def test_con_cauces_publica_la_capa_y_escribe_el_fichero_interno_solo_si_hay_cruces() -> None:
    layers, record = _EasementLayers(), _Record()
    use_case = PrepareBatchReviewUseCase(
        layers,  # type: ignore[arg-type]
        _Discrepancies(),  # type: ignore[arg-type]
        _CrossingPackages(2),  # type: ignore[arg-type]
        record,  # type: ignore[arg-type]
    )
    result = use_case.execute("lote", ("28001",))
    assert layers.layer_ids == [("servidumbre_cauces",)]
    assert dict(result.watercourse) == {"28001": 2} and result.warnings == ()
    assert record.calls == [("28001",)]
    sin = _Record()
    PrepareBatchReviewUseCase(
        _EasementLayers(),  # type: ignore[arg-type]
        _Discrepancies(),  # type: ignore[arg-type]
        _CrossingPackages(0),  # type: ignore[arg-type]
        sin,  # type: ignore[arg-type]
    ).execute("lote", ("28001",))
    assert sin.calls == []


def test_un_fallo_de_lo_accesorio_es_un_aviso_fijo_no_un_fallo() -> None:
    use_case = PrepareBatchReviewUseCase(
        _EasementLayers(easement_failing=True),  # type: ignore[arg-type]
        _Discrepancies(),  # type: ignore[arg-type]
        _CrossingPackages(1, warning="aviso fijo"),  # type: ignore[arg-type]
        _Record(raising=True),  # type: ignore[arg-type]
    )
    result = use_case.execute("lote", ("28001",))
    assert result.failures == ()
    reasons = [reason for _, reason in result.warnings]
    assert reasons == [
        "capa de cauces: no se ha podido publicar",
        "fichero interno de cauces: OSError",
        "aviso fijo",
    ]
    assert "secreto" not in str(result.warnings)


def test_sin_colaborador_de_cauces_no_pide_la_capa() -> None:
    layers = _EasementLayers()
    PrepareBatchReviewUseCase(
        layers,  # type: ignore[arg-type]
        _Discrepancies(),  # type: ignore[arg-type]
        _CrossingPackages(1),  # type: ignore[arg-type]
    ).execute("lote", ("28001",))
    assert layers.layer_ids == []


class _GroupPackages:
    def execute(self, codes: Sequence[str]) -> Any:
        return (
            SimpleNamespace(
                outcome="escrito",
                packages=4,
                watercourse_crossings=0,
                watercourse_warning=None,
                groups=2,
                ambiguous_groups=1,
                groups_warning=None,
            ),
        )


def test_los_grupos_de_tramos_se_cuentan_por_municipio() -> None:
    """#1024: los recuentos de grupos y de ambiguos por INE salen del resultado."""
    result = _use_case(_Layers(), _Discrepancies(), _GroupPackages()).execute("lote", ("28001",))
    assert result.failures == ()
    assert dict(result.groups) == {"28001": 2} and dict(result.ambiguous_groups) == {"28001": 1}
