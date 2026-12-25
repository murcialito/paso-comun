"""Listas blancas por tabla (historia #299, ADR 0075): la única fuente de los campos que se leen.

Del `.dbf` solo se piden estos campos (`dbf.iter_dbf_fields`); cualquier otro (también los de
titularidad o un NIF, si una descarga los trajera) ni se decodifica ni se nombra. `REFCAT` solo
sirve para casar con INSPIRE y nunca llega al informe.
"""

from parcel_intel.domain.catastro_shapefile_model import MODEL_FIELDS

PARCEL_FIELDS: tuple[str, ...] = ("REFCAT", "PARCELA", "TIPO", "AREA", "FECHAALTA", "FECHABAJA")
LINE_FIELDS: tuple[str, ...] = ("TTGGSS", "FECHABAJA")
LABEL_FIELDS: tuple[str, ...] = ("TTGGSS", "ROTULO", "FECHABAJA")
MUNICIPALITY_FIELDS: tuple[str, ...] = ("DELEGACIO", "MUNICIPIO")
MAP_FIELDS: tuple[str, ...] = ("DELEGACIO", "MUNICIPIO", "TIPO")

MUNICIPALITY_CODE_LAYERS: tuple[str, ...] = ("PARCELA", "MASA", "SUBPARCE", "CONSTRU", "MAPA")
"""Capas que dan el código del municipio (`DELEGACIO` + `MUNICIPIO` del primer registro no
borrado), en este orden."""

__all__ = [
    "LABEL_FIELDS",
    "LINE_FIELDS",
    "MAP_FIELDS",
    "MODEL_FIELDS",
    "MUNICIPALITY_CODE_LAYERS",
    "MUNICIPALITY_FIELDS",
    "PARCEL_FIELDS",
]
