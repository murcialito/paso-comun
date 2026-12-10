// Configuración de la ficha del backoffice (historia #394, ADR 0086). Solo datos: sin imports,
// sin DOM, sin la librería de mapas.
//
// Los fondos del mapa son copia de `CONFIG.fondos` del visor (`site/config.js`); un test los
// compara con el original. Nada de este directorio va a `site/`.

// Municipios con paquetes en el despliegue (fase 1, ADR 0078 §9). ⚑ Se amplía cuando haya
// paquetes de otro municipio.
export const MUNICIPIOS = Object.freeze(["28043"]);

// Ruta de los paquetes en el despliegue (los coloca el armado de #436, nunca el repositorio).
export const RUTA_PAQUETES = "/paquetes/";

// Copia de `CONFIG.fondos` de site/config.js (historia #185, ADR 0051).
export const FONDOS = Object.freeze([
  Object.freeze({
    id: "mapa",
    titulo: "Mapa",
    url: "https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBase-gris&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}",
    minZoom: 5,
    maxZoom: 19,
    atribuciones: Object.freeze(["IGNBase-gris CC BY 4.0 scne.es"]),
  }),
  Object.freeze({
    id: "ortofoto",
    titulo: "Ortofoto",
    url: "https://www.ign.es/wmts/pnoa-ma?service=WMTS&request=GetTile&version=1.0.0&layer=OI.OrthoimageCoverage&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}",
    minZoom: 5,
    maxZoom: 19,
    rotulos:
      "https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBaseOrto&style=default&tilematrixset=GoogleMapsCompatible&format=image/png&tilematrix={z}&tilerow={y}&tilecol={x}",
    atribuciones: Object.freeze([
      "PNOA 2023 CC-BY 4.0 scne.es",
      "MosaicoSentinel2 2018-2026 CC-BY 4.0 ign.es",
      "IGNBaseOrto CC BY 4.0 scne.es",
    ]),
  }),
]);

// En la ficha se lee el terreno: el fondo inicial es la ortofoto.
export const FONDO_INICIAL = "ortofoto";

// Textos fijos de la interfaz. Internos del backoffice, sin validación por hash (ADR 0086);
// pasan el veto de palabras de `banned_words_in`.
export const TEXTOS = Object.freeze({
  titulo: "Paso Común — revisión",
  // Copia del aviso del paquete (`PACKAGE_NOTICE`, ADR 0080); un test lo compara.
  aviso:
    "Indicio a verificar, no es un dictamen. Uso interno del backoffice de revisión: no se publica.",
  sinDatos: "Sin datos: ",
  cargando: "Cargando la evidencia del tramo…",
  errorFicha:
    "No se pudo mostrar la ficha de este tramo: el enlace no es válido o su paquete de evidencia no está en este despliegue o no corresponde a la lista.",
  volverALista: "Volver a la lista de tramos",
  errorLista: "No hay paquetes de este municipio en este despliegue.",
  // El mismo literal que el visor (`CONFIG.textos.imagenNoDisponible`).
  imagenNoDisponible: "Imagen no disponible",
  enlaceNoAdmitido: "enlace no admitido: no es un servicio oficial de la lista",
  mapaBaseNoDisponible:
    "Mapa base no disponible ahora mismo: las capas se dibujan sobre fondo neutro.",
  mostrarTrazo: "Mostrar el trazo",
  actual: "actual",
  sinPrioridad: "sin prioridad: ",
  listaTitulo: "Tramos a verificar",
  listaNota:
    "Cola de revisión, en el orden de la prioridad de red (después, confianza). Cada tramo es un indicio a verificar; el estado es el tuyo.",
  colaCargando: "Cargando la cola de revisión…",
  errorDecisiones:
    "No se pudieron leer tus decisiones: el estado de cada tramo no está disponible. Recarga la página.",
  estadoNoDisponible: "estado no disponible",
  estadoRotulo: "Tu estado",
  posicion: "Nº",
  resumenTitulo: "Resumen por estado",
  soloPendientes: "Solo pendientes",
  soloRevisar: "Solo a revisar de nuevo",
  avisoHuerfanas:
    "{n} de tus decisiones son de elementos que ya no existen o cambiaron de identificador; no se pueden volver a abrir desde aquí",
  verFicha: "Abrir la ficha",
  estados: Object.freeze({
    pendiente: "Pendiente: aún no has decidido este tramo a verificar",
    dudoso: "Dudoso: lo miras después (cuenta como sin decidir)",
    aprobado: "Aprobado como tramo a verificar",
    rechazado: "Rechazado",
    caducada: "Decisión caducada: la evidencia cambió, hay que volver a decidir",
    completo: "Completo: ya tiene su revisión; no puedes decidirlo",
    en_disputa: "En disputa: pendiente de tu desempate",
  }),
  estadosCortos: Object.freeze({
    pendiente: "Pendiente",
    dudoso: "Dudoso",
    aprobado: "Aprobado",
    rechazado: "Rechazado",
    caducada: "Caducada",
    completo: "Completo",
    en_disputa: "En disputa",
  }),
  decisionTitulo: "Tu decisión",
  decisionIntro:
    "Decides si este indicio queda como tramo a verificar. Tu decisión se guarda con tu identidad, la hora y la huella de la evidencia que tienes abierta; no la ve ninguna otra revisora.",
  aprobar: "Aprobar como tramo a verificar",
  rechazar: "Rechazar",
  dudoso: "Dudoso (lo miro después)",
  notaRotulo: "Nota (obligatoria para rechazar y para desempatar)",
  notaContador: "{n} de 500",
  decisionPropia: "Tu decisión vigente: ",
  decisionPropiaCaducada: "Tu última decisión es de una evidencia anterior y ya no vale: ",
  decisionSin: "Todavía no has decidido este tramo.",
  decisionRegistrada: "Decisión registrada: ",
  cerradoTexto:
    "Este tramo ya tiene su revisión completa: no puedes registrar otra decisión.",
  desempateTitulo: "Desempate: las dos decisiones en disputa",
  desempateNota:
    "Eres quien desempata. Estas son las decisiones que están en disputa; tu nota es obligatoria.",
  enviando: "Enviando…",
  notaObligatoria: "La nota es obligatoria para rechazar y para desempatar. Escríbela antes de enviar.",
  notaLarga: "La nota pasa de 500 caracteres. Acórtala antes de enviar.",
  errores: Object.freeze({
    huella_caducada:
      "La evidencia de este tramo ha cambiado desde que abriste la ficha. No se ha registrado tu decisión: recarga la página y vuelve a revisarla.",
    revision_completa:
      "Este tramo ya tiene su revisión completa. No se ha registrado tu decisión.",
    nota_no_valida:
      "La nota no es válida: debe tener texto, no pasar de 500 caracteres y no contener referencias de parcela ni otros datos que no se admiten. No se ha registrado tu decisión.",
    conflicto:
      "Otra petición se cruzó con la tuya y no se ha registrado tu decisión. Recarga la página y vuelve a intentarlo.",
    sin_permiso:
      "Tu sesión no puede registrar decisiones. No se ha registrado nada.",
    red: "No se pudo contactar con el servidor. No se sabe si se registró tu decisión: recarga la página y comprueba tu estado antes de repetirla.",
    general:
      "El servidor no pudo registrar tu decisión. Recarga la página y vuelve a intentarlo.",
  }),
  municipio: "Municipio",
  candidato: "Tramo",
  huella: "Huella",
  metodo: "Método",
  condiciones: "Condiciones",
  confianza: "Confianza",
  longitud: "Longitud",
  puntuacion: "Prioridad",
  secciones: Object.freeze({
    resumen: "Resumen",
    mapa: "Mapa del tramo",
    imagenes: "Serie de ortofotos",
    parcelas_camino: "Parcelario de Catastro por fecha",
    senales: "Señales y evidencia",
    discrepancias: "Discrepancias base",
    medicion: "Medición del método",
    convergencia: "Convergencia de fuentes",
    parcelas_franja: "Parcelas dentro de la franja (uso interno)",
    prioridad: "Prioridad de red",
    desaparicion: "Intervalo de desaparición",
    conexiones: "Conexiones",
    hojas_renovacion: "Hojas de renovación",
    procedencias: "Procedencias",
  }),
  capas: Object.freeze({
    tramo: "Tramo a verificar",
    vias_pecuarias: "Vías pecuarias",
    camino_actual: "Camino actual (IGN)",
    camino_asfaltado: "Camino asfaltado (IGN)",
    zonas: "Zonas de discrepancia",
  }),
  fondo: "Fondo",
  capasMapa: "Capas",
  leyendaProcedencia: "Procedencia de las capas",
  zonasEnMapa: "{n} en el mapa (del informe interno de discrepancias)",
  anchuraLegal: "Anchura legal: ",
  historiaParcelas: "Historia de las parcelas de camino",
  evidencia: "Evidencia",
  version: "versión",
  apoya: "apoya",
  fraccionApoyo: "fracción de apoyo",
  fraccionSinDato: "fracción sin dato",
  contraparte: "contraparte",
  sinDiscrepancias: "Ningún registro base.",
  resultado: "resultado",
  pesos: "Pesos aplicados",
  clave: "clave",
  peso: "peso",
  veces: "veces",
  visible: "Visible",
  noVisible: "No visible",
  franja: Object.freeze({
    via: "Vía",
    catastro: "Catastro",
    sigpac: "SIGPAC",
    coincidencia: "Coincidencia",
    tramo: "Coincidencia del tramo",
    confianza: "confianza",
    fraccion: "fracción",
    valores: Object.freeze({
      indicio: "indicio",
      sin_indicio: "sin indicio",
      no_evaluable: "no evaluable",
      sin_cobertura: "sin cobertura",
    }),
    coincidencias: Object.freeze({
      convergente: "convergente",
      solo_catastro: "solo Catastro",
      solo_sigpac: "solo SIGPAC",
      ninguna: "ninguna",
      no_comparable: "no comparable",
      no_convergente: "ninguna pieza convergente",
    }),
  }),
  sinConexiones: "Ninguna conexión con las capas publicadas.",
  hojasRemite:
    "Lo que dicen hoy las planimetrías y minutas históricas está en las filas de la tabla de convergencia.",
  omitidas: "Franjas sin imagen",
  metrosPorPixel: "≈ {n} m/píxel",
  fuente: "fuente",
  url: "url",
  fechaDescarga: "fecha de descarga",
  consultas: "{n} consultas",
  licencia: "licencia",
  cita: "cita",
  avisoRotulo: "aviso",
  sinLicencia: "sin licencia declarada",
  conjunto: "conjunto",
  fecha: "fecha",
  ventana: "Ventana {n}",
  zonaOmitida: "zona: ",
  enlaces: "enlaces",
  atribucion: "atribución",
  anio: "año",
  fechaConsulta: "consulta",
  criterio: "criterio",
  sinJs: "Esta página necesita JavaScript para mostrar la evidencia.",
});

// Rótulos internos de las señales (mapa cerrado). Un código desconocido sale solo, sin rótulo.
// Un test compara las claves con PARCEL_SIGNAL, ZONING_SIGNAL y OCCUPATION_SIGNAL del dominio.
export const ROTULOS_SENAL = Object.freeze({
  parcela_no_camino: "El tramo cruza parcelas de Catastro que no son de camino",
  limite_poligono_catastral: "Un límite de polígono catastral sigue el tramo",
  ocupacion_franja_sigpac: "Recintos agrícolas de SIGPAC sobre la franja",
});

// Cortes de confianza de las zonas de discrepancia: copia de MEDIUM_CONFIDENCE_MIN y
// HIGH_CONFIDENCE_MIN de `domain/public_card.py` (un test los compara).
export const CORTES_CONFIANZA = Object.freeze({ media: 0.25, alta: 0.5 });

// --- Historia #567 (ADR 0107 §8): cola y ficha de los indicios publicados ------------------------

// Los siete municipios del ámbito. ⚑ Un municipio sin paquetes desplegados sale «sin paquetes
// desplegados» sin romper los demás.
export const MUNICIPIOS_INDICIOS = Object.freeze([
  "28043",
  "28013",
  "28052",
  "28019",
  "28170",
  "28180",
  "28157",
]);

// Ruta de los paquetes de indicios en el despliegue (los coloca el armado de #563).
export const RUTA_PAQUETES_INDICIOS = "/paquetes-indicios/";

// Copia de `INDICIO_REVIEW_TEXTS` de `domain/indicio_review_texts.py` (marca
// `INDICIO_REVIEW_TEXT_VALIDATION`, que da el fundador); un test compara las dos.
export const TEXTOS_INDICIOS = Object.freeze({
  cola_titulo: "Indicios publicados a revisar",
  cola_nota: "Cola de los indicios que se publican en el visor, en el orden del fichero publicado. Cada tramo es un indicio a verificar; el estado es el tuyo.",
  cola_cargando: "Cargando la cola de indicios…",
  sin_paquetes: "Sin paquetes desplegados",
  col_tramo: "Tramo",
  col_tipo: "Tipo",
  sin_eje: "Sin eje: ",
  sin_eje_cola: "Sin eje sobre una vía (el motivo, en la ficha)",
  muy_corto: "muy corto",
  rotulo_via: "Vía",
  rotulo_km: "Tramo en km",
  si: "sí",
  enlace_a_indicios: "Indicios publicados",
  enlace_a_candidatos: "Tramos a verificar (candidatos)",
  ficha_titulo: "Tramo de indicio",
  ficha_cargando: "Cargando la evidencia del indicio…",
  ficha_error: "No se pudo mostrar la ficha de este indicio: el enlace no es válido o su paquete de evidencia no está en este despliegue o no corresponde a la lista.",
  volver_a_indicios: "Volver a la lista de indicios",
  seccion_ficha: "Ficha publicada",
  seccion_tramo: "Tramo sobre la vía",
  seccion_convergencia: "Convergencia de fuentes",
  seccion_estado_juridico: "Estado jurídico de la vía",
  seccion_imagenes: "Antes y ahora",
  seccion_mapa: "Mapa del tramo y su entorno",
  seccion_evidencia: "Fuentes de la evidencia",
  capa_tramo: "Tramo del indicio",
  capa_vias_pecuarias: "Vías pecuarias publicadas cerca",
  capa_camino_actual: "Camino actual publicado cerca",
  sin_estado_juridico: "Este indicio no lleva estado jurídico publicado.",
  sin_imagenes: "Este indicio no lleva imágenes de comparación publicadas.",
});

// Copia de `EXTERNAL_MAP_LINK_TEXTS` de `domain/external_map_link_texts.py` (historia #682); un
// test compara las dos. Sin marca del fundador (`EXTERNAL_MAP_LINK_TEXT_VALIDATION`) no se
// pintan: `ENLACES_EXTERNOS_VALIDADOS` es `false` y las fichas no traen la sección. Quien ponga
// la marca la pone a `true` aquí; un test comprueba que las dos van a la par.
export const ENLACES_EXTERNOS_VALIDADOS = true;  // marca del fundador, 2026-12-07 (#682)
export const TEXTOS_ENLACES_EXTERNOS = Object.freeze({
  enlaces_titulo: "Imagen más reciente en otros servicios",
  enlaces_google: "Google Maps (satélite)",
  enlaces_streetview: "Street View",
  enlaces_bing: "Bing Maps (aérea)",
  enlaces_copernicus: "Copernicus Browser (Sentinel-2)",
  enlaces_privacidad: "Se abren en otra pestaña con las coordenadas del punto medio del tramo; el servicio externo las ve. No se envía ningún otro dato.",
  enlaces_streetview_nota: "Street View solo existe junto a vías con cobertura.",
  enlaces_terceros: "Imágenes de terceros, de fecha y calidad distintas: sirven para contrastar, no son prueba.",
});

// --- Historia #657 (ADR 0123 §5): sección «Comprobación de campo» -------------------------------

// Interruptor de la sección. Apagado: la ficha no pinta nada ni pide nada. Solo se enciende con la
// marca `FIELD_CHECK_REVIEW_TEXT_VALIDATION` vigente del fundador; un test lo comprueba.
export const CONFIG = Object.freeze({
  campo: Object.freeze({ activo: false }),
  // Cruces con infraestructura (historia #747, hija de #737): encendido con la marca
  // `CROSSING_REVIEW_TEXT_VALIDATION` del fundador (2026-12-10); un test comprueba que van a la par.
  cruces: Object.freeze({ activo: true }),
});

// Copia de `FIELD_CHECK_REVIEW_TEXTS` de `domain/field_check_review_texts.py`; un test compara las dos.
export const TEXTOS_CAMPO = Object.freeze({
  titulo: "Comprobación de campo",
  intro: "Apunta lo que has visto sobre el terreno. Es un dato aparte de tu decisión y no la cambia. Solo lo ves tú.",
  resultado_rotulo: "Resultado de la visita",
  resultado_comprobado_en_campo: "Comprobado en campo",
  resultado_no_comprobable: "No se pudo comprobar",
  fecha_rotulo: "Fecha de la visita",
  nota_rotulo: "Nota (opcional)",
  nota_contador: "{n} de 1000",
  fotos_rotulo: "Nombres de las fotos (opcional, uno por línea)",
  fotos_aviso: "Las fotos no se suben aquí: se guardan en tu móvil o en el repositorio privado y aquí solo se anota su nombre.",
  guardar: "Guardar comprobación",
  guardando: "Guardando…",
  propio_sin: "Todavía no has registrado ninguna comprobación de este elemento.",
  propio_vigente: "Tu última comprobación: ",
  propio_caducada: "Tu última comprobación es de una evidencia anterior y ya no vale: ",
  registrada: "Comprobación registrada: ",
  falta_resultado: "Elige un resultado antes de guardar.",
  fecha_no_valida: "La fecha no es válida. Elige el día de la visita.",
  nota_larga: "La nota pasa de 1000 caracteres. Acórtala antes de guardar.",
  fotos_muchas: "Hay más de 10 nombres de foto. Deja 10 como máximo.",
  fotos_nombre: "Un nombre de foto no es válido: usa solo letras, números, punto, guion y guion bajo, y acaba en .jpg, .jpeg, .png o .heic.",
  error_huella_caducada: "La evidencia de este elemento ha cambiado desde que abriste la ficha. No se ha registrado la comprobación: recarga la página y vuelve a intentarlo.",
  error_nota_no_valida: "La nota no es válida: debe tener texto, no pasar de 1000 caracteres y no contener referencias de parcela ni otros datos que no se admiten. No se ha registrado la comprobación.",
  error_fotos_no_validas: "Los nombres de foto no son válidos. No se ha registrado la comprobación.",
  error_fecha_no_valida: "La fecha no es válida: no puede ser anterior a 2026 ni posterior a mañana. No se ha registrado la comprobación.",
  error_conflicto: "Otra petición se cruzó con la tuya y no se ha registrado la comprobación. Vuelve a intentarlo.",
  error_sin_permiso: "Tu sesión no puede registrar comprobaciones. No se ha registrado nada.",
  error_red: "No se pudo contactar con el servidor. No se sabe si se registró la comprobación: recarga la página y mira tu última comprobación antes de repetirla.",
  error_general: "El servidor no pudo registrar la comprobación. Recarga la página y vuelve a intentarlo.",
  error_lectura: "No se pudo leer tu última comprobación. Puedes registrar una nueva igualmente.",
});

// --- Historia #747 (hija de #737): cruces con infraestructura --------------------------------------

// Los cruces de cada municipio van en `<RUTA_PAQUETES_INDICIOS><ine>/cruces.json` (los coloca el
// armado de #746).
// Copia de `CROSSING_REVIEW_TEXTS` de `domain/crossing_review_texts.py` (marca
// `CROSSING_REVIEW_TEXT_VALIDATION`, que da el fundador); un test compara las dos y la nota es
// `INFRASTRUCTURE_CROSSING_NOTE`. Con `CONFIG.cruces.activo` apagado no se usan.
export const TEXTOS_CRUCES = Object.freeze({
  titulo: "Cruces con infraestructura",
  intro: "Partes de este indicio que cruzan suelo reservado a infraestructuras en el planeamiento (una autovía, un ferrocarril u otra). Se retiraron del visor y solo se ven aquí.",
  nota: "Cruce con infraestructura prevista en el planeamiento (suelo de infraestructuras): revisar si hay paso habilitado",
  rotulo_via: "Vía",
  rotulo_km: "Cruce en km",
  rotulo_metros: "Metros en el cruce",
  sin_via: "Sin eje sobre una vía",
  error_seccion: "No se pudieron mostrar los cruces con infraestructura de este municipio: el fichero de cruces no es válido.",
  pagina_titulo: "Cruces con infraestructura del municipio",
  pagina_nota: "Todos los cruces con suelo de infraestructuras de este municipio, también los de los indicios retirados enteros del visor. Solo se ven: no se decide sobre ellos.",
  pagina_cargando: "Cargando los cruces con infraestructura…",
  pagina_error: "No se pudo mostrar la página de cruces: el municipio no es válido o el fichero de cruces no es válido.",
  pagina_sin_cruces: "Este municipio no tiene cruces con infraestructura en este despliegue.",
  retirado_entero: "Indicio retirado entero del visor",
  ver_ficha: "Abrir la ficha del tramo",
  enlace_cola: "Cruces con infraestructura de este municipio",
  volver_a_indicios: "Volver a la lista de indicios",
});
