from datetime import date

from parcel_intel.application.list_pending_downloads import (
    list_pending_downloads,
    render_markdown,
)
from parcel_intel.domain.manual_download import DownloadState, Municipality

MUNIS = [Municipality("28043", "Colmenar de Oreja"), Municipality("28013", "Aranjuez")]


def test_estados_y_fechas() -> None:
    present = {
        ("catastro_historico", "28043"): (date(2026, 11, 27), 3),
        ("catastro_shapefile", ""): (date(2026, 11, 27), 1),
    }
    statuses = list_pending_downloads(MUNIS, present)
    historico = [s for s in statuses if s.source.id == "catastro_historico"]
    assert [s.municipalities[0].ine_code for s in historico] == ["28013", "28043"]
    assert [s.state for s in historico] == [DownloadState.OPTIONAL_MISSING, DownloadState.PRESENT]
    assert historico[1].modified == date(2026, 11, 27)
    shape = next(s for s in statuses if s.source.id == "catastro_shapefile")
    assert shape.state is DownloadState.PRESENT and len(shape.municipalities) == 2


def test_shapefile_ausente_es_falta_y_se_lista_una_vez() -> None:
    statuses = list_pending_downloads(MUNIS, {})
    shapes = [s for s in statuses if s.source.id == "catastro_shapefile"]
    assert len(shapes) == 1 and shapes[0].state is DownloadState.MISSING


def test_render_determinista_con_enlace_ruta_y_bloqueo() -> None:
    first = render_markdown(list_pending_downloads(MUNIS, {}))
    second = render_markdown(list_pending_downloads(list(reversed(MUNIS)), {}))
    assert first == second
    assert "https://" in first and "data/raw/catastro_shapefile/" in first
    assert "Bloquea: bloquea" in first and "Bloquea: no bloquea" in first
