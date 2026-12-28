"""Historia #238: estado del inventario de caminos por municipio en datos y visor (ADR 0144).

Lo del visor (DOM y controlador) se prueba con `tests/site/visor.test.mjs` (prefijo «H238
CAn»), con un documento falso que prohíbe `innerHTML`; lo estático y la tubería de Python, aquí.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import inventory_status as mod
from parcel_intel.domain.inventory_status import (
    FORBIDDEN_PHRASES,
    INVENTORY_TEMPLATES,
    InventoryState,
    MunicipalInventoryStatus,
    compute_inventory_text_hash,
    forbidden_text_problems,
    inventory_text,
)
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation
from tests.site.nodo import SITE, assert_node_tests_pass

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
CURATED = ROOT / "curated" / "inventario" / "estado.json"
OUT_NAMES = ["inventario.json", "inventario.json.procedencia.json"]


def _run(*argv: str) -> int:
    args: argparse.Namespace = cli._build_parser().parse_args(["publicar-inventario", *argv])
    code: int = args.func(args)
    return code


def _write(tmp_path: Path, municipios: list[dict[str, object]]) -> Path:
    path = tmp_path / "estado.json"
    path.write_text(
        json.dumps({"formato": "inventario_caminos@1", "municipios": municipios}),
        encoding="utf-8",
    )
    return path


def _seven(**overrides: Mapping[str, object]) -> list[dict[str, object]]:
    return [
        {"ine": ine, "estado": "sin_localizar", "fecha": "2026-11-25", **overrides.get(ine, {})}
        for ine in HITO_MUNICIPALITY_CODES
    ]


def _assert_fails_without_writing(
    tmp_path: Path, curated: Path, capsys: pytest.CaptureFixture[str], reason: str
) -> None:
    out = tmp_path / "salida"
    assert _run("--ambito", "--curated", str(curated), "--salida", str(out)) == 1
    err = capsys.readouterr().err
    assert reason in err, err
    assert not out.exists() or list(out.iterdir()) == []


def test_ca1_publicar_inventario_escribe_fichero_y_procedencia(tmp_path: Path) -> None:
    """CA1. Dado `curated/inventario/estado.json` con los 7 municipios del ámbito en
    `sin_localizar` y fecha 2026-11-25, cuando se ejecuta `publicar-inventario --ambito`,
    entonces se escribe `site/datos/inventario.json` (con su `.procedencia.json`: fuente, URL del
    fichero curado, fecha y licencia del dato propio, método y marca de los textos) con una
    entrada por municipio (`ine`, `nombre`, `estado`, `fecha`, `enlace` solo si `publicado`,
    `texto`)."""
    curated = json.loads(CURATED.read_text(encoding="utf-8"))
    assert sorted(m["ine"] for m in curated["municipios"]) == sorted(HITO_MUNICIPALITY_CODES)
    assert {(m["estado"], m["fecha"]) for m in curated["municipios"]} == {
        ("sin_localizar", "2026-11-25")
    }
    out = tmp_path / "datos"
    assert _run("--ambito", "--curated", str(CURATED), "--salida", str(out)) == 0
    assert sorted(p.name for p in out.iterdir()) == OUT_NAMES
    document = json.loads((out / "inventario.json").read_text(encoding="utf-8"))
    entries = document["municipios"]
    assert [e["ine"] for e in entries] == sorted(HITO_MUNICIPALITY_CODES)
    for entry in entries:
        assert set(entry) == {"ine", "nombre", "estado", "fecha", "texto"}
        assert entry["estado"] == "sin_localizar" and entry["fecha"] == "2026-11-25"
        assert "25 de noviembre de 2026" in entry["texto"]
    sidecar = json.loads((out / "inventario.json.procedencia.json").read_text(encoding="utf-8"))
    assert sidecar["url"].endswith("/curated/inventario/estado.json")
    assert sidecar["fecha_descarga"] == "2026-11-25"
    assert sidecar["licencia"] == "CC BY 4.0"
    assert sidecar["metodo"] == "inventario_caminos@1"
    assert sidecar["fuente"]
    assert sidecar["validacion_textos"]["sha256"] == compute_inventory_text_hash()
    # Lo publicado en el repo es exactamente lo que da el comando.
    for name in OUT_NAMES:
        assert (SITE / "datos" / name).read_bytes() == (out / name).read_bytes(), name


def test_ca2_publicado_exige_fecha_y_enlace_https(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un municipio `publicado`, cuando se valida, entonces exige fecha válida y un
    enlace `https`; sin alguno de los dos, la validación falla y no se escribe nada."""
    first = HITO_MUNICIPALITY_CODES[0]
    cases = [
        ({"estado": "publicado"}, "enlace"),
        ({"estado": "publicado", "enlace": "http://example.org/i"}, "enlace"),
        (
            {"estado": "publicado", "enlace": "https://example.org/i", "fecha": "2026-13-01"},
            "fecha",
        ),
    ]
    for override, reason in cases:
        curated = _write(tmp_path, _seven(**{first: override}))
        _assert_fails_without_writing(tmp_path, curated, capsys, f"municipio 1: {reason}")
    ok = _write(
        tmp_path, _seven(**{first: {"estado": "publicado", "enlace": "https://example.org/i"}})
    )
    out = tmp_path / "ok"
    assert _run("--ambito", "--curated", str(ok), "--salida", str(out)) == 0
    entry = json.loads((out / "inventario.json").read_text(encoding="utf-8"))["municipios"]
    assert [e.get("enlace") for e in entry if e["ine"] == first] == ["https://example.org/i"]


def test_ca3_solicitado_exige_fecha_y_no_admite_enlace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un municipio `solicitado`, cuando se valida, entonces exige la fecha de
    solicitud y no admite enlace."""
    first = HITO_MUNICIPALITY_CODES[0]
    with_link = _write(
        tmp_path, _seven(**{first: {"estado": "solicitado", "enlace": "https://example.org"}})
    )
    _assert_fails_without_writing(tmp_path, with_link, capsys, "municipio 1: enlace")
    municipios = _seven(**{first: {"estado": "solicitado"}})
    del municipios[0]["fecha"]
    _assert_fails_without_writing(
        tmp_path, _write(tmp_path, municipios), capsys, "municipio 1: falta fecha"
    )
    with pytest.raises(mod.InvalidInventoryStatusError, match="enlace"):
        MunicipalInventoryStatus(first, InventoryState.REQUESTED, date(2026, 12, 1), "https://x")


def test_ca4_rechazos_todo_o_nada_sin_repetir_valores(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un valor de estado fuera de los tres, un municipio duplicado, un código INE fuera
    del ámbito o un campo no previsto (en particular cualquiera de titularidad o referencia
    catastral), cuando se valida, entonces falla con el motivo y no escribe nada (todo o nada,
    sale con 1). El motivo nombra campo y posición («municipio 3: estado») y cuenta las claves
    desconocidas sin nombrarlas; nunca repite un valor del fichero."""
    codes = HITO_MUNICIPALITY_CODES
    bad_state = _seven(**{codes[2]: {"estado": "inexistente"}})
    duplicated = _seven()
    duplicated[1] = dict(duplicated[0])
    outside = _seven()
    outside[3]["ine"] = "28999"
    ownership = _seven(**{codes[0]: {"titular": "Fulano", "referencia_catastral": "x"}})
    cases = [
        (bad_state, "municipio 3: estado", "inexistente"),
        (duplicated, "municipio 2: ine repetido", None),
        (outside, "municipio 4: ine fuera del ámbito", "28999"),
        (ownership, "municipio 1: 2 claves desconocidas", "Fulano"),
    ]
    for municipios, reason, value in cases:
        curated = _write(tmp_path, municipios)
        out = tmp_path / "salida"
        assert _run("--ambito", "--curated", str(curated), "--salida", str(out)) == 1
        err = capsys.readouterr().err
        assert reason in err, err
        if value is not None:
            assert value not in err
        assert "titular" not in err and "referencia_catastral" not in err
        assert not out.exists() or list(out.iterdir()) == []


def test_ca5_textos_de_plantilla_sin_palabras_vetadas() -> None:
    """CA5. Dado cualquier texto público generado, cuando se comprueba, entonces sale de la
    plantilla fija del estado y no contiene palabras de `BANNED_WORDS` ni «no tiene inventario» ni
    «incumpl»."""
    assert set(FORBIDDEN_PHRASES) >= {"no tiene inventario", "incumpl"}
    day = date(2026, 11, 25)
    for state in InventoryState:
        link = "https://example.org/i" if state is InventoryState.PUBLISHED else None
        text = inventory_text(MunicipalInventoryStatus("28043", state, day, link))
        assert text == INVENTORY_TEMPLATES[state].replace("{fecha}", "25 de noviembre de 2026")
        assert not forbidden_text_problems(text)
    published = (SITE / "datos" / "inventario.json").read_text(encoding="utf-8")
    lowered = published.casefold()
    assert not any(word in lowered for word in BANNED_WORDS)
    assert "no tiene inventario" not in lowered and "incumpl" not in lowered
    document = json.loads(published)
    templates = {s.value: INVENTORY_TEMPLATES[s] for s in InventoryState}
    for entry in document["municipios"]:
        pattern = re.escape(templates[entry["estado"]]).replace(
            r"\{fecha\}", r"\d{1,2} de \w+ de \d{4}"
        )
        assert re.fullmatch(pattern, entry["texto"]), entry["ine"]


def test_ca6_visor_muestra_la_seccion_del_municipio(tmp_path: Path) -> None:
    """CA6. Dado el visor con `inventario.json` publicado, cuando se elige un municipio con
    entrada, entonces el bloque del ámbito (`pc-ambito`) muestra el título, el texto del estado y,
    si es `publicado`, el enlace; en la vista de España o en un municipio sin entrada no se
    muestra. Sin el fichero (o con `CONFIG.inventario.publicado` en `false`, o con un fichero que
    no valida), el visor funciona igual, no pide nada que dé 404 y no muestra la sección."""
    assert_node_tests_pass("H238 CA6", tmp_path, minimum=4)
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert html.index('class="pc-ambito"') < html.index('id="ambito-resumen"')
    assert html.index('id="ambito-resumen"') < html.index('id="ambito-inventario"')
    assert re.search(r'<div[^>]*id="ambito-inventario"[^>]*\bhidden\b', html)


def test_ca7_el_indice_no_cambia(tmp_path: Path) -> None:
    """CA7. (Reescrito en diseño.) Dado `site/datos/indice.json`, cuando se publica el
    inventario, entonces el índice no cambia (byte a byte): `inventario.json` es un fichero global
    sin geometría que el visor localiza por `CONFIG.inventario.ruta`, como `vias.json` y
    `cobertura.geojson`. Ninguna capa existente cambia."""
    out = tmp_path / "datos"
    shutil.copytree(SITE / "datos", out)
    before = {
        str(p.relative_to(out)): p.read_bytes()
        for p in out.rglob("*")
        if p.is_file() and not p.name.startswith("inventario.json")
    }
    assert _run("--ambito", "--curated", str(CURATED), "--salida", str(out)) == 0
    after = {
        str(p.relative_to(out)): p.read_bytes()
        for p in out.rglob("*")
        if p.is_file() and not p.name.startswith("inventario.json")
    }
    assert after == before
    assert "inventario" not in (out / "indice.json").read_text(encoding="utf-8")
    config = (SITE / "config.js").read_text(encoding="utf-8")
    assert 'ruta: "datos/inventario.json"' in config


def test_ca8_ambito_incompleto_falla(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. Dado un municipio del ámbito que falta en `estado.json`, cuando se publica, entonces
    falla (no se publica un inventario incompleto)."""
    curated = _write(tmp_path, _seven()[1:])
    _assert_fails_without_writing(tmp_path, curated, capsys, "faltan municipios del ámbito")


def test_ca9_sin_marca_vigente_no_se_publica(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado `INVENTORY_TEXT_VALIDATION` en `None` o con una huella distinta de la de los
    textos vigentes, cuando se ejecuta `publicar-inventario`, entonces sale con 1 («los textos del
    inventario no tienen el visto bueno del fundador») y no escribe nada; con la marca vigente,
    publica. Un test ata `CONFIG.inventario.publicado = true` a que exista
    `site/datos/inventario.json` y a que la marca esté vigente."""
    reason = "los textos del inventario no tienen el visto bueno del fundador"
    stale = TextValidation(date(2026, 12, 15), "https://example.org", "0" * 64)
    for mark in (None, stale):
        monkeypatch.setattr(mod, "INVENTORY_TEXT_VALIDATION", mark)
        _assert_fails_without_writing(tmp_path, CURATED, capsys, reason)
    monkeypatch.undo()
    out = tmp_path / "ok"
    assert _run("--ambito", "--curated", str(CURATED), "--salida", str(out)) == 0
    # El interruptor del visor va atado al fichero publicado y a la marca vigente.
    config = (SITE / "config.js").read_text(encoding="utf-8")
    value = re.search(r"inventario: Object\.freeze\(\{\s*publicado: (true|false),", config)
    assert value is not None
    published = (SITE / "datos" / "inventario.json").is_file()
    switched_on = value.group(1) == "true"
    assert switched_on == (published and mod.inventory_texts_approved())
    mark = mod.INVENTORY_TEXT_VALIDATION
    assert mark is not None and mark.validated_by_founder == date(2026, 12, 15)
    assert mark.validation_url.startswith("https://github.com/murcialito/paso-comun/pull/")


def test_ca10_texto_con_textcontent_y_enlace_seguro(tmp_path: Path) -> None:
    """CA10. Dado el texto de un municipio, cuando se pinta en el visor, entonces se usa tal cual
    con `textContent` (sin `innerHTML`), y el enlace solo se pinta si el estado es `publicado` y la
    URL empieza por `https://`, con `rel="noopener noreferrer"`."""
    assert_node_tests_pass("H238 CA10", tmp_path)
    vista = (SITE / "vista.js").read_text(encoding="utf-8")
    block = vista[vista.index("function ponerInventario") :]
    block = block[: block.index("\n  }\n")]
    assert "innerHTML" not in block
    assert 'enlace.setAttribute("rel", "noopener noreferrer")' in block
