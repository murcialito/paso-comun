"""Regla de las marcas de aprobación reales (historia #1098, CA2).

Sobre una marca real se comprueba que casa con la huella calculada y que `comentario` es la URL de
un comentario de este repo. No se fija cuál ni su fecha: renovar una marca no toca tests.
"""

import re
from collections.abc import Mapping
from datetime import date

from parcel_intel.domain.public_card import TextValidation

URL_COMENTARIO = re.compile(
    r"https://github\.com/murcialito/paso-comun/(?:issues|pull)/\d+#issuecomment-\d+"
)


def assert_url_comentario(url: str) -> None:
    assert URL_COMENTARIO.fullmatch(url), f"no es un comentario del repo: {url!r}"


def assert_marca(mark: object, current_hash: str) -> None:
    """`mark` es un `TextValidation` (dominio) o la entrada de un `validaciones.json`."""
    assert mark is not None, "falta la marca de aprobación"
    if isinstance(mark, Mapping):
        text_hash, url, when = mark["sha256"], mark["comentario"], date.fromisoformat(mark["fecha"])
    else:
        assert isinstance(mark, TextValidation)
        text_hash, url, when = mark.text_hash, mark.validation_url, mark.validated_by_founder
    assert text_hash == current_hash, "la marca no casa con la huella del texto"
    assert_url_comentario(url)
    assert isinstance(when, date)


# Algunas marcas antiguas del código no son un enlace a un comentario (PR sin ancla, «#N
# issuecomment-M» o la sesión local en la que el fundador aprobó). Siguen identificando la
# aprobación; no se admite cualquier cadena.
REFERENCIA_APROBACION = re.compile(
    r"https://github\.com/murcialito/paso-comun/(?:issues|pull)/\d+(?:#issuecomment-\d+)?"
    r"|#\d+ issuecomment-\d+"
    r"|sesión local del fundador \(\d{4}-\d{2}-\d{2}.*"
)


def assert_referencia_aprobacion(url: str) -> None:
    assert REFERENCIA_APROBACION.fullmatch(url), f"no identifica una aprobación: {url!r}"
