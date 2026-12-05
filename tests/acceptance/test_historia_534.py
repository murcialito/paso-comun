"""Historia #534: revisión humana de los indicios de franja (pieza por señal, huella y
`revision-franja`). Todo sintético y sin red."""

import dataclasses
import json
import socket
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import (
    CANDIDATE_TIEBREAKERS,
    TRANSITION,
    CandidateReview,
    CandidateReviewSet,
    ReviewerRoster,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.historic_trail import ReviewStatus
from parcel_intel.domain.review_resolution import REVIEW_TIEBREAKERS, resolve_reviews
from parcel_intel.domain.strip_review import (
    InvalidStripReviewError,
    StaleStripApprovalError,
    StripReview,
    StripReviewStatus,
    check_strip_approvals_current,
    strip_fingerprint,
)
from tests.strip_review_support import (
    DEFAULT_WIDTH,
    INE,
    OCCUPATION,
    PIECES,
    WIDTH,
    World,
    indicio_of,
    layer_text,
    make_world,
    occupation_text,
    review_entry,
    use_case,
    width_text,
)

pytestmark = pytest.mark.acceptance

SENTINEL = "valor-secreto-rechazado"
A, B, C = "revisora-a", "revisora-b", "murcialito"
DOUBLE = ReviewerRoster((A, B))
T1, T2, T3 = "2026-12-03T10:00", "2026-12-03T11:00", "2026-12-04T10:00"


@pytest.fixture(autouse=True)
def _sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("la revisión de franjas no usa red")

    monkeypatch.setattr(socket.socket, "connect", forbidden)


def _state(world: World) -> Any:
    listing = use_case(world).execute([INE])[0]
    assert listing.state is not None, listing.error
    return listing.state


def _item(world: World, signal: str, piece: str) -> Any:
    for item in _state(world).indicios:
        if (item.indicio.signal, item.indicio.piece_id) == (signal, piece):
            return item
    raise AssertionError("indicio no encontrado")


def _fail(world: World) -> str:
    listing = use_case(world).execute([INE])[0]
    assert listing.outcome == "fallo", listing.outcome
    assert listing.error is not None
    return listing.error


def _approve(world: World, who: str, signal: str, piece: str, at: str) -> dict[str, Any]:
    return review_entry(
        signal, piece, "aprobado", who, at, fingerprint=_item(world, signal, piece).fingerprint
    )


def _run(world: World, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str, str]:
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
            *extra,
        ]  # fmt: skip
    )
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# --- CA1 -----------------------------------------------------------------------------------
def test_ca1_formato_cerrado_y_reglas_de_237(tmp_path: Path) -> None:
    """Dado `curated/franjas/<ine>/revisiones/<usuario>.json` con el formato cerrado del
    diseño, cuando se lee, entonces cada entrada es una revisión de (`senal`, `pieza`) con
    las reglas de #237; cualquier desviación rechaza el fichero entero y el municipio falla.
    Ningún mensaje repite el valor."""
    world = make_world(tmp_path)
    fingerprint = _item(world, WIDTH, "2804301").fingerprint
    world.write_reviews(
        A,
        [
            review_entry(WIDTH, "2804301", "aprobado", A, fingerprint=fingerprint),
            review_entry(OCCUPATION, "2804301", "rechazado", A, note="No se ve cultivo."),
        ],
    )
    state = _state(world)
    assert len(_item(world, WIDTH, "2804301").reviews) == 1
    assert _item(world, WIDTH, "2804301").status == "approved"
    assert _item(world, OCCUPATION, "2804301").status == "rejected"
    assert state.orphans == ()

    good = review_entry(WIDTH, "2804301", "aprobado", A, fingerprint=fingerprint)
    bad_cases: dict[str, list[dict[str, Any]]] = {
        "clave desconocida": [{**good, SENTINEL: 1}],
        "señal fuera de la lista": [{**good, "senal": SENTINEL}],
        "pieza con otra forma": [{**good, "pieza": SENTINEL}],
        "review propuesto": [{**good, "review": "propuesto"}],
        "reviewed_by distinto del fichero": [{**good, "reviewed_by": SENTINEL}],
        "sin zona horaria": [{**good, "reviewed_at": "2026-12-03T10:00:00"}],
        "aprobar sin huella": [
            {k: v for k, v in good.items() if k != "huella_sha256"},
        ],
        "huella mal formada": [{**good, "huella_sha256": SENTINEL}],
        "rechazar sin nota": [review_entry(WIDTH, "2804301", "rechazado", A)],
        "nota con referencia catastral": [
            review_entry(WIDTH, "2804301", "rechazado", A, note=f"{SENTINEL} 28043A00100012")
        ],
        "nota con palabra vetada": [
            review_entry(WIDTH, "2804301", "rechazado", A, note=f"{SENTINEL} ilegal")
        ],
        "(señal, pieza) repetida": [good, good],
    }
    for label, entries in bad_cases.items():
        world.write_reviews(A, entries)
        error = _fail(world)
        assert SENTINEL not in error, label
        assert "28043A00100012" not in error, label
    # municipio distinto
    path = world.write_reviews(A, [good])
    path.write_text(json.dumps({"municipio": "28001", "revisiones": [good]}), encoding="utf-8")
    assert "municipio" in _fail(world)
    # clave de primer nivel desconocida
    path.write_text(
        json.dumps({"municipio": INE, "revisiones": [good], SENTINEL: 1}), encoding="utf-8"
    )
    assert SENTINEL not in _fail(world)


def test_ca1_el_mensaje_no_repite_el_valor_en_stdout_ni_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Centinela `valor-secreto-rechazado` ausente en stdout y stderr."""
    world = make_world(tmp_path)
    world.write_reviews(A, [review_entry(WIDTH, "2804301", "aprobado", A, fingerprint=SENTINEL)])
    code, out, err = _run(world, capsys, "--municipio", INE)
    assert code == 1
    assert SENTINEL not in out + err
    assert err.startswith(f"FALLO {INE}: ")


# --- CA2 -----------------------------------------------------------------------------------
def test_ca2_la_huella_caduca_con_lo_que_vio_la_revisora(tmp_path: Path) -> None:
    """Dado un indicio y una aprobación con su huella actual, cuando se lista, entonces está
    `aprobado`; si cambia la fracción redondeada, la confianza, el nombre, el tipo, el
    método o la geometría (a 0,01 m), caduca; si cambia solo la procedencia, sigue vigente."""
    world = make_world(tmp_path)
    world.write_reviews(A, [_approve(world, A, WIDTH, "2804301", "2026-12-03T10:00:00+01:00")])
    assert _item(world, WIDTH, "2804301").status == "approved"

    base = indicio_of(world, WIDTH, "2804301")
    reference = strip_fingerprint(base)
    shape = base.geometry
    assert isinstance(shape, Geometry)
    moved = dataclasses.replace(
        shape, rings=tuple(tuple((x + 0.01, y) for x, y in ring) for ring in shape.rings)
    )
    changed = {
        "fracción": dataclasses.replace(base, fraction=0.3),
        "confianza": dataclasses.replace(base, confidence="baja"),
        "nombre": dataclasses.replace(base, name="Otro nombre"),
        "tipo": dataclasses.replace(base, trail_type="Cordel"),
        "método": dataclasses.replace(base, method="estrechamiento_via_pecuaria@1"),
        "geometría": dataclasses.replace(base, geometry=moved),
    }
    for label, indicio in changed.items():
        assert strip_fingerprint(indicio) != reference, label
    same = {
        "fracción por debajo de 3 decimales": dataclasses.replace(base, fraction=0.2004),
        "geometría por debajo de 0,01 m": dataclasses.replace(
            base,
            geometry=dataclasses.replace(
                shape, rings=tuple(tuple((x + 0.001, y) for x, y in r) for r in shape.rings)
            ),
        ),
    }
    for label, indicio in same.items():
        assert strip_fingerprint(indicio) == reference, label

    # Cambia la fracción en el fichero: la aprobación caduca y el listado da la huella nueva.
    world.write_width(width_text({**DEFAULT_WIDTH, "2804301": ("indicio", 0.3, 0.48)}))
    item = _item(world, WIDTH, "2804301")
    assert item.status == "stale"
    assert item.stale_approvals()[0].strip_sha256 == reference
    assert item.fingerprint != reference

    # Solo cambia la procedencia (fecha y URL de descarga): sigue vigente.
    world.write_width(width_text(DEFAULT_WIDTH).replace("2026-12-01", "2027-01-15"))
    world.write_width(
        width_text(DEFAULT_WIDTH)
        .replace("2026-12-01", "2027-01-15")
        .replace("example.invalid/fuente", "example.invalid/otra")
    )
    assert _item(world, WIDTH, "2804301").status == "approved"


# --- CA3 -----------------------------------------------------------------------------------
def test_ca3_huerfanas_y_salida_con_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Dada una revisión de una pieza que ya no es indicio (o que no existe), cuando se
    lista, entonces es huérfana. Con caducadas o huérfanas el comando sale con 1."""
    world = make_world(tmp_path)
    world.write_reviews(
        A,
        [
            review_entry(WIDTH, "2804302-1", "rechazado", A, note="Ya no es indicio."),
            review_entry(WIDTH, "2809999", "rechazado", A, note="No existe."),
        ],
    )
    state = _state(world)
    assert [(o.signal, o.piece_id) for o in state.orphans] == [
        (WIDTH, "2804302-1"),
        (WIDTH, "2809999"),
    ]
    assert not state.is_current()
    with pytest.raises(StaleStripApprovalError):
        check_strip_approvals_current(state)
    code, out, _ = _run(world, capsys, "--municipio", INE)
    assert code == 1
    assert f"huérfana {WIDTH} 2804302-1 {A}" in out
    assert f"huérfana {WIDTH} 2809999 {A}" in out

    caducada = make_world(tmp_path / "otra")
    caducada.write_reviews(A, [review_entry(WIDTH, "2804301", "aprobado", A, fingerprint="0" * 64)])
    code, out, _ = _run(caducada, capsys, "--municipio", INE)
    assert code == 1
    assert "caducado" in out and "aprobada=" + "0" * 64 in out


# --- CA4 -----------------------------------------------------------------------------------
def test_ca4_doble_revision(tmp_path: Path) -> None:
    """Con `revisoras.json` de dos o más revisoras, una sola revisión deja el indicio
    `propuesto`; dos aprobaciones vigentes → `aprobado` (`doble`); dos rechazos →
    `rechazado`; una y una → `en_disputa`; el desempate es el de `CANDIDATE_TIEBREAKERS`.
    Sin el fichero, transición (`simple`)."""
    world = make_world(tmp_path)
    # Sin revisoras.json: transición.
    world.write_reviews(A, [_approve(world, A, WIDTH, "2804301", "2026-12-03T10:00:00+01:00")])
    item = _item(world, WIDTH, "2804301")
    assert (item.status, item.mode) == ("approved", "simple")
    assert _state(world).roster == TRANSITION

    world.write_roster([A, B])
    assert _item(world, WIDTH, "2804301").status == "proposed"  # pendiente de segunda
    world.write_reviews(B, [_approve(world, B, WIDTH, "2804301", "2026-12-03T11:00:00+01:00")])
    item = _item(world, WIDTH, "2804301")
    assert (item.status, item.mode) == ("approved", "doble")

    note = "Se ve un cultivo."
    world.write_reviews(
        A,
        [
            review_entry(WIDTH, "2804301", "rechazado", A, note=note),
            review_entry(OCCUPATION, "2804301", "rechazado", A, note=note),
            review_entry(OCCUPATION, "2804302-1", "aprobado", A, "2026-12-03T10:00:00+01:00",
                         _item(world, OCCUPATION, "2804302-1").fingerprint),
        ],
    )  # fmt: skip
    world.write_reviews(
        B,
        [
            review_entry(WIDTH, "2804301", "rechazado", B, note=note),
            review_entry(OCCUPATION, "2804301", "aprobado", B, "2026-12-03T11:00:00+01:00",
                         _item(world, OCCUPATION, "2804301").fingerprint),
        ],
    )  # fmt: skip
    assert (_item(world, WIDTH, "2804301").status, _item(world, WIDTH, "2804301").mode) == (
        "rejected",
        "doble",
    )
    assert _item(world, OCCUPATION, "2804301").status == "en_disputa"
    assert _item(world, OCCUPATION, "2804302-1").status == "proposed"
    assert _state(world).is_current()  # en_disputa no caduca ni hace fallar

    # Desempate: tercera revisión posterior, de alguien de la lista, con nota.
    world.write_reviews(
        C,
        [
            review_entry(OCCUPATION, "2804301", "rechazado", C, "2026-12-04T09:00:00+01:00",
                         note="Desempate: no se ve cultivo."),
        ],
    )  # fmt: skip
    item = _item(world, OCCUPATION, "2804301")
    assert (item.status, item.mode) == ("rejected", "desempate")
    # Un desempate de alguien ajeno a la lista no vale.
    world.write_reviews(
        "otra-persona",
        [review_entry(OCCUPATION, "2804301", "rechazado", "otra-persona",
                      "2026-12-04T09:00:00+01:00", note="No.")],
    )  # fmt: skip
    (world.curated / INE / "revisiones" / f"{C}.json").unlink()
    assert "desempate" in _fail(world)


# --- CA5 -----------------------------------------------------------------------------------
def _scenarios() -> dict[str, tuple[ReviewerRoster, list[tuple[str, ReviewStatus, str, str]]]]:
    """nombre → (régimen, [(quién, decisión, instante, huella: «actual» o «antigua»)])."""
    return {
        "aprobado simple": (TRANSITION, [(A, "approved", T1, "actual")]),
        "aprobado doble": (
            DOUBLE,
            [(A, "approved", T1, "actual"), (B, "approved", T2, "actual")],
        ),
        "en disputa": (
            DOUBLE,
            [(A, "approved", T1, "actual"), (B, "rejected", T2, "actual")],
        ),
        "desempate": (
            DOUBLE,
            [
                (A, "approved", T1, "actual"),
                (B, "rejected", T2, "actual"),
                (C, "approved", T3, "actual"),
            ],
        ),
        "caducado": (TRANSITION, [(A, "approved", T1, "antigua")]),
        "caducado doble": (
            DOUBLE,
            [(A, "approved", T1, "actual"), (B, "approved", T2, "antigua")],
        ),
        "rechazo con huella antigua": (
            DOUBLE,
            [(A, "rejected", T1, "antigua"), (B, "rejected", T2, "actual")],
        ),
        "una sola con régimen doble": (DOUBLE, [(A, "approved", T1, "actual")]),
    }  # fmt: skip


def test_ca5_una_sola_tabla_de_resolucion() -> None:
    """La tabla de resolución es una sola: candidatos y franjas dan el mismo estado y
    modalidad para los mismos escenarios (aprobado simple, doble, disputa, desempate,
    caducado, rechazo con huella antigua)."""
    assert CANDIDATE_TIEBREAKERS is REVIEW_TIEBREAKERS
    current, old = "a" * 64, "b" * 64
    for name, (roster, entries) in _scenarios().items():
        candidates: list[CandidateReview] = []
        strips: list[StripReview] = []
        for who, status, at, which in entries:
            sha = current if which == "actual" else old
            instant = datetime.fromisoformat(at).replace(tzinfo=UTC)
            note = "Motivo." if status == "rejected" or who == C else None
            candidates.append(
                CandidateReview(
                    "0123456789abcdef",
                    status,
                    who,
                    instant,
                    note,
                    sha,
                    origin="por_revisora",
                )
            )
            strips.append(
                StripReview(
                    WIDTH, "2804301", cast(StripReviewStatus, status), who, instant, sha, note
                )
            )
        by_candidate = resolve_reviews(candidates, current, roster)
        by_strip = resolve_reviews(strips, current, roster)
        assert (by_candidate[0], by_candidate[2]) == (by_strip[0], by_strip[2]), name
    assert CandidateReviewSet().roster == TRANSITION


# --- CA6 -----------------------------------------------------------------------------------
def test_ca6_fichero_de_estrechamiento_con_algo_ajeno(tmp_path: Path) -> None:
    """Dado el fichero interno de estrechamiento con una propiedad fuera de la lista
    blanca, o con un texto con forma de referencia catastral o de localizador, cuando se
    lee, entonces el municipio falla sin repetir el valor. Otro municipio u otro método
    también fallan."""
    world = make_world(tmp_path)
    good = width_text(DEFAULT_WIDTH)
    document = json.loads(good)
    document["features"][0]["properties"][SENTINEL] = "x"
    variants = {
        "propiedad ajena": json.dumps(document),
        "referencia catastral": good.replace("Vereda de la Sierra", "Vereda 28043A00100012"),
        "localizador": good.replace(
            "https://example.invalid/fuente", f"https://example.invalid/?parcela=9&{SENTINEL}=1"
        ),
        "otro municipio": width_text(DEFAULT_WIDTH, municipality="28001"),
        "otro método": width_text(DEFAULT_WIDTH, method="estrechamiento_via_pecuaria@1"),
    }
    for label, text in variants.items():
        world.write_width(text)
        error = _fail(world)
        assert "regenera con estrechamiento-via-pecuaria" in error, label
        for leaked in (SENTINEL, "28043A00100012", "parcela="):
            assert leaked not in error, label


# --- CA7 -----------------------------------------------------------------------------------
def test_ca7_fichero_que_no_corresponde_a_la_capa(tmp_path: Path) -> None:
    """Dado un fichero de señal que no corresponde a la capa de vías pecuarias, cuando se
    lista, entonces el municipio falla con «regenera con <comando>», sin ids ni nombres."""
    world = make_world(tmp_path)
    without_piece = {k: v for k, v in DEFAULT_WIDTH.items() if k != "2804303"}
    world.write_width(width_text(without_piece))
    error = _fail(world)
    assert "regenera con estrechamiento-via-pecuaria" in error
    assert "2804303" not in error

    code, name, kind, geometry = PIECES["2804301"]
    for label, patched in {
        "otro código": layer_text({**PIECES, "2804301": ("2899999", name, kind, geometry)}),
        "otro nombre": layer_text({**PIECES, "2804301": (code, "Vereda distinta", kind, geometry)}),
    }.items():
        world.write_width(width_text(DEFAULT_WIDTH))
        world.write_layer(patched)
        error = _fail(world)
        assert "regenera con" in error, label
        assert "2899999" not in error and "Vereda" not in error, label

    # La ocupación (solo indicios) con una pieza que no es `via` de la capa también falla.
    world.write_layer(layer_text())
    world.write_occupation(occupation_text({"2804304": (0.9, "alta")}))
    error = _fail(world)
    assert "regenera con ocupacion-franja" in error and "2804304" not in error


# --- CA8 -----------------------------------------------------------------------------------
def test_ca8_comando(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`revision-franja` imprime, por municipio y en orden (señal, pieza), estado, huella
    actual, confianza en palabras, fracción con 3 decimales y modalidad; debajo, una línea
    por revisión decisiva; después las huérfanas y un resumen."""
    world = make_world(tmp_path)
    world.write_reviews(
        A,
        [
            _approve(world, A, WIDTH, "2804301", "2026-12-03T10:00:00+01:00"),
            review_entry(WIDTH, "2804302-1", "rechazado", A, note="Texto de la nota privada."),
        ],
    )
    code, out, err = _run(world, capsys, "--municipio", INE)
    assert code == 1  # una huérfana
    lines = out.splitlines()
    fingerprints = {
        (i.indicio.signal, i.indicio.piece_id): i.fingerprint for i in _state(world).indicios
    }
    assert lines[0] == f"{INE}: régimen=transición"
    assert "  sin fichero de parcela_en_franja" in out  # desde #446 también tiene lector
    order = [line.split()[:2] for line in lines if line.startswith("  ") and "huella=" in line]
    assert order == [
        [WIDTH, "2804301"],
        [WIDTH, "2804303"],
        [OCCUPATION, "2804301"],
        [OCCUPATION, "2804302-1"],
    ]
    assert (
        f"  {WIDTH} 2804301 aprobado huella={fingerprints[(WIDTH, '2804301')]} "
        "confianza=media fraccion=0.200 revision=simple"
    ) in lines
    assert (
        f"  {OCCUPATION} 2804302-1 propuesto huella={fingerprints[(OCCUPATION, '2804302-1')]} "
        "confianza=alta fraccion=0.900 revision=-"
    ) in lines
    assert f"    {A} aprobado 2026-12-03T10:00:00+01:00" in lines
    assert f"  huérfana {WIDTH} 2804302-1 {A}" in lines
    assert (
        f"resumen {INE}: indicios=4 propuestos=3 aprobados=1 rechazados=0 en_disputa=0 "
        "caducados=0 huerfanas=1"
    ) == lines[-1]
    assert err == ""

    # Sin fichero de una señal: no es fallo.
    (world.occupation / f"{INE}.geojson").unlink()
    code, out, _ = _run(world, capsys, "--municipio", INE)
    assert f"  sin fichero de {OCCUPATION}" in out
    assert code == 1  # sigue la huérfana, no la señal ausente
    world.write_reviews(A, [_approve(world, A, WIDTH, "2804301", "2026-12-03T10:00:00+01:00")])
    assert _run(world, capsys, "--municipio", INE)[0] == 0


def test_ca8_lote_codigo_no_valido_y_sin_argumentos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un municipio que falla no frena el lote y sale con 1; un código no válido falla solo
    ese municipio sin repetirlo; sin `--municipio` ni `--ambito` sale con 1."""
    world = make_world(tmp_path)
    code, out, err = _run(world, capsys, "--municipio", SENTINEL, "--municipio", INE)
    assert code == 1
    assert f"{INE}: régimen=transición" in out
    assert "FALLO (no válido): " in err
    assert SENTINEL not in out + err

    code, out, err = _run(world, capsys)
    assert code == 1 and "--municipio" in err

    # Un municipio del ámbito sin capa falla; el resto sigue.
    code, out, err = _run(world, capsys, "--ambito")
    assert code == 1
    assert f"{INE}: régimen=transición" in out
    assert "regenera con vias-pecuarias-municipios" in err


# --- CA9 -----------------------------------------------------------------------------------
def test_ca9_no_escribe_ni_filtra_rutas_ni_notas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """El comando no escribe nada, no usa red ni LLM, y su salida no contiene ninguna ruta,
    referencia catastral ni texto de la nota."""
    world = make_world(tmp_path)
    note = "Nota privada de la revisora."
    world.write_reviews(A, [review_entry(WIDTH, "2804301", "rechazado", A, note=note)])

    def snapshot() -> dict[str, bytes]:
        return {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    before = snapshot()
    code, out, err = _run(world, capsys, "--municipio", INE)
    assert code == 0
    assert snapshot() == before
    text = out + err
    assert note not in text and str(tmp_path) not in text
    assert "28043A00100012" not in text

    # Ni siquiera en un fallo se imprime la ruta.
    world.write_reviews(A, [review_entry(WIDTH, "2804301", "rechazado", A)])
    code, out, err = _run(world, capsys, "--municipio", INE)
    assert code == 1 and str(tmp_path) not in out + err
    assert snapshot() != before  # solo porque el test reescribió su propia entrada


# --- CA10 ----------------------------------------------------------------------------------
def test_ca10_caso_no_trivial(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Una fixture con la misma vía en dos piezas, una pieza multipolígono, las dos señales
    sobre la misma pieza con revisiones distintas y una revisora con revisiones de dos
    señales en el mismo fichero."""
    world = make_world(tmp_path)
    world.write_width(
        width_text(
            {**DEFAULT_WIDTH, "2804302-2": ("indicio", 0.05, 0.7)},
        )
    )
    multipolygon = _item(world, WIDTH, "2804303")
    assert len(multipolygon.indicio.geometry.rings) == 2  # se conservan las dos partes
    first, second = (_item(world, WIDTH, p) for p in ("2804302-2", "2804303"))
    assert first.indicio.trail_code == "2804302" and second.indicio.trail_code == "2804303"
    # Dos piezas de la misma vía no se confunden: una huella por pieza.
    assert _item(world, OCCUPATION, "2804302-1").fingerprint != first.fingerprint

    world.write_reviews(
        A,
        [
            _approve(world, A, WIDTH, "2804301", "2026-12-03T10:00:00+01:00"),
            review_entry(OCCUPATION, "2804301", "rechazado", A, note="Cultivo ajeno al camino."),
            _approve(world, A, WIDTH, "2804302-2", "2026-12-03T10:05:00+01:00"),
        ],
    )
    assert _item(world, WIDTH, "2804301").status == "approved"
    assert _item(world, OCCUPATION, "2804301").status == "rejected"
    assert _item(world, WIDTH, "2804302-2").status == "approved"
    assert _item(world, WIDTH, "2804303").status == "proposed"
    code, out, _ = _run(world, capsys, "--municipio", INE)
    assert code == 0
    assert out.count(f"    {A} ") == 3


def test_ca10_pieza_invalida_en_el_dominio() -> None:
    with pytest.raises(InvalidStripReviewError, match="pieza"):
        StripReview(WIDTH, "no-valida", "rejected", A, datetime.now(UTC), None, "Nota.")


_Builder = Callable[[World], None]
