"""Historia #253: publicar el intervalo de desaparición en la ficha de los tramos a verificar
(ADR 0063, hija de #210).

Entradas SINTÉTICAS: `tests/fixtures/candidatos_publicar/` (candidatos, revisiones y manifiesto
de #172) y `tests/fixtures/candidatos_observaciones/` (las observaciones por vuelo de #252: el
aprobado `cb30d538bb5ea601` con OLISTAT y 2006 «visible» y 2017 y 2023 «no visible»). Cada test
arma un `curated/` temporal con `revision.json` y su `observaciones.json`.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main
from parcel_intel.domain.disappearance import DISAPPEARANCE_TEXT
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import banned_words_in
from tests.fixtures.candidatos_observaciones import generar as observaciones
from tests.fixtures.candidatos_publicar import generar as publicar

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
PUBLICAR = ROOT / "tests" / "fixtures" / "candidatos_publicar"
OBSERVACIONES = ROOT / "tests" / "fixtures" / "candidatos_observaciones"
INE = "28043"
APROBADO = observaciones.APPROVED_ID  # cb30d538bb5ea601
SIN_REVISION = "12b804770c6c38bd"
NOTA = "Nota privada de la revisora sintetica"
EXPECTED_TEXT = (
    "En la ortofoto de 2006 el trazado se ve; en la de 2017 ya no se ve. Es una observación "
    "visual sobre imágenes públicas, no dice cuándo ni por qué cambió."
)
DISAPPEARANCE_KEYS = {"politica", "desde_ano", "hasta_ano", "texto", "visible", "no_visible"}
END_KEYS = {"periodo", "franja", "atribucion", "urls"}


def _curated(tmp_path: Path, observations: str | dict[str, Any] | None = "fixture") -> Path:
    """`curated/28043/` con `revision.json` y, según `observations`, la de la fixture
    (`"fixture"`), un documento, un texto (fichero no válido) o ninguna (`None`)."""
    target = tmp_path / "curated" / INE
    target.mkdir(parents=True)
    shutil.copy(PUBLICAR / "curated" / INE / "revision.json", target / "revision.json")
    path = target / "observaciones.json"
    if observations == "fixture":
        shutil.copy(OBSERVACIONES / "curated" / INE / "observaciones.json", path)
    elif isinstance(observations, dict):
        path.write_text(json.dumps(observations), encoding="utf-8")
    elif isinstance(observations, str):
        path.write_text(observations, encoding="utf-8")
    return tmp_path / "curated"


def _document() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(
        (OBSERVACIONES / "curated" / INE / "observaciones.json").read_text(encoding="utf-8")
    )
    return document


def _publicar(curated: Path, salida: Path) -> int:
    parsed = main._build_parser().parse_args(
        [
            "publicar-candidatos",
            "--municipio",
            INE,
            "--medicion",
            str(PUBLICAR / "medicion.json"),
            "--entrada",
            str(PUBLICAR / "candidatos"),
            "--curated",
            str(curated),
            "--comparacion",
            str(PUBLICAR / "comparacion"),
            "--salida",
            str(salida),
            "--capas",
            str(PUBLICAR / "capas"),
            "--curated-historico",
            str(salida.parent / "sin_curated_historico"),
            "--cache-historico",
            str(salida.parent / "sin_cache_historico"),
        ]
    )
    code: int = parsed.func(parsed)
    return code


def _features(salida: Path) -> dict[str, dict[str, Any]]:
    document = json.loads((salida / "candidatos" / f"{INE}.geojson").read_text(encoding="utf-8"))
    return {f["id"]: f["properties"] for f in document["features"]}


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


def _with_interval(salida: Path) -> dict[str, Any]:
    blocks = [p["desaparicion"] for p in _features(salida).values() if "desaparicion" in p]
    assert len(blocks) == 1
    block: dict[str, Any] = blocks[0]
    return block


def test_ca1_la_feature_lleva_desaparicion_con_sus_claves(tmp_path: Path) -> None:
    """CA1. Dado un aprobado vigente con intervalo calculado, cuando se ejecuta
    `publicar-candidatos`, entonces su feature lleva `desaparicion` con exactamente las claves
    `politica` («intervalo_desaparicion v1»), `desde_ano`, `hasta_ano`, `texto`, `visible` y
    `no_visible`; cada extremo lleva exactamente `periodo`, `franja`, `atribucion` («Obra
    derivada de …») y `urls` (las de las imágenes de ese vuelo en `imagenes_comparacion`, en
    orden de ventana)."""
    salida = tmp_path / "site"
    assert _publicar(_curated(tmp_path), salida) == 0
    properties = next(p for p in _features(salida).values() if "desaparicion" in p)
    block = properties["desaparicion"]
    assert set(block) == DISAPPEARANCE_KEYS
    assert block["politica"] == "intervalo_desaparicion v1"
    for end in ("visible", "no_visible"):
        assert set(block[end]) == END_KEYS
        assert block[end]["atribucion"].startswith("Obra derivada de ")
    published = [
        (image["periodo"], image["url"])
        for window in properties["imagenes_comparacion"]
        for image in window["imagenes"]
    ]
    for end in ("visible", "no_visible"):
        expected = [url for period, url in published if period == block[end]["periodo"]]
        assert expected
        assert block[end]["urls"] == expected


def test_ca2_texto_y_anos_con_la_fixture_de_252(tmp_path: Path) -> None:
    """CA2. Con la fixture de #252 (`cb30d538bb5ea601`: OLISTAT y 2006 visibles, 2017 y 2023 no
    visibles), el `texto` es literalmente «En la ortofoto de 2006 el trazado se ve; en la de 2017
    ya no se ve. Es una observación visual sobre imágenes públicas, no dice cuándo ni por qué
    cambió.», con `desde_ano` 2006 y `hasta_ano` 2017; con 2006 no visible, «En la ortofoto de
    1997-1999 el trazado se ve; en la de 2006 ya no se ve. …», 1997 y 2006."""
    salida = tmp_path / "uno"
    assert _publicar(_curated(tmp_path / "a"), salida) == 0
    block = _with_interval(salida)
    assert block["texto"] == EXPECTED_TEXT
    assert (block["desde_ano"], block["hasta_ano"]) == (2006, 2017)

    document = _document()
    for item in document["observaciones"]:
        if item["vuelo"] == "2006":
            item["estado"] = "no_visible"
    otra = tmp_path / "dos"
    assert _publicar(_curated(tmp_path / "b", document), otra) == 0
    other = _with_interval(otra)
    assert other["texto"] == DISAPPEARANCE_TEXT.format(A="1997-1999", B="2006")
    assert other["texto"].startswith("En la ortofoto de 1997-1999 el trazado se ve; ")
    assert (other["desde_ano"], other["hasta_ano"]) == (1997, 2006)


def test_ca3_sin_intervalo_no_hay_bloque_y_sin_fichero_es_identico(tmp_path: Path) -> None:
    """CA3. Dado un aprobado sin observaciones, sin cambio o no concluyente, cuando se publica,
    entonces su feature no lleva `desaparicion`; sin `observaciones.json` el fichero es idéntico
    byte a byte al de antes de esta historia (los tests de #170 y #172 pasan sin tocarlos)."""
    sin_fichero = tmp_path / "sin_fichero"
    assert _publicar(_curated(tmp_path / "a", None), sin_fichero) == 0
    assert all("desaparicion" not in p for p in _features(sin_fichero).values())

    document = _document()
    base = document["observaciones"]
    casos = {
        "sin_cambio": [dict(o, estado="visible") for o in base],
        "no_concluyente": [dict(o, estado="no_concluyente") for o in base],
        "una_sola": base[:1],
        "reaparece": [
            dict(o, estado=s) for o, s in zip(base, ("no_visible", "visible"), strict=False)
        ]
        + base[2:],
    }
    for nombre, observaciones_caso in casos.items():
        salida = tmp_path / nombre
        curated = _curated(
            tmp_path / f"c_{nombre}", {**document, "observaciones": observaciones_caso}
        )
        assert _publicar(curated, salida) == 0
        assert all("desaparicion" not in p for p in _features(salida).values()), nombre
        procedencia = json.loads(
            (salida / "candidatos" / f"{INE}.geojson.procedencia.json").read_text(encoding="utf-8")
        )
        assert "desaparicion" not in procedencia
    # Un fichero con observaciones vacías tampoco cambia nada.
    vacio = tmp_path / "vacio"
    assert _publicar(_curated(tmp_path / "v", {**document, "observaciones": []}), vacio) == 0
    assert _snapshot(vacio / "candidatos") == _snapshot(sin_fichero / "candidatos")


def _fallo(
    tmp_path: Path, curated: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[str, dict[str, bytes]]:
    salida = tmp_path / "site"
    capsys.readouterr()
    assert _publicar(curated, salida) == 1
    return capsys.readouterr().err, _snapshot(salida)


def test_ca4_caducada_huerfana_o_fichero_no_valido_fallan_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dada una observación caducada o huérfana en `observaciones.json` (de cualquier
    candidato del fichero, aprobado o no), o un fichero de observaciones no válido, cuando se
    ejecuta `publicar-candidatos`, entonces el municipio falla nombrando `candidate_id` y vuelo,
    remite a `curated/candidatos/<ine>/observaciones.json` y no se escribe nada (todo o nada,
    como #170)."""
    remit = f"curated/candidatos/{INE}/observaciones.json"
    document = _document()

    caducada = json.loads(json.dumps(document))
    caducada["observaciones"][0]["imagen_sha256"] = "0" * 64
    err, written = _fallo(tmp_path / "a", _curated(tmp_path / "a", caducada), capsys)
    assert f"{APROBADO} OLISTAT" in err and "caducadas" in err and remit in err
    assert written == {}

    huerfana = json.loads(json.dumps(document))
    huerfana["observaciones"].append(dict(huerfana["observaciones"][0], vuelo="SIGPAC"))
    err, written = _fallo(tmp_path / "b", _curated(tmp_path / "b", huerfana), capsys)
    assert f"{APROBADO} SIGPAC" in err and "huérfanas" in err and remit in err
    assert written == {}

    sin_candidato = json.loads(json.dumps(document))
    sin_candidato["observaciones"].append(
        dict(sin_candidato["observaciones"][0], candidate_id="a" * 16)
    )
    err, written = _fallo(tmp_path / "c", _curated(tmp_path / "c", sin_candidato), capsys)
    assert f"{'a' * 16} OLISTAT" in err and remit in err
    assert written == {}

    # Un candidato que no está aprobado también cuenta.
    no_aprobado = json.loads(json.dumps(document))
    huella = observaciones.fingerprints(SIN_REVISION)
    first = next(iter(huella))
    no_aprobado["observaciones"].append(
        dict(
            document["observaciones"][0],
            candidate_id=SIN_REVISION,
            vuelo=str(first),
            imagen_sha256="1" * 64,
        )
    )
    err, written = _fallo(tmp_path / "d", _curated(tmp_path / "d", no_aprobado), capsys)
    assert f"{SIN_REVISION} {first}" in err and "caducadas" in err and remit in err
    assert written == {}

    err, written = _fallo(tmp_path / "e", _curated(tmp_path / "e", "{no es json"), capsys)
    assert remit in err
    assert written == {}


def test_ca5_ningun_texto_lleva_palabras_vetadas_ni_usuario_ni_nota(tmp_path: Path) -> None:
    """CA5. Dado el fichero publicado, cuando se recorren todos los textos de `desaparicion`,
    entonces ninguno contiene palabras vetadas (`banned_words_in`), referencias catastrales ni
    localizadores de parcela, ni el `reviewed_by` ni la `nota` de ninguna observación; el
    `texto` es la plantilla con solo los dos periodos como valores."""
    document = _document()
    for item in document["observaciones"]:
        item["nota"] = NOTA
    salida = tmp_path / "site"
    assert _publicar(_curated(tmp_path / "a", document), salida) == 0
    block = _with_interval(salida)

    def strings(value: Any) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, dict):
            return [s for v in value.values() for s in strings(v)]
        if isinstance(value, list):
            return [s for v in value for s in strings(v)]
        return []

    for text in strings(block):
        assert banned_words_in(text) == ()
        assert CADASTRAL_REFERENCE_RE.search(text) is None
        assert PARCEL_LOCATOR_RE.search(text) is None
    assert block["texto"] == DISAPPEARANCE_TEXT.format(
        A=block["visible"]["periodo"], B=block["no_visible"]["periodo"]
    )
    everything = (salida / "candidatos" / f"{INE}.geojson").read_text(encoding="utf-8")
    everything += (salida / "candidatos" / f"{INE}.geojson.procedencia.json").read_text(
        encoding="utf-8"
    )
    assert NOTA not in everything
    assert "revisora-sintetica" not in everything


def test_ca6_la_procedencia_lleva_el_bloque_solo_con_intervalos(tmp_path: Path) -> None:
    """CA6. Dada una publicación con algún intervalo, cuando se escribe el `.procedencia.json`,
    entonces lleva un bloque `desaparicion` con la política, el número de tramos con intervalo y
    que las observaciones son humanas (fichero `curated/candidatos/<ine>/observaciones.json`);
    sin intervalos, no lleva el bloque."""
    salida = tmp_path / "con"
    assert _publicar(_curated(tmp_path / "a"), salida) == 0
    procedencia = json.loads(
        (salida / "candidatos" / f"{INE}.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    assert procedencia["desaparicion"] == {
        "politica": "intervalo_desaparicion v1",
        "tramos_con_intervalo": 1,
        "observaciones": f"a mano, en curated/candidatos/{INE}/observaciones.json",
    }
    sin = tmp_path / "sin"
    assert _publicar(_curated(tmp_path / "b", None), sin) == 0
    sin_procedencia = json.loads(
        (sin / "candidatos" / f"{INE}.geojson.procedencia.json").read_text(encoding="utf-8")
    )
    assert "desaparicion" not in sin_procedencia


def test_ca7_el_kit_de_campo_admite_el_bloque_sin_cambiar(tmp_path: Path) -> None:
    """CA7. Dado un `site/datos/candidatos/<ine>.geojson` con `desaparicion`, cuando se ejecuta
    `publicar-kit-campo`, entonces no falla y el GPX/KML no cambia respecto al mismo fichero sin
    el bloque."""
    con = tmp_path / "con"
    sin = tmp_path / "sin"
    assert _publicar(_curated(tmp_path / "a"), con) == 0
    assert _publicar(_curated(tmp_path / "b", None), sin) == 0
    assert "desaparicion" in (con / "candidatos" / f"{INE}.geojson").read_text(encoding="utf-8")
    for carpeta in (con, sin):
        parsed = main._build_parser().parse_args(
            [
                "publicar-kit-campo",
                "--municipio",
                INE,
                "--entrada",
                str(carpeta),
                "--salida",
                str(carpeta),
            ]
        )
        assert parsed.func(parsed) == 0
    for name in ("tramos.gpx", "tramos.kml"):
        assert (con / "kit" / INE / name).read_bytes() == (sin / "kit" / INE / name).read_bytes()


def test_ca8_imprime_cuantos_tramos_llevan_intervalo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. `publicar-candidatos` imprime cuántos tramos publicados llevan intervalo.
    `CLAUDE.md` documenta que `publicar-candidatos` lee `observaciones.json`. `lint-imports`,
    `uv run mypy` y `ruff check .` en verde."""
    assert _publicar(_curated(tmp_path / "a"), tmp_path / "site") == 0
    assert "1 con intervalo de desaparición" in capsys.readouterr().out
    assert _publicar(_curated(tmp_path / "b", None), tmp_path / "otro") == 0
    assert "0 con intervalo de desaparición" in capsys.readouterr().out
    claude = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    start = claude.index("uv run python -m parcel_intel.cli.main publicar-candidatos")
    assert "observaciones.json" in claude[start - 4000 : start + 1000]
    assert publicar.INE == INE
