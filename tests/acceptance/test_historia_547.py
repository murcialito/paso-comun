"""Historia #547 — casos de campo del piloto como casos etiquetados de validación (ADR 0125).

Todo con fixtures SINTÉTICAS en `tmp_path` (`tests/fixtures/validacion_campo`): nunca se crea
`curated/campo/` ni `curated/validacion/campo/` del repo, y `docs/validacion/casos.json` no se
toca.
"""

import builtins
import json
import os
import re
import shutil
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.validation_cases.casos_campo_json import CasosCampoFiles
from parcel_intel.adapters.validation_cases.congelacion import (
    calcular_huella,
    version_vigente,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import field_case_texts, published_candidate
from parcel_intel.domain.field_case import FIELD_CASE_CIRCULARITY, stale_field_cases
from parcel_intel.domain.indicio_package import indicio_fingerprint
from parcel_intel.ports.errors import FieldCaseFileError
from tests.fixtures.backoffice_indicios.generar import mutated
from tests.fixtures.candidatos_revision import generar as candidatos
from tests.fixtures.indicios_revision import reviewables
from tests.fixtures.validacion_campo import (
    ALIASES,
    FIELD_1,
    FIELD_2,
    FIELD_3,
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    REVIEWER_A,
    REVIEWER_B,
    TIEBREAKER,
    Tree,
    approve_candidate,
    candidate_entry,
    candidate_id,
    check_entry,
    fingerprint_of,
    reject_candidate,
    review_entry,
    tree,
    write_candidate_reviews,
    write_checks,
    write_reviews,
    write_roster,
)
from tests.marcas import assert_referencia_aprobacion

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
DOUBLE_CURATED = ROOT / "tests" / "fixtures" / "candidatos_doble" / "curated"
AT_10 = "2026-12-01T10:00:00+01:00"
AT_11 = "2026-12-01T11:00:00+01:00"
AT_12 = "2026-12-01T12:00:00+01:00"
STALE = "e" * 64


@pytest.fixture(autouse=True)
def _sin_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)


def _file(t: Tree) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(t.output_file.read_text(encoding="utf-8"))
    return data


def _cases(t: Tree) -> dict[tuple[str, str], dict[str, Any]]:
    return {(c["coleccion"], c["id"]): c for c in _file(t)["casos"]}


def _double_candidates(t: Tree) -> None:
    """Las revisiones de candidatos de #237 (doble, desempate, disputa, pendiente) en `t`."""
    shutil.copytree(DOUBLE_CURATED, t.candidate_reviews)


def _out(capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    captured = capsys.readouterr()
    return captured.out, captured.err


# --- CA1 ----------------------------------------------------------------------------------------


def test_ca1_aprobados_y_rechazados_con_campo_son_positivos_y_negativos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un municipio con revisiones y comprobaciones de campo vigentes, cuando se derivan
    los casos, entonces cada elemento con estado efectivo `approved` (tabla `resolve_reviews`:
    simple, doble o desempate) con al menos una comprobación vigente `comprobado_en_campo` es un
    caso **positivo**, y cada `rejected` con al menos una comprobación vigente
    `comprobado_en_campo` es un **negativo**."""
    t = tree(tmp_path)
    _double_candidates(t)  # régimen doble para las dos colecciones
    write_reviews(
        t.indicio_reviews,
        REVIEWER_A,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_A, at=AT_10),
            review_entry(ID_B, INDICIO_AB, REVIEWER_A, "rechazado", AT_10, note="Se ve."),
        ],
    )
    write_reviews(
        t.indicio_reviews,
        REVIEWER_B,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_B, at=AT_11),
            review_entry(ID_B, INDICIO_AB, REVIEWER_B, "rechazado", AT_11, note="Se ve."),
        ],
    )
    write_checks(
        t.field,
        FIELD_1,
        [
            check_entry(ID_A, INDICIO_AB, FIELD_1),
            check_entry(ID_B, INDICIO_AB, FIELD_1, month="2026-11"),
            candidate_entry("aprobado", FIELD_1),  # doble
            candidate_entry("sin_revision", FIELD_1),  # desempate
        ],
    )
    assert t.run() == 0
    cases = _cases(t)
    assert cases[("indicios", ID_A)]["etiqueta"] == "positivo"
    assert cases[("indicios", ID_B)]["etiqueta"] == "negativo"
    assert cases[("candidatos", candidate_id("aprobado"))]["etiqueta"] == "positivo"
    tiebreak = cases[("candidatos", candidate_id("sin_revision"))]
    assert (tiebreak["etiqueta"], tiebreak["rol"]) == ("positivo", "desempate")
    assert len(cases) == 4

    # Simple (transición): una sola revisión decide.
    simple = tree(tmp_path / "simple")
    write_reviews(simple.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    write_checks(simple.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1)])
    assert simple.run() == 0
    only = _cases(simple)[("indicios", ID_A)]
    assert (only["etiqueta"], only["rol"]) == ("positivo", "revisora")
    capsys.readouterr()


# --- CA2 ----------------------------------------------------------------------------------------


def test_ca2_cada_elemento_fuera_lleva_un_motivo_cerrado_por_prioridad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un elemento que no es caso, entonces se cuenta fuera con **un** motivo cerrado,
    por este orden de prioridad: `en_disputa` (haya o no campo), `revision_caducada` (estado
    `stale`), `pendiente_segunda_revision` (`proposed` con una revisión decisiva y régimen doble),
    `sin_revision` (`proposed` sin revisión decisiva y con alguna comprobación),
    `sin_geometria_lineal` y `geometria_no_publicable` (CA9), `no_comprobable` (aprobado o
    rechazado cuyas comprobaciones vigentes son todas `no_comprobable`), `sin_campo` (aprobado o
    rechazado cuyas comprobaciones son todas caducadas) y `sin_comprobar` (aprobado o rechazado
    sin ninguna comprobación). Si hay a la vez `comprobado_en_campo` y `no_comprobable` vigentes,
    manda `comprobado_en_campo` (ADR 0123 §8). El informe da los recuentos por motivo, por
    municipio y por colección. Un elemento sin revisión decisiva y sin comprobaciones no se
    cuenta."""
    t = tree(tmp_path)
    _double_candidates(t)
    note = "Se ve."
    write_reviews(
        t.indicio_reviews,
        REVIEWER_A,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_A, at=AT_10),
            review_entry(ID_B, INDICIO_AB, REVIEWER_A, at=AT_10),
            review_entry(ID_C, ID_C, REVIEWER_A, at=AT_10),
        ],
    )
    write_reviews(
        t.indicio_reviews,
        REVIEWER_B,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_B, at=AT_11),
            review_entry(ID_B, INDICIO_AB, REVIEWER_B, at=AT_11),
            review_entry(ID_C, ID_C, REVIEWER_B, "rechazado", AT_11, note=note),
        ],
    )
    write_checks(
        t.field,
        FIELD_1,
        [
            check_entry(ID_A, INDICIO_AB, FIELD_1),  # + no_comprobable de FIELD_2: positivo
            check_entry(ID_B, INDICIO_AB, FIELD_1, "no_comprobable"),
            check_entry(ID_C, ID_C, FIELD_1),  # en disputa aunque haya campo
            check_entry(ID_D, INDICIO_D, FIELD_1),  # sin ninguna revisión
            candidate_entry("aprobado", FIELD_1, sha=STALE),  # solo caducadas
            candidate_entry("rechazado", FIELD_1),  # Catastro
        ],
    )
    write_checks(t.field, FIELD_2, [check_entry(ID_A, INDICIO_AB, FIELD_2, "no_comprobable")])
    assert t.run() == 0
    out, _ = _out(capsys)
    data = _file(t)
    assert [(c["coleccion"], c["id"], c["etiqueta"]) for c in data["casos"]] == [
        ("indicios", ID_A, "positivo")
    ]
    indicios = data["resumen"]["indicios"]["fuera"]
    assert indicios == {
        "en_disputa": 1,
        "revision_caducada": 0,
        "pendiente_segunda_revision": 0,
        "sin_revision": 1,
        "sin_geometria_lineal": 0,
        "geometria_no_publicable": 0,
        "no_comprobable": 1,
        "sin_campo": 0,
        "sin_comprobar": 0,
    }
    candidatos_fuera = data["resumen"]["candidatos"]["fuera"]
    # aprobado (doble): solo caducadas; rechazado (Catastro): no publicable; propuesto:
    # pendiente; caducado: en disputa; sin_revision (desempate): sin comprobar.
    assert candidatos_fuera == {
        "en_disputa": 1,
        "revision_caducada": 0,
        "pendiente_segunda_revision": 1,
        "sin_revision": 0,
        "sin_geometria_lineal": 0,
        "geometria_no_publicable": 1,
        "no_comprobable": 0,
        "sin_campo": 1,
        "sin_comprobar": 1,
    }
    assert f"fuera indicios {ID_C}: en_disputa" in out
    assert f"fuera indicios {ID_D}: sin_revision" in out
    assert f"fuera candidatos {candidate_id('propuesto')}: pendiente_segunda_revision" in out
    assert "  candidatos: positivos=0 negativos=0" in out
    assert "    fuera sin_campo=1" in out

    # Transición: caducada y sin comprobar; un elemento sin nada no se cuenta.
    simple = tree(tmp_path / "simple")
    write_reviews(
        simple.indicio_reviews,
        REVIEWER_A,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_A, sha=STALE),  # aprobación caducada
            review_entry(ID_B, INDICIO_AB, REVIEWER_A),  # aprobada, sin comprobar
        ],
    )
    write_checks(simple.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1)])
    assert simple.run() == 0
    out, _ = _out(capsys)
    fuera = _file(simple)["resumen"]["indicios"]["fuera"]
    assert (fuera["revision_caducada"], fuera["sin_comprobar"]) == (1, 1)
    assert sum(fuera.values()) == 2  # ID_C e ID_D: sin revisión decisiva ni campo
    assert ID_C not in out and ID_D not in out


# --- CA3 ----------------------------------------------------------------------------------------


def test_ca3_un_caso_solo_lleva_la_lista_blanca(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un caso, entonces lleva solo: colección, id del elemento, geometría (EPSG:25830,
    `MultiLineString` de líneas abiertas de ≥ 2 puntos distintos, coordenadas a 0,1 m),
    `etiqueta` (`positivo`|`negativo`), `resultado` (`comprobado_en_campo`), `mes` (`AAAA-MM`, el
    **último** mes de las comprobaciones vigentes `comprobado_en_campo`, como
    `public_field_mark`), `rol` (`revisora` si el modo es `simple` o `doble`, `desempate` si es
    `desempate`; nunca alias) y la huella actual del elemento (`huella_sha256`). Nunca nombre,
    alias, nota, foto, referencia catastral, titularidad, día, `registrado_en`, `registro_id` ni
    polígono de parcela. Lista blanca de claves: una clave fuera de ella hace fallar el fichero
    contándola, sin nombrarla ni repetir su valor."""
    t = tree(tmp_path)
    write_reviews(t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    write_checks(t.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1, month="2026-10")])
    write_checks(t.field, FIELD_2, [check_entry(ID_A, INDICIO_AB, FIELD_2, month="2026-11")])
    assert t.run() == 0
    capsys.readouterr()
    (case,) = _file(t)["casos"]
    assert list(case) == [
        "coleccion",
        "id",
        "etiqueta",
        "resultado",
        "mes",
        "rol",
        "huella_sha256",
        "geometria",
    ]
    assert case["mes"] == "2026-11"  # el último vigente
    assert case["huella_sha256"] == fingerprint_of(ID_A)
    assert (case["resultado"], case["rol"]) == ("comprobado_en_campo", "revisora")
    geometry = case["geometria"]
    assert (geometry["type"], geometry["srid"]) == ("MultiLineString", 25830)
    for line in geometry["coordinates"]:
        assert len(line) >= 2 and line[0] != line[-1]
        for x, y in line:
            assert round(x, 1) == x and round(y, 1) == y
    text = t.output_file.read_text(encoding="utf-8")
    for forbidden in (*ALIASES, "registrado_en", "registro_id", "0123456789abcdef", "2026-12-03"):
        assert forbidden not in text

    # Una clave fuera de la lista blanca hace fallar el fichero, sin nombrarla ni su valor.
    data = _file(t)
    data["casos"][0]["nota_secreta"] = "valor-secreto"
    t.output_file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FieldCaseFileError) as error:
        CasosCampoFiles(t.output).read(INE)
    assert "1 claves desconocidas" in error.value.detail
    assert "nota_secreta" not in str(error.value) and "valor-secreto" not in str(error.value)


# --- CA4 ----------------------------------------------------------------------------------------


def test_ca4_comprobaciones_caducadas_y_huerfanas_se_cuentan_por_comprobacion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada una comprobación con huella caducada respecto al elemento actual o huérfana,
    entonces no entra y se cuenta **por comprobación** como `campo_caducado` o `campo_huerfano`
    (aparte de los motivos por elemento de CA2). Un elemento `stale` o `proposed` pendiente de
    segunda revisión sale con `revision_caducada` o `pendiente_segunda_revision` (CA2)."""
    t = tree(tmp_path)
    write_reviews(t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    write_checks(
        t.field,
        FIELD_1,
        [
            check_entry(ID_A, INDICIO_AB, FIELD_1),
            check_entry("1111111111111111", INDICIO_AB, FIELD_1),  # tramo que ya no está
            candidate_entry("aprobado", FIELD_1),  # sin fichero de candidatos: huérfana
        ],
    )
    write_checks(t.field, FIELD_2, [check_entry(ID_A, INDICIO_AB, FIELD_2, sha=STALE)])
    write_checks(t.field, FIELD_3, [check_entry(ID_A, INDICIO_AB, FIELD_3, sha="f" * 64)])
    assert t.run(candidates=tmp_path / "sin_candidatos") == 0
    capsys.readouterr()
    data = _file(t)
    assert [c["id"] for c in data["casos"]] == [ID_A]  # las caducadas no quitan el caso
    assert data["resumen"]["indicios"]["descartadas"] == {"campo_caducado": 2, "campo_huerfano": 1}
    assert data["resumen"]["candidatos"]["descartadas"] == {
        "campo_caducado": 0,
        "campo_huerfano": 1,
    }
    assert sum(data["resumen"]["indicios"]["fuera"].values()) == 0


# --- CA5 ----------------------------------------------------------------------------------------


def _valid_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Tree:
    t = tree(tmp_path)
    write_reviews(t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    write_checks(t.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1)])
    assert t.run() == 0
    capsys.readouterr()
    return t


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d.update(extra=1), "1 claves desconocidas"),
        (lambda d: d["resumen"]["indicios"]["fuera"].update(otro=0), "1 claves desconocidas"),
        (lambda d: d["casos"][0]["geometria"].update(crs="x"), "1 claves desconocidas"),
        (lambda d: d.update(municipio="28044"), "municipio no coincide"),
        (lambda d: d.update(uso="cobertura"), "uso debe ser precision"),
        (lambda d: d["casos"].append(dict(d["casos"][0])), "repetido"),
        (lambda d: d["resumen"]["indicios"].update(positivo=2), "no cuadra"),
        (lambda d: d["casos"][0].update(mes="ana@example.org"), "contiene una @"),
        (lambda d: d["casos"][0].update(mes="12345678Z"), "DNI"),
        (lambda d: d["casos"][0]["geometria"]["coordinates"][0].append([1.25, 2.0]), "1 decimal"),
    ],
)
def test_ca5_el_fichero_tiene_su_propio_esquema_cerrado(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    change: Any,
    expected: str,
) -> None:
    """CA5. Dado el fichero `curated/validacion/campo/<ine>.json` (formato `casos_campo@1`),
    cuando se valida, entonces tiene su propio esquema versionado (claves cerradas a todos los
    niveles, claves duplicadas = fallo, `archive_text_problem` en toda cadena salvo el valor de
    `formato` y antes de la forma del campo, tope de 2.000.000 bytes, UTF-8, `municipio` = nombre
    del fichero, casos ordenados y sin repetir (colección, id), `resumen` que cuadra con los
    casos, ninguna `@` salvo el valor de `formato`) y declara la huella de cada elemento.
    `stale_field_cases(file, huellas_actuales)` devuelve como `caso_caducado` los casos cuyo
    elemento ya no existe o cuya huella cambió (lo usará #548). Un test comprueba que
    `casos.json` no se lee ni se modifica (huella de `CONGELADO.md`, `validacion-v1`) y que
    ningún lector de `curated/campo/`, `curated/candidatos/` o `curated/indicios/` ve el
    directorio nuevo."""
    t = _valid_file(tmp_path, capsys)
    data = _file(t)
    change(data)
    t.output_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(FieldCaseFileError) as error:
        CasosCampoFiles(t.output).read(INE)
    assert expected in error.value.detail
    assert "ana@example.org" not in error.value.detail and "12345678Z" not in error.value.detail


def test_ca5_duplicadas_bytes_utf8_y_caducidad_de_casos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5 (continuación): claves duplicadas, tope de bytes, UTF-8 y `stale_field_cases`."""
    t = _valid_file(tmp_path, capsys)
    good = t.output_file.read_bytes()
    file = CasosCampoFiles(t.output).read(INE)
    assert file is not None
    (case,) = file.cases
    assert stale_field_cases(file, {case.key: case.fingerprint}) == ()
    assert stale_field_cases(file, {case.key: "0" * 64}) == (case,)
    assert stale_field_cases(file, {}) == (case,)

    for bad, expected in (
        (good.replace(b'"uso": "precision",', b'"uso": "precision", "uso": "precision",'), "repet"),
        (b" " * 2_000_001, "2000000 bytes"),
        (good.replace(b"precision", b"precisi\xf3n"), "UTF-8"),
    ):
        t.output_file.write_bytes(bad)
        with pytest.raises(FieldCaseFileError) as error:
            CasosCampoFiles(t.output).read(INE)
        assert expected in error.value.detail


def test_ca5_casos_json_no_se_lee_ni_se_toca_y_los_lectores_no_ven_el_directorio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5 (continuación): `casos.json` intacto y fuera de la lectura; lectores ajenos ciegos."""
    validacion = ROOT / "docs" / "validacion"
    frozen = version_vigente(validacion)
    assert frozen.etiqueta == "validacion-v1"
    assert calcular_huella(validacion / "casos.json") == frozen.sha256

    opened: list[str] = []
    original_open = Path.open
    real_open = builtins.open

    def spy_path_open(self: Path, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(self))
        return original_open(self, *args, **kwargs)

    def spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_path_open)
    monkeypatch.setattr(builtins, "open", spy_open)
    t = _valid_file(tmp_path, capsys)
    monkeypatch.undo()
    assert not any(name.endswith("casos.json") for name in opened)
    assert not any("CONGELADO" in name for name in opened)
    assert calcular_huella(validacion / "casos.json") == frozen.sha256

    # El directorio nuevo vive en curated/validacion/campo/: ningún lector de las entradas lo ve.
    assert t.output_file.is_file()
    assert [c.element_id for c in CuratedFieldCheckFiles(t.field).checks(INE).checks] == [ID_A]
    assert CuratedFieldCheckFiles(t.root / "curated" / "validacion").checks(INE).checks == ()
    assert CuratedIndicioReviewFiles(t.indicio_reviews, t.roster).reviews(INE).reviews
    assert CuratedCandidateReviewFiles(t.candidate_reviews).reviews(INE).reviews == ()
    assert not any("validacion" in str(p) for p in t.field.rglob("*"))


# --- CA6 ----------------------------------------------------------------------------------------


def test_ca6_la_frase_solo_acompana_a_los_positivos_y_con_marca(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dada la frase «confirmado sobre el terreno» en la salida de `casos-campo`, entonces
    es una constante con marca de validación (`TextValidation`, `FIELD_CASE_TEXT_VALIDATION =
    None` hasta el visto bueno), solo acompaña a los casos **positivos**, nunca entra en el
    fichero (que solo lleva valores cerrados) y no dice que el camino sea público ni nada sobre
    la finca. Sin marca vigente no se imprime y la línea lleva solo el valor cerrado, sin salir
    con 1. Frase (decisión del fundador del 2026-12-08, #547): «Revisado a mano y comprobado
    sobre el terreno. No dice que el camino sea público.»."""
    phrase = field_case_texts.FIELD_CASE_POSITIVE_TEXT
    assert phrase == (
        "Revisado a mano y comprobado sobre el terreno. No dice que el camino sea público."
    )
    mark = field_case_texts.FIELD_CASE_TEXT_VALIDATION
    assert mark is not None and mark.text_hash == field_case_texts.compute_field_case_text_hash()
    assert_referencia_aprobacion(mark.validation_url)
    for word in ("finca", "propietari", "titular", "dueñ", "ilegal"):
        assert word not in phrase.lower()

    t = tree(tmp_path)
    write_reviews(
        t.indicio_reviews,
        REVIEWER_A,
        [
            review_entry(ID_A, INDICIO_AB, REVIEWER_A),
            review_entry(ID_B, INDICIO_AB, REVIEWER_A, "rechazado", note="Se ve."),
        ],
    )
    write_checks(
        t.field,
        FIELD_1,
        [check_entry(ID_A, INDICIO_AB, FIELD_1), check_entry(ID_B, INDICIO_AB, FIELD_1)],
    )
    assert t.run() == 0
    out, _ = _out(capsys)
    lines = out.splitlines()
    positive = lines.index(f"  positivo indicios {ID_A} 2026-12 revisora")
    negative = lines.index(f"  negativo indicios {ID_B} 2026-12 revisora")
    assert lines[positive + 1] == f"    {phrase}"
    assert all(phrase not in line for line in lines[negative + 1 : negative + 2])
    assert out.count(phrase) == 1
    assert "terreno" not in t.output_file.read_text(encoding="utf-8")

    monkeypatch.setattr(field_case_texts, "FIELD_CASE_TEXT_VALIDATION", None)
    assert t.run() == 0
    out, _ = _out(capsys)
    assert phrase not in out
    assert f"  positivo indicios {ID_A} 2026-12 revisora" in out


# --- CA7 ----------------------------------------------------------------------------------------


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_ca7_reproducible_sin_red_y_solo_escribe_su_directorio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. Dado `casos-campo --municipio <ine>`, cuando se ejecuta dos veces con las mismas
    entradas, entonces escribe el mismo fichero byte a byte, sin red, LLM, reloj ni escritura
    fuera de `curated/validacion/campo/`; se niega con `CI` o `GITHUB_ACTIONS` definidas; se
    niega si `--salida` es o está dentro de `curated/campo`, `curated/candidatos` o
    `curated/indicios`; con `--comprobar` no escribe y sale 1 si el fichero difiere byte a byte
    de lo derivado."""
    t = tree(tmp_path)
    write_reviews(t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    write_checks(t.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1)])

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("casos-campo no usa la red")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    before = _snapshot(tmp_path)
    assert t.run() == 0
    first = t.output_file.read_bytes()
    after = _snapshot(tmp_path)
    assert {p for p in after if after[p] != before.get(p)} == {t.output_file}
    assert t.run() == 0
    assert t.output_file.read_bytes() == first
    assert sorted(p.name for p in t.output.iterdir()) == [f"{INE}.json"]  # sin temporales

    # --comprobar: no escribe; 0 si coincide, 1 si difiere.
    assert t.run("--comprobar") == 0
    t.output_file.write_bytes(first + b" ")
    assert t.run("--comprobar") == 1
    assert t.output_file.read_bytes() == first + b" "
    capsys.readouterr()

    # Se niega con CI o GITHUB_ACTIONS, sin leer ni escribir nada.
    t.output_file.unlink()
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.setenv(name, "true")
        assert t.run() == 1
        monkeypatch.delenv(name)
        assert not t.output_file.exists()
    _, err = _out(capsys)
    assert "CI" in err

    # Se niega si --salida es o está dentro de una entrada humana.
    for bad in (t.field, t.field / INE, t.indicio_reviews, t.candidate_reviews / "x"):
        args = cli._build_parser().parse_args(t.argv())
        args.salida = bad
        assert args.func(args) == 1
    _, err = _out(capsys)
    assert "--salida" in err
    assert not (t.field / f"{INE}.json").exists()


# --- CA8 ----------------------------------------------------------------------------------------

REAL_FIELD = ROOT / "curated" / "campo"
REAL_CANDIDATES = ROOT / "data" / "derived" / "candidatos" / "interno"


@pytest.mark.integration
@pytest.mark.skipif(
    REAL_FIELD.is_dir() and not REAL_CANDIDATES.is_dir(),
    reason="hay comprobaciones reales pero no el informe interno de candidatos (solo en local)",
)
def test_ca8_integracion_con_los_ficheros_reales_del_ambito(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. [integración] Dados los ficheros reales de los 7 municipios en `main`, cuando se
    corre `casos-campo --ambito --comprobar`, entonces valida sin error (con cero casos es
    válido) e imprime los recuentos."""
    monkeypatch.chdir(ROOT)
    args = cli._build_parser().parse_args(["casos-campo", "--ambito", "--comprobar"])
    assert args.func(args) == 0
    out, err = _out(capsys)
    assert out.startswith(FIELD_CASE_CIRCULARITY)
    shown = [line[:5] for line in out.splitlines() if re.fullmatch(r"[0-9]{5}: [a-z_]+", line)]
    assert shown == list(cli.AMBITO_HITO_INE)
    assert "FALLO" not in err


# --- CA9 ----------------------------------------------------------------------------------------


def test_ca9_geometria_lineal_y_publicable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9. Dado un elemento aprobado o rechazado con comprobación vigente
    `comprobado_en_campo`, entonces: un indicio cuya feature publicada solo tiene polígonos sale
    `sin_geometria_lineal`; un candidato cuyo trazado A no está en `REDISTRIBUTABLE_SOURCES` o
    cuyo municipio no está en `CANDIDATE_PUBLISHABLE_MUNICIPALITIES` sale
    `geometria_no_publicable` (ADR 0048 §6 y §7; decisión del fundador del 2026-12-08). Ninguna
    geometría de un trazado no redistribuible llega a `curated/` (test con un candidato de
    Catastro)."""
    ring = [[-3.35, 40.1], [-3.349, 40.1], [-3.349, 40.101], [-3.35, 40.1]]
    document = mutated(["features", 3, "geometry"], {"type": "Polygon", "coordinates": [ring]})
    (polygon_item,) = (i for i in reviewables(document) if i.tramo_id == ID_D)
    sha = indicio_fingerprint(polygon_item)
    t = tree(tmp_path, document)
    write_reviews(
        t.indicio_reviews, REVIEWER_A, [review_entry(ID_D, INDICIO_D, REVIEWER_A, sha=sha)]
    )
    write_candidate_reviews(
        t.candidate_reviews,
        REVIEWER_A,
        [approve_candidate("aprobado", REVIEWER_A), reject_candidate("rechazado", REVIEWER_A)],
    )
    write_checks(
        t.field,
        FIELD_1,
        [
            check_entry(ID_D, INDICIO_D, FIELD_1, sha=sha),
            candidate_entry("aprobado", FIELD_1),
            candidate_entry("rechazado", FIELD_1),
        ],
    )
    assert t.run() == 0
    capsys.readouterr()
    data = _file(t)
    assert data["resumen"]["indicios"]["fuera"]["sin_geometria_lineal"] == 1
    assert data["resumen"]["candidatos"]["fuera"]["geometria_no_publicable"] == 1
    assert [c["id"] for c in data["casos"]] == [candidate_id("aprobado")]
    text = t.output_file.read_text(encoding="utf-8")
    catastro = candidatos.candidates()["rechazado"]
    for _x, y in catastro.stretch.lines[0]:
        assert f"{round(y, 1)}" not in text  # ninguna coordenada del tramo de Catastro
    assert candidate_id("rechazado") not in text and candidatos.CATASTRO_TRAIL_ID not in text

    # Un municipio que no publica candidatos: tampoco entra la geometría de uno redistribuible.
    monkeypatch.setattr(published_candidate, "CANDIDATE_PUBLISHABLE_MUNICIPALITIES", {})
    assert t.run() == 0
    capsys.readouterr()
    data = _file(t)
    assert data["casos"] == []
    assert data["resumen"]["candidatos"]["fuera"]["geometria_no_publicable"] == 2


# --- CA10 ---------------------------------------------------------------------------------------


def test_ca10_desempate_con_tres_comprobaciones_y_rechazo_doble(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. (caso no trivial) Dado un indicio aprobado por desempate con tres comprobaciones (A
    vigente `comprobado_en_campo` 2026-10, B vigente `no_comprobable` 2026-11, C caducada
    `comprobado_en_campo` 2026-12) y un candidato rechazado en doble revisión con una
    comprobación vigente `comprobado_en_campo`, entonces el indicio es positivo con `mes` 2026-10
    y `rol` `desempate`, se cuenta un `campo_caducado`, y el candidato es negativo con `rol`
    `revisora`; ningún alias aparece en el fichero ni en la salida."""
    t = tree(tmp_path)
    write_roster(t.roster)
    write_reviews(
        t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A, at=AT_10)]
    )
    write_reviews(
        t.indicio_reviews,
        REVIEWER_B,
        [review_entry(ID_A, INDICIO_AB, REVIEWER_B, "rechazado", AT_10, note="Se ve.")],
    )
    write_reviews(
        t.indicio_reviews,
        TIEBREAKER,
        [review_entry(ID_A, INDICIO_AB, TIEBREAKER, at=AT_12, note="Desempate.")],
    )
    write_candidate_reviews(
        t.candidate_reviews, REVIEWER_A, [reject_candidate("propuesto", REVIEWER_A, AT_10)]
    )
    write_candidate_reviews(
        t.candidate_reviews, REVIEWER_B, [reject_candidate("propuesto", REVIEWER_B, AT_11)]
    )
    write_checks(
        t.field,
        FIELD_1,
        [
            check_entry(ID_A, INDICIO_AB, FIELD_1, month="2026-10"),
            candidate_entry("propuesto", FIELD_1),
        ],
    )
    write_checks(
        t.field, FIELD_2, [check_entry(ID_A, INDICIO_AB, FIELD_2, "no_comprobable", "2026-11")]
    )
    write_checks(
        t.field, FIELD_3, [check_entry(ID_A, INDICIO_AB, FIELD_3, month="2026-12", sha=STALE)]
    )
    assert t.run() == 0
    out, err = _out(capsys)
    data = _file(t)
    cases = _cases(t)
    indicio = cases[("indicios", ID_A)]
    assert (indicio["etiqueta"], indicio["mes"], indicio["rol"]) == (
        "positivo",
        "2026-10",
        "desempate",
    )
    candidate = cases[("candidatos", candidate_id("propuesto"))]
    assert (candidate["etiqueta"], candidate["rol"]) == ("negativo", "revisora")
    assert len(candidate["geometria"]["coordinates"]) == 2  # el tramo en dos piezas
    assert data["resumen"]["indicios"]["descartadas"]["campo_caducado"] == 1
    text = t.output_file.read_text(encoding="utf-8")
    for alias in ALIASES:
        assert alias not in text
        assert alias not in out and alias not in err


# --- CA11 ---------------------------------------------------------------------------------------


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    found: list[str] = []
    original = Path.open

    def spy(self: Path, *args: Any, **kwargs: Any) -> Any:
        found.append(str(self))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    yield found


def test_ca11_sin_comprobaciones_no_hay_fichero_y_con_ellas_siempre(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], opened: list[str]
) -> None:
    """CA11. Dado un municipio sin comprobaciones de campo, entonces no se lee nada más, no hay
    fichero (`casos-campo` borra el que hubiera) y `--comprobar` pasa si no existe y sale 1 si
    existe. Dado un municipio con comprobaciones, el fichero se escribe aunque tenga cero
    casos."""
    t = tree(tmp_path)
    write_reviews(t.indicio_reviews, REVIEWER_A, [review_entry(ID_A, INDICIO_AB, REVIEWER_A)])
    opened.clear()
    assert t.run("--comprobar") == 0
    assert t.run() == 0
    assert not t.output.exists() or not t.output_file.exists()
    assert opened == []  # ni lo publicado, ni revisiones, ni candidatos
    out, _ = _out(capsys)
    assert f"{INE}: sin_comprobaciones" in out

    t.output.mkdir(parents=True, exist_ok=True)
    t.output_file.write_text("{}", encoding="utf-8")
    assert t.run("--comprobar") == 1
    assert t.output_file.exists()
    assert t.run() == 0
    assert not t.output_file.exists()
    out, _ = _out(capsys)
    assert f"{INE}: retirado" in out

    # Con comprobaciones (solo una no_comprobable): fichero con cero casos.
    write_checks(t.field, FIELD_1, [check_entry(ID_A, INDICIO_AB, FIELD_1, "no_comprobable")])
    assert t.run() == 0
    data = _file(t)
    assert data["casos"] == []
    assert data["resumen"]["indicios"]["fuera"]["no_comprobable"] == 1
    assert t.run("--comprobar") == 0
    capsys.readouterr()
    assert os.environ.get("CI") is None
