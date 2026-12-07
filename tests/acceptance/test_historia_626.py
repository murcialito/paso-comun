"""Historia #626: Fototeca CNIG — licencia, selección del fotograma y recorte por WMS de los
candidatos aprobados (hija A de #621).

Entradas SINTÉTICAS para el flujo (la fixture de #168 con su candidato `aprobado` y una huella
GML sintetizada alrededor de su tramo) y REALES grabadas para la licencia, el GML de huellas de
Colmenar y la `ServiceException` del WMS. Los tests `integration` + `red` llaman en vivo al
servicio público.
"""

import hashlib
import io
import json
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pyproj import Transformer

from parcel_intel.adapters.fototeca_cnig.footprints import (
    FototecaFootprintAdapter,
    parse_footprints,
)
from parcel_intel.adapters.fototeca_cnig.window import FototecaFrameWindowAdapter
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.cli import main
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHTS,
    InvalidFrameUrlError,
    frame_window,
    select_frame,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.ports.errors import FrameNotServedError
from tests.fixtures.candidatos_revision import generar

pytestmark = pytest.mark.acceptance

REAL_BUILD = main.build_historic_frames_use_case

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures" / "fototeca_cnig"
REGISTRY = (REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(encoding="utf-8")
CANDIDATE = generar.candidates()["aprobado"]
INE = generar.INE
INTER = FRAME_FLIGHTS["interministerial"]
NACIONAL = FRAME_FLIGHTS["nacional"]
TO_WGS84 = Transformer.from_crs(25830, 4326, always_xy=True)
UA = {"User-Agent": "paso-comun-verificacion/0.1"}
CSW = (
    "https://www.idee.es/csw-inspire-idee/srv/spa/csw?SERVICE=CSW&version=2.0.2"
    "&request=GetRecordById&outputSchema=http://www.isotc211.org/2005/gmd&ElementSetName=full&ID="
)
WMS = "https://wms-fototeca.idee.es/fototeca"
SERVER_ROOT = "/var/www/apps/fototeca/data"
SPIKE = {
    "interministerial": (
        "A-0004_0606_00D_0004.ecw",
        "Vuelo_interministerial",
        (461244, 4437344),
    ),
    "nacional": ("A-0005_0606_00K_0002_cog.tif", "Vuelo_Nacional", (458750, 4439750)),
}


# ---------------------------------------------------------------------------------------
# CA1. Licencia primero
# ---------------------------------------------------------------------------------------

_NS = {
    "gmd": "http://www.isotc211.org/2005/gmd",
    "gmx": "http://www.isotc211.org/2005/gmx",
    "xlink": "http://www.w3.org/1999/xlink",
}


def _anchors(root: ET.Element) -> list[tuple[str, str]]:
    """(href, texto) de cada `gmx:Anchor` bajo `gmd:otherConstraints` de `useConstraints`."""
    found: list[tuple[str, str]] = []
    for constraints in root.iter(f"{{{_NS['gmd']}}}MD_LegalConstraints"):
        if constraints.find("gmd:useConstraints", _NS) is None:
            continue
        for anchor in constraints.findall("gmd:otherConstraints/gmx:Anchor", _NS):
            found.append((anchor.get(f"{{{_NS['xlink']}}}href") or "", (anchor.text or "").strip()))
    return found


def test_ca1_licencia_primero_en_los_extractos_grabados() -> None:
    """Dados los metadatos ISO de los dos vuelos, el GetCapabilities del WMS y el aviso legal
    del IGN, cuando se leen, entonces REGISTRY.md anota los literales y la licencia pasa de
    `asumido` a `confirmado`; el test comprueba que la licencia de cada vuelo es CC BY 4.0."""
    nacional = _anchors(ET.parse(FIXTURES / "iso_nacional_extracto.xml").getroot())
    assert (
        "https://creativecommons.org/licenses/by/4.0/",
        "VueloNacional 1981-1986 CC-BY 4.0 ign.es",
    ) in nacional
    assert any(text == "No se aplican condiciones de acceso y uso." for _h, text in nacional)
    inter = _anchors(ET.parse(FIXTURES / "iso_interministerial_extracto.xml").getroot())
    assert inter == [
        (
            "https://creativecommons.org/licenses/by/4.0/",
            "https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf",
        )
    ]
    assert "<AccessConstraints>CC BY 4.0 scne.es</AccessConstraints>" in (
        FIXTURES / "wms_licencia.xml"
    ).read_text(encoding="utf-8")
    conditions = (FIXTURES / "condiciones_licencia_ign_extracto.txt").read_text(encoding="utf-8")
    assert "licencia CC-BY 4.0" in conditions and "Orden FOM/2807/2015" in conditions
    section = REGISTRY.split("## Fototeca Digital del CNIG", 1)[1].split("\n## ", 1)[0]
    for literal in (
        "VueloNacional 1981-1986 CC-BY 4.0 ign.es",
        "No se aplican condiciones de acceso y uso.",
        "CC BY 4.0 scne.es",
        "Condiciones_licenciaUso_IGN.pdf",
        "Licencia — `confirmado`",
    ):
        assert literal in section


@pytest.mark.integration
@pytest.mark.red
def test_ca1_licencia_primero_en_vivo() -> None:
    """Lo mismo contra el CSW de idee.es y el GetCapabilities reales."""
    import requests

    for ident, expected in (
        ("spaignVueloInterministerial", "Condiciones_licenciaUso_IGN.pdf"),
        ("spaignVueloNacional", "VueloNacional 1981-1986 CC-BY 4.0 ign.es"),
    ):
        body = requests.get(CSW + ident, headers=UA, timeout=60).text
        assert "https://creativecommons.org/licenses/by/4.0/" in body
        assert expected in body
    caps = requests.get(
        WMS,
        params={"SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.3.0"},
        headers=UA,
        timeout=60,
    ).text
    assert "<AccessConstraints>CC BY 4.0 scne.es</AccessConstraints>" in caps


# ---------------------------------------------------------------------------------------
# CA2. Spike documentado
# ---------------------------------------------------------------------------------------


def test_ca2_registry_anota_la_peticion_exacta_y_lo_medido() -> None:
    """Dado un fotograma de cada vuelo, cuando se pide un `GetMap` con `IMAGEN` en EPSG:25830,
    entonces REGISTRY.md anota la petición exacta, el tipo de respuesta, la resolución pedida
    y si el servicio acepta 3.072 × 3.072 px; también lo medido por el arquitecto, y la
    respuesta de error con una ruta mala está grabada como fixture."""
    section = REGISTRY.split("## Fototeca Digital del CNIG", 1)[1].split("\n## ", 1)[0]
    for needle in (
        "A-0004_0606_00D_0004",
        "A-0005_0606_00K_0002",
        "IMAGEN=/var/www/apps/fototeca/data",
        "imageninterministerial_1973_86",
        "imagennacional_1980_86",
        "image/png",
        "0,5 m/px",
        "3.072 × 3.072",
        "BigTIFF",
        "17.520 × 16.298",
        "OrthoVista",
        "NUTM30",
        "0,27 m",
        "getmap_service_exception.xml",
    ):
        assert needle in section, needle
    exception = (FIXTURES / "getmap_service_exception.xml").read_text(encoding="utf-8")
    assert "<ServiceException>" in exception and "Unable to access file" in exception


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.parametrize("flight_id", ["interministerial", "nacional"])
def test_ca2_getmap_en_vivo_con_imagen_en_25830(flight_id: str, tmp_path: Path) -> None:
    """Lo mismo contra el WMS real: `image/png`, 0,5 m/px, sin píxeles transparentes."""
    from parcel_intel.adapters.fototeca_cnig import client

    name, folder, (x, y) = SPIKE[flight_id]
    flight = FRAME_FLIGHTS[flight_id]  # type: ignore[index]
    side = 3072 if flight_id == "interministerial" else 1024  # 3.072 px solo en uno: pesa 10 MB
    metres = side // 2
    window = OrthophotoWindow(x, y, x + metres, y + metres, 25830, side, side)
    url = f"http://ftpcdd.cnig.es/Vuelos_Historicos/{folder}/HUSO_30/{name}"
    footprint = next(
        f
        for f in FototecaFootprintAdapter(
            CachedRawFetcher(client.default_http_getter, tmp_path, date.today, offline=False)
        ).footprints_at(flight, (x + 100.0, y + 100.0))
        if f.download_url == url
    )
    crop = FototecaFrameWindowAdapter(
        CachedRawFetcher(client.default_http_getter, tmp_path, date.today)
    ).frame_window(flight, footprint, window)
    with Image.open(io.BytesIO(crop.content)) as image:
        assert image.size == (side, side) and image.format == "PNG"
    assert crop.provenance.license == "CC BY 4.0 scne.es"


# ---------------------------------------------------------------------------------------
# Entradas sintéticas del flujo
# ---------------------------------------------------------------------------------------


def _png(alpha: int = 255, size: int = 8) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", (size, size), (110, 110, 110, alpha)).save(buffer, format="PNG")
    return buffer.getvalue()


def _gml(flight_id: str, code: str, centre: tuple[float, float], url: str | None = None) -> bytes:
    flight = FRAME_FLIGHTS[flight_id]  # type: ignore[index]
    lon, lat = TO_WGS84.transform(*centre)
    suffix = flight.file_suffix
    ftp = url or f"http://ftpcdd.cnig.es{flight.ftp_prefix}{code}{suffix}"
    date_text = "07/1977" if flight_id == "interministerial" else "29/06/1984"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<msGMLOutput '
        'xmlns:gml="http://www.opengis.net/gml">\n<H_layer>\n'
        '<IH_feature><gml:boundedBy><gml:Box srsName="EPSG:4326"><gml:coordinates>'
        f"{lon - 0.03:.6f},{lat - 0.02:.6f} {lon + 0.03:.6f},{lat + 0.02:.6f}"
        "</gml:coordinates></gml:Box></gml:boundedBy>"
        f"<cod_fotograma_a>{code}</cod_fotograma_a><fecha_fotograma>{date_text}</fecha_fotograma>"
        f"<cod_vuelo>{flight.code}</cod_vuelo><ruta_ftp>{ftp}</ruta_ftp></IH_feature>\n"
        "</H_layer></msGMLOutput>\n"
    ).encode()


WINDOW = frame_window(CANDIDATE.stretch)
assert WINDOW is not None
CENTRE = ((WINDOW.min_x + WINDOW.max_x) / 2, (WINDOW.min_y + WINDOW.max_y) / 2)
CODES = {"interministerial": "A-0004_0606_00D_0005", "nacional": "A-0005_0606_00K_0002"}


class _Wms:
    """http_get de pruebas: `GetFeatureInfo` con una huella sintética por vuelo y `GetMap`."""

    def __init__(
        self,
        png: bytes | None = None,
        getmap: Callable[[dict[str, str]], bytes] | None = None,
        gfi_url: str | None = None,
        gfi: Callable[[str], bytes] | None = None,
    ) -> None:
        self.calls: list[dict[str, str]] = []
        self._png = png if png is not None else _png()
        self._getmap = getmap
        self._gfi_url = gfi_url
        self._gfi = gfi

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append(params)
        assert url == WMS
        if params["REQUEST"] == "GetFeatureInfo":
            flight_id = "interministerial" if params["LAYERS"].startswith("inter") else "nacional"
            if self._gfi is not None:
                return self._gfi(flight_id)
            return _gml(flight_id, CODES[flight_id], CENTRE, self._gfi_url)
        if self._getmap is not None:
            return self._getmap(params)
        return self._png


def _inputs(base: Path) -> tuple[Path, Path]:
    entrada, curated = base / "candidatos", base / "curated"
    shutil.copytree(generar.DIRECTORY / "candidatos", entrada)
    shutil.copytree(generar.DIRECTORY / "curated", curated)
    return entrada, curated


def _run(
    base: Path,
    wms: _Wms,
    monkeypatch: pytest.MonkeyPatch,
    *,
    sin_red: bool = False,
    municipios: tuple[str, ...] = (INE,),
    salida: Path | None = None,
    extra: tuple[str, ...] = (),
    env: dict[str, str] | None = None,
) -> int:
    for name in main.PRIVATE_DATA_ENV_GUARD:  # un CI real no debe apagar el flujo de estos tests
        monkeypatch.delenv(name, raising=False)
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)
    entrada, curated = (base / "candidatos", base / "curated")
    if not entrada.exists():
        entrada, curated = _inputs(base)

    def build(*args: Any, **kwargs: Any) -> Any:
        return REAL_BUILD(*args, **{**kwargs, "http_get": wms, "sleep": lambda _s: None})

    monkeypatch.setattr(main, "build_historic_frames_use_case", build)
    argv = ["fotogramas-candidatos", "preparar", "--entrada", str(entrada)]
    argv += ["--curated", str(curated), "--cache", str(base / "raw")]
    argv += ["--salida", str(salida or base / "salida")]
    for municipio in municipios:
        argv += ["--municipio", municipio]
    if sin_red:
        argv.append("--sin-red")
    argv += list(extra)
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _manifest(base: Path) -> dict[str, Any]:
    path = base / "salida" / INE / "manifiesto.json"
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def _tree(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


# ---------------------------------------------------------------------------------------
# CA3. Selección
# ---------------------------------------------------------------------------------------


def test_ca3_caso_no_trivial_tres_fotogramas_solapados_solo_dos_contienen_la_ventana() -> None:
    """Dados un candidato aprobado vigente y las respuestas `GetFeatureInfo` grabadas, cuando
    se seleccionan los fotogramas, entonces sale como máximo uno por vuelo: el que contiene la
    ventana dentro de su huella recortada un 12 % y tiene el centro más cerca (caso: el punto
    de la fixture de 28043 con tres fotogramas solapados, de los que solo dos contienen la
    ventana)."""
    footprints = parse_footprints(
        (FIXTURES / "gfi_28043_interministerial_1973_86.gml").read_bytes(), INTER
    )
    assert len(footprints) == 3
    x, y = 463778.0, 4437276.0
    window = frame_window(MultiLineGeometry((((x - 80, y), (x + 80, y)),), 25830))
    assert window is not None
    containing = [f.frame_code for f in footprints if select_frame(INTER, window, [f])]
    assert containing == ["A-0004_0606_00D_0005", "A-0004_0606_00D_0006"]
    chosen = select_frame(INTER, window, footprints)
    assert chosen is not None
    assert chosen.frame_code == "A-0004_0606_00D_0005"
    assert (chosen.date_text, chosen.year) == ("07/1977", 1977)
    assert chosen.download_url.startswith("http://ftpcdd.cnig.es/Vuelos_Historicos/")


def test_ca3_manifiesto_con_codigo_fecha_y_ruta_del_servidor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un recorte por vuelo con código, fecha (literal y año), la ruta de descarga en lista
    blanca y la ruta `IMAGEN` derivada (la que viaja en la URL canónica)."""
    wms = _Wms()
    assert _run(tmp_path, wms, monkeypatch) == 0
    candidate = _manifest(tmp_path)["candidatos"][0]
    assert candidate["id"] == CANDIDATE.candidate_id
    for flight_id, entry in zip(("interministerial", "nacional"), candidate["vuelos"], strict=True):
        assert entry["vuelo"] == flight_id and entry["estado"] == "con_recorte"
        assert entry["fotograma"]["codigo"] == CODES[flight_id]
        assert entry["fotograma"]["fecha"] in ("07/1977", "29/06/1984")
        assert entry["fotograma"]["ano"] in (1977, 1984)
        assert entry["fotograma"]["descarga"].startswith("http://ftpcdd.cnig.es/")
        assert (
            "IMAGEN=%2Fvar%2Fwww%2Fapps%2Ffototeca%2Fdata%2FVuelos_Historicos"
            in (entry["procedencia"]["url"])
        )
    getmaps = [c for c in wms.calls if c["REQUEST"] == "GetMap"]
    assert [c["IMAGEN"] for c in getmaps] == [
        f"{SERVER_ROOT}{INTER.ftp_prefix}{CODES['interministerial']}.ecw",
        f"{SERVER_ROOT}{NACIONAL.ftp_prefix}{CODES['nacional']}_cog.tif",
    ]


def test_ca3_ruta_ftp_fuera_de_lista_falla_el_municipio_sin_repetir_el_valor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un `ruta_ftp` fuera de lista hace fallar el municipio sin repetir el valor."""
    bad = "http://ftpcdd.cnig.es.example.invalid/secreto/A-0004_0606_00D_0005.ecw"
    assert _run(tmp_path, _Wms(gfi_url=bad), monkeypatch) == 1
    err = capsys.readouterr().err
    assert f"FALLO {INE}" in err and "secreto" not in err and "example.invalid" not in err
    assert not (tmp_path / "salida").exists()
    with pytest.raises(InvalidFrameUrlError):
        parse_footprints(_gml("interministerial", CODES["interministerial"], CENTRE, bad), INTER)


def test_ca3_sin_fotograma_con_motivo_cerrado_no_es_fallo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un candidato sin fotograma que valga sale `sin_fotograma` con motivo cerrado; eso no es
    fallo (sale con 0)."""
    empty = b'<?xml version="1.0"?>\n<msGMLOutput xmlns:gml="http://www.opengis.net/gml"/>'

    def getmap(params: dict[str, str]) -> bytes:
        if params["LAYERS"].startswith("imageninter"):
            return (FIXTURES / "getmap_service_exception.xml").read_bytes()
        return _png(alpha=0)

    wms = _Wms(
        getmap=getmap,
        gfi=lambda flight_id: (
            empty
            if flight_id == "nacional"
            else _gml("interministerial", CODES["interministerial"], CENTRE)
        ),
    )
    assert _run(tmp_path, wms, monkeypatch) == 0
    flights = _manifest(tmp_path)["candidatos"][0]["vuelos"]
    assert [(f["estado"], f["motivo"]) for f in flights] == [
        ("sin_fotograma", "servicio_no_sirve_el_fotograma"),
        ("sin_fotograma", "sin_huella_que_contenga_el_tramo"),
    ]
    # fuera_del_fotograma: un píxel transparente.
    base = tmp_path / "b"
    assert _run(base, _Wms(png=_png(alpha=0)), monkeypatch) == 0
    reasons = {f["motivo"] for f in _manifest(base)["candidatos"][0]["vuelos"]}
    assert reasons == {"fuera_del_fotograma"}


# ---------------------------------------------------------------------------------------
# CA4. Recorte
# ---------------------------------------------------------------------------------------


def test_ca4_recorte_cacheado_inmutable_con_procedencia_y_copia_de_trabajo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un fotograma elegido, cuando se pide su ventana, entonces el PNG se cachea inmutable
    en `data/raw/fototeca_cnig/` con su procedencia (URL canónica, fecha, licencia, sha256);
    hay una copia de trabajo y el manifiesto `fotogramas_candidatos@2`."""
    png = _png()
    assert _run(tmp_path, _Wms(png=png), monkeypatch) == 0
    cache = tmp_path / "raw" / "fototeca_cnig"
    bodies = sorted(cache.rglob("*.body"))
    assert png in {b.read_bytes() for b in bodies}
    sidecars = [json.loads(p.read_text(encoding="utf-8")) for p in cache.rglob("*.json")]
    getmaps = [s for s in sidecars if s["params"].get("REQUEST") == "GetMap"]
    assert len(getmaps) == 2
    assert all(s["sha256"] == hashlib.sha256(png).hexdigest() for s in getmaps)
    assert all(s["url"] == WMS and s["retrieved_at"] for s in getmaps)
    document = _manifest(tmp_path)
    assert document["formato"] == "fotogramas_candidatos@2"
    flight = document["candidatos"][0]["vuelos"][0]
    assert flight["procedencia"]["licencia"] == "CC BY 4.0 scne.es"
    assert flight["procedencia"]["fecha_descarga"] == date.today().isoformat()
    assert flight["sha256"] == hashlib.sha256(png).hexdigest()
    copy = tmp_path / "salida" / INE / "trabajo" / f"{CANDIDATE.candidate_id}-interministerial.png"
    assert copy.read_bytes() == png and flight["archivo"] == f"trabajo/{copy.name}"
    window = document["candidatos"][0]["ventana"]
    assert window["srid"] == 25830 and window["ancho_px"] == window["alto_px"] == 1280


def test_ca4_una_respuesta_que_no_es_png_no_entra_en_la_cache(tmp_path: Path) -> None:
    """Una respuesta que no es PNG (la `ServiceException` grabada, con 200) no entra en la
    caché."""
    body = (FIXTURES / "getmap_service_exception.xml").read_bytes()
    fetcher = CachedRawFetcher(lambda _u, _p: body, tmp_path, date.today, sleep=lambda _s: None)
    footprint = parse_footprints(
        _gml("interministerial", CODES["interministerial"], CENTRE), INTER
    )[0]
    window = OrthophotoWindow(1, 1, 513, 513, 25830, 1024, 1024)
    with pytest.raises(FrameNotServedError):
        FototecaFrameWindowAdapter(fetcher).frame_window(INTER, footprint, window)
    assert not any(tmp_path.rglob("*.body"))


def test_ca4_sin_red_con_un_hueco_en_la_cache_falla_sin_escribir_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Con `--sin-red`, un hueco en la caché hace fallar el municipio sin escribir nada; con
    la caché completa da los mismos bytes."""
    assert _run(tmp_path, _Wms(), monkeypatch) == 0
    first = _tree(tmp_path / "salida")
    again = tmp_path / "otra"
    again.mkdir()
    shutil.copytree(tmp_path / "raw", again / "raw")
    shutil.copytree(tmp_path / "candidatos", again / "candidatos")
    shutil.copytree(tmp_path / "curated", again / "curated")
    assert _run(again, _Wms(), monkeypatch, sin_red=True) == 0
    assert _tree(again / "salida") == first
    # Caché sin las ventanas (solo huellas): hueco.
    gap = tmp_path / "hueco"
    gap.mkdir()
    for name in ("candidatos", "curated"):
        shutil.copytree(tmp_path / name, gap / name)
    for sidecar in (tmp_path / "raw" / "fototeca_cnig").rglob("*.json"):
        document = json.loads(sidecar.read_text(encoding="utf-8"))
        if document["params"].get("REQUEST") == "GetFeatureInfo":
            target = (
                gap
                / "raw"
                / "fototeca_cnig"
                / sidecar.relative_to(tmp_path / "raw" / "fototeca_cnig")
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(sidecar, target)
            shutil.copy(sidecar.with_suffix(".body"), target.with_suffix(".body"))
    assert _run(gap, _Wms(), monkeypatch, sin_red=True) == 1
    assert f"FALLO {INE}" in capsys.readouterr().err
    assert not (gap / "salida").exists()


def test_ca4_pixel_transparente_sale_fuera_del_fotograma(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un PNG con algún píxel transparente (fuera de la imagen) sale `fuera_del_fotograma`."""
    image = Image.new("RGBA", (8, 8), (100, 100, 100, 255))
    image.putpixel((7, 7), (0, 0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    assert _run(tmp_path, _Wms(png=buffer.getvalue()), monkeypatch) == 0
    vuelos = _manifest(tmp_path)["candidatos"][0]["vuelos"]
    assert {v["motivo"] for v in vuelos} == {"fuera_del_fotograma"}
    assert _tree(tmp_path / "salida" / INE).keys() == {"manifiesto.json"}


# ---------------------------------------------------------------------------------------
# CA5. Privacidad y límites
# ---------------------------------------------------------------------------------------


def test_ca5_sin_referencias_catastrales_ni_titularidad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dada cualquier salida, no lleva referencias catastrales ni titularidad."""
    from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

    assert _run(tmp_path, _Wms(), monkeypatch) == 0
    text = (tmp_path / "salida" / INE / "manifiesto.json").read_text(encoding="utf-8")
    assert CADASTRAL_REFERENCE_RE.search(text) is None and PARCEL_LOCATOR_RE.search(text) is None
    assert generar.CATASTRO_TRAIL_ID not in text
    assert not any(word in text.lower() for word in ("titular", "propietari"))


@pytest.mark.parametrize("target", ["site/datos/fotogramas", "curated/fotogramas"])
def test_ca5_se_niega_a_escribir_bajo_site_o_curated(
    target: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Se niega a escribir bajo `site/` o `curated/`."""
    base = tmp_path / "base"
    base.mkdir()
    monkeypatch.chdir(tmp_path)
    wms = _Wms()
    code = _run(base, wms, monkeypatch, salida=Path(target))
    assert code == 1 and "internos" in capsys.readouterr().err
    assert wms.calls == []
    assert not (tmp_path / target).exists()


def test_ca5_topes_de_recorte_y_manifiesto_hacen_fallar_el_municipio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un recorte de más de 25.000.000 bytes o un manifiesto de más de 3.000.000 hacen fallar
    el municipio sin escribir."""
    from parcel_intel.adapters.fototeca_cnig import window as window_module
    from parcel_intel.adapters.historic_frame_files import manifest_writer
    from parcel_intel.domain import historic_frame

    assert historic_frame.MAX_CROP_BYTES == 25_000_000
    assert historic_frame.MAX_MANIFEST_BYTES == 3_000_000
    big = tmp_path / "grande"
    monkeypatch.setattr(window_module, "MAX_CROP_BYTES", 10)
    assert _run(big, _Wms(), monkeypatch) == 1
    assert not (big / "salida").exists()
    monkeypatch.undo()
    pequeno = tmp_path / "manifiesto"
    monkeypatch.setattr(manifest_writer, "MAX_MANIFEST_BYTES", 100)
    assert _run(pequeno, _Wms(), monkeypatch) == 1
    assert not (pequeno / "salida").exists()
    assert capsys.readouterr().err.count(f"FALLO {INE}") == 2


@pytest.mark.parametrize("name", ["CI", "GITHUB_ACTIONS"])
def test_ca5_con_ci_definida_aunque_vacia_sale_con_1_sin_leer_nada(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Con `CI` o `GITHUB_ACTIONS` definidas, aunque estén vacías, el comando sale con 1 sin
    leer nada."""
    wms = _Wms()
    assert _run(tmp_path, wms, monkeypatch, env={name: ""}) == 1
    assert "en local" in capsys.readouterr().err
    assert wms.calls == [] and not (tmp_path / "salida").exists()
    assert not (tmp_path / "raw").exists()


def test_ca5_reproducible_byte_a_byte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Todo o nada por municipio y reproducible byte a byte desde la caché."""
    assert _run(tmp_path, _Wms(), monkeypatch) == 0
    first = _tree(tmp_path / "salida")
    assert _run(tmp_path, _Wms(), monkeypatch, sin_red=True) == 0
    assert _tree(tmp_path / "salida") == first


def test_ca5_todo_o_nada_por_municipio_y_el_lote_sigue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un municipio que falla no escribe nada y no frena a los demás (sale con 1)."""
    base = tmp_path
    _inputs(base)
    (base / "candidatos" / "28013.geojson").write_text("{no es json", encoding="utf-8")
    code = _run(base, _Wms(), monkeypatch, municipios=("28013", INE))
    assert code == 1
    assert "FALLO 28013" in capsys.readouterr().err
    assert not (base / "salida" / "28013").exists()
    assert (base / "salida" / INE / "manifiesto.json").exists()


# ---------------------------------------------------------------------------------------
# CA6. Solo aprobados vigentes
# ---------------------------------------------------------------------------------------


def test_ca6_solo_los_aprobados_vigentes_se_piden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Solo entran los candidatos aprobados vigentes: los propuestos, caducados y rechazados
    no se piden."""
    wms = _Wms()
    assert _run(tmp_path, wms, monkeypatch) == 0
    document = _manifest(tmp_path)
    assert [c["id"] for c in document["candidatos"]] == [CANDIDATE.candidate_id]
    others = {c.candidate_id for k, c in generar.candidates().items() if k != "aprobado"}
    assert others.isdisjoint(json.dumps(document))
    # Una GFI por vuelo y un GetMap por vuelo: nada para los demás candidatos.
    assert sorted(c["REQUEST"] for c in wms.calls) == ["GetFeatureInfo"] * 2 + ["GetMap"] * 2


def test_ca6_municipio_sin_fichero_de_candidatos_dice_sin_candidatos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Un municipio sin fichero de candidatos dice «sin candidatos» y no es fallo."""
    wms = _Wms()
    assert _run(tmp_path, wms, monkeypatch, municipios=("28052",)) == 0
    assert "28052: sin candidatos" in capsys.readouterr().out
    assert wms.calls == [] and not (tmp_path / "salida").exists()
