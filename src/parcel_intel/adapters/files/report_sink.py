"""Escritura de los informes por destinatario (historia #571, ADR 0162).

Disposición, solo bajo `<salida>`:

    <salida>/<destinatario>/<ine>.html
    <salida>/<destinatario>/<ine>-anexos/NN-<candidate_id>.html
    <salida>/<destinatario>/indice.html

El destinatario, el código INE y cada nombre de anexo se validan antes de formar ninguna
ruta. Atómico por informe: los anexos van a un directorio temporal y el cuerpo a un fichero
temporal, los dos dentro de `<destinatario>/`; después el directorio de anexos anterior se
aparta, el nuevo ocupa su sitio y `os.replace` pone el cuerpo. Si algo falla se deshace el
cambio y quedan el informe y los anexos anteriores, nunca una mezcla.
"""

import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.domain.report_document import ANNEX_FILE_RE, is_recipient_id
from parcel_intel.ports.errors import ReportSinkError

_CODE_RE = re.compile(r"[0-9]{5}")
_WRITE_ERROR = "error de escritura en el directorio de salida"


def _write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


class FileReportSink:
    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir

    def _directory(self, recipient_id: str) -> Path:
        if not is_recipient_id(recipient_id):
            raise ReportSinkError("destinatario no válido")
        return self._output_dir / recipient_id

    def write_report(
        self,
        recipient_id: str,
        municipality_code: str,
        html: str,
        annexes: Sequence[tuple[str, str]],
    ) -> str:
        directory = self._directory(recipient_id)
        if not _CODE_RE.fullmatch(municipality_code):
            raise ReportSinkError("código de municipio no válido")
        prefix = f"{municipality_code}-anexos/"
        names = [name for name, _ in annexes]
        if len(set(names)) != len(names) or not all(
            ANNEX_FILE_RE.fullmatch(name) and name.startswith(prefix) for name in names
        ):
            raise ReportSinkError("nombre de anexo no válido")
        target = directory / f"{municipality_code}.html"
        annex_dir = directory / f"{municipality_code}-anexos"
        staged: Path | None = None
        body: str | None = None
        previous: Path | None = None
        installed = False
        try:
            directory.mkdir(parents=True, exist_ok=True)
            staged = Path(tempfile.mkdtemp(dir=directory, prefix=".informe-"))
            for name, text in annexes:
                _write_text(staged / name[len(prefix) :], text)
            fd, body = tempfile.mkstemp(dir=directory, prefix=".informe-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(html)
            if annex_dir.exists():
                previous = Path(tempfile.mkdtemp(dir=directory, prefix=".anterior-"))
                previous.rmdir()
                os.rename(annex_dir, previous)
            os.rename(staged, annex_dir)
            staged = None
            installed = True
            os.replace(body, target)
            body = None
        except OSError as error:
            self._roll_back(annex_dir, previous, installed)
            previous = None
            raise ReportSinkError(_WRITE_ERROR) from error
        finally:
            if staged is not None:
                shutil.rmtree(staged, ignore_errors=True)
            if body is not None:
                Path(body).unlink(missing_ok=True)
            if previous is not None:
                shutil.rmtree(previous, ignore_errors=True)
        return str(target)

    @staticmethod
    def _roll_back(annex_dir: Path, previous: Path | None, installed: bool) -> None:
        """Devuelve el directorio de anexos anterior a su sitio (o quita el nuevo)."""
        try:
            if installed:
                shutil.rmtree(annex_dir, ignore_errors=True)
            if previous is not None and previous.exists():
                os.rename(previous, annex_dir)
        except OSError:
            pass

    def write_index(self, recipient_id: str, html: str) -> str:
        directory = self._directory(recipient_id)
        target = directory / "indice.html"
        temporary: str | None = None
        try:
            directory.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=directory, prefix=".indice-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(html)
            os.replace(temporary, target)
            temporary = None
        except OSError as error:
            raise ReportSinkError(_WRITE_ERROR) from error
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
        return str(target)
