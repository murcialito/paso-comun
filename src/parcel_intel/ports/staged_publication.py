"""Publicación en dos fases (historia #1156): preparar sin tocar lo publicado y colocar después."""

from typing import Protocol, TypeVar

T_co = TypeVar("T_co", covariant=True)


class StagedPublication(Protocol[T_co]):
    """Ficheros ya serializados, validados y escritos en temporales junto a su destino.

    `commit` los coloca (renombres en el mismo directorio) y devuelve el resumen; `discard`
    borra los temporales sin tocar lo publicado. Una vez colocados, `discard` no hace nada.
    """

    def commit(self) -> T_co:
        """Coloca los ficheros preparados en su sitio."""
        ...

    def discard(self) -> None:
        """Borra los temporales que queden sin colocar."""
        ...
