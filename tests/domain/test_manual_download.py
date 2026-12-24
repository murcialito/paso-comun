from parcel_intel.domain.manual_download import (
    MANUAL_SOURCES,
    SCOPE_MUNICIPALITIES,
    Level,
    Scope,
)


def test_ambito_son_diez_ine_ordenados_y_unicos() -> None:
    codes = [m.ine_code for m in SCOPE_MUNICIPALITIES]
    assert len(codes) == 10
    assert codes == sorted(set(codes))
    assert {"28040", "28147", "28091"} <= set(codes)


def test_catalogo_fuentes_ids_unicos_y_rutas_relativas() -> None:
    ids = [s.id for s in MANUAL_SOURCES]
    assert len(ids) == len(set(ids))
    for source in MANUAL_SOURCES:
        assert not source.relative_path.startswith("/")
        assert source.url.startswith("https://")
        assert source.blocks


def test_shapefile_es_necesario_y_por_provincia() -> None:
    shape = next(s for s in MANUAL_SOURCES if s.id == "catastro_shapefile")
    assert shape.level is Level.REQUIRED and shape.blocking
    assert shape.scope is Scope.PROVINCE
