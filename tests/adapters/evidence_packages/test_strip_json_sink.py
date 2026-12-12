"""Sink de los paquetes de franjas (historia #771)."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner
from parcel_intel.adapters.evidence_packages.strip_json_sink import JsonStripPackageSink
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_package import (
    QueuedStrip,
    build_strip_index,
    build_strip_package,
)
from parcel_intel.domain.strip_review import StripIndicio, strip_fingerprint
from parcel_intel.ports.errors import StripPackageRejectedError

PROV = Provenance("Fuente", "https://example.invalid/f", date(2026, 12, 1), "licencia")
RING = ((465000.0, 4440000.0), (465200.0, 4440000.0), (465200.0, 4440020.0), (465000.0, 4440020.0))


def _package(evidence: str = "Texto aprobado.", piece: str = "2804301"):  # type: ignore[no-untyped-def]
    indicio = StripIndicio(
        "28043", "parcela_en_franja", "parcela_en_franja@1", piece, piece[:7], "Vereda", "Vereda",
        "alta", 0.6, Geometry((RING + (RING[0],),), 25830),
    )  # fmt: skip
    item = QueuedStrip(indicio, strip_fingerprint(indicio), "proposed")
    return build_strip_package(item, evidence, [PROV], PROV)


def test_escribe_indice_y_paquetes_con_los_mismos_bytes(tmp_path: Path) -> None:
    packages = [_package(), _package(piece="2804302")]
    index = build_strip_index("28043", packages)
    sink = JsonStripPackageSink(tmp_path / "out", WmsReviewImageryPlanner())
    written = sink.write("28043", packages, index)
    assert written.files == 3
    first = {p.name: p.read_bytes() for p in (tmp_path / "out").rglob("*.json")}
    sink.write("28043", packages, index)
    assert {p.name: p.read_bytes() for p in (tmp_path / "out").rglob("*.json")} == first
    document = json.loads((tmp_path / "out/28043/parcela_en_franja/2804301.json").read_text())
    assert document["geometria"]["type"] == "Polygon"
    assert -5 < document["geometria"]["coordinates"][0][0][0] < -3
    assert not (tmp_path / "out" / ".preparacion").exists()


def test_rechazo_no_escribe_nada_y_deja_lo_anterior(tmp_path: Path) -> None:
    sink = JsonStripPackageSink(tmp_path / "out")
    good = [_package()]
    sink.write("28043", good, build_strip_index("28043", good))
    before = {p: p.read_bytes() for p in (tmp_path / "out").rglob("*.json")}
    bad = [_package(evidence="a@b.es")]
    with pytest.raises(StripPackageRejectedError) as raised:
        sink.write("28043", bad, build_strip_index("28043", bad))
    assert "a@b.es" not in str(raised.value)
    assert {p: p.read_bytes() for p in (tmp_path / "out").rglob("*.json")} == before


def test_se_niega_a_escribir_bajo_site() -> None:
    with pytest.raises(ValueError, match="site/"):
        JsonStripPackageSink(Path("site/datos/paquetes"))
