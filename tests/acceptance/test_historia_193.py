"""Historia #193: dossier de un tramo — serie de imágenes y mapa estático.

Entradas SINTÉTICAS: la fixture de #168 (candidato `aprobado`) y un manifiesto con su caché
cruda generados por `tests/fixtures/dossier/comparacion.py` (JPEG de relleno). Sin red.
"""

import dataclasses
import hashlib
import re
import shutil
import socket
from pathlib import Path

import pytest

from parcel_intel.adapters.comparison_files import CachedComparisonImageReader
from parcel_intel.cli import main
from parcel_intel.domain.comparison_image import (
    COMPARISON_SLOTS,
    DECLARED_GAPS,
    FLIGHTS,
    OmittedSlot,
)
from parcel_intel.domain.dossier import DOSSIER_MAX_BYTES, MAP_CAPTION, DossierTooLargeError
from parcel_intel.domain.dossier_images import build_dossier_images, build_dossier_map
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.published_comparison import (
    GAP_TEXT,
    IMAGE_ALT_TEXT,
    OMISSION_TEXT,
    build_published_comparison,
    check_comparison_manifest,
)
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha
from tests.fixtures.dossier.sintetico import dossier_sintetico, serie_sintetica

pytestmark = pytest.mark.acceptance

CANDIDATE = generar.candidates()["aprobado"]
APPROVED_ID = CANDIDATE.candidate_id
INE = generar.INE
FIXTURE = Path(generar.DIRECTORY)
REPO = Path(__file__).resolve().parents[2]


def _run(
    base: Path,
    *,
    omit: tuple[str, ...] = ("1975",),
    tramos: tuple[str, ...] | None = None,
    png: tuple[str, ...] = (),
) -> tuple[int, Path]:
    comparacion.write_inputs(base, CANDIDATE, omit=omit, png=png)
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos", dirs_exist_ok=True)
    shutil.copytree(FIXTURE / "curated", base / "curated", dirs_exist_ok=True)
    ficha.write_ficha_inputs(base)
    args = ["dossier", "--entrada", str(base / "candidatos"), "--curated", str(base / "curated")]
    args += ficha.ficha_args(base)
    args += ["--salida", str(base / "salida")]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    for tramo in tramos if tramos is not None else (APPROVED_ID,):
        args += ["--tramo", tramo]
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code, base / "salida" / INE / f"{APPROVED_ID}.html"


def _html(base: Path) -> str:
    code, path = _run(base)
    assert code == 0
    return path.read_text(encoding="utf-8")


def _cache_files(base: Path) -> list[Path]:
    return sorted((base / "raw").rglob("*.body"))


def test_ca1_serie_cronologica_con_data_uri_alt_y_atribucion(tmp_path: Path) -> None:
    """Dado un tramo aprobado con manifiesto coherente y todas sus imágenes en la caché,
    cuando se genera el dossier, entonces la sección «Serie de imágenes» incrusta cada
    imagen como data URI (`data:image/jpeg;base64,…`) en orden cronológico, con texto
    alternativo (`alt`) no vacío y, bajo cada una, la atribución literal del manifiesto
    (`attribution`), el periodo, la resolución en metros y la fuente (`pnoa-historico`) con
    su licencia CC BY 4.0."""
    html = _html(tmp_path)
    section = html.split('<section id="imagenes">')[1].split("</section>")[0]
    sources = re.findall(
        r'<img src="data:image/jpeg;base64,[A-Za-z0-9+/=]+" alt="([^"]+)"', section
    )
    comparison, _ = comparacion.comparison_for(CANDIDATE)
    first = comparison.windows[0]
    assert len(sources) == len(first.images) * len(comparison.windows)
    periods = [i.period for i in first.images]
    positions = [section.index(f"{p} · ") for p in periods]
    assert positions == sorted(positions)
    for image in first.images:
        assert IMAGE_ALT_TEXT.format(periodo=image.period) in sources
        assert image.attribution in html
    assert "pnoa-historico" in html and "CC BY 4.0" in html
    assert "0.5 m por píxel" in html or "0,5 m por píxel" in html


def test_con_1975_en_png_la_serie_la_incluye_sin_omitirla(tmp_path: Path) -> None:
    """Historia #419, CA5: la franja 1975 en PNG (de la IDEM) no se omite; el dossier se
    escribe y la incrusta como `data:image/png;base64,`."""
    code, path = _run(tmp_path, omit=(), png=("1975",))
    assert code == 0
    html = path.read_text(encoding="utf-8")
    section = html.split('<section id="imagenes">')[1].split("</section>")[0]
    assert '<img src="data:image/png;base64,' in section
    comparison, _ = comparacion.comparison_for(CANDIDATE, omit=(), png=("1975",))
    period = next(i.period for i in comparison.windows[0].images if i.slot == "1975")
    assert IMAGE_ALT_TEXT.format(periodo=period) in section


def test_ca2_un_bloque_por_ventana_con_el_trazo_en_pixeles() -> None:
    """Dado un tramo con varias ventanas, cuando se genera el dossier, entonces cada
    ventana aparece como un bloque propio, con sus imágenes en el orden de
    `COMPARISON_SLOTS`, y sobre cada imagen se dibuja el trazo en píxeles (`stretch_px`,
    todas las partes) como SVG superpuesto, con el mismo estilo que la ficha del visor
    (#178)."""
    x0, y0 = 460000.0, 4436000.0
    stretch = MultiLineGeometry(
        lines=(
            ((x0, y0), (x0 + 100.0, y0)),
            ((x0, y0 + 40.0), (x0 + 100.0, y0 + 40.0)),
            ((x0 + 6000.0, y0), (x0 + 6100.0, y0)),
        ),
        srid=25830,
    )
    candidate = dataclasses.replace(CANDIDATE, stretch=stretch)
    comparison, contents = comparacion.comparison_for(candidate)
    assert len(comparison.windows) == 2
    published = build_published_comparison(stretch, comparison)
    notes = check_comparison_manifest(comparacion.manifest_of(INE, [comparison]), INE)
    by_url = {
        (i, im.slot): contents[im.provenance.url]
        for i, w in enumerate(comparison.windows)
        for im in w.images
    }
    series = build_dossier_images(published, notes, lambda i, slot: by_url[(i, slot)])
    html = render_dossier(dossier_sintetico(images=series))
    assert "Vista 1 de 2" in html and "Vista 2 de 2" in html
    blocks = html.split("<h3>Vista ")[1:]
    assert len(blocks) == 2
    for block, window in zip(blocks, comparison.windows, strict=True):
        assert len(re.findall(r"<img ", block)) == len(window.images)
        polylines = re.findall(r'<polyline class="trazo" points="([^"]+)"', block)
        assert len(polylines) == len(window.images) * len(window.stretch_px)
        for part in window.stretch_px:
            assert " ".join(f"{x:.1f},{y:.1f}" for x, y in part) in polylines
        captions = re.findall(r"<figcaption>([^ ]+) · ", block)
        periods = {s.name: FLIGHTS[s.vintages[0]].period for s in COMPARISON_SLOTS}
        assert captions == [periods[s.name] for s in COMPARISON_SLOTS if s.name != "1975"]
    assert "d55e00" in html  # color del trazo de los tramos a verificar del visor (#178)


def test_ca3_franjas_omitidas_y_huecos_declarados(tmp_path: Path) -> None:
    """Dado un tramo con franjas sin cobertura (`omitted`) o huecos declarados
    (`DECLARED_GAPS`), cuando se genera el dossier, entonces cada franja omitida y cada
    hueco se declaran con los textos de #172 (`OMISSION_TEXT`, `GAP_TEXT`) y no se inventa
    ninguna imagen."""
    html = _html(tmp_path)
    assert f"1975: {OMISSION_TEXT}" in html
    for gap in DECLARED_GAPS:
        text = GAP_TEXT.format(desde=gap.from_year, hasta=gap.to_year, motivo=gap.reason)
        assert text in html
    assert len(re.findall(r"<img ", html)) == len(COMPARISON_SLOTS) - 1


def _sha_of(base: Path) -> dict[Path, str]:
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob("*") if p.is_file()}


def test_ca4_sha256_distinto_falla_nombrando_la_franja_y_el_lote_continua(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un sha256 de la caché que no coincide con el del manifiesto, cuando se genera
    el dossier, entonces falla con un motivo en castellano que nombra la franja, no escribe
    nada y el lote continúa con los demás tramos."""
    comparacion.write_inputs(tmp_path, CANDIDATE)
    body = _cache_files(tmp_path)[0]
    sidecar = body.with_suffix(".json")
    # Cuerpo y sidecar coherentes entre sí, pero distintos de lo que dice el manifiesto.
    other = b"\xff\xd8\xff\xe0" + b"otra imagen".ljust(60, b"\x00") + b"\xff\xd9"
    body.write_bytes(other)
    sidecar.write_text(
        sidecar.read_text(encoding="utf-8").replace(
            re.search(r'"sha256": "([0-9a-f]{64})"', sidecar.read_text(encoding="utf-8")).group(1),  # type: ignore[union-attr]
            hashlib.sha256(other).hexdigest(),
        ),
        encoding="utf-8",
    )
    other_id = generar.candidates()["propuesto"].candidate_id
    code, path = _run_existing(tmp_path, (other_id, APPROVED_ID))
    err = capsys.readouterr().err
    assert code == 1
    assert "sha256" in err and "franja" in err
    assert not path.exists()
    assert "propuesto" in err  # el lote continuó con el otro tramo (y falló por su estado)


def _run_existing(base: Path, tramos: tuple[str, ...]) -> tuple[int, Path]:
    shutil.copytree(FIXTURE / "candidatos", base / "candidatos", dirs_exist_ok=True)
    shutil.copytree(FIXTURE / "curated", base / "curated", dirs_exist_ok=True)
    ficha.write_ficha_inputs(base)
    args = ["dossier", "--entrada", str(base / "candidatos"), "--curated", str(base / "curated")]
    args += ficha.ficha_args(base)
    args += ["--salida", str(base / "salida")]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    for tramo in tramos:
        args += ["--tramo", tramo]
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code, base / "salida" / INE / f"{APPROVED_ID}.html"


def test_ca5_imagen_o_sidecar_ausente_falla_sin_red(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado que falta en la caché una imagen del manifiesto (o su sidecar), cuando se
    genera el dossier, entonces falla con el mismo comportamiento que CA4; el comando nunca
    descarga nada ni llama a red."""

    def _no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("el comando no debe usar red")

    monkeypatch.setattr(socket, "socket", _no_network)
    monkeypatch.setattr(socket, "create_connection", _no_network)
    for remove in ("body", "json"):
        base = tmp_path / remove
        comparacion.write_inputs(base, CANDIDATE)
        (_cache_files(base)[0].with_suffix(f".{remove}")).unlink()
        code, path = _run_existing(base, (APPROVED_ID,))
        err = capsys.readouterr().err
        assert code == 1 and "franja" in err
        assert not path.exists()


@pytest.mark.parametrize("case", ["ausente", "otro_trazado", "sin_imagenes", "tramo_largo"])
def test_ca6_ca10_manifiesto_que_no_corresponde_al_tramo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """Dado que el manifiesto no corresponde al tramo (ausente, otro trazado, política o
    huecos distintos, tramo demasiado largo, sin imágenes), cuando se genera el dossier,
    entonces falla con el motivo de `ComparisonNotPublishableError`/
    `ComparisonManifestNotUsableError` (reutilizados de #172) y no escribe nada.
    (CA10: sin ninguna imagen válida no se produce un dossier solo con el mapa.)"""
    from parcel_intel.adapters.comparison_files import manifest_text

    comparison, contents = comparacion.comparison_for(CANDIDATE)
    if case == "otro_trazado":
        moved = dataclasses.replace(
            comparison.windows[0],
            stretch_px=tuple(
                tuple((x + 5.0, y) for x, y in part) for part in comparison.windows[0].stretch_px
            ),
        )
        comparison = dataclasses.replace(comparison, windows=(moved,))
    elif case == "sin_imagenes":
        stripped = dataclasses.replace(
            comparison.windows[0],
            images=(),
            omitted=tuple(
                OmittedSlot(s.name, "sin_cobertura", s.vintages, None) for s in COMPARISON_SLOTS
            ),
        )
        comparison = dataclasses.replace(comparison, windows=(stripped,))
    elif case == "tramo_largo":
        comparison = dataclasses.replace(comparison, status="tramo_demasiado_largo", windows=())
    comparison_dir = tmp_path / "comparacion"
    comparison_dir.mkdir(parents=True)
    comparisons = [] if case == "ausente" else [comparison]
    (comparison_dir / f"{INE}.json").write_text(manifest_text(INE, comparisons), encoding="utf-8")
    comparacion.write_cache(tmp_path / "raw", contents)
    code, path = _run_existing(tmp_path, (APPROVED_ID,))
    err = capsys.readouterr().err
    assert code == 1 and "fallido" in err
    assert "imágenes no publicables" in err
    assert not path.exists()


def test_ca7_mapa_estatico_svg_determinista_sin_titularidad(tmp_path: Path) -> None:
    """Dado el trazado del tramo (EPSG:25830), cuando se genera el dossier, entonces incluye
    un SVG estático generado a mano con el trazado proyectado a plano sobre un recuadro con
    margen, una escala gráfica con su longitud en metros, el rótulo «Trazado del tramo a
    verificar» y un `<title>`/`aria-label`; sin teselas externas, sin scripts y sin
    dependencias nuevas. El mapa no lleva ningún dato de titularidad ni referencia
    catastral. El SVG es determinista: misma entrada, mismo texto."""
    html = _html(tmp_path / "a")
    again = _html(tmp_path / "b")
    assert html == again
    assert MAP_CAPTION in html
    mapa = build_dossier_map(CANDIDATE.stretch)
    assert mapa.scale_bar_m >= 1 and mapa.width_px >= 48 and mapa.height_px >= 48
    for part in mapa.lines_px:
        for x, y in part:
            assert 24 <= x <= mapa.width_px - 24 + 0.1 and 24 <= y <= mapa.height_px - 24 + 0.1
    assert f"{mapa.scale_bar_m} m" in html
    assert "<title>" in html and "aria-label" in html
    assert "<script" not in html and "<image" not in html
    assert not re.search(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\b", html)


def test_ca8_dossier_mayor_de_8_mb_falla_antes_de_escribir() -> None:
    """Dado que el dossier completo (con imágenes) pesa más de 8.000.000 bytes, cuando se
    genera, entonces falla **antes de escribir** con el peso y el tope en el mensaje."""
    from parcel_intel.domain.dossier import DossierImageSeries, DossierImageWindow

    big = serie_sintetica().windows[0].images[0]
    content = big.content + b"\x00" * 3_000_000
    heavy = dataclasses.replace(big, content=content)
    window = DossierImageWindow(
        width_px=64,
        height_px=64,
        stretch_px=(((0.0, 0.0), (10.0, 10.0)),),
        images=(heavy,) * 3,
        omissions=(),
    )
    dossier = dossier_sintetico(images=DossierImageSeries(windows=(window,)))
    with pytest.raises(DossierTooLargeError) as error:
        render_dossier(dossier)
    assert str(DOSSIER_MAX_BYTES) in str(error.value) and str(error.value.size_bytes) in str(
        error.value
    )


def test_ca9_sin_recursos_externos_y_nada_en_site(tmp_path: Path) -> None:
    """Dado el HTML generado, cuando se inspecciona, entonces no contiene ninguna URL
    `http(s)` de imagen ni recurso externo (solo enlaces de texto, como el del sitio), y
    ninguna imagen se escribe en `site/`."""
    site_before = sorted(str(p) for p in (REPO / "site").rglob("*") if p.is_file())
    html = _html(tmp_path)
    assert not re.search(r'(src|href)="https?://(?!pasocomun\.org/")', html)
    for tag in re.findall(r"<(?:img|link|script|source|iframe|object|embed)\b[^>]*>", html):
        assert 'src="http' not in tag and "href=" not in tag
    assert "url(" not in html and "@import" not in html
    assert sorted(str(p) for p in (REPO / "site").rglob("*") if p.is_file()) == site_before


def test_lector_de_cache_es_de_solo_lectura(tmp_path: Path) -> None:
    comparison, _ = comparacion.comparison_for(CANDIDATE)
    comparacion.write_inputs(tmp_path, CANDIDATE)
    before = _sha_of(tmp_path)
    image = comparison.windows[0].images[0]
    assert CachedComparisonImageReader(tmp_path / "raw").get_bytes(image).startswith(b"\xff\xd8")
    assert _sha_of(tmp_path) == before
