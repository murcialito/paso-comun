"""`congelar-validacion` y `comprobar-validacion` (historia #549, ADR 0143). Datos sintéticos;
sin red. Siguiendo la lección de #540/#548, todas las rutas van a `tmp_path`."""

import dataclasses
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.congelacion import (
    HUELLA_VACIA,
    huella_parte,
    version_vigente,
)
from tests.field_precision_support import EJE_COLMENAR, SHA_OLD, caso_indicio
from tests.geometrias_validacion_support import CASO_A
from tests.validacion_v2_support import (
    anadir_geometria_b,
    comprobar,
    congelar_v2,
    preparar,
    regenerar_campo,
)


@pytest.fixture(autouse=True)
def _sin_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


def _ficheros(carpeta: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in carpeta.iterdir() if p.is_file()}


def test_escribe_congelado_v2_con_las_tres_huellas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    esc = preparar(tmp_path)
    assert congelar_v2(esc, monkeypatch) == 0
    vigente = version_vigente(esc.validacion)
    assert vigente.etiqueta == "validacion-v2"
    assert vigente.fecha == "2026-12-15"
    assert vigente.partes is not None
    assert vigente.partes.sha256_geometrias == huella_parte(esc.geometrias)
    assert vigente.partes.sha256_campo == huella_parte(esc.campo)
    assert vigente.partes.geometrias_total == 1
    assert vigente.partes.campo_casos == 1
    salida = capsys.readouterr().out
    assert "validacion-v2" in salida
    assert CASO_A not in salida


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_se_niega_en_ci_antes_de_leer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variable: str,
) -> None:
    esc = preparar(tmp_path)
    esc.casos.write_text("no es JSON", encoding="utf-8")  # si leyera, fallaría por otra cosa
    monkeypatch.setenv(variable, "")
    assert congelar_v2(esc, monkeypatch) == 1
    assert "no se ejecuta en CI" in capsys.readouterr().err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()


def test_motivo_vacio_no_congela(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    esc = preparar(tmp_path)
    assert congelar_v2(esc, monkeypatch, motivo="   ") == 1
    assert not (esc.validacion / "CONGELADO-v2.md").exists()


def test_no_sobrescribe_y_numera_la_siguiente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    esc = preparar(tmp_path)
    assert congelar_v2(esc, monkeypatch) == 0
    assert congelar_v2(esc, monkeypatch, motivo="otra") == 0
    assert version_vigente(esc.validacion).etiqueta == "validacion-v3"


@pytest.mark.parametrize(
    ("cambios", "limites", "motivo"),
    [
        ({"reviewed_by": None}, True, "sin aprobar: 1"),
        ({"huella_caso": "0" * 64}, True, "caducadas por huella_caso: 1"),
        ({}, False, "sin el límite del IGN en la caché: 2"),
    ],
)
def test_niega_con_geometrias_que_no_se_aplican(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    cambios: dict[str, object],
    limites: bool,
    motivo: str,
) -> None:
    esc = preparar(tmp_path)
    anadir_geometria_b(esc, **cambios)
    antes = _ficheros(esc.validacion)
    assert congelar_v2(esc, monkeypatch, limites=limites) == 1
    err = capsys.readouterr().err
    assert motivo in err
    assert "aranjuez-sintetico" not in err
    assert "445" not in err  # ninguna coordenada
    assert _ficheros(esc.validacion) == antes


def test_niega_con_un_caso_de_campo_caducado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    esc = preparar(tmp_path)
    caducado = dataclasses.replace(caso_indicio(EJE_COLMENAR), fingerprint=SHA_OLD)
    regenerar_campo(esc, [caducado])
    assert congelar_v2(esc, monkeypatch) == 1
    err = capsys.readouterr().err
    assert "casos caducados: 1" in err
    assert "casos-campo" in err
    assert caducado.element_id not in err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()


def test_niega_con_un_fichero_de_campo_no_valido(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    esc = preparar(tmp_path)
    (esc.campo / "28043.json").write_text('{"formato": "otro"}', encoding="utf-8")
    assert congelar_v2(esc, monkeypatch) == 1
    assert "ficheros no válidos: 1" in capsys.readouterr().err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()


def test_niega_con_un_fichero_de_campo_mal_nombrado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    esc = preparar(tmp_path)
    (esc.campo / "copia.json").write_text("{}", encoding="utf-8")
    assert congelar_v2(esc, monkeypatch) == 1
    assert "sin nombre <ine>.json" in capsys.readouterr().err


def test_sin_partes_la_huella_es_la_vacia(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    esc = preparar(tmp_path, con_geometrias=False, con_campo=False)
    assert congelar_v2(esc, monkeypatch) == 0
    partes = version_vigente(esc.validacion).partes
    assert partes is not None
    assert partes.sha256_geometrias == partes.sha256_campo == HUELLA_VACIA
    assert partes.geometrias_total == partes.campo_casos == 0


def test_comprobar_validacion_por_parte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    esc = preparar(tmp_path)
    assert comprobar(esc) == 0
    assert "geometrias: no congelada en validacion-v1" in capsys.readouterr().out
    assert congelar_v2(esc, monkeypatch) == 0
    capsys.readouterr()
    assert comprobar(esc) == 0
    out = capsys.readouterr().out
    assert "casos.json: igual" in out and "geometrias: igual" in out and "campo: igual" in out
    anadir_geometria_b(esc)
    assert comprobar(esc) == 1
    salida = capsys.readouterr()
    assert "geometrias: cambió" in salida.out
    assert "campo: igual" in salida.out
    assert "Cambió geometrias desde validacion-v2" in salida.err


@pytest.mark.parametrize(
    ("viejo", "nuevo"),
    [
        ('"etiqueta": "positivo"', '"etiqueta": "{ident}"'),
        ('"id": "{ident}"', '"id": "{ident}-roto"'),
    ],
)
def test_fichero_de_campo_no_valido_no_muestra_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    viejo: str,
    nuevo: str,
) -> None:
    esc = preparar(tmp_path)
    ident = caso_indicio(EJE_COLMENAR).element_id
    fichero = esc.campo / "28043.json"
    texto = fichero.read_text(encoding="utf-8")
    assert viejo.format(ident=ident) in texto
    fichero.write_text(
        texto.replace(viejo.format(ident=ident), nuevo.format(ident=ident), 1), encoding="utf-8"
    )
    assert congelar_v2(esc, monkeypatch) == 1
    salida = capsys.readouterr()
    assert "ficheros no válidos: 1" in salida.err
    assert "FALLO 28043: fichero de campo o referencia no válido" in salida.err
    assert ident not in salida.out and ident not in salida.err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()
