"""Historia #1159: la salvedad «sin hitos» se lee entera en la tarjeta de km de Recorre."""

import os
from pathlib import Path

import pytest

from tests.site.encaje import buscar_chrome, medir_recorre

pytestmark = pytest.mark.acceptance


@pytest.mark.parametrize("seguir", [False, True], ids=["sin-seguir", "siguiendo"])
@pytest.mark.parametrize("pantalla", [(360, 640), (375, 667), (375, 812)], ids=str)
def test_ca1_salvedad_entera(tmp_path: Path, pantalla: tuple[int, int], seguir: bool) -> None:
    """Debe leerse entera en 360×640, 375×667 y 375×812, siguiendo y sin seguir, sin tapar la
    atribución ni el aviso de respeto; añadir el caso a `medir_recorre` en
    `tests/site/encaje.py`."""
    chrome = buscar_chrome()
    if chrome is None:
        assert not os.environ.get("CI"), "en CI hace falta Chrome para medir el encaje"
        pytest.skip("sin Chrome: define CHROME para medir el encaje")
    ancho, alto = pantalla
    consulta = "municipio=28091&modo=recorre&via=vp-2809101"
    medida = medir_recorre(chrome, consulta, tmp_path / "perfil", ancho, alto, seguir)
    assert (medida["ancho"], medida["alto"], medida["siguiendo"]) == (ancho, alto, seguir), medida
    # Sin seguir no hay tarjeta de km: solo se comprueba que nada queda tapado.
    assert medida["salvedad"] is seguir, medida
    assert medida["atribucion"] and not medida["atribucion_tapada"], f"atribución tapada: {medida}"
    assert medida["respeto"] and medida["titulo"], medida
