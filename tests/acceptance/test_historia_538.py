# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #538: publicar los indicios de franja aprobados como tramo a verificar
(`publicar-franja`, ADR 0104). Todo sintético y sin red (`tests/strip_publication_support.py`)."""

import hashlib
import json
import re
import socket
import unicodedata
from pathlib import Path
from typing import Any, cast

import pytest

from parcel_intel.adapters.published_layers import index as index_module
from parcel_intel.adapters.published_layers import strip_sink
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.strip_sink import GeoJsonPublishedStripSink
from parcel_intel.adapters.strip_occupation_files.geojson_reader import (
    GeoJsonStripOccupationReader,
)
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_strip_texts
from parcel_intel.domain.ownership_terms import OWNERSHIP_TERMS
from parcel_intel.domain.public_card import CATASTRO_ATTRIBUTION, WARNING, banned_words_in
from parcel_intel.domain.published_candidate import REVIEW_MODE_TEXTS
from parcel_intel.domain.published_strip import (
    STRIP_LABEL,
    STRIP_MEASURE_WARNING,
    STRIP_TEXT,
    strip_public_id,
)
from parcel_intel.domain.published_strip_texts import (
    STRIP_INDICIO_TEXT_VALIDATION,
    compute_strip_indicio_text_hash,
    strip_indicio_text_fingerprint,
)
from parcel_intel.domain.strip_signals import SIGPAC_REDISTRIBUTION_CONFIRMATION, STRIP_SIGNALS
from tests.site.nodo import _node_json
from tests.strip_publication_support import (
    ALL_WIDTH,
    INE,
    OCCUPATION,
    WIDTH,
    World,
    approve,
    make_publication_world,
    run,
    site_of,
    width_text,
)
from tests.strip_review_support import review_entry

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
A, B, C = "revisora-a", "revisora-b", "murcialito"
SENTINEL = "valor-secreto-rechazado"
FEATURE_PROPERTIES = {
    "via",
    "nombre",
    "tipo",
    "etiqueta",
    "texto",
    "aviso",
    "aviso_medida",
    "senales",
}
SIGNAL_PROPERTIES = {"senal", "confianza", "evidencia", "cita", "atribucion", "revision"}
NEW_MODULES = (
    "src/parcel_intel/domain/published_strip.py",
    "src/parcel_intel/domain/published_strip_texts.py",
    "src/parcel_intel/ports/published_strip_sink.py",
    "src/parcel_intel/adapters/published_layers/strip_sink.py",
    "src/parcel_intel/application/publish_strip_indicios.py",
)
FORBIDDEN_PHRASES = ("invasión", "ocupación ilegal", "usurpación", "ilegal")


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("publicar-franja no usa red")

    monkeypatch.setattr(socket.socket, "connect", forbidden)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _layer(world: World) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (site_of(world) / "franjas" / f"{INE}.geojson").read_text("utf-8")
    )
    return data


def _sidecar(world: World) -> dict[str, Any]:
    path = site_of(world) / "franjas" / f"{INE}.geojson.procedencia.json"
    data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return data


def _publish_trails(world: World) -> None:
    args = cli._build_parser().parse_args(
        [
            "publicar-capas",
            "--capa",
            "vias_pecuarias",
            "--municipio",
            INE,
            "--entrada",
            str(world.derived),
            "--salida",
            str(site_of(world)),
        ]  # fmt: skip
    )
    assert args.func(args) == 0


def _all_text(world: World) -> str:
    return "\n".join(
        path.read_text("utf-8")
        for path in sorted(site_of(world).rglob("*"))
        if path.is_file() and ("franjas" in path.parts or path.name.startswith("indice"))
    )


# --- CA1 -----------------------------------------------------------------------------------
def test_ca1_feature_por_pieza_con_ficha_y_senal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un indicio de franja `aprobado` y vigente (#534) de una señal publicable, cuando se ejecuta `publicar-franja`, entonces sale en `site/datos/franjas/<ine>.geojson` una feature por pieza con su id público, la geometría de la pieza (la misma que `site/datos/vias_pecuarias/`), `via`, `nombre`, `tipo`, la ficha (etiqueta, texto «posible ocupación parcial de la franja, a verificar», aviso, aviso de medida por pieza) y, por señal aprobada, confianza en palabras, evidencia en palabras, cita, atribución y modalidad de revisión; sin geometría de recintos ni de parcelas, sin uso SIGPAC, sin titularidad, sin número de parcelas ni anchuras en metros."""
    world = make_publication_world(tmp_path)
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    _publish_trails(world)
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert f"{INE}: 1 piezas (estrechamiento_via_pecuaria 1) -> " in out
    layer = _layer(world)
    assert len(layer["features"]) == 1
    feature = layer["features"][0]
    assert feature["id"] == strip_public_id(INE, "2804301")
    trails = json.loads((site_of(world) / "vias_pecuarias" / f"{INE}.geojson").read_text("utf-8"))
    same = next(f for f in trails["features"] if f["id"] == "2804301")
    assert json.dumps(feature["geometry"]) == json.dumps(same["geometry"])
    properties = feature["properties"]
    assert set(properties) == FEATURE_PROPERTIES
    assert properties["via"] == "vp-2804301"
    assert properties["nombre"] == "Vereda de la Sierra"
    assert properties["tipo"] == "Vereda"
    assert properties["etiqueta"] == STRIP_LABEL
    assert properties["texto"] == STRIP_TEXT
    assert "Posible ocupación parcial de la franja" in properties["texto"]
    assert "a verificar" in properties["texto"]
    assert properties["aviso"] == WARNING
    assert properties["aviso_medida"] == STRIP_MEASURE_WARNING
    [signal] = properties["senales"]
    assert set(signal) == SIGNAL_PROPERTIES
    assert signal == {
        "senal": WIDTH,
        "confianza": "media",
        "evidencia": (
            "Según Catastro, las parcelas de camino cubren el 20 % de la superficie de la "
            "franja de esta vía en el municipio."
        ),
        "cita": "Dirección General del Catastro, 01/12/2026",
        "atribucion": CATASTRO_ATTRIBUTION,
        "revision": "simple",
    }
    text = (site_of(world) / "franjas" / f"{INE}.geojson").read_text("utf-8")
    for absent in (
        "anchura",
        "parcelas_de_camino",
        "usos",
        "recinto",
        "SIGPAC",
        "TA",
        "10.0",
        "2.0",
    ):
        assert absent not in text, absent
    assert not banned_words_in(text)


# --- CA2 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("case", ["propuesto", "rechazado", "en_disputa", "pendiente_segunda"])
def test_ca2_lo_no_aprobado_no_sale_y_no_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """CA2. Dado un indicio `propuesto`, `rechazado`, `en_disputa` o pendiente de segunda revisión, cuando se publica, entonces no sale (y no hace fallar); dado uno `caducado` o una revisión huérfana de una señal publicable, el municipio falla, el comando sale con 1 y no escribe nada, nombrando `<senal>/<pieza>`."""
    world = make_publication_world(tmp_path)
    if case in ("en_disputa", "pendiente_segunda"):
        world.write_roster([A, B])
    if case == "rechazado":
        world.write_reviews(A, [review_entry(WIDTH, "2804301", "rechazado", A, note="No se ve.")])
    if case == "en_disputa":
        world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
        world.write_reviews(B, [review_entry(WIDTH, "2804301", "rechazado", B, note="No se ve.")])
    if case == "pendiente_segunda":
        world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert f"{INE}: sin indicios aprobados" in out
    assert not (site_of(world) / "franjas").exists()


@pytest.mark.parametrize("case", ["caducado", "huerfana"])
def test_ca2_caducado_o_huerfana_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """CA2 (segunda parte): caducado o huérfana → falla, sale con 1, no escribe y nombra `<senal>/<pieza>`."""
    world = make_publication_world(tmp_path)
    good = approve(world, A, WIDTH, "2804303")
    if case == "caducado":
        bad = {**approve(world, A, WIDTH, "2804301"), "huella_sha256": "ab" * 32}
        key = f"{WIDTH}/2804301"
    else:
        bad = review_entry(WIDTH, "2804302-1", "rechazado", A, note="No es indicio.")
        key = f"{WIDTH}/2804302-1"
    world.write_reviews(A, [good, bad])
    code, _, err = run(world, capsys)
    assert code == 1
    assert f"FALLO {INE}: " in err
    assert key in err
    assert not site_of(world).exists()


# --- CA3 -----------------------------------------------------------------------------------
def test_ca3_entrada_fuera_de_lista_o_con_referencia_falla_sin_repetir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un fichero interno de señal o una capa derivada con una propiedad fuera de la lista blanca, o con texto con forma de referencia catastral o de localizador, cuando se publica, entonces falla sin escribir y el mensaje no repite el valor. Además, la última barrera del sink rechaza (sin escribir nada) un fichero, procedencia o índice con una clave fuera de la lista blanca, una referencia, un localizador, una palabra vetada o un término de titularidad."""
    reference = "28043A00100012"

    def width_with(change: str) -> str:
        data = json.loads(
            width_text(
                {
                    "2804301": ("indicio", 0.2, 0.48),
                    "2804302-1": ("sin_indicio", 0.9, None),
                    "2804302-2": ("sin_parcela_camino", None, None),
                    "2804303": ("indicio", 0.1, 0.64),
                }
            )
        )
        if change == "propiedad":
            data["features"][0]["properties"][SENTINEL] = 1
        else:
            data["features"][0]["properties"]["motivo"] = f"{SENTINEL} {reference}"
        return json.dumps(data)

    def layer_with(change: str) -> str:
        path = tmp_path / "base"
        world = make_publication_world(path)
        data = json.loads((world.derived / "vias_pecuarias" / f"{INE}.geojson").read_text("utf-8"))
        if change == "propiedad":
            data["features"][0]["properties"][SENTINEL] = 1
        else:
            data["features"][0]["properties"]["nombre"] = f"Vereda {reference}"
        return json.dumps(data)

    for source in ("senal", "capa"):
        for change in ("propiedad", "referencia"):
            world = make_publication_world(tmp_path / f"{source}-{change}")
            world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
            if source == "senal":
                world.write_width(width_with(change))
            else:
                world.write_layer(layer_with(change))
            code, out, err = run(world, capsys)
            assert code == 1, (source, change)
            assert SENTINEL not in out + err
            assert reference not in out + err
            assert not site_of(world).exists()


def _good_publication(tmp_path: Path) -> tuple[World, Any]:
    from parcel_intel.cli.main import build_publish_strip_use_case

    world = make_publication_world(tmp_path)
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    captured: list[Any] = []

    class _Capture:
        def publish(self, publications: Any, retire: Any) -> Any:
            captured.extend(publications)
            return (), ()

    use_case = build_publish_strip_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
        site_of(world),
    )
    use_case._sink = _Capture()
    assert not use_case.execute([INE]).failed
    return world, captured[0]


@pytest.mark.parametrize(
    "where",
    ["feature", "senal", "coleccion", "procedencia", "indice", "referencia", "localizador",
     "vetada", "titularidad"],
)  # fmt: skip
def test_ca3_ultima_barrera_del_sink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """CA3 (barrera del sink): clave fuera de lista, referencia, localizador, palabra vetada o término de titularidad → no escribe nada."""
    world, publication = _good_publication(tmp_path)
    original_feature = strip_sink.feature_document
    original_layer = strip_sink.layer_document
    original_sidecar = strip_sink.sidecar_document
    original_index = index_module.build_index
    texts = {
        "referencia": "Vereda 28043A00100012",
        "localizador": "https://example.invalid/?parcela=12",
        "vetada": "Vereda ilegal",
        "titularidad": "Vereda a nombre de alguien",
    }

    def feature(item: Any) -> dict[str, Any]:
        document = original_feature(item)
        props = cast(dict[str, Any], document["properties"])
        if where == "feature":
            props[SENTINEL] = 1
        if where == "senal":
            props["senales"][0][SENTINEL] = 1
        if where in texts:
            props["nombre"] = texts[where]
        return document

    def layer(publication: Any, provenance: Any) -> dict[str, Any]:
        document = original_layer(publication, provenance)
        if where == "coleccion":
            cast(dict[str, Any], document["properties"])[SENTINEL] = 1
        return document

    def sidecar(publication: Any, provenance: Any) -> dict[str, Any]:
        document = original_sidecar(publication, provenance)
        if where == "procedencia":
            document[SENTINEL] = 1
        return document

    def index(entries: Any, url: str) -> Any:
        document, provenance = original_index(entries, url)
        if where == "indice":
            document[SENTINEL] = 1
        return document, provenance

    monkeypatch.setattr(strip_sink, "feature_document", feature)
    monkeypatch.setattr(strip_sink, "layer_document", layer)
    monkeypatch.setattr(strip_sink, "sidecar_document", sidecar)
    monkeypatch.setattr(strip_sink, "build_index", index)
    sink = GeoJsonPublishedStripSink(site_of(world), "https://example.invalid/repo")
    with pytest.raises(PublishedLayerError) as error:
        sink.publish([publication], [])
    message = str(error.value)
    assert SENTINEL not in message
    for value in texts.values():
        assert value not in message
    assert not site_of(world).exists()


# --- CA4 -----------------------------------------------------------------------------------
def test_ca4_sigpac_apagado_no_se_lee_ni_sale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dada la señal `ocupacion_franja_sigpac` con `SIGPAC_REDISTRIBUTION_CONFIRMATION = None` (hoy), cuando se publica con aprobados de SIGPAC en `curated/`, entonces no se lee su fichero, ningún indicio suyo sale, el resumen dice `ocupacion_franja_sigpac: no se publica (licencia de SIGPAC sin confirmar en REGISTRY.md); N revisiones sin usar` y ni el fichero, ni su `.procedencia.json`, ni el índice contienen «SIGPAC», «FEGA», «recinto» ni ningún dato derivado de SIGPAC. Una pieza solo con SIGPAC aprobado no sale."""
    assert SIGPAC_REDISTRIBUTION_CONFIRMATION is None
    world = make_publication_world(tmp_path)
    world.write_reviews(
        A,
        [
            approve(world, A, WIDTH, "2804301"),
            approve(world, A, OCCUPATION, "2804301"),
            approve(world, A, OCCUPATION, "2804302-1"),
        ],
    )

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("con la puerta cerrada no se lee el fichero de SIGPAC")

    monkeypatch.setattr(GeoJsonStripOccupationReader, "read", never)
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert (
        "ocupacion_franja_sigpac: no se publica (licencia de SIGPAC sin confirmar en "
        "REGISTRY.md); 2 revisiones sin usar"
    ) in out
    layer = _layer(world)
    assert [f["id"] for f in layer["features"]] == [strip_public_id(INE, "2804301")]
    assert [s["senal"] for s in layer["features"][0]["properties"]["senales"]] == [WIDTH]
    folded = _fold(_all_text(world))
    for word in ("sigpac", "fega", "recinto", "agricola", "0.75"):
        assert word not in folded, word


def test_ca4_encender_sigpac_exige_registry() -> None:
    """CA4 (diseño §2): si la constante no es `None`, REGISTRY.md anota `redistribucion: publicable` y la URL de la confirmación en la sección de SIGPAC."""
    spec = STRIP_SIGNALS[OCCUPATION]
    assert spec.publication_gate is SIGPAC_REDISTRIBUTION_CONFIRMATION
    if SIGPAC_REDISTRIBUTION_CONFIRMATION is None:
        assert not spec.publishable
        return
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text("utf-8")
    start = registry.index("SIGPAC de la Comunidad de Madrid")
    section = registry[start : registry.find("\n## ", start + 1)]
    assert "redistribucion: publicable" in section
    assert SIGPAC_REDISTRIBUTION_CONFIRMATION.confirmation_url in section


# --- CA5 -----------------------------------------------------------------------------------
def test_ca5_cita_de_catastro_y_porcentaje(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un indicio de `estrechamiento_via_pecuaria` aprobado, cuando se publica, entonces lleva la cita «Dirección General del Catastro, dd/mm/aaaa» (fecha de descarga más antigua de la procedencia de Catastro de ese fichero), `CATASTRO_ATTRIBUTION` (aviso de no fehaciencia) y la evidencia solo como porcentaje de la franja cubierto por parcelas de camino («N %», o «menos del 1 %»), sin parcelas, referencias, recuentos ni anchuras en metros."""
    world = make_publication_world(tmp_path, ALL_WIDTH)
    data = json.loads((world.width / f"{INE}.geojson").read_text("utf-8"))
    first = data["properties"]["procedencia_catastro"][0]
    data["properties"]["procedencia_catastro"] = [
        first,
        {**first, "fecha_descarga": "2026-11-20", "url": "https://example.invalid/otra"},
    ]
    world.write_width(json.dumps(data))
    world.write_reviews(A, [approve(world, A, WIDTH, piece) for piece in ALL_WIDTH])
    code, _, err = run(world, capsys)
    assert code == 0, err
    expected = {
        "2804301": "20 %",
        "2804302-1": "menos del 1 %",
        "2804302-2": "13 %",
        "2804303": "10 %",
    }
    features = {f["id"]: f for f in _layer(world)["features"]}
    for piece, percentage in expected.items():
        [signal] = features[strip_public_id(INE, piece)]["properties"]["senales"]
        assert signal["cita"] == "Dirección General del Catastro, 20/11/2026"
        assert signal["atribucion"] == CATASTRO_ATTRIBUTION
        assert "carece de fehaciencia" in signal["atribucion"]
        assert signal["evidencia"] == (
            f"Según Catastro, las parcelas de camino cubren el {percentage} de la superficie "
            "de la franja de esta vía en el municipio."
        )
        assert re.findall(r"\d+", signal["evidencia"]) in ([percentage.split()[0]], ["1"])
    text = (site_of(world) / "franjas" / f"{INE}.geojson").read_text("utf-8")
    assert "anchura" not in text and "parcelas_de_camino" not in text and "ratio" not in text


# --- CA6 -----------------------------------------------------------------------------------
def test_ca6_marca_de_los_textos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Todo texto público de la ficha sale de constantes aprobadas con la marca `STRIP_INDICIO_TEXT_VALIDATION` (fecha, URL del comentario del fundador y sha256 del texto canónico); sin marca o con otra huella el comando sale con 1 sin leer ningún municipio ni escribir nada. Ningún texto contiene «invasión», «ocupación ilegal», «usurpación», «ilegal» ni un nombre de persona (`banned_words_in`, `OWNERSHIP_TERMS`), comprobado sobre los textos, el código fuente de los módulos nuevos y la salida real."""
    assert STRIP_INDICIO_TEXT_VALIDATION.text_hash == compute_strip_indicio_text_hash()
    assert (
        STRIP_INDICIO_TEXT_VALIDATION.validation_url
        == (
            "https://github.com/murcialito/paso-comun/issues/446#issuecomment-7437093780"  # renovada en #446
        )
    )
    texts = strip_indicio_text_fingerprint()
    for mode_text in REVIEW_MODE_TEXTS.values():
        assert mode_text in texts

    def check(text: str, label: str) -> None:
        folded = _fold(text)
        assert not banned_words_in(text), label
        assert not any(_fold(term) in folded for term in OWNERSHIP_TERMS), label
        for phrase in FORBIDDEN_PHRASES:
            assert _fold(phrase) not in folded, label

    check(texts, "textos")
    for module in NEW_MODULES:
        check((ROOT / module).read_text("utf-8"), module)

    world = make_publication_world(tmp_path)
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    code, _, err = run(world, capsys)
    assert code == 0, err
    check(_all_text(world), "salida")

    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("sin marca no se lee ningún municipio")

    monkeypatch.setattr(GeoJsonLivestockTrailPiecesReader, "get_pieces", never)
    before = {p: p.read_bytes() for p in site_of(world).rglob("*") if p.is_file()}
    other = STRIP_INDICIO_TEXT_VALIDATION.__class__(
        STRIP_INDICIO_TEXT_VALIDATION.validated_by_founder,
        STRIP_INDICIO_TEXT_VALIDATION.validation_url,
        "cd" * 32,
    )
    monkeypatch.setattr(published_strip_texts, "STRIP_INDICIO_TEXT_VALIDATION", other)
    code, _, err = run(world, capsys)
    assert code == 1
    assert "STRIP_INDICIO_TEXT_VALIDATION" in err
    monkeypatch.undo()
    monkeypatch.setattr(GeoJsonLivestockTrailPiecesReader, "get_pieces", never)
    monkeypatch.setattr(published_strip_texts, "STRIP_TEXT", STRIP_TEXT + " Otro.")
    code, _, _ = run(world, capsys)
    assert code == 1
    after = {p: p.read_bytes() for p in site_of(world).rglob("*") if p.is_file()}
    assert after == before


# --- CA7 -----------------------------------------------------------------------------------
def test_ca7_procedencia_indice_peso_y_reproducible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. El fichero publicado lleva `.procedencia.json` con la geometría (IDEM: fuente, URL, fecha de descarga, licencia), por señal publicada su método, umbrales con `validados: false` y las procedencias de su fuente (Catastro con `redistribucion: solo_uso_interno`), la marca de los textos y el recuento por modalidad; entra en `site/datos/indice.json` como capa `franjas`, pesa menos de 3.000.000 bytes y es reproducible byte a byte (dos ejecuciones dan los mismos bytes; sin fecha de generación)."""
    world = make_publication_world(tmp_path)
    world.write_reviews(
        A, [approve(world, A, WIDTH, "2804301"), approve(world, A, WIDTH, "2804303")]
    )
    _publish_trails(world)
    code, _, err = run(world, capsys)
    assert code == 0, err
    sidecar = _sidecar(world)
    geometry = sidecar["geometria"]
    assert {"fuente", "url", "fecha_descarga", "licencia"} <= set(geometry)
    assert geometry["redistribucion"] == "publicable"
    [signal] = sidecar["senales"]
    assert signal["senal"] == WIDTH
    assert signal["metodo"] == "estrechamiento_via_pecuaria@2"
    assert signal["umbrales"]["validados"] is False
    assert signal["umbrales"]["razon_indicio"] == 0.5
    assert signal["fuentes"] and all(
        f["redistribucion"] == "solo_uso_interno" for f in signal["fuentes"]
    )
    assert sidecar["textos"] == {
        "validado_por_fundador": "2026-12-05",
        "url": STRIP_INDICIO_TEXT_VALIDATION.validation_url,
        "sha256": STRIP_INDICIO_TEXT_VALIDATION.text_hash,
    }
    assert sidecar["revision"] == {
        "revision_simple": 2,
        "doble_revision": 0,
        "revision_desempate": 0,
    }
    index = json.loads((site_of(world) / "indice.json").read_text("utf-8"))
    [entry] = index["municipios"]
    assert entry["capas"]["franjas"] == f"franjas/{INE}.geojson"
    assert entry["capas"]["vias_pecuarias"] == f"vias_pecuarias/{INE}.geojson"
    path = site_of(world) / "franjas" / f"{INE}.geojson"
    assert path.stat().st_size < 3_000_000
    first = {p: p.read_bytes() for p in site_of(world).rglob("*") if p.is_file()}
    code, _, _ = run(world, capsys)
    assert code == 0
    assert {p: p.read_bytes() for p in site_of(world).rglob("*") if p.is_file()} == first
    assert "generado" not in _all_text(world)


# --- CA8 -----------------------------------------------------------------------------------
def test_ca8_todo_o_nada_entre_municipios(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Todo o nada por municipio y por ejecución (como `publicar-candidatos`): si un municipio falla no se escribe nada de ninguno, los demás se evalúan y se informan, y el comando sale con 1. Un municipio sin indicios aprobados publicables informa «sin indicios aprobados», no es fallo y retira su fichero anterior de `site/datos/franjas/` si lo había (`retirado`), actualizando el índice."""
    world = make_publication_world(tmp_path)
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    code, out, err = run(world, capsys, "--municipio", "28013")
    assert code == 1
    assert "FALLO 28013: " in err
    assert f"{INE}: 1 piezas" in out
    assert not site_of(world).exists()


def test_ca8_sin_aprobados_retira(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA8 (retirada): sin aprobados se retira el fichero anterior y el índice se actualiza."""
    world = make_publication_world(tmp_path)
    _publish_trails(world)
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    assert run(world, capsys)[0] == 0
    franjas = site_of(world) / "franjas"
    assert (franjas / f"{INE}.geojson").is_file()
    world.write_reviews(A, [review_entry(WIDTH, "2804301", "rechazado", A, note="No se ve.")])
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert f"{INE}: sin indicios aprobados; retirado" in out
    assert not (franjas / f"{INE}.geojson").exists()
    assert not (franjas / f"{INE}.geojson.procedencia.json").exists()
    index = json.loads((site_of(world) / "indice.json").read_text("utf-8"))
    assert set(index["municipios"][0]["capas"]) == {"vias_pecuarias"}
    code, out, _ = run(world, capsys)
    assert code == 0
    assert f"{INE}: sin indicios aprobados\n" in out


# --- CA9 -----------------------------------------------------------------------------------
def _tree(directory: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(directory)): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


def test_ca9_kit_qfield_y_visor(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA9. Dado `site/datos/franjas/` publicado, cuando se ejecutan `publicar-kit-campo` y `publicar-kit-campo-qfield`, entonces terminan bien y sus salidas son byte a byte las de sin `franjas/` (lo admiten y no lo exportan); el visor sigue validando el índice con la capa nueva."""
    world = make_publication_world(tmp_path)
    _publish_trails(world)

    def kits(label: str) -> dict[str, bytes]:
        result: dict[str, bytes] = {}
        for command in ("publicar-kit-campo", "publicar-kit-campo-qfield"):
            out = tmp_path / label / command
            args = cli._build_parser().parse_args(
                [
                    command,
                    "--municipio",
                    INE,
                    "--entrada",
                    str(site_of(world)),
                    "--salida",
                    str(out),
                ]
            )
            assert args.func(args) == 0, command
            result.update({f"{command}/{k}": v for k, v in _tree(out).items()})
        capsys.readouterr()
        return result

    without = kits("sin")
    world.write_reviews(A, [approve(world, A, WIDTH, "2804301")])
    assert run(world, capsys)[0] == 0
    assert (site_of(world) / "franjas" / f"{INE}.geojson").is_file()
    assert kits("con") == without
    index = (site_of(world) / "indice.json").read_text("utf-8")
    result = _node_json(
        tmp_path / "nodo",
        'import { validarIndice } from "./controlador.js";'
        'import { readFileSync } from "node:fs";'
        "console.log(JSON.stringify(validarIndice(JSON.parse(readFileSync(0, 'utf8')))));",
        index,
    )
    assert isinstance(result, list)
    assert result[0]["capas"]["franjas"] == f"franjas/{INE}.geojson"


# --- CA10 ----------------------------------------------------------------------------------
def test_ca10_id_publico_estable_y_solo_con_datos_publicos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. El id público de una feature es estable entre ejecuciones, no contiene ni deriva de un `record_id`, `candidate_id`, `ti-…` ni huella, y no colisiona con los ids de `vias_pecuarias`."""
    world = make_publication_world(tmp_path, ALL_WIDTH)
    world.write_reviews(A, [approve(world, A, WIDTH, piece) for piece in ALL_WIDTH])
    _publish_trails(world)
    assert run(world, capsys)[0] == 0
    ids = [f["id"] for f in _layer(world)["features"]]
    assert run(world, capsys)[0] == 0
    assert [f["id"] for f in _layer(world)["features"]] == ids
    for piece, public in zip(sorted(ALL_WIDTH), ids, strict=True):
        seed = f"franja_publica@1|{INE}|{piece}"
        assert public == hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        assert re.fullmatch(r"[0-9a-f]{16}", public)
        assert piece not in public and not public.startswith("ti-")
    fingerprints = {entry["huella_sha256"][:16] for entry in json.loads(
        (world.curated / INE / "revisiones" / f"{A}.json").read_text("utf-8"))["revisiones"]}  # fmt: skip
    assert not fingerprints & set(ids)
    trails = json.loads((site_of(world) / "vias_pecuarias" / f"{INE}.geojson").read_text("utf-8"))
    assert not {f["id"] for f in trails["features"]} & set(ids)


# --- CA11 ----------------------------------------------------------------------------------
def test_ca11_caso_no_trivial(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA11. Caso no trivial: la misma vía en dos piezas (`CD_VP-1`, `CD_VP-2`) con indicios aprobados en las dos, una pieza multipolígono, una pieza con las dos señales aprobadas (con SIGPAC apagado solo sale la de Catastro) y una aprobada con doble revisión junto a otra con desempate."""
    world = make_publication_world(tmp_path, ALL_WIDTH)
    world.write_roster([A, B])
    world.write_reviews(
        A,
        [
            approve(world, A, WIDTH, "2804301"),
            approve(world, A, OCCUPATION, "2804301"),
            approve(world, A, WIDTH, "2804302-1"),
            approve(world, A, WIDTH, "2804302-2"),
            approve(world, A, WIDTH, "2804303"),
        ],
    )
    world.write_reviews(
        B,
        [
            approve(world, B, WIDTH, "2804301", "2026-12-03T11:00:00+01:00"),
            approve(world, B, OCCUPATION, "2804301", "2026-12-03T11:00:00+01:00"),
            approve(world, B, WIDTH, "2804302-1", "2026-12-03T11:00:00+01:00"),
            approve(world, B, WIDTH, "2804302-2", "2026-12-03T11:00:00+01:00"),
            review_entry(
                WIDTH, "2804303", "rechazado", B, "2026-12-03T11:00:00+01:00", note="No se ve."
            ),
        ],
    )
    tiebreak = approve(world, C, WIDTH, "2804303", "2026-12-04T10:00:00+01:00")
    world.write_reviews(C, [{**tiebreak, "review_note": "Se ve sobre el terreno."}])
    code, out, err = run(world, capsys)
    assert code == 0, err
    assert "2 revisiones sin usar" in out
    layer = _layer(world)
    features = {f["id"]: f for f in layer["features"]}
    assert len(features) == 4
    first, second = (features[strip_public_id(INE, p)] for p in ("2804302-1", "2804302-2"))
    assert first["properties"]["via"] == second["properties"]["via"] == "vp-2804302"
    assert first["id"] != second["id"]
    multi = features[strip_public_id(INE, "2804303")]
    assert multi["geometry"]["type"] == "MultiPolygon"
    assert len(multi["geometry"]["coordinates"]) == 2
    assert multi["properties"]["senales"][0]["revision"] == "desempate"
    both = features[strip_public_id(INE, "2804301")]
    assert [s["senal"] for s in both["properties"]["senales"]] == [WIDTH]
    assert both["properties"]["senales"][0]["revision"] == "doble"
    assert layer["properties"]["revision"] == {
        "revision_simple": 0,
        "doble_revision": 3,
        "revision_desempate": 1,
    }
    assert layer["properties"]["formato"] == "franjas@1"
    assert layer["properties"]["metodo"] == "publicacion_franja@1"
