"""Historia #1148: publicar el eje aproximado de las vías (`site/datos/ejes.json`, ADR 0184).

Cadena de extremo a extremo de #404 (caché de las fixtures de #36 → `publicar-capas` →
`publicar-vias`) con un esqueleto doble SINTÉTICO (`tests/route_axis_support.py`): el Voronoi
real tarda minutos y depende de GEOS. La regresión del eje (CA8) usa el oráculo de
`tests/fixtures/tramos_indicio/con_ejes_secundarios.py`, grabado con `origin/main`. Los
criterios sobre lo publicado leen `site/datos/` (generado en el portátil con la caché real).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_layers import axis_sink
from parcel_intel.adapters.published_layers.route_sink import ROUTE_KEYS
from parcel_intel.application.route_axes import element_axis
from parcel_intel.cli import main as cli
from parcel_intel.domain import published_axis as pa
from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.livestock_trail import LIVESTOCK_TRAIL_TYPE_ROLE
from parcel_intel.domain.livestock_trail_route import build_routes
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.strip_axis import Segment, StripAxis
from parcel_intel.ports.errors import StripSkeletonUnavailableError
from tests.acceptance.test_historia_404 import Ambito, _load, _snapshot
from tests.fixtures.tramos_indicio import con_ejes_secundarios as oracle
from tests.municipal_layer_fixtures import NoNetwork
from tests.route_axis_support import BoundingBoxSkeleton
from tests.site import ejes as site_axes
from tests.site import vias as site_vias

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

RAIZ = Path(__file__).resolve().parents[2]
SITE = RAIZ / "site"
DATOS = SITE / "datos"
LONGITUDES_MAIN = RAIZ / "tests" / "fixtures" / "tramos_indicio" / "longitudes_vias_main.json"
REASONS = ("anejo", "tipo_desconocido", "bucle", "sin_geometria", "esqueleto_no_disponible")


class _OneUnavailable(BoundingBoxSkeleton):
    """El doble de los tests, salvo que la primera parte que se le pida no tiene esqueleto."""

    def __init__(self) -> None:
        self.blocked: Ring | None = None

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        if self.blocked is None:
            self.blocked = part
        if part == self.blocked:
            raise StripSkeletonUnavailableError
        return super().skeleton(part, step_m)


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    return Ambito(tmp_path_factory.mktemp("h1148"))


def _publish(
    ambito: Ambito, out: Path, skeleton: Any = None, tramos: Path | None = None
) -> tuple[int, str, str]:
    import contextlib
    import io

    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.publish_livestock_trail_routes(
            ambito.raw,
            ambito.pub,
            out,
            ign_http_get=NoNetwork(),
            idem_http_get=NoNetwork(),
            stretches_dir=tramos if tramos is not None else out / "sin_tramos_indicio",
            skeleton=skeleton,
        )
    return code, stdout.getvalue(), stderr.getvalue()


def test_ca1_cada_via_no_anejo_tiene_su_eje_y_se_cuentan_los_motivos(
    ambito: Ambito, tmp_path: Path
) -> None:
    """CA1. Dada la caché de vías, cuando se publica, entonces cada vía (no anejo) con eje
    calculable tiene su eje publicado en `site/datos/ejes.json`, derivado del elemento de la
    IDEM con `strip_axis`, tenga o no indicios. Las que no lo admiten quedan sin eje y el
    resumen del comando las cuenta por motivo (`anejo`, `tipo_desconocido`, `bucle`,
    `sin_geometria`, `esqueleto_no_disponible`)."""
    skeleton = _OneUnavailable()
    code, out, err = _publish(ambito, tmp_path, skeleton)
    assert code == 0, err
    vias = _load(tmp_path / "vias.json")["vias"]
    ejes = _load(tmp_path / "ejes.json")["features"]
    con_eje = {f["properties"]["via"] for f in ejes if f["properties"]["n"] == 0}
    anejos = {v["id"] for v in vias if LIVESTOCK_TRAIL_TYPE_ROLE.get(v["tipo"]) == "anejo"}
    sin_esqueleto = {v["id"] for v in vias if v["id"] not in con_eje} - anejos
    assert len(sin_esqueleto) == 1
    # Ninguna vía de las fixtures tiene indicios: todas las no anejo tienen eje igual.
    assert con_eje == {v["id"] for v in vias} - anejos - sin_esqueleto
    [linea] = [line for line in out.splitlines() if line.startswith("eje publicado: ")]
    assert f"eje publicado: {len(con_eje)} de {len(vias)} vías" in linea
    assert f"anejo={len(anejos)}" in linea and "esqueleto_no_disponible=1" in linea
    assert all(f"{reason}=" in linea for reason in REASONS)
    assert "fichero: " in out and "ejes.json (" in out
    sidecar = _load(tmp_path / "ejes.json.procedencia.json")
    assert sidecar["sin_eje"]["anejo"] == len(anejos)
    assert sidecar["sin_eje"]["esqueleto_no_disponible"] == 1
    # Lo publicado: cada vía no anejo del ámbito tiene eje (ningún fallo de geometría).
    publicadas = _load(DATOS / "vias.json")["vias"]
    ejes_sitio = {f["properties"]["via"] for f in _load(DATOS / "ejes.json")["features"]}
    procedencia = _load(DATOS / "ejes.json.procedencia.json")
    assert len(ejes_sitio) == len(publicadas) - procedencia["sin_eje"]["anejo"]
    assert sum(procedencia["sin_eje"].values()) == len(publicadas) - len(ejes_sitio)


def test_ca2_mismo_km_que_los_tramos_y_comprobacion_con_tramos_indicio(
    ambito: Ambito, tmp_path: Path
) -> None:
    """CA2. El km publicado es el mismo que usan los tramos: para las vías que ya tenían
    `longitud_eje_m`, la longitud (y la de sus `ejes_secundarios`) no cambia; las que estaban a
    `null` y ahora tienen eje la ganan, y las páginas de `/vias/` se regeneran en sincronía
    (ADR 0182). Si existe el fichero interno de `tramos-indicio` de un municipio y da para una
    vía otra longitud u otros ejes secundarios que el cálculo de la publicación, el comando
    sale con 1 y no escribe nada."""
    # Lo publicado frente a `origin/main` antes de #1148.
    antes = json.loads(LONGITUDES_MAIN.read_text(encoding="utf-8"))
    ahora = {v["id"]: v for v in _load(DATOS / "vias.json")["vias"]}
    assert set(antes) == set(ahora)
    ganan = 0
    for route_id, previo in antes.items():
        if previo["longitud_eje_m"] is not None:
            assert ahora[route_id]["longitud_eje_m"] == previo["longitud_eje_m"], route_id
            # #1156 añade `fuera_ambito_km_m` a cada eje secundario; el resto, igual.
            sin_fuera = [
                {k: v for k, v in e.items() if k != "fuera_ambito_km_m"}
                for e in ahora[route_id].get("ejes_secundarios", [])
            ]
            assert sin_fuera == previo["ejes_secundarios"]
        elif ahora[route_id]["longitud_eje_m"] is not None:
            ganan += 1
    assert ganan > 0
    # Mismo cálculo: `tramos-indicio` y `publicar-vias` comparten `element_axis`.
    import parcel_intel.application.compute_indicio_stretches as stretches

    assert vars(stretches)["element_axis"] is element_axis
    # Fichero interno que casa: publica. Uno que no casa: sale con 1 sin escribir nada.
    out = tmp_path / "pub"
    code, _, err = _publish(ambito, out, BoundingBoxSkeleton())
    assert code == 0, err
    via = next(v for v in _load(out / "vias.json")["vias"] if v["longitud_eje_m"] is not None)
    tramos = tmp_path / "tramos"
    tramos.mkdir()
    fichero = _internal_file(via["id"], via["longitud_eje_m"])
    (tramos / "28043.json").write_text(fichero, encoding="utf-8")
    code, out_text, err = _publish(ambito, tmp_path / "bien", BoundingBoxSkeleton(), tramos)
    assert code == 0, err
    assert "comprobadas con tramos-indicio: 1 " in out_text
    (tramos / "28043.json").write_text(
        _internal_file(via["id"], via["longitud_eje_m"] + 0.05), encoding="utf-8"
    )
    mal = tmp_path / "mal"
    code, _, err = _publish(ambito, mal, BoundingBoxSkeleton(), tramos)
    assert code == 1
    assert (
        "ERROR 28043: el eje calculado no coincide con el de tramos-indicio; vuelve a ejecutar "
        "tramos-indicio; no se ha publicado nada" in err
    )
    assert not mal.exists() or not any(mal.iterdir())
    # `/vias/` en sincronía con lo publicado (ADR 0182).
    assert site_vias.problemas_sincronia(DATOS, SITE / "vias") == []


def _internal_file(route_id: str, length: float) -> str:
    """Fichero interno de `tramos-indicio` SINTÉTICO con una sola vía y su eje."""
    from parcel_intel.adapters.indicio_stretch_files.json_writer import report_to_json_text
    from tests.adapters.indicio_stretch_files.test_json_writer import report

    doc: dict[str, Any] = json.loads(report_to_json_text(report()))
    doc["ejes"] = [{**doc["ejes"][0], "via": route_id, "longitud_eje_m": length}]
    doc["ejes"][0]["ejes_secundarios"] = []
    return json.dumps(doc, ensure_ascii=False)


def test_ca3_huecos_como_intervalos_y_secundarios_distinguidos(tmp_path: Path) -> None:
    """CA3. Los huecos entre partes encadenadas (hasta 250 m en línea recta, que hoy cuentan en
    el km) quedan identificados en el dato como intervalos de km, de modo que un consumidor no
    los trate como vía. Los ejes secundarios (ramales y partes separadas) van distinguidos del
    principal, cada uno con su km; una parte separada formada por varias partes encadenadas
    lleva también sus huecos."""
    skeleton, layers, _ = oracle.scenario()
    [layer] = layers._layers.values()
    sources = {t.source.trail_code: t.source for t in layer.trails}
    axes = {}
    for code, source in sorted(sources.items()):
        axis = element_axis(source, skeleton)
        assert isinstance(axis, StripAxis)
        axes[code] = pa.published_axis(axis)
    routes = build_routes([layer])
    from dataclasses import replace

    routes = replace(routes, axes=tuple(axes[c] for c in sorted(axes)))
    sink = axis_sink.JsonLivestockTrailAxisSink(tmp_path)
    sink.publish(routes)
    features = {
        (f["properties"]["via"], f["properties"]["n"]): f["properties"]
        for f in _load(tmp_path / "ejes.json")["features"]
    }
    y_main = features[("vp-2804396", 0)]
    assert y_main["tipo"] == "principal"
    [[desde, hasta]] = y_main["huecos"]
    assert hasta - desde == pytest.approx(60.0, abs=0.2)
    ramal = features[("vp-2804396", 1)]
    assert (ramal["tipo"], ramal["sale_de"], ramal["km_empalme_m"]) == ("ramal", 0, 600.0)
    assert ramal["km"][0] == 0.0 and ramal["huecos"] == []
    principal = features[("vp-2804397", 0)]
    [[desde, hasta]] = principal["huecos"]
    assert hasta - desde == pytest.approx(40.0, abs=0.2)
    parte = features[("vp-2804397", 1)]
    assert (parte["tipo"], parte["sale_de"], parte["km_empalme_m"]) == ("parte", None, None)
    [[desde, hasta]] = parte["huecos"]
    assert hasta - desde == pytest.approx(80.0, abs=0.2)
    assert 0 < desde < hasta < parte["km"][-1]
    assert features[("vp-2804397", 2)]["tipo"] == "ramal"
    assert features[("vp-2804397", 2)]["sale_de"] == 1
    # En lo publicado, los huecos van siempre dentro de su línea.
    site_axes.assert_published_axes()
    assert any(f["properties"]["huecos"] for f in _load(DATOS / "ejes.json")["features"])


def test_ca4_procedencia_y_aviso() -> None:
    """CA4. El dato lleva procedencia (fuente, URL, fecha de descarga, licencia, método y
    transformación) y el aviso de que es un eje aproximado calculado por el proyecto a partir de
    cartografía informativa: no es un deslinde, ni el trazado legal, ni hay hitos sobre el
    terreno, y su principio y final son los del elemento cartográfico."""
    documento = _load(DATOS / "ejes.json")
    procedencia = _load(DATOS / "ejes.json.procedencia.json")
    aviso = pa.PUBLISHED_AXIS_NOTICE
    assert documento["aviso"] == procedencia["aviso"] == aviso
    for frase in (
        "Eje aproximado calculado por Paso Común",
        "cartografía informativa",
        "No es un deslinde ni el trazado legal",
        "no hay hitos de kilómetro sobre el terreno",
        "extremo oeste del elemento cartográfico",
    ):
        assert frase in aviso
    pa.check_published_axis_texts()
    assert procedencia["textos"]["huella"] == pa.published_axis_text_hash()
    assert procedencia["fuente"] == "idem"
    assert procedencia["capa_idem"] == "Zonas:IDEM_MA_VIAS_PECUARIAS"
    assert procedencia["url"].startswith("https://")
    assert procedencia["licencia"] == "CC BY 4.0 Comunidad de Madrid"
    assert procedencia["redistribucion"] == "publicable"
    assert procedencia["caracter"] == "cartografía informativa, no deslinde"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", procedencia["fecha_descarga"])
    assert procedencia["procedencias"] and all(
        re.fullmatch(r"\d{4}-\d{2}-\d{2}", v["fecha_descarga"])
        for v in procedencia["procedencias"].values()
    )
    assert procedencia["metodo"] == "eje_publicado@1"
    assert procedencia["metodo_eje"]["metodo"] == "eje_franja_voronoi@2"
    assert procedencia["transformacion"]["simplificado_publicacion_m"] == 5.0
    assert "EPSG:4326" in procedencia["transformacion"]["crs_publicado"]


def test_ca5_determinista_sin_fecha_lista_blanca_y_sin_red(ambito: Ambito, tmp_path: Path) -> None:
    """CA5. El fichero es determinista, sin fecha de generación, con lista blanca de claves,
    sin titularidad ni referencias catastrales, y reproducible desde la caché sin red."""
    salidas = []
    for run in ("a", "b"):
        code, _, err = _publish(ambito, tmp_path / run, BoundingBoxSkeleton())
        assert code == 0, err
        salidas.append(_snapshot(tmp_path / run))
    assert salidas[0] == salidas[1]
    for datos in (tmp_path / "a", DATOS):
        texto = (datos / "ejes.json").read_text(encoding="utf-8")
        procedencia = (datos / "ejes.json.procedencia.json").read_text(encoding="utf-8")
        documento = json.loads(texto)
        assert set(documento) == axis_sink.ROOT_KEYS
        for feature in documento["features"]:
            assert set(feature) == axis_sink.FEATURE_KEYS
            assert set(feature["geometry"]) == axis_sink.GEOMETRY_KEYS
            assert set(feature["properties"]) == axis_sink.PROPERTY_KEYS
        assert set(json.loads(procedencia)) == axis_sink.SIDECAR_KEYS
        for contenido in (texto, procedencia):
            assert not CADASTRAL_REFERENCE_RE.search(contenido)
            assert not re.search(r"titular|propietari|catastr|generad", contenido, re.I)
        # Las únicas fechas son las de descarga de la caché.
        assert re.findall(r"\d{4}-\d{2}-\d{2}", texto) == []


def test_ca6_bajo_demanda_y_con_tope_de_peso() -> None:
    """CA6. El visor no descarga el eje al arrancar (solo bajo demanda) y su peso tiene un tope
    fijado por un test: 300 KB sin comprimir para `ejes.json` (el sink no escribe por
    encima)."""
    assert axis_sink.AXES_MAX_BYTES == 300_000
    assert (DATOS / "ejes.json").stat().st_size <= 300_000
    indice = (DATOS / "indice.json").read_text(encoding="utf-8")
    assert "ejes.json" not in indice
    for fichero in [*SITE.glob("*.js"), *SITE.glob("*.html")]:
        assert "ejes.json" not in fichero.read_text(encoding="utf-8"), fichero.name


def test_ca7_nada_cambia_de_aspecto_en_el_mapa() -> None:
    """CA7. Con los datos publicados nada cambia de aspecto en el mapa: esta historia no dibuja
    el eje ni toca `site/*.js`."""
    for fichero in SITE.glob("*.js"):
        texto = fichero.read_text(encoding="utf-8")
        assert "ejes.json" not in texto and "eje_publicado" not in texto, fichero.name
    # `vias.json` mantiene sus claves: nada nuevo que el visor tenga que dibujar.
    for via in _load(DATOS / "vias.json")["vias"]:
        assert set(via) - {"ejes_secundarios"} == ROUTE_KEYS


def test_ca8_regresion_del_eje_con_el_oraculo_de_main() -> None:
    """CA8. (Regresión) Con un esqueleto doble fijo, la línea, `length_m`, `gaps_m`, los ejes
    secundarios y los ids de tramo que da `strip_axis` son idénticos a los de `origin/main`
    (oráculo grabado desde un worktree de `origin/main`, lección de #904); solo se añaden los
    intervalos de hueco."""
    assert oracle.golden_text() == oracle.GOLDEN.read_text(encoding="utf-8")
    added = {
        axis.route_id: (axis.gap_intervals_m, [s.gap_intervals_m for s in axis.secondary])
        for axis in oracle.report().axes
        if isinstance(axis, StripAxis)
    }
    assert added["vp-2804396"][0] and added["vp-2804397"][0]
    assert added["vp-2804397"][1][0]  # la parte separada encadenada
    # El escritor interno de `tramos-indicio` no escribe el campo nuevo.
    assert "gap_intervals" not in oracle.GOLDEN.read_text(encoding="utf-8")


def test_ca9_coherencia_de_lo_publicado() -> None:
    """CA9. (Coherencia) Un test de `tests/site/` comprueba sobre lo publicado que una vía tiene
    `longitud_eje_m` no nula si y solo si tiene eje principal en `ejes.json`, que las
    longitudes y los `ejes_secundarios` coinciden con los de `vias.json`, que el último km de
    cada línea es su longitud (a 0,1 m), que los km son crecientes y que cada hueco cae dentro
    de su línea."""
    site_axes.assert_published_axes()


def test_ca10_una_via_de_varios_municipios_tiene_un_solo_eje(ambito: Ambito) -> None:
    """CA10. Una vía que recorre varios municipios tiene un solo eje (el de su elemento de la
    IDEM), igual desde cualquiera de ellos."""
    varias = [v for v in ambito.document["vias"] if len(v["municipios"]) > 1]
    assert varias
    ejes = _load(ambito.pub / "ejes.json")["features"]
    principales = [f["properties"]["via"] for f in ejes if f["properties"]["n"] == 0]
    assert len(principales) == len(set(principales))
    con_eje = [v for v in varias if v["longitud_eje_m"] is not None]
    assert con_eje
    for via in con_eje:
        assert principales.count(via["id"]) == 1
    # En lo publicado, igual.
    sitio = [f["properties"]["via"] for f in _load(DATOS / "ejes.json")["features"]]
    principales_sitio = [
        f["properties"]["via"]
        for f in _load(DATOS / "ejes.json")["features"]
        if f["properties"]["n"] == 0
    ]
    assert len(principales_sitio) == len(set(principales_sitio)) and sitio
