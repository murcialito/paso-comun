"""Historia #632 (hija B de #619): `publicar-capas --capa nomenclator_ngbe` publica los puntos del
NGBE (fuentes, manantiales, pozos y puentes cerca de los trazados) en `site/datos/`.

Los derivados se escriben con el propio escritor de #631 sobre puntos SINTÉTICOS (la etiqueta
«Fuente del Tío Prueba» es inventada). Oráculo «igual que antes» (CA1, última frase): se
comprueba que los bytes de las demás capas no dependen de que exista el derivado del NGBE.
"""

import contextlib
import io
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

import pytest

from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.adapters.road_layer_files.named_place_writer import GeoJsonNamedPlaceLayerWriter
from parcel_intel.application.build_municipal_named_place_layers import (
    BuildMunicipalNamedPlaceLayersUseCase,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import named_place
from parcel_intel.domain.kit_campo import KIT_LAYER_IDS
from parcel_intel.domain.named_place import (
    NAMED_PLACE_ATTRIBUTION,
    NAMED_PLACE_CARD,
    NAMED_PLACE_TEXT_VALIDATION,
    compute_named_place_text_hash,
    named_place_text_fingerprint,
)
from parcel_intel.domain.public_card import TextValidation
from tests.fixtures.published_layers import write_real_derived_layers
from tests.named_place_support import (
    INE,
    TRAIL_Y,
    FakeBoundaries,
    FakeNamedPlaces,
    both_layers,
    ngbe_provenance,
    record,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
LAYER: Final = "nomenclator_ngbe"
LABEL: Final = "Fuente del Tío Prueba"
SENTINEL: Final = "valor-secreto-rechazado"
HINT: Final = "regenera la capa con nomenclator-ngbe-municipios --sin-red"
# Copiado del comentario del fundador (#619, 2026-12-05), no de la constante del dominio.
APPROVED_CARD: Final = (
    "Lugares con nombre del Nomenclátor Geográfico Básico del IGN. Es un topónimo: no prueba "
    "que el punto exista hoy ni que se pueda acceder a él. No modifica la confianza de ningún "
    "indicio."
)
ATTRIBUTION: Final = "Obra derivada de NGBE Continua CC-BY 4.0 ign.es"
FEATURE_PROPERTIES: Final = {"subtipo", "fecha_dato", "ficha"}
COLLECTION_PROPERTIES: Final = {
    "capa",
    "municipio",
    "nombre_municipio",
    "atribucion",
    "aviso",
    "metodo",
    "procedencia",
}


def _run(argv: list[str]) -> int:
    old = sys.argv
    sys.argv = ["parcel_intel.cli.main", *argv]
    try:
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    finally:
        sys.argv = old
    code = exit_info.value.code
    assert isinstance(code, int)
    return code


def _publish(entrada: Path, salida: Path, *args: str) -> int:
    return _run(["publicar-capas", "--entrada", str(entrada), "--salida", str(salida), *args])


def _publish_ngbe(entrada: Path, salida: Path, *extra: str) -> int:
    return _publish(entrada, salida, "--capa", LAYER, "--municipio", INE, *extra)


def _load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _write_derived(directory: Path, labels: tuple[str, ...] = (LABEL, "Pozo Seco")) -> None:
    records = [
        record(str(2119007 + i), label, 469500.0 + 10 * i, TRAIL_Y + 12.34)
        for i, label in enumerate(labels)
    ]
    use_case = BuildMunicipalNamedPlaceLayersUseCase(
        FakeBoundaries(),
        FakeNamedPlaces(records, number_matched=len(records), provenance=ngbe_provenance()),
        both_layers(),
    )
    GeoJsonNamedPlaceLayerWriter(directory).write(use_case.execute([INE])[0])


def _edit(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    document = _load(path)
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("derivadas")
    _write_derived(base / LAYER)
    return base


@pytest.fixture(scope="module")
def published(derived: Path, tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, str]:
    salida = tmp_path_factory.mktemp("salida") / "datos"
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        assert _publish_ngbe(derived, salida) == 0
    return salida, out.getvalue(), err.getvalue()


def test_ca1_publica_la_capa_con_su_procedencia_y_el_indice(
    published: tuple[Path, str, str],
) -> None:
    """Dado el derivado de un municipio, cuando se publica con `publicar-capas --capa
    nomenclator_ngbe`, entonces escribe `site/datos/nomenclator_ngbe/<ine>.geojson` (EPSG:4326,
    `Point`, 6 decimales) con `id` = id del NGBE y propiedades solo `subtipo`, `fecha_dato` y
    `ficha`; colección con `capa`, `municipio`, `nombre_municipio`, `atribucion`, `aviso` y
    `procedencia`. Su `.procedencia.json` lleva fuente, URL, fecha de descarga, licencia,
    atribución, `ficha` y `filtro`, y hay entrada en el índice."""
    salida, _, _ = published
    document = _load(salida / LAYER / f"{INE}.geojson")
    assert set(document["properties"]) == COLLECTION_PROPERTIES
    assert document["properties"]["capa"] == LAYER
    assert document["properties"]["atribucion"] == ATTRIBUTION
    assert [f["id"] for f in document["features"]] == ["2119007", "2119008"]
    expected = to_lonlat(((469500.0, TRAIL_Y + 12.34),))[0]
    for feature in document["features"]:
        assert set(feature["properties"]) == FEATURE_PROPERTIES
        assert feature["properties"]["ficha"] == NAMED_PLACE_CARD
        assert feature["properties"]["subtipo"] in {"fuente", "pozo"}
        assert feature["geometry"]["type"] == "Point"
        lon, lat = feature["geometry"]["coordinates"]
        assert round(lon, 6) == lon and round(lat, 6) == lat
        assert -4.0 < lon < -3.0 and 39.8 < lat < 40.4
    assert document["features"][0]["geometry"]["coordinates"] == expected

    sidecar = _load(salida / LAYER / f"{INE}.geojson.procedencia.json")
    for key in ("fuente", "url", "fecha_descarga", "licencia", "atribucion", "ficha", "filtro"):
        assert sidecar[key]
    assert sidecar["atribucion"] == ATTRIBUTION
    flt = sidecar["filtro"]
    assert set(flt) == {"metodo", "clases", "palabras", "umbral_m", "umbral_validado", "capas"}
    assert flt["umbral_validado"] is False and flt["umbral_m"] == 200.0
    assert flt["capas"] == ["vias_pecuarias", "camino_actual"]

    index = _load(salida / "indice.json")
    (municipality,) = index["municipios"]
    assert municipality["capas"][LAYER] == f"{LAYER}/{INE}.geojson"


def test_ca1_sin_capa_y_para_las_demas_capas_la_salida_no_cambia(
    derived: Path, tmp_path: Path
) -> None:
    """Sin `--capa` explícito, y para las demás capas, la salida no cambia ni un byte."""
    entrada = tmp_path / "derived"
    write_real_derived_layers(entrada, tmp_path / "raw")
    sin = tmp_path / "sin"
    assert _publish(entrada, sin, "--ambito") == 0
    shutil.copytree(derived / LAYER, entrada / LAYER)
    con = tmp_path / "con"
    assert _publish(entrada, con, "--ambito") == 0
    assert not (con / LAYER).exists()
    assert _snapshot(con) == _snapshot(sin)


def test_ca2_derivado_vacio_sale_capa_vacia_sin_fallar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un municipio con derivado vacío, cuando se publica, entonces sale «capa vacía, no se
    publica» sin fallar."""
    entrada = tmp_path / "derived"
    _write_derived(entrada / LAYER, labels=())
    salida = tmp_path / "datos"
    assert _publish_ngbe(entrada, salida) == 0
    assert f"capa vacía, no se publica: {LAYER} {INE}" in capsys.readouterr().out
    assert _snapshot(salida) == {}


def _set(path: tuple[str, ...], value: Any) -> Callable[[dict[str, Any]], None]:
    def change(document: dict[str, Any]) -> None:
        target: Any = document
        for key in path[:-1]:
            target = target[int(key)] if isinstance(target, list) else target[key]
        last = path[-1]
        if isinstance(target, list):
            target[int(last)] = value
        else:
            target[last] = value

    return change


CORRUPT_CASES: dict[str, Callable[[dict[str, Any]], None]] = {
    "clave_de_mas_en_la_coleccion": _set(("properties", "propietario"), SENTINEL),
    "clave_de_mas_en_una_feature": _set(("features", "0", "properties", "etiqueta"), SENTINEL),
    "otro_municipio": _set(("properties", "municipio"), "28013"),
    "otro_metodo": _set(("properties", "metodo"), SENTINEL),
    "licencia_no_confirmada": _set(("properties", "procedencia", "licencia"), SENTINEL),
    "no_redistribuible": _set(("properties", "procedencia", "redistribucion"), "solo_uso_interno"),
}


@pytest.mark.parametrize("case", sorted(CORRUPT_CASES))
def test_ca2_derivado_no_valido_sale_con_1_sin_escribir(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un derivado corrupto, con una clave de más, de otro municipio, de otro `metodo` o
    con licencia o redistribución no confirmadas, entonces sale con 1, nombra capa y municipio
    con la pista `regenera la capa con nomenclator-ngbe-municipios --sin-red`, no repite el
    valor y no escribe nada (todo o nada, también para las otras capas pedidas)."""
    entrada = tmp_path / "derived"
    write_real_derived_layers(entrada, tmp_path / "raw")
    _write_derived(entrada / LAYER)
    _edit(entrada / LAYER / f"{INE}.geojson", CORRUPT_CASES[case])
    salida = tmp_path / "datos"
    assert (
        _publish(entrada, salida, "--capa", "vias_pecuarias", "--capa", LAYER, "--municipio", INE)
        == 1
    )
    err = capsys.readouterr().err
    assert LAYER in err and HINT in err
    assert INE in err
    assert SENTINEL not in err
    assert _snapshot(salida) == {}


def test_ca2_derivado_ausente_y_json_ilegible(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un derivado ausente o corrupto (JSON ilegible), entonces sale con 1 con la pista."""
    entrada = tmp_path / "derived"
    salida = tmp_path / "datos"
    assert _publish_ngbe(entrada, salida) == 1
    err = capsys.readouterr().err
    assert f"ERROR {LAYER} {INE}: sin capa" in err and HINT in err
    (entrada / LAYER).mkdir(parents=True)
    (entrada / LAYER / f"{INE}.geojson").write_text("{no es json", encoding="utf-8")
    assert _publish_ngbe(entrada, salida) == 1
    assert HINT in capsys.readouterr().err
    assert _snapshot(salida) == {}


def test_ca3_sin_marca_vigente_sale_con_1_antes_de_leer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado `NAMED_PLACE_TEXT_VALIDATION` con una huella que no es la de
    `named_place_text_fingerprint()`, cuando se pide `--capa nomenclator_ngbe`, entonces sale
    con 1 antes de leer ningún derivado y el mensaje da la huella calculada."""
    bad = TextValidation(
        validated_by_founder=NAMED_PLACE_TEXT_VALIDATION.validated_by_founder,
        validation_url=NAMED_PLACE_TEXT_VALIDATION.validation_url,
        text_hash="0" * 64,
    )
    monkeypatch.setattr(named_place, "NAMED_PLACE_TEXT_VALIDATION", bad)
    entrada = tmp_path / "derived"  # sin derivado: si se leyera, diría «sin capa»
    salida = tmp_path / "datos"
    assert _publish_ngbe(entrada, salida) == 1
    err = capsys.readouterr().err
    assert compute_named_place_text_hash() in err
    assert "sin capa" not in err
    assert _snapshot(salida) == {}


def test_ca3_con_la_marca_vigente_publica_y_la_ficha_es_el_texto_aprobado(
    published: tuple[Path, str, str],
) -> None:
    """Con la marca vigente (fecha 2026-12-05 y la URL del comentario del fundador) publica.
    Un test fija que `NAMED_PLACE_CARD` es exactamente el texto aprobado."""
    assert NAMED_PLACE_CARD == APPROVED_CARD
    assert named_place_text_fingerprint() == f"FICHA|{APPROVED_CARD}"
    mark = NAMED_PLACE_TEXT_VALIDATION
    assert (mark.validated_by_founder.isoformat(), mark.validation_url) == (
        "2026-12-05",
        "https://github.com/murcialito/paso-comun/issues/619#issuecomment-7445101368",
    )
    assert mark.text_hash == compute_named_place_text_hash()
    assert named_place.named_place_texts_approved()
    salida, _, _ = published
    assert (salida / LAYER / f"{INE}.geojson").is_file()


def test_ca4_ninguna_salida_lleva_la_etiqueta_ni_titularidad(
    published: tuple[Path, str, str],
) -> None:
    """Dada cualquier salida publicada de la capa (geojson, sidecar e índice), entonces no
    contiene referencias catastrales, titularidad ni la `etiqueta` de ningún lugar; esa cadena
    tampoco sale por stdout/stderr."""
    salida, out, err = published
    text = "".join(p.read_text(encoding="utf-8") for p in sorted(salida.rglob("*")) if p.is_file())
    for forbidden in (LABEL, "Tío", "Prueba", "Pozo Seco", "propietario", "titular", "catastral"):
        assert forbidden not in text
        assert forbidden not in out and forbidden not in err
    assert not {p.name for p in salida.rglob("*") if p.suffix == ".json"} - {
        f"{INE}.geojson.procedencia.json",
        "indice.json",
        "indice.json.procedencia.json",
    }


def test_ca4_el_kit_de_campo_no_la_lee_ni_la_exporta(derived: Path, tmp_path: Path) -> None:
    """`publicar-kit-campo` y `publicar-kit-campo-qfield` ni la leen ni la exportan: con
    `site/datos/nomenclator_ngbe/` presente el kit sale igual byte a byte y `KIT_LAYER_IDS` no la
    incluye."""
    assert LAYER not in KIT_LAYER_IDS
    entrada = tmp_path / "derived"
    write_real_derived_layers(entrada, tmp_path / "raw")
    sin = tmp_path / "sin" / "datos"
    assert _publish(entrada, sin, "--ambito") == 0
    con = tmp_path / "con" / "datos"
    shutil.copytree(sin, con)
    shutil.copytree(derived / LAYER, entrada / LAYER)
    assert _publish_ngbe(entrada, con) == 0
    assert (con / LAYER / f"{INE}.geojson").is_file()
    for datos in (sin, con):
        for command in ("publicar-kit-campo", "publicar-kit-campo-qfield"):
            argv = [command, "--municipio", INE, "--entrada", str(datos), "--salida", str(datos)]
            assert _run(argv) == 0
    kit_sin, kit_con = _snapshot(sin / "kit"), _snapshot(con / "kit")
    assert kit_sin and kit_sin == kit_con
    assert all(LAYER.encode() not in blob for blob in kit_con.values())


def test_ca5_notice_y_claude_md() -> None:
    """Dado `NOTICE`, cuando termina la historia, entonces recoge literalmente
    `NAMED_PLACE_ATTRIBUTION` con la fuente y la licencia; `CLAUDE.md` documenta
    `--capa nomenclator_ngbe`."""
    assert NAMED_PLACE_ATTRIBUTION == ATTRIBUTION
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    title = "### IGN/CNIG — Nomenclátor Geográfico Básico (NGBE)"
    assert title in notice
    section = notice.split(title)[1].split("\n### ")[0]
    assert f"`{ATTRIBUTION}`" in section
    assert "CC BY 4.0" in section
    assert "https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf" in section
    claude = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "publicar-capas --capa nomenclator_ngbe" in claude
