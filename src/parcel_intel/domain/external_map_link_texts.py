"""Textos de los enlaces a mapas externos de las fichas del backoffice (historia #682).

Son los textos que ve la revisora bajo el mapa de la ficha del candidato y de la del indicio:
título, rótulos de los cuatro botones, aviso de privacidad, nota de Street View y aviso de
imágenes de terceros. `EXTERNAL_MAP_LINK_TEXTS` es la única fuente en Python;
`TEXTOS_ENLACES_EXTERNOS` de `infra/revision-worker/public/js/config.js` es su copia y un test las
compara.

Sin bloqueo (acuerdo del fundador, 2026-12-07): mientras `EXTERNAL_MAP_LINK_TEXT_VALIDATION` sea
`None` el armado del backoffice NO falla y las fichas no pintan la sección
(`ENLACES_EXTERNOS_VALIDADOS = false` en `config.js`). Con la marca puesta, su huella debe ser la
de los textos y `ENLACES_EXTERNOS_VALIDADOS` debe ser `true`; un test lo comprueba. Solo stdlib.
"""

import hashlib
from datetime import date
from typing import Final

from parcel_intel.domain.public_card import TextValidation, banned_words_in

EXTERNAL_MAP_LINK_TEXTS: Final[dict[str, str]] = {
    "enlaces_titulo": "Imagen más reciente en otros servicios",
    "enlaces_google": "Google Maps (satélite)",
    "enlaces_streetview": "Street View",
    "enlaces_bing": "Bing Maps (aérea)",
    "enlaces_copernicus": "Copernicus Browser (Sentinel-2)",
    "enlaces_privacidad": (
        "Se abren en otra pestaña con las coordenadas del punto medio del tramo; "
        "el servicio externo las ve. No se envía ningún otro dato."
    ),
    "enlaces_streetview_nota": "Street View solo existe junto a vías con cobertura.",
    "enlaces_terceros": (
        "Imágenes de terceros, de fecha y calidad distintas: sirven para contrastar, no son prueba."
    ),
}
"""Todos los textos nuevos, por clave; todos entran en la huella."""

EXTERNAL_MAP_LINK_TEXT_VALIDATION: TextValidation | None = TextValidation(
    validated_by_founder=date(2026, 12, 7),
    validation_url="https://github.com/murcialito/paso-comun/issues/682#issuecomment-7495036955",
    text_hash="5468eac14659225125d52ea8430ca50c61bb1c5a0e13693c4232194a7c0e0dea",
)
"""Marca de aprobación del fundador de `EXTERNAL_MAP_LINK_TEXTS`; `None` hasta su visto bueno."""


def external_map_link_text_fingerprint() -> str:
    """Texto canónico de los textos: líneas `clave|texto` ordenadas por clave."""
    return "\n".join(
        f"{key}|{EXTERNAL_MAP_LINK_TEXTS[key]}" for key in sorted(EXTERNAL_MAP_LINK_TEXTS)
    )


def compute_external_map_link_text_hash() -> str:
    return hashlib.sha256(external_map_link_text_fingerprint().encode("utf-8")).hexdigest()


def external_map_link_text_problems() -> tuple[str, ...]:
    """Claves de los textos con una palabra vetada (`banned_words_in`); nunca el texto."""
    return tuple(
        f"{key}: texto con una palabra vetada"
        for key in sorted(EXTERNAL_MAP_LINK_TEXTS)
        if banned_words_in(EXTERNAL_MAP_LINK_TEXTS[key])
    )
