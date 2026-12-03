"""Aceptación de la historia #540: geometría de los casos de Aranjuez del conjunto de validación
(revisión humana). Datos sintéticos; sin red."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main
from parcel_intel.cli.main import _load_validation_set
from tests.geometrias_validacion_support import (
    CASO_A,
    CASO_B,
    LINEA_A,
    LINEA_B,
    FakeBoundaries,
    copiar_casos,
    entrada,
    entrada_de,
    escribir_geometrias,
    medir_con_geometrias,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]


def _informe(ruta: Path) -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    return datos


def _medir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entradas: list[dict[str, object]] | None,
    limites: FakeBoundaries | None = None,
) -> tuple[int, Path]:
    casos = copiar_casos(tmp_path)
    if entradas is None:
        carpeta = tmp_path / "geometrias-inexistentes"
    else:
        carpeta = escribir_geometrias(tmp_path, [entrada_de(casos, e) for e in entradas])
    fake = limites or FakeBoundaries()
    monkeypatch.setattr(main, "_validation_boundaries", lambda args: fake)
    salida = tmp_path / "salida" / "medicion.json"
    codigo = medir_con_geometrias(casos, carpeta, tmp_path / "candidatos", salida)
    return codigo, salida


def test_ca1_linea_aprobada_y_vigente_se_aplica_al_caso(tmp_path: Path) -> None:
    """CA1. Dado un fichero `curated/validacion/geometrias/<ine>.json` válido con una línea
    aprobada y vigente para un caso, cuando se carga el conjunto de validación, entonces ese
    caso tiene `line` y los demás casos no cambian."""
    casos = copiar_casos(tmp_path)
    sin = _load_validation_set(casos)
    carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
    con = _load_validation_set(casos, carpeta, FakeBoundaries())
    assert sin is not None and con is not None
    por_id = {c.case_id: c for c in con.cases}
    linea = por_id[CASO_A].line
    assert linea is not None
    assert linea.points == tuple((x, y) for x, y in LINEA_A)
    assert linea.srid == 25830
    assert [c for c in con.cases if c.case_id != CASO_A] == [
        c for c in sin.cases if c.case_id != CASO_A
    ]


def test_ca2_sin_entrada_o_sin_fichero_sigue_sin_geometria(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Dado un caso sin entrada en el fichero (o sin fichero), cuando se carga, entonces
    sigue `sin_geometria` y no es fallo."""
    codigo, salida = _medir(tmp_path, monkeypatch, None)
    assert codigo == 0
    motivos = {c["caso"]: c["motivo"] for c in _informe(salida)["no_evaluables"]["casos"]}
    assert motivos[CASO_A] == "sin_geometria"
    tmp2 = tmp_path / "otro"
    codigo, salida = _medir(tmp2, monkeypatch, [{"caso_id": CASO_A, "linea": LINEA_A}])
    assert codigo == 0
    motivos = {c["caso"]: c["motivo"] for c in _informe(salida)["no_evaluables"]["casos"]}
    assert CASO_A not in motivos or motivos[CASO_A] != "sin_geometria"
    assert motivos[CASO_B] == "sin_geometria"


@pytest.mark.parametrize(
    "cambios",
    [
        {"linea": [[445000.0, 4415000.0]]},
        {"linea": [[445000.0, 4415000.0], [445100.0, 4415000.0], [445000.0, 4415000.0]]},
        {"linea": [[445000.0, 4415000.0], [float("inf"), 4415000.0]]},
        {"linea": [[445000.0, 4415000.0], [460000.0, 4415000.0]]},
        {"linea": [[445000.0, 4415000.0], [446500.0, 4415000.0]]},
        {"caso_id": "no-existe"},
        {"fuente_descripcion": "ref 12345A12345678"},
        {"fuente_descripcion": "DNI 12345678Z"},
        {"fuente_descripcion": "a alguien@example.org"},
        {"fuente_descripcion": "finca de EJEMPLO S.L."},
    ],
)
def test_ca3_desviacion_del_formato_falla_entero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cambios: dict[str, object],
) -> None:
    """CA3. Dado un fichero con una desviación del formato (clave fuera de la lista cerrada,
    `caso_id` inexistente o repetido, línea con < 2 puntos, cerrada, con coordenadas no
    finitas, fuera del término municipal de Aranjuez, de más de 1.000 m, o un campo con forma
    de referencia catastral, DNI/NIF, correo o nombre de propietario), cuando se carga,
    entonces falla entero con campo y motivo, sin repetir el valor."""
    base: dict[str, object] = {"caso_id": CASO_A, "linea": LINEA_A}
    codigo, salida = _medir(tmp_path, monkeypatch, [{**base, **cambios}])
    err = capsys.readouterr().err
    assert codigo == 1
    assert not salida.exists()
    assert "campo '" in err
    for valor in ("12345A12345678", "12345678Z", "alguien@", "EJEMPLO", "no-existe"):
        assert valor not in err


def test_ca3_clave_fuera_de_la_lista_y_caso_repetido_fallan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3 (claves y repetidos). Una clave fuera de la lista cerrada o un `caso_id` repetido
    hacen fallar el conjunto entero."""
    casos = copiar_casos(tmp_path)
    extra = {**entrada(casos, CASO_A, LINEA_A), "propietario": "x"}
    assert _load_validation_set(casos, escribir_geometrias(tmp_path, [extra])) is None
    repetidas = [entrada(casos, CASO_A, LINEA_A), entrada(casos, CASO_A, LINEA_B)]
    assert _load_validation_set(casos, escribir_geometrias(tmp_path, repetidas)) is None
    assert "repetido" in capsys.readouterr().err


@pytest.mark.parametrize(
    "cambios", [{"huella_caso": "0" * 64}, {"reviewed_by": None}, {"reviewed_at": None}]
)
def test_ca4_caducada_o_sin_aprobar_no_se_aplica(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cambios: dict[str, object],
) -> None:
    """CA4. Dado un fichero cuya `huella_caso` no coincide con la del caso de `casos.json` (el
    caso cambió), o sin `reviewed_by`/`reviewed_at` válidos, cuando se carga, entonces la
    geometría se rechaza como caducada o sin aprobar y el caso queda `sin_geometria`, con
    aviso en stderr (no con exit 1 en `medir-candidatos`)."""
    codigo, salida = _medir(
        tmp_path, monkeypatch, [{"caso_id": CASO_A, "linea": LINEA_A, **cambios}]
    )
    err = capsys.readouterr().err
    assert codigo == 0
    assert "AVISO: geometrías curadas" in err
    assert CASO_A not in err
    motivos = {c["caso"]: c["motivo"] for c in _informe(salida)["no_evaluables"]["casos"]}
    assert motivos[CASO_A] == "sin_geometria"
    assert "geometrias_casos" not in _informe(salida)


def test_ca5_con_geometrias_curadas_el_conjunto_no_esta_congelado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un conjunto con alguna geometría de `curated/`, cuando se ejecuta
    `medir-candidatos` o `calibrar-parcela-franja`, entonces el informe sale con
    `congelado: false` y el aviso «conjunto no congelado: incluye geometrías de
    curated/validacion aún no congeladas» (aunque la huella de `casos.json` coincida), y
    `casos.json` y `CONGELADO.md` no se modifican."""
    from parcel_intel.adapters.validation_cases.congelacion import congelar
    from tests.medir_candidatos_support import CONGELADO_EN

    casos = copiar_casos(tmp_path)
    datos = json.loads(casos.read_text(encoding="utf-8"))
    for caso in datos["casos"]:
        caso.pop("sintetico")  # `congelar` no cuenta los sintéticos
    for k, municipio in enumerate(("El Escorial", "Segovia", "Toledo")):
        otro = {**datos["casos"][0], "id": f"fuera-{k}", "municipio": municipio}
        datos["casos"].append({**otro, "ambito": "comunidad"})
    casos.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    congelar(casos, CONGELADO_EN, casos.parent)
    antes = {p.name: p.read_bytes() for p in casos.parent.iterdir() if p.is_file()}
    carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
    monkeypatch.setattr(main, "_validation_boundaries", lambda args: FakeBoundaries())
    salida = tmp_path / "salida" / "medicion.json"
    assert medir_con_geometrias(casos, carpeta, tmp_path / "candidatos", salida) == 0
    informe = _informe(salida)
    aviso = "conjunto no congelado: incluye geometrías de curated/validacion aún no congeladas"
    assert informe["congelado"] is False
    assert informe["etiqueta"] is None
    assert informe["aviso"] == aviso
    assert aviso in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in casos.parent.iterdir() if p.is_file()} == antes

    # calibrar-parcela-franja usa el mismo cargador.
    args = main._build_parser().parse_args(
        [
            "calibrar-parcela-franja",
            "--municipio",
            "28013",
            "--casos",
            str(casos),
            "--entrada",
            str(tmp_path / "parcela_franja"),
            "--salida",
            str(tmp_path / "calibracion.json"),
            "--geometrias",
            str(carpeta),
            "--cache",
            str(tmp_path / "cache"),
            "--sin-red",
        ]
    )
    assert args.func(args) == 0
    calibracion = _informe(tmp_path / "calibracion.json")
    assert calibracion["congelado"] is False
    assert calibracion["aviso"] == aviso


def test_ca6_el_informe_distingue_el_origen_de_las_geometrias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dado el informe de medición, cuando incluye geometrías de curated, entonces el
    recuento distingue casos con geometría de `casos.json` y de `curated/validacion/` (solo
    agregados, sin ids de caso)."""
    codigo, salida = _medir(
        tmp_path,
        monkeypatch,
        [{"caso_id": CASO_A, "linea": LINEA_A}, {"caso_id": CASO_B, "linea": LINEA_B}],
    )
    assert codigo == 0
    informe = _informe(salida)
    assert informe["geometrias_casos"] == {"casos_json": 0, "curated_validacion": 2}
    assert CASO_A not in json.dumps(informe["geometrias_casos"])


def test_ca7_la_linea_es_una_polilinea_abierta_y_nada_de_titularidad(tmp_path: Path) -> None:
    """CA7. Dado el validador, cuando se prueba con fixtures sintéticas, entonces ninguna línea
    ni mensaje contiene titularidad ni referencias catastrales; la línea es siempre una
    polilínea abierta en EPSG:25830, nunca un polígono de parcela."""
    from parcel_intel.adapters.validation_cases.geometrias_curadas import (
        cargar_geometrias_curadas,
    )

    casos = copiar_casos(tmp_path)
    carpeta = escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
    crudos = json.loads(casos.read_text(encoding="utf-8"))["casos"]
    resultado = cargar_geometrias_curadas(carpeta, crudos, FakeBoundaries())
    for linea in resultado.lines.values():
        assert linea.srid == 25830
        assert linea.points[0] != linea.points[-1]
    texto = json.dumps(resultado.warnings) + " ".join(
        str(linea.points) for linea in resultado.lines.values()
    )
    assert "catastral" not in texto.lower()
    assert "propiet" not in texto.lower()


def test_ca8_el_readme_documenta_formato_y_procedimiento() -> None:
    """CA8. `docs/validacion/README.md` documenta el formato y el procedimiento de
    digitalización (ortofoto PNOA, descripción de la fuente citada, solo los segmentos
    fiables, «sin_geometria» como salida válida) y deja claro que la línea es aproximada y no
    un dictamen."""
    texto = (REPO / "docs" / "validacion" / "README.md").read_text(encoding="utf-8")
    for pieza in (
        "geometrias_validacion@1",
        "curated/validacion/geometrias",
        "PNOA",
        "fuente_descripcion",
        "sin_geometria",
        "aproximada",
        "no es un dictamen",
        "huella_caso",
    ):
        assert pieza in texto, pieza


def test_ca9_ningun_fichero_real_lo_escribe_un_agente() -> None:
    """CA9. Los ficheros reales de Aranjuez **no** los escribe ningún agente: los aporta una
    persona en una PR bajo la guardia de `curated/**`. La historia se da por cumplida con el
    validador, el lector y la documentación; la digitalización real es una tarea humana sin
    plazo [fuera de CI]."""
    assert not (REPO / "curated" / "validacion" / "geometrias" / "28013.json").exists()
