"""`IgnHistoricImageAdapter` lee la imagen `pagina_pdf` ya colocada por #537 (ADR 0110)."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.cartografia_historica.working_image import place_page_image
from parcel_intel.adapters.ign_historic.adapter import PAGED_IMAGE_REASON, IgnHistoricImageAdapter
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import RawImageMismatchError, WorkingImageUnavailableError
from tests.domain.test_historic_document_kinds_aranjuez import loup_spec
from tests.fixtures.cartografia_historica.generar import three_page_pdf, write_pdf_with_provenance


def _adapter(cache: Path) -> IgnHistoricImageAdapter:
    def no_network(url: str, headers: object) -> bytes:
        raise AssertionError("no debe llamar a la red")

    return IgnHistoricImageAdapter(cache, no_network, lambda: date(2026, 12, 5), offline=False)


def _placed(tmp_path: Path) -> tuple[Path, str]:
    pdf_bytes, jpegs = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    cache = tmp_path / "cache"
    place_page_image(pdf, "plano_real_sitio", 3, 1, cache)
    return cache, hashlib.sha256(jpegs[2]).hexdigest()


def test_lee_la_imagen_colocada_sin_red(tmp_path: Path) -> None:
    cache, sha = _placed(tmp_path)
    spec = loup_spec(image_sha256=sha, image_width_px=18, image_height_px=12)
    image = _adapter(cache).fetch(spec)
    assert (image.kind, image.format, image.sha256) == ("pagina_pdf", "image/jpeg", sha)
    assert (image.width_px, image.height_px) == (18, 12)
    assert image.provenance.retrieved_at == date(2026, 12, 1)
    assert image.provenance.redistribution is Redistribution.INTERNAL_ONLY


def test_sin_imagen_en_la_cache_no_descarga(tmp_path: Path) -> None:
    with pytest.raises(WorkingImageUnavailableError, match=PAGED_IMAGE_REASON):
        _adapter(tmp_path).fetch(loup_spec())


def test_sha256_o_pixeles_distintos_de_los_declarados(tmp_path: Path) -> None:
    cache, sha = _placed(tmp_path)
    with pytest.raises(RawImageMismatchError, match="se declara"):
        _adapter(cache).fetch(loup_spec(image_width_px=18, image_height_px=12))
    with pytest.raises(RawImageMismatchError, match="dimensiones"):
        _adapter(cache).fetch(loup_spec(image_sha256=sha))


def test_cuerpo_alterado_o_sidecar_con_otras_claves(tmp_path: Path) -> None:
    cache, sha = _placed(tmp_path)
    spec = loup_spec(image_sha256=sha, image_width_px=18, image_height_px=12)
    sidecar = cache / "loup1810-p03-h1.provenance.json"
    original = sidecar.read_text(encoding="utf-8")
    sidecar.write_text(json.dumps({"sha256": sha}), encoding="utf-8")
    with pytest.raises(RawImageMismatchError, match="claves"):
        _adapter(cache).fetch(spec)
    sidecar.write_text(original, encoding="utf-8")
    (cache / "loup1810-p03-h1.jpg").write_bytes(b"otro")
    with pytest.raises(RawImageMismatchError, match="no coincide"):
        _adapter(cache).fetch(spec)
