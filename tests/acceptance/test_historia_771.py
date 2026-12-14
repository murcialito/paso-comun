# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #771: paquete de franjas para el backoffice (`paquete-franjas`, ADR A de #769).
Todo sintético y sin red (`tests/strip_review_support.py`)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from tests.strip_review_support import (
    INE,
    PARCEL,
    WIDTH,
    World,
    current_fingerprints,
    make_world,
    parcel_strip_report,
    review_entry,
    width_text,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]

# Estrechamiento: 2804301 alta con fracción 0,20 (afectada 0,80); 2804302-1 media (afectada 0,50);
# 2804303 baja (no entra); 2804302-2 sin indicio. Parcela en la franja: 2804301 alta con 0,60
# (afectada 0,60) y 2804302-2 media con 0,30. SIGPAC (fichero por defecto de `make_world`) existe
# pero la cola no lo lee.
WIDTH_RESULTS: dict[str, tuple[str, float | None, float | None]] = {
    "2804301": ("indicio", 0.2, 0.79),
    "2804302-1": ("indicio", 0.5, 0.48),
    "2804302-2": ("sin_indicio", 0.9, None),
    "2804303": ("indicio", 0.1, 0.1),
}
EXPECTED_ORDER = [
    f"{WIDTH}/2804301",
    f"{PARCEL}/2804301",
    f"{WIDTH}/2804302-1",
    f"{PARCEL}/2804302-2",
]


def _world(tmp_path: Path) -> World:
    world = make_world(tmp_path)
    world.write_width(width_text(WIDTH_RESULTS))
    world.write_parcel_strip(parcel_strip_report({"2804301": 0.6, "2804302-2": 0.3}))
    return world


def _run(
    world: World,
    capsys: pytest.CaptureFixture[str],
    *extra: str,
    municipios: tuple[str, ...] = (INE,),
) -> tuple[int, str, str, Path]:
    out = world.root / "paquetes"
    argv = [
        "paquete-franjas",
        "--curated", str(world.curated),
        "--revisoras", str(world.roster),
        "--capas", str(world.derived),
        "--estrechamiento", str(world.width),
        "--parcela-franja", str(world.parcel_strip),
        "--salida", str(out),
        "--sin-retirados",
    ]  # fmt: skip
    for code in municipios:
        argv += ["--municipio", code]
    args = cli._build_parser().parse_args([*argv, *extra])
    status: int = args.func(args)
    captured = capsys.readouterr()
    return status, captured.out, captured.err, out


def _index(out: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((out / INE / "indice.json").read_text(encoding="utf-8"))
    return loaded


def _tree(out: Path) -> dict[str, bytes]:
    return {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}


def test_ca1_un_paquete_por_senal_y_pieza_con_indicio_alta_o_media(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dados los ficheros internos de estrechamiento y de parcela en la franja de un municipio, cuando se ejecuta `paquete-franjas --municipio <ine>`, entonces hay un `paquete_franja@1` por (`senal`, `pieza`) con resultado `indicio`, confianza `alta` o `media` y puerta abierta. Cada paquete lleva `franja_id` = `<senal>/<pieza>`, la fracción (3 decimales), la fracción afectada, la confianza en palabras, la evidencia (texto aprobado de #538 con su porcentaje), la geometría de la pieza en EPSG:4326, el cuadro de imágenes de revisión (ADR 0134 §4), la procedencia de la señal y de la capa, y `franja_sha256` = `strip_fingerprint`."""
    world = _world(tmp_path)
    code, out_text, _, out = _run(world, capsys)
    assert code == 0
    assert out_text.strip() == f"{INE}: 4 paquetes (alta 2, media 2)"
    files = sorted(p.relative_to(out / INE).as_posix() for p in (out / INE).rglob("*.json"))
    assert files == sorted(["indice.json", *(f"{franja_id}.json" for franja_id in EXPECTED_ORDER)])
    fingerprints = current_fingerprints(world)
    package = json.loads((out / INE / f"{WIDTH}/2804301.json").read_text(encoding="utf-8"))
    assert package["esquema"] == "paquete_franja@1"
    assert package["franja_id"] == f"{WIDTH}/2804301"
    assert package["fraccion"] == 0.2
    assert package["fraccion_afectada"] == 0.8
    assert package["confianza"] == "alta"
    assert package["confianza_texto"] == "Confianza alta"
    assert package["evidencia"].startswith("Según Catastro, las parcelas de camino cubren el 20 %")
    assert package["franja_sha256"] == fingerprints[(WIDTH, "2804301")]
    geometry = package["geometria"]
    assert geometry["type"] == "Polygon"
    lon, lat = geometry["coordinates"][0][0]
    assert -5 < lon < -3 and 39 < lat < 41  # EPSG:4326, no UTM
    assert package["imagenes_revision"]["metodo"] == "imagenes_revision@1"
    assert package["imagenes_revision"]["ventanas"]
    assert package["procedencia"]["capa"]["redistribucion"] == "publicable"
    assert package["procedencia"]["senal"]
    parcel = json.loads((out / INE / f"{PARCEL}/2804301.json").read_text(encoding="utf-8"))
    assert parcel["fraccion"] == 0.6 and parcel["fraccion_afectada"] == 0.6
    assert "%" not in parcel["evidencia"]


def test_ca2_indice_ordenado_por_confianza_afectada_y_franja_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. El `indice_paquetes_franjas@1` ordena por confianza (alta antes que media), después por fracción afectada de mayor a menor y después por `franja_id`. **Caso no trivial obligatorio:** una pieza de estrechamiento con fracción 0,20 (afectada 0,80) va antes que una de parcela en la franja con fracción 0,60 (afectada 0,60) de la misma banda."""
    world = _world(tmp_path)
    _, _, _, out = _run(world, capsys)
    index = _index(out)
    assert index["esquema"] == "indice_paquetes_franjas@1"
    assert [entry["franja_id"] for entry in index["franjas"]] == EXPECTED_ORDER
    first = index["franjas"][0]
    assert set(first) == {
        "franja_id", "senal", "pieza", "nombre", "confianza", "fraccion_afectada",
        "franja_sha256", "fichero", "centro",
    }  # fmt: skip
    assert first["fichero"] == f"{WIDTH}/2804301.json"
    assert first["fraccion_afectada"] == 0.8
    assert len(first["centro"]) == 2


def test_ca3_solo_entra_lo_pendiente_de_confianza_alta_o_media(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. No entra en la cola una pieza con confianza `baja`, ni una `sin_indicio`, ni una de `ocupacion_franja_sigpac` aunque su fichero exista, ni una ya resuelta (`approved` o `rejected` con la huella vigente en `curated/franjas/`). Sí entran una `proposed`, una `stale` y una `en_disputa`."""
    world = _world(tmp_path)
    fingerprints = current_fingerprints(world)
    world.write_reviews(
        "alice",
        [
            # resuelta: aprobada con la huella vigente
            review_entry(WIDTH, "2804301", "aprobado", "alice", fingerprint=fingerprints[(WIDTH, "2804301")]),
            # caducada: aprobada con otra huella
            review_entry(PARCEL, "2804301", "aprobado", "alice", fingerprint="0" * 64),
            # en disputa: aprobada aquí y rechazada por otra revisora
            review_entry(WIDTH, "2804302-1", "aprobado", "alice", fingerprint=fingerprints[(WIDTH, "2804302-1")]),
        ],
    )  # fmt: skip
    world.write_reviews(
        "bob",
        [review_entry(WIDTH, "2804302-1", "rechazado", "bob", at="2026-12-03T11:00:00+01:00", note="Se ve camino abierto.")],
    )  # fmt: skip
    # resuelta: rechazada
    world.write_reviews(
        "carol",
        [review_entry(PARCEL, "2804302-2", "rechazado", "carol", note="Se ve camino abierto.")],
    )
    _, _, _, out = _run(world, capsys)
    entries = {e["franja_id"]: e for e in _index(out)["franjas"]}
    # Entran la caducada (parcela/2804301) y la en disputa (estrechamiento/2804302-1);
    # no la aprobada, ni la rechazada, ni baja, ni sin indicio, ni SIGPAC.
    assert sorted(entries) == sorted([f"{PARCEL}/2804301", f"{WIDTH}/2804302-1"])
    stale = json.loads((out / INE / f"{PARCEL}/2804301.json").read_text(encoding="utf-8"))
    disputed = json.loads((out / INE / f"{WIDTH}/2804302-1.json").read_text(encoding="utf-8"))
    assert (stale["estado_revision"], disputed["estado_revision"]) == ("stale", "en_disputa")
    assert not any(k.startswith("ocupacion_franja_sigpac") for k in entries)
    assert f"{WIDTH}/2804303" not in entries and f"{WIDTH}/2804302-2" not in entries


def test_ca3_una_pendiente_sin_revision_entra_como_proposed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3 (caso `proposed`). Sí entran una `proposed`, una `stale` y una `en_disputa`."""
    _, _, _, out = _run(_world(tmp_path), capsys)
    package = json.loads((out / INE / f"{WIDTH}/2804301.json").read_text(encoding="utf-8"))
    assert package["estado_revision"] == "proposed"


def test_ca4_la_barrera_rechaza_el_municipio_entero_sin_escribir_y_sin_valores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. En ningún paquete ni índice hay referencias catastrales, localizadores, DNI/NIE/NIF, `@` ni términos de titularidad (`OWNERSHIP_TERMS`). La barrera `strip_package_problems` actúa sobre el documento serializado, rechaza el municipio entero sin escribir nada y su mensaje nombra la ruta de claves, nunca el valor."""
    world = _world(tmp_path)
    _, _, _, out = _run(world, capsys)
    for path in (out / INE).rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert PARCEL_LOCATOR_RE.search(text) is None
        assert "@" not in re.sub(r"(?<=[a-z_])@[0-9]+", "", text)  # solo sufijos de versión
        assert not any(term in text.casefold() for term in OWNERSHIP_TERMS)
    # Una evidencia con una referencia catastral: el municipio entero se rechaza.
    import parcel_intel.application.build_strip_packages as use_case_module

    secret = "1234567VK1234A0001XX"
    monkeypatch.setattr(use_case_module, "strip_evidence", lambda *_: f"Parcela {secret}")
    before = _tree(out)
    code, out_text, err, out = _run(world, capsys)
    assert code == 1
    assert "evidencia: tiene la forma de una referencia catastral" in err
    assert secret not in err + out_text
    assert _tree(out) == before  # el directorio anterior queda intacto


def test_ca5_un_municipio_que_falla_no_frena_el_lote_y_es_determinista(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Un municipio que falla (capa ausente, fichero de señal de otro método) no frena el lote; la salida lleva un motivo fijo sin ids ni rutas. Reejecutar con los mismos ficheros da los mismos bytes."""
    world = _world(tmp_path)
    # El segundo municipio: sin capa. El tercero: fichero de estrechamiento de otro método.
    world.write_width(width_text(WIDTH_RESULTS, municipality="28999", method="otro@1"), "28999")
    layer = (world.derived / "vias_pecuarias" / f"{INE}.geojson").read_text(encoding="utf-8")
    (world.derived / "vias_pecuarias" / "28999.geojson").write_text(
        layer.replace(INE, "28999"), encoding="utf-8"
    )
    code, out_text, err, out = _run(world, capsys, municipios=("28111", "28999", INE))
    assert code == 1
    assert f"{INE}: 4 paquetes" in out_text
    assert err.count("FALLO") == 2
    assert "28111" in err and "28999" in err
    assert str(tmp_path) not in err and "2804301" not in err
    first = _tree(out)
    code2, _, _, out2 = _run(world, capsys, municipios=("28111", "28999", INE))
    assert code2 == 1 and out2 == out
    assert _tree(out2) == first


def test_ca6_adr_y_comando_documentados() -> None:
    """CA6. El ADR A de #769 queda en `docs/adr/` y `paquete-franjas` en `docs/comandos.md`."""
    adrs = [
        p for p in (ROOT / "docs" / "adr").glob("*.md") if "#771" in p.read_text(encoding="utf-8")
    ]
    assert len(adrs) == 1
    text = adrs[0].read_text(encoding="utf-8")
    assert "paquete_franja@1" in text and "indice_paquetes_franjas@1" in text
    assert "paquete-franjas" in (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
