"""Dobles de `pasada-publicacion` (historia #1096): git, pasos y lanzador de la republicación."""

from collections.abc import Sequence

from parcel_intel.ports.errors import PrivateDataUnavailable
from parcel_intel.ports.publication_pass import EvidenceOutcome, UploadOutcome

HEAD = "a" * 40


class FakeGit:
    def __init__(self) -> None:
        self.branch = "main"
        self.head = HEAD
        self.remote = HEAD
        self.dirty: tuple[str, ...] = ()
        self.site_changes: tuple[str, ...] = ()
        self.calls: list[str] = []

    def fetch(self) -> None:
        self.calls.append("fetch")

    def current_branch(self) -> str:
        return self.branch

    def head_commit(self) -> str:
        return self.head

    def remote_main_commit(self) -> str:
        return self.remote

    def pending_changes(self, paths: Sequence[str]) -> tuple[str, ...]:
        return self.site_changes if tuple(paths) == ("site/datos",) else self.dirty


class FakeLauncher:
    command = "gh workflow run republicar-decisiones.yml -R x/y -f forzar=true"

    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.launched = 0

    def launch(self) -> bool:
        self.launched += 1
        return self.ok


class FakeSteps:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.discrepancy_failures: tuple[str, ...] = ()
        self.candidate_failures: set[str] = set()
        self.evidence: dict[str, EvidenceOutcome] = {}
        self.assembly: tuple[str, ...] = ()
        self.rehearsal: dict[str, str] = {}
        self.crossings: set[str] = set()
        self.without_indicios: set[str] = set()
        self.upload_results: dict[str, tuple[UploadOutcome, ...]] = {}
        self.raising: dict[str, Exception] = {}
        self.no_access = False

    def _log(self, name: str, codes: Sequence[str]) -> None:
        self.calls.append((name, tuple(codes)))

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def uploads(self) -> list[str]:
        return [name for name in self.names() if name.startswith("subir")]

    def publish_discrepancies(self, codes: Sequence[str]) -> tuple[str, ...]:
        self._log("discrepancias", codes)
        return self.discrepancy_failures

    def publish_candidates(self, code: str) -> bool:
        self._log("candidatos", (code,))
        return code not in self.candidate_failures

    def build_evidence_packages(self, codes: Sequence[str]) -> dict[str, EvidenceOutcome]:
        self._log("paquete", codes)
        return {code: self.evidence.get(code, "escrito") for code in codes}

    def check_assembly(self, candidate_codes: Sequence[str]) -> tuple[str, ...]:
        self._log("armado", candidate_codes)
        return self.assembly

    def has_indicios(self, code: str) -> bool:
        return code not in self.without_indicios

    def rehearse(self, code: str, commit: str) -> str | None:
        self._log("ensayo", (code,))
        return self.rehearsal.get(code)

    def has_crossings(self, code: str) -> bool:
        return code in self.crossings

    def _upload(self, name: str, codes: Sequence[str]) -> tuple[UploadOutcome, ...]:
        self._log(name, codes)
        if self.no_access:
            raise PrivateDataUnavailable()
        if name in self.raising:
            raise self.raising[name]
        default = tuple(UploadOutcome(code, "subido") for code in codes)
        return self.upload_results.get(name, default)

    def upload_packages(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        return self._upload("subir-paquetes", codes)

    def upload_crossings(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        return self._upload("subir-cruces", codes)

    def upload_inputs(self, codes: Sequence[str], commit: str) -> tuple[UploadOutcome, ...]:
        return self._upload("subir-entradas", codes)

    def upload_historic(self, commit: str) -> UploadOutcome:
        return self._upload("subir-historico", ("histórico",))[0]
