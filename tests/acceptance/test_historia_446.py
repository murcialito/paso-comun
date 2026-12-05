# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #446: publicar como tramo a verificar la parcela catastral en la franja, tras
revisión humana. Todo sintético y sin red (`tests/strip_publication_support.py`)."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import published_strip_texts
from parcel_intel.domain.public_card import CATASTRO_ATTRIBUTION, banned_words_in
from parcel_intel.domain.published_strip_texts import (
    PARCEL_STRIP_EVIDENCE_TEMPLATE,
    STRIP_INDICIO_TEXT_VALIDATION,
    compute_strip_indicio_text_hash,
    strip_indicio_text_fingerprint,
)
from parcel_intel.domain.strip_parcel_sources import (
    CATASTRO_STRIP_PARCEL_TEXT,
    STRIP_PARCELS_TITLE,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS
from tests.strip_publication_support import (
    INE,
    WIDTH,
    World,
    approve,
    make_publication_world,
    run,
    site_of,
)
from tests.strip_review_support import PARCEL, parcel_strip_report

pytestmark = pytest.mark.acceptance

A = "revisora-a"
SENTINEL = "valor-secreto-rechazado"
EVIDENCE = "Según Catastro, parte de la franja de esta vía en el municipio cae en parcelas que no figuran como camino. Indicio a verificar, no es un dictamen."


def _world(tmp_path: Path, fractions: dict[str, float] | None = None) -> World:
    world = make_publication_world(tmp_path)
    world.write_parcel_strip(parcel_strip_report(fractions or {"2804301": 0.4, "2804303": 0.2}))
    return world


def _layer(world: World) -> dict[str, Any]:
    path = site_of(world) / "franjas" / f"{INE}.geojson"
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def _review(world: World, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(
        [
            "revision-franja",
            "--curated",
            str(world.curated),
            "--revisoras",
            str(world.roster),
            "--capas",
            str(world.derived),
            "--estrechamiento",
            str(world.width),
            "--ocupacion",
            str(world.occupation),
            "--parcela-franja",
            str(world.parcel_strip),
            "--municipio",
            INE,
            *extra,
        ]  # fmt: skip
    )
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_ca1_pieza_publicada_con_evidencia_sin_porcentaje(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un indicio de `parcela_en_franja` aprobado y vigente (huella igual) en `curated/franjas/`, cuando se ejecuta `publicar-franja`, entonces la pieza sale en la capa `franjas` con ficha, aviso, la `senal` `parcela_en_franja` con confianza en palabras, la evidencia con el texto aprobado (sin porcentaje), cita a Catastro con fecha y modalidad de revisión, y sin geometría ni atributos de parcela."""
    world = _world(tmp_path)
    world.write_reviews(A, [approve(world, A, PARCEL, "2804301")])
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert f"{INE}: 1 piezas (parcela_en_franja 1) -> " in out
    [feature] = _layer(world)["features"]
    properties = feature["properties"]
    assert properties["aviso_medida"].startswith("La medida es una media")
    [signal] = properties["senales"]
    assert signal == {
        "senal": PARCEL,
        "confianza": "media",
        "evidencia": EVIDENCE,
        "cita": "Dirección General del Catastro, 26/11/2026",
        "atribucion": CATASTRO_ATTRIBUTION,
        "revision": "simple",
    }
    assert "%" not in signal["evidencia"]
    text = (site_of(world) / "franjas" / f"{INE}.geojson").read_text("utf-8")
    for absent in ("fraccion", "nucleo", "parcelas_no_camino", "referencia", "28043A"):
        assert absent not in text, absent


@pytest.mark.parametrize("case", ["propuesto", "rechazado", "en_disputa", "pendiente_segunda"])
def test_ca2_lo_no_aprobado_no_sale_y_no_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """CA2. Dado un indicio propuesto, rechazado, en disputa o pendiente, no sale ni falla."""
    world = _world(tmp_path)
    if case in ("en_disputa", "pendiente_segunda"):
        world.write_roster([A, "revisora-b"])
    entries: list[dict[str, Any]] = []
    if case == "rechazado":
        from tests.strip_review_support import review_entry

        entries = [review_entry(PARCEL, "2804301", "rechazado", A, note="No lo es.")]
    elif case == "pendiente_segunda":
        entries = [approve(world, A, PARCEL, "2804301")]
    elif case == "en_disputa":
        from tests.strip_review_support import review_entry

        entries = [approve(world, A, PARCEL, "2804301")]
        world.write_reviews(
            "revisora-b",
            [review_entry(PARCEL, "2804301", "rechazado", "revisora-b", note="No lo es.")],
        )
    if entries:
        world.write_reviews(A, entries)
    code, _, err = run(world, capsys)
    assert code == 0, err
    assert not (site_of(world) / "franjas" / f"{INE}.geojson").exists()


@pytest.mark.parametrize("case", ["caducado", "huerfana"])
def test_ca2_caducado_o_huerfano_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """CA2 (segunda parte): aprobado caducado (huella distinta) o huérfano: el municipio falla nombrando `<senal>/<pieza>`, no se escribe nada y sale con 1."""
    from tests.strip_review_support import review_entry

    world = _world(tmp_path)
    if case == "caducado":
        bad = {**approve(world, A, PARCEL, "2804301"), "huella_sha256": "ab" * 32}
        key = f"{PARCEL}/2804301"
    else:
        bad = review_entry(PARCEL, "2804302-1", "rechazado", A, note="No es indicio.")
        key = f"{PARCEL}/2804302-1"
    world.write_reviews(A, [bad])
    code, _, err = run(world, capsys)
    assert code == 1
    assert key in err
    assert not site_of(world).exists()


def test_ca3_fichero_con_propiedad_ajena_o_referencia_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un fichero de #443 con propiedad fuera de la lista blanca, de titularidad o con forma de referencia catastral, o un `evidence` que la contenga, entonces falla sin escribir."""
    reference = "28043A00100012"
    for change in ("propiedad", "referencia", "titular"):
        world = _world(tmp_path / change)
        world.write_reviews(A, [approve(world, A, PARCEL, "2804301")])
        path = world.parcel_strip / f"{INE}.geojson"
        data = json.loads(path.read_text("utf-8"))
        properties = data["features"][0]["properties"]
        if change == "propiedad":
            properties[SENTINEL] = 1
        elif change == "titular":
            properties["titular"] = SENTINEL
        else:
            properties["nombre"] = f"Vereda {reference}"
        path.write_text(json.dumps(data), encoding="utf-8")
        code, out, err = run(world, capsys)
        assert code == 1, change
        assert SENTINEL not in out + err and reference not in out + err
        assert not site_of(world).exists()


def test_ca4_revision_franja_lista_y_fichero_ausente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. `revision-franja` lista las piezas con indicio de `parcela_en_franja` (estado, huella, confianza, modalidad) igual que las otras señales; un fichero ausente sale «sin fichero de parcela_en_franja»."""
    world = _world(tmp_path)
    code, out, err = _review(world, capsys)
    assert code == 0, err
    lines = [line for line in out.splitlines() if line.startswith(f"  {PARCEL} ")]
    assert len(lines) == 2
    first = lines[0]
    assert "huella=" in first and "confianza=media" in first and "revision=" in first
    (world.parcel_strip / f"{INE}.geojson").unlink()
    code, out, _ = _review(world, capsys)
    assert "  sin fichero de parcela_en_franja" in out


def test_ca5_pieza_con_dos_senales_sale_una_vez(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Una pieza con indicio en varias señales sale una sola vez, con una entrada en `senales` por cada una aprobada."""
    world = _world(tmp_path)
    world.write_reviews(
        A, [approve(world, A, PARCEL, "2804301"), approve(world, A, WIDTH, "2804301")]
    )
    code, _, err = run(world, capsys)
    assert code == 0, err
    [feature] = _layer(world)["features"]
    assert [s["senal"] for s in feature["properties"]["senales"]] == [WIDTH, PARCEL]


def test_ca6_textos_en_la_huella_y_sin_marca_no_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Los textos nuevos entran en el texto canónico de `strip_indicio_text_fingerprint`; sin la marca `STRIP_INDICIO_TEXT_VALIDATION` con la nueva huella no se publica (sale con 1 sin leer nada)."""
    assert f"EVIDENCIA_PARCELA|{PARCEL_STRIP_EVIDENCE_TEMPLATE}" in strip_indicio_text_fingerprint()
    assert PARCEL_STRIP_EVIDENCE_TEMPLATE == EVIDENCE
    assert STRIP_INDICIO_TEXT_VALIDATION.text_hash == compute_strip_indicio_text_hash()
    assert STRIP_SIGNALS[PARCEL].publishable
    world = _world(tmp_path)
    world.write_reviews(A, [approve(world, A, PARCEL, "2804301")])
    monkeypatch.setattr(
        published_strip_texts,
        "STRIP_INDICIO_TEXT_VALIDATION",
        STRIP_INDICIO_TEXT_VALIDATION.__class__(
            STRIP_INDICIO_TEXT_VALIDATION.validated_by_founder,
            STRIP_INDICIO_TEXT_VALIDATION.validation_url,
            "cd" * 32,
        ),
    )
    code, _, err = run(world, capsys)
    assert code == 1
    assert "STRIP_INDICIO_TEXT_VALIDATION" in err
    assert not site_of(world).exists()


def test_ca7_sin_palabras_vetadas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA7. Ningún texto usa «invasión», «ocupación ilegal» ni «usurpación»; siempre «indicio a verificar»."""
    assert not banned_words_in(PARCEL_STRIP_EVIDENCE_TEMPLATE)
    for word in ("invasión", "ocupación ilegal", "usurpación"):
        assert word not in PARCEL_STRIP_EVIDENCE_TEMPLATE.lower()
    assert "Indicio a verificar" in PARCEL_STRIP_EVIDENCE_TEMPLATE
    world = _world(tmp_path)
    world.write_reviews(A, [approve(world, A, PARCEL, "2804301")])
    assert run(world, capsys)[0] == 0
    text = (site_of(world) / "franjas" / f"{INE}.geojson").read_text("utf-8")
    assert not banned_words_in(text)


def test_ca8_seccion_de_parcelas_solo_con_parcela_aprobada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. La sección «Qué fuentes muestran parcelas dentro de la franja» de #467 se coloca en la feature publicada solo cuando `parcela_en_franja` está aprobada, con su texto ya validado."""
    world = _world(tmp_path)
    world.write_reviews(
        A, [approve(world, A, PARCEL, "2804301"), approve(world, A, WIDTH, "2804303")]
    )
    code, _, err = run(world, capsys)
    assert code == 0, err
    features = {f["properties"]["via"]: f["properties"] for f in _layer(world)["features"]}
    section = features["vp-2804301"]["fuentes_parcelas"]
    assert section["titulo"] == STRIP_PARCELS_TITLE
    assert section["valor"] == "indicio"
    assert section["texto"] == CATASTRO_STRIP_PARCEL_TEXT
    assert section["cita"] == "Dirección General del Catastro, 26/11/2026"
    assert section["atribucion"] == CATASTRO_ATTRIBUTION
    assert "fuentes_parcelas" not in features["vp-2804303"]
    assert "sigpac" not in json.dumps(section).lower()
