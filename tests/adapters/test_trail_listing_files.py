"""Adaptadores de «Las vías» (historia #1132): lectura de site/datos y escritura atómica."""

import json
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers import trail_listing_pages
from parcel_intel.adapters.published_layers.trail_listing_pages import StaticPageDirectory
from parcel_intel.adapters.published_layers.trail_listing_source import PublishedTrailListingFiles
from parcel_intel.ports.trail_listing import TrailListingFileError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "trail_listing"


def _copia(tmp_path: Path) -> Path:
    destino = tmp_path / "datos"
    shutil.copytree(FIXTURES, destino)
    return destino


def test_lee_solo_lo_que_necesita() -> None:
    data = PublishedTrailListingFiles(FIXTURES).load()
    assert len(data.trails) == 6
    blanca = next(t for t in data.trails if t.trail_id == "vp-2805203-1")
    assert blanca.municipalities == ("28002", "28003")
    assert [(p.piece_id, p.municipality, p.splinter) for p in blanca.pieces] == [
        ("2805203,1", "28002", False),
        ("2805203,1", "28003", False),
    ]
    assert data.municipality_names["28002"] == "Ábrego"
    assert data.relato_trail_ids == frozenset({"vp-2804303", "vp-2801301", "vp-2805203-1"})


@pytest.mark.parametrize(
    ("fichero", "cambio", "detalle"),
    [
        ("vias.json", lambda d: d.update(metodo="otro@1"), "campo metodo"),
        ("vias.json", lambda d: d["vias"][0].update(longitud_idem_m="19"), "no es un número"),
        ("vias.json", lambda d: d["vias"][0]["trozos"][0].update(astilla="no"), "booleano"),
        ("vias.json", lambda d: d["vias"][0].update(municipios="28001"), "no es una lista"),
        ("indice.json", lambda d: d["municipios"].append(d["municipios"][0]), "repetido"),
        ("relatos.json", lambda d: d.update(formato="relatos@2"), "campo formato"),
        ("relatos.json", lambda d: d.update(vias=[]), "no es un objeto"),
    ],
)
def test_forma_no_valida(tmp_path: Path, fichero: str, cambio: object, detalle: str) -> None:
    datos = _copia(tmp_path)
    ruta = datos / fichero
    contenido = json.loads(ruta.read_text(encoding="utf-8"))
    cambio(contenido)  # type: ignore[operator]
    ruta.write_text(json.dumps(contenido), encoding="utf-8")
    with pytest.raises(TrailListingFileError) as error:
        PublishedTrailListingFiles(datos).load()
    assert detalle in error.value.detail
    assert fichero in error.value.location


def test_fichero_que_falta(tmp_path: Path) -> None:
    datos = _copia(tmp_path)
    (datos / "indice.json").unlink()
    with pytest.raises(TrailListingFileError, match="no se puede leer"):
        PublishedTrailListingFiles(datos).load()


def test_sustituye_todo_y_borra_lo_que_ya_no_sale(tmp_path: Path) -> None:
    salida = tmp_path / "vias"
    sink = StaticPageDirectory(salida)
    sink.replace_all({"index.html": "a", "28001/index.html": "b", "28002/index.html": "c"})
    sink.replace_all({"index.html": "á", "28001/index.html": "b"})
    assert sorted(p.relative_to(salida).as_posix() for p in salida.rglob("*") if p.is_file()) == [
        "28001/index.html",
        "index.html",
    ]
    assert (salida / "index.html").read_bytes() == "á".encode()
    assert [p.name for p in tmp_path.iterdir()] == ["vias"]


def test_si_falla_deja_lo_de_antes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    salida = tmp_path / "vias"
    sink = StaticPageDirectory(salida)
    sink.replace_all({"index.html": "antes"})
    original = Path.write_bytes
    escritas: list[Path] = []

    def falla_a_la_segunda(self: Path, data: bytes) -> int:
        escritas.append(self)
        if len(escritas) == 2:
            raise OSError("disco lleno")
        return original(self, data)

    monkeypatch.setattr(trail_listing_pages.Path, "write_bytes", falla_a_la_segunda)
    with pytest.raises(OSError):
        sink.replace_all({"index.html": "nuevo", "28001/index.html": "x"})
    monkeypatch.undo()
    assert (salida / "index.html").read_text(encoding="utf-8") == "antes"
    assert [p.name for p in tmp_path.iterdir()] == ["vias"]


@pytest.mark.parametrize("ruta", ["../fuera/index.html", "/abs/index.html", "28001/otro.html", ""])
def test_rutas_no_admitidas(tmp_path: Path, ruta: str) -> None:
    with pytest.raises(ValueError):
        StaticPageDirectory(tmp_path / "vias").replace_all({ruta: "x"})
    assert not (tmp_path / "vias").exists()
