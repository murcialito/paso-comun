"""Unión de lo publicado y la colección revisable (historia #870, ADR 0153)."""

import copy
import dataclasses

import pytest

from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_revisable import (
    REVISABLES_MISMATCH,
    REVISABLES_MISSING,
    RevisableMismatchError,
    merge_revisable,
)
from tests.fixtures.backoffice_indicios.generar import ID_A, ID_B, ID_C, ID_D, mutated
from tests.fixtures.indicios_revision import published_file


def _ids(file: PublishedIndicioFile) -> list[str | None]:
    return [f.identifier for f in file.features]


def _without(file: PublishedIndicioFile, *ids: str) -> PublishedIndicioFile:
    kept = tuple(f for f in file.features if f.identifier not in ids)
    return dataclasses.replace(file, features=kept)


def test_sin_revisable_y_sin_retirados_es_lo_publicado() -> None:
    published = published_file()
    assert merge_revisable(published, None, 0) is published


def test_sin_revisable_con_retirados_falta_la_coleccion() -> None:
    with pytest.raises(RevisableMismatchError, match="faltan los indicios revisables") as error:
        merge_revisable(published_file(), None, 1)
    assert str(error.value) == REVISABLES_MISSING


def test_mismas_features_y_recuento_cero_es_lo_publicado() -> None:
    published = published_file()
    merged = merge_revisable(published, published_file(), 0)
    assert merged == published and merged.retired_by_review == frozenset()


def test_una_feature_mas_va_al_final_marcada_como_retirada() -> None:
    revisable = published_file()
    published = _without(revisable, ID_A)
    merged = merge_revisable(published, revisable, 1)
    assert _ids(merged) == [ID_B, ID_C, ID_D, ID_A]
    assert merged.retired_by_review == frozenset({ID_A})
    assert _ids(published) == [ID_B, ID_C, ID_D]  # no se toca la entrada


def test_las_features_de_mas_van_en_el_orden_de_la_revisable() -> None:
    revisable = published_file()
    merged = merge_revisable(_without(revisable, ID_B, ID_A), revisable, 2)
    assert _ids(merged) == [ID_C, ID_D, ID_A, ID_B]
    assert merged.retired_by_review == frozenset({ID_A, ID_B})


@pytest.mark.parametrize("count", [0, 2])
def test_recuento_distinto_del_de_features_de_mas_es_otra_publicacion(count: int) -> None:
    revisable = published_file()
    with pytest.raises(RevisableMismatchError) as error:
        merge_revisable(_without(revisable, ID_A), revisable, count)
    assert str(error.value) == REVISABLES_MISMATCH


def test_con_la_misma_coleccion_y_un_recuento_positivo_es_otra_publicacion() -> None:
    with pytest.raises(RevisableMismatchError) as error:
        merge_revisable(published_file(), published_file(), 1)
    assert str(error.value) == REVISABLES_MISMATCH


def test_una_publicada_de_huella_distinta_es_otra_publicacion() -> None:
    other = published_file(mutated(["features", 1, "properties", "confianza"], "alta"))
    published = published_file()
    with pytest.raises(RevisableMismatchError) as error:
        merge_revisable(published, other, 0)
    assert str(error.value) == REVISABLES_MISMATCH


def test_una_publicada_que_no_esta_en_la_revisable_es_otra_publicacion() -> None:
    revisable = _without(published_file(), ID_D)
    with pytest.raises(RevisableMismatchError) as error:
        merge_revisable(published_file(), revisable, 0)
    assert str(error.value) == REVISABLES_MISMATCH


def test_los_mensajes_no_repiten_ids_ni_valores() -> None:
    revisable = published_file()
    for message in (REVISABLES_MISMATCH, REVISABLES_MISSING):
        assert not any(i in message for i in (ID_A, ID_B, ID_C, ID_D))
    assert copy.deepcopy(revisable) == revisable
