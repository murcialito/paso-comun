"""Listas blancas por tabla (historia #299, ADR 0073): la única fuente de los campos que se leen.

Del `.dbf` solo se piden estos campos (`dbf.iter_dbf_fields`); cualquier otro (también los de
titularidad o un NIF, si una descarga los trajera) ni se decodifica ni se nombra. `REFCAT` solo
sirve para casar con INSPIRE y nunca llega al informe.
"""

from collections.abc import Mapping

PARCEL_FIELDS: tuple[str, ...] = ("REFCAT", "PARCELA", "TIPO", "AREA", "FECHAALTA", "FECHABAJA")
LINE_FIELDS: tuple[str, ...] = ("TTGGSS", "FECHABAJA")
LABEL_FIELDS: tuple[str, ...] = ("TTGGSS", "ROTULO", "FECHABAJA")
MUNICIPALITY_FIELDS: tuple[str, ...] = ("DELEGACIO", "MUNICIPIO")
MAP_FIELDS: tuple[str, ...] = ("DELEGACIO", "MUNICIPIO", "TIPO")

MUNICIPALITY_CODE_LAYERS: tuple[str, ...] = ("PARCELA", "MASA", "SUBPARCE", "CONSTRU", "MAPA")
"""Capas que dan el código del municipio (`DELEGACIO` + `MUNICIPIO` del primer registro no
borrado), en este orden."""

MODEL_FIELDS: Mapping[str, frozenset[str]] = {
    "ALTIPUN": frozenset(
        {"NINTERNO", "MAPA", "ATRIBUTO", "TTGGSS", "COTA", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}
    ),
    "CARVIA": frozenset({"MAPA", "TTGGSS", "VIA", "DENOMINA", "FECHAALTA", "FECHABAJA"}),
    "CONSTRU": frozenset(
        {
            "NINTERNO",
            "MAPA",
            "DELEGACIO",
            "MUNICIPIO",
            "MASA",
            "HOJA",
            "PARCELA",
            "REFCAT",
            "CONSTRU",
            "TIPO",
            "COORX",
            "COORY",
            "NUMSYMBOL",
            "AREA",
            "FECHAALTA",
            "FECHABAJA",
            "PCAT1",
            "PCAT2",
        }
    ),
    "EJES": frozenset({"NINTERNO", "MAPA", "TTGGSS", "VIA", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}),
    "ELEMLIN": frozenset(
        {"NINTERNO", "MAPA", "TTGGSS", "VIA", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}
    ),
    "ELEMPUN": frozenset({"NINTERNO", "MAPA", "TTGGSS", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}),
    "ELEMTEX": frozenset(
        {"NINTERNO", "MAPA", "TTGGSS", "ROTULO", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}
    ),
    "ERRLIN": frozenset({"NINTERNO", "MAPA", "TTGGSS", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}),
    "HOJAS": frozenset({"NINTERNO", "MAPA", "HOJA", "FECHAALTA", "FECHABAJA"}),
    "LIMITES": frozenset({"NINTERNO", "MAPA", "TTGGSS", "NUMSYMBOL", "FECHAALTA", "FECHABAJA"}),
    "MAPA": frozenset(
        {
            "NINTERNO",
            "MAPA",
            "TIPO",
            "DELEGACIO",
            "MUNICIPIO",
            "PROYE",
            "TIPOMALLA",
            "ESTADO",
            "DESCRIP",
            "HAX",
            "HBX",
            "HCX",
            "HAY",
            "HBY",
            "HCY",
            "FECHAALTA",
            "FECHABAJA",
            "FECHAPUB",
            "COMENTA",
        }
    ),
    "MASA": frozenset(
        {
            "NINTERNO",
            "MAPA",
            "DELEGACIO",
            "MUNICIPIO",
            "MASA",
            "HOJA",
            "TIPO",
            "COORX",
            "COORY",
            "NUMSYMBOL",
            "AREA",
            "FECHAALTA",
            "FECHABAJA",
            "PCAT1",
            "PCAT2",
        }
    ),
    "PARCELA": frozenset(
        {
            "NINTERNO",
            "MAPA",
            "DELEGACIO",
            "MUNICIPIO",
            "MASA",
            "HOJA",
            "TIPO",
            "PARCELA",
            "REFCAT",
            "COORX",
            "COORY",
            "VIA",
            "NUMERO",
            "NUMERODUP",
            "NUMSYMBOL",
            "AREA",
            "FECHAALTA",
            "FECHABAJA",
            "PCAT1",
            "PCAT2",
        }
    ),
    "SUBPARCE": frozenset(
        {
            "NINTERNO",
            "MAPA",
            "DELEGACIO",
            "MUNICIPIO",
            "MASA",
            "HOJA",
            "PARCELA",
            "REFCAT",
            "SUBPARCE",
            "TIPO",
            "COORX",
            "COORY",
            "NUMSYMBOL",
            "FECHAALTA",
            "FECHABAJA",
            "AREA",
            "PCAT1",
            "PCAT2",
        }
    ),
}
"""Campos de las 14 tablas del modelo v2.0 (sección 3, pp. 6-12; `VÍA` como `VIA`). Solo para
contar campos presentes y fuera del modelo en el inventario (CA1)."""
