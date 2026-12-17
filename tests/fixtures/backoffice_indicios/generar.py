"""Fixture SINTÉTICA de lo publicado para los paquetes de indicios (historia #563).

Construye en `tmp_path` un árbol `site/datos` mínimo: `discrepancias/28043.geojson` en el formato
`indicios_por_tramo@1` (ADR 0097) con cuatro features —dos tramos con eje (uno `muy_corto`), un
indicio sin eje con id `-2` y un tramo con `estado_juridico`— y `vias_pecuarias/28043.geojson` con
una vía cerca y otra lejos. No hay `camino_actual`: su entorno sale «sin datos». Nada de esto es
real: ids, nombres y coordenadas están inventados.
"""

import copy
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from parcel_intel.domain.public_card import TextValidation

INE = "28043"
ID_A = "a1b2c3d4e5f60718"  # tramo con eje, con estado jurídico
ID_B = "b2c3d4e5f6071829"  # tramo con eje, muy corto
ID_C = "c3d4e5f607182930-2"  # indicio sin eje, con sufijo -2
ID_D = "d4e5f60718293041"  # tramo con eje de otro indicio
INDICIO_AB = "aa00bb11cc22dd33"
INDICIO_D = "dd44ee55ff660077"

WARNING = "Indicio a verificar: no es un dictamen ni afirma que haya ninguna irregularidad."
ATTRIBUTION = "Obra derivada de datos abiertos; atribución sintética"

_WMS = (
    "https://www.ign.es/wms-inspire/pnoa-ma?SERVICE=WMS&REQUEST=GetMap&LAYERS=OI.OrthoimageCoverage"
)


def _line(offset: float) -> dict[str, object]:
    base = -3.3800
    return {
        "type": "LineString",
        "coordinates": [[base + offset, 40.1000], [base + offset + 0.0020, 40.1010]],
    }


def _evidence(year: str) -> list[dict[str, object]]:
    return [
        {
            "papel": "sujeto",
            "fuente": "Vías pecuarias",
            "anio": year,
            "origen": "IDEM",
            "url": "https://idem.comunidad.madrid/ejemplo",
            "fecha_descarga": "2026-11-20",
            "licencia": "CC BY 4.0",
            "atribucion": ATTRIBUTION,
        },
        {
            "papel": "contraparte",
            "fuente": "Camino actual",
            "anio": "2023",
            "origen": "IGN",
            "url": "https://www.ign.es/ejemplo",
            "fecha_descarga": "2026-11-21",
            "licencia": "CC BY 4.0",
            "atribucion": ATTRIBUTION,
        },
    ]


def _convergence(value: str = "aparece") -> dict[str, object]:
    return {
        "titulo": "Qué fuentes muestran el trazado",
        "filas": [
            {
                "fuente": "ortofoto_reciente",
                "rotulo": "Ortofoto reciente",
                "tipo_evidencia": "imagen",
                "valor": value,
                "texto": "Se ve el trazado.",
                "anio": "2023",
                "fecha_consulta": "2026-12-01",
                "enlaces": ["https://www.ign.es/ejemplo-enlace"],
                "atribucion": [ATTRIBUTION],
            }
        ],
        "imagenes": None,
        "aviso": WARNING,
        "metodo": "convergencia_fuentes@1",
        "criterio": "umbral 0,5",
    }


def _images() -> dict[str, object]:
    return {
        "aviso": "Las imágenes son del servicio oficial; no se alojan aquí.",
        "ventanas": [
            {
                "ancho_px": 600,
                "alto_px": 400,
                "trazo_px": [[[10.0, 20.0], [500.5, 300.25]]],
                "imagenes": [
                    {
                        "url": f"{_WMS}&TIME=1956",
                        "franja": "1956-1957",
                        "periodo": "1956-1957",
                        "resolucion_m": 1.0,
                        "atribucion": ATTRIBUTION,
                        "texto_alternativo": "Ortofoto de 1956",
                    },
                    {
                        "url": f"{_WMS}&TIME=2023",
                        "franja": "reciente",
                        "periodo": "2023",
                        "resolucion_m": 0.25,
                        "atribucion": ATTRIBUTION,
                        "texto_alternativo": "Ortofoto reciente",
                        "aviso_fuente": "Imagen del servicio oficial",
                    },
                ],
                "omitidas": [],
            }
        ],
        "no_disponible": None,
    }


def _legal() -> list[dict[str, object]]:
    return [
        {
            "via": "Cañada Real de ejemplo",
            "estado": "deslindada",
            "texto": "Consta un deslinde aprobado.",
            "actos": [
                {
                    "tipo": "deslinde_aprobado",
                    "fecha": "2003-05-14",
                    "cita": "Orden ficticia 123/2003",
                    "url": "https://www.bocm.es/ejemplo",
                }
            ],
        }
    ]


def _properties(
    indicio: str,
    stretch: dict[str, object],
    legal: bool = False,
    previous: list[str] | None = None,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "tipo": "solape_parcial",
        "etiqueta": "Cobertura parcial entre fuentes",
        "texto": "El trazado oficial parece no coincidir con el camino actual.",
        "aviso": WARNING,
        "confianza": "media",
        "evidencia": _evidence("1998"),
        "criterio": "discrepancia_trazados v1",
        "descripcion_criterio": "Distancia entre trazados por fuente.",
        "aviso_omision": None,
        "convergencia": _convergence(),
        "imagenes_comparacion": _images(),
        "indicio": indicio,
        "ids_anteriores": previous or [],
        "tramo": stretch,
    }
    if legal:
        properties["estado_juridico"] = _legal()
    return properties


def _with_axis(start: float, end: float, short: bool) -> dict[str, object]:
    return {
        "estado": "con_eje",
        "via": "vp-2804301",
        "km_inicio": start,
        "km_fin": end,
        "longitud_m": round((end - start) * 1000),
        "muy_corto": short,
        "rotulo": f"km {start}–{end} · Cobertura parcial entre fuentes · Colmenar de Oreja",
        "aviso": "Los km se miden sobre el eje calculado de la vía.",
    }


def discrepancias_document() -> dict[str, object]:
    features = [
        (ID_A, 0.0000, _properties(INDICIO_AB, _with_axis(0.0, 1.2, False), legal=True)),
        (ID_B, 0.0100, _properties(INDICIO_AB, _with_axis(1.2, 1.23, True))),
        (
            ID_C,
            0.0200,
            _properties(
                "c3d4e5f607182930-2",
                {
                    "estado": "sin_eje",
                    "via": None,
                    "motivo": "sin_eje_via_no_pecuaria",
                    "detalle": None,
                },
            ),
        ),
        (
            ID_D,
            0.0300,
            _properties(INDICIO_D, _with_axis(2.0, 2.8, False), previous=["ffffffffffffffff"]),
        ),
    ]
    return {
        "type": "FeatureCollection",
        "properties": {
            "capa": "discrepancias",
            "municipio": INE,
            "nombre_municipio": "Colmenar de Oreja",
            "criterio": "discrepancia_trazados v1",
            "aviso": WARNING,
            "formato": "indicios_por_tramo@1",
            "comparacion": {"politica": "v2", "seleccion": "una ventana", "servidas_por": []},
            "atribucion": [ATTRIBUTION],
            "procedencia": {
                "fuente": "Paso Común",
                "url": "https://github.com/murcialito/paso-comun",
                "fecha_descarga": "2026-12-01",
                "licencia": "CC BY 4.0",
                "redistribucion": "publicable",
            },
        },
        "features": [
            {"type": "Feature", "id": identifier, "geometry": _line(offset), "properties": props}
            for identifier, offset, props in features
        ],
    }


def vias_document() -> dict[str, object]:
    def feature(identifier: str, offset: float, name: str) -> dict[str, object]:
        return {
            "type": "Feature",
            "id": identifier,
            "geometry": _line(offset),
            "properties": {
                "nombre": name,
                "tipo": "cañada",
                "fecha_dato": "2024-01-01",
                "procedencia": {
                    "fuente": "IDEM",
                    "url": "https://idem.comunidad.madrid/ejemplo",
                    "fecha_descarga": "2026-11-20",
                    "licencia": "CC BY 4.0",
                    "redistribucion": "publicable",
                },
            },
        }

    return {
        "type": "FeatureCollection",
        "features": [
            feature("vp-cerca", 0.0005, "Cañada de ejemplo"),
            feature("vp-lejos", 0.5000, "Cordel lejano"),
        ],
    }


def write_published(
    root: Path,
    discrepancias: dict[str, object] | None = None,
    with_vias: bool = True,
) -> Path:
    """Escribe el árbol publicado sintético bajo `root` y devuelve `root`."""
    layer = root / "discrepancias"
    layer.mkdir(parents=True, exist_ok=True)
    document = discrepancias if discrepancias is not None else discrepancias_document()
    (layer / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    if with_vias:
        vias = root / "vias_pecuarias"
        vias.mkdir(parents=True, exist_ok=True)
        (vias / f"{INE}.geojson").write_text(json.dumps(vias_document()), encoding="utf-8")
        (vias / f"{INE}.geojson.procedencia.json").write_text(
            json.dumps(
                {
                    "capa": "vias_pecuarias",
                    "municipio": INE,
                    "fuente": "IDEM",
                    "licencia": "CC BY 4.0",
                    "atribucion": ATTRIBUTION,
                    "aviso": "Capa oficial publicada; indicio, no dictamen.",
                    "redistribucion": "publicable",
                }
            ),
            encoding="utf-8",
        )
    return root


def approved_mark() -> "TextValidation":
    """Una marca de validación de los textos de la ficha (#567) con la huella vigente, solo para
    los tests que arman indicios; la marca real la pone el fundador."""
    from datetime import date

    from parcel_intel.domain.indicio_review_texts import compute_indicio_review_text_hash
    from parcel_intel.domain.public_card import TextValidation

    return TextValidation(
        validated_by_founder=date(2026, 12, 5),
        validation_url="https://github.com/murcialito/paso-comun/issues/567#issuecomment-0",
        text_hash=compute_indicio_review_text_hash(),
    )


def mutated(path: list[str | int], value: object) -> dict[str, object]:
    """El documento de discrepancias con `value` puesto en `path` (copia profunda)."""
    document = copy.deepcopy(discrepancias_document())
    target: object = document
    for key in path[:-1]:
        target = target[key]  # type: ignore[index]
    target[path[-1]] = value  # type: ignore[index]
    return document


# --- Paquetes para la ficha del backoffice (historia #567) -----------------------------------
# Los paquetes y el índice que ven los tests de Node salen del código real de `paquete-indicios`
# (#563) sobre esta misma fixture publicada, con el `aviso` real (`WARNING` de `public_card`):
#
#     uv run python -m tests.fixtures.backoffice_indicios.generar
#
# Se versionan en `paquetes/28043/`; un test compara lo versionado con lo que genera este módulo.

PACKAGES_DIRECTORY = Path(__file__).resolve().parent / "paquetes"


def published_with_real_warning() -> dict[str, object]:
    """El documento publicado sintético con el aviso real del visor en vez del sintético."""
    from parcel_intel.domain.public_card import WARNING as REAL_WARNING

    text = json.dumps(discrepancias_document()).replace(
        json.dumps(WARNING), json.dumps(REAL_WARNING)
    )
    document: dict[str, object] = json.loads(text)
    return document


# Paquete de un indicio SIN ventana publicada (#760, ADR 0134 §4): el mismo publicado con las
# ventanas de `ID_C` vaciadas, para que la ficha pinte `imagenes_revision`. Se versiona aparte
# (`paquetes_sin_ventana/28043/<ID_C>.json`) para no tocar los cuatro paquetes de #567.
WITHOUT_WINDOWS_DIRECTORY = Path(__file__).resolve().parent / "paquetes_sin_ventana"


def published_without_windows(identifier: str = ID_C) -> dict[str, object]:
    """El publicado con el aviso real y sin ventanas en la feature `identifier`."""
    document: Any = published_with_real_warning()
    for feature in document["features"]:
        if feature["id"] == identifier:
            feature["properties"]["imagenes_comparacion"]["ventanas"] = []
    result: dict[str, object] = document
    return result


def without_windows_files() -> dict[Path, bytes]:
    """Ruta relativa a `paquetes_sin_ventana/` → bytes del paquete de `ID_C` sin ventanas."""
    files = package_files(published_without_windows())
    return {path: data for path, data in files.items() if path.name == f"{ID_C}.json"}


def package_files(published: dict[str, object] | None = None) -> dict[Path, bytes]:
    """Ruta relativa a `paquetes/` → bytes: el índice y un paquete por feature."""
    import tempfile

    from parcel_intel.adapters.evidence_packages.indicio_json_sink import JsonIndicioPackageSink
    from parcel_intel.adapters.evidence_packages.review_imagery import WmsReviewImageryPlanner
    from parcel_intel.adapters.kit_campo.reader import PublishedLayerFileReader
    from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
    from parcel_intel.application.build_indicio_packages import BuildIndicioPackagesUseCase

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        write_published(root / "pub", published or published_with_real_warning())
        case = BuildIndicioPackagesUseCase(
            source=PublishedIndicioFileReader(root / "pub"),
            layers=PublishedLayerFileReader(root / "pub"),
            sink=JsonIndicioPackageSink(root / "out"),
            imagery=WmsReviewImageryPlanner(),
        )
        results = case.execute([INE])
        assert results[0].outcome == "escrito", results
        return {
            p.relative_to(root / "out"): p.read_bytes()
            for p in sorted((root / "out" / INE).glob("*.json"))
        }


def main() -> None:
    import shutil

    for directory, files in (
        (PACKAGES_DIRECTORY, package_files()),
        (WITHOUT_WINDOWS_DIRECTORY, without_windows_files()),
    ):
        shutil.rmtree(directory, ignore_errors=True)
        for relative, data in files.items():
            path = directory / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


if __name__ == "__main__":
    main()
