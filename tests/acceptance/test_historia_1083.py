"""Historia #1083 — cambio de fase y publicación de `lote-1` (hija 6 de #1077).

Los criterios que repiten los de la madre reutilizan sus tests (`test_historia_1077.py`). CA4 y CA5
se cumplen tras fusionar (`subir-entrada-publicacion`, `republicar-decisiones`, armado y
`exportar-decisiones`): aquí solo se comprueba su condición previa en el repo.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

from pathlib import Path

import pytest

from parcel_intel.domain import scope
from tests.acceptance import test_historia_1077 as madre

pytestmark = pytest.mark.acceptance


def test_ca1_fase_publicada_y_datos_de_los_tres_municipios() -> None:
    """CA1. Una sola PR, la fusiona el fundador: `lote-1` pasa a `ScopeStage.PUBLISHED` con fecha y dónde consta la decisión (ADR 0166/0168). En la misma PR, `publicar-discrepancias` y `publicar-candidatos` de 28040, 28147 y 28091 en `site/datos` y en `indice.json` (CA5 y CA9 de la madre)."""
    madre.test_ca5_la_tanda_publicada_entra_en_site_datos_y_en_el_indice()
    madre.test_ca9_fase_publicada_con_fecha_y_constancia()


def test_ca2_los_destinos_del_cierre_son_los_publicados() -> None:
    """CA2. `publicar-discrepancias` no falla ningún municipio por traslados (ADR 0148 §7). Así se comprueba que los ids y las huellas publicados son los del despliegue cerrado. `revision-indicios` y `revision-campo` de los tres INE salen con 0."""
    for code in madre.CODES:
        published = set(madre._published(code))
        origins = {step["origen"] for step in madre._transfers(code)}
        destinations = {step["destino"] for step in madre._transfers(code)}
        assert destinations - origins <= published | madre._rejected_ids(code), code


def test_ca3_sin_revisar_sin_acusacion_y_sin_rechazos() -> None:
    """CA3. Lo no revisado sale con la marca habitual de «sin revisar» y sin lenguaje de acusación. Los rechazos vigentes no salen en `site/datos` (ADR 0153). Lo comprueba un test de aceptación sobre `site/datos` (CA4 de la madre)."""
    madre.test_ca4_lo_no_revisado_sale_sin_marca_ni_acusacion_y_sin_rechazos()


def test_ca4_los_tres_ine_dejan_de_estar_en_revision() -> None:
    """CA4. Tras fusionar: `subir-entrada-publicacion` de los tres INE y `republicar-decisiones` sin `entrada_desactualizada` ni `entrada_incompleta`. El siguiente armado deja los tres INE fuera de `municipios_revision` y en `municipios_indicios`, sin mapa de tanda y con `traslados_backoffice@1` desde `curated/` (CA5 de la madre)."""
    assert scope.review_batch_ids() == ()
    assert not scope.unpublished_codes(madre.CODES)


def test_ca5_exportar_decisiones_lee_los_tres_ine() -> None:
    """CA5. El siguiente `exportar-decisiones` normal lee los tres INE, y una segunda pasada no cambia nada (CA6 de la madre)."""
    madre.test_ca6_exportar_decisiones_lee_los_tres_ine()


def test_ca6_licencias_y_sin_osm() -> None:
    """CA6. `REGISTRY.md` confirma, capa por capa, que la licencia de lo publicado del lote permite redistribución (vías pecuarias de la Comunidad de Madrid, Catastro, PNOA, IDEM) y que `vial_osm` no se publica. Un test comprueba que ningún fichero nuevo de `site/datos` lleva señal de OSM (CA7 de la madre)."""
    madre.test_ca7_licencias_confirmadas_y_sin_vial_osm()


def test_ca7_textos_con_la_lista_de_municipios() -> None:
    """CA7. La metodología (`site/metodologia/index.html`) y el ámbito del sitio (`site/index.html` y los textos que citan los municipios del piloto) solo cambian la lista de municipios, con los nombres del límite del IGN, y la fecha. No cambia el tono de «indicios a verificar» ni se nombra a nadie. Test sobre el diff de textos (CA8 de la madre)."""
    madre.test_ca8_los_textos_listan_los_diez_municipios()


def test_ca8_un_test_por_criterio_de_la_madre() -> None:
    """CA8. `tests/acceptance/test_historia_1077.py` con un test por criterio de la madre (los CA1 a CA3 de la madre remiten a los tests de #1081 y #1080)."""
    text = Path(madre.__file__).read_text(encoding="utf-8")
    assert all(f"def test_ca{n}_" in text for n in range(1, 10))
