"""Dossier SINTÉTICO de un tramo (historia #190), reutilizable por #191, #192 y #193.

Todo es inventado: el tramo, su id público, las imágenes (un PNG de 1×1 y una firma JPEG
con relleno, que el dominio no decodifica), las URL y la cita normativa. No viene de
ninguna petición real ni de ningún candidato aprobado. Las fichas sí se construyen con
`build_candidate_card` y `build_card` sobre candidatos y discrepancias sintéticos, nunca a
mano, para que sus textos sean los validados por el fundador.
"""

import dataclasses
import struct
import zlib
from datetime import date
from typing import Any

from parcel_intel.domain.comparison_image import attribution_for
from parcel_intel.domain.cut_candidate import CutCandidate, SignalRef, SignalSupport
from parcel_intel.domain.cut_method import CUT_METHOD
from parcel_intel.domain.discrepancy import Discrepancy, Measurement, SourceRef, TrailRef
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.dossier import (
    Dossier,
    DossierIdentification,
    DossierImage,
    DossierImageOmission,
    DossierImageSeries,
    DossierImageWindow,
    DossierMap,
    DossierNormativeBlock,
    DossierNormativeCitation,
)
from parcel_intel.domain.dossier_inventory import (
    InventoryConnection,
    InventorySheet,
    InventoryWidth,
    InventoryWidthEntry,
    InventoryWidthValue,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_candidate_card import PublicCandidateCard, build_candidate_card
from parcel_intel.domain.public_card import PublicCard, build_card
from parcel_intel.domain.published_comparison import IMAGE_ALT_TEXT, OMISSION_TEXT


def _png_1x1() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)  # 1×1, 8 bits, RGB
    pixels = zlib.compress(b"\x00\xd5\x5e\x00")  # filtro 0 + un píxel
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")
    )


PNG_MINIMO = _png_1x1()
"""PNG 1×1 válido (sintético)."""
JPEG_MINIMO = b"\xff\xd8\xff\xe0" + b"\x00" * 60 + b"\xff\xd9"
"""Firma JPEG con relleno (sintético; no es una imagen decodificable)."""

MUNICIPIO_CODIGO = "28043"
MUNICIPIO_NOMBRE = "Colmenar de Oreja"
PUBLIC_ID = "5ad0c0ffee15b00b"  # inventado
FECHA_GENERACION = date(2026, 11, 28)

URL_VIA = "https://example.invalid/vias-pecuarias"
URL_CATASTRO = "https://example.invalid/catastro-cp"
URL_IGN = "https://example.invalid/red-transporte"
URL_PNOA = "https://example.invalid/pnoa-historico"
URL_BOE = "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7119"

_VIA = SourceRef(
    "via_pecuaria_oficial",
    Provenance(
        "idem_vias_pecuarias", URL_VIA, date(2026, 11, 26), "CC BY 4.0", Redistribution.PUBLIC
    ),
    date(2019, 5, 1),
)
_IGN = SourceRef(
    "ign_red_transporte",
    Provenance("ign_roadlink", URL_IGN, date(2026, 11, 26), "CC BY 4.0", Redistribution.PUBLIC),
    None,
)
_CATASTRO = Provenance("catastro_wfs_cp", URL_CATASTRO, date(2026, 11, 25), "INSPIRE v1.0")


def candidato_sintetico(*, con_catastro: bool) -> CutCandidate:
    signal = (
        SignalSupport(SignalRef("parcela_no_camino", 1, "dentro_de_cierre"), 0.6, 0.0, (_CATASTRO,))
        if con_catastro
        else SignalSupport(SignalRef("visibilidad_ortofoto", 1, "no_se_distingue"), 1.0, 0.0, ())
    )
    return CutCandidate(
        candidate_id="0" * 16,
        municipality_code=MUNICIPIO_CODIGO,
        subject=TrailRef("VP-1", _VIA),
        discrepancy_ids=("r1",),
        stretch=MultiLineGeometry(lines=(((0.0, 0.0), (300.0, 0.0)),), srid=25830),
        conditions=("dentro_de_cierre",) if con_catastro else ("no_se_distingue",),
        signals=(signal,),
        confidence=0.4,
        evidence=(Measurement("longitud_tramo_m", 300.0, "m"),),
        method=CUT_METHOD,
    )


def ficha_candidato(con_catastro: bool = True) -> PublicCandidateCard:
    return build_candidate_card(candidato_sintetico(con_catastro=con_catastro))


def ficha_discrepancia() -> PublicCard:
    discrepancy = Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=MultiLineGeometry(lines=(((0.0, 0.0), (100.0, 0.0)),), srid=25830),
        subject=TrailRef("VP-1", _VIA),
        counterpart_source=_IGN,
        counterpart_trails=(),
        confidence=0.6,
        evidence=(),
        criterion=CRITERION,
    )
    return build_card(discrepancy)


def provenance_imagen(**cambios: Any) -> Provenance:
    base = Provenance(
        "pnoa-historico", URL_PNOA, date(2026, 11, 27), "CC BY 4.0", Redistribution.PUBLIC
    )
    return dataclasses.replace(base, **cambios)


def imagen(
    period: str = "2023", period_start: int = 2023, vintage: Any = 2023, **cambios: Any
) -> DossierImage:
    base = DossierImage(
        content=PNG_MINIMO,
        mime_type="image/png",
        alt_text=IMAGE_ALT_TEXT.format(periodo=period),
        period=period,
        period_start=period_start,
        resolution_m=0.25,
        attribution=attribution_for(vintage),
        provenance=provenance_imagen(),
    )
    return dataclasses.replace(base, **cambios)


def imagen_1956(**cambios: Any) -> DossierImage:
    valores: dict[str, Any] = {
        "resolution_m": 0.5,
        "mime_type": "image/jpeg",
        "content": JPEG_MINIMO,
        **cambios,
    }
    return imagen("1956-1957", 1956, "AMS_1956-1957", **valores)


TRAZO_DOS_PARTES: tuple[tuple[tuple[float, float], ...], ...] = (
    ((12.0, 40.25), (100.5, 80.0), (200.0, 81.0)),
    ((210.0, 90.0), (300.0, 150.75)),
)


def serie_sintetica() -> DossierImageSeries:
    """Dos vistas; la primera con trazo de dos partes, imágenes fuera de orden (2023 antes
    de 1956-1957) y una franja sin cobertura."""
    first = DossierImageWindow(
        width_px=320,
        height_px=224,
        stretch_px=TRAZO_DOS_PARTES,
        images=(imagen(), imagen_1956()),
        omissions=(DossierImageOmission("1975", OMISSION_TEXT),),
    )
    second = DossierImageWindow(
        width_px=256,
        height_px=256,
        stretch_px=(((0.0, 128.0), (256.0, 128.0)),),
        images=(imagen("2006-2011", 2009, 2009, resolution_m=0.5),),
        omissions=(),
    )
    return DossierImageSeries(
        windows=(first, second), notes=("De 1991 a 1997: sin vuelo disponible.",)
    )


def mapa_sintetico() -> DossierMap:
    return DossierMap(
        width_px=400,
        height_px=300,
        lines_px=TRAZO_DOS_PARTES,
        scale_bar_px=80.0,
        scale_bar_m=100,
    )


def normativa_sintetica() -> DossierNormativeBlock:
    return DossierNormativeBlock(
        intro="Texto introductorio sintético de la normativa.",
        citations=(
            DossierNormativeCitation(
                heading="Ley 3/1995, de 23 de marzo, de Vías Pecuarias — Artículo 2",
                literal="Texto literal sintético de la cita.\nSegunda línea del literal.",
                attribution=("Fuente: BOE, texto consolidado", URL_BOE),
            ),
        ),
    )


def identificacion_sintetica(**cambios: Any) -> DossierIdentification:
    base = DossierIdentification(MUNICIPIO_CODIGO, MUNICIPIO_NOMBRE, PUBLIC_ID)
    return dataclasses.replace(base, **cambios)


# --- Ficha de inventario (historia #289), SINTÉTICA ---------------------------------
TRAZADO_TRES_PARTES: tuple[tuple[tuple[float, float], ...], ...] = (
    ((450000.0, 4435000.0), (450300.0, 4435400.0)),  # 500 m
    ((450300.0, 4435400.0), (450300.0, 4436000.0), (450900.0, 4436000.0)),  # 1.200 m
    ((451000.0, 4436000.0), (451012.0, 4436005.0)),  # 13 m; hueco de 100 m sin contar
)
"""Oráculo del diseño de #289 (R6): «1.713,0 m», inicio X 450000 / Y 4435000, fin X 451012 /
Y 4436005, «3 partes»."""

CODIGO_CON_NOMBRE = "COL-002-Camino de Uceda"
CONEXION_VIA = "Coincide con la Vereda sintética de prueba en 420 m del trazado."
CONEXION_IGN = "Conecta con 2 tramos de la red del IGN en sus extremos."
URL_ANCHURA = "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7119"
ANCHURA_VIA = "Vereda sintética"
ANCHURA_TIPO = "Vereda"
# Forma de #290 (ADR 0085): una vía con una anchura de orden (lleva su identificador BOE).
ANCHURA_TEXTO = "20,89 m según la orden BOE-A-9999-1 (texto sintético)"
ANCHURA_ATRIBUCION = ("Fuente: clasificación sintética de prueba", URL_ANCHURA)


def anchura_sintetica() -> InventoryWidth:
    """Anchura oficial sintética con la forma de #290: una vía y una anchura de orden."""
    value = InventoryWidthValue("orden", ANCHURA_TEXTO, None, ANCHURA_ATRIBUCION)
    return InventoryWidth((InventoryWidthEntry(ANCHURA_VIA, ANCHURA_TIPO, None, (value,)),))


def inventario_minimo(**cambios: Any) -> InventorySheet:
    """Una parte de 2 puntos y nada más."""
    base = InventorySheet(stretch_m=(((450000.0, 4435000.0), (450100.0, 4435000.0)),))
    return dataclasses.replace(base, **cambios)


def inventario_completo(**cambios: Any) -> InventorySheet:
    """Código con nombre, tres partes, dos conexiones (una de cada tipo, con cifras) y una
    anchura oficial sintética con su atribución."""
    base = InventorySheet(
        stretch_m=TRAZADO_TRES_PARTES,
        inventory_code=CODIGO_CON_NOMBRE,
        connections=(
            InventoryConnection("via_pecuaria", CONEXION_VIA),
            InventoryConnection("red_ign", CONEXION_IGN),
        ),
        official_width=anchura_sintetica(),
    )
    return dataclasses.replace(base, **cambios)


def dossier_sintetico(**cambios: Any) -> Dossier:
    """Dossier mínimo válido (ficha de tramo con Catastro, sin imágenes ni normativa)."""
    base = Dossier(
        identification=identificacion_sintetica(),
        card=ficha_candidato(con_catastro=True),
        generated_on=FECHA_GENERACION,
    )
    return dataclasses.replace(base, **cambios)
