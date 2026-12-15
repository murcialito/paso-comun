"""Aceptación de la historia #549: conjunto de validación v2 congelado con casos de campo y de
Aranjuez (ADR 0143). Datos sintéticos salvo la lectura de `docs/validacion` real (CA2, CA10);
sin red."""

import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.congelacion import (
    HUELLA_VACIA,
    calcular_huella,
    comprobar_integridad,
    huella_conjunto,
    huella_parte,
    leer_congelado,
    version_vigente,
)
from parcel_intel.cli import main
from tests.field_precision_support import EJE_COLMENAR, SHA_OLD, caso, caso_indicio
from tests.geometrias_validacion_support import CASO_A, CASO_B
from tests.validacion_v2_support import (
    Escenario,
    anadir_geometria_b,
    calibrar,
    comprobar,
    congelar_v2,
    medir,
    preparar,
    regenerar_campo,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
VALIDACION = REPO / "docs" / "validacion"
CONGELADO_V1 = (
    "# Conjunto de validación congelado\n"
    "\n"
    "version: 1\n"
    "fecha: 2026-11-26\n"
    "casos_total: 6\n"
    "casos_ambito: 2\n"
    "sha256: f2f376dfa55135ca1fef16cac581eb0f13645b69adb6eea784f06d1db1fc22b0\n"
    "etiqueta: validacion-v1\n"
    "\n"
    "No ajustar umbrales de detección antes de esta fecha; cualquier cambio de casos exige una "
    "nueva versión con motivo.\n"
)


@pytest.fixture(autouse=True)
def _sin_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


def _congelado(esc: Escenario, monkeypatch: pytest.MonkeyPatch) -> Escenario:
    assert congelar_v2(esc, monkeypatch) == 0
    return esc


def _ficheros(carpeta: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in carpeta.iterdir() if p.is_file()}


def test_ca1_version_propia_con_huellas_por_parte_y_del_conjunto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Dado el conjunto nuevo, cuando se congela, entonces tiene versión propia
    (`validacion-v2`), su `CONGELADO-v2.md` con la fecha, un motivo no vacío (como pide hoy
    `congelar` desde la versión 2) y las huellas de cada parte (`casos.json`, geometrías
    curadas y casos de campo, cada una por separado y además una huella del conjunto); un
    cambio posterior de cualquier caso, geometría o fichero de campo cambia su huella y la del
    conjunto."""
    esc = _congelado(preparar(tmp_path), monkeypatch)
    texto = (esc.validacion / "CONGELADO-v2.md").read_text(encoding="utf-8")
    for clave in (
        "etiqueta: validacion-v2",
        "fecha: 2026-12-15",
        "motivo: geometrías de Aranjuez y casos de campo",
        "sha256: ",
        "sha256_geometrias: ",
        "sha256_campo: ",
        "sha256_conjunto: ",
    ):
        assert clave in texto
    vigente = version_vigente(esc.validacion)
    partes = vigente.partes
    assert partes is not None
    assert len({vigente.sha256, partes.sha256_geometrias, partes.sha256_campo}) == 3

    def huellas() -> tuple[str, str, str, str]:
        casos = calcular_huella(esc.casos)
        geo, campo = huella_parte(esc.geometrias), huella_parte(esc.campo)
        return casos, geo, campo, huella_conjunto(casos, geo, campo)

    antes = huellas()
    assert antes == (
        vigente.sha256,
        partes.sha256_geometrias,
        partes.sha256_campo,
        partes.sha256_conjunto,
    )
    regenerar_campo(esc, [caso_indicio(EJE_COLMENAR), caso(2)])
    tras_campo = huellas()
    assert tras_campo[2] != antes[2] and tras_campo[3] != antes[3]
    anadir_geometria_b(esc)
    tras_geo = huellas()
    assert tras_geo[1] != tras_campo[1] and tras_geo[3] != tras_campo[3]
    esc.casos.write_bytes(esc.casos.read_bytes() + b"\n")
    tras_casos = huellas()
    assert tras_casos[0] != tras_geo[0] and tras_casos[3] != tras_geo[3]


def test_ca2_validacion_v1_intacto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CA2. Dado `validacion-v1`, entonces sigue con la misma huella (`f2f376da…`), los mismos
    casos y su `CONGELADO.md` sin una letra cambiada (test); `comprobar_integridad` sigue
    pasando con v2 vigente porque la huella de `casos.json` no cambia."""
    assert (VALIDACION / "CONGELADO.md").read_text(encoding="utf-8") == CONGELADO_V1
    v1 = leer_congelado(VALIDACION / "CONGELADO.md")
    assert v1.sha256.startswith("f2f376df") and v1.partes is None
    assert comprobar_integridad(VALIDACION, VALIDACION / "casos.json") == []

    # Copia del conjunto real con una v2 vigente (partes vacías en tmp_path).
    copia = tmp_path / "validacion"
    shutil.copytree(VALIDACION, copia)
    esc = Escenario(
        casos=copia / "casos.json",
        geometrias=tmp_path / "geometrias",
        campo=tmp_path / "campo",
        publicado=tmp_path / "site",
        referencia=tmp_path / "candidatos",
        cache=tmp_path / "cache",
    )
    assert congelar_v2(esc, monkeypatch) == 0
    assert version_vigente(copia).etiqueta == "validacion-v2"
    assert (copia / "CONGELADO.md").read_text(encoding="utf-8") == CONGELADO_V1
    assert (copia / "casos.json").read_bytes() == (VALIDACION / "casos.json").read_bytes()
    assert leer_congelado(copia / "CONGELADO.md") == v1
    assert comprobar_integridad(copia, copia / "casos.json") == []


def test_ca3_informes_consignan_la_version_y_avisan_por_partes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado el informe de `medir-candidatos` y `calibrar-parcela-franja`, entonces
    consigna la versión del conjunto (`validacion-v2`) y, si la huella de cualquiera de las tres
    partes no coincide con la de la versión vigente, avisa «conjunto no congelado» (sin fallar y
    sin ids), como #111. Con las geometrías de Aranjuez idénticas a las congeladas el conjunto
    cuenta como congelado (hoy cualquier geometría curada lo desmarca)."""
    esc = _congelado(preparar(tmp_path), monkeypatch)
    for informe in (medir(esc, monkeypatch), calibrar(esc, monkeypatch)):
        assert informe["etiqueta"] == "validacion-v2"
        assert informe["congelado"] is True
        assert "aviso" not in informe and "partes_no_congeladas" not in informe
        assert informe["geometrias_casos"]["curated_validacion"] == 1  # Aranjuez aplicada

    regenerar_campo(esc, [caso_indicio(EJE_COLMENAR), caso(2)])
    capsys.readouterr()
    for informe in (medir(esc, monkeypatch), calibrar(esc, monkeypatch)):
        assert informe["congelado"] is False
        assert informe["etiqueta"] is None
        assert informe["aviso"] == "conjunto no congelado: cambió campo desde validacion-v2"
        assert informe["partes_no_congeladas"] == ["campo"]
    err = capsys.readouterr().err
    assert "conjunto no congelado: cambió campo desde validacion-v2" in err
    for ident in (CASO_A, CASO_B, caso(2).element_id):
        assert ident not in err
        assert ident not in informe["aviso"]


def test_ca4_casos_de_campo_validados_y_congelados_aparte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dados los casos de campo, entonces entran con su lista blanca (`casos_campo@1`),
    validados por el esquema de #547 antes de congelar, y sin datos personales ni de
    titularidad; el fichero de campo y `casos.json` se congelan por separado dentro del mismo
    conjunto. No se congela con ficheros que no validen ni con `caso_caducado` (huella de
    elemento cambiada): se pide regenerar con `casos-campo`."""
    # Un fichero que no pasa el esquema de #547 (clave fuera de la lista blanca).
    esc = preparar(tmp_path / "invalido")
    fichero = esc.campo / "28043.json"
    fichero.write_text(
        fichero.read_text(encoding="utf-8").replace('"uso"', '"alias": "x", "uso"', 1),
        encoding="utf-8",
    )
    assert congelar_v2(esc, monkeypatch) == 1
    assert "ficheros no válidos: 1" in capsys.readouterr().err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()

    # Un caso caducado.
    esc = preparar(tmp_path / "caducado")
    regenerar_campo(esc, [caso_indicio(EJE_COLMENAR), caso(2, huella=SHA_OLD)])
    assert congelar_v2(esc, monkeypatch) == 1
    err = capsys.readouterr().err
    assert "casos caducados: 2" in err or "casos caducados: 1" in err
    assert "Regenera con `casos-campo`" in err
    assert not (esc.validacion / "CONGELADO-v2.md").exists()

    # Vigente: se congela con huellas separadas y sin ids en el CONGELADO.
    esc = _congelado(preparar(tmp_path / "vigente"), monkeypatch)
    vigente = version_vigente(esc.validacion)
    assert vigente.partes is not None
    assert vigente.partes.campo_casos == 1
    assert vigente.partes.sha256_campo != vigente.sha256
    texto = (esc.validacion / "CONGELADO-v2.md").read_text(encoding="utf-8")
    for ident in (CASO_A, caso_indicio(EJE_COLMENAR).element_id, "revisora"):
        assert ident not in texto


def test_ca5_documentacion() -> None:
    """CA5. Dada la documentación, entonces `docs/validacion/README.md` explica qué mide cada
    parte (independientes: cobertura y precisión; campo: solo precisión; geometrías curadas:
    hacen evaluables los casos de Aranjuez para ambos) y cómo se congela y se comprueba."""
    texto = (VALIDACION / "README.md").read_text(encoding="utf-8")
    assert "## Congelación `validacion-v2`" in texto
    seccion = texto.split("## Congelación `validacion-v2`", 1)[1]
    for frase in (
        "cobertura y precisión",
        "solo precisión",
        "hacen evaluables los casos de Aranjuez",
        "congelar-validacion",
        "comprobar-validacion",
    ):
        assert frase in seccion


@pytest.mark.parametrize(
    ("con_geometrias", "con_campo"),
    [(True, True), (True, False), (False, True), (False, False)],
)
def test_ca6_partes_vacias_con_huella_constante(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, con_geometrias: bool, con_campo: bool
) -> None:
    """CA6. Dado un conjunto sin ficheros de campo o sin geometrías curadas, entonces se puede
    congelar y la huella de la parte vacía es una constante conocida (no un error); un test
    cubre los cuatro casos (ambas, solo una, ninguna)."""
    esc = preparar(tmp_path, con_geometrias=con_geometrias, con_campo=con_campo)
    assert congelar_v2(esc, monkeypatch) == 0
    partes = version_vigente(esc.validacion).partes
    assert partes is not None
    assert (partes.sha256_geometrias == HUELLA_VACIA) is not con_geometrias
    assert (partes.sha256_campo == HUELLA_VACIA) is not con_campo
    assert partes.geometrias_total == (1 if con_geometrias else 0)
    assert partes.campo_casos == (1 if con_campo else 0)
    assert medir(esc, monkeypatch)["congelado"] is True


def test_ca7_comprobar_dice_que_parte_cambio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. [caso no trivial] Dado un conjunto v2 congelado, cuando se regenera un fichero de
    campo con un caso más, o se cambia una geometría curada, o se modifica `casos.json`,
    entonces `comprobar` indica exactamente cuál de las tres partes cambió y `validacion-v1`
    sigue intacto."""
    esc = _congelado(preparar(tmp_path), monkeypatch)
    v1_antes = (esc.validacion / "CONGELADO.md").read_bytes()
    capsys.readouterr()

    def estado() -> dict[str, str]:
        assert comprobar(esc) in (0, 1)
        out = capsys.readouterr().out
        lineas = [linea.strip() for linea in out.splitlines() if linea.startswith("  ")]
        return dict(linea.split(": ", 1) for linea in lineas)

    assert estado() == {"casos.json": "igual", "geometrias": "igual", "campo": "igual"}
    regenerar_campo(esc, [caso_indicio(EJE_COLMENAR), caso(2)])
    assert estado() == {"casos.json": "igual", "geometrias": "igual", "campo": "cambió"}
    anadir_geometria_b(esc)
    assert estado() == {"casos.json": "igual", "geometrias": "cambió", "campo": "cambió"}
    esc.casos.write_bytes(esc.casos.read_bytes() + b"\n")
    assert estado() == {"casos.json": "cambió", "geometrias": "cambió", "campo": "cambió"}
    errores = comprobar_integridad(
        esc.validacion, esc.casos, geometrias=esc.geometrias, campo=esc.campo
    )
    assert [e.split(" ", 1)[0] for e in errores] == ["casos.json", "geometrias", "campo"]
    assert (esc.validacion / "CONGELADO.md").read_bytes() == v1_antes
    assert leer_congelado(esc.validacion / "CONGELADO.md").partes is None


def test_ca8_geometria_que_no_se_aplica_impide_congelar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. [añadido por el arquitecto] Dada una geometría curada que no se aplica (sin aprobar,
    caducada por `huella_caso` o sin el límite del IGN en la caché), cuando se lanza
    `congelar-validacion`, entonces se niega, no escribe nada y dice cuántas hay por motivo,
    sin ids de caso ni coordenadas. Lo congelado es exactamente lo que se aplica al medir."""
    esc = preparar(tmp_path)
    anadir_geometria_b(esc, reviewed_by=None)
    antes = _ficheros(esc.validacion)
    assert congelar_v2(esc, monkeypatch) == 1
    err = capsys.readouterr().err
    assert (
        "sin aprobar: 1; caducadas por huella_caso: 0; sin el límite del IGN en la caché: 0" in err
    )
    assert _ficheros(esc.validacion) == antes

    anadir_geometria_b(esc, huella_caso="0" * 64)
    assert congelar_v2(esc, monkeypatch) == 1
    assert "caducadas por huella_caso: 1" in capsys.readouterr().err

    anadir_geometria_b(esc)
    assert congelar_v2(esc, monkeypatch, limites=False) == 1
    err = capsys.readouterr().err
    assert "sin el límite del IGN en la caché: 2" in err
    for prohibido in (CASO_A, CASO_B, "445000", "4415"):
        assert prohibido not in err
    assert _ficheros(esc.validacion) == antes

    assert congelar_v2(esc, monkeypatch) == 0
    partes = version_vigente(esc.validacion).partes
    assert partes is not None and partes.geometrias_total == 2
    assert medir(esc, monkeypatch)["geometrias_casos"]["curated_validacion"] == 2


def test_ca9_regenerar_igual_sigue_congelado_y_sin_limite_avisa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. [añadido por el arquitecto] Dado un `validacion-v2` congelado, cuando `casos-campo`
    regenera un fichero de campo con el mismo contenido (mismos bytes, render determinista de
    #547), entonces el conjunto sigue «congelado»; y cuando con los mismos ficheros falta el
    límite del IGN y se aplican menos geometrías de las congeladas (`geometrias_total`),
    entonces el informe dice «conjunto no congelado» con la parte `geometrias` y los dos
    recuentos."""
    esc = _congelado(preparar(tmp_path), monkeypatch)
    regenerar_campo(esc, [caso_indicio(EJE_COLMENAR)])
    assert medir(esc, monkeypatch)["congelado"] is True

    capsys.readouterr()
    informe = medir(esc, monkeypatch, limites=False)
    assert informe["congelado"] is False
    assert informe["aviso"] == "conjunto no congelado: geometrias aplicadas 0 de 1 congeladas"
    assert informe["partes_no_congeladas"] == ["geometrias"]
    assert "geometrias aplicadas 0 de 1 congeladas" in capsys.readouterr().err


def test_ca10_congelar_solo_en_local_y_ci_no_se_rompe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. [añadido por el arquitecto] Dado `CI` o `GITHUB_ACTIONS` definidas, cuando se
    lanza `congelar-validacion`, entonces se niega antes de leer nada (lo lanza el fundador en
    su equipo, como `casos-campo`). `comprobar-validacion` sí puede correr en cualquier sitio, y
    el test de integridad del repo (`tests/validacion/test_integridad.py`) sigue comprobando
    solo `casos.json`: un cambio en `curated/validacion/` nunca rompe CI, solo desmarca el
    conjunto."""
    esc = _congelado(preparar(tmp_path), monkeypatch)
    leidos: list[object] = []
    monkeypatch.setattr(main, "cargar_casos", lambda *a: leidos.append(a))
    for variable in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.setenv(variable, "true")
        assert congelar_v2(esc, monkeypatch, motivo="otra") == 1
        assert "no se ejecuta en CI" in capsys.readouterr().err
        monkeypatch.delenv(variable)
    assert leidos == []
    assert not (esc.validacion / "CONGELADO-v3.md").exists()
    monkeypatch.undo()

    monkeypatch.setenv("CI", "true")
    anadir_geometria_b(esc)
    assert comprobar(esc) == 1  # corre en CI y dice qué cambió
    assert "geometrias: cambió" in capsys.readouterr().out
    # La integridad del repo solo mira casos.json: el cambio en curated no la rompe.
    assert comprobar_integridad(esc.validacion, esc.casos) == []
    integridad = (REPO / "tests" / "validacion" / "test_integridad.py").read_text(encoding="utf-8")
    assert 'comprobar_integridad(VALIDACION, VALIDACION / "casos.json")' in integridad
    assert "geometrias=" not in integridad and "campo=" not in integridad
