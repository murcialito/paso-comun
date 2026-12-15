"""Congelación del conjunto de validación (`docs/validacion/casos.json`). Historia #54.

Solo stdlib. Vive en producción (historia #125) y reutiliza el validador de `casos_schema`.

La huella es el SHA-256 de los bytes exactos de `casos.json`: cualquier byte distinto la cambia.
Cada congelación vive en un fichero `CONGELADO.md` (v1) o `CONGELADO-v<N>.md` (N >= 2); la versión
vigente es la de número más alto. Formato: líneas `clave: valor` bajo el título.

Desde `validacion-v2` (historia #549, ADR 0143) una congelación puede llevar además **partes**:
la huella de las geometrías curadas (`curated/validacion/geometrias/`) y la de los casos de campo
(`curated/validacion/campo/`), cada una por separado, y la del conjunto de las tres. `casos.json`
y `CONGELADO.md` (v1) no cambian.
"""

import datetime
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.adapters.validation_cases.casos_schema import validar_casos

MINIMO_TOTAL = 6
MINIMO_AMBITO = 2
PREFIJO_ETIQUETA = "validacion-v"
NOTA_FIJA = (
    "No ajustar umbrales de detección antes de esta fecha; "
    "cualquier cambio de casos exige una nueva versión con motivo."
)

_CLAVES_BASE: tuple[str, ...] = (
    "version",
    "fecha",
    "casos_total",
    "casos_ambito",
    "sha256",
    "etiqueta",
)
_CLAVES_PARTES: tuple[str, ...] = (
    "sha256_geometrias",
    "sha256_campo",
    "sha256_conjunto",
    "geometrias_total",
    "campo_casos",
)
HUELLA_VACIA = hashlib.sha256(b"").hexdigest()
"""Huella de una parte sin ficheros (o sin directorio): constante conocida, no error (CA6)."""
PARTES: tuple[str, ...] = ("casos.json", "geometrias", "campo")
_PATRON_FICHERO = re.compile(r"^CONGELADO(?:-v(\d+))?\.md$")
_PATRON_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ErrorCongelacion(Exception):
    """El conjunto no se puede congelar o el fichero de congelación no es válido."""


@dataclass(frozen=True)
class PartesCongeladas:
    """Huellas y recuentos de las partes fuera de `casos.json` (historia #549)."""

    sha256_geometrias: str
    sha256_campo: str
    sha256_conjunto: str
    geometrias_total: int  # geometrías curadas aplicadas al congelar (todas las del directorio)
    campo_casos: int  # casos de todos los ficheros casos_campo@1


@dataclass(frozen=True)
class OrigenPartes:
    """Lo que pasa quien congela: directorios de las partes y recuentos ya validados."""

    geometrias: Path
    campo: Path
    geometrias_total: int
    campo_casos: int


@dataclass(frozen=True)
class Congelado:
    version: int
    fecha: str
    casos_total: int
    casos_ambito: int
    sha256: str
    etiqueta: str
    motivo: str | None = None
    partes: PartesCongeladas | None = None  # None en v1 y en cualquier versión sin partes


def calcular_huella(path: Path) -> str:
    """SHA-256 hexadecimal de los bytes exactos del fichero (lectura binaria)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def huella_parte(directorio: Path) -> str:
    """Huella de una parte: SHA-256 de las líneas `"<sha256 del fichero>  <nombre>\\n"` (formato
    `sha256sum`) de los ficheros regulares `*.json` directamente en `directorio`, ordenados por
    nombre. El nombre entra en la huella. Sin directorio o sin `*.json`: `HUELLA_VACIA`."""
    if not directorio.is_dir():
        return HUELLA_VACIA
    ficheros = sorted(
        (p for p in directorio.iterdir() if p.suffix == ".json" and p.is_file()),
        key=lambda p: p.name,
    )
    if not ficheros:
        return HUELLA_VACIA
    texto = "".join(f"{calcular_huella(p)}  {p.name}\n" for p in ficheros)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def huella_conjunto(sha256_casos: str, sha256_geometrias: str, sha256_campo: str) -> str:
    """Huella del conjunto de las tres partes."""
    texto = f"casos.json {sha256_casos}\ngeometrias {sha256_geometrias}\ncampo {sha256_campo}\n"
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def contar_casos(casos: list[dict[str, object]]) -> tuple[int, int]:
    """(total, dentro del ámbito). Los casos `sintetico: true` no cuentan."""
    reales = [c for c in casos if c.get("sintetico") is not True]
    return len(reales), sum(1 for c in reales if c.get("ambito") == "hito")


def nombre_fichero(version: int) -> str:
    return "CONGELADO.md" if version == 1 else f"CONGELADO-v{version}.md"


def etiqueta_de(version: int) -> str:
    return f"{PREFIJO_ETIQUETA}{version}"


def cargar_casos(casos_path: Path) -> list[dict[str, object]]:
    """Lee `casos.json`, lo valida con el validador de #51 y devuelve sus casos."""
    try:
        datos: object = json.loads(casos_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ErrorCongelacion(f"no se puede leer {casos_path.name}: {error}") from error
    errores = validar_casos(datos)
    if errores:
        raise ErrorCongelacion(
            "casos.json no pasa el validador:\n" + "\n".join(f"- {e}" for e in errores)
        )
    assert isinstance(datos, dict)
    casos = datos["casos"]
    assert isinstance(casos, list)
    return [c for c in casos if isinstance(c, dict)]


def errores_de_minimos(total: int, ambito: int) -> list[str]:
    errores: list[str] = []
    if total < MINIMO_TOTAL:
        errores.append(f"no se cumple el mínimo de {MINIMO_TOTAL} casos totales: hay {total}")
    if ambito < MINIMO_AMBITO:
        errores.append(
            f"no se cumple el mínimo de {MINIMO_AMBITO} casos en el ámbito: hay {ambito}"
        )
    return errores


def render_congelado(
    version: int,
    fecha: str,
    total: int,
    ambito: int,
    huella: str,
    motivo: str | None = None,
    partes: PartesCongeladas | None = None,
) -> str:
    lineas = [
        "# Conjunto de validación congelado",
        "",
        f"version: {version}",
        f"fecha: {fecha}",
        f"casos_total: {total}",
        f"casos_ambito: {ambito}",
        f"sha256: {huella}",
        f"etiqueta: {etiqueta_de(version)}",
    ]
    if motivo is not None:
        lineas.append(f"motivo: {motivo}")
    if partes is not None:
        lineas += [
            f"sha256_geometrias: {partes.sha256_geometrias}",
            f"sha256_campo: {partes.sha256_campo}",
            f"sha256_conjunto: {partes.sha256_conjunto}",
            f"geometrias_total: {partes.geometrias_total}",
            f"campo_casos: {partes.campo_casos}",
        ]
    lineas += ["", NOTA_FIJA, ""]
    return "\n".join(lineas)


def leer_congelado(path: Path) -> Congelado:
    """Parsea un fichero de congelación; lanza `ErrorCongelacion` si está mal formado."""
    campos: dict[str, str] = {}
    for linea in path.read_text(encoding="utf-8").splitlines():
        clave, separador, valor = linea.partition(": ")
        if separador and clave in (*_CLAVES_BASE, "motivo", *_CLAVES_PARTES):
            campos[clave] = valor.strip()
    faltan = [c for c in _CLAVES_BASE if c not in campos]
    if faltan:
        raise ErrorCongelacion(f"{path.name}: faltan las claves {', '.join(faltan)}")
    try:
        version = int(campos["version"])
        total = int(campos["casos_total"])
        ambito = int(campos["casos_ambito"])
        datetime.date.fromisoformat(campos["fecha"])
    except ValueError as error:
        raise ErrorCongelacion(f"{path.name}: valor no válido: {error}") from error
    if _PATRON_SHA256.match(campos["sha256"]) is None:
        raise ErrorCongelacion(f"{path.name}: 'sha256' debe ser 64 caracteres hexadecimales")
    partes = _leer_partes(path.name, version, campos["sha256"], campos)
    return Congelado(
        version=version,
        fecha=campos["fecha"],
        casos_total=total,
        casos_ambito=ambito,
        sha256=campos["sha256"],
        etiqueta=campos["etiqueta"],
        motivo=campos.get("motivo"),
        partes=partes,
    )


def _leer_partes(
    nombre: str, version: int, sha256_casos: str, campos: dict[str, str]
) -> PartesCongeladas | None:
    """Las cinco claves de partes, todas o ninguna, y solo desde la versión 2."""
    presentes = [c for c in _CLAVES_PARTES if c in campos]
    if not presentes:
        return None
    if len(presentes) != len(_CLAVES_PARTES):
        faltan = [c for c in _CLAVES_PARTES if c not in campos]
        raise ErrorCongelacion(
            f"{nombre}: claves de partes incompletas; faltan {', '.join(faltan)}"
        )
    if version < 2:
        raise ErrorCongelacion(f"{nombre}: las partes solo se admiten desde la versión 2")
    for clave in ("sha256_geometrias", "sha256_campo", "sha256_conjunto"):
        if _PATRON_SHA256.match(campos[clave]) is None:
            raise ErrorCongelacion(f"{nombre}: '{clave}' debe ser 64 caracteres hexadecimales")
    recuentos: list[int] = []
    for clave in ("geometrias_total", "campo_casos"):
        texto = campos[clave]
        if not texto.isdigit():
            raise ErrorCongelacion(f"{nombre}: '{clave}' debe ser un entero no negativo")
        recuentos.append(int(texto))
    esperado = huella_conjunto(sha256_casos, campos["sha256_geometrias"], campos["sha256_campo"])
    if campos["sha256_conjunto"] != esperado:
        raise ErrorCongelacion(
            f"{nombre}: 'sha256_conjunto' no cuadra con las huellas de las partes"
        )
    return PartesCongeladas(
        sha256_geometrias=campos["sha256_geometrias"],
        sha256_campo=campos["sha256_campo"],
        sha256_conjunto=campos["sha256_conjunto"],
        geometrias_total=recuentos[0],
        campo_casos=recuentos[1],
    )


def partes_cambiadas(
    vigente: Congelado,
    casos_path: Path,
    *,
    geometrias: Path | None,
    campo: Path | None,
) -> tuple[str, ...]:
    """Partes (subconjunto ordenado de `PARTES`) cuya huella no coincide con la vigente. Con una
    vigente sin partes (v1) solo compara `casos.json`; una parte no pasada no se compara."""
    cambiadas: list[str] = []
    if calcular_huella(casos_path) != vigente.sha256:
        cambiadas.append("casos.json")
    if vigente.partes is not None:
        if geometrias is not None and huella_parte(geometrias) != vigente.partes.sha256_geometrias:
            cambiadas.append("geometrias")
        if campo is not None and huella_parte(campo) != vigente.partes.sha256_campo:
            cambiadas.append("campo")
    return tuple(cambiadas)


def versiones(directorio: Path) -> list[Congelado]:
    """Todas las congelaciones del directorio, ordenadas por versión.

    Exige que cada fichero declare la versión de su nombre, que las versiones sean
    consecutivas desde 1 y que desde la v2 haya un `motivo` no vacío.
    """
    encontrados: dict[int, Path] = {}
    for fichero in directorio.iterdir():
        coincidencia = _PATRON_FICHERO.match(fichero.name)
        if coincidencia is None:
            continue
        encontrados[int(coincidencia.group(1) or 1)] = fichero
    resultado: list[Congelado] = []
    for numero in sorted(encontrados):
        congelado = leer_congelado(encontrados[numero])
        nombre = encontrados[numero].name
        if congelado.version != numero:
            raise ErrorCongelacion(
                f"{nombre}: declara la versión {congelado.version}, "
                f"pero su nombre es de la {numero}"
            )
        if congelado.etiqueta != etiqueta_de(numero):
            raise ErrorCongelacion(f"{nombre}: la etiqueta debe ser {etiqueta_de(numero)}")
        if numero >= 2 and not (congelado.motivo or "").strip():
            raise ErrorCongelacion(f"{nombre}: desde la versión 2 hace falta un 'motivo' no vacío")
        resultado.append(congelado)
    for posicion, congelado in enumerate(resultado, start=1):
        if congelado.version != posicion:
            raise ErrorCongelacion(
                f"la versión {congelado.version} no sigue a la {posicion - 1}: "
                f"falta {nombre_fichero(posicion)}"
            )
    return resultado


def version_vigente(directorio: Path) -> Congelado:
    """La congelación de número más alto. `ErrorCongelacion` si no hay ninguna."""
    todas = versiones(directorio)
    if not todas:
        raise ErrorCongelacion(f"no hay ningún CONGELADO*.md en {directorio}")
    return todas[-1]


def congelar(
    casos_path: Path,
    fecha: datetime.date | None = None,
    destino: Path | None = None,
    *,
    version: int = 1,
    motivo: str | None = None,
    partes: OrigenPartes | None = None,
) -> Congelado:
    """Valida `casos.json`, comprueba los mínimos y devuelve el resumen de la congelación.

    Si se da `destino` (directorio) escribe ahí el fichero de la versión; `fecha` es
    entonces obligatoria. Ante cualquier error no escribe nada. Con `partes` (historia #549,
    solo desde la versión 2) añade la huella de las geometrías curadas, la de los casos de
    campo y la del conjunto; quien llama ya ha validado sus contenidos y da los recuentos.
    """
    casos = cargar_casos(casos_path)
    total, ambito = contar_casos(casos)
    errores = errores_de_minimos(total, ambito)
    if errores:
        raise ErrorCongelacion("; ".join(errores))
    if version >= 2 and not (motivo or "").strip():
        raise ErrorCongelacion("desde la versión 2 hace falta un motivo no vacío")
    if destino is not None and fecha is None:
        raise ErrorCongelacion("hace falta una fecha para escribir la congelación")
    if partes is not None and version < 2:
        raise ErrorCongelacion("las partes solo se congelan desde la versión 2")
    huella = calcular_huella(casos_path)
    congeladas: PartesCongeladas | None = None
    if partes is not None:
        if partes.geometrias_total < 0 or partes.campo_casos < 0:
            raise ErrorCongelacion("los recuentos de las partes no pueden ser negativos")
        sha_geometrias = huella_parte(partes.geometrias)
        sha_campo = huella_parte(partes.campo)
        congeladas = PartesCongeladas(
            sha256_geometrias=sha_geometrias,
            sha256_campo=sha_campo,
            sha256_conjunto=huella_conjunto(huella, sha_geometrias, sha_campo),
            geometrias_total=partes.geometrias_total,
            campo_casos=partes.campo_casos,
        )
    resultado = Congelado(
        version=version,
        fecha=fecha.isoformat() if fecha is not None else "",
        casos_total=total,
        casos_ambito=ambito,
        sha256=huella,
        etiqueta=etiqueta_de(version),
        motivo=motivo if version >= 2 else None,
        partes=congeladas,
    )
    if destino is not None:
        texto = render_congelado(
            version, resultado.fecha, total, ambito, resultado.sha256, resultado.motivo, congeladas
        )
        (destino / nombre_fichero(version)).write_text(texto, encoding="utf-8")
    return resultado


def comprobar_integridad(
    directorio: Path,
    casos_path: Path,
    *,
    geometrias: Path | None = None,
    campo: Path | None = None,
) -> list[str]:
    """Errores de integridad del conjunto frente a su última congelación (vacía = íntegro).

    Sin ningún `CONGELADO*.md` solo exige que `casos.json` sea válido. Con `geometrias` o
    `campo` y una vigente con partes (historia #549) añade un error por cada parte cambiada,
    nombrándola; sin ids ni rutas.
    """
    try:
        casos = cargar_casos(casos_path)
    except ErrorCongelacion as error:
        return [str(error)]
    try:
        todas = versiones(directorio)
    except ErrorCongelacion as error:
        return [str(error)]
    if not todas:
        return []
    vigente = todas[-1]
    errores: list[str] = []
    if calcular_huella(casos_path) != vigente.sha256:
        errores.append(
            f"casos.json ha cambiado desde la versión {vigente.version}: la huella no coincide. "
            f"Hay que crear {nombre_fichero(vigente.version + 1)} con el motivo del cambio"
        )
    if vigente.partes is not None:
        for parte in partes_cambiadas(vigente, casos_path, geometrias=geometrias, campo=campo):
            if parte != "casos.json":
                errores.append(
                    f"{parte} ha cambiado desde {vigente.etiqueta}: la huella no coincide. "
                    f"Hay que crear {nombre_fichero(vigente.version + 1)} con el motivo del cambio"
                )
    total, ambito = contar_casos(casos)
    errores.extend(errores_de_minimos(total, ambito))
    return errores
