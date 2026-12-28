"""Historia #843: no generar tramos de indicio de longitud casi nula (ADR 0149, enmienda de los
ADR 0091 y 0148; `tramos_indicio@4`).

Geometrías sintéticas en EPSG:25830. La publicación reutiliza el escenario de #459 (como #793),
el traslado los ayudantes de #847 y la republicación el ensayo real de #831. Nada toca el `data/`
real ni la red. CA6 y CA10 miden los datos del piloto: son `integration` y `fuera_de_ci`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import copy
import json
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_reader import (
    JsonIndicioStretchReader,
    parse_stretch_file,
)
from parcel_intel.adapters.indicio_stretch_files.json_writer import report_to_document
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.cli import main
from parcel_intel.domain import indicio_stretches as st
from parcel_intel.domain.indicio_package import indicio_fingerprint, reviewable_indicios
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.republication import (
    LEGACY_PUBLISHED_FINGERPRINT_METHOD,
    PublishedChange,
    check_republication,
    published_fingerprint,
    published_paths,
)
from parcel_intel.domain.strip_axis import StripAxis
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _publish,
    pipeline,
    published,
)
from tests.acceptance.test_historia_847 import _Pass
from tests.fixtures import traslados as tr
from tests.fixtures.traslados import Spec
from tests.km_support import k0

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
PILOT = ("28013", "28019", "28043", "28052", "28157", "28170", "28180")
WORLD = (((-1e9, -1e9), (1e9, -1e9), (1e9, 1e9), (-1e9, 1e9)),)
X, Y = 460000.0, 4436000.0
AXIS = StripAxis("vp-2804399", ((X, Y), (X + 2000.0, Y)), 2000.0, 1, 0, (), 4000.0)
MIN = st.STRETCH_DISCARD_BELOW_M


def _square(x0: float, x1: float) -> tuple[tuple[tuple[float, float], ...]]:
    return (((X + x0, Y - 100.0), (X + x1, Y - 100.0), (X + x1, Y + 100.0), (X + x0, Y + 100.0)),)


def _compute(*spans: tuple[float, float], rings: tuple[Any, ...] = WORLD) -> st.IndicioStretches:
    return st.compute_stretches(
        "a" * 16,
        "SOLAPE",
        "ign_red_transporte",
        tuple(((X + a, Y + 1.0), (X + b, Y + 1.0)) for a, b in spans),
        AXIS,
        20.0,
        INE,
        (INE,),
        rings,
    )


def _report(*indicios: st.IndicioStretches) -> MunicipalIndicioStretchReport:
    return MunicipalIndicioStretchReport(INE, "discrepancia_trazados@5", indicios, (), ())


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    tramos = tmp_path / "tramos"
    tramos.mkdir(exist_ok=True)
    (tramos / f"{INE}.json").write_text(json.dumps(data), encoding="utf-8")
    return tramos


def _as_v3(data: dict[str, Any]) -> dict[str, Any]:
    """Fichero de tramos como lo escribía `tramos_indicio@3`: sin las claves de #843."""
    old = copy.deepcopy(data)
    old["metodo"] = "tramos_indicio@3"
    del old["umbrales"]["longitud_descarte_m"]
    del old["resumen"]["tramos_descartados"]
    for indicio in old["indicios"]:
        del indicio["tramos_descartados_km"]
    return old


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_el_tramo_corto_se_descarta_y_el_largo_no_cambia() -> None:
    """CA1. Dado un indicio con un tramo de longitud menor que el mínimo (10 m) y otro mayor, separados más de 25 m, cuando se corre `tramos-indicio`, entonces el corto no se escribe, el largo se conserva con el mismo id `ti-`, los mismos km y el mismo `muy_corto`, el indicio guarda los km del descartado en `tramos_descartados_km`, sus trozos llevan `tramo_no_significativo`, y el resumen del comando cuenta los tramos e indicios descartados."""
    assert MIN == 10.0
    alone = _compute((500.0, 530.0))
    both = _compute((100.0, 105.0), (500.0, 530.0))
    assert both.stretches == alone.stretches
    [kept] = both.stretches
    assert (kept.km_start, kept.km_end, kept.too_short) == (500.0, 530.0, True)
    assert both.no_axis_reason is None
    assert both.discarded_km == k0((100.0, 105.0))
    assert both.pieces[0].reason == "tramo_no_significativo"
    assert both.pieces[0].stretch_id is None and both.pieces[0].km_intervals == ()
    assert both.pieces[1].stretch_id == kept.stretch_id and both.pieces[1].reason is None
    # Fichero interno y resumen del comando.
    only_short = _compute((100.0, 105.0), (700.0, 706.0))
    report = _report(both, only_short)
    document = report_to_document(report)
    indicios: Any = document["indicios"]
    assert indicios[0]["tramos_descartados_km"] == [[0, 100.0, 105.0]]  # #904: [eje, inicio, fin]
    assert [t["id"] for t in indicios[0]["tramos"]] == [kept.stretch_id]
    summary: Any = document["resumen"]
    assert summary["tramos_descartados"] == 3
    assert summary["sin_eje"] == {"sin_tramos_significativos": 1}
    assert summary["trozos_sin_tramo"] == {"tramo_no_significativo": 3}
    line, _, _ = main._format_indicio_stretch_report(INE, report, Path("salida"))
    assert "no significativos (indicios=1, tramos=3, trozos=3)" in line


# --- CA2 -------------------------------------------------------------------------------------


def test_ca2_todos_cortos_es_sin_tramos_significativos_y_fuera_prevalece() -> None:
    """CA2. Dado un indicio cuyos tramos son todos menores que el mínimo, cuando se corre `tramos-indicio`, entonces queda con el motivo `sin_tramos_significativos` (distinto de `sin_tramos_sobre_eje` y de `sin_tramos_en_municipio`), sin fallar, y sus trozos llevan `tramo_no_significativo`. Si además algún grupo cae fuera del municipio, prevalece `sin_tramos_en_municipio` (y `tramo_fuera_del_municipio` en esos trozos), como hoy."""
    result = _compute((100.0, 105.0), (500.0, 507.0))
    assert result.stretches == ()
    assert result.no_axis_reason == "sin_tramos_significativos"
    assert {p.reason for p in result.pieces} == {"tramo_no_significativo"}
    assert result.discarded_km == k0((100.0, 105.0), (500.0, 507.0))
    assert st.stretches_unpublished(result)
    # Un grupo fuera del municipio y otro dentro pero corto: prevalece «fuera».
    mixed = _compute((100.0, 105.0), (500.0, 507.0), rings=_square(400.0, 600.0))
    assert mixed.no_axis_reason == "sin_tramos_en_municipio"
    assert [p.reason for p in mixed.pieces] == [
        "tramo_fuera_del_municipio",
        "tramo_no_significativo",
    ]
    # Un grupo fuera y corto cuenta como fuera (el orden 2 → 3 del diseño).
    assert mixed.discarded_km == k0((500.0, 507.0))


# --- CA3 -------------------------------------------------------------------------------------


def _without_significant(data: dict[str, Any]) -> str:
    """Pasa a `sin_tramos_significativos` el primer indicio con eje; devuelve su `record_id`."""
    indicio = next(i for i in data["indicios"] if i["tramos"])
    start = indicio["tramos"][0]["km_inicio"]
    indicio["tramos"] = []
    indicio["motivo"] = "sin_tramos_significativos"
    indicio["tramos_descartados_km"] = [[start, round(start + 4.0, 2)]]
    for piece in indicio["trozos"]:
        piece.update(tramo=None, otros_tramos=[], motivo="tramo_no_significativo", intervalos_km=[])
    record_id: str = indicio["indicio"]
    return record_id


def test_ca3_sin_tramos_significativos_no_se_publica_y_se_cuenta(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dado un indicio `sin_tramos_significativos`, cuando se corre `publicar-discrepancias`, entonces no se publica (ni tabla ni imágenes ni feature, no entra en `_decide_withdrawals` ni en los cruces y no cuenta como retirado por #416) y se cuenta en `tramos.sin_tramos_significativos` del `.procedencia.json` como recuento, sin ids (mismo patrón que `fuera_del_municipio`)."""
    data = _load(pipeline["tramos"] / f"{INE}.json")
    record_id = _without_significant(data)
    site = tmp_path / "site"
    code, out, err = _publish(pipeline, site, capsys, tramos=_write(tmp_path, data))
    assert code == 0, err
    layer = _load(site / "discrepancias" / f"{INE}.geojson")
    sidecar = _load(site / "discrepancias" / f"{INE}.geojson.procedencia.json")
    assert len(published["document"]["features"]) - len(layer["features"]) >= 1
    public_id = published["ids"][record_id]
    assert all(f["properties"]["indicio"] != public_id for f in layer["features"])
    assert sidecar["tramos"]["sin_tramos_significativos"] == 1
    assert sidecar["tramos"]["fuera_del_municipio"] == 0
    assert published["sidecar"]["tramos"]["sin_tramos_significativos"] == 0
    assert "sin_tramos_significativos" not in json.dumps(sidecar["tramos"]["indicios_sin_tramos"])
    assert "1 sin tramos significativos" in out and "0 fuera del municipio" in out
    # No cuenta como retirado por #416 ni entra en sus pasos.
    assert sidecar.get("retirada") == published["sidecar"].get("retirada")
    assert record_id not in json.dumps(sidecar) and record_id not in json.dumps(layer)
    assert public_id not in json.dumps(sidecar)


# --- CA4 -------------------------------------------------------------------------------------


def test_ca4_descarte_estricto_muy_corto_y_longitud_cero() -> None:
    """CA4. Dado un tramo exactamente del mínimo, entonces se conserva (el descarte es estricto: longitud < mínimo); un tramo entre el mínimo y 50 m sigue publicándose con `muy_corto`. Un grupo de longitud 0 tras redondear sigue como hoy (no es tramo ni descartado)."""
    [exact] = _compute((100.0, 110.0)).stretches
    assert exact.length_m == MIN and exact.too_short
    [middle] = _compute((100.0, 140.0)).stretches
    assert middle.too_short and middle.length_m == 40.0
    almost = _compute((100.0, 109.99))
    assert almost.stretches == () and almost.no_axis_reason == "sin_tramos_significativos"
    # Un trozo perpendicular al eje se proyecta en un punto: grupo de longitud 0.
    point = st.compute_stretches(
        "a" * 16, "SOLAPE", "ign_red_transporte",
        (((X + 300.0, Y + 1.0), (X + 300.0, Y + 6.0)),),
        AXIS, 20.0, INE, (INE,), WORLD,
    )  # fmt: skip
    assert point.stretches == () and point.discarded_km == ()
    assert point.no_axis_reason == "sin_tramos_sobre_eje"
    assert point.pieces[0].reason != "tramo_no_significativo"


# --- CA5 -------------------------------------------------------------------------------------


def test_ca5_un_fichero_3_es_de_otro_metodo(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA5. Dada la subida `tramos_indicio@3` → `@4`, cuando `publicar-discrepancias` lee un fichero `@3` (sin `longitud_descarte_m` ni `tramos_descartados_km`), entonces falla en ese municipio con `fichero de tramos de otro método` (no con `fichero de tramos no válido`) y se regenera con el comando. Cuidado con los tests que usan `@3` como valor «distinto» (lección de #542)."""
    assert st.STRETCH_METHOD == "tramos_indicio@4"
    assert st.STRETCH_ID_KEY == "tramos_indicio@1"
    assert st.stretch_thresholds()["longitud_descarte_m"] == MIN
    data = _load(pipeline["tramos"] / f"{INE}.json")
    assert data["metodo"] == "tramos_indicio@4"
    assert data["umbrales"]["longitud_descarte_m"] == MIN
    tramos = _write(tmp_path, _as_v3(data))
    read = JsonIndicioStretchReader(tramos).get_stretches(INE)
    assert read is not None and read.method == "tramos_indicio@3"
    code, _, err = _publish(pipeline, tmp_path / "site", capsys, tramos=tramos)
    assert code == 1
    assert f"ERROR {INE}: tramos de indicio: {st.STRETCH_FILE_METHOD}" in err.splitlines()
    assert st.STRETCH_FILE_INVALID not in err
    assert "tramos-indicio" in st.STRETCH_FILE_METHOD
    # Aunque dijera @4, sin el umbral nuevo tampoco es de este método.
    relabelled = _as_v3(data)
    relabelled["metodo"] = st.STRETCH_METHOD
    file = parse_stretch_file(json.dumps(relabelled), INE)
    assert dict(file.thresholds) != st.stretch_thresholds()


# --- CA6 -------------------------------------------------------------------------------------


def _derived() -> Path:
    return Path(os.environ.get("PASO_COMUN_843_DERIVADOS", ROOT / "data" / "derived"))


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca6_datos_del_piloto_sin_tramos_bajo_el_minimo() -> None:
    """CA6. [integración, datos locales] Dados los datos del piloto, cuando se regeneran los tramos con el método nuevo (con #846 ya en `main`), entonces ningún tramo `con_eje` mide menos del mínimo, y el informe del desarrollador da por municipio, antes/después: tramos descartados, indicios que quedan `sin_tramos_significativos`, el histograma de longitudes de 0 a 50 m y cuántos ids de tramo conservados cambian (debe ser 0 frente a la misma base `@4`), sin identificadores ni nombres de vías."""
    directory = _derived() / "tramos_indicio" / "interno"
    if not directory.is_dir():
        pytest.skip("sin datos locales del piloto")
    seen = 0
    for code in PILOT:
        path = directory / f"{code}.json"
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["metodo"] != st.STRETCH_METHOD:
            pytest.skip("tramos aún en el método anterior: regenera en local (pendiente-local)")
        seen += 1
        lengths = [t["longitud_m"] for i in data["indicios"] for t in i["tramos"]]
        assert all(length >= MIN for length in lengths)
        bins = Counter(int(length // 10) * 10 for length in lengths if length < 50)
        without = sum(1 for i in data["indicios"] if i["motivo"] == "sin_tramos_significativos")
        print(  # informe sin ids ni nombres
            f"{code}: descartados={data['resumen']['tramos_descartados']} "
            f"sin_tramos_significativos={without} histograma<50={dict(sorted(bins.items()))}"
        )
    if not seen:
        pytest.skip("sin ficheros de tramos del piloto")


# --- CA7 -------------------------------------------------------------------------------------


def test_ca7_republicar_con_tramos_3_no_publica_el_municipio(
    published: Any,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA7. Dada una entrada de publicación (ADR 0146) cuyo fichero de tramos es `@3`, cuando corre `republicar-decisiones`, entonces ese municipio no se republica y sale con su motivo fijo (test con una entrada sintética). Un tramo publicado que desaparece cambia `huella_publicado@1` y la guarda no lo deja pasar en silencio."""
    from parcel_intel.cli.republicacion import CommandPublicationRehearsal
    from tests.acceptance.test_historia_316 import FIXTURES
    from tests.acceptance.test_historia_316 import INE as CODE
    from tests.indicio_publication_support import indicio_publication_options

    derived = tmp_path / "derived"
    args = ["discrepancias", "--entrada", str(FIXTURES), "--salida", str(derived)]
    parsed = main._build_parser().parse_args([*args, "--municipio", CODE])
    assert parsed.func(parsed) == 0
    work = tmp_path / "work"
    indicio_publication_options(derived / "publicable", FIXTURES, work=work)
    mirror = tmp_path / "entradas" / CODE
    shutil.copytree(FIXTURES, mirror)
    shutil.copytree(derived / "publicable", mirror / "discrepancias" / "publicable")
    shutil.copytree(derived / "interno", mirror / "discrepancias" / "interno")
    shutil.copytree(work / "comparacion_indicios", mirror / "comparacion_indicios")
    for name in ("tramos_indicio", "zona_edificada", "planeamiento_trozos", "red_ign_trozos"):
        shutil.copytree(work / name, mirror / name / "interno")
    stretch_path = mirror / "tramos_indicio" / "interno" / f"{CODE}.json"
    data = json.loads(stretch_path.read_text(encoding="utf-8"))
    assert data["metodo"] == st.STRETCH_METHOD
    (tmp_path / "curated" / "historico").mkdir(parents=True)

    failures: list[str] = []
    build = main.build_publish_discrepancies_use_case

    def recording(*args: object, **kwargs: object) -> object:
        use_case = build(*args, **kwargs)  # type: ignore[arg-type]

        class _Recording:
            def execute(self, codes: list[str]) -> object:
                result = use_case.execute(codes)
                failures.extend(f.reason for f in result.failures)
                return result

        return _Recording()

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", recording)
    site = tmp_path / "site"
    site.mkdir()
    rehearsal = CommandPublicationRehearsal(
        tmp_path / "entradas", site, tmp_path / "sin_cache", tmp_path / "curated"
    )
    good = rehearsal.rehearse(CODE, {})
    assert good.failure is None and failures == []
    stretch_path.write_text(json.dumps(_as_v3(data)), encoding="utf-8")
    outcome = rehearsal.rehearse(CODE, {})
    assert outcome.failure == "publicacion_fallida"
    assert outcome.files == {}
    assert not list(site.iterdir())
    assert failures and all(st.STRETCH_FILE_METHOD in reason for reason in failures)

    # Un tramo publicado que desaparece: cambia la huella @1 y la guarda lo para.
    layer_path = f"discrepancias/{INE}.geojson"
    before = published["text"].encode("utf-8")
    document = copy.deepcopy(published["document"])
    with_axis = [f for f in document["features"] if f["properties"]["tramo"]["estado"] == "con_eje"]
    assert with_axis
    document["features"].remove(with_axis[0])
    after = json.dumps(document, ensure_ascii=False).encode("utf-8")
    legacy = LEGACY_PUBLISHED_FINGERPRINT_METHOD
    assert published_fingerprint(INE, {layer_path: after}, legacy) != published_fingerprint(
        INE, {layer_path: before}, legacy
    )
    verdict = check_republication(INE, [PublishedChange(layer_path, before, after)], False)
    assert not verdict.allowed and verdict.reason == "huella_distinta"
    assert set(good.files) >= set(published_paths(CODE))


# --- CA8 -------------------------------------------------------------------------------------


def _fingerprints(site: Path) -> dict[str, str]:
    file = PublishedIndicioFileReader(site).read(INE)
    assert file is not None
    return {item.tramo_id: indicio_fingerprint(item) for item in reviewable_indicios(file)}


def test_ca8_el_tramo_conservado_no_cambia_de_huella(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA8. Dado un tramo conservado de un indicio que pierde otro tramo por corto, cuando se publica, entonces su `huella_indicio@1` es idéntica a la de antes (misma geometría, km, `muy_corto`, convergencia e imágenes) y su revisión sigue vigente sin traslado."""
    # Dominio: el tramo que queda es el mismo, campo a campo.
    assert _compute((100.0, 104.0), (300.0, 800.0)).stretches == _compute((300.0, 800.0)).stretches
    # Publicación: un indicio con eje gana un tramo descartado (lejos de los suyos).
    data = _load(pipeline["tramos"] / f"{INE}.json")
    indicio = next(i for i in data["indicios"] if i["tramos"])
    last = indicio["tramos"][-1]["km_fin"]
    indicio["tramos_descartados_km"] = [[round(last + 100.0, 2), round(last + 105.0, 2)]]
    site = tmp_path / "site"
    code, _, err = _publish(pipeline, site, capsys, tramos=_write(tmp_path, data))
    assert code == 0, err
    before = _fingerprints(published["site"])
    after = _fingerprints(site)
    assert after == before
    layer = _load(site / "discrepancias" / f"{INE}.geojson")
    assert layer["features"] == published["document"]["features"]


# --- CA9 -------------------------------------------------------------------------------------


A1, A2, A3, A4, A5 = (f"a0000000000000{n:02d}" for n in range(1, 6))
B3, B4, B5 = (f"b0000000000000{n:02d}" for n in (3, 4, 5))
I1, I2, I3, I4, I5 = (f"c0000000000000{n:02d}" for n in range(1, 6))
J3, J4, J5 = (f"d0000000000000{n:02d}" for n in (3, 4, 5))


def test_ca9_revision_de_un_tramo_corto_queda_tramo_no_significativo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dada una revisión vigente de un tramo publicado de menos de 10 m que ya no tiene pareja, cuando se corre `trasladar-revisiones` (#847), entonces queda en `sin_traslado` con el motivo `tramo_no_significativo` (en lugar de `sin_pareja` o `solape_insuficiente`) y sale en el listado por stdout; el fichero de revisiones original no cambia ni un byte. Una revisión de un tramo de 10 m o más sigue la regla del ADR 0148 sin cambios."""
    old = [
        Spec(A1, I1, (0.0, 0.008)),  # 8 m sin pareja
        Spec(A2, I2, (0.0, 0.012)),  # 12 m sin pareja
        Spec(A3, I3, (0.0, 0.008)),  # 8 m con solape insuficiente
        Spec(A4, I4, (0.0, 0.008)),  # 8 m con pareja de 12 m: se traslada (ADR 0148)
        Spec(A5, I5, (0.0, 0.008)),  # 8 m de otro tipo: el motivo no cambia
    ]
    new = [
        Spec(B3, J3, (0.5, 1.0), previous=(I3,)),
        Spec(B4, J4, (0.0, 0.012), previous=(I4,)),
        Spec(B5, J5, (0.0, 0.008), kind="ausente_en_fuente", previous=(I5,)),
    ]
    reviews = [tr.review(i) for i in tr.items(old)]
    run = _Pass(tmp_path, old, new, reviews)
    assert run.reasons() == {
        A1: ("tramo_no_significativo", []),
        A2: ("sin_pareja", []),
        A3: ("tramo_no_significativo", []),
        A5: ("tipo_distinto", []),
    }
    assert [(t["origen"], t["destino"]) for t in run.file("indicios")["traslados"]] == [(A4, B4)]
    assert run.review_file.read_bytes() == run.review_bytes
    capsys.readouterr()
    main._print_transfer_result(run.result, list_pending=True)
    out = capsys.readouterr().out
    assert f"  sin traslado {A1}: tramo_no_significativo" in out.splitlines()
    assert "tramo_no_significativo 2" in out


# --- CA10 ------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca10_revisiones_que_quedan_tramo_no_significativo() -> None:
    """CA10. [integración, datos locales] En la pasada conjunta, el informe da por municipio cuántas revisiones de `curated/` quedan `tramo_no_significativo`, sin identificadores."""
    found = 0
    for code in PILOT:
        directory = ROOT / "curated" / "indicios" / code / "traslados"
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            if document.get("metodo") != "traslado_revision@1":
                continue
            found += 1
            reasons = Counter(n["motivo"] for n in document["sin_traslado"])
            assert set(reasons) <= set(main_reasons())
            print(f"{code}: tramo_no_significativo={reasons['tramo_no_significativo']}")
    if not found:
        pytest.skip("sin traslados de la pasada conjunta: se mide en local (pendiente-local)")


def main_reasons() -> tuple[str, ...]:
    from parcel_intel.domain.review_transfer import NO_TRANSFER_REASONS

    return NO_TRANSFER_REASONS
