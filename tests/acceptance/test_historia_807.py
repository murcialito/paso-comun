"""Aceptación de la historia #807 — BOCM histórico 1983–2008 como fuente interna registrada
(ADR 0141). Todo sintético: PDF generado en el test, HTML inventado, slugs inventados."""

import json
import re
import sys
from pathlib import Path

import pytest

from parcel_intel.adapters.bocm_historico import site as site_module
from parcel_intel.cli import bocm_historico as cli_module
from parcel_intel.cli import main
from parcel_intel.domain.bocm_historic import (
    FINDINGS_FORMAT,
    HISTORIC_LICENSE,
    HISTORIC_SOURCE,
    bulletin_page_url,
    index_page_url,
)
from tests.bocm_historic_support import (
    TODAY,
    FakeClock,
    FakeNetwork,
    FakeResponse,
    legacy_cache,
    ok,
    pdf_url,
    route_year,
    snapshot,
    synthetic_pdf,
)

pytestmark = pytest.mark.acceptance

ROOT_DIR = Path(__file__).resolve().parents[2]
REGISTRY = ROOT_DIR / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
ROBOTS_SHA = "c56f161d4a30b056c518e637c73c239c5d4651ec57830f2f5e47d27ddf58948e"

# Slugs inventados (año 1901: ningún boletín real del BOCM es de ese año).
A = "bocm-19010105-3"
B = "bocm-19010107-4"
C = "bocm-19010109-supl-1-5"


def _wire(monkeypatch: pytest.MonkeyPatch, network: FakeNetwork) -> None:
    clock = network.clock
    monkeypatch.setattr(cli_module, "_network", lambda: (network, clock.monotonic, clock.sleep))
    monkeypatch.setattr(cli_module, "_today", lambda: TODAY)


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    if argv[0] == "bocm-historico-validar" and "--revisados" not in argv:
        # El validador lee por defecto el `revisados.json` real (#810), que no casa con los
        # hallazgos de estos tests: un fichero inexistente vale como «sin revisados».
        argv = (*argv, "--revisados", "/nonexistent/revisados.json")
    monkeypatch.setattr(sys, "argv", ["parcel_intel.cli.main", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main.main()
    code = exit_info.value.code
    return code if isinstance(code, int) else 1


def _registry_section() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("### BOCM histórico 1983–2008")
    end = text.find("\n### ", start + 10)
    return text[start : end if end != -1 else len(text)]


def test_ca1_registry_documenta_el_canal_bocm_historico() -> None:
    """CA1. Dado `REGISTRY.md`, cuando se lee la sección BOCM, entonces documenta el canal
    «BOCM histórico 1983–2008»: índice por año (`search-number-year`), enlaces de la página de
    cada boletín, variantes de nombre del PDF, `Crawl-delay: 10`, el
    `Disallow: /boletin/CM_Boletin_BOCM/` de `robots.txt` (fecha de lectura, sha256) y la
    decisión del fundador de seguir descargando (ADR 0141), el User-Agent que se usa, cobertura
    real (boletines hechos, ficheros de texto, páginas y fallos vigentes con motivo, tal como los
    da `bocm-historico-estado`), el límite conocido «en el recorrido de 2026-12 las partes
    adicionales de un boletín solo se buscaron en los boletines reintentados», la ubicación de la
    caché y que no se redistribuye. Estado `confirmado`, licencia literal, canales leídos y no
    leídos."""
    section = _registry_section()
    for needle in (
        "search-number-year",
        "página de cada boletín",
        ".PDF",
        "Crawl-delay: 10",
        "Disallow: /boletin/CM_Boletin_BOCM/",
        "2026-12-14",
        ROBOTS_SHA,
        "ADR 0141",
        site_module.USER_AGENT,
        "bocm-historico-estado",
        "boletines hechos",
        "páginas",
        "fallos vigentes",
        "en el recorrido de 2026-12 las partes adicionales de un boletín solo se buscaron en "
        "los boletines reintentados",
        "data/raw/bocm_historico/",
        "no se redistribuye",
        "confirmado",
        HISTORIC_LICENSE,
        "Canales leídos",
        "Canales no leídos",
    ):
        assert needle in section, needle


def test_ca2_pide_solo_lo_que_falta_y_guarda_por_parte(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA2. Dado un año, un índice grabado (fixture HTML sintética) y las páginas de boletín
    grabadas, cuando se ejecuta `bocm-historico --desde A --hasta B` con el getter inyectado,
    entonces pide solo los boletines que faltan en `data/raw/bocm_historico/` (los de
    `recorrido/hechos.txt` y las partes con `.procedencia.json` no se piden), guarda por parte el
    PDF, el texto y su `.procedencia.json` (URL, fecha de descarga, sha256 del PDF, páginas,
    licencia, `redistribucion: interna`, `extractor`), anota el boletín en `hechos.txt` cuando
    todas sus partes están, y una segunda ejecución no hace ninguna petición (índice y páginas
    quedan cacheados)."""
    root = tmp_path / "bocm"
    (root / "recorrido").mkdir(parents=True)
    (root / "recorrido" / "hechos.txt").write_text(f"{A}\n", encoding="utf-8")
    c_first = pdf_url(1901, 1, 9, "00501.pdf")
    c_second = pdf_url(1901, 1, 9, "00501-2.pdf")
    legacy_cache(root, 1901, {C: ["página heredada"]})  # la primera parte de C ya está
    network = FakeNetwork(FakeClock())
    route_year(
        network,
        1901,
        {
            A: [(pdf_url(1901, 1, 5, "00300.pdf"), synthetic_pdf(["no se pide"]))],
            B: [(pdf_url(1901, 1, 7, "00400.PDF"), synthetic_pdf(["uno", "dos"]))],
            C: [(c_first, synthetic_pdf(["no se pide"])), (c_second, synthetic_pdf(["tres"]))],
        },
    )
    _wire(monkeypatch, network)

    assert (
        _run(
            monkeypatch, "bocm-historico", "--raiz", str(root), "--desde", "1901", "--hasta", "1901"
        )
        == 0
    )

    urls = network.urls()
    assert bulletin_page_url(A) not in urls
    assert pdf_url(1901, 1, 5, "00300.pdf") not in urls
    assert c_first not in urls
    assert pdf_url(1901, 1, 7, "00400.PDF") in urls and c_second in urls
    provenance = json.loads(
        (root / "texto" / "1901" / f"{B}.procedencia.json").read_text(encoding="utf-8")
    )
    assert provenance["url"] == pdf_url(1901, 1, 7, "00400.PDF")
    assert provenance["fecha_descarga"] == TODAY.isoformat()
    assert re.fullmatch(r"[0-9a-f]{64}", provenance["sha256_pdf"])
    assert provenance["paginas"] == 2
    assert provenance["licencia"] == HISTORIC_LICENSE
    assert provenance["redistribucion"] == "interna"
    assert provenance["extractor"].startswith("pypdf ")
    assert (root / "pdf" / "1901" / f"{B}.pdf").is_file()
    assert (root / "texto" / "1901" / f"{C}-p1.procedencia.json").is_file()
    done = (root / "recorrido" / "hechos.txt").read_text(encoding="utf-8").split()
    assert done == [A, B, C]

    before = len(network.calls)
    assert (
        _run(
            monkeypatch, "bocm-historico", "--raiz", str(root), "--desde", "1901", "--hasta", "1901"
        )
        == 0
    )
    assert len(network.calls) == before


def test_ca3_fallos_por_parte_el_lote_sigue_y_reintentar(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA3. Dado un boletín con PDF ilegible, con 404 en todos los nombres, o una parte que
    falla y otra que no, cuando se recorre, entonces la parte fallida queda en
    `recorrido/fallos.txt` con motivo, el lote sigue, el boletín no entra en `hechos.txt` y el
    comando sale con 1; `--reintentar` vuelve a pedir solo las partes con fallo vigente, sin
    repetir las ya leídas."""
    root = tmp_path / "bocm"
    good = pdf_url(1901, 1, 9, "00501.pdf")
    broken = pdf_url(1901, 1, 9, "00501-2.pdf")
    network = FakeNetwork(FakeClock())
    route_year(
        network,
        1901,
        {
            A: [(pdf_url(1901, 1, 5, "00300.pdf"), b"%PDF-1.4 basura")],
            C: [(good, synthetic_pdf(["leída"])), (broken, None)],
        },
    )
    # B no trae enlaces en su página: se prueban los nombres adivinados y todos dan 404.
    network.routes[index_page_url(1901, 0)] = ok(
        f'<a href="/boletin/{A}">a</a><a href="/boletin/{B}">b</a><a href="/boletin/{C}">c</a>'
    )
    network.routes[bulletin_page_url(B)] = ok("<html>sin enlaces</html>")
    _wire(monkeypatch, network)

    args = ("bocm-historico", "--raiz", str(root), "--desde", "1901", "--hasta", "1901")
    assert _run(monkeypatch, *args) == 1

    failures = (root / "recorrido" / "fallos.txt").read_text(encoding="utf-8").splitlines()
    by_part = {line.split("\t")[0]: line.split("\t")[2] for line in failures}
    assert by_part[A].startswith("pdf_ilegible")
    assert by_part[B].startswith("no_encontrado")
    assert by_part[f"{C}-p1"].startswith("no_encontrado")
    assert C not in by_part
    assert (root / "texto" / "1901" / f"{C}.procedencia.json").is_file()
    assert not (root / "recorrido" / "hechos.txt").exists()
    guessed = [u for u in network.urls() if "/1901/01/07/" in u]
    assert len(guessed) == 4  # 004 y 4, .pdf y .PDF

    network.routes[broken] = ok(synthetic_pdf(["ahora sí"]))
    network.calls.clear()
    assert _run(monkeypatch, *args, "--reintentar") == 1  # A y B siguen fallando
    assert good not in network.urls()
    assert broken in network.urls()
    done = (root / "recorrido" / "hechos.txt").read_text(encoding="utf-8").split()
    assert done == [C]


def test_ca4_limitador_unico_y_user_agent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CA4. Dado el reloj, el `sleep` y el getter inyectados, cuando se recorre (incluidos
    reintentos tras error), entonces no hay dos peticiones a `www.bocm.es` a menos de 10 s,
    nunca hay dos a la vez (un único limitador por proceso, sin hilos ni procesos de red) y
    todas llevan el User-Agent fijo del adapter. Sin llamada a red real en los tests."""
    root = tmp_path / "bocm"
    first = pdf_url(1901, 1, 5, "00300.pdf")
    network = FakeNetwork(FakeClock())
    route_year(
        network,
        1901,
        {
            A: [(first, synthetic_pdf(["uno"]))],
            B: [(pdf_url(1901, 1, 7, "00400.pdf"), synthetic_pdf(["dos"]))],
        },
    )
    network.routes[first] = [
        FakeResponse(503, b""),
        ConnectionError("caída"),  # type: ignore[list-item]
        ok(synthetic_pdf(["uno"])),
    ]
    _wire(monkeypatch, network)

    assert (
        _run(
            monkeypatch, "bocm-historico", "--raiz", str(root), "--desde", "1901", "--hasta", "1901"
        )
        == 0
    )

    assert len(network.calls) >= 6
    assert [u for u in network.urls() if u == first] == [first] * 3
    for previous, current in zip(network.calls, network.calls[1:], strict=False):
        assert current[1] - previous[2] >= 10.0
    assert network.max_in_flight == 1
    assert {call[3] for call in network.calls} == {site_module.USER_AGENT}
    assert all(call[0].startswith("https://www.bocm.es/") for call in network.calls)


def test_ca5_caché_heredada_sin_red_y_sin_reescribir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dada una caché con la disposición heredada (`recorrido/hechos.txt`,
    `recorrido/fallos*.txt` con fallos resueltos y sin resolver, `recorrido/coincidencias.jsonl`,
    `texto/<año>/<parte>.txt` + `.procedencia.json` sin `extractor`, `pdf/` vacío), cuando se
    ejecutan `bocm-historico-estado` y `bocm-historico --desde A --hasta B` con un índice que
    solo trae boletines ya hechos, entonces `estado` da por año hechos, textos, páginas y fallos
    vigentes por clase (`no_encontrado`, `pdf_ilegible`, `otro`) sin red, y `bocm-historico` no
    pide ningún PDF ni ninguna página de boletín (solo el índice, si no estaba cacheado) y no
    reescribe nada de lo heredado."""
    root = tmp_path / "bocm"
    legacy_cache(root, 1901, {A: ["a1", "a2"], B: ["b1"], f"{B}-p1": ["b2", "b3", "b4"]})
    log = root / "recorrido"
    log.mkdir(parents=True)
    (log / "hechos.txt").write_text(f"{A}\n{B}\n", encoding="utf-8")
    (log / "coincidencias.jsonl").write_text('{"x": 1}\n', encoding="utf-8")
    (log / "fallos_antes_PDF.txt").write_text(
        f"{A}\tu\t<HTTPError 404: 'Not Found'>\n"  # resuelto: A está hecho
        f"{C}\tu\t<HTTPError 404: 'Not Found'>\n",
        encoding="utf-8",
    )
    (log / "fallos_tras_reintento.txt").write_text(
        "bocm-19010111-6\tu\tPdfReadError('x')\nbocm-19010112-7-p1\tu\tTimeoutError()\n",
        encoding="utf-8",
    )
    legacy = snapshot(root)
    network = FakeNetwork(FakeClock())
    _wire(monkeypatch, network)

    assert (
        _run(
            monkeypatch,
            "bocm-historico-estado",
            "--raiz",
            str(root),
            "--desde",
            "1901",
            "--hasta",
            "1901",
        )
        == 0
    )
    assert network.calls == []
    out = capsys.readouterr().out
    assert (
        "1901: 2 boletines hechos, 3 textos, 6 páginas; fallos vigentes: no_encontrado 1, "
        "pdf_ilegible 1, otro 1"
    ) in out

    network.routes[index_page_url(1901, 0)] = ok(
        f'<a href="/boletin/{A}">a</a><a href="/boletin/{B}">b</a>'
    )
    network.routes[index_page_url(1901, 1)] = ok("<html></html>")
    code = _run(
        monkeypatch, "bocm-historico", "--raiz", str(root), "--desde", "1901", "--hasta", "1901"
    )
    assert code == 1  # quedan fallos vigentes heredados en el rango
    assert network.urls() == [index_page_url(1901, 0), index_page_url(1901, 1)]
    after = snapshot(root)
    assert {k: v for k, v in after.items() if k in legacy} == legacy
    assert all(k.startswith("indice/") for k in set(after) - set(legacy))


def test_ca6_problemas_de_procedencia_por_fichero_y_motivo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un `.procedencia.json` sin una clave obligatoria, con `redistribucion` distinta
    de `interna`, con `paginas` distinto del número de páginas de su `.txt`, o un `.txt` sin
    procedencia, cuando se ejecuta `bocm-historico-estado`, entonces lo señala por fichero y
    motivo (sin repetir valores), sigue con el resto y sale con 1."""
    root = tmp_path / "bocm"
    legacy_cache(root, 1901, {A: ["a"], B: ["b"], C: ["c1", "c2"], "bocm-19010110-9": ["ok"]})
    folder = root / "texto" / "1901"
    raw = json.loads((folder / f"{A}.procedencia.json").read_text(encoding="utf-8"))
    del raw["sha256_pdf"]
    (folder / f"{A}.procedencia.json").write_text(json.dumps(raw), encoding="utf-8")
    raw = json.loads((folder / f"{B}.procedencia.json").read_text(encoding="utf-8"))
    raw["redistribucion"] = "VALOR-SECRETO"
    (folder / f"{B}.procedencia.json").write_text(json.dumps(raw), encoding="utf-8")
    raw = json.loads((folder / f"{C}.procedencia.json").read_text(encoding="utf-8"))
    raw["paginas"] = 7
    (folder / f"{C}.procedencia.json").write_text(json.dumps(raw), encoding="utf-8")
    (folder / "bocm-19010111-10.txt").write_text("huérfano", encoding="utf-8")
    _wire(monkeypatch, FakeNetwork(FakeClock()))

    assert (
        _run(
            monkeypatch,
            "bocm-historico-estado",
            "--raiz",
            str(root),
            "--desde",
            "1901",
            "--hasta",
            "1901",
        )
        == 1
    )
    captured = capsys.readouterr()
    err = captured.err
    assert f"texto/1901/{A}.procedencia.json: falta la clave sha256_pdf" in err
    assert f"texto/1901/{B}.procedencia.json: redistribucion distinta de interna" in err
    assert f"texto/1901/{C}.procedencia.json: paginas no coincide" in err
    assert "texto/1901/bocm-19010111-10.txt: texto sin procedencia" in err
    assert "VALOR-SECRETO" not in captured.err + captured.out
    assert "1901:" in captured.out  # sigue con el resto


def test_ca7_criba_sin_texto_determinista_y_con_partes_leidas(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA7. Dado el texto cacheado, cuando se ejecuta `bocm-historico-criba [--municipio INE
    ...]`, entonces escribe en `data/derived/bocm_historico/candidatas.jsonl` las páginas con
    término de vía pecuaria y (municipio o acto), una línea por página con parte, página, URL del
    PDF de su procedencia, códigos INE y etiquetas de las listas cerradas, **sin copiar texto**;
    dos ejecuciones dan el mismo fichero byte a byte, sin red. Un boletín con una parte fallida
    aporta las páginas de sus partes leídas."""
    root = tmp_path / "bocm"
    marker = "Frase inventada número siete"
    legacy_cache(
        root,
        1901,
        {
            A: [f"{marker}: la Cañada de prueba en Chinchón", "sin nada", "vereda sola"],
            C: ["Deslinde de la vía pecuaria inventada"],  # C-p1 falló: C aporta lo leído
        },
    )
    (root / "recorrido").mkdir()
    (root / "recorrido" / "fallos.txt").write_text(f"{C}-p1\tu\t404\n", encoding="utf-8")
    network = FakeNetwork(FakeClock())
    _wire(monkeypatch, network)
    monkeypatch.chdir(tmp_path)
    out = Path("data/derived/bocm_historico/candidatas.jsonl")

    args = ("bocm-historico-criba", "--raiz", str(root), "--desde", "1901", "--hasta", "1901")
    assert _run(monkeypatch, *args) == 0
    first = out.read_bytes()
    assert _run(monkeypatch, *args) == 0
    assert out.read_bytes() == first
    assert network.calls == []
    lines = [json.loads(line) for line in first.decode("utf-8").splitlines()]
    assert [(line["parte"], line["pagina"]) for line in lines] == [(A, 1), (C, 1)]
    assert lines[0]["municipios"] == ["28052"]
    assert lines[0]["terminos_via"] == ["canada"]
    assert lines[1]["terminos_acto"] == ["deslinde"]
    assert lines[0]["url"].startswith("https://www.bocm.es/boletin/CM_Boletin_BOCM/")
    assert set(lines[0]) == {
        "parte",
        "pagina",
        "url",
        "municipios",
        "terminos_via",
        "terminos_acto",
    }
    assert marker.encode("utf-8") not in first and b"prueba" not in first

    assert _run(monkeypatch, *args, "--municipio", "28043") == 0
    filtered = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(line["parte"], line["municipios"]) for line in filtered] == [(C, [])]


def _findings_file(path: Path, findings: list[dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "formato": FINDINGS_FORMAT,
                "fuente": HISTORIC_SOURCE,
                "licencia": HISTORIC_LICENSE,
                "hallazgos": findings,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def _finding(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "bh-001",
        "boletin": A,
        "pagina": 1,
        "url": f"https://www.bocm.es/boletin/CM_Boletin_BOCM/1901/01/01/{A}.pdf",
        "ine": "28043",
        "acto": "amojonamiento",
        "via": "Vía inventada de prueba",
        "organismo": "comunidad_madrid",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"id": "x-1"}, "id"),
        ({"ine": "28079"}, "ine"),
        ({"acto": "sentencia"}, "acto"),
        ({"organismo": "particular"}, "organismo"),
        ({"via": None}, "via"),
        ({"via": "V" * 81}, "via"),
        ({"via": "Cordel del propietario"}, "via"),
        ({"via": "Cordel de D. Inventado"}, "via"),
        ({"via": "Vereda 12345678A"}, "via"),
        ({"via": "Vereda de Inventos SL"}, "via"),
        ({"via": "Vereda a@b.es"}, "via"),
        ({"via": "Vereda 1234567VK4713S"}, "via"),
        ({"pagina": 0}, "pagina"),
        ({"url": "https://example.org/x.pdf"}, "url"),
    ],
)
def test_ca8_validador_rechaza_con_posicion_y_campo_sin_valor(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    overrides: dict[str, object],
    field: str,
) -> None:
    """CA8. Dado `curated/bocm_historico/hallazgos.json`, cuando se ejecuta
    `bocm-historico-validar`, entonces cada hallazgo exige claves exactas, `id` único, municipio
    INE del ámbito, parte+página existentes en la caché, `url` igual a la de su procedencia,
    acto de lista cerrada (incluye `informe_sin_vias_clasificadas` y
    `referencia_clasificacion`), nombre de vía (nulo solo en `informe_sin_vias_clasificadas`) y
    organismo de lista cerrada; rechaza texto largo, palabras vetadas, referencias catastrales,
    localizadores, DNI/NIE/NIF, correos y marcas de persona o sociedad; los mensajes dan
    posición y campo, nunca valores. `--solo-formato` valida sin caché (es lo que corre en CI
    sobre el fichero real)."""
    path = _findings_file(
        tmp_path / "hallazgos.json", [_finding(id="bh-000"), _finding(**overrides)]
    )
    assert (
        _run(monkeypatch, "bocm-historico-validar", "--fichero", str(path), "--solo-formato") == 1
    )
    err = capsys.readouterr().err
    assert f"hallazgos[1].{field}" in err
    for value in overrides.values():
        if isinstance(value, str) and len(value) > 3:
            assert value not in err


def test_ca8_validador_cruza_con_la_caché_y_admite_lo_válido(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8 (cruce con la caché, claves exactas, id único y actos admitidos)."""
    root = tmp_path / "bocm"
    legacy_cache(root, 1901, {A: ["p1", "p2"]})
    valid = [
        _finding(),
        _finding(id="bh-002", acto="informe_sin_vias_clasificadas", via=None, ine="28180"),
        _finding(id="bh-003", acto="referencia_clasificacion", organismo="administracion_estado"),
    ]
    path = _findings_file(tmp_path / "ok.json", valid)
    assert (
        _run(
            monkeypatch,
            "bocm-historico-validar",
            "--fichero",
            str(path),
            "--raiz",
            str(root),
            "--desde",
            "1901",
            "--hasta",
            "1901",
        )
        == 0
    )
    assert (
        _run(monkeypatch, "bocm-historico-validar", "--fichero", str(path), "--solo-formato") == 0
    )

    cases = [
        ([_finding(), _finding()], "hallazgos[1].id"),
        ([_finding(pagina=3)], "hallazgos[0].pagina"),
        (
            [_finding(url="https://www.bocm.es/boletin/CM_Boletin_BOCM/1901/01/01/otro.pdf")],
            "hallazgos[0].url",
        ),
        ([_finding(boletin=B)], "hallazgos[0].boletin"),
        ([{**_finding(), "texto": "x"}], "hallazgos[0]: claves no exactas"),
    ]
    capsys.readouterr()
    for findings, expected in cases:
        bad = _findings_file(tmp_path / "bad.json", findings)
        assert (
            _run(
                monkeypatch,
                "bocm-historico-validar",
                "--fichero",
                str(bad),
                "--raiz",
                str(root),
                "--desde",
                "1901",
                "--hasta",
                "1901",
            )
            == 1
        )
        assert expected in capsys.readouterr().err


def test_ca9_no_localizado_nunca_no_existe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. Dado el mismo fichero, cuando un municipio del ámbito no tiene hallazgo de un acto
    de fondo, entonces la salida dice «no localizado en el BOCM 1983–2008 (N boletines leídos,
    M no legibles)», nunca «no existe» ni «no hay»; un test lo comprueba sobre la salida."""
    root = tmp_path / "bocm"
    legacy_cache(root, 1983, {"bocm-19830105-1": ["p"]})
    (root / "recorrido").mkdir()
    (root / "recorrido" / "hechos.txt").write_text(
        "bocm-19830105-1\nbocm-20080105-2\n", encoding="utf-8"
    )
    (root / "recorrido" / "fallos.txt").write_text(
        "bocm-19900517-supl-1-116\tu\tPdfReadError('x')\n", encoding="utf-8"
    )
    url = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1983/01/01/bocm-19830105-1.pdf"
    path = _findings_file(
        tmp_path / "h.json",
        [_finding(boletin="bocm-19830105-1", url=url, acto="clasificacion", ine="28043")],
    )
    assert (
        _run(monkeypatch, "bocm-historico-validar", "--fichero", str(path), "--raiz", str(root))
        == 0
    )
    out = capsys.readouterr().out
    expected = "no localizado en el BOCM 1983–2008 (2 boletines leídos, 1 no legibles)"
    assert f"28013: clasificacion: {expected}" in out
    assert "28043: clasificacion:" not in out
    assert "28043: deslinde: " + expected in out
    assert "no existe" not in out and "no hay" not in out


def test_ca10_fixtures_sintéticas_y_pypdf_confinado() -> None:
    """CA10. Los tests usan fixtures sintéticas (PDF generado en el test, HTML de índice y de
    página inventado, slugs inventados, ninguna línea del BOCM); ningún comando escribe fuera de
    `data/`; el fichero curado solo lo toca una persona (guardia de `curated/**`). `pypdf` solo
    se importa en `adapters/bocm_historico/` (contrato de `import-linter`). [integración]
    opcional, marcado aparte y fuera de CI: un boletín real."""
    pyproject = (ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    assert 'forbidden_modules = ["pypdf"]' in pyproject
    assert 'ignore_imports = ["parcel_intel.adapters.bocm_historico.** -> pypdf"]' in pyproject
    importers = [
        path.relative_to(ROOT_DIR / "src").as_posix()
        for path in (ROOT_DIR / "src").rglob("*.py")
        if re.search(r"^\s*(?:import pypdf|from pypdf)", path.read_text(encoding="utf-8"), re.M)
    ]
    assert importers == ["parcel_intel/adapters/bocm_historico/pdf_reader.py"]
    assert "curated/** @murcialito" in (ROOT_DIR / ".github" / "CODEOWNERS").read_text()
    # Defaults de salida bajo data/, y la criba no admite curated/ ni site/.
    from parcel_intel.adapters.bocm_historico.cache_files import DEFAULT_CACHE_ROOT
    from parcel_intel.adapters.bocm_historico.candidates_files import DEFAULT_CANDIDATES_PATH

    assert DEFAULT_CACHE_ROOT.parts[0] == "data" and DEFAULT_CANDIDATES_PATH.parts[0] == "data"
    fixtures = ROOT_DIR / "tests" / "fixtures" / "bocm_historico"
    for path in fixtures.rglob("*") if fixtures.exists() else []:
        if path.is_file():
            assert "sintétic" in path.read_text(encoding="utf-8")


def test_ca10_criba_rechaza_salida_en_curated_o_site(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA10 (ningún comando escribe fuera de `data/`: la salida de la criba no va a curated/
    ni a site/)."""
    monkeypatch.chdir(tmp_path)
    _wire(monkeypatch, FakeNetwork(FakeClock()))
    for target in ("curated/bocm_historico/x.jsonl", "site/datos/x.jsonl"):
        assert (
            _run(
                monkeypatch,
                "bocm-historico-criba",
                "--raiz",
                str(tmp_path / "r"),
                "--salida",
                target,
            )
            == 1
        )
        assert not Path(target).exists()


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.fuera_de_ci
@pytest.mark.skip(
    reason="Opcional y manual: pide un boletín real al BOCM (ADR 0141). Quitar el skip solo "
    "en local, a mano y con el limitador del adapter."
)
def test_ca10_integracion_un_boletin_real() -> None:
    """CA10 [integración] opcional, marcado aparte y fuera de CI: un boletín real."""
    raise AssertionError("no se ejecuta sin quitar el skip")
