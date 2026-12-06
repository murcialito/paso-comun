"""Historia #537: imagen de trabajo de una página de PDF para las unidades históricas de
Aranjuez (Loup, Aguirre). Los docstrings copian el criterio literal. PDF SINTÉTICOS
(`tests/fixtures/cartografia_historica/`): ni red ni los documentos reales."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from tests.fixtures.cartografia_historica.generar import (
    PageSpec,
    build_multipage_pdf,
    three_page_pdf,
    tiny_jpeg,
    write_pdf_with_provenance,
)
from tests.fixtures.catastro_historico_cuadricula.generar import ImageSpec

pytestmark = pytest.mark.acceptance


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    finally:
        sys.argv = old
    captured = capsys.readouterr()
    return int(exit_info.value.code or 0), captured.out, captured.err


def _argv(pdf: Path, page: str, cache: Path, documento: str = "loup") -> list[str]:
    return [
        "historico",
        "imagen-pdf",
        "--pdf",
        str(pdf),
        "--pagina",
        page,
        "--documento",
        documento,
        "--cache",
        str(cache),
    ]


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def test_ca1_pagina_n_da_su_jpeg_tal_cual_y_es_reproducible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un PDF multipágina de fixture sintética con una imagen JPEG por página,
    cuando se pide la página N (base 1), entonces se obtiene el flujo JPEG de esa página tal
    cual (mismos bytes, sin recodificar), con su sha256, ancho y alto, y una segunda ejecución
    da los mismos bytes y la misma salida."""
    pdf_bytes, jpegs = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    cache = tmp_path / "cache"
    code, first, _ = _run(_argv(pdf, "2", cache), capsys)
    assert code == 0
    assert (cache / "loup1810-p02-h1.jpg").read_bytes() == jpegs[1]
    assert f"imagen_sha256: {hashlib.sha256(jpegs[1]).hexdigest()}" in first
    assert "imagen: 30x20 px" in first
    assert "página: 2" in first
    snapshot = (cache / "loup1810-p02-h1.provenance.json").read_bytes()
    code2, second, _ = _run(_argv(pdf, "2", cache), capsys)
    assert code2 == 0
    assert (cache / "loup1810-p02-h1.jpg").read_bytes() == jpegs[1]
    assert (cache / "loup1810-p02-h1.provenance.json").read_bytes() == snapshot
    assert second.replace("ya estaba", "colocada") == first
    other = tmp_path / "otra"
    _run(_argv(pdf, "2", other), capsys)
    assert (other / "loup1810-p02-h1.jpg").read_bytes() == jpegs[1]


@pytest.mark.parametrize("page", ["0", "4", "12", "-1", "1.5", "dos", ""])
def test_ca2_pagina_fuera_de_rango_o_no_entera_o_pdf_ilegible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], page: str
) -> None:
    """CA2. Dada una página fuera de rango, o no entera, o un PDF ilegible, cuando se
    extrae, entonces falla con un mensaje que nombra el motivo sin repetir la ruta ni valores
    y sin escribir nada."""
    pdf_bytes, _ = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    cache = tmp_path / "cache"
    code, stdout, stderr = _run(_argv(pdf, page, cache), capsys)
    assert code == 1 and stdout == ""
    assert stderr.startswith("ERROR: ")
    assert str(tmp_path) not in stderr
    assert "página" in stderr
    assert _files(cache) == []


def test_ca2_pdf_ilegible_y_ausente(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2 (PDF ilegible)."""
    pdf = write_pdf_with_provenance(tmp_path, "roto.pdf", b"esto no es un pdf")
    cache = tmp_path / "cache"
    code, _, stderr = _run(_argv(pdf, "1", cache), capsys)
    assert code == 1 and "no es un PDF" in stderr and str(tmp_path) not in stderr
    code, _, stderr = _run(_argv(tmp_path / "falta.pdf", "1", cache), capsys)
    assert code == 1 and "no se puede leer el PDF" in stderr and str(tmp_path) not in stderr
    assert _files(cache) == []


def test_ca3_pagina_que_no_es_exactamente_una_imagen_dct(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dada una página que no sea exactamente una imagen DCTDecode (varias imágenes,
    otro filtro, `/Decode`, cifrada, sin imagen), cuando se extrae, entonces falla nombrando
    el motivo y sin escribir nada."""
    jpeg = tiny_jpeg(1)
    ok = ImageSpec(jpeg, 24, 16)
    cases = {
        "varias": (build_multipage_pdf([PageSpec((ok, ok))]), "2 imágenes"),
        "otro_filtro": (
            build_multipage_pdf([PageSpec((ImageSpec(jpeg, 24, 16, filter="/FlateDecode"),))]),
            "DCTDecode",
        ),
        "jpx": (
            build_multipage_pdf([PageSpec((ImageSpec(jpeg, 24, 16, filter="/JPXDecode"),))]),
            "JPXDecode",
        ),
        "decode": (
            build_multipage_pdf([PageSpec((ImageSpec(jpeg, 24, 16, extra="/Decode [1 0]"),))]),
            "/Decode",
        ),
        "cifrada": (build_multipage_pdf([PageSpec((ok,))], encrypt=True), "cifrado"),
        "sin_imagen": (build_multipage_pdf([PageSpec(())]), "ninguna imagen"),
    }
    for name, (pdf_bytes, motive) in cases.items():
        pdf = write_pdf_with_provenance(tmp_path, f"{name}.pdf", pdf_bytes)
        cache = tmp_path / f"cache_{name}"
        code, stdout, stderr = _run(_argv(pdf, "1", cache), capsys)
        assert code == 1 and stdout == "", name
        assert motive in stderr, (name, stderr)
        assert str(tmp_path) not in stderr
        assert _files(cache) == [], name


def test_ca4_colocacion_con_nombre_y_procedencia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado el resultado válido, cuando se coloca en la caché de la unidad, entonces el
    fichero queda en `data/raw/` con el nombre fijado por #536 (documento+página) y su
    `.provenance.json` lleva: fuente y URL canónica, licencia y atribución literales de #536,
    `pdf_sha256`, número de página, `imagen_sha256`, dimensiones y fecha de descarga (la del
    PDF, no la de hoy). Escritura atómica: el cuerpo antes que el sidecar."""
    pdf_bytes, jpegs = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "aguirre.pdf", pdf_bytes)
    cache = tmp_path / "cache"
    code, _, _ = _run(_argv(pdf, "3", cache, "aguirre"), capsys)
    assert code == 0
    # (el PDF sintético tiene 3 páginas; Aguirre admite 1..16)
    assert _files(cache) == ["aguirre1775-p03-h1.jpg", "aguirre1775-p03-h1.provenance.json"]
    sidecar = json.loads((cache / "aguirre1775-p03-h1.provenance.json").read_text("utf-8"))
    assert sidecar == {
        "fuente": (
            "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional "
            "de Madrid, signatura Mp.VI/31, página 3"
        ),
        "url": (
            "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/"
            "consulta/registro.do?id=23827"
        ),
        "fecha_descarga": "2026-12-01",
        "licencia": "Public Domain Mark 1.0",
        "atribucion": (
            "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez (1775), Biblioteca "
            "Regional de Madrid, Public Domain Mark 1.0"
        ),
        "sha256": hashlib.sha256(jpegs[2]).hexdigest(),
        "formato": "image/jpeg",
        "ancho_px": 18,
        "alto_px": 12,
        "pdf_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        "pagina": 3,
    }


def test_ca4_el_cuerpo_se_escribe_antes_que_el_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4 (orden de escritura)."""
    from parcel_intel.adapters.cartografia_historica import working_image

    pdf_bytes, _ = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    written: list[str] = []
    real = working_image._write_atomic

    def spy(path: Path, data: bytes) -> None:
        written.append(path.name)
        real(path, data)

    monkeypatch.setattr(working_image, "_write_atomic", spy)
    working_image.place_page_image(pdf, "plano_real_sitio", 1, 1, tmp_path / "cache")
    assert written == ["loup1810-p01-h1.jpg", "loup1810-p01-h1.provenance.json"]


def test_ca5_misma_imagen_no_reescribe_y_otra_falla_sin_sobrescribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un `unit_id` ya colocado con el mismo `imagen_sha256`, cuando se repite,
    entonces no reescribe y lo indica; con otro sha256, falla sin sobrescribir (inmutabilidad
    de la caché)."""
    pdf_bytes, jpegs = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    cache = tmp_path / "cache"
    assert _run(_argv(pdf, "1", cache), capsys)[0] == 0
    body = cache / "loup1810-p01-h1.jpg"
    mtime = body.stat().st_mtime_ns
    code, stdout, _ = _run(_argv(pdf, "1", cache), capsys)
    assert code == 0 and "ya estaba: loup1810-p01-h1" in stdout
    assert body.stat().st_mtime_ns == mtime
    # Otro PDF cuya página 1 es otra imagen, para la misma unidad.
    other_bytes = build_multipage_pdf([PageSpec((ImageSpec(tiny_jpeg(9), 24, 16),))])
    other = write_pdf_with_provenance(tmp_path, "otro.pdf", other_bytes)
    code, stdout, stderr = _run(_argv(other, "1", cache), capsys)
    assert code == 1 and stdout == "" and "no se sobrescribe" in stderr
    assert body.read_bytes() == jpegs[0]


def test_ca6_pdf_con_otro_sha256_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un PDF cuyo sha256 no coincide con el de su `.procedencia.json`, cuando se
    extrae, entonces falla sin escribir."""
    pdf_bytes, _ = three_page_pdf()
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes, sha256="0" * 64)
    cache = tmp_path / "cache"
    code, stdout, stderr = _run(_argv(pdf, "1", cache), capsys)
    assert code == 1 and stdout == "" and "sha256" in stderr and "0" * 64 not in stderr
    assert _files(cache) == []


def test_ca7_salida_sin_texto_del_pdf_y_nada_en_site_ni_curated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. Dada la salida del comando, entonces nunca imprime nombres de propietarios ni
    texto del PDF (solo huellas, páginas y dimensiones), y nada se escribe bajo `site/` ni
    `curated/`."""
    monkeypatch.chdir(tmp_path)
    pdf_bytes, _ = three_page_pdf()
    marker = b"PROPIETARIO-FICTICIO"
    pdf_bytes = pdf_bytes.replace(b"%%EOF", b"% " + marker + b"\n%%EOF")
    pdf = write_pdf_with_provenance(tmp_path, "loup.pdf", pdf_bytes)
    code, stdout, stderr = _run(_argv(pdf, "1", tmp_path / "cache"), capsys)
    assert code == 0 and stderr == ""
    assert marker.decode() not in stdout
    assert str(tmp_path) not in stdout
    assert {line.split(":")[0] for line in stdout.splitlines()} == {
        "unidad",
        "página",
        "pdf_sha256",
        "imagen_sha256",
        "imagen",
        "colocada",
    }
    assert not (tmp_path / "site").exists() and not (tmp_path / "curated").exists()


@pytest.mark.integration
@pytest.mark.skip(reason="CA8 es pendiente-local: la pasada real sobre los PDF la hace el fundador")
def test_ca8_pasada_real_pendiente_local() -> None:
    """CA8. [pendiente-local] Dada la primera pasada real sobre una página de Loup y una de
    Aguirre, cuando la ejecuta el fundador en su equipo, entonces anota en la issue qué
    páginas son admisibles (sha256 de PDF e imagen, píxeles); si alguna no lo es, abre una
    historia para el caso nuevo. No bloquea el cierre de esta."""
