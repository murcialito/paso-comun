"""Las fixtures versionadas de #168 y #237 son las que genera su `generar.py` (no se editan
a mano)."""

from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar


def test_los_ficheros_versionados_son_los_generados() -> None:
    for relative, text in generar.texts().items():
        path = generar.DIRECTORY / relative
        assert path.read_text(encoding="utf-8") == text, relative


def test_los_ficheros_de_la_doble_revision_son_los_generados() -> None:
    for relative, text in doble.texts().items():
        path = doble.DIRECTORY / relative
        assert path.read_text(encoding="utf-8") == text, relative
