"""Esquema del fichero de casos de campo — historia #547, ADR 0125 (formato `casos_campo@1`).

`curated/validacion/campo/<ine>.json` es un derivado versionado en un repo **público**. Este
esquema es suyo y no toca el de `casos.json` (`casos_schema.py`), que está congelado:

- claves cerradas a todos los niveles; una clave desconocida se cuenta, no se nombra;
- toda cadena (claves incluidas), salvo el valor de `formato`, pasa antes la barrera de
  `archive_text_problem` y no puede llevar `@`;
- `municipio` = nombre del fichero; `uso` = `precision`;
- casos ordenados por (colección, id) y sin repetir; geometría `MultiLineString` en EPSG:25830
  de líneas abiertas de 2 puntos distintos o más, coordenadas finitas con 1 decimal como mucho;
- `resumen` con todos los motivos y que cuadra con los casos.

Las claves duplicadas, el tope de bytes y UTF-8 los comprueba `leer_documento`. Ningún mensaje
repite un valor: solo posiciones («caso 3») y nombres de campo conocidos. Stdlib `json`, sin
pydantic (sus errores repiten el valor de entrada).
"""

import json
import math
import re
from typing import Final

from parcel_intel.domain.archive_citation import archive_text_problem
from parcel_intel.domain.field_case import (
    DISCARD_REASONS,
    EXCLUSION_REASONS,
    FIELD_CASE_RESULT,
    FIELD_CASE_ROLES,
    FIELD_CASE_USE,
    FIELD_CASES_FORMAT,
    FIELD_LABELS,
)
from parcel_intel.domain.field_check import FIELD_COLLECTIONS, MONTH_RE, is_field_id

MAX_BYTES: Final = 2_000_000
SRID: Final = 25830
# Rango de EPSG:25830 para Madrid, como en `geometrias_curadas` y `casos_schema`.
_RANGO_X: Final = (300000.0, 600000.0)
_RANGO_Y: Final = (4400000.0, 4500000.0)

CLAVES_FICHERO: Final = ("formato", "municipio", "uso", "casos", "resumen")
CLAVES_CASO: Final = (
    "coleccion",
    "id",
    "etiqueta",
    "resultado",
    "mes",
    "rol",
    "huella_sha256",
    "geometria",
)
CLAVES_GEOMETRIA: Final = ("type", "srid", "coordinates")
CLAVES_RESUMEN: Final = ("positivo", "negativo", "fuera", "descartadas")

_CONOCIDAS: Final = frozenset(
    CLAVES_FICHERO
    + CLAVES_CASO
    + CLAVES_GEOMETRIA
    + CLAVES_RESUMEN
    + FIELD_COLLECTIONS
    + EXCLUSION_REASONS
    + DISCARD_REASONS
)
_PATRON_FICHERO: Final = re.compile(r"^([0-9]{5})\.json$")
_PATRON_SHA256: Final = re.compile(r"^[0-9a-f]{64}$")


class _ClaveRepetida(Exception):
    pass


def _sin_repetidas(pares: list[tuple[str, object]]) -> dict[str, object]:
    encontrado: dict[str, object] = {}
    for clave, valor in pares:
        if clave in encontrado:
            raise _ClaveRepetida
        encontrado[clave] = valor
    return encontrado


def leer_documento(datos: bytes) -> tuple[object, list[str]]:
    """Decodifica el fichero: tope de bytes, UTF-8, JSON y claves duplicadas. Devuelve el
    documento y los problemas (si hay alguno, el documento es `None`)."""
    if len(datos) > MAX_BYTES:
        return None, [f"el documento pasa de {MAX_BYTES} bytes"]
    try:
        texto = datos.decode("utf-8")
    except UnicodeDecodeError:
        return None, ["el documento no es UTF-8"]
    try:
        return json.loads(texto, object_pairs_hook=_sin_repetidas), []
    except _ClaveRepetida:
        return None, ["el documento tiene una clave repetida"]
    except json.JSONDecodeError as error:
        return None, [f"no es JSON válido (línea {error.lineno}, columna {error.colno})"]
    except RecursionError:
        return None, ["el documento está anidado demasiado hondo"]


def _nombre(clave: str) -> str:
    return clave if clave in _CONOCIDAS else "un campo"


def _barrera(valor: object, donde: str, campo: str, problemas: list[str]) -> None:
    """`archive_text_problem` y `@` en toda cadena, claves incluidas."""
    if isinstance(valor, str):
        problema = archive_text_problem(valor)
        if problema is not None:
            problemas.append(f"{donde}: {campo} {problema}")
        if "@" in valor:
            problemas.append(f"{donde}: {campo} contiene una @")
    elif isinstance(valor, dict):
        for clave, hijo in valor.items():
            _barrera(clave, donde, "una clave", problemas)
            _barrera(hijo, donde, _nombre(str(clave)), problemas)
    elif isinstance(valor, list):
        for hijo in valor:
            _barrera(hijo, donde, campo, problemas)


def _barrera_documento(datos: dict[str, object], problemas: list[str]) -> None:
    for clave, valor in datos.items():
        _barrera(clave, "el documento", "una clave", problemas)
        if clave == "formato":
            continue
        if clave == "casos" and isinstance(valor, list):
            for posicion, caso in enumerate(valor, start=1):
                _barrera(caso, f"caso {posicion}", "", problemas)
        else:
            _barrera(valor, "el documento", _nombre(clave), problemas)


def _claves(
    datos: dict[str, object], esperadas: tuple[str, ...], donde: str, problemas: list[str]
) -> bool:
    faltan = [clave for clave in esperadas if clave not in datos]
    desconocidas = len(set(datos) - set(esperadas))
    if faltan:
        problemas.append(f"{donde}: faltan {', '.join(faltan)}")
    if desconocidas:
        problemas.append(f"{donde}: {desconocidas} claves desconocidas")
    return not faltan and not desconocidas


def _entero(valor: object) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0


def _coordenada(valor: object) -> bool:
    return (
        isinstance(valor, int | float)
        and not isinstance(valor, bool)
        and math.isfinite(valor)
        and round(float(valor), 1) == valor
    )


def _problemas_geometria(geometria: object, donde: str, problemas: list[str]) -> None:
    if not isinstance(geometria, dict):
        problemas.append(f"{donde}: geometria debe ser un objeto")
        return
    if not _claves(geometria, CLAVES_GEOMETRIA, f"{donde}, geometria", problemas):
        return
    if geometria["type"] != "MultiLineString":
        problemas.append(f"{donde}: geometria debe ser MultiLineString")
    if geometria["srid"] != SRID or isinstance(geometria["srid"], bool):
        problemas.append(f"{donde}: geometria debe estar en EPSG:{SRID}")
    lineas = geometria["coordinates"]
    if not isinstance(lineas, list) or not lineas:
        problemas.append(f"{donde}: geometria sin líneas")
        return
    for numero, linea in enumerate(lineas, start=1):
        if not isinstance(linea, list) or len(linea) < 2:
            problemas.append(f"{donde}: la línea {numero} necesita 2 puntos o más")
            continue
        puntos: list[tuple[float, float]] = []
        for indice, punto in enumerate(linea, start=1):
            if not (
                isinstance(punto, list)
                and len(punto) == 2
                and _coordenada(punto[0])
                and _coordenada(punto[1])
            ):
                problemas.append(
                    f"{donde}: la línea {numero}, punto {indice}, no es un par [x, y] finito "
                    "con 1 decimal como mucho"
                )
                break
            x, y = float(punto[0]), float(punto[1])
            if not (_RANGO_X[0] <= x <= _RANGO_X[1] and _RANGO_Y[0] <= y <= _RANGO_Y[1]):
                problemas.append(
                    f"{donde}: la línea {numero}, punto {indice}, está fuera del rango de "
                    f"EPSG:{SRID}"
                )
                break
            puntos.append((x, y))
        else:
            if any(a == b for a, b in zip(puntos, puntos[1:], strict=False)):
                problemas.append(f"{donde}: la línea {numero} repite un punto consecutivo")
            elif puntos[0] == puntos[-1]:
                problemas.append(f"{donde}: la línea {numero} es cerrada; debe ser abierta")


def _problemas_caso(caso: object, posicion: int, problemas: list[str]) -> tuple[int, str] | None:
    """Valida un caso; devuelve su clave de orden si la colección y el id son válidos."""
    donde = f"caso {posicion}"
    if not isinstance(caso, dict):
        problemas.append(f"{donde}: debe ser un objeto")
        return None
    if not _claves(caso, CLAVES_CASO, donde, problemas):
        return None
    coleccion = caso["coleccion"]
    if not isinstance(coleccion, str) or coleccion not in FIELD_COLLECTIONS:
        problemas.append(f"{donde}: coleccion no reconocida")
        return None
    ident = caso["id"]
    if not is_field_id(coleccion, ident):
        problemas.append(f"{donde}: id no cumple el formato de su colección")
        return None
    assert isinstance(ident, str)
    if caso["etiqueta"] not in FIELD_LABELS:
        problemas.append(f"{donde}: etiqueta no reconocida")
    if caso["resultado"] != FIELD_CASE_RESULT:
        problemas.append(f"{donde}: resultado debe ser {FIELD_CASE_RESULT}")
    mes = caso["mes"]
    if not isinstance(mes, str) or MONTH_RE.fullmatch(mes) is None:
        problemas.append(f"{donde}: mes debe tener la forma AAAA-MM")
    if caso["rol"] not in FIELD_CASE_ROLES:
        problemas.append(f"{donde}: rol no reconocido")
    huella = caso["huella_sha256"]
    if not isinstance(huella, str) or _PATRON_SHA256.fullmatch(huella) is None:
        problemas.append(f"{donde}: huella_sha256 debe ser 64 hex minúsculas")
    _problemas_geometria(caso["geometria"], donde, problemas)
    return (FIELD_COLLECTIONS.index(coleccion), ident)


def _problemas_resumen(
    resumen: object, etiquetas: dict[str, list[object]], problemas: list[str]
) -> None:
    if not isinstance(resumen, dict):
        problemas.append("el documento: resumen debe ser un objeto")
        return
    if not _claves(resumen, FIELD_COLLECTIONS, "resumen", problemas):
        return
    for coleccion in FIELD_COLLECTIONS:
        donde = f"resumen de {coleccion}"
        bloque = resumen[coleccion]
        if not isinstance(bloque, dict):
            problemas.append(f"{donde}: debe ser un objeto")
            continue
        if not _claves(bloque, CLAVES_RESUMEN, donde, problemas):
            continue
        for clave in ("positivo", "negativo"):
            if not _entero(bloque[clave]):
                problemas.append(f"{donde}: {clave} debe ser un entero no negativo")
            elif bloque[clave] != etiquetas[coleccion].count(clave):
                problemas.append(f"{donde}: {clave} no cuadra con los casos")
        for clave, motivos in (("fuera", EXCLUSION_REASONS), ("descartadas", DISCARD_REASONS)):
            grupo = bloque[clave]
            if not isinstance(grupo, dict):
                problemas.append(f"{donde}: {clave} debe ser un objeto")
                continue
            if _claves(grupo, motivos, f"{donde}, {clave}", problemas) and not all(
                _entero(grupo[motivo]) for motivo in motivos
            ):
                problemas.append(f"{donde}: {clave} con un recuento no válido")


def problemas_casos_campo(datos: object, nombre_fichero: str) -> list[str]:
    """Todos los problemas de un documento `casos_campo@1` ya decodificado. Lista vacía si es
    válido. La barrera de textos va antes que la forma de cada campo."""
    if not isinstance(datos, dict):
        return ["el documento debe ser un objeto JSON"]
    problemas: list[str] = []
    _barrera_documento(datos, problemas)
    if problemas:
        return problemas
    if not _claves(datos, CLAVES_FICHERO, "el documento", problemas):
        return problemas
    if datos["formato"] != FIELD_CASES_FORMAT:
        problemas.append(f"el documento: formato debe ser {FIELD_CASES_FORMAT}")
    nombre = _PATRON_FICHERO.fullmatch(nombre_fichero)
    if nombre is None or datos["municipio"] != nombre.group(1):
        problemas.append("el documento: municipio no coincide con el nombre del fichero")
    if datos["uso"] != FIELD_CASE_USE:
        problemas.append(f"el documento: uso debe ser {FIELD_CASE_USE}")
    casos = datos["casos"]
    etiquetas: dict[str, list[object]] = {coleccion: [] for coleccion in FIELD_COLLECTIONS}
    if not isinstance(casos, list):
        problemas.append("el documento: casos debe ser una lista")
        return problemas
    orden: list[tuple[int, str]] = []
    for posicion, caso in enumerate(casos, start=1):
        clave = _problemas_caso(caso, posicion, problemas)
        if clave is None:
            continue
        assert isinstance(caso, dict)
        if clave in orden:
            problemas.append(f"caso {posicion}: (coleccion, id) repetido")
        elif orden and clave < orden[-1]:
            problemas.append(f"caso {posicion}: fuera de orden por coleccion e id")
        orden.append(clave)
        etiquetas[FIELD_COLLECTIONS[clave[0]]].append(caso["etiqueta"])
    _problemas_resumen(datos["resumen"], etiquetas, problemas)
    return problemas
