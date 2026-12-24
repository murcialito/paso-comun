"""Descargas manuales (captcha, certificado o Cl@ve) que ningún agente puede hacer (historia #962).

Catálogo fijo de las fuentes que descarga el fundador a mano y el estado de cada una según el
disco. Solo stdlib. Sin referencias catastrales, personas ni sociedades: solo producto, hoja y
municipio.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum


class Scope(Enum):
    MUNICIPALITY = "municipio"
    PROVINCE = "provincia"
    SHEET = "hoja"
    GENERAL = "documental"


class Level(Enum):
    REQUIRED = "necesaria"
    OPTIONAL = "opcional"


class DownloadState(Enum):
    PRESENT = "esta"
    MISSING = "falta"
    OPTIONAL_MISSING = "opcional-falta"
    UNCHECKED = "sin-comprobar"  # lista documental (#531): no se mira el disco


@dataclass(frozen=True)
class Municipality:
    ine_code: str
    name: str


# Piloto de 7 municipios más el lote de #961. Lista fija hasta que #961 haga el ámbito dato.
SCOPE_MUNICIPALITIES: tuple[Municipality, ...] = (
    Municipality("28013", "Aranjuez"),
    Municipality("28019", "Belmonte de Tajo"),
    Municipality("28040", "Ciempozuelos"),
    Municipality("28043", "Colmenar de Oreja"),
    Municipality("28052", "Chinchón"),
    Municipality("28091", "Morata de Tajuña"),
    Municipality("28147", "Titulcia"),
    Municipality("28157", "Valdelaguna"),
    Municipality("28170", "Villaconejos"),
    Municipality("28180", "Villarejo de Salvanés"),
)


@dataclass(frozen=True)
class ManualSource:
    id: str
    name: str
    url: str
    relative_path: str  # bajo data/raw/; en ámbito municipio, con `<ine>`
    scope: Scope
    level: Level
    blocks: str  # frase: qué bloquea (o por qué no bloquea)

    @property
    def blocking(self) -> bool:
        return self.level is Level.REQUIRED


MANUAL_SOURCES: tuple[ManualSource, ...] = (
    ManualSource(
        id="catastro_historico",
        name="Hojas de renovación del Catastro de rústica",
        url="https://www1.sedecatastro.gob.es/CartografiaHistorica/",
        relative_path="catastro_historico/<ine>/",
        scope=Scope.MUNICIPALITY,
        level=Level.OPTIONAL,
        blocks="no bloquea: el encaje a mano en curated/catastro_historico/ no lo exige (#961)",
    ),
    ManualSource(
        id="catastro_shapefile",
        name="Shapefile provincial del Catastro",
        url="https://www.sedecatastro.gob.es/Accesos/SECAccDescargaDatos.aspx",
        relative_path="catastro_shapefile/",
        scope=Scope.PROVINCE,
        level=Level.REQUIRED,
        blocks="bloquea el análisis de Catastro del municipio mientras falte",
    ),
    ManualSource(
        id="lidar_mdt02",
        name="MDT02 del LiDAR (CNIG)",
        url="https://centrodedescargas.cnig.es/CentroDescargas/modelos-digitales-terreno-mdt02",
        relative_path="lidar/originales/",
        scope=Scope.SHEET,
        level=Level.OPTIONAL,
        blocks="no bloquea: no entra en el método (#961)",
    ),
    ManualSource(
        id="minutas_mtn50",
        name="Originales de las minutas MTN50 (CNIG)",
        url="https://centrodedescargas.cnig.es/CentroDescargas/catalogo.do?Serie=MTN50",
        relative_path="ign_minutas/originales/",
        scope=Scope.SHEET,
        level=Level.OPTIONAL,
        blocks="no bloquea: el método usa el WMS de minutas",
    ),
    ManualSource(
        id="bopm",
        name="Boletines del BOPM (Biblioteca Digital de Madrid)",
        url="https://bibliotecadigital.madrid.org/",
        relative_path="bopm/",
        scope=Scope.GENERAL,
        level=Level.OPTIONAL,
        blocks="no bloquea: amplía el estado jurídico de las vías",
    ),
)

# Resto de la lista documental #531: líneas fijas sin comprobación de disco.
DOCUMENT_LIST_LINES: tuple[ManualSource, ...] = (
    ManualSource(
        id="pares",
        name="PARES: actas de deslinde y expedientes de vías pecuarias (AHN)",
        url="https://pares.cultura.gob.es/",
        relative_path="pares/",
        scope=Scope.GENERAL,
        level=Level.OPTIONAL,
        blocks="no bloquea: estado según la lista #531",
    ),
    ManualSource(
        id="archivo_regional",
        name="Archivo Regional de la Comunidad de Madrid (consulta única)",
        url="https://www.comunidad.madrid/servicios/cultura/archivo-regional",
        relative_path="archivo_regional/",
        scope=Scope.GENERAL,
        level=Level.OPTIONAL,
        blocks="no bloquea: conviene esperar a las respuestas del Fondo y del Área (#531)",
    ),
)


@dataclass(frozen=True)
class ManualDownloadStatus:
    source: ManualSource
    state: DownloadState
    municipalities: tuple[Municipality, ...]  # a quiénes sirve (uno en ámbito municipio)
    modified: date | None
    sheets: int  # ficheros presentes (hojas) en ámbito hoja; 0 si no aplica
