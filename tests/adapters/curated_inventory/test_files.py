"""Historia #238: lectura estricta de `curated/inventario/estado.json`."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_inventory import CuratedInventoryStatusFile
from parcel_intel.domain.inventory_status import InventoryState
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.ports.inventory_status import InventoryStatusFileError

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")

HOY = date(2026, 12, 15)
REPO = Path(__file__).resolve().parents[3]


def _write(tmp_path: Path, document: object) -> CuratedInventoryStatusFile:
    path = tmp_path / "estado.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return CuratedInventoryStatusFile(path, today=lambda: HOY)


def _doc(*municipios: dict[str, object]) -> dict[str, object]:
    return {"formato": "inventario_caminos@1", "municipios": list(municipios)}


def _m(**extra: object) -> dict[str, object]:
    return {"ine": "28043", "estado": "sin_localizar", "fecha": "2026-11-25", **extra}


def test_el_fichero_curado_del_repo_es_valido() -> None:
    catalog = CuratedInventoryStatusFile(REPO / "curated/inventario/estado.json").load()
    codes = [s.ine_code for s in catalog.statuses]
    assert len(codes) == len(set(codes)) == 10 and set(HITO_MUNICIPALITY_CODES) <= set(codes)
    assert {s.state for s in catalog.statuses} == {InventoryState.NOT_FOUND}
    assert {s.status_date for s in catalog.statuses} == {date(2026, 11, 25), date(2026, 12, 28)}


def test_lee_los_tres_estados(tmp_path: Path) -> None:
    catalog = _write(
        tmp_path,
        _doc(
            _m(),
            _m(ine="28013", estado="publicado", enlace="https://example.org/i.pdf"),
            _m(ine="28019", estado="solicitado"),
        ),
    ).load()
    assert [s.state for s in catalog.statuses] == list(InventoryState)


@pytest.mark.parametrize(
    ("document", "motivo"),
    [
        (_doc(_m(), _m(), _m(estado="otro")), "municipio 3: estado"),
        (_doc(_m(titular="X", refcat="Y")), "municipio 1: 2 claves desconocidas"),
        (_doc(_m(estado="publicado")), "municipio 1: enlace: obligatorio"),
        (_doc(_m(estado="publicado", enlace="http://e.org")), "municipio 1: enlace: debe ser"),
        (_doc(_m(estado="solicitado", enlace="https://e.org")), "municipio 1: enlace: no se"),
        (_doc(_m(fecha="25/11/2026")), "municipio 1: fecha no es una fecha ISO"),
        (_doc(_m(fecha="2027-01-01")), "municipio 1: fecha posterior a hoy"),
        (_doc({"ine": "28043", "estado": "sin_localizar"}), "municipio 1: falta fecha"),
        ({"formato": "otro@1", "municipios": [_m()]}, "formato"),
        ({"formato": "inventario_caminos@1", "municipios": []}, "lista no vacía"),
        ({**_doc(_m()), "extra": 1}, "el documento: 1 claves desconocidas"),
    ],
)
def test_rechazos_con_motivo_sin_valores(
    tmp_path: Path, document: dict[str, object], motivo: str
) -> None:
    source = _write(tmp_path, document)
    with pytest.raises(InventoryStatusFileError) as exc:
        source.load()
    assert motivo in str(exc.value)
    for valor in ("titular", "refcat", "otro", "25/11/2026", "http://e.org"):
        assert valor not in str(exc.value)


def test_referencia_catastral_en_el_texto(tmp_path: Path) -> None:
    source = _write(tmp_path, _doc(_m(nota="0000000AA0000A")))
    with pytest.raises(InventoryStatusFileError, match="referencia catastral"):
        source.load()


def test_fichero_ausente_o_roto(tmp_path: Path) -> None:
    with pytest.raises(InventoryStatusFileError, match="no existe"):
        CuratedInventoryStatusFile(tmp_path / "no.json").load()
    path = tmp_path / "roto.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(InventoryStatusFileError, match="no es JSON"):
        CuratedInventoryStatusFile(path).load()
