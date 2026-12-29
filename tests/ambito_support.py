"""Ámbito de los tests escritos sobre el piloto (#1083).

El ámbito publicado crece por tandas (ADR 0166). Un test que comprueba el comportamiento sobre las
fixtures del piloto, o el de una tanda en revisión, no puede depender de qué tandas estén ya
publicadas: la fixture `solo_piloto_publicado` deja publicada solo la primera tanda y las demás en
`revision`, como permite `domain/scope.py`.
"""

import sys
from collections.abc import Iterator
from dataclasses import replace
from types import FunctionType

import pytest

from parcel_intel.domain import cadastre_codes, scope


def _replace_defaults(
    patch: pytest.MonkeyPatch, function: FunctionType, old: object, new: object
) -> None:
    """Los valores por defecto se fijaron al definir la función."""
    if function.__defaults__ and old in function.__defaults__:
        patch.setattr(
            function, "__defaults__", tuple(new if d == old else d for d in function.__defaults__)
        )
    if function.__kwdefaults__ and old in function.__kwdefaults__.values():
        patch.setattr(
            function,
            "__kwdefaults__",
            {k: new if v == old else v for k, v in function.__kwdefaults__.items()},
        )


def _first_batch_only(patch: pytest.MonkeyPatch) -> None:
    first = scope.SCOPE_BATCHES[0]
    pilot = scope.batch_codes(first.batch_id)
    entries = (
        cadastre_codes.CADASTRE_MUNICIPALITIES + cadastre_codes.PREPARATION_CADASTRE_MUNICIPALITIES
    )
    # Las constantes derivadas del ámbito se copiaron al importar cada módulo.
    replacements: tuple[tuple[object, object], ...] = (
        (scope.published_codes(), pilot),
        (cadastre_codes.CADASTRE_MUNICIPALITIES, tuple(e for e in entries if e.ine_code in pilot)),
        (
            cadastre_codes.PREPARATION_CADASTRE_MUNICIPALITIES,
            tuple(e for e in entries if e.ine_code not in pilot),
        ),
    )
    batches = tuple(replace(b, stage=scope.ScopeStage.REVIEW) for b in scope.SCOPE_BATCHES[1:])
    patch.setattr(scope, "SCOPE_BATCHES", (first, *batches))
    modules = [m for n, m in list(sys.modules.items()) if n.startswith(("parcel_intel", "tests."))]
    # Vacía con todo publicado: se sustituye en su módulo (una tupla vacía no identifica nada).
    patch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", replacements[2][1])
    for old, new in replacements:
        if not old:
            continue
        for module in modules:
            for attribute, value in list(vars(module).items()):
                if attribute == "SCOPE_MUNICIPALITY_CODES":
                    continue  # todo el ámbito: coincide con lo publicado solo cuando todo lo está
                if isinstance(value, tuple) and value == old:
                    patch.setattr(module, attribute, new)
                elif isinstance(value, FunctionType):
                    _replace_defaults(patch, value, old, new)


@pytest.fixture(scope="module")
def solo_piloto_publicado() -> Iterator[None]:
    import parcel_intel.cli.main  # noqa: F401  (carga las constantes antes de sustituirlas)

    with pytest.MonkeyPatch.context() as patch:
        _first_batch_only(patch)
        yield
