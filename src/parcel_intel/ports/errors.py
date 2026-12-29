from collections.abc import Sequence

from parcel_intel.domain.orthophoto import HistoricalVintage
from parcel_intel.domain.rule import LlmUsage


class RoadNetworkError(Exception):
    """La respuesta del servicio de red de transporte (`roadlink`) no es
    utilizable: error HTTP, JSON malformado, estructura inesperada o
    resultado truncado -- historia #25. Nunca se devuelve una lista vacía
    en su lugar: "sin tramos" y "no se pudo consultar" son cosas distintas."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Respuesta de la red de transporte no utilizable: {detail}")
        self.detail = detail


class WatercourseDownloadError(Exception):
    """La descarga paginada de cauces de un bbox no se pudo completar (página
    ausente de la caché con --sin-red, respuesta ilegible, enlace `next` ajeno
    al servicio o más páginas del máximo) -- historia #257. Nunca se devuelve
    una lista parcial."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Descarga de cauces incompleta: {detail}")
        self.detail = detail


class NamedPlaceDownloadError(Exception):
    """La descarga paginada del NGBE de un bbox no se pudo completar (página ausente de la
    caché con --sin-red, respuesta ilegible, enlace `next` ajeno a la colección, id repetido
    con otro contenido o más páginas del máximo) -- historia #631. Nunca se devuelve una lista
    parcial y el detalle nunca lleva el contenido de una etiqueta."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Descarga del NGBE incompleta: {detail}")
        self.detail = detail


class NamedPlaceLicenseMissingError(Exception):
    """El NGBE llega sin licencia en su procedencia: no se deriva nada (historia #631)."""

    def __init__(self) -> None:
        super().__init__("El NGBE no trae licencia en su procedencia; no se deriva la capa")


class MunicipalBoundaryNotFoundError(Exception):
    """Alguno de los códigos INE pedidos no está en la respuesta del servicio
    de unidades administrativas -- historia #35. Nunca se devuelve una lista
    parcial de límites."""

    def __init__(self, missing_codes: Sequence[str]) -> None:
        self.missing_codes = tuple(missing_codes)
        super().__init__(f"Sin límite municipal para los códigos INE: {', '.join(missing_codes)}")


class ClippedGeometryHasHolesError(Exception):
    """El recorte de dos superficies produjo un polígono con huecos, que
    `Geometry` no modela: descartarlos en silencio rompería la suma de
    áreas -- historia #36."""

    def __init__(self, interior_rings: int) -> None:
        super().__init__(f"El recorte produjo {interior_rings} hueco(s), no modelados")
        self.interior_rings = interior_rings


class IncompleteWfsResponseError(Exception):
    """`numberMatched` de una respuesta WFS no coincide con las features
    parseadas: respuesta truncada o estructura inesperada -- historia #35."""

    def __init__(self, url: str, number_matched: int, number_parsed: int) -> None:
        super().__init__(
            f"Respuesta WFS incompleta: numberMatched={number_matched} pero se parsearon "
            f"{number_parsed} features ({url})"
        )
        self.url = url
        self.number_matched = number_matched
        self.number_parsed = number_parsed


class MunicipalBoundaryUnusableError(Exception):
    """La respuesta del servicio de unidades administrativas no es utilizable:
    error HTTP, XML malformado, estructura inesperada o un municipio pedido
    con huecos (`gml:interior`, no modelados) -- historia #35."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Límites municipales no utilizables: {detail}")
        self.detail = detail


class InvalidCadastralReferenceError(Exception):
    """La referencia catastral no tiene un formato reconocible (14 o 20 caracteres)."""

    def __init__(self, reference: str) -> None:
        super().__init__(f"Referencia catastral con formato no reconocido: {reference!r}")
        self.reference = reference


class ParcelNotFoundError(Exception):
    """No existe ninguna parcela para la referencia catastral dada."""

    def __init__(self, reference: str) -> None:
        super().__init__(
            f"No se encontró ninguna parcela para la referencia catastral: {reference!r}"
        )
        self.reference = reference


class ParcelNotCachedError(Exception):
    """No hay ningún informe cacheado para la referencia catastral dada.

    Señal de "cache miss" para `ParcelRepositoryPort.get_report` (ver ADR
    0005) — vive aquí, no en `adapters/postgis/`, porque `application/`
    necesita capturarla y solo puede importar `ports`/`domain`.
    """

    def __init__(self, reference: str) -> None:
        super().__init__(
            f"No hay ningún informe cacheado para la referencia catastral: {reference!r}"
        )
        self.reference = reference


class InvalidHistoricalVintageError(Exception):
    """El año o vuelo histórico pedido no está entre los confirmados en REGISTRY.md."""

    def __init__(self, vintage: object) -> None:
        super().__init__(f"Año o vuelo histórico no reconocido: {vintage!r}")
        self.vintage = vintage


class NoScenesAfterCloudFilterError(Exception):
    """Ninguna escena de Sentinel-2 encontrada para el bbox/rango de fechas
    pedidos pasa el umbral de nubosidad."""

    def __init__(
        self,
        bbox: tuple[float, float, float, float],
        start: object,
        end: object,
        max_cloud_cover_percent: float,
    ) -> None:
        super().__init__(
            f"Ninguna escena Sentinel-2 por debajo de {max_cloud_cover_percent}% de nubes "
            f"para bbox={bbox}, rango {start}..{end}"
        )
        self.bbox = bbox
        self.start = start
        self.end = end
        self.max_cloud_cover_percent = max_cloud_cover_percent


class InvalidBulletinDayError(Exception):
    """El día pedido no tiene formato AAAAMMDD válido (longitud, no numérico,
    o fecha de calendario inexistente). Se lanza antes de cualquier petición
    de red."""

    def __init__(self, day: str) -> None:
        super().__init__(f"Día de boletín con formato no reconocido: {day!r}")
        self.day = day


class BulletinNotPublishedError(Exception):
    """No hay sumario publicado para el día pedido (fin de semana, festivo, o
    fecha futura todavía sin publicar) — el proveedor no distingue estos
    casos (confirmado real en REGISTRY.md), así que tampoco este cliente."""

    def __init__(self, day: str) -> None:
        super().__init__(f"No hay sumario de boletín publicado para el día: {day!r}")
        self.day = day


class InvalidRuleLayerError(Exception):
    """La capa de evidencia pedida al flujo de autoría de reglas no es
    ninguno de los valores cerrados que `domain/rule.py` reconoce hoy
    (`dph_cauce`, `via_pecuaria`, `red_natura_plan`) -- historia 0019.
    Vive aquí, no en `adapters/deepseek/`, porque la lanza
    `AuthorRuleProposalUseCase` (`application/`), que solo puede
    importar `ports`/`domain` -- mismo criterio que
    `InvalidCadastralReferenceError`."""

    def __init__(self, layer: str) -> None:
        super().__init__(f"Capa de evidencia no reconocida para autoría de reglas: {layer!r}")
        self.layer = layer


class InvalidLlmProposalError(Exception):
    """La respuesta del LLM no se pudo interpretar como una propuesta de
    `Rule` válida (JSON inválido, campo fuera de los tipos cerrados, o
    `meters` incoherente con la capa pedida) -- historia 0019. Ninguna
    propuesta a medias llega a persistirse cuando se lanza este error."""

    def __init__(self, raw_content: str) -> None:
        super().__init__(
            f"La respuesta del LLM no es una propuesta de regla válida: {raw_content[:200]!r}"
        )
        self.raw_content = raw_content


class RuleProposalNotFoundError(Exception):
    """No hay ninguna propuesta `proposed` con ese identificador -- el
    identificador no existe, o ya fue revisada (aprobada/rechazada). Esta
    ambigüedad se acepta explícitamente para el MVP (ADR 0019), mismo
    nivel de rigor que `NoLandClassificationFoundError` ya acepta."""

    def __init__(self, identifier: str) -> None:
        super().__init__(
            f"No hay ninguna propuesta de regla pendiente con el identificador: {identifier!r}"
        )
        self.identifier = identifier


class HistoricTrailNotFoundError(Exception):
    """No existe ningún trazado histórico con ese identificador -- historia
    #19, ADR 0026. Vive aquí porque la capturará `application/` (#20)."""

    def __init__(self, identifier: str) -> None:
        super().__init__(f"No existe ningún trazado histórico con el identificador: {identifier!r}")
        self.identifier = identifier


class HistoricTrailNotPendingError(Exception):
    """No hay ningún trazado histórico `proposed` con ese identificador en la
    base: no existe o ya fue revisado -- historia #19, ADR 0026. Misma
    ambigüedad aceptada que `RuleProposalNotFoundError`."""

    def __init__(self, identifier: str) -> None:
        super().__init__(
            "No hay ningún trazado histórico pendiente de revisión con el identificador: "
            f"{identifier!r}"
        )
        self.identifier = identifier


class GeoreferenceUnitNotFoundError(Exception):
    """No existe ninguna unidad georreferenciada con ese `unit_id` -- historia
    #138, ADR 0044."""

    def __init__(self, unit_id: str) -> None:
        super().__init__(f"No existe ninguna unidad georreferenciada: {unit_id!r}")
        self.unit_id = unit_id


class TrailLayerUnavailableError(Exception):
    """No hay capa de trazados para esa fuente y municipio -- historia #31,
    ADR 0030. Significa solo "no hay capa" (p. ej. sin fichero derivado en
    caché). Cualquier otra excepción es un fallo real y no se convierte en
    "ausente": si se convirtiera, una fuente rota bajaría el número de
    discrepancias sin que nadie lo notara."""

    def __init__(self, source: str, municipality_code: str, reason: str) -> None:
        super().__init__(
            f"Sin capa de trazados {source!r} para el municipio {municipality_code}: {reason}"
        )
        self.source = source
        self.municipality_code = municipality_code
        self.reason = reason


class PublicUtilityForestLayerUnavailableError(Exception):
    """No hay capa derivada de montes de utilidad pública para ese municipio (historia
    #224, ADR 0067). Significa solo "no hay fichero"; un fichero que existe y no vale es
    un fallo real del adapter, nunca "ausente"."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(
            f"Sin capa de montes de utilidad pública para el municipio {municipality_code}: "
            f"{reason}"
        )
        self.municipality_code = municipality_code
        self.reason = reason


class WatercourseEasementLayerUnavailableError(Exception):
    """No hay capa derivada de servidumbre de cauces para ese municipio (historia #251,
    ADR 0072). Solo significa "no hay fichero"; uno que existe y no vale es un fallo real."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(
            f"Sin capa de servidumbre de cauces para el municipio {municipality_code}: {reason}"
        )
        self.municipality_code = municipality_code
        self.reason = reason


class NamedPlaceLayerUnavailableError(Exception):
    """No hay capa derivada del NGBE para ese municipio (historia #632). Solo significa
    "no hay fichero"; uno que existe y no vale es un fallo real."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"Sin capa del NGBE para el municipio {municipality_code}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class NamedPlaceTextsNotApprovedError(Exception):
    """La ficha del NGBE no tiene el visto bueno del fundador vigente (historia #632).
    Lleva la huella calculada para copiarla tras comprobar el texto."""

    def __init__(self, computed_hash: str) -> None:
        super().__init__(
            "el texto de la ficha del NGBE no tiene el visto bueno del fundador vigente; "
            f"huella calculada: {computed_hash}"
        )
        self.computed_hash = computed_hash


class TrailLayerFileError(Exception):
    """El fichero de una capa derivada existe pero no es válido (historia #315). `source` es
    el `SourceKind`. Vive aquí porque `publicar-candidatos` lo captura en `application/`,
    que no puede importar el error concreto del adapter (`TrailLayerFormatError`, que
    hereda de este). Su mensaje puede citar rutas y detalles de pydantic: quien lo capture
    para un mensaje público usa solo `source`."""

    source: str


class LivestockTrailLayerOutdatedError(TrailLayerFileError):
    """La capa derivada de vías pecuarias es anterior a #399: alguna pieza no trae
    `codigo_via` o `municipio_tramo` (ADR 0088 §2). Se regenera con
    `vias-pecuarias-municipios --sin-red`, que no cambia los ids."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(f"la capa de vías pecuarias de {municipality_code} es anterior a #399")
        self.source = "via_pecuaria_oficial"
        self.municipality_code = municipality_code


class DiscrepancyReportUnavailableError(Exception):
    """No hay informe de discrepancias escrito para ese municipio -- historia
    #94. Significa solo "no hay fichero"; un fichero corrupto es otro error."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(
            f"Sin informe de discrepancias para el municipio {municipality_code}: {reason}"
        )
        self.municipality_code = municipality_code
        self.reason = reason


class InternalReportRequiredError(Exception):
    """Se pidió el informe INTERNO de discrepancias y se leyó el publicable (redactado,
    sin las zonas de Catastro) -- historia #314. No hay trazo del que sacar imágenes."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"{municipality_code}: el informe es la variante publicable (redactada); "
            "hace falta el interno (data/derived/discrepancias/interno)"
        )
        self.municipality_code = municipality_code


class CutCandidateFileError(Exception):
    """El fichero de candidatos a corte existe pero no se puede leer o no cumple
    el formato -- historia #128. No equivale a «sin capas» (`None`)."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de candidatos a corte no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class CandidateFingerprintFileError(Exception):
    """Las huellas de los candidatos de un municipio no se pueden leer o no cumplen el
    formato -- historia #708, ADR 0127. No equivale a «sin huellas» (`None`). `detail` nombra
    campos, nunca valores del fichero."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Huellas de candidatos no válidas {path}: {detail}")
        self.path = path
        self.detail = detail


class NetworkPriorityFileError(Exception):
    """El informe de prioridad de red existe pero no se puede leer o no cumple el
    formato -- historia #212, ADR 0065. No equivale a «sin fichero» (`None`)."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Informe de prioridad de red no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class CandidateReviewFileError(Exception):
    """Un fichero de revisión de candidatos no cumple el formato -- historias #168 y
    #237, ADR 0047 y su enmienda: `curated/candidatos/<ine>/revision.json`,
    `curated/candidatos/<ine>/revisiones/<usuario>.json` o
    `curated/candidatos/revisoras.json`. Se rechaza entero. El detalle nombra campos,
    posiciones y `candidate_id` ya validados; nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de revisión de candidatos no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class YearObservationFileError(Exception):
    """El fichero de observaciones por vuelo (`curated/candidatos/<ine>/observaciones.json`)
    no cumple el formato -- historia #252, ADR 0063. Se rechaza entero. El detalle nombra
    campos, posiciones y `candidate_id` ya validados; nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de observaciones por vuelo no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class NormativeCatalogFileError(Exception):
    """El catálogo de citas normativas (`curated/normativa/catalogo.json`) falta o no
    cumple el formato -- historia #187, ADR 0060. Se rechaza entero (todo o nada). El
    detalle nombra el campo, la posición («cita 3») o el id ya validado; nunca el valor
    rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Catálogo de citas normativas no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class RecipientCatalogFileError(Exception):
    """El catálogo de destinatarios de los informes (`curated/informes/destinatarios.json`)
    falta o no cumple el formato `destinatarios@1` -- historia #568, ADR 0105. Se rechaza
    entero (todo o nada). El detalle nombra el campo y la posición («destinatario 3:
    nombre»); nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Catálogo de destinatarios no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class ArchiveCatalogFileError(Exception):
    """El catálogo de citas de archivo de un municipio (`curated/archivo/<ine>/pares.json`)
    no cumple el formato `catalogo_archivo@1` -- historia #623, ADR 0112. Se rechaza entero
    (todo o nada). El detalle nombra la posición y el campo («ficha 3: signatura»); nunca el
    valor rechazado ni el nombre de una clave desconocida."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Catálogo de archivo no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class HistoricalDocumentFileError(Exception):
    """El fichero de citas de documentos históricos del BOE
    (`curated/normativa/documentos_historicos.json`) no cumple el formato
    `documentos_historicos@1` -- historia #620. Se rechaza entero (todo o nada). El detalle
    nombra la posición y el campo («documento 2: paginas»); nunca el valor rechazado ni el
    nombre de una clave desconocida."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Documentos históricos no válidos {path}: {detail}")
        self.path = path
        self.detail = detail


class LegalWidthCatalogFileError(Exception):
    """El fichero de anchuras legales de un municipio
    (`curated/vias_pecuarias/<ine>/anchuras.json`) existe y no cumple el formato --
    historia #283, ADR 0073. Se rechaza entero; no equivale a «sin orden localizada»
    (`None`). El detalle nombra el campo y la posición («orden 2», «vía 3»); nunca el
    valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de anchuras legales no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class LegalStatusCatalogFileError(Exception):
    """El fichero de estado jurídico de un municipio
    (`curated/vias_pecuarias/<ine>/estado_juridico.json`) existe y no cumple el formato --
    historia #390, ADR 0082. Se rechaza entero; no equivale a «sin datos» (`None`). El
    detalle nombra el campo y la posición («disposición 2», «vía 1, acto 3»); nunca el
    valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de estado jurídico no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class CandidateInventoryFileError(Exception):
    """El fichero de códigos de inventario (`curated/candidatos/<ine>/inventario.json`)
    no cumple el formato -- historia #288, ADR 0047. Se rechaza entero. El detalle
    nombra campos y `candidate_id` ya validados; nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de inventario de candidatos no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class ComparisonManifestFileError(Exception):
    """El manifiesto de imágenes de comparación de un municipio existe pero no se
    puede leer, no cumple el formato o es de otro municipio -- historia #168. No
    equivale a «sin manifiesto» (`None`)."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Manifiesto de imágenes de comparación no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class ComparisonImageUnavailableError(Exception):
    """Una imagen del manifiesto de comparación no está en la caché cruda o no coincide con
    su sha256 -- historia #193. Nombra la franja y el motivo, nunca la ruta ni la URL."""

    def __init__(self, slot: str, reason: str) -> None:
        super().__init__(f"imagen de la franja {slot}: {reason}")
        self.slot = slot
        self.reason = reason


class MeasurementReportUnavailableError(Exception):
    """El informe de medición de `medir-candidatos` no existe, no se puede leer o le
    falta alguna clave que se usa -- historia #170, ADR 0048. El detalle nombra la clave,
    nunca su valor."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Informe de medición no disponible {path}: {detail}")
        self.path = path
        self.detail = detail


class NoLandClassificationFoundError(Exception):
    """Ningún polígono de clasificación de suelo intersecta el bbox pedido.
    El servicio no distingue "fuera de cobertura de la Comunidad de Madrid"
    de "hueco real dentro de la cobertura" — confirmado real en
    REGISTRY.md (ambos casos devuelven una FeatureCollection vacía
    idéntica, 200 OK, 0 features) — así que tampoco este cliente los
    distingue."""

    def __init__(self, bbox: tuple[float, float, float, float]) -> None:
        super().__init__(f"Ninguna clasificación de suelo encontrada para el bbox: {bbox}")
        self.bbox = bbox


class CadastralServiceError(Exception):
    """El servicio de Catastro respondió con una excepción o con una estructura
    inesperada -- historia #37. Nunca se cachea ni se devuelve como lista vacía."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Respuesta de Catastro no utilizable: {detail}")
        self.detail = detail


class AreaQueryLimitExceededError(Exception):
    """El bbox pedido supera el límite de área del proveedor (WFS de parcelas de
    Catastro: "Area of extension out of limits") -- historia #37."""

    def __init__(self, bbox: tuple[float, float, float, float]) -> None:
        super().__init__(f"El área pedida supera el límite del proveedor: {bbox}")
        self.bbox = bbox


class TruncatedAreaQueryError(Exception):
    """El proveedor devolvió menos elementos de los que dice haber encontrado
    (`numberReturned < numberMatched`): usarla perdería parcelas en silencio --
    historia #37."""

    def __init__(
        self, bbox: tuple[float, float, float, float], matched: int, returned: int
    ) -> None:
        super().__init__(
            f"Respuesta truncada para {bbox}: encontradas {matched}, devueltas {returned}"
        )
        self.bbox = bbox
        self.matched = matched
        self.returned = returned


class OrthophotoNotCoveredError(Exception):
    """El vuelo pedido no cubre la ventana (el WMS devuelve una imagen blanca
    sin error) -- historia #121, ADR 0042 §3. No es un fallo: la franja prueba
    el siguiente vuelo de su lista."""

    def __init__(self, vintage: HistoricalVintage) -> None:
        super().__init__(f"El vuelo {vintage!r} no cubre la ventana pedida")
        self.vintage = vintage


class RawImageMismatchError(Exception):
    """La imagen de trabajo de una unidad no es la que declara `unidad.json`:
    otro sha256, otras dimensiones o un sidecar que no cuadra con su cuerpo --
    historia #137, ADR 0043. Nunca se usa una imagen distinta de la declarada:
    los puntos de control se tomaron sobre aquella."""

    def __init__(self, unit_id: str, detail: str) -> None:
        super().__init__(f"Imagen de trabajo de {unit_id} no coincide con la declarada: {detail}")
        self.unit_id = unit_id
        self.detail = detail


class WorkingImageUnavailableError(Exception):
    """No hay imagen de trabajo en la caché y no se puede (o no se debe)
    descargar: modo sin red, o una unidad `original_cnig`, cuya descarga pasa
    por un captcha y la hace una persona -- historia #137."""

    def __init__(self, unit_id: str, detail: str) -> None:
        super().__init__(f"Imagen de trabajo de {unit_id} no disponible: {detail}")
        self.unit_id = unit_id
        self.detail = detail


class CuratedUnitNotFoundError(Exception):
    """Falta el directorio de una unidad en `curated/historico/` o alguno de
    sus tres ficheros -- historia #137."""

    def __init__(self, unit_id: str, detail: str) -> None:
        super().__init__(f"Sin entrada curada para la unidad {unit_id}: {detail}")
        self.unit_id = unit_id
        self.detail = detail


class EvidenceImageFormatError(Exception):
    """Una imagen de la evidencia no es un PNG de 8 bits no entrelazado que el
    decodificador propio sepa leer (p. ej. entrelazado, de 16 bits, un JPEG o un
    PNG corrupto) -- historia #140, ADR 0043 («Herramientas»: sin Pillow)."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Imagen de evidencia no legible: {detail}")
        self.detail = detail


class WatercourseLicenseMissingError(Exception):
    """Los cauces llegan sin licencia en su procedencia: no se deriva nada (historia #250)."""

    def __init__(self) -> None:
        super().__init__("Los cauces no traen licencia en su procedencia; no se deriva la capa")


class HistoricCoverageError(Exception):
    """Una unidad histórica no se puede usar en la cobertura de la tabla de convergencia
    (aprobación caducada, imagen ausente o distinta, fichero no válido) -- historia #313,
    ADR 0057. El motivo es siempre un texto fijo, sin mensajes ajenos."""

    def __init__(self, unit_id: str, reason: str) -> None:
        super().__init__(f"Cobertura histórica: la unidad {unit_id} no es utilizable: {reason}")
        self.unit_id = unit_id
        self.reason = reason


class PrivateDataUnavailable(Exception):
    """Sin acceso al repo de datos privados: sin `gh`, sin sesión o sin permisos
    (historia #295, ADR 0059). El mensaje es fijo: ni repo, ni rutas, ni `stderr` de `gh`."""

    def __init__(self) -> None:
        super().__init__("sin acceso al repo de datos privados")


class PrivateDataStoreError(Exception):
    """Cualquier otro fallo del almacén de datos privados (red, 5xx, tiempo agotado,
    respuesta ilegible) -- historia #295. El motivo es un texto fijo del adapter."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"fallo del almacén de datos privados: {reason}")
        self.reason = reason


class PrivateDataWriteConflictError(PrivateDataStoreError):
    """El fichero del repo privado cambió entre la lectura y la escritura (HTTP 409 o sha que
    no casa) -- historia #1106. No es `PrivateDataConflictError`, que es de lo local."""

    def __init__(self) -> None:
        super().__init__("conflicto al escribir en el repo privado")


class PrivateDataConflictError(Exception):
    """Lo que hay en `data/` no es lo del catálogo (fichero o registro distintos, enlace
    simbólico, ruta fuera de `data/`): no se sustituye nada -- historia #295."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"conflicto con lo local: {reason}")
        self.reason = reason


class PrivateDataArchiveError(Exception):
    """El `tar` de una entrada de datos privados no es utilizable: ilegible, con un miembro
    que sale de su destino, un enlace, un dispositivo o rutas repetidas -- historia #320.
    El motivo es un texto fijo: nunca nombres de miembros del archivo."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"archivo tar no válido: {reason}")
        self.reason = reason


class DossierSinkError(Exception):
    """No se pudo escribir el fichero de un dossier -- historia #192. El mensaje no
    incluye rutas ni contenido, solo el motivo."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"No se pudo escribir el dossier: {reason}")
        self.reason = reason


class ReportSinkError(Exception):
    """No se pudo escribir un informe por destinatario o su índice -- historia #571. El
    mensaje no incluye rutas ni contenido, solo el motivo."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"No se pudo escribir el informe: {reason}")
        self.reason = reason


class SigpacSourceUnavailableError(Exception):
    """Un recurso SIGPAC no está en la caché cruda con el modo sin red -- historia #239.
    `resource` es «feed de servicio», «feed del municipio» o «ZIP»; el mensaje dice cuál falta
    y su URL (CA3)."""

    def __init__(self, ine_code: str, resource: str, url: str) -> None:
        super().__init__(f"SIGPAC {ine_code}: falta en la caché el {resource} ({url})")
        self.ine_code = ine_code
        self.resource = resource
        self.url = url


class SigpacMunicipalityNotListedError(Exception):
    """Los feeds ATOM de SIGPAC no permiten resolver el ZIP de un municipio: el feed de
    servicio no lo lista, el código del título no coincide, el feed del municipio no trae
    exactamente un enlace Shapefile o un enlace sale de la IDEM -- historia #239 (CA4)."""

    def __init__(self, ine_code: str, detail: str) -> None:
        super().__init__(f"SIGPAC {ine_code}: {detail}")
        self.ine_code = ine_code
        self.detail = detail


class SheetPdfFormatError(Exception):
    """El PDF de una hoja de renovación no trae exactamente una imagen admitida
    (`DCTDecode` sin filtros encadenados, sin `/Decode`, sin cifrar, con orientación EXIF 1
    y por debajo del máximo de píxeles) -- historia #307, ADR 0074. El motivo va en el
    mensaje; nunca se vuelcan bytes ni rutas."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"PDF de hoja no admitido: {reason}")
        self.reason = reason


class SheetSourceUnavailableError(Exception):
    """Falta el PDF de una hoja de renovación -- historia #307, ADR 0074."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Hoja de renovación no disponible: {reason}")
        self.reason = reason


class CuratedSheetNotFoundError(Exception):
    """Falta la entrada curada de una hoja de renovación (el directorio, `hoja.json` o
    `cruces.csv`) -- historia #308, ADR 0074."""

    def __init__(self, unit_id: str, detail: str) -> None:
        super().__init__(f"Sin entrada curada para la hoja {unit_id}: {detail}")
        self.unit_id = unit_id
        self.detail = detail


class CuratedSheetFormatError(Exception):
    """Un fichero de la entrada curada de una hoja de renovación no tiene el formato cerrado
    -- historia #308. `path` es el nombre del fichero dentro de la unidad y `detail` nombra
    el campo; ninguno repite el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"{path}: {detail}")
        self.path = path
        self.detail = detail


class FittedSheetNotFoundError(Exception):
    """No hay `encaje.json` de una unidad en `data/derived/catastro_historico/<ine>/` --
    historia #437."""

    def __init__(self, unit_id: str) -> None:
        super().__init__(f"Sin encaje escrito para la hoja {unit_id}")
        self.unit_id = unit_id


class FittedSheetFormatError(Exception):
    """Un `encaje.json` no tiene el formato cerrado que lee #306 -- historia #437. `path` es
    `<unit_id>.encaje.json` y `detail` nombra el campo; ninguno repite el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"{path}: {detail}")
        self.path = path
        self.detail = detail


class SheetFitSinkError(Exception):
    """No se puede escribir el informe de encaje de una hoja (más de 200 000 bytes o ruta
    fuera de la raíz) -- historia #308. No queda nada escrito."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Informe de encaje no escrito: {reason}")
        self.reason = reason


class SigpacFormatError(Exception):
    """El ZIP SIGPAC no tiene la forma esperada (miembros, `.prj` que no es ETRS89
    geográficas, tipo de forma, número de registros, campo `USO_SIGPAC`, tamaño) --
    historia #239. El mensaje nunca repite valores del DBF."""

    def __init__(self, ine_code: str, detail: str) -> None:
        super().__init__(f"SIGPAC {ine_code}: formato no válido: {detail}")
        self.ine_code = ine_code
        self.detail = detail


class ShapefileInputError(Exception):
    """La entrada de `catastro-shapefile-informe` no existe o no tiene ningún `.shp` --
    historia #299 (CA7). El mensaje nombra la ruta, nunca un valor de un registro."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ShapefileFormatError(Exception):
    """Una capa de la descarga Shapefile de Catastro no se puede leer (DBF corrupto, recuentos
    distintos entre `.shp` y `.dbf`, campo de la lista blanca ausente, tipo de forma) --
    historia #299 (CA13). El mensaje nombra ruta, capa, campo o posición, nunca un valor."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ShapefileMunicipalityNotFoundError(Exception):
    """Ninguna unidad de la descarga tiene ese código de municipio -- historia #299."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(f"ninguna unidad de la descarga es del municipio {municipality_code}")
        self.municipality_code = municipality_code


class ShapefileAmbiguousMunicipalityError(Exception):
    """Dos unidades del mismo municipio y tipo (p. ej. dos descargas de fechas distintas) --
    historia #299 (CA13). El mensaje nombra las rutas."""

    def __init__(self, municipality_code: str, kind: str, paths: tuple[str, ...]) -> None:
        super().__init__(
            f"dos descargas del municipio {municipality_code} ({kind}): {', '.join(paths)}; "
            "deja solo una o pasa otra --entrada"
        )
        self.municipality_code = municipality_code
        self.kind = kind
        self.paths = paths


class EvidencePackageRejectedError(Exception):
    """Los paquetes de evidencia de un municipio no pasan la última barrera (lista blanca,
    formas de referencia, DNI/NIE/NIF, palabras vetadas o tope de bytes) -- historia #393,
    ADR 0080. Los problemas ya vienen sin valores: nombran el `candidate_id` y la ruta de la
    clave. No se ha escrito nada."""

    def __init__(self, municipality_code: str, problems: tuple[str, ...]) -> None:
        super().__init__(f"paquetes de {municipality_code} rechazados: " + "; ".join(problems[:20]))
        self.municipality_code = municipality_code
        self.problems = problems


class EvidencePackageWriteError(Exception):
    """No se pudieron escribir los paquetes de evidencia de un municipio -- historia #393.
    `detail` es fijo (el tipo de error), sin la ruta absoluta. El directorio anterior del
    municipio queda intacto."""

    def __init__(self, municipality_code: str, detail: str) -> None:
        super().__init__(f"no se pudieron escribir los paquetes de {municipality_code}: {detail}")
        self.municipality_code = municipality_code
        self.detail = detail


class BackofficeDeploymentRejectedError(Exception):
    """El directorio de despliegue del backoffice no se puede armar -- historia #436, ADR 0078
    §6. Los problemas nombran fichero y ruta de clave, nunca un valor. No se ha escrito nada."""

    def __init__(self, problems: tuple[str, ...]) -> None:
        super().__init__("despliegue rechazado: " + "; ".join(problems[:20]))
        self.problems = problems


class BackofficeDeploymentMissingPackagesError(Exception):
    """El municipio no tiene directorio de paquetes -- historia #436."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"el municipio {municipality_code} no tiene paquetes; ejecuta paquete-evidencia"
        )
        self.municipality_code = municipality_code


class StripSkeletonUnavailableError(Exception):
    """No se puede calcular el esqueleto de una parte de una franja: tras repararla no queda
    exactamente un polígono -- historia #458. Motivo fijo, sin coordenadas."""

    def __init__(self) -> None:
        super().__init__("esqueleto no disponible: la parte no es un único polígono válido")


class LivestockTrailCacheUnavailableError(Exception):
    """Falta o está rota la caché cruda de vías pecuarias o de límites del IGN -- historia
    #458. El composition root la traduce desde los errores de la caché (la aplicación no
    conoce errores de adapter, lección de #127)."""

    def __init__(self, municipality_code: str, detail: str) -> None:
        super().__init__(
            f"{municipality_code}: falta la caché de vías pecuarias o límites ({detail}); "
            "vuelve a ejecutar vias-pecuarias-municipios y discrepancias"
        )
        self.municipality_code = municipality_code
        self.detail = detail


class LayerMismatchError(Exception):
    """El informe de discrepancias cita una pieza de vía pecuaria que la caché no da para ese
    municipio -- historia #458. Motivo fijo: nunca repite un identificador."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"{municipality_code}: la caché de vías pecuarias no corresponde al informe; "
            "vuelve a ejecutar vias-pecuarias-municipios y discrepancias"
        )
        self.municipality_code = municipality_code


class StripReviewFileError(Exception):
    """Un fichero de revisión de indicios de franja no cumple el formato -- historia #534:
    `curated/franjas/<ine>/revisiones/<usuario>.json` o `curated/candidatos/revisoras.json`.
    Se rechaza entero. El detalle nombra campos, posiciones y `<señal>/<pieza>` ya
    validados; nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de revisión de franjas no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class IndicioReviewFileError(Exception):
    """Un fichero de revisión de indicios no cumple el formato -- historia #565:
    `curated/indicios/<ine>/revisiones/<usuario>.json` o `curated/candidatos/revisoras.json`.
    Se rechaza entero. El detalle nombra campos, posiciones y `tramo_id` ya validados;
    nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de revisión de indicios no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class StripSignalUnavailableError(Exception):
    """No hay fichero interno de una señal de franja para ese municipio -- historia #467.
    Significa solo «sin fichero»; uno que existe y no vale es `StripSignalFileError`."""

    def __init__(self) -> None:
        super().__init__("sin fichero de la señal de franja")


class StripSignalFileError(Exception):
    """El fichero de una señal de franja existe pero no es válido, es de otro municipio o
    de otro método -- historia #467. Mensaje fijo: sin ruta, ids ni valores."""

    def __init__(self) -> None:
        super().__init__("fichero de la señal de franja no válido")


class BackofficeExportFileError(Exception):
    """Una exportación del backoffice (`exportacion@1`) no se puede leer o no cumple el
    formato -- historia #418. Se rechaza entera. El mensaje público es solo `detail` (sin la
    ruta ni ningún valor del fichero); `entry` es para quien depura en local."""

    def __init__(self, entry: str, detail: str) -> None:
        super().__init__(detail)
        self.entry = entry
        self.detail = detail


class CandidateReviewSinkError(Exception):
    """No se pudieron escribir los ficheros `revisiones/<revisora>.json` de un municipio --
    historia #418. `revisiones/` queda como estaba. Motivo fijo, sin valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class ImportSummaryFileError(Exception):
    """No se pudo escribir o leer un `resumen_importacion@1` -- historia #709. Motivo fijo,
    sin valores ni rutas."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class HistoricSheetAnnotationFileError(Exception):
    """El fichero de anotaciones de hojas históricas
    (`curated/catastro_historico/<ine>/anotaciones.json`) no cumple el formato -- historia
    #306. Se rechaza entero. El detalle nombra campos, posiciones y `candidate_id` ya
    validados; nunca el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de anotaciones de hojas históricas no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class HistoricSheetImageError(Exception):
    """No se puede preparar la imagen de una hoja encajada (falta la imagen de trabajo, su
    sha256 o sus dimensiones no son las de `hoja.json`) o escribir su evidencia -- historia
    #306. El mensaje nombra la hoja, nunca rutas ni valores de la entrada."""

    def __init__(self, unit_id: str, detail: str) -> None:
        super().__init__(f"Hoja {unit_id}: {detail}")
        self.unit_id = unit_id
        self.detail = detail


class PlanningLayerUnavailableError(Exception):
    """No hay capa derivada de planeamiento (#398) para ese municipio -- historias #415 y
    #401. Significa solo "no hay fichero": en #415 los trozos salen `sin_datos` y no es
    fallo; al publicar (#401) es un fallo «sin capa»."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(
            f"Sin capa de planeamiento para el municipio {municipality_code}: {reason}"
        )
        self.municipality_code = municipality_code
        self.reason = reason


class PlanningLayerInvalidError(Exception):
    """El fichero de la capa de planeamiento existe pero no es el que escribe #398 --
    historia #415. Falla el municipio. El motivo nombra campos y posiciones, nunca el
    valor leído."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"capa de planeamiento: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class IndicioStretchFileUnreadableError(Exception):
    """El fichero INTERNO de tramos de indicio de un municipio existe pero no se puede leer
    o no cumple el formato de #458 -- historia #459. No equivale a «sin fichero» (`None`).
    El mensaje no lleva la ruta de datos ni ningún valor del fichero."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"Fichero de tramos de indicio no válido del municipio {municipality_code}"
        )
        self.municipality_code = municipality_code


class BuiltZoneFileUnreadableError(Exception):
    """El fichero INTERNO de zona edificada de un municipio existe pero no se puede leer o no
    cumple el formato de #414 (ADR 0084 §7) -- historia #416. No equivale a «sin fichero»
    (`None`). El mensaje lleva la ruta y ningún valor del fichero."""

    def __init__(self, path: str) -> None:
        super().__init__(f"Fichero de zona edificada no válido: {path}")
        self.path = path


class PlanningStretchFileUnreadableError(Exception):
    """El fichero INTERNO de planeamiento por trozo de un municipio existe pero no se puede
    leer o no cumple el formato de #415 (ADR 0096) -- historia #416. No equivale a «sin
    fichero» (`None`). El mensaje lleva la ruta y ningún valor del fichero."""

    def __init__(self, path: str) -> None:
        super().__init__(f"Fichero de planeamiento por trozo no válido: {path}")
        self.path = path


class PublishedIndicioFileError(ValueError):
    """El fichero publicado de indicios existe pero no se puede leer o no es un
    `FeatureCollection` válido -- historia #563. El motivo es fijo: nunca lleva valores."""


class IndicioPackageRejectedError(Exception):
    """Los paquetes de indicios de un municipio no pasan la última barrera (lista blanca,
    formas de referencia, DNI/NIE/NIF, ids internos, palabras vetadas o tope de bytes) --
    historia #563. Los problemas nombran el `tramo_id` y la ruta de la clave, nunca el valor.
    No se ha escrito nada."""

    def __init__(self, municipality_code: str, problems: tuple[str, ...]) -> None:
        super().__init__(
            f"paquetes de indicios de {municipality_code} rechazados: " + "; ".join(problems[:20])
        )
        self.municipality_code = municipality_code
        self.problems = problems


class IndicioPackageWriteError(Exception):
    """No se pudieron escribir los paquetes de indicios de un municipio -- historia #563.
    `detail` es fijo (el tipo de error). El directorio anterior queda intacto."""

    def __init__(self, municipality_code: str, detail: str) -> None:
        super().__init__(
            f"no se pudieron escribir los paquetes de indicios de {municipality_code}: {detail}"
        )
        self.municipality_code = municipality_code
        self.detail = detail


class BackofficeDeploymentMissingIndicioPackagesError(Exception):
    """El municipio no tiene directorio de paquetes de indicios -- historia #563."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"el municipio {municipality_code} no tiene paquetes de indicios; "
            "ejecuta paquete-indicios"
        )
        self.municipality_code = municipality_code


class BackofficeDeploymentMissingStripPackagesError(Exception):
    """El municipio no tiene directorio de paquetes de franjas -- historia #774."""

    def __init__(self, municipality_code: str) -> None:
        super().__init__(
            f"el municipio {municipality_code} no tiene paquetes de franjas; "
            "ejecuta paquete-franjas"
        )
        self.municipality_code = municipality_code


class IndicioExportFileError(Exception):
    """Una exportación de indicios del backoffice (`exportacion_indicios@1`) no se puede leer o
    no cumple el formato -- historia #566. Se rechaza entera. El mensaje público es solo
    `detail` (sin la ruta ni ningún valor del fichero); `entry` es para quien depura en local."""

    def __init__(self, entry: str, detail: str) -> None:
        super().__init__(detail)
        self.entry = entry
        self.detail = detail


class IndicioReviewSinkError(Exception):
    """No se pudieron escribir los ficheros `revisiones/<revisora>.json` de indicios de un
    municipio -- historia #566. `revisiones/` queda como estaba. Motivo fijo, sin valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class StripExportFileError(Exception):
    """Una exportación de franjas del backoffice (`exportacion_franjas@1`) no se puede leer o no
    cumple el formato -- historia #775. Se rechaza entera. El mensaje público es solo `detail`
    (sin la ruta ni ningún valor del fichero)."""

    def __init__(self, entry: str, detail: str) -> None:
        super().__init__(detail)
        self.entry = entry
        self.detail = detail


class StripReviewSinkError(Exception):
    """No se pudieron escribir los ficheros `revisiones/<revisora>.json` de franjas de un
    municipio -- historia #775. `revisiones/` queda como estaba. Motivo fijo, sin valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class StripFingerprintFileError(Exception):
    """El índice de paquetes de franjas (`indice_paquetes_franjas@1`) no se puede leer o no
    cumple el formato -- historia #775. El detalle nombra rutas de claves, nunca el valor."""

    def __init__(self, where: str, detail: str) -> None:
        super().__init__(f"{where}: {detail}")
        self.where = where
        self.detail = detail


class StreetDirectorySourceUnavailableError(Exception):
    """Un recurso del Callejero de la Comunidad de Madrid no está en la caché cruda con el modo
    sin red -- historia #624 (CA1). `resource` es «feed de servicio», «feed del dataset» o
    «ZIP»; el mensaje dice cuál falta y su URL."""

    def __init__(self, resource: str, url: str) -> None:
        super().__init__(f"Callejero: falta en la caché el {resource} ({url})")
        self.resource = resource
        self.url = url


class StreetDirectoryFeedError(Exception):
    """Los feeds ATOM del Callejero no permiten resolver el ZIP: entrada ausente o repetida,
    enlace fuera de la IDEM, feed del dataset sin exactamente un enlace Shapefile o `<rights>`
    distinto del literal de la licencia -- historia #624 (CA10)."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Callejero: feed no válido: {detail}")
        self.detail = detail


class StreetDirectoryFormatError(Exception):
    """El ZIP del Callejero no tiene la forma esperada o no trae viales de un municipio pedido
    -- historia #624 (CA6). El mensaje nunca repite valores del DBF (ni CDVIAL, ni nombre, ni
    tipo)."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Callejero: formato no válido: {detail}")
        self.detail = detail


class MunicipalityOutsideScopeError(Exception):
    """Se pidió un municipio que no es uno de los 7 del ámbito del primer hito -- historia #624
    (CA6). Se comprueba antes de pedir nada."""

    def __init__(self, ine_code: str) -> None:
        super().__init__(f"{ine_code} no es uno de los 7 municipios del ámbito")
        self.ine_code = ine_code


class StreetRoadLayerUnavailableError(Exception):
    """No hay capa interna de caminos del callejero (#624) para ese municipio -- historia
    #625. En `publicar-discrepancias` falla el municipio con la pista de regenerarla."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"Sin capa del callejero para el municipio {municipality_code}: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class StreetRoadLayerInvalidError(Exception):
    """El fichero de la capa del callejero existe pero no es el que escribe #624 -- historia
    #625. El motivo nombra campos y posiciones, nunca el valor leído."""

    def __init__(
        self, municipality_code: str, reason: str, *, other_municipality: bool = False
    ) -> None:
        super().__init__(f"capa del callejero: {reason}")
        self.municipality_code = municipality_code
        self.reason = reason
        self.other_municipality = other_municipality


class FrameNotServedError(Exception):
    """El WMS de la Fototeca no sirve el fotograma pedido (respuesta que no es PNG, como un
    `ServiceException` XML con 200) -- historia #626, CA3. No entra en la caché. El mensaje
    no repite la ruta ni el cuerpo."""

    def __init__(self) -> None:
        super().__init__("el WMS de la Fototeca no sirve el fotograma pedido")


class FrameOutsideImageError(Exception):
    """El recorte pedido tiene píxeles transparentes: la ventana sale de la imagen del
    fotograma -- historia #626, CA4."""

    def __init__(self) -> None:
        super().__init__("la ventana pedida sale del fotograma (píxeles transparentes)")


class HistoricFrameFileError(Exception):
    """Fallo de los ficheros de fotogramas (límites, destino prohibido, escritura) --
    historia #626, CA5. El mensaje nombra el límite, nunca el contenido."""


class FrameFootprintResponseError(Exception):
    """La respuesta `GetFeatureInfo` de la Fototeca no tiene la forma esperada -- historia
    #626. El mensaje nombra el campo, nunca el valor leído."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"respuesta de huellas de la Fototeca no válida: {detail}")
        self.detail = detail


class CuratedFrameFormatError(Exception):
    """Un fichero de `curated/fotogramas/` no tiene el formato cerrado -- historia #627.
    `path` es el nombre del fichero dentro de la unidad y `detail` nombra el campo; ninguno
    repite el valor rechazado."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"{path}: {detail}")
        self.path = path
        self.detail = detail


class HistoricFrameManifestError(Exception):
    """El manifiesto o una copia de trabajo de `data/derived/fotogramas/` no se puede leer o no
    casa con su sha256 -- historia #627. El mensaje nombra el campo, nunca el valor."""


class HistoricFrameEvidenceError(Exception):
    """La evidencia de un fotograma encajado no es coherente con el candidato o con sus
    ficheros (caducada, sin evidencia, sha256 distinto, formato no válido) -- historia #628.
    El mensaje nombra el vuelo y pide `fotogramas-candidatos encaje`; nunca el valor."""


class FieldCheckFileError(Exception):
    """Un fichero de comprobaciones de campo no cumple el formato -- historia #655, ADR 0123:
    `curated/campo/<ine>/<alias>.json`. Se rechaza el municipio entero. El detalle nombra
    campos, posiciones y ids ya validados; nunca el valor rechazado ni claves desconocidas."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de comprobaciones de campo no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class FieldCheckExportFileError(Exception):
    """Una exportación de campo del backoffice (`exportacion_campo@1`) no se puede leer o no
    cumple el formato -- historia #658. Se rechaza entera. El mensaje público es solo `detail`
    (sin la ruta ni ningún valor del fichero); `entry` es para quien depura en local."""

    def __init__(self, entry: str, detail: str) -> None:
        super().__init__(detail)
        self.entry = entry
        self.detail = detail


class FieldCheckSinkError(Exception):
    """No se pudo escribir `curated/campo/<ine>/` -- historia #658. El directorio queda como
    estaba. Motivo fijo, sin valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class BarrierSignalFileError(Exception):
    """El fichero interno de la señal `barrera_osm` existe pero no se puede leer o no cumple el
    formato -- historia #644, ADR 0121. No equivale a «sin fichero» (`None`)."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de barreras de OSM no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class FieldCaseFileError(Exception):
    """Un fichero de casos de campo (`curated/validacion/campo/<ine>.json`, `casos_campo@1`)
    existe y no es válido -- historia #547, ADR 0125. `detail` nombra posiciones y campos, nunca
    la ruta, el valor rechazado ni las claves desconocidas."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class FieldCaseSinkError(Exception):
    """No se pudo escribir `curated/validacion/campo/<ine>.json` -- historia #547. El fichero
    anterior queda como estaba. Motivo fijo, sin valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class InfrastructureCrossingFileError(Exception):
    """El fichero interno de cruces con infraestructura existe pero no se puede leer, es de otro
    formato o de otro municipio -- historia #745, ADR 0131. `reason` es un motivo fijo: nunca
    lleva la ruta ni un valor del fichero."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class InfrastructureCrossingWriteError(Exception):
    """No se pudo escribir el fichero interno de cruces con infraestructura -- historia #745.
    Texto fijo, sin rutas ni valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class WithdrawnPiecesFileError(Exception):
    """El fichero interno de trozos retirados existe pero no se puede leer, es de otro formato o
    de otro municipio -- historia #772, ADR 0136. `reason` es un motivo fijo: nunca lleva la ruta
    ni un valor del fichero."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class WithdrawnPiecesWriteError(Exception):
    """No se pudo escribir el fichero interno de trozos retirados -- historia #772. Texto fijo,
    sin rutas ni valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)


class StripPackageRejectedError(Exception):
    """Los paquetes de franjas de un municipio no pasan la última barrera (lista blanca,
    formas de referencia, DNI/NIE/NIF, `@`, titularidad o tope de bytes) -- historia #771.
    Los problemas nombran la ruta de la clave, nunca el valor. No se ha escrito nada."""

    def __init__(self, municipality_code: str, problems: tuple[str, ...]) -> None:
        super().__init__(
            f"paquetes de franjas de {municipality_code} rechazados: " + "; ".join(problems[:20])
        )
        self.municipality_code = municipality_code
        self.problems = problems


class StripPackageWriteError(Exception):
    """No se pudieron escribir los paquetes de franjas de un municipio -- historia #771.
    `detail` es fijo (el tipo de error). El directorio anterior queda intacto."""

    def __init__(self, municipality_code: str, detail: str) -> None:
        super().__init__(
            f"no se pudieron escribir los paquetes de franjas de {municipality_code}: {detail}"
        )
        self.municipality_code = municipality_code
        self.detail = detail


class RevisableIndicioWriteError(Exception):
    """No se pudo escribir ni borrar la colección revisable interna de un municipio -- historia
    #870, ADR 0153. Texto fijo, sin rutas ni valores."""


class ReviewTransferFileError(Exception):
    """Un fichero de traslado de revisiones no cumple el formato o no se puede escribir --
    historia #847, ADR 0148: `curated/<colección>/<ine>/traslados/<fecha>-<criterio>.json`.
    Los lectores de revisiones y de campo lo convierten en su propio error. El detalle es fijo;
    nunca repite un valor."""

    def __init__(self, path: str, detail: str) -> None:
        super().__init__(f"Fichero de traslado de revisiones no válido {path}: {detail}")
        self.path = path
        self.detail = detail


class RoadCrossingFileUnreadableError(Exception):
    """El fichero INTERNO de cruces con la red asfaltada existe pero no se puede leer o no
    cumple el formato de #850 (ADR 0150). El mensaje lleva la ruta y ningún valor."""

    def __init__(self, path: str) -> None:
        super().__init__(f"Fichero de cruces con la red asfaltada no válido: {path}")
        self.path = path


class PavedRoadLayerInvalidError(Exception):
    """La capa derivada de red asfaltada existe pero no es válida (historia #850). El motivo
    es fijo y no lleva valores."""

    def __init__(self, municipality_code: str, reason: str) -> None:
        super().__init__(f"Capa de red asfaltada no válida ({municipality_code}): {reason}")
        self.municipality_code = municipality_code
        self.reason = reason


class WatercourseZonesInvalidError(Exception):
    """La capa publicada de servidumbre de cauces existe pero no vale (otra clave, otro
    municipio, ids con hueco, huecos en un polígono, no redistribuible; historia #1009,
    ADR 0169). El motivo es fijo y no lleva rutas ni valores."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class WatercourseCrossingWriteError(Exception):
    """No se pudo escribir el fichero interno `cruce_cauce@1` (historia #1009, ADR 0169).
    Texto fijo, sin rutas ni valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class TandaTransferFileError(Exception):
    """El mapa de traslados de una tanda en revisión no se puede escribir -- historia #1043,
    ADR 0175. El detalle es fijo; nunca repite un valor."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Mapa de traslados de tanda no escrito: {detail}")
        self.detail = detail


class OsmRoadOverlapWriteError(Exception):
    """No se pudo escribir el fichero interno `vial_osm@1` (historia #1029, ADR 0171). Texto
    fijo, sin rutas ni valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class OsmRoadOverlapFileError(Exception):
    """El fichero interno `vial_osm@1` existe pero no vale (historia #1029). Texto fijo, sin
    rutas ni valores."""


class RuleCandidateReportWriteError(Exception):
    """No se pudo escribir el informe interno de reglas candidatas -- historia #1048.
    Texto fijo, sin rutas ni valores."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class AiSwitchedOffError(Exception):
    """La capa de IA está apagada (`config/ia.json`, ADR 0174). Motivo fijo: `apagada`,
    `sin_fichero` o `fichero_invalido`. No se llamó al proveedor ni se escribió en el registro."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"La IA está apagada ({reason})")
        self.reason = reason


class AiSpendingCapReachedError(Exception):
    """La petición habría superado un tope de gasto (`pasada` o `total`, ADR 0174). No se llamó
    al proveedor."""

    def __init__(self, cap: str) -> None:
        super().__init__(f"Tope de gasto de la IA alcanzado ({cap})")
        self.cap = cap


class InvalidLlmVisionReviewError(Exception):
    """La respuesta del modelo con visión no cumple el formato cerrado (ADR 0174). Texto fijo,
    sin la respuesta. Lleva el `LlmUsage` de la llamada, porque se pagó igualmente."""

    def __init__(self, usage: LlmUsage) -> None:
        super().__init__("La respuesta del modelo con visión no es válida")
        self.usage = usage


class TandaPreviousIndexError(Exception):
    """Los índices de paquetes de despliegues anteriores de una tanda no se pueden leer o no
    cumplen la barrera de índice -- historia #1081, ADR 0179 §4. El detalle es fijo; nunca
    repite un valor ni una ruta."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"Índices anteriores de tanda no válidos: {detail}")
        self.detail = detail


class GitWorkspaceError(Exception):
    """No se pudo consultar git (historia #1096). Sin valores ni rutas en el mensaje."""
