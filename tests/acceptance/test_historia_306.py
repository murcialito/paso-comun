"""Aceptación de la historia #306: anotar si el trazado de cada candidato consta en las hojas de
2.ª y 3.ª renovación (uso interno). Todo sintético: ninguna hoja real."""

import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.catastro_historico.annotation_files import (
    CuratedSheetAnnotationFiles,
    parse_annotations,
)
from parcel_intel.adapters.catastro_historico.sheet_evidence import SheetEvidenceFiles
from parcel_intel.adapters.curated_candidates.files import _Invalid
from parcel_intel.application.annotate_historic_sheets import AnnotateHistoricSheetsUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain.historic_sheet_annotation import documentary_extreme
from parcel_intel.domain.renovation_sheet import SOURCE_NAME
from tests import historic_sheet_support as s

pytestmark = pytest.mark.acceptance

CAND = s.candidate()
FAR = s.candidate("b" * 16, s.FAR_AWAY)


def _use_case(
    tmp_path: Path,
    *,
    annotations_text: str | None = None,
    sheets: tuple = (),  # type: ignore[type-arg]
    candidates: tuple = (CAND, FAR),  # type: ignore[type-arg]
) -> AnnotateHistoricSheetsUseCase:
    curated = tmp_path / "curated"
    if annotations_text is not None:
        (curated / s.INE).mkdir(parents=True, exist_ok=True)
        (curated / s.INE / "anotaciones.json").write_text(annotations_text, encoding="utf-8")
    derived = tmp_path / "derived"
    sha = s.write_working_image(derived)
    return AnnotateHistoricSheetsUseCase(
        candidates=s.FakeCandidates(s.report(*candidates)),
        sheets=s.FakeSheets(*(sheets or (s.sheet(),))),
        images=s.FakeImages(sha),
        annotations=CuratedSheetAnnotationFiles(curated),
        evidence=SheetEvidenceFiles(derived),
    )


def test_ca1_pares_candidato_hoja_y_sin_hoja(tmp_path: Path) -> None:
    """Dado un candidato y una hoja encajada sintética que lo cruza, cuando se listan los pares
    candidato-hoja, entonces el par aparece con su producto (2R o 3R), polígono y hoja, y un
    candidato que no cruza ninguna hoja sale «sin hoja», sin fallo."""
    (listing,) = _use_case(tmp_path).execute([s.INE], with_evidence=False)
    assert listing.outcome == "listado" and not listing.failed
    assert [(p.candidate_id, p.product, p.polygon, p.sheet_label) for p in listing.state.pairs] == [  # type: ignore[union-attr]
        (CAND.candidate_id, "3R", 12, "A")
    ]
    assert listing.without_sheet == (FAR.candidate_id,)


def test_ca2_evidencia_interna_con_manifiesto(tmp_path: Path) -> None:
    """Dado un par candidato-hoja, cuando se genera la evidencia, entonces se escribe un PNG
    interno en `data/derived/` con el recorte de la hoja y el trazado del candidato superpuesto,
    y un manifiesto con sha256, producto, hoja y escala; no se escribe nada en `site/` ni en
    `curated/`."""
    (listing,) = _use_case(tmp_path).execute([s.INE])
    assert len(listing.evidence) == 1
    folder = tmp_path / "derived" / s.INE / "evidencia_anotaciones"
    manifest = json.loads((folder / "manifiesto.json").read_text(encoding="utf-8"))
    (cut,) = manifest["recortes"]
    png = (folder / cut["png"]).read_bytes()
    assert png.startswith(b"\x89PNG")
    assert cut["sha256"] == hashlib.sha256(png).hexdigest()
    assert (cut["producto"], cut["hoja"], cut["escala"]) == ("3R", "28043-3R-POL12", "1:5000")
    assert cut["metros_por_pixel"] > 0
    # el trazo rojo está dibujado
    import numpy as np
    from PIL import Image

    with Image.open(folder / cut["png"]) as image:
        pixels = np.asarray(image.convert("RGB"))
    assert ((pixels[..., 0] > 200) & (pixels[..., 1] < 60)).any()
    assert not (tmp_path / "curated" / s.INE).exists()
    assert not (tmp_path / "site").exists()
    for forbidden in ("site", "curated"):
        with pytest.raises(ValueError):
            SheetEvidenceFiles(tmp_path / forbidden / "derived")


def test_ca3_validacion_de_anotaciones() -> None:
    """Dado un fichero de anotaciones `curated/catastro_historico/28043/anotaciones.json` con una
    entrada válida (`candidate_id`, hoja, `consta` o `no_consta`, fecha de la hoja, usuario de
    GitHub, fecha de la anotación con zona horaria), cuando se valida, entonces pasa; una
    entrada con resultado fuera de ese conjunto, sin hoja o con un `candidate_id` inexistente
    falla con un mensaje claro (sin repetir el valor rechazado)."""
    good = parse_annotations(s.annotations_text(s.annotation_entry(CAND)), s.INE)
    assert good[0].result == "no_consta" and good[0].reviewed_by == "revisora-1"

    bad_result = s.annotation_entry(CAND, result="quizas-tal-vez")
    with pytest.raises(_Invalid) as error:
        parse_annotations(s.annotations_text(bad_result), s.INE)
    assert "quizas-tal-vez" not in str(error.value)

    no_sheet = s.annotation_entry(CAND)
    del no_sheet["hoja"]
    with pytest.raises(_Invalid, match="hoja"):
        parse_annotations(s.annotations_text(no_sheet), s.INE)

    no_zone = s.annotation_entry(CAND, reviewed_at="2026-11-28T10:00:00")
    with pytest.raises(_Invalid, match="zona horaria"):
        parse_annotations(s.annotations_text(no_zone), s.INE)


def test_ca3_candidato_inexistente_falla(tmp_path: Path) -> None:
    ghost = s.candidate("c" * 16)
    text = s.annotations_text(s.annotation_entry(ghost))
    (listing,) = _use_case(tmp_path, annotations_text=text).execute([s.INE], with_evidence=False)
    assert listing.outcome == "fallo" and listing.failed
    assert "no existe" in (listing.error or "")
    assert "c" * 16 in (listing.error or "")  # el id ya validado se nombra; ningún otro valor


def test_ca4_caducada_si_cambia_la_hoja_o_el_candidato(tmp_path: Path) -> None:
    """Dado una anotación hecha sobre una hoja cuyo encaje cambió (huella distinta) o un
    candidato cuya geometría cambió, cuando se lista, entonces consta como **caducada** y el
    comando sale con 1, como en #168."""
    stale_sheet = s.annotation_entry(CAND, sheet_fp="2" * 64)
    (listing,) = _use_case(tmp_path, annotations_text=s.annotations_text(stale_sheet)).execute(
        [s.INE], with_evidence=False
    )
    assert listing.state.stale() == ((CAND.candidate_id, "28043-3R-POL12"),)  # type: ignore[union-attr]
    assert listing.failed

    moved = s.candidate(line=((450100.0, 4440600.0), (450410.0, 4440500.0)))
    stale_candidate = s.annotation_entry(CAND)  # con la huella del trazado anterior
    (listing,) = _use_case(
        tmp_path / "otro",
        annotations_text=s.annotations_text(stale_candidate),
        candidates=(moved,),
    ).execute([s.INE], with_evidence=False)
    assert listing.failed and listing.state.annotations[0].stale_reasons == ("candidato",)  # type: ignore[union-attr]


def test_ca4_la_cli_sale_con_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    curated = tmp_path / "curated"
    (curated / s.INE).mkdir(parents=True)
    entry = s.annotation_entry(CAND, sheet_fp="2" * 64)
    (curated / s.INE / "anotaciones.json").write_text(s.annotations_text(entry), encoding="utf-8")
    use_case = _use_case(tmp_path)
    listings = use_case.execute([s.INE], with_evidence=False)
    cli._print_sheet_listing(listings[0])
    out = capsys.readouterr().out
    assert "caducada" in out and listings[0].failed


def test_ca5_extremo_documental(tmp_path: Path) -> None:
    """Dado un fichero de anotaciones, cuando se calcula el extremo documental de un candidato,
    entonces se obtiene «consta en AAAA (2R)» y/o «no consta en AAAA (3R)» como intervalo con su
    fuente, y nunca una fecha puntual del corte ni una causa."""
    sheets = (s.sheet("28043-2R-POL12", product="2R"), s.sheet())
    text = s.annotations_text(
        s.annotation_entry(CAND, unit_id="28043-2R-POL12", result="consta", sheet_date="2001"),
        s.annotation_entry(CAND, result="no_consta", sheet_date="2005"),
    )
    (listing,) = _use_case(tmp_path, annotations_text=text, sheets=sheets).execute(
        [s.INE], with_evidence=False
    )
    extreme = next(e for e in listing.extremes if e.candidate_id == CAND.candidate_id)
    assert extreme.text == "consta en 2001 (2R); no consta en 2005 (3R)"
    assert extreme.interval == (2001, 2005)
    assert extreme.last_consta is not None and SOURCE_NAME in extreme.last_consta.source
    assert all(w not in extreme.text.lower() for w in ("corte", "cerr", "causa", "ilegal"))
    # un solo extremo también vale
    one = documentary_extreme(CAND.candidate_id, listing.state.annotations[:1])  # type: ignore[union-attr]
    assert one.kind in ("solo_consta", "solo_no_consta")


def test_ca6_sin_imagen_ni_geometria_ni_titularidad(tmp_path: Path) -> None:
    """Dado cualquier salida o fichero de git de esta historia, cuando se inspecciona, entonces
    no contiene la imagen ni geometría de la hoja, texto de propietarios ni referencias
    catastrales; las entradas llevan la procedencia «Dirección General del Catastro,
    cartografía histórica, Sede Electrónica, producto, polígono y hoja, fecha de acceso»."""
    text = s.annotations_text(s.annotation_entry(CAND))
    assert SOURCE_NAME in text
    (listing,) = _use_case(tmp_path, annotations_text=text).execute([s.INE])
    manifest = (
        tmp_path / "derived" / s.INE / "evidencia_anotaciones" / "manifiesto.json"
    ).read_text(encoding="utf-8")
    for banned in ("coordinates", "geometry", "propiet", "titular", "referencia_catastral"):
        assert banned not in manifest.lower()
    # una referencia catastral en el fichero de anotaciones lo rechaza entero
    leaked = s.annotation_entry(CAND, nota="parcela 1234567VK1234N0001AB")
    with pytest.raises(_Invalid, match="referencia catastral"):
        parse_annotations(s.annotations_text(leaked), s.INE)
    # sin la procedencia de la DGC, el fichero se rechaza
    wrong = json.loads(text)
    wrong["procedencia"] = "otra fuente"
    with pytest.raises(_Invalid, match="procedencia"):
        parse_annotations(json.dumps(wrong), s.INE)
    # la procedencia de cada extremo lleva producto, polígono, hoja y fecha de acceso
    extreme = next(e for e in listing.extremes if e.candidate_id == CAND.candidate_id)
    end = extreme.first_no_consta or extreme.last_consta
    assert end is not None
    assert end.source == f"{SOURCE_NAME}, 3R, polígono 12, hoja A, acceso 2026-11-28"


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca7_local_hojas_reales_de_colmenar() -> None:
    """[local] Dado las hojas reales encajadas, cuando se ejecuta el comando, entonces genera la
    evidencia de los 40 candidatos de Colmenar y un resumen (con hoja, sin hoja, anotados,
    pendientes); la PR lleva `pendiente-local` hasta que se ejecute.

    Comando: `uv run python -m parcel_intel.cli.main anotaciones-catastro-historico
    --municipio 28043`
    """
    derived = Path("data/derived/catastro_historico/28043")
    if not derived.is_dir() or not Path("data/derived/candidatos/interno/28043.geojson").is_file():
        pytest.skip("sin hojas reales encajadas ni candidatos: se pasa en local (pendiente-local)")
    args = cli._build_parser().parse_args(
        ["anotaciones-catastro-historico", "--municipio", "28043"]
    )
    assert args.func(args) in (0, 1)


def test_ca8_sin_hojas_no_es_fallo_y_sin_municipio_sale_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio sin hojas encajadas, cuando se ejecuta, entonces sale «sin hojas» y no
    es fallo; sin `--municipio` sale con 1."""
    empty = tmp_path / "vacio"
    base = [
        "anotaciones-catastro-historico",
        "--curated",
        str(empty / "curated"),
        "--entrada",
        str(empty / "candidatos"),
        "--derivado",
        str(empty / "derived"),
        "--datos",
        str(empty / "raw"),
    ]
    parser = cli._build_parser()
    args = parser.parse_args([*base, "--municipio", s.INE])
    assert args.func(args) == 0
    assert f"{s.INE}: sin hojas" in capsys.readouterr().out
    args = parser.parse_args(base)
    assert args.func(args) == 1
    assert "--municipio" in capsys.readouterr().err
