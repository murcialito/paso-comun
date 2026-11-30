"""Historia #419: el dossier admite las ortofotos en PNG de la IDEM (franjas 1975 y 1991).

Entradas SINTÉTICAS (fixtures de #193 y #168 con franjas en PNG): sin red.
"""

import dataclasses
import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import CachedComparisonImageReader
from parcel_intel.cli import main
from parcel_intel.domain.comparison_image import ComparisonImage, StretchComparison
from parcel_intel.domain.dossier import InvalidDossierError
from parcel_intel.domain.dossier_images import build_dossier_images
from parcel_intel.domain.published_comparison import (
    build_published_comparison,
    check_comparison_manifest,
)
from parcel_intel.ports.errors import ComparisonImageUnavailableError
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha

pytestmark = pytest.mark.acceptance

CANDIDATE = generar.candidates()["aprobado"]
APPROVED_ID = CANDIDATE.candidate_id
INE = generar.INE
FIXTURE = Path(generar.DIRECTORY)
PNG_SLOTS = ("1975", "1991")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"


def _first_image(comparison: StretchComparison, slot: str) -> ComparisonImage:
    return next(i for i in comparison.windows[0].images if i.slot == slot)


def _rewrite_body(image: ComparisonImage, cache: Path, body: bytes) -> ComparisonImage:
    """Sustituye el cuerpo cacheado de `image` por `body`, con su sidecar coherente, y devuelve
    el `ComparisonImage` con el sha256 y el tamaño de `body` (lo que vería el manifiesto)."""
    key = hashlib.sha256(image.provenance.url.encode()).hexdigest()
    directory = cache / key[:2]
    (directory / f"{key}.body").write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    sidecar = json.loads((directory / f"{key}.json").read_text(encoding="utf-8"))
    sidecar["sha256"] = digest
    (directory / f"{key}.json").write_text(json.dumps(sidecar, sort_keys=True), "utf-8")
    return dataclasses.replace(image, sha256=digest, byte_size=len(body))


def test_ca1_lector_acepta_un_png_con_sha256_y_tamano_correctos(tmp_path: Path) -> None:
    """Dado un manifiesto con una imagen cuyo cuerpo cacheado es un PNG (firma
    `\\x89PNG\\r\\n\\x1a\\n`) con sha256 y tamaño correctos, cuando
    `CachedComparisonImageReader.get_bytes` la lee, entonces devuelve los bytes sin error."""
    comparison, contents = comparacion.comparison_for(CANDIDATE, omit=(), png=("1975",))
    comparacion.write_cache(tmp_path, contents)
    image = _first_image(comparison, "1975")
    content = CachedComparisonImageReader(tmp_path).get_bytes(image)
    assert content == contents[image.provenance.url]
    assert content.startswith(PNG_SIGNATURE)


def test_ca2_lector_rechaza_lo_que_no_es_jpeg_ni_png_sin_repetir_el_contenido(
    tmp_path: Path,
) -> None:
    """Dado un cuerpo cacheado que no es ni JPEG ni PNG (p. ej. HTML o XML de error), cuando
    se lee, entonces lanza `ComparisonImageUnavailableError` con el motivo «no es una imagen
    JPEG ni PNG» y sin repetir el contenido."""
    comparison, contents = comparacion.comparison_for(CANDIDATE, omit=())
    comparacion.write_cache(tmp_path, contents)
    image = _first_image(comparison, "1975")
    other = _rewrite_body(image, tmp_path, b"<html>error del servicio</html>")
    motivo = "no es una imagen JPEG ni PNG"
    with pytest.raises(ComparisonImageUnavailableError, match=motivo) as info:
        CachedComparisonImageReader(tmp_path).get_bytes(other)
    assert "error del servicio" not in str(info.value)


def test_ca3_lector_sigue_leyendo_jpeg_igual_que_antes(tmp_path: Path) -> None:
    """Dado un cuerpo JPEG, cuando se lee, entonces sigue funcionando igual que antes (sin
    regresión en las franjas del IGN)."""
    comparison, contents = comparacion.comparison_for(CANDIDATE)
    comparacion.write_cache(tmp_path, contents)
    image = comparison.windows[0].images[0]
    content = CachedComparisonImageReader(tmp_path).get_bytes(image)
    assert content == contents[image.provenance.url]
    assert content.startswith(JPEG_SIGNATURE)


def test_ca4_la_serie_declara_el_mime_segun_la_firma_de_cada_imagen() -> None:
    """Dada una serie con imágenes JPEG y PNG, cuando `build_dossier_images` la construye,
    entonces cada `DossierImage` lleva `mime_type` `image/jpeg` o `image/png` según la firma
    de sus bytes."""
    comparison, contents = comparacion.comparison_for(CANDIDATE, omit=(), png=PNG_SLOTS)
    manifest = comparacion.manifest_of(INE, [comparison])
    notes = check_comparison_manifest(manifest, INE)
    published = build_published_comparison(CANDIDATE.stretch, comparison)
    by_slot = {
        (index, image.slot): contents[image.provenance.url]
        for index, window in enumerate(comparison.windows)
        for image in window.images
    }
    series = build_dossier_images(published, notes, lambda i, slot: by_slot[(i, slot)])
    seen = 0
    for window in series.windows:
        for image in window.images:
            seen += 1
            expected = "image/png" if image.content.startswith(PNG_SIGNATURE) else "image/jpeg"
            assert image.mime_type == expected
    assert seen == sum(len(w.images) for w in comparison.windows)
    png_count = sum(1 for w in series.windows for i in w.images if i.mime_type == "image/png")
    assert png_count == len(PNG_SLOTS) * len(comparison.windows)


def _run_dossier(base: Path, *, png: tuple[str, ...]) -> tuple[int, Path]:
    comparacion.write_inputs(base, CANDIDATE, omit=(), png=png)
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos", dirs_exist_ok=True)
    shutil.copytree(FIXTURE / "curated", base / "curated", dirs_exist_ok=True)
    ficha.write_ficha_inputs(base)
    args = [
        "dossier",
        *ficha.ficha_args(base),
        "--entrada",
        str(base / "candidatos"),
        "--curated",
        str(base / "curated"),
        "--salida",
        str(base / "salida"),
        "--comparacion",
        str(base / "comparacion"),
        "--cache",
        str(base / "raw"),
        "--tramo",
        APPROVED_ID,
    ]
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code, base / "salida" / INE / f"{APPROVED_ID}.html"


def test_ca5_dossier_con_1975_y_1991_en_png_se_escribe_y_pasa_las_reglas(tmp_path: Path) -> None:
    """Dado que la franja 1975 y/o 1991 está en PNG con sha256 y tamaño correctos, cuando se
    genera el dossier (caso de uso `GenerateDossier` con fixtures, sin red), entonces el HTML
    se escribe, incrusta la imagen como `data:image/png;base64,` y pasa `check_dossier`; la
    prueba de aceptación de #193 deja de omitir 1975 en al menos un caso."""
    code, path = _run_dossier(tmp_path, png=PNG_SLOTS)
    assert code == 0
    html = path.read_text(encoding="utf-8")
    section = html.split('<section id="imagenes">')[1].split("</section>")[0]
    png_sources = re.findall(r'<img src="data:image/png;base64,', section)
    comparison, _ = comparacion.comparison_for(CANDIDATE, omit=(), png=PNG_SLOTS)
    assert len(png_sources) == len(PNG_SLOTS) * len(comparison.windows)


def test_ca6_imagen_sin_firma_conocida_falla_sin_declarar_jpeg() -> None:
    """Dada una imagen con bytes que no empiezan por ninguna de las dos firmas, cuando
    `build_dossier_images` la recibe, entonces falla con `InvalidDossierError` (nunca declara
    JPEG por defecto)."""
    comparison, _ = comparacion.comparison_for(CANDIDATE, omit=())
    published = build_published_comparison(CANDIDATE.stretch, comparison)
    notes = check_comparison_manifest(comparacion.manifest_of(INE, [comparison]), INE)
    with pytest.raises(InvalidDossierError):
        build_dossier_images(published, notes, lambda i, slot: b"GIF89a sin firma conocida")
