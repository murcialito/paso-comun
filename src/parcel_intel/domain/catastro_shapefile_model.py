"""Campos de las tablas del Shapefile de Catastro (historias #299 y #981, ADR 0075 y 0167).

Solo nombres de campo, ningún valor. `MODEL_FIELDS` es el modelo v2.0 del Catastro;
`UPLOAD_EXTRA_FIELDS` son los campos que la descarga real trae y el modelo no describe,
anotados tras la inspección local del 2026-12-24 (REGISTRY.md). Solo stdlib.
"""

from collections.abc import Mapping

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

UPLOAD_EXTRA_FIELDS: Mapping[str, frozenset[str]] = {
    "MAPA": frozenset({"DESC_PREC"}),
    "PARCELA": frozenset({"EJERCICIO", "NUM_EXP", "CONTROL"}),
    "SUBPARCE": frozenset({"ALTITUD", "PENDIENTE"}),
    "RUCULTIVO": frozenset({"DELEGACIO", "CC", "DENOMINA", "VUE_PIES", "REGADIO"}),
    "RUSUBPARCELA": frozenset(
        {
            "DELEGACIO",
            "MUNICIPIO",
            "REFCAT",
            "PCAT1",
            "PCAT2",
            "HOJA",
            "MASA",
            "PARCELA",
            "SUBPARCELA",
            "TIPOSUBP",
            "CC",
            "IP",
            "SUPERFICIE",
        }
    ),
}
"""Campos de la descarga real fuera del modelo v2.0, por capa (inspección local de #967,
2026-12-24): tres capas con campos de más y las dos capas que el modelo no describe
(`RUCULTIVO` y `RUSUBPARCELA`, «formato CAT»). Ninguno es de titularidad."""
