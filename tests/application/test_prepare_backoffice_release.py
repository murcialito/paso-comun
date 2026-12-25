"""Tests unitarios de `PrepareBackofficeReleaseUseCase` (historia #651), con dobles de los dos
casos de uso que compone y del directorio."""

from collections.abc import Iterable, Mapping
from typing import Literal

from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
    AssembleResult,
)
from parcel_intel.application.build_indicio_packages import (
    BuildIndicioPackagesUseCase,
    IndicioPackagesResult,
)
from parcel_intel.application.prepare_backoffice_release import (
    ArmingFailure,
    PrepareBackofficeReleaseUseCase,
)
from parcel_intel.domain.backoffice_release import (
    FileDigest,
    ReleaseStateError,
    deployment_fingerprint,
)
from parcel_intel.ports.backoffice_deployment import MunicipalDeployment, MunicipalPackageFiles
from parcel_intel.ports.errors import (
    BackofficeDeploymentMissingPackagesError,
    BackofficeDeploymentRejectedError,
)

H1 = "1" * 64
Outcome = Literal["escrito", "sin_indicios", "fallo"]


class FakeIndicios(BuildIndicioPackagesUseCase):
    def __init__(self, outcomes: Mapping[str, Outcome]) -> None:
        self._outcomes = outcomes

    def execute(self, municipality_codes: Iterable[str]) -> tuple[IndicioPackagesResult, ...]:
        return tuple(
            IndicioPackagesResult(code, self._outcomes[code], reason="secreto")
            for code in municipality_codes
        )


class FakeAssembler(AssembleBackofficeDeploymentUseCase):
    def __init__(self, error: Exception | None = None) -> None:
        self._error = error
        self.calls: list[tuple[tuple[str, ...], tuple[str, ...]]] = []

    def execute(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
        review_batches: tuple[str, ...] = (),
    ) -> AssembleResult:
        self.calls.append((tuple(municipality_codes), tuple(indicio_codes)))
        if self._error is not None:
            raise self._error
        return AssembleResult(
            tuple(MunicipalDeployment(c, 2, 10) for c in municipality_codes),
            2 * (len(municipality_codes) + len(indicio_codes)),
            tuple(MunicipalDeployment(c, 3, 20, "indicios") for c in indicio_codes),
        )


class FakeDirectory:
    def source_problems(self) -> tuple[str, ...]:
        return ()

    def read_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return None

    def read_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return None

    def read_strip_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return None

    def package_municipalities(self) -> tuple[str, ...]:
        return ("28043", "28052")

    def strip_package_municipalities(self) -> tuple[str, ...]:
        return ()

    def read_review_indicio_packages(self, municipality_code: str) -> MunicipalPackageFiles | None:
        return None

    def review_indicio_package_municipalities(self) -> tuple[str, ...]:
        return ()

    def assembled_file_digests(self) -> tuple[FileDigest, ...]:
        return (FileDigest("a", H1),)

    def assemble(
        self,
        municipality_codes: tuple[str, ...],
        indicio_codes: tuple[str, ...] = (),
        strip_codes: tuple[str, ...] = (),
        transfers: Mapping[tuple[str, str], Mapping[str, object]] = {},  # noqa: B006
        *,
        scope_document: Mapping[str, object],
        review_indicio_codes: tuple[str, ...] = (),
    ) -> tuple[MunicipalDeployment, ...]:
        raise AssertionError("no se arma aquí")


class FakeState:
    def __init__(self, document: Mapping[str, object] | None, error: bool = False) -> None:
        self._document = document
        self._error = error

    def read(self) -> Mapping[str, object] | None:
        if self._error:
            raise ReleaseStateError("estado", "no se puede leer como JSON")
        return self._document


def _use_case(
    outcomes: Mapping[str, Outcome],
    assembler: FakeAssembler | None = None,
    state: FakeState | None = None,
) -> PrepareBackofficeReleaseUseCase:
    return PrepareBackofficeReleaseUseCase(
        FakeIndicios(outcomes), assembler or FakeAssembler(), FakeDirectory(), state
    )


def test_ok_deja_fuera_los_municipios_sin_indicios_y_usa_todos_los_candidatos() -> None:
    assembler = FakeAssembler()
    result = _use_case({"28043": "escrito", "28052": "sin_indicios"}, assembler).execute(
        None, ("28043", "28052")
    )
    assert result.phase == "ok"
    assert assembler.calls == [(("28043", "28052"), ("28043",))]
    assert result.without_indicios == ("28052",)
    assert result.summary is not None
    assert result.summary.sin_cambios is False
    assert result.summary.ficheros == 6 and result.summary.bytes == 40


def test_un_fallo_de_generacion_no_arma() -> None:
    assembler = FakeAssembler()
    result = _use_case({"28043": "fallo"}, assembler).execute(("28043",), ("28043",))
    assert (result.phase, result.failed_municipality) == ("generacion", "28043")
    assert assembler.calls == []
    assert "secreto" not in repr(result)


def test_armado_rechazado_da_recuentos_por_tipo_y_municipio() -> None:
    error = BackofficeDeploymentRejectedError(
        (
            "28043/ID-SECRETO.json: clave",
            "28043/indice.json: otra",
            "indicios 28043/x.json: otra",
            "public/paquetes: ya trae",
        )
    )
    result = _use_case({"28043": "escrito"}, FakeAssembler(error)).execute(("28043",), ("28043",))
    assert result.phase == "armado"
    assert result.arming_failures == (
        ArmingFailure("candidatos", "28043", 2),
        ArmingFailure("despliegue", "", 1),
        ArmingFailure("indicios", "28043", 1),
    )
    assert "ID-SECRETO" not in repr(result)


def test_faltan_paquetes_y_nada_que_armar() -> None:
    error = BackofficeDeploymentMissingPackagesError("28043")
    result = _use_case({}, FakeAssembler(error)).execute(("28043",), ())
    assert result.arming_failures == (ArmingFailure("candidatos", "28043", 1),)
    empty = _use_case({"28043": "sin_indicios"}).execute((), ("28043",))
    assert empty.phase == "armado"


def test_estado_con_la_misma_huella_no_tiene_cambios_y_otro_si() -> None:
    current = deployment_fingerprint([FileDigest("a", H1)])
    state: dict[str, object] = {
        "esquema": "estado_backoffice@1",
        "commit_publico": "a" * 40,
        "huella_despliegue": current,
        "version_worker": "",
        "municipios": [],
        "municipios_indicios": [],
    }
    same = _use_case({"28043": "escrito"}, state=FakeState(state)).execute(None, ("28043",))
    assert same.summary is not None and same.summary.sin_cambios is True
    state["huella_despliegue"] = "f" * 64
    other = _use_case({"28043": "escrito"}, state=FakeState(state)).execute(None, ("28043",))
    assert other.summary is not None and other.summary.sin_cambios is False
    absent = _use_case({"28043": "escrito"}, state=FakeState(None)).execute(None, ("28043",))
    assert absent.summary is not None and absent.summary.sin_cambios is False


def test_estado_no_valido_o_ilegible() -> None:
    bad = _use_case({"28043": "escrito"}, state=FakeState({"x": 1})).execute(None, ("28043",))
    assert (bad.phase, bad.state_field) == ("estado", "claves")
    unreadable = _use_case({"28043": "escrito"}, state=FakeState(None, True)).execute(
        None, ("28043",)
    )
    assert unreadable.phase == "estado"
