"""Invariante de los relatos publicados (historia #1111; lo usa la hija de contenido de #979).

Si `site/datos/relatos.json` existe, coincide byte a byte con lo que da `publicar-relatos` sobre
`curated/relatos/`, y cada relato publicado tiene una marca vigente. Si no existe, nada que
comprobar. También lleva los ayudantes de los tests de #1111 sobre `tests/fixtures/relatos/`.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from parcel_intel.adapters.curated_relatos.files import CuratedRelatoFiles
from parcel_intel.cli.main import _build_parser
from parcel_intel.domain.relato import NETWORK_KEY, parse_relato, relato_fingerprint
from tests.marcas import assert_marca

PUBLISHED = ("relatos.json", "relatos.json.procedencia.json")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "relatos"
TRAIL = "vp-9900001"
UNMARKED = "vp-9900002-1"


def curated_copy(tmp_path: Path) -> Path:
    return Path(shutil.copytree(FIXTURES, tmp_path / "curated" / "relatos"))


def vias_file(tmp_path: Path, ids: tuple[str, ...] = (TRAIL, UNMARKED)) -> Path:
    path = tmp_path / "vias.json"
    payload = {"metodo": "via_por_cd_vp@1", "vias": [{"id": item} for item in ids]}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def read(curated: Path, key: str) -> Any:
    return json.loads((curated / f"{key}.json").read_text(encoding="utf-8"))


def write(curated: Path, key: str, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    (curated / f"{key}.json").write_text(text, encoding="utf-8")


def remark(curated: Path, key: str) -> None:
    """Renueva la marca de un relato modificado."""
    path = curated / "validaciones.json"
    marks = json.loads(path.read_text(encoding="utf-8"))
    marks["relatos"][key]["sha256"] = relato_fingerprint(parse_relato(read(curated, key)))
    path.write_text(json.dumps(marks), encoding="utf-8")


def assert_published_relatos(curated: Path, datos: Path, vias: Path, tmp_path: Path) -> None:
    if not (datos / PUBLISHED[0]).exists():
        return
    out = tmp_path / "relatos-publicados"
    args = ["--curated-relatos", str(curated), "--vias", str(vias), "--out", str(out)]
    parsed = _build_parser().parse_args(["publicar-relatos", *args])
    assert parsed.func(parsed) == 0
    for name in PUBLISHED:
        assert (datos / name).read_bytes() == (out / name).read_bytes(), name
    document = json.loads((datos / PUBLISHED[0]).read_text(encoding="utf-8"))
    published = set(document["vias"]) | ({NETWORK_KEY} & set(document))
    marks = json.loads((curated / "validaciones.json").read_text(encoding="utf-8"))["relatos"]
    relatos, _ = CuratedRelatoFiles(curated).load()
    for relato in relatos:
        if relato.key in published:
            assert_marca(marks[relato.key], relato_fingerprint(relato))
