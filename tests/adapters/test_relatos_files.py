import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_relatos.files import CuratedRelatoFiles
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.relatos_sink import (
    FRAGMENT_KEYS,
    RELATO_KEYS,
    RELATOS_KEYS,
    SOURCE_KEYS,
    RelatosJsonSink,
    relatos_to_texts,
)
from parcel_intel.adapters.published_layers.vias_ids import PublishedTrailIdsFile
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import Relato, parse_relato
from parcel_intel.ports.relatos import RelatoFileError
from tests.site.relatos import TRAIL, curated_copy, read, vias_file, write


def test_lee_los_relatos_y_las_marcas(tmp_path: Path) -> None:
    relatos, marks = CuratedRelatoFiles(curated_copy(tmp_path)).load()
    assert {r.key for r in relatos} >= {"red", TRAIL}
    assert set(marks) <= {r.key for r in relatos}


def test_sin_relatos(tmp_path: Path) -> None:
    with pytest.raises(RelatoFileError, match="sin relatos"):
        CuratedRelatoFiles(tmp_path / "no").load()


def test_nombre_distinto_de_la_clave(tmp_path: Path) -> None:
    curated = curated_copy(tmp_path)
    write(curated, "vp-9900009", read(curated, TRAIL))
    with pytest.raises(RelatoFileError, match="vp-9900009.json: campo clave"):
        CuratedRelatoFiles(curated).load()


def test_campo_desconocido_no_se_repite(tmp_path: Path) -> None:
    curated = curated_copy(tmp_path)
    payload = read(curated, TRAIL)
    payload["fragmentos"][0]["fuentes"][0]["28043A01200034"] = "secreto-9"
    write(curated, TRAIL, payload)
    with pytest.raises(RelatoFileError) as caught:
        CuratedRelatoFiles(curated).load()
    message = str(caught.value)
    assert f"{TRAIL}.json: fragmento 1: fuente 1: campo no admitido" in message
    assert "28043A01200034" not in message and "secreto-9" not in message


def test_vias_con_otro_metodo(tmp_path: Path) -> None:
    path = vias_file(tmp_path)
    path.write_text('{"metodo": "otro@1", "vias": []}', encoding="utf-8")
    with pytest.raises(RelatoFileError, match="campo metodo"):
        PublishedTrailIdsFile(path).trail_ids()


def _relatos(tmp_path: Path) -> list[Relato]:
    curated = curated_copy(tmp_path)
    return [parse_relato(read(curated, TRAIL))]


def test_sink_determinista_y_claves_cerradas(tmp_path: Path) -> None:
    curated = curated_copy(tmp_path / "c")
    relatos, marks = CuratedRelatoFiles(curated).load()
    marked = [r for r in relatos if r.key in marks]
    sink = RelatosJsonSink(tmp_path / "out")
    first = sink.publish(marked, marks, date(2026, 12, 29))
    before = [Path(p).read_bytes() for p in first.paths]
    sink.publish(marked, marks, date(2026, 12, 29))
    assert [Path(p).read_bytes() for p in first.paths] == before
    document = json.loads(before[0])
    assert set(document) <= RELATOS_KEYS
    for relato in [document["red"], *document["vias"].values()]:
        assert set(relato) == RELATO_KEYS
        for fragment in relato["fragmentos"]:
            assert set(fragment) == FRAGMENT_KEYS
            assert all(set(s) <= SOURCE_KEYS for s in fragment["fuentes"])


def test_sink_barre_y_no_escribe(tmp_path: Path) -> None:
    relato = _relatos(tmp_path)[0]
    bad = Relato(relato.key, "El propietario", relato.fragments)
    with pytest.raises(PublishedLayerError):
        relatos_to_texts(
            [bad],
            {relato.key: TextValidation(date(2026, 12, 29), "u", "0" * 64)},
            date(2026, 12, 29),
        )
