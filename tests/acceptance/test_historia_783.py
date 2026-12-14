# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #783: paquetes de los trozos retirados por #416 con señal de franja
(`paquete-franjas --retirados`, ADR 0138). Todo sintético y sin red: mundo de #771 y
`tests/strip_publication_support.py` (fichero de trozos y discrepancias publicadas)."""

import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.evidence_packages.strip_json_sink import JsonStripPackageSink
from parcel_intel.cli import main as cli
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_REASONS
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.strip_package import (
    STRIP_INDEX_FILE_NAME,
    WITHDRAWN_STRIP_PACKAGE_SCHEMA,
    StripIndex,
    StripIndexEntry,
    WithdrawnStripPackage,
    WithdrawnStripSignal,
    strip_package_problems,
)
from parcel_intel.domain.withdrawn_pieces import WithdrawnPieceRecord
from parcel_intel.domain.withdrawn_strip_review import (
    WITHDRAWN_STRIP_ID_RE,
    WITHDRAWN_STRIP_REASON_TEXTS,
    TrailPieceRef,
    WithdrawnStrip,
    associate_withdrawn_strips,
    withdrawn_strip_fingerprint,
)
from tests.strip_publication_support import (
    published_of,
    withdrawn_of,
    write_published_discrepancies,
    write_withdrawn,
)
from tests.strip_review_support import (
    INE,
    PARCEL,
    VIA_IDS,
    World,
    indicio_of,
    make_world,
    parcel_strip_report,
    width_text,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
A = "revisora-a"
NO_WIDTH: dict[str, tuple[str, float | None, float | None]] = {
    piece: ("sin_indicio", 0.9, None) for piece in VIA_IDS
}
# Piezas de `PIECES`: 2804302-1 (x 465000-465200, y 4441000-4441020) y 2804302-2 (x 465300-465500,
# misma y), las dos de la vía 2804302; 2804303 es un multipolígono (y 4442000-4442020).
IN_X1 = ((465050.0, 4441010.0), (465150.0, 4441010.0))
IN_X2 = ((465350.0, 4441010.0), (465450.0, 4441010.0))
OUTSIDE = ((465600.0, 4441010.0), (465700.0, 4441010.0))
IN_BAJA = ((465050.0, 4442010.0), (465150.0, 4442010.0))


def _trozo(
    line: tuple[tuple[float, float], ...],
    via: str | None = "vp-2804302",
    reason: str = "zona_edificada",
) -> WithdrawnPieceRecord:
    (x0, y), (x1, _) = line
    return WithdrawnPieceRecord(
        via=via,
        reason=reason,  # type: ignore[arg-type]
        length_m=x1 - x0,
        km=((0.0, x1 - x0),) if via is not None else (),
        line=line,
    )


def _world(tmp_path: Path, width: dict[str, Any] | None = None) -> World:
    """La pieza `2804302-2` tiene parcela en la franja media (0,30); `2804302-1`, ninguna señal
    (solo SIGPAC, que no cuenta); `2804303`, estrechamiento de confianza baja."""
    world = make_world(tmp_path)
    world.write_width(
        width_text(width if width is not None else {**NO_WIDTH, "2804303": ("indicio", 0.1, 0.1)})
    )
    world.write_parcel_strip(parcel_strip_report({"2804302-2": 0.3}))
    return world


def _run(
    world: World,
    capsys: pytest.CaptureFixture[str],
    *extra: str,
    retirados: bool = True,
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
        "--municipio", INE,
    ]  # fmt: skip
    if retirados:
        argv += ["--retirados", str(withdrawn_of(world)), "--publicado", str(published_of(world))]
    else:
        argv += ["--sin-retirados"]  # #784 CA6: sin la opción, los valores por defecto leen datos
    args = cli._build_parser().parse_args([*argv, *extra])
    status: int = args.func(args)
    captured = capsys.readouterr()
    return status, captured.out, captured.err, out


def _tree(out: Path) -> dict[str, bytes]:
    return {str(p.relative_to(out)): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}


def _index(out: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((out / INE / "indice.json").read_text(encoding="utf-8"))
    return loaded


def _approve_withdrawn(
    world: World, reviewer: str, piece: str, ordinal: int, fingerprint: str
) -> None:
    directory = world.curated / INE / "retirados"
    directory.mkdir(parents=True, exist_ok=True)
    entry = {
        "pieza": piece,
        "trozo": ordinal,
        "review": "aprobado",
        "reviewed_by": reviewer,
        "reviewed_at": "2026-12-03T10:00:00+01:00",
        "huella_sha256": fingerprint,
    }
    (directory / f"{reviewer}.json").write_text(
        json.dumps({"municipio": INE, "retirados": [entry]}), encoding="utf-8"
    )


def test_ca1_un_trozo_retirado_con_senal_media_entra_con_su_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un trozo retirado por #416 cuya pieza tiene `parcela_en_franja` o `estrechamiento_via_pecuaria` con resultado `indicio` y confianza `media` o `alta`, cuando se ejecuta `paquete-franjas --retirados DIR --publicado DIR`, entonces se escribe `retirado/<pieza>/<k>.json` (`paquete_trozo_retirado@1`) y una entrada en el índice con `origen: "retirado"` y el motivo fijo de su `WithdrawalReason` (`WITHDRAWN_STRIP_REASON_TEXTS`). Nada va a `site/`."""
    world = _world(tmp_path)
    write_withdrawn(world, (_trozo(IN_X2, reason="suelo_urbano"),))
    status, out_text, err, out = _run(world, capsys)
    assert status == 0, err
    path = out / INE / "retirado" / "2804302-2" / "1.json"
    package = json.loads(path.read_text(encoding="utf-8"))
    assert package["esquema"] == WITHDRAWN_STRIP_PACKAGE_SCHEMA == "paquete_trozo_retirado@1"
    assert package["franja_id"] == "retirado/2804302-2/1"
    assert (package["pieza"], package["trozo"], package["motivo"]) == (
        "2804302-2",
        1,
        "suelo_urbano",
    )
    assert package["senales"][0]["senal"] == PARCEL
    assert package["geometria_trozo"]["type"] == "LineString"
    lon, lat = package["geometria_trozo"]["coordinates"][0]
    assert -5 < lon < -3 and 39 < lat < 41  # EPSG:4326, no UTM
    assert package["procedencia"]["retirada"]["metodo"]
    entries = {e["franja_id"]: e for e in _index(out)["franjas"]}
    entry = entries["retirado/2804302-2/1"]
    assert entry["origen"] == "retirado"
    assert entry["motivo"] == WITHDRAWN_STRIP_REASON_TEXTS["suelo_urbano"]
    assert entry["fichero"] == "retirado/2804302-2/1.json"
    assert "origen" not in entries[f"{PARCEL}/2804302-2"]  # las franjas, sin claves nuevas
    assert set(WITHDRAWN_STRIP_REASON_TEXTS) == set(WITHDRAWAL_REASONS)
    assert "1 en cola" in out_text
    assert not (world.root / "site").exists()
    assert not any("site" in part for part in out.parts)


def test_ca2_lo_que_no_entra_se_cuenta_en_su_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Un trozo sin vía (`via` nula), sin pieza que lo contenga, cuya pieza no tiene señal o solo la tiene con confianza baja, o solo por `ocupacion_franja_sigpac`, no entra y se cuenta en su motivo. Un trozo con revisión resuelta (`approved` o `rejected` vigente en `curated/franjas/<ine>/retirados/`) tampoco entra."""
    world = _world(tmp_path)
    resolved = _trozo(IN_X2)
    write_withdrawn(
        world,
        tuple(
            sorted(
                (
                    _trozo(IN_X1, via=None),  # sin eje
                    _trozo(IN_X1, via="vp-9999999"),  # sin pieza: la vía no existe
                    _trozo(IN_BAJA, via="vp-2804303"),  # solo confianza baja
                    _trozo(IN_X1),  # solo SIGPAC
                    resolved,
                ),
                key=lambda r: (r.via is not None, r.via or "", r.km, r.line),
            )
        ),
    )
    status, out_text, _, out = _run(world, capsys)
    assert status == 0
    assert "retirado/2804302-2/1" in {e["franja_id"] for e in _index(out)["franjas"]}
    fingerprint = {e["franja_id"]: e["franja_sha256"] for e in _index(out)["franjas"]}[
        "retirado/2804302-2/1"
    ]
    assert (
        f"{INE}: trozos retirados: 1 en cola, 2 sin señal, 1 sin pieza, 1 sin eje, 0 resueltos"
        in out_text
    )
    _approve_withdrawn(world, A, "2804302-2", 1, fingerprint)
    status, out_text, _, out = _run(world, capsys)
    assert status == 0
    assert (
        f"{INE}: trozos retirados: 0 en cola, 2 sin señal, 1 sin pieza, 1 sin eje, 1 resueltos"
        in out_text
    )
    assert not (out / INE / "retirado").exists()
    assert [e["franja_id"] for e in _index(out)["franjas"]] == [f"{PARCEL}/2804302-2"]


def test_ca3_vias_de_dos_piezas_se_asocia_la_que_contiene_el_punto_medio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. **Caso no trivial obligatorio (CA5 de #770):** una vía con dos piezas (`X-1` sin señal y `X-2` con señal media) y un trozo retirado cuyo punto medio cae en `X-1`, otro en `X-2` y un tercero que cae en ninguna: solo entra el de `X-2`, con id `retirado/X-2/1`; el de `X-1` cuenta «sin señal» y el tercero «sin pieza». Un id con «,n» (`2804301,2-3`) se escribe y se lee."""
    world = _world(tmp_path)
    write_withdrawn(world, (_trozo(IN_X1), _trozo(IN_X2), _trozo(OUTSIDE)))
    status, out_text, _, out = _run(world, capsys)
    assert status == 0
    ids = [e["franja_id"] for e in _index(out)["franjas"]]
    assert ids == [f"{PARCEL}/2804302-2", "retirado/2804302-2/1"]
    assert (
        f"{INE}: trozos retirados: 1 en cola, 1 sin señal, 1 sin pieza, 0 sin eje, 0 resueltos"
        in out_text
    )
    # El trozo del medio es el segundo del fichero pero el primero de su pieza.
    package = json.loads((out / INE / "retirado/2804302-2/1.json").read_text(encoding="utf-8"))
    assert package["longitud_m"] == 100.0


def test_ca3_un_id_con_coma_se_escribe_y_se_lee(tmp_path: Path) -> None:
    """CA3 (cont.). Un id con «,n» (`2804301,2-3`) se escribe y se lee: el sink lo escribe en `retirado/2804301,2-3/1.json`, la barrera lo acepta y el índice casa con el paquete."""
    piece = "2804301,2-3"
    provenance = Provenance(
        source="Fuente sintética",
        url="https://example.invalid/fuente",
        retrieved_at=datetime(2026, 12, 1, tzinfo=UTC),
        license="licencia sintética",
        redistribution=Redistribution.PUBLIC,
    )
    package = WithdrawnStripPackage(
        municipality_code=INE,
        franja_id=f"retirado/{piece}/1",
        piece_id=piece,
        ordinal=1,
        name="Vereda sintética",
        trail_type="Vereda",
        reason="zona_edificada",
        reason_text=WITHDRAWN_STRIP_REASON_TEXTS["zona_edificada"],
        length_m=100.0,
        km=((0.0, 100.0),),
        signals=(
            WithdrawnStripSignal(
                PARCEL, "m@1", "media", 0.3, 0.3, "Texto aprobado.", (provenance,)
            ),
        ),
        status="proposed",
        fingerprint="ab" * 32,
        piece_geometry=_polygon(),
        line=IN_X2,
        layer_provenance=provenance,
        withdrawal_method="retirada@1",
        withdrawal_fingerprint="cd" * 32,
    )
    assert WITHDRAWN_STRIP_ID_RE.fullmatch(package.franja_id)
    index = StripIndex(
        INE,
        (
            StripIndexEntry(
                package.franja_id, PARCEL, piece, package.name, "media", 0.3, "ab" * 32,
                origin="retirado", reason_text=package.reason_text,
            ),
        ),
    )  # fmt: skip
    out = tmp_path / "out"
    JsonStripPackageSink(out).write(INE, [package], index)
    path = out / INE / "retirado" / piece / "1.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["pieza"] == piece and document["franja_id"] == package.franja_id
    assert strip_package_problems(document, "paquete") == ()
    written_index = json.loads((out / INE / STRIP_INDEX_FILE_NAME).read_text(encoding="utf-8"))
    assert written_index["franjas"][0]["fichero"] == f"retirado/{piece}/1.json"


def test_ca4_coherencia_con_lo_publicado_todo_o_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Coherencia (ADR 0136 §2, misma comprobación extraída a una pieza común): si el fichero de trozos es de otro método, no casa con la huella de `site/datos/discrepancias/<ine>.geojson` o existe uno sin el otro, el municipio falla sin escribir nada con el motivo fijo de `publicar-franja`. Si no existe ninguno de los dos, el municipio se arma solo con franjas y lo dice (`sin discrepancias publicadas`). `publicar-franja` sigue igual (sus tests pasan sin tocar una aserción)."""
    from parcel_intel.application import withdrawn_pieces_check as check

    world = _world(tmp_path)
    write_withdrawn(world, (_trozo(IN_X2),))
    _, _, _, out = _run(world, capsys, retirados=False)  # el directorio de hoy
    before = _tree(out)
    # Otro método
    write_withdrawn(world, (_trozo(IN_X2),), method="otro@1")
    status, _, err, _ = _run(world, capsys)
    assert status == 1 and check.REASON_WITHDRAWN_OTHER_METHOD in err
    # Otra publicación
    write_withdrawn(world, (_trozo(IN_X2),), fingerprint="ef" * 32)
    status, _, err, _ = _run(world, capsys)
    assert status == 1 and check.REASON_WITHDRAWN_STALE in err
    # Fichero de trozos sin discrepancias publicadas, y al revés
    write_withdrawn(world, (_trozo(IN_X2),))
    shutil.rmtree(published_of(world))
    status, _, err, _ = _run(world, capsys)
    assert status == 1 and check.REASON_DISCREPANCIES_MISSING in err
    shutil.rmtree(withdrawn_of(world))
    write_published_discrepancies(world)
    status, _, err, _ = _run(world, capsys)
    assert status == 1 and check.REASON_WITHDRAWN_MISSING in err
    assert _tree(out) == before  # ningún fallo escribió nada
    # Ninguno de los dos: solo franjas, y lo dice
    shutil.rmtree(published_of(world))
    status, out_text, _, out = _run(world, capsys)
    assert status == 0
    assert f"{INE}: trozos retirados: sin discrepancias publicadas" in out_text
    assert _tree(out) == before


def test_ca5_la_barrera_admite_el_paquete_de_trozo_y_sigue_rechazando(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. `strip_package_problems` admite `paquete_trozo_retirado@1` con su lista blanca y las claves nuevas del índice (`origen`, `motivo`); sigue rechazando titularidad, referencias, localizadores, DNI y `@` en toda cadena. Ningún paquete ni índice lleva `record_id`, ids `ti-`, nombres de personas ni anchuras en metros."""
    world = _world(tmp_path)
    write_withdrawn(world, (_trozo(IN_X2),))
    _, _, _, out = _run(world, capsys)
    package = json.loads((out / INE / "retirado/2804302-2/1.json").read_text(encoding="utf-8"))
    index = _index(out)
    assert strip_package_problems(package, "paquete") == ()
    assert strip_package_problems(index, "indice") == ()
    for key, value in (
        ("nombre", "Vereda 1234567VK1234N0001AB"),
        ("nombre", "Vereda del propietario"),
        ("nombre", "Vereda de a@b.es"),
        ("nombre", "Vereda 12345678Z"),
        ("record_id", "ti-0001"),
        ("anchura_m", 10.0),
    ):
        broken = {**package, key: value}
        problems = strip_package_problems(broken, "paquete")
        assert problems, key
        assert all(str(value) not in problem for problem in problems)
    wrong_origin = {**index, "franjas": [{**index["franjas"][-1], "origen": "otro"}]}
    assert strip_package_problems(wrong_origin, "indice")
    text = "".join(path.read_text(encoding="utf-8") for path in (out / INE).rglob("*.json"))
    assert "record_id" not in text and not re.search(r"ti-\d", text)
    assert "anchura" not in text


def test_ca6_sin_las_dos_opciones_la_salida_es_la_de_hoy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Sin `--retirados` ni `--publicado`, la salida (paquetes, índice y texto de la CLI) es idéntica byte a byte a la de hoy; con una sola de las dos opciones sale con 2 sin leer nada. (Desde #784 CA6 «sin ellos» es `--sin-retirados`, porque las dos opciones tienen valor por defecto; `--sin-retirados` con cualquiera de ellas sale con 2.)"""
    world = _world(tmp_path)
    status, plain_text, _, out = _run(world, capsys, retirados=False)
    assert status == 0
    assert plain_text == f"{INE}: 1 paquetes (alta 0, media 1)\n"  # nada de trozos
    before = _tree(out)
    # Con ficheros de trozos presentes y rotos, sin las opciones ni se leen.
    withdrawn_of(world).mkdir(parents=True)
    (withdrawn_of(world) / f"{INE}.json").write_text("no es json", encoding="utf-8")
    status, again_text, _, out = _run(world, capsys, retirados=False)
    assert (status, again_text) == (0, plain_text) and _tree(out) == before
    index_entry = _index(out)["franjas"][0]
    assert set(index_entry) == {
        "franja_id", "senal", "pieza", "nombre", "confianza", "fraccion_afectada",
        "franja_sha256", "fichero", "centro",
    }  # fmt: skip
    # Una sola de las dos: 2 y sin leer nada
    for option in ("--retirados", "--publicado"):
        fresh = tmp_path / "otra"
        args = cli._build_parser().parse_args(
            [
                "paquete-franjas",
                "--municipio",
                INE,
                "--salida",
                str(fresh / "p"),
                "--sin-retirados",
                option,
                str(fresh / "no-existe"),
            ]
        )
        assert args.func(args) == 2
        assert not fresh.exists()
        capsys.readouterr()


def test_ca7_la_huella_cubre_lo_que_decide_y_no_las_fechas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. La huella `withdrawn_strip_fingerprint` cambia si cambia la línea, los km, el motivo o la huella de alguna señal que lo califica, y no cambia con la fecha de descarga."""
    from dataclasses import replace

    world = _world(tmp_path)
    indicio = indicio_of(world, PARCEL, "2804302-2")
    record = _trozo(IN_X2)
    piece = TrailPieceRef(
        "2804302-2", "2804302", indicio.name, indicio.trail_type, indicio.geometry
    )
    strip = WithdrawnStrip(INE, piece, 1, record, (indicio,))
    base = withdrawn_strip_fingerprint(strip)
    assert re.fullmatch(r"[0-9a-f]{64}", base)
    for changed in (
        replace(record, line=((465350.0, 4441010.0), (465451.0, 4441010.0))),
        replace(record, km=((0.0, 99.0),)),
        replace(record, reason="suelo_urbano"),
    ):
        assert withdrawn_strip_fingerprint(replace(strip, record=changed)) != base
    other_signal = replace(indicio, fraction=0.9, confidence="alta")
    assert withdrawn_strip_fingerprint(replace(strip, signals=(other_signal,))) != base
    assert withdrawn_strip_fingerprint(replace(strip, ordinal=2)) != base
    # Volver a descargar (otra fecha) no cambia nada: la fecha no entra en la huella.
    world.write_parcel_strip(parcel_strip_report({"2804302-2": 0.3}))
    again = indicio_of(world, PARCEL, "2804302-2")
    assert withdrawn_strip_fingerprint(replace(strip, signals=(again,))) == base
    # La asociación del caso de CA3 da el mismo trozo con la misma huella.
    stored = _stored(world, (_trozo(IN_X2),), capsys)
    association = associate_withdrawn_strips(INE, stored, [piece], [indicio])
    assert withdrawn_strip_fingerprint(association.strips[0]) == base


@pytest.mark.integration
def test_ca8_piloto_recuento_por_municipio(capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. [integración] En los siete municipios del piloto, `paquete-franjas --ambito --retirados ... --publicado ...` imprime por municipio la línea de trozos (`en cola`, `sin señal`, `sin pieza`, `sin eje`, `resueltos`). El recuento se anota en la PR y en la lección; en particular, el caso del piloto que motivó #768 entra en la cola."""
    derived = ROOT / "data" / "derived"
    retirados = derived / "retirada" / "interno"
    if not retirados.is_dir() or not (ROOT / "site" / "datos" / "discrepancias").is_dir():
        pytest.skip("sin los ficheros internos del piloto (data/derived/retirada/interno)")
    args = cli._build_parser().parse_args(
        ["paquete-franjas", "--ambito", "--retirados", str(retirados), "--publicado", str(ROOT / "site" / "datos"),
         "--salida", str(ROOT / "data" / "derived" / "backoffice" / "paquetes_franjas_prueba_783")]
    )  # fmt: skip
    status = args.func(args)
    out = capsys.readouterr().out
    shutil.rmtree(
        ROOT / "data" / "derived" / "backoffice" / "paquetes_franjas_prueba_783", ignore_errors=True
    )
    assert status == 0
    lines = [line for line in out.splitlines() if "trozos retirados" in line]
    assert len(lines) + out.count("sin vías pecuarias que revisar") == 7
    pattern = r"\d+ en cola, \d+ sin señal, \d+ sin pieza, \d+ sin eje, \d+ resueltos"
    assert all(re.search(pattern, line) for line in lines)


def _polygon() -> Any:
    from parcel_intel.domain.geometry import Geometry

    ring = (
        (465300.0, 4441000.0),
        (465500.0, 4441000.0),
        (465500.0, 4441020.0),
        (465300.0, 4441020.0),
        (465300.0, 4441000.0),
    )
    return Geometry((ring,), 25830)


def _stored(
    world: World, pieces: tuple[WithdrawnPieceRecord, ...], capsys: pytest.CaptureFixture[str]
) -> Any:
    from parcel_intel.adapters.withdrawn_pieces_files import JsonWithdrawnPiecesReader

    write_withdrawn(world, pieces)
    stored = JsonWithdrawnPiecesReader(withdrawn_of(world)).read(INE)
    assert stored is not None
    return stored
