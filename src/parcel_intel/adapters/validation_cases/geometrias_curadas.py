"""Geometrías curadas de los casos de validación (historia #540, ADR 0047 y 0063).

Entrada humana: `curated/validacion/geometrias/<ine>.json`. Una persona digitaliza a mano, sobre
la ortofoto PNOA, una polilínea aproximada de un caso de `casos.json` y la aporta en una PR
(ningún agente la escribe ni la aprueba). Este lector la valida de forma estricta y la combina
en memoria con el caso; `casos.json` y su congelación no se tocan.

Formato cerrado (`geometrias_validacion@1`)::

    {"formato": "geometrias_validacion@1", "municipio": "<ine>", "geometrias": [
      {"caso_id", "linea": [[x, y], ...], "metodo": "digitalizada_sobre_ortofoto_pnoa",
       "fuente_descripcion", "reviewed_by", "reviewed_at", "huella_caso"}]}

Cualquier desviación del formato hace fallar el fichero entero (`ErrorGeometriasCuradas`, con
posición y campo, nunca el valor). Una entrada bien formada pero sin aprobar (`reviewed_by` o
`reviewed_at` ausentes o no válidos) o caducada (`huella_caso` distinta de la del caso) no se
aplica y se avisa. Sin red: el límite del término sale de la caché cruda del IGN; si no está,
las geometrías de ese municipio no se aplican y se avisa. La línea es aproximada y no un
dictamen. Nunca referencias catastrales, titularidad ni polígonos.
"""

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from parcel_intel.adapters.validation_cases.casos_json import MUNICIPALITY_INE
from parcel_intel.domain.candidate_evaluation import METRIC_SRID
from parcel_intel.domain.geometry import LineGeometry, point_in_any_ring
from parcel_intel.domain.human_review import is_github_user
from parcel_intel.ports.errors import MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError
from parcel_intel.ports.municipal_boundary import MunicipalBoundaryPort

FORMATO = "geometrias_validacion@1"
METODO = "digitalizada_sobre_ortofoto_pnoa"
LONGITUD_MAXIMA_M = 1000.0
LONGITUD_MAXIMA_TEXTO = 300

_CLAVES_FICHERO = frozenset({"formato", "municipio", "geometrias"})
_CLAVES_ENTRADA = frozenset(
    {
        "caso_id",
        "linea",
        "metodo",
        "fuente_descripcion",
        "reviewed_by",
        "reviewed_at",
        "huella_caso",
    }
)
_CLAVES_OBLIGATORIAS = _CLAVES_ENTRADA - {"reviewed_by", "reviewed_at"}

_PATRON_FICHERO = re.compile(r"^(\d{5})\.json$")
_PATRON_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_PATRON_REF_CATASTRAL = re.compile(
    r"(?<![0-9A-Za-z])[0-9]{5}[A-Z][0-9]{8}(?:[0-9]{4}[A-Z]{2})?(?![0-9A-Za-z])"
)
_PATRON_DOCUMENTO = re.compile(
    r"(?<![0-9A-Za-z])(?:[XYZxyz][0-9]{7}|[0-9]{8})[A-Za-z](?![0-9A-Za-z])"
)
_PATRON_CORREO = re.compile(r"\S+@\S+")
_PATRON_SOCIEDAD = re.compile(r"(?<![\w.])(?:S\.L\.U\.|S\.L\.|S\.A\.|SL|SA)(?!\w)")
_PALABRAS_TITULARIDAD = ("propietari", "titular", "dueñ")
# Rango de EPSG:25830 para Madrid, como en `casos_schema`.
_RANGO_X = (300000.0, 600000.0)
_RANGO_Y = (4400000.0, 4500000.0)


class ErrorGeometriasCuradas(ValueError):
    """Un fichero de geometrías curadas no es válido. El mensaje nombra fichero, posición y
    campo, nunca el valor rechazado."""


@dataclass(frozen=True)
class GeometriasCuradas:
    """Resultado de cargar `curated/validacion/geometrias/`: líneas aplicables por id de caso
    y avisos (entradas sin aprobar, caducadas o sin límite del término). Los avisos no llevan
    el id del caso."""

    lines: Mapping[str, LineGeometry] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


def huella_caso(caso: Mapping[str, object]) -> str:
    """SHA-256 del caso de `casos.json` en JSON canónico (claves ordenadas, sin espacios, UTF-8)."""
    canonico = json.dumps(caso, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _fallo(fichero: str, posicion: int | None, campo: str, motivo: str) -> ErrorGeometriasCuradas:
    donde = fichero if posicion is None else f"{fichero}, entrada {posicion}"
    return ErrorGeometriasCuradas(f"{donde}, campo '{campo}': {motivo}")


def _finito(valor: object) -> bool:
    return isinstance(valor, int | float) and not isinstance(valor, bool) and math.isfinite(valor)


def _comprobar_texto(fichero: str, posicion: int, campo: str, texto: str) -> None:
    if _PATRON_REF_CATASTRAL.search(texto):
        raise _fallo(fichero, posicion, campo, "tiene forma de referencia catastral")
    if _PATRON_DOCUMENTO.search(texto):
        raise _fallo(fichero, posicion, campo, "tiene forma de DNI, NIE o NIF")
    if _PATRON_CORREO.search(texto):
        raise _fallo(fichero, posicion, campo, "tiene forma de correo electrónico")
    if _PATRON_SOCIEDAD.search(texto):
        raise _fallo(fichero, posicion, campo, "contiene un nombre de sociedad")
    minusculas = texto.lower()
    if any(palabra in minusculas for palabra in _PALABRAS_TITULARIDAD):
        raise _fallo(fichero, posicion, campo, "alude a titularidad o a un propietario")


def _leer_linea(fichero: str, posicion: int, valor: object) -> LineGeometry:
    if not isinstance(valor, list) or len(valor) < 2:
        raise _fallo(fichero, posicion, "linea", "debe ser una lista de al menos 2 puntos [x, y]")
    puntos: list[tuple[float, float]] = []
    for indice, crudo in enumerate(valor, start=1):
        if not (
            isinstance(crudo, list) and len(crudo) == 2 and _finito(crudo[0]) and _finito(crudo[1])
        ):
            raise _fallo(
                fichero, posicion, "linea", f"el punto {indice} no es un par [x, y] finito"
            )
        x, y = float(crudo[0]), float(crudo[1])
        if not (_RANGO_X[0] <= x <= _RANGO_X[1] and _RANGO_Y[0] <= y <= _RANGO_Y[1]):
            raise _fallo(
                fichero, posicion, "linea", f"el punto {indice} está fuera del rango de EPSG:25830"
            )
        puntos.append((x, y))
    if puntos[0] == puntos[-1]:
        raise _fallo(fichero, posicion, "linea", "es una línea cerrada; debe ser abierta")
    longitud = sum(
        math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(puntos, puntos[1:], strict=False)
    )
    if longitud > LONGITUD_MAXIMA_M:
        raise _fallo(fichero, posicion, "linea", f"supera los {LONGITUD_MAXIMA_M:g} m")
    return LineGeometry(points=tuple(puntos), srid=METRIC_SRID)


def _aprobacion_valida(entrada: Mapping[str, object]) -> bool:
    usuario = entrada.get("reviewed_by")
    instante = entrada.get("reviewed_at")
    if not is_github_user(usuario):
        return False
    if not isinstance(instante, str):
        return False
    try:
        return datetime.fromisoformat(instante).tzinfo is not None
    except ValueError:
        return False


@dataclass(frozen=True)
class _Pendiente:
    posicion: int
    caso_id: str
    linea: LineGeometry


def _leer_fichero(
    ruta: Path,
    casos: Mapping[str, Mapping[str, object]],
    ids_vistos: set[str],
    avisos: list[str],
) -> tuple[str, list[_Pendiente]]:
    fichero = ruta.name
    ine = _PATRON_FICHERO.match(fichero)
    assert ine is not None
    try:
        datos: object = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ErrorGeometriasCuradas(f"{fichero}: no se puede leer como JSON") from error
    if not isinstance(datos, dict):
        raise ErrorGeometriasCuradas(f"{fichero}: debe ser un objeto JSON")
    for clave in datos:
        if clave not in _CLAVES_FICHERO:
            raise _fallo(fichero, None, str(clave), "clave fuera de la lista cerrada")
    if datos.get("formato") != FORMATO:
        raise _fallo(fichero, None, "formato", f"debe ser {FORMATO}")
    if datos.get("municipio") != ine.group(1):
        raise _fallo(fichero, None, "municipio", "no coincide con el nombre del fichero")
    entradas = datos.get("geometrias")
    if not isinstance(entradas, list):
        raise _fallo(fichero, None, "geometrias", "debe ser una lista")
    vigentes: list[_Pendiente] = []
    for posicion, entrada in enumerate(entradas, start=1):
        pendiente = _leer_entrada(fichero, ine.group(1), posicion, entrada, casos, ids_vistos)
        if pendiente is None:
            avisos.append(f"{fichero}, entrada {posicion}: sin aprobar; no se aplica")
        elif isinstance(pendiente, str):
            avisos.append(f"{fichero}, entrada {posicion}: {pendiente}; no se aplica")
        else:
            vigentes.append(pendiente)
    return ine.group(1), vigentes


def _leer_entrada(
    fichero: str,
    ine: str,
    posicion: int,
    entrada: object,
    casos: Mapping[str, Mapping[str, object]],
    ids_vistos: set[str],
) -> _Pendiente | str | None:
    """`_Pendiente` si es aplicable; `None` si está sin aprobar; un texto si está caducada."""
    if not isinstance(entrada, dict):
        raise _fallo(fichero, posicion, "entrada", "debe ser un objeto")
    for clave in entrada:
        if clave not in _CLAVES_ENTRADA:
            raise _fallo(fichero, posicion, str(clave), "clave fuera de la lista cerrada")
    for clave in sorted(_CLAVES_OBLIGATORIAS):
        if clave not in entrada:
            raise _fallo(fichero, posicion, clave, "falta")
    for clave, valor in entrada.items():
        if clave == "linea":
            continue
        if valor is not None and not isinstance(valor, str):
            raise _fallo(fichero, posicion, str(clave), "debe ser texto")
        if isinstance(valor, str):
            _comprobar_texto(fichero, posicion, str(clave), valor)
    caso_id = entrada["caso_id"]
    if not isinstance(caso_id, str) or caso_id not in casos:
        raise _fallo(fichero, posicion, "caso_id", "no es un caso de casos.json")
    if caso_id in ids_vistos:
        raise _fallo(fichero, posicion, "caso_id", "repetido")
    ids_vistos.add(caso_id)
    caso = casos[caso_id]
    if caso.get("ambito") != "hito" or MUNICIPALITY_INE.get(str(caso.get("municipio"))) != ine:
        raise _fallo(fichero, posicion, "caso_id", "el caso no es del municipio del fichero")
    if "tramo_linea" in caso:
        raise _fallo(fichero, posicion, "caso_id", "el caso ya trae su línea en casos.json")
    if entrada["metodo"] != METODO:
        raise _fallo(fichero, posicion, "metodo", f"debe ser {METODO}")
    fuente = entrada["fuente_descripcion"]
    assert isinstance(fuente, str)
    if not fuente.strip() or len(fuente) > LONGITUD_MAXIMA_TEXTO:
        raise _fallo(
            fichero,
            posicion,
            "fuente_descripcion",
            f"texto de 1 a {LONGITUD_MAXIMA_TEXTO} caracteres",
        )
    huella = entrada["huella_caso"]
    if not isinstance(huella, str) or _PATRON_SHA256.match(huella) is None:
        raise _fallo(fichero, posicion, "huella_caso", "debe ser un SHA-256 en hexadecimal")
    linea = _leer_linea(fichero, posicion, entrada["linea"])
    if not _aprobacion_valida(entrada):
        return None
    if huella != huella_caso(caso):
        return "caducada (el caso cambió)"
    return _Pendiente(posicion, caso_id, linea)


def cargar_geometrias_curadas(
    directorio: Path,
    casos: Sequence[Mapping[str, object]],
    boundaries: MunicipalBoundaryPort | None,
) -> GeometriasCuradas:
    """Lee `<directorio>/<ine>.json` (si existe el directorio) y devuelve las líneas aprobadas y
    vigentes por id de caso. `casos` son los casos ya validados de `casos.json`. Un fichero con
    cualquier desviación del formato lanza `ErrorGeometriasCuradas`; un directorio o un caso
    sin entrada no es fallo."""
    if not directorio.is_dir():
        return GeometriasCuradas()
    por_id: dict[str, Mapping[str, object]] = {}
    for caso in casos:
        ident = caso.get("id")
        if isinstance(ident, str):
            por_id[ident] = caso
    avisos: list[str] = []
    ids_vistos: set[str] = set()
    lineas: dict[str, LineGeometry] = {}
    for ruta in sorted(directorio.iterdir()):
        if not ruta.is_file() or _PATRON_FICHERO.match(ruta.name) is None:
            continue
        ine, vigentes = _leer_fichero(ruta, por_id, ids_vistos, avisos)
        if not vigentes:
            continue
        anillos = _anillos_del_termino(boundaries, ine)
        if anillos is None:
            avisos.append(
                f"{ruta.name}: sin el límite del término en la caché del IGN; "
                "las geometrías no se aplican"
            )
            continue
        for pendiente in vigentes:
            for indice, punto in enumerate(pendiente.linea.points, start=1):
                if not point_in_any_ring(punto, anillos):
                    raise _fallo(
                        ruta.name,
                        pendiente.posicion,
                        "linea",
                        f"el punto {indice} queda fuera del término municipal",
                    )
            lineas[pendiente.caso_id] = pendiente.linea
    return GeometriasCuradas(lines=lineas, warnings=tuple(avisos))


def _anillos_del_termino(
    boundaries: MunicipalBoundaryPort | None, ine: str
) -> tuple[tuple[tuple[float, float], ...], ...] | None:
    if boundaries is None:
        return None
    try:
        encontrados = boundaries.get_municipal_boundaries([ine])
    except (MunicipalBoundaryNotFoundError, MunicipalBoundaryUnusableError):
        return None
    if len(encontrados) != 1:
        return None
    return encontrados[0].geometry.rings
