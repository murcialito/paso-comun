"""Historia #627: encaje de los fotogramas históricos por puntos de control sobre PNOA y
evidencia con el trazado (hija B de #621).

Entradas SINTÉTICAS (la fixture de #168 con su candidato `aprobado`, un manifiesto de #626
escrito con su propio escritor, recortes PNG sintéticos y puntos de control sobre una rejilla
3×3 con un desplazamiento conocido). Todo en directorios temporales: ningún test escribe en
`curated/` del repositorio.
"""

import dataclasses
import hashlib
import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from parcel_intel.adapters.curated_frames.files import CuratedFrameFiles
from parcel_intel.adapters.historic_frame_files.fit_writer import FrameFitFiles
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.historic_frame_fit import (
    FRAME_FIT_PROFILE,
    FrameApproval,
    FrameFitReport,
    build_frame_fit_report,
    frame_fingerprint,
    stretch_to_frame_pixels,
)
from parcel_intel.ports.errors import HistoricFrameFileError
from tests.fixtures.fotogramas_encaje import montaje as m

pytestmark = pytest.mark.acceptance

INTER, NAC = "interministerial", "nacional"
KEY = {f: f"{m.CANDIDATE_ID}-{f}" for f in (INTER, NAC)}


@pytest.fixture(autouse=True)
def _sin_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """El comando se niega con CI o GITHUB_ACTIONS y CI las define: aquí se quitan."""
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


class Montaje:
    """Directorios temporales de un caso: candidatos, derivado de #626 y `curated/fotogramas`."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.entrada, self.curated = m.candidate_inputs(base)
        self.derived = base / "derivado"
        self.frames = base / "curated_fotogramas"
        self.shas = m.write_manifest(self.derived)

    def unit(self, flight: str, **kwargs: object) -> Path:
        return m.write_unit(self.frames, flight, self.shas[flight], **kwargs)  # type: ignore[arg-type]

    def fingerprint(self, flight: str) -> str:
        return report(self.frames, flight).fingerprint

    def approve(
        self, flight: str, status: str = "aprobado", fingerprint: str | None = None
    ) -> None:
        document = m.approval_document(fingerprint or self.fingerprint(flight), status)
        (self.frames / m.INE / m.CANDIDATE_ID / flight / "aprobacion.json").write_text(
            json.dumps(document), encoding="utf-8"
        )

    def encajes(self) -> Path:
        return self.derived / m.INE / "encajes"

    def run(self, *extra: str, derived: Path | None = None) -> int:
        argv = ["fotogramas-candidatos", "encaje", "--municipio", m.INE]
        argv += ["--entrada", str(self.entrada), "--curated", str(self.curated)]
        argv += ["--curated-fotogramas", str(self.frames)]
        argv += ["--derivado", str(derived or self.derived)]
        args = main._build_parser().parse_args([*argv, *extra])
        code: int = args.func(args)
        return code


def report(frames: Path, flight: str) -> FrameFitReport:
    read = next(r for r in CuratedFrameFiles(frames).units(m.INE) if r.flight_dir == flight)
    assert read.unit is not None, read.error
    unit = read.unit
    return build_frame_fit_report(
        unit.spec,
        m.WINDOW,
        candidate_fingerprint(m.CANDIDATE),
        m.CANDIDATE.stretch,
        unit.control_points,
        unit.check_points,
        unit.approval,
    )


@pytest.fixture
def mt(tmp_path: Path) -> Montaje:
    return Montaje(tmp_path)


def _rgb(image: Image.Image, x: int, y: int) -> tuple[int, int, int]:
    pixel = image.getpixel((x, y))
    assert isinstance(pixel, tuple)
    return int(pixel[0]), int(pixel[1]), int(pixel[2])


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


# ---------------------------------------------------------------------------------------
# CA1. Entrada curada
# ---------------------------------------------------------------------------------------


def test_ca1_entrada_valida_se_lee_entera(mt: Montaje) -> None:
    """Dado `curated/fotogramas/<ine>/<candidate_id>/<vuelo>/` con fotograma.json,
    puntos_control.csv, comprobacion.csv y aprobacion.json opcional, cuando se lee, entonces se
    valida entero."""
    mt.unit(INTER)
    mt.unit(NAC)
    mt.approve(INTER)
    reads = CuratedFrameFiles(mt.frames).units(m.INE)
    assert [r.flight_dir for r in reads] == [INTER, NAC]
    first = reads[0].unit
    assert first is not None and reads[1].unit is not None
    assert first.spec.frame_code == m.CODES[INTER] and first.spec.image_sha256 == mt.shas[INTER]
    assert len(first.control_points) == 9 and len(first.check_points) == 3
    assert first.approval is not None and first.approval.status == "aprobado"
    assert reads[1].unit.approval is None


SECRET = "valor-secreto-zzz"


def _extra_key(mt: Montaje) -> None:
    spec = json.loads(m.spec_text(INTER, mt.shas[INTER]))
    spec["clave_de_mas"] = SECRET
    mt.unit(INTER, spec=json.dumps(spec))


def _bad_csv(mt: Montaje) -> None:
    directory = mt.unit(INTER)
    (directory / "puntos_control.csv").write_text("col,row\n1,2\n", encoding="utf-8")


def _wrong_sha(mt: Montaje) -> None:
    mt.unit(INTER, spec=m.spec_text(INTER, "0" * 64))


def _wrong_frame(mt: Montaje) -> None:
    mt.unit(INTER, spec=m.spec_text(INTER, mt.shas[INTER], fotograma="A-0004_0606_00D_0099"))


def _pixel_outside(mt: Montaje) -> None:
    rows = m.control_rows()
    rows[0] = f"P01,{m.SIDE_PX + 50},10,460000.0,4436000.0,PNOA 2023,cruce_caminos,retenido,"
    mt.unit(INTER, controls=rows)


def _not_independent(mt: Montaje) -> None:
    checks = m.check_rows()
    col, row = 0.1 * m.SIDE_PX + 2, 0.1 * m.SIDE_PX + 2  # a 1 m del P01
    x, y = m.world(col, row)
    checks[0] = f"K01,{col},{row},{x:.3f},{y:.3f},PNOA 2023"
    mt.unit(INTER, checks=checks)


def _orphan_candidate(mt: Montaje) -> None:
    mt.unit(
        INTER,
        candidate_dir="aaaaaaaaaaaaaaaa",
        spec=m.spec_text(INTER, mt.shas[INTER], candidato="aaaaaaaaaaaaaaaa"),
    )


def _orphan_flight(mt: Montaje) -> None:
    shutil.rmtree(mt.derived)
    mt.shas = m.write_manifest(mt.derived, only=(INTER,))
    m.write_unit(mt.frames, NAC, hashlib.sha256(m.crop_content(NAC)).hexdigest())


@pytest.mark.parametrize(
    "case",
    [
        _extra_key,
        _bad_csv,
        _wrong_sha,
        _wrong_frame,
        _pixel_outside,
        _not_independent,
        _orphan_candidate,
        _orphan_flight,
    ],
)
def test_ca1_unidad_invalida_falla_con_campo_y_motivo_sin_repetir_valores(
    case: object, mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Si hay una clave de más, un CSV mal formado, un fotograma o un `imagen_sha256` que no son
    los del manifiesto, un píxel fuera del recorte, un punto de comprobación a menos de 5 m de
    un punto de control o un directorio de un candidato o vuelo que no está en el manifiesto
    (huérfano), la unidad falla con campo y motivo, sin repetir valores."""
    assert callable(case)
    case(mt)
    code = mt.run()
    captured = capsys.readouterr()
    assert code == 1
    assert ": fallo" in captured.out and "motivo:" in captured.out
    assert SECRET not in captured.out + captured.err
    assert "0" * 64 not in captured.out + captured.err
    assert not mt.encajes().exists()


def test_ca1_un_fallo_no_para_las_demas_unidades(mt: Montaje) -> None:
    """La unidad que falla no impide evaluar las demás."""
    mt.unit(INTER, spec=m.spec_text(INTER, "0" * 64))
    mt.unit(NAC)
    mt.approve(NAC)
    assert mt.run() == 1
    assert (mt.encajes() / f"{KEY[NAC]}.encaje.json").exists()
    assert not (mt.encajes() / f"{KEY[INTER]}.encaje.json").exists()


# ---------------------------------------------------------------------------------------
# CA2. Ajuste y veredicto
# ---------------------------------------------------------------------------------------


def test_ca2_ajuste_afin_unico_y_veredicto_aceptable(mt: Montaje) -> None:
    """Una sola afín píxel → EPSG:25830 con los retenidos, sin descarte automático; veredicto
    aceptable si ≥ 8 retenidos, ≥ 3 cuadrantes, reparto ≥ 0,20, RMSE LOO ≤ 10 m, residuo máximo
    ≤ 15 m y comprobación con RMSE ≤ 10 m y máximo ≤ 15 m."""
    mt.unit(INTER)
    result = report(mt.frames, INTER)
    assert result.verdict.ok and result.verdict.reasons == ()
    assert result.fit is not None
    assert result.fit.n_retained == 9 and result.fit.quadrants == 4
    assert result.fit.rmse_m < 0.01 and result.fit.loo_rmse_m < 0.01
    # La afín recupera el desplazamiento conocido: ventana 0,5 m/px + (4, -3).
    t = result.fit.transform
    assert t.apply(0, 0) == pytest.approx((m.WINDOW.min_x + 4.0, m.WINDOW.max_y - 3.0), abs=0.01)
    assert result.check.n == 3 and result.check.max_m is not None and result.check.max_m < 0.01


def test_ca2_veredicto_negativo_con_todos_sus_motivos(mt: Montaje) -> None:
    """Si no es aceptable, el veredicto es negativo con todos sus motivos; «sin ajuste» si es
    degenerado."""
    few = m.control_rows(5)  # 5 puntos: no hay ajuste (mínimo 6) ni 8 retenidos
    mt.unit(INTER, controls=few, checks=m.check_rows()[:2])
    result = report(mt.frames, INTER)
    assert not result.verdict.ok and result.fit is None
    reasons = " | ".join(result.verdict.reasons)
    assert "sin ajuste" in reasons
    assert "retenidos 5 < 8" in reasons
    assert "comprobación insuficiente: 2 puntos < 3" in reasons
    assert len(result.verdict.reasons) >= 3


def test_ca2_caso_no_trivial_pasa_el_loo_y_falla_la_comprobacion(mt: Montaje) -> None:
    """Caso no trivial: un conjunto que pasa el LOO y falla la comprobación."""
    mt.unit(
        INTER, checks=m.check_rows({"K01": (30.0, 0.0), "K02": (30.0, 0.0), "K03": (30.0, 0.0)})
    )
    result = report(mt.frames, INTER)
    assert result.fit is not None and result.fit.loo_rmse_m < 10.0
    assert not result.verdict.ok
    assert all(reason.startswith("comprobación") for reason in result.verdict.reasons)
    assert any("rmse" in reason for reason in result.verdict.reasons)


def test_ca2_ruido_en_un_punto_rompe_el_loo(mt: Montaje) -> None:
    """RMSE LOO y residuo máximo con su umbral en el motivo."""
    mt.unit(INTER, controls=m.control_rows(noise={"P05": (80.0, 0.0)}))
    result = report(mt.frames, INTER)
    assert not result.verdict.ok
    assert any(r.startswith("rmse_loo") and "umbral 10.00 m" in r for r in result.verdict.reasons)


# ---------------------------------------------------------------------------------------
# CA3. Huella y aprobación
# ---------------------------------------------------------------------------------------


def test_ca3_la_huella_no_cubre_quien_cuando_ni_la_nota(mt: Montaje) -> None:
    """La huella `huella_encaje_fotograma@1` no cubre `encajado_por`, `encajado_en` ni la nota."""
    mt.unit(INTER)
    first = mt.fingerprint(INTER)
    mt.unit(
        INTER,
        spec=m.spec_text(
            INTER, mt.shas[INTER], encajado_por="otra-persona", encajado_en="2027-01-01T00:00:00Z"
        ),
        approval=m.approval_document(first),
    )
    assert mt.fingerprint(INTER) == first
    approval = report(mt.frames, INTER)
    assert approval.approval == "aprobada"
    assert "nota" not in repr(approval.spec) and "Una nota" not in repr(approval)


def test_ca3_cambiar_un_punto_caduca_la_aprobacion(
    mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Una `aprobacion.json` con otra huella es `caducada`: cambiar un punto la hace caducar."""
    mt.unit(INTER)
    mt.approve(INTER)
    assert report(mt.frames, INTER).approval == "aprobada"
    mt.unit(
        INTER,
        controls=m.control_rows(noise={"P03": (0.5, 0.0)}),
        approval=json.loads(
            (mt.frames / m.INE / m.CANDIDATE_ID / INTER / "aprobacion.json").read_text(
                encoding="utf-8"
            )
        ),
    )
    assert report(mt.frames, INTER).approval == "caducada"
    assert mt.run() == 1
    out = capsys.readouterr().out
    assert ": caducada" in out and "caducadas=1" in out
    assert not mt.encajes().exists()


def test_ca3_cambiar_el_candidato_caduca_la_aprobacion(mt: Montaje) -> None:
    """Que el candidato cambie hace caducar la aprobación."""
    mt.unit(INTER)
    read = CuratedFrameFiles(mt.frames).units(m.INE)[0].unit
    assert read is not None
    other = dataclasses.replace(m.CANDIDATE, confidence=m.CANDIDATE.confidence + 0.1)
    assert candidate_fingerprint(other) != candidate_fingerprint(m.CANDIDATE)
    one = frame_fingerprint(
        read.spec,
        m.WINDOW,
        candidate_fingerprint(m.CANDIDATE),
        read.control_points,
        read.check_points,
    )
    two = frame_fingerprint(
        read.spec, m.WINDOW, candidate_fingerprint(other), read.control_points, read.check_points
    )
    assert one != two
    approval = FrameApproval("aprobado", one, "otra-revisora", read.spec.fitted_at, "nota")
    changed = build_frame_fit_report(
        read.spec,
        m.WINDOW,
        candidate_fingerprint(other),
        other.stretch,
        read.control_points,
        read.check_points,
        approval,
    )
    assert changed.approval == "caducada"


# ---------------------------------------------------------------------------------------
# CA4. Recorte y evidencia
# ---------------------------------------------------------------------------------------


def test_ca4_escribe_encaje_json_y_evidencia_con_el_trazado(mt: Montaje) -> None:
    """Dado un veredicto aceptable con aprobación vigente, se escriben `<id>-<vuelo>.encaje.json`
    (`encaje_fotograma@1`) y `<id>-<vuelo>.evidencia.jpg`: recorte en gris, trazado llevado a
    píxeles por la inversa de la afín y una banda de ± LOO."""
    mt.unit(INTER)
    mt.approve(INTER)
    assert mt.run() == 0
    document = json.loads((mt.encajes() / f"{KEY[INTER]}.encaje.json").read_text(encoding="utf-8"))
    assert document["formato"] == "encaje_fotograma@1"
    assert document["exactitud"]["clase"] == "aproximada"
    assert document["exactitud"]["perfil"] == FRAME_FIT_PROFILE
    assert document["exactitud"]["umbrales_validados"] is False
    assert document["afin"]["a"] == pytest.approx(m.WINDOW.min_x + 4.0, abs=0.01)
    assert document["comprobacion"]["n"] == 3
    assert document["huella"]["sha256"] == mt.fingerprint(INTER)
    assert document["veredicto"] == {"ok": True, "motivos": []}
    assert document["tramo_fuera_de_envolvente"] is False
    evidence = (mt.encajes() / f"{KEY[INTER]}.evidencia.jpg").read_bytes()
    assert document["evidencia"]["sha256"] == hashlib.sha256(evidence).hexdigest()
    image = Image.open(io.BytesIO(evidence))
    assert image.format == "JPEG" and max(image.size) <= 1600
    assert not image.info.get("exif") and image.getexif() == {}
    # El trazado va en el píxel que da la inversa de la afín (centro del tramo).
    cx, cy = 460100.0, 4436000.0
    col = (cx - m.WINDOW.min_x - 4.0) / 0.5
    row = (m.WINDOW.max_y - 3.0 - cy) / 0.5
    rgb = image.convert("RGB")
    red, green, blue = _rgb(
        rgb, round(col * image.size[0] / m.SIDE_PX), round(row * image.size[1] / m.SIDE_PX)
    )
    assert red > 200 and green < 90 and blue < 140
    # Fuera del trazado y de su banda el recorte sigue en gris.
    far = _rgb(rgb, 20, 20)
    assert abs(far[0] - far[1]) < 3 and abs(far[1] - far[2]) < 3


def test_ca4_el_trazado_se_lleva_a_pixeles_por_la_inversa_de_la_afin(mt: Montaje) -> None:
    """`stretch_to_frame_pixels` invierte la afín píxel → EPSG:25830."""
    mt.unit(INTER)
    fit = report(mt.frames, INTER).fit
    assert fit is not None
    lines = stretch_to_frame_pixels(fit.transform, m.CANDIDATE.stretch)
    assert len(lines) == 1
    (c0, r0), (c1, r1) = lines[0]
    assert (c0, r0) == pytest.approx(
        ((460000 - m.WINDOW.min_x - 4) / 0.5, (m.WINDOW.max_y - 3 - 4436000) / 0.5), abs=0.01
    )
    assert (c1 - c0) == pytest.approx(400.0, abs=0.01) and r1 == pytest.approx(r0, abs=0.01)
    for col, row in lines[0]:
        assert fit.transform.apply(col, row) in [
            pytest.approx((460000.0, 4436000.0), abs=0.01),
            pytest.approx((460200.0, 4436000.0), abs=0.01),
        ]


def test_ca4_sin_aprobacion_o_con_encaje_no_aceptable_no_se_escribe_nada(
    mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sin ajuste aceptable o sin aprobación vigente no se escribe nada de esa unidad y se dice
    por qué."""
    mt.unit(INTER)  # aceptable pero sin aprobación
    mt.unit(NAC, controls=m.control_rows(5))  # no aceptable
    assert mt.run() == 0
    out = capsys.readouterr().out
    assert "pendiente de aprobación" in out
    assert "encaje no aceptable" in out and "retenidos 5 < 8" in out
    assert "escritas=0 rechazadas=1 pendientes=1 caducadas=0 fallos=0" in out
    assert not mt.encajes().exists()
    mt.approve(INTER, "rechazado")
    assert mt.run() == 0
    assert "la aprobación es un rechazo" in capsys.readouterr().out
    assert not mt.encajes().exists()


def test_ca4_aviso_si_el_trazado_sale_de_la_envolvente(
    mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """El `encaje.json` avisa si el trazado sale de la envolvente de los retenidos."""
    # Puntos solo en el cuarto superior izquierdo + uno en cada otra esquina cercana al centro:
    # el trazado (centro del recorte, horizontal) queda fuera de la envolvente.
    rows = []
    spots = [
        (0.05, 0.05),
        (0.3, 0.05),
        (0.05, 0.3),
        (0.3, 0.3),
        (0.6, 0.05),
        (0.05, 0.6),
        (0.45, 0.2),
        (0.2, 0.45),
    ]
    for index, (fx, fy) in enumerate(spots, start=1):
        col, row = fx * m.SIDE_PX, fy * m.SIDE_PX
        x, y = m.world(col, row)
        rows.append(f"P{index:02d},{col},{row},{x:.3f},{y:.3f},PNOA 2023,cruce_caminos,retenido,")
    checks = []
    for index, (fx, fy) in enumerate([(0.15, 0.15), (0.4, 0.4), (0.5, 0.1)], start=1):
        col, row = fx * m.SIDE_PX, fy * m.SIDE_PX
        x, y = m.world(col, row)
        checks.append(f"K{index:02d},{col},{row},{x:.3f},{y:.3f},PNOA 2023")
    mt.unit(INTER, controls=rows, checks=checks)
    result = report(mt.frames, INTER)
    assert result.verdict.ok and result.stretch_outside_hull is True
    mt.approve(INTER)
    assert mt.run() == 0
    assert "aviso: el trazado sale de la envolvente" in capsys.readouterr().out
    document = json.loads((mt.encajes() / f"{KEY[INTER]}.encaje.json").read_text(encoding="utf-8"))
    assert document["tramo_fuera_de_envolvente"] is True


# ---------------------------------------------------------------------------------------
# CA5. Límites
# ---------------------------------------------------------------------------------------


def test_ca5_topes_de_encaje_y_evidencia_fallan_sin_escribir(tmp_path: Path) -> None:
    """Un `encaje.json` de más de 200.000 bytes o una evidencia de más de 2.000.000 bytes fallan
    sin escribir."""
    sink = FrameFitFiles(tmp_path / "derivado")
    with pytest.raises(HistoricFrameFileError, match="200000"):
        sink.write(m.INE, KEY[INTER], "x" * 200_001, None)
    with pytest.raises(HistoricFrameFileError, match="2000000"):
        sink.write(m.INE, KEY[INTER], "{}", b"\xff" * 2_000_001)
    assert not (tmp_path / "derivado").exists()


def test_ca5_un_tope_roto_en_el_flujo_es_un_fallo_de_la_unidad(
    mt: Montaje, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """El tope roto durante el comando hace fallar la unidad (sale con 1) sin escribir."""
    from parcel_intel.adapters.historic_frame_files import fit_writer

    mt.unit(INTER)
    mt.approve(INTER)
    monkeypatch.setattr(fit_writer, "MAX_EVIDENCE_BYTES", 100)
    assert mt.run() == 1
    assert "la evidencia pesa" in capsys.readouterr().out
    assert not mt.encajes().exists()


@pytest.mark.parametrize("bad", ["site", "curated"])
def test_ca5_la_salida_se_niega_bajo_site_o_curated(
    bad: str,
    mt: Montaje,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """La salida se niega bajo `site/` o `curated/`."""
    mt.unit(INTER)
    monkeypatch.chdir(tmp_path)
    assert mt.run(derived=Path(bad) / "fotogramas") == 1
    assert "internos" in capsys.readouterr().err
    assert not (tmp_path / bad / "fotogramas").exists()


@pytest.mark.parametrize("name", ["CI", "GITHUB_ACTIONS"])
def test_ca5_con_ci_definida_aunque_vacia_sale_con_1_sin_leer_nada(
    name: str, mt: Montaje, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Con `CI` o `GITHUB_ACTIONS` definidas, aunque estén vacías, sale con 1 sin leer nada."""
    mt.unit(INTER)
    mt.approve(INTER)
    monkeypatch.setenv(name, "")
    assert mt.run() == 1
    captured = capsys.readouterr()
    assert "en local" in captured.err and captured.out == ""
    assert not mt.encajes().exists()


def test_ca5_reproducible_byte_a_byte(mt: Montaje) -> None:
    """Reproducible byte a byte."""
    for flight in (INTER, NAC):
        mt.unit(flight)
        mt.approve(flight)
    assert mt.run() == 0
    first = _tree(mt.encajes())
    assert len(first) == 4
    shutil.rmtree(mt.encajes())
    assert mt.run() == 0
    assert _tree(mt.encajes()) == first


def test_ca5_sin_referencias_catastrales_ni_titularidad_en_la_salida(mt: Montaje) -> None:
    """Ninguna salida lleva referencias catastrales ni titularidad."""
    mt.unit(INTER)
    mt.approve(INTER)
    assert mt.run() == 0
    text = (mt.encajes() / f"{KEY[INTER]}.encaje.json").read_text(encoding="utf-8")
    assert "Una nota que nunca sale" not in text
    for forbidden in ("propietari", "titular", "revisado_por", "otra-revisora"):
        assert forbidden not in text


def test_ca5_no_toca_curated_ni_site_del_repositorio(mt: Montaje) -> None:
    """Ningún agente escribe en `curated/`: el comando solo lee `curated/fotogramas`."""
    mt.unit(INTER)
    mt.approve(INTER)
    before = _tree(mt.frames)
    assert mt.run() == 0
    assert _tree(mt.frames) == before


# ---------------------------------------------------------------------------------------
# CA6. Salida
# ---------------------------------------------------------------------------------------


def test_ca6_salida_por_unidad_y_resumen(mt: Montaje, capsys: pytest.CaptureFixture[str]) -> None:
    """Por unidad imprime candidate_id, vuelo, fotograma, retenidos, cuadrantes, RMSE, LOO,
    comprobación, umbrales, veredicto y su motivo, una línea por punto, la huella y el estado de
    la aprobación; el resumen es `escritas/rechazadas/pendientes/caducadas/fallos`."""
    mt.unit(INTER)
    mt.approve(INTER)
    assert mt.run() == 0
    out = capsys.readouterr().out
    for fragment in (
        f"candidato={m.CANDIDATE_ID} vuelo={INTER} fotograma={m.CODES[INTER]}",
        "retenidos=9 cuadrantes=4",
        "rmse=0.00 m rmse_loo=0.00 m",
        "comprobacion n=3 rmse=0.00 m max=0.00 m",
        f"umbrales ({FRAME_FIT_PROFILE}, no validados)",
        "veredicto: aceptable",
        "punto P01 retenido residuo=0.00 m",
        "punto P09 retenido",
        "comprobacion K01 residuo=0.00 m",
        f"huella (copiala en huella_sha256 al aprobar): {mt.fingerprint(INTER)}",
        "aprobacion: aprobada",
        "escritas=1 rechazadas=0 pendientes=1 caducadas=0 fallos=0",
    ):
        assert fragment in out, fragment
    assert f"{KEY[NAC]}: pendiente_puntos" in out and "pendiente de puntos" in out


def test_ca6_unidades_sin_directorio_curado_son_pendientes_y_no_fallo(
    mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Las unidades del manifiesto sin directorio curado salen «pendiente de puntos» y no son
    fallo."""
    assert mt.run() == 0
    out = capsys.readouterr().out
    assert out.count("pendiente de puntos") == 2
    assert "escritas=0 rechazadas=0 pendientes=2 caducadas=0 fallos=0" in out


def test_ca6_sale_con_1_con_caducadas_huerfanas_o_fallos(mt: Montaje) -> None:
    """Sale con 1 si hay caducadas, huérfanas o fallos."""
    mt.unit(INTER)
    mt.approve(INTER, fingerprint="1" * 64)  # caducada
    assert mt.run() == 1
    shutil.rmtree(mt.frames)
    mt.unit(INTER)
    mt.approve(INTER)
    assert mt.run() == 0
    mt.unit(
        NAC,
        candidate_dir="bbbbbbbbbbbbbbbb",
        spec=m.spec_text(NAC, mt.shas[NAC], candidato="bbbbbbbbbbbbbbbb"),
    )
    assert mt.run() == 1  # huérfana


def test_ca6_el_uso_del_caso_de_uso_cubre_el_municipio_sin_manifiesto(
    mt: Montaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sin manifiesto de #626 el municipio falla diciendo qué comando ejecutar."""
    mt.unit(INTER)
    shutil.rmtree(mt.derived)
    assert mt.run() == 1
    assert "fotogramas-candidatos preparar" in capsys.readouterr().err


def test_ca6_sin_municipio_ni_ambito_sale_con_1(capsys: pytest.CaptureFixture[str]) -> None:
    """Sin --municipio ni --ambito sale con 1."""
    args = main._build_parser().parse_args(["fotogramas-candidatos", "encaje"])
    assert args.func(args) == 1
    assert "--municipio" in capsys.readouterr().err
