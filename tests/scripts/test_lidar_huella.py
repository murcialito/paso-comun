"""`scripts/lidar_huella.py` con un ráster SINTÉTICO pequeño; sin red."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load() -> Any:
    spec = importlib.util.spec_from_file_location(
        "lidar_huella", ROOT / "scripts" / "lidar_huella.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lh = _load()

X0, Y0, CELDA, N = 450000.0, 4440000.0, 2.0, 150


def _escribir_asc(directorio: Path, con_procedencia: bool = True) -> None:
    directorio.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    z = 600.0 + rng.normal(0, 0.01, (N, N))
    # Cuneta (rebaje de 0,3 m, 4 m de ancho) a lo largo de la fila central.
    z[N // 2 - 1 : N // 2 + 1, 20:130] -= 0.3
    cab = (
        f"ncols {N}\nnrows {N}\nxllcorner {X0}\nyllcorner {Y0}\ncellsize {CELDA}\n"
        "NODATA_value -9999\n"
    )
    filas = "\n".join(" ".join(f"{v:.3f}" for v in fila) for fila in z)
    (directorio / "hoja.asc").write_text(cab + filas + "\n", encoding="ascii")
    if con_procedencia:
        (directorio / "hoja.asc.procedencia.json").write_text(
            json.dumps(
                {"url": "https://x", "fecha_descarga": "2026-12-05", "licencia": "CC BY 4.0"}
            ),
            encoding="utf-8",
        )


def _casos(path: Path) -> Path:
    yc = Y0 + (N - N // 2) * CELDA  # entre las dos filas rebajadas
    casos = [
        {"id": "caso-1", "rol": "hubo_camino_arado", "linea": [[X0 + 60, yc], [X0 + 240, yc]]},
        {
            "id": "control-1",
            "rol": "control_vivo",
            "linea": [[X0 + 60, yc + 100], [X0 + 240, yc + 100]],
        },
    ]
    path.write_text(json.dumps({"formato": "lidar_casos@1", "casos": casos}), encoding="utf-8")
    return path


def _main(tmp_path: Path, casos: Path, lidar: str = "lidar") -> int:
    args = [
        "--casos",
        str(casos),
        "--lidar",
        str(tmp_path / lidar),
        "--salida",
        str(tmp_path / "o"),
    ]
    return int(lh.main(args))


def test_mide_la_zanja_sintetica_y_la_distingue_del_suelo(tmp_path: Path) -> None:
    _escribir_asc(tmp_path / "lidar")
    casos = _casos(tmp_path / "casos.json")

    informe = lh.ejecutar(casos, tmp_path / "lidar", tmp_path / "out", 25.0, 5.0, 15.0, 0.05)

    caso = informe["casos"]["caso-1"]
    assert caso["rastro_m"] > 0.1
    assert caso["constancia"] >= 0.9
    assert informe["casos"]["control-1"]["rastro_m"] < 0.05
    assert (tmp_path / "out" / "caso-1.png").is_file()
    assert (tmp_path / "out" / "medidas.json").is_file()


def test_main_sale_con_0_y_escribe_medidas(tmp_path: Path) -> None:
    _escribir_asc(tmp_path / "lidar")
    assert _main(tmp_path, _casos(tmp_path / "casos.json")) == 0
    datos = json.loads((tmp_path / "o" / "medidas.json").read_text(encoding="utf-8"))
    assert datos["formato"] == "lidar_huella@1"


def test_sin_directorio_lidar_sale_con_1_y_dice_que_falta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _main(tmp_path, _casos(tmp_path / "casos.json"), "nada") == 1
    assert "falta el directorio" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_sin_procedencia_sale_con_1_nombrando_el_fichero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _escribir_asc(tmp_path / "lidar", con_procedencia=False)
    assert _main(tmp_path, _casos(tmp_path / "casos.json")) == 1
    assert "hoja.asc.procedencia.json" in capsys.readouterr().err


def test_procedencia_sin_licencia_sale_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _escribir_asc(tmp_path / "lidar")
    (tmp_path / "lidar" / "hoja.asc.procedencia.json").write_text(
        json.dumps({"url": "https://x", "fecha_descarga": "2026-12-05"}), encoding="utf-8"
    )
    assert _main(tmp_path, _casos(tmp_path / "casos.json")) == 1
    assert "licencia" in capsys.readouterr().err


def test_eje_fuera_de_las_hojas_dice_que_falta_la_hoja(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _escribir_asc(tmp_path / "lidar")
    casos = tmp_path / "casos.json"
    casos.write_text(
        json.dumps(
            {
                "formato": "lidar_casos@1",
                "casos": [
                    {"id": "lejos", "rol": "control_vivo", "linea": [[1.0, 1.0], [50.0, 1.0]]}
                ],
            }
        ),
        encoding="utf-8",
    )
    assert _main(tmp_path, casos) == 1
    assert "falta la hoja" in capsys.readouterr().err


def test_casos_con_referencia_catastral_se_rechazan(tmp_path: Path) -> None:
    casos = tmp_path / "casos.json"
    casos.write_text(
        '{"formato": "lidar_casos@1", "casos": [], "x": "1234567AB1234C0001DE"}', encoding="utf-8"
    )
    with pytest.raises(lh.FaltaDato):
        lh.leer_casos(casos)


def test_salida_bajo_site_se_niega(tmp_path: Path) -> None:
    casos = _casos(tmp_path / "casos.json")
    assert lh.main(["--casos", str(casos), "--salida", str(tmp_path / "site" / "x")]) == 1
