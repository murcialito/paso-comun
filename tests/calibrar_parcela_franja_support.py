"""Datos sintéticos de `calibrar-parcela-franja` (historia #444). Nada es real; sin red."""

import json
from pathlib import Path

from parcel_intel.cli import main


def _rect(x0: float, y0: float, x1: float, y1: float) -> dict[str, object]:
    return {
        "type": "Polygon",
        "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]],
    }


def _props(resultado: str, **extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "senal": "parcela_en_franja",
        "codigo_via": "2804301",
        "nombre": "Cañada de prueba",
        "resultado": resultado,
        "area_m2": None,
        "fraccion_camino": None,
        "fraccion_no_camino": None,
        "fraccion_parcela_otra": None,
        "fraccion_sin_parcela": None,
        "fraccion_nucleo_no_camino": None,
        "mayor_mancha_nucleo_m2": None,
        "parcelas_no_camino": None,
        "confianza": None,
        "motivo": None,
        "texto": None,
    }
    base.update(extra)
    return base


def _feature(feature_id: str, geometry: dict[str, object], props: dict[str, object]) -> object:
    return {"type": "Feature", "id": feature_id, "geometry": geometry, "properties": props}


def _provenance() -> dict[str, object]:
    return {
        "fuente": "Catastro INSPIRE",
        "url": "https://ovc.catastro.meh.es/",
        "fecha_descarga": "2026-12-01",
        "licencia": None,
        "redistribucion": "solo_uso_interno",
    }


def escribir_senal(
    carpeta: Path, municipio: str = "28043", metodo: str = "parcela_en_franja@1"
) -> None:
    """Cuatro piezas: un indicio sobre el caso de Colmenar, uno lejano sin indicio, uno sin
    datos (tesela ausente) y una astilla no evaluable."""
    carpeta.mkdir(parents=True, exist_ok=True)
    features = [
        _feature(
            "2804301",
            _rect(450000.0, 4434990.0, 450200.0, 4435010.0),
            _props(
                "indicio",
                area_m2=4000.0,
                fraccion_camino=0.1,
                fraccion_no_camino=0.7,
                fraccion_parcela_otra=0.0,
                fraccion_sin_parcela=0.2,
                fraccion_nucleo_no_camino=0.55,
                mayor_mancha_nucleo_m2=2000.0,
                parcelas_no_camino=2,
                confianza="alta",
                texto="indicio",
            ),
        ),
        _feature(
            "2804301-2",
            _rect(455000.0, 4437990.0, 455200.0, 4438010.0),
            _props(
                "sin_indicio",
                area_m2=4000.0,
                fraccion_camino=0.9,
                fraccion_no_camino=0.05,
                fraccion_parcela_otra=0.0,
                fraccion_sin_parcela=0.05,
                fraccion_nucleo_no_camino=0.02,
                mayor_mancha_nucleo_m2=50.0,
                parcelas_no_camino=1,
            ),
        ),
        _feature(
            "2804301-3",
            _rect(440000.0, 4419990.0, 440200.0, 4420010.0),
            _props("sin_datos", motivo="tesela ausente"),
        ),
        _feature(
            "2804301-4",
            _rect(460000.0, 4430000.0, 460010.0, 4430002.0),
            _props("no_evaluable", area_m2=20.0, motivo="pieza pequeña"),
        ),
    ]
    collection = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::25830"}},
        "properties": {
            "municipio": municipio,
            "metodo": metodo,
            "franja": "idem_superficie",
            "umbrales": {
                "indicio": 0.15,
                "confianza_media": 0.3,
                "confianza_alta": 0.5,
                "tolerancia_m": 3.0,
                "area_minima_m2": 500.0,
            },
            "procedencia_vias": [{**_provenance(), "redistribucion": "publicable"}],
            "procedencia_catastro": [_provenance()],
            "resumen": {
                "piezas": 4,
                "indicio": 1,
                "sin_indicio": 1,
                "no_evaluable": 1,
                "sin_datos": 1,
                "alta": 1,
                "media": 0,
                "baja": 0,
                "histograma_nucleo": [0] * 10,
                "histograma_no_camino": [0] * 10,
            },
            "redistribucion": "solo_uso_interno",
            "aviso": "Indicio a verificar",
        },
        "features": features,
    }
    (carpeta / f"{municipio}.geojson").write_text(json.dumps(collection), encoding="utf-8")


def calibrar(casos: Path, entrada: Path, salida: Path, *extra: str) -> int:
    args = main._build_parser().parse_args(
        [
            "calibrar-parcela-franja",
            "--geometrias",
            str(casos.parent / "sin-geometrias"),
            "--municipio",
            "28043",
            "--casos",
            str(casos),
            "--entrada",
            str(entrada),
            "--salida",
            str(salida),
            *extra,
        ]
    )
    code: int = args.func(args)
    return code
