"""Caso de uso: la pasada de publicación en un solo comando (historia #1096, hija 3 de #1094;
ADR 0146 y ADR 0055 §5).

Ordena los pasos y decide cuándo parar: guardas de git, publicar, comprobar en local (paquetes,
armado y ensayo de la republicación), subir al repo privado y lanzar la republicación. Nada se
sube si publicar cambia `site/datos` o falla una comprobación. Los mensajes solo llevan INE,
recuentos, textos fijos y ficheros de `site/datos`."""

from collections.abc import Callable, Sequence

from parcel_intel.ports.errors import GitWorkspaceError, PrivateDataUnavailable
from parcel_intel.ports.publication_pass import (
    GitWorkspace,
    PublicationSteps,
    RepublicationLauncher,
    UploadOutcome,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_SITE_CHANGED = 3

GUARDED_PATHS = ("src", "site", "curated")
SITE_DATA = "site/datos"
Report = Callable[[str], None]


class PublicationPassUseCase:
    def __init__(
        self,
        git: GitWorkspace,
        steps: PublicationSteps,
        launcher: RepublicationLauncher,
        report: Report,
        report_error: Report,
        *,
        no_access_message: str,
    ) -> None:
        self._git = git
        self._steps = steps
        self._launcher = launcher
        self._report = report
        self._error = report_error
        self._no_access = no_access_message

    def execute(self, codes: Sequence[str]) -> int:
        try:
            commit = self._guards()
            if commit is None:
                return EXIT_FAILED
            if not self._publish(codes):
                return EXIT_FAILED
            changed = self._git.pending_changes((SITE_DATA,))
        except GitWorkspaceError:
            self._error("no se pudo consultar git; no se ha subido nada")
            return EXIT_FAILED
        if changed:
            self._report("publicar ha cambiado estos ficheros:")
            for path in changed:
                self._report(f"  {path}")
            self._report(
                "Llévalos a `main` en una PR (la fusiona el fundador) y vuelve a lanzar "
                "`pasada-publicacion`. No se ha subido nada."
            )
            return EXIT_SITE_CHANGED
        checked = self._check(codes, commit)
        if checked is None:
            return EXIT_FAILED
        return self._upload(codes, *checked, commit)

    def _guards(self) -> str | None:
        """El commit de `HEAD`, o `None` (ya dicho el motivo) si no se puede publicar."""
        self._git.fetch()
        head = self._git.head_commit()
        problems = []
        if self._git.current_branch() != "main":
            problems.append("la rama no es `main`")
        if head != self._git.remote_main_commit():
            problems.append("`HEAD` no es `origin/main`")
        if self._git.pending_changes(GUARDED_PATHS):
            problems.append("hay cambios sin commit en src/, site/ o curated/")
        for problem in problems:
            self._error(f"no se publica: {problem}")
        return None if problems else head

    def _publish(self, codes: Sequence[str]) -> bool:
        self._report("publicando")
        failed = self._steps.publish_discrepancies(codes)
        if failed:
            self._fail("publicar-discrepancias", failed)
            return False
        failed = tuple(code for code in codes if not self._steps.publish_candidates(code))
        if failed:
            self._fail("publicar-candidatos", failed)
            return False
        return True

    def _fail(self, step: str, codes: Sequence[str]) -> None:
        for code in codes:
            self._error(f"FALLO {step} {code}")
        self._error("no se ha subido nada")

    def _check(
        self, codes: Sequence[str], commit: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
        """Los municipios con paquetes de candidatos y los que tienen entrada de publicación, o
        `None` si alguna comprobación falla."""
        self._report("comprobando en local")
        outcomes = self._steps.build_evidence_packages(codes)
        failed = [code for code in codes if outcomes.get(code, "fallo") == "fallo"]
        if failed:
            self._fail("paquete-evidencia", failed)
            return None
        with_packages = tuple(code for code in codes if outcomes[code] == "escrito")
        problems = self._steps.check_assembly(with_packages)
        if problems:
            self._fail("preparar-despliegue-backoffice", problems)
            return None
        with_indicios = tuple(code for code in codes if self._steps.has_indicios(code))
        for code in codes:
            if code not in with_indicios:
                self._report(f"{code}: sin indicios publicados, no se sube entrada")
        rehearsed = [(code, self._steps.rehearse(code, commit)) for code in with_indicios]
        broken = [(code, reason) for code, reason in rehearsed if reason is not None]
        if broken:
            self._fail("ensayo republicar-decisiones", [f"{c} ({r})" for c, r in broken])
            return None
        return with_packages, with_indicios

    def _upload(
        self,
        codes: Sequence[str],
        with_packages: Sequence[str],
        with_indicios: Sequence[str],
        commit: str,
    ) -> int:
        self._report("subiendo al repo privado")
        pending: list[str] = []
        with_crossings = tuple(code for code in codes if self._steps.has_crossings(code))
        plan: tuple[tuple[str, Sequence[str], Callable[[], tuple[UploadOutcome, ...]]], ...] = (
            (
                "subir-paquetes",
                with_packages,
                lambda: self._steps.upload_packages(with_packages, commit),
            ),
            (
                "subir-cruces",
                with_crossings,
                lambda: self._steps.upload_crossings(with_crossings, commit),
            ),
            (
                "subir-entrada-publicacion",
                with_indicios,
                lambda: self._steps.upload_inputs(with_indicios, commit),
            ),
            (
                "subir-cache-historica",
                ("histórico",),
                lambda: (self._steps.upload_historic(commit),),
            ),
        )
        try:
            for step, labels, upload in plan:
                if not labels:
                    continue
                try:
                    results = upload()
                except PrivateDataUnavailable:
                    raise
                except Exception:  # noqa: BLE001 - cualquier fallo de un paso: sigue con el resto
                    results = tuple(UploadOutcome(label, "fallo") for label in labels)
                for result in results:
                    if result.status == "fallo":
                        pending.append(f"{step} {result.label}")
                        detail = f": {result.reason}" if result.reason else ""
                        self._error(f"FALLO {step} {result.label}{detail}")
                    else:
                        shown = "sin cambios" if result.status == "sin_cambios" else "subido"
                        self._report(f"{step} {result.label}: {shown}")
        except PrivateDataUnavailable:
            self._error(self._no_access)
            return EXIT_FAILED
        if pending:
            self._error(f"queda por subir: {', '.join(pending)}")
            self._error("no se ha lanzado la republicación")
            return EXIT_FAILED
        return self._launch()

    def _launch(self) -> int:
        if not self._launcher.launch():
            self._error("no se pudo lanzar la republicación; lánzala a mano:")
            self._error(f"  {self._launcher.command}")
            return EXIT_FAILED
        self._report(
            "republicación lanzada; la PR de republicación, si la hay, la fusiona el fundador"
        )
        return EXIT_OK
