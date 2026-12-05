"""Datos sintéticos de las geometrías curadas de validación (historia #540). Nada es real."""

import json
import shutil
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.validation_cases.geometrias_curadas import METODO, huella_caso
from parcel_intel.cli import main
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.errors import MunicipalBoundaryUnusableError

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "validacion"
CASO_A = "aranjuez-sintetico-a"
CASO_B = "aranjuez-sintetico-b"
CASO_COLMENAR = "colmenar-sintetico-c"
LINEA_A = [[445000.0, 4415000.0], [445100.0, 4415050.0], [445200.0, 4415100.0]]
LINEA_B = [[445300.0, 4415200.0], [445400.0, 4415250.0]]
# Término sintético de Aranjuez: un cuadrado de 20 km de lado.
TERMINO = (
    (435000.0, 4405000.0),
    (455000.0, 4405000.0),
    (455000.0, 4425000.0),
    (435000.0, 4425000.0),
)


class FakeBoundaries:
    """`MunicipalBoundaryPort` de prueba: el cuadrado sintético, o «no utilizable»."""

    def __init__(self, available: bool = True) -> None:
        self._available = available
        self.calls = 0

    def get_municipal_boundaries(self, ine_codes: Sequence[str]) -> list[MunicipalBoundary]:
        self.calls += 1
        if not self._available:
            raise MunicipalBoundaryUnusableError("límite no cacheado y sin red")
        return [
            MunicipalBoundary(
                ine_code=code,
                name="Aranjuez",
                geometry=Geometry(rings=(TERMINO,), srid=25830),
                provenance=_provenance(),
            )
            for code in ine_codes
        ]


def _provenance() -> Provenance:
    return Provenance(
        source="IGN (sintético)",
        url="https://example.org/ign",
        retrieved_at=date(2026, 12, 2),
        license="CC BY 4.0",
    )


def copiar_casos(tmp_path: Path) -> Path:
    carpeta = tmp_path / "validacion"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / "casos.json"
    shutil.copy(FIXTURES / "casos.json", destino)
    return destino


def casos_crudos(casos: Path) -> list[dict[str, object]]:
    datos = json.loads(casos.read_text(encoding="utf-8"))
    lista: list[dict[str, object]] = datos["casos"]
    return lista


def entrada(casos: Path, caso_id: str, linea: object, **cambios: object) -> dict[str, object]:
    caso = next((c for c in casos_crudos(casos) if c["id"] == caso_id), {})
    base: dict[str, object] = {
        "caso_id": caso_id,
        "linea": linea,
        "metodo": METODO,
        "fuente_descripcion": "Nota de prensa sintética de prueba, tramo final.",
        "reviewed_by": "revisora-de-prueba",
        "reviewed_at": "2026-12-02T10:00:00+01:00",
        "huella_caso": huella_caso(caso),
    }
    base.update(cambios)
    return {clave: valor for clave, valor in base.items() if valor is not None}


def entrada_de(casos: Path, spec: Mapping[str, object]) -> dict[str, object]:
    """Como `entrada`, con `caso_id`, `linea` y los cambios en un solo diccionario."""
    cambios = {k: v for k, v in spec.items() if k not in ("caso_id", "linea")}
    return entrada(casos, str(spec["caso_id"]), spec.get("linea"), **cambios)


def escribir_geometrias(
    tmp_path: Path,
    entradas: list[dict[str, object]],
    ine: str = "28013",
    fichero: Mapping[str, object] | None = None,
) -> Path:
    carpeta = tmp_path / "geometrias"
    carpeta.mkdir(parents=True, exist_ok=True)
    datos: dict[str, object] = {
        "formato": "geometrias_validacion@1",
        "municipio": ine,
        "geometrias": entradas,
    }
    datos.update(fichero or {})
    (carpeta / f"{ine}.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return carpeta


def medir_con_geometrias(
    casos: Path, geometrias: Path, entrada_candidatos: Path, salida: Path, *extra: str
) -> int:
    args = main._build_parser().parse_args(
        [
            "medir-candidatos",
            "--casos",
            str(casos),
            "--entrada",
            str(entrada_candidatos),
            "--salida",
            str(salida),
            "--geometrias",
            str(geometrias),
            "--cache",
            str(casos.parent / "cache"),
            "--sin-red",
            *extra,
        ]
    )
    code: int = args.func(args)
    return code
