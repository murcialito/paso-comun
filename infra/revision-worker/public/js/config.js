// Configuración de la ficha del backoffice (historia #394, ADR 0086). Solo datos: sin imports,
// sin DOM, sin la librería de mapas.
//
// Los fondos del mapa son copia de `CONFIG.fondos` del visor (`site/config.js`); un test los
// compara con el original. Nada de este directorio va a `site/`.

// El ámbito (tandas y municipios) no está aquí: llega como dato en `/ambito.json`, que escribe el
// armado del despliegue (historia #987, ADR 0168). Un test compara estas constantes con las de
// `domain/backoffice_scope.py`. Si no se lee o no vale, la página muestra `TEXTOS.ambito_ilegible`
// y no pide paquetes.
export const RUTA_AMBITO = "/ambito.json";
export const AMBITO_ESQUEMA = "ambito@1";
export const AMBITO_MAX_BYTES = 65536;

// Ruta de los paquetes en el despliegue (los coloca el armado de #436, nunca el repositorio).
export const RUTA_PAQUETES = "/paquetes/";

// Copia de `CONFIG.fondos` de site/config.js (historia #185, ADR 0051).
export const FONDOS = Object.freeze([
  Object.freeze({
    id: "mapa",
    titulo: "Mapa",
    entidad: "IGN", // #1126: copia del entidad de site/config.js
    url: "https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBase-gris&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}",
    minZoom: 5,
    maxZoom: 19,
    atribuciones: Object.freeze(["IGNBase-gris CC BY 4.0 scne.es"]),
  }),
  Object.freeze({
    id: "ortofoto",
    titulo: "Ortofoto",
    entidad: "IGN", // #1126: copia del entidad de site/config.js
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

// Capas superpuestas de teselas WMS oficiales (historia #1004, ADR 0086). Las carga el navegador
// al marcarlas, sin descargar ni guardar nada: solo se ve la imagen en vivo. Sus hosts están en
// `HOSTS_IMAGEN` y en el `img-src` de la CSP. Planeamiento: IDEM (CC BY 4.0). Catastro: WMS 1.1.1
// con `SRS` (con 1.3.0 falla, REGISTRY «Catastro a una fecha»), sin `TIME`; solo backoffice.
export const CAPAS_TESELAS = Object.freeze([
  Object.freeze({
    id: "planeamiento",
    titulo: "Planeamiento",
    url: "https://idem.comunidad.madrid/geoidem/UsoDelSuelo/wms",
    capas: "VPLA_V_CLASIFICACION_REF_25",
    version: "1.1.1",
    atribucion: "CC BY 4.0 Comunidad de Madrid",
    opacidad: 0.6,
  }),
  Object.freeze({
    id: "catastro",
    titulo: "Catastro",
    url: "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx",
    capas: "PARCELA,TXTPARCELA",
    version: "1.1.1",
    atribucion: "Cartografía catastral, Dirección General del Catastro",
    opacidad: 1,
  }),
]);

// Textos fijos de la interfaz. Internos del backoffice, sin validación por hash (ADR 0086);
// pasan el veto de palabras de `banned_words_in`.
export const TEXTOS = Object.freeze({
  titulo: "Paso Común — revisión",
  // Historia #987: `/ambito.json` no se lee o no vale. Texto fijo, sin valores.
  ambito_ilegible: "No se pudo leer el ámbito de este despliegue. Avisa al fundador: sin él no se muestra ningún municipio.",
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
  recuentoPendientes: "{n} pendientes de {m}",
  nadaPendiente: "No queda nada pendiente en este municipio. Desmarca «Solo pendientes» para ver los ya revisados.",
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
  // Historia #1004: aviso fijo junto a las casillas de planeamiento y Catastro.
  avisoCapasTeselas: "Cartografía informativa de un servicio oficial; no es un deslinde ni prueba de propiedad.",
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
  // #930, ADR 0163: texto fijo, sin valores; interno (nunca va a site/).
  zonaSigueMasAlla:
    "La zona de discrepancia de este registro sigue más allá del tramo del candidato. Fuera del tramo no hay candidato a corte: allí otra fuente puede ver un camino o no se cumplen las condiciones del candidato.",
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
  cruces: Object.freeze({
    activo: true,
    // Cruces con la red del IGN (historia #852, ADR 0150 §5): encendido con la marca
    // `CROSSING_ORIGIN_TEXT_VALIDATION` del fundador (2026-12-22); un test comprueba que van a la
    // par. Apagado, los cruces `red_ign` ni se pintan ni se cuentan.
    redIgn: Object.freeze({ activo: true }),
  }),
  // Cruces de cauce en la cola y la ficha de indicios (historias #1010 y #1011, hijas de #1006):
  // encendido porque `WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION` tiene la marca del fundador
  // (2026-12-25) con la huella de los textos de hoy; un test exige que las dos cosas vayan a la
  // par. Apagado, no se pide `cauces.json` y la cola y la ficha salen como antes.
  cauces: Object.freeze({
    activo: true,
    // Cruce de cauce transversal (historia #1022, hija de #1017): encendido con la marca
    // `WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION` del fundador (2026-12-25); un test exige que
    // vayan a la par. Apagado, los tramos `transversal` de `cauces.json` se descartan al cargar.
    transversal: Object.freeze({ activo: true }),
  }),
  // Motivo de rechazo de lista cerrada en la ficha de un indicio (historia #1047, parte de #1040):
  // encendido porque `INDICIO_REJECTION_REASON_TEXT_VALIDATION` tiene la marca del fundador
  // (2026-12-25) con la huella de los textos de hoy; a la par de `EXIGIR_MOTIVO_RECHAZO_INDICIOS` del Worker (un test
  // exige que las tres cosas vayan juntas). Apagado, la ficha no pinta el grupo ni envía `motivo`.
  motivoRechazo: Object.freeze({ activo: true }),
  // Grupos de tramos contenidos en la cola (historia #1026, hija C de #1018, ADR 0170): apagado
  // mientras `INDICIO_GROUP_REVIEW_TEXT_VALIDATION` no tenga la marca del fundador; un test exige
  // que vayan a la par. Apagado, no se pide `grupos.json` y la cola sale como antes.
  grupos: Object.freeze({ activo: false }),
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

// Copia de `CROSSING_ORIGIN_TEXTS` de `domain/crossing_review_texts.py` (marca propia
// `CROSSING_ORIGIN_TEXT_VALIDATION`, historia #852); un test compara las dos. Con
// `CONFIG.cruces.redIgn.activo` apagado no se usan.
export const TEXTOS_CRUCES_ORIGEN = Object.freeze({
  origen_red_ign: "Cruce con infraestructura (red del IGN)",
  nota_red_ign: "Parte del indicio dentro de una glorieta o en un cruce corto con una carretera de la red de transporte del IGN. Se retiró del visor y solo se ve aquí: revisar si hay paso habilitado.",
  origen_planeamiento: "Suelo de infraestructuras del planeamiento",
});

// --- Historia #1010 (hija C de #1006): cruces de cauce ---------------------------------------------

// Los cruces de cauce de cada municipio van en `<RUTA_PAQUETES_INDICIOS><ine>/cauces.json`. Copia
// exacta de `WATERCOURSE_CROSSING_REVIEW_TEXTS` de `domain/watercourse_crossing_review_texts.py`
// (marca `WATERCOURSE_CROSSING_REVIEW_TEXT_VALIDATION`, que da el fundador). Con
// `CONFIG.cauces.activo` apagado no se usan. `metros` lleva `{metros}` y `{porcentaje}`.
export const TEXTOS_CRUCE_CAUCE = Object.freeze({
  titulo: "Cruce de cauce",
  motivo: "El eje cae dentro del cauce de un río: puede ser un vado o un puente, o el cauce haber cambiado de sitio",
  rotulo_cola: "Cruce de cauce",
  cauce_sin_nombre: "cauce sin nombre",
  metros: "{metros} m del eje dentro del cauce ({porcentaje} % del tramo)",
  error_cola: "No se pudo leer el fichero de cruces de cauce: la cola va en su orden de siempre",
});

// --- Historia #1047: motivo de rechazo de un indicio ---------------------------------------------

// Lista cerrada de motivos (copia de `INDICIO_REJECTION_REASONS` de `domain/indicio_review.py` y de
// `MOTIVOS_RECHAZO_INDICIOS` de `src/colecciones.js`; un test las compara) y sus textos: copia
// exacta de `INDICIO_REJECTION_REASON_TEXTS` de `domain/indicio_rejection_reason_texts.py` (marca
// `INDICIO_REJECTION_REASON_TEXT_VALIDATION`, que da el fundador). Con
// `CONFIG.motivoRechazo.activo` apagado no se usan.
export const MOTIVOS_RECHAZO_INDICIOS = Object.freeze([
  "cruce_de_cauce",
  "via_o_carretera",
  "camino_desplazado",
  "tramos_solapados",
  "trozo_corto_o_artefacto",
  "zona_edificada_o_urbana",
  "trazado_no_coincide",
  "otro",
]);
export const TEXTOS_MOTIVO_RECHAZO = Object.freeze({
  leyenda: "Motivo del rechazo",
  ayuda: "Elige el que mejor encaje. Solo se guarda el motivo de la lista, no se publica y sirve para contar los rechazos. Si ninguno encaja, elige «Otro» y explícalo en la nota.",
  obligatorio: "Para rechazar un indicio elige un motivo de la lista.",
  "motivo.cruce_de_cauce": "Cruce de río o arroyo",
  "motivo.via_o_carretera": "Va por una carretera o vial",
  "motivo.camino_desplazado": "Camino desplazado (la vía oficial está mal dibujada)",
  "motivo.tramos_solapados": "Tramos solapados o duplicados",
  "motivo.trozo_corto_o_artefacto": "Trozo corto o artefacto del método",
  "motivo.zona_edificada_o_urbana": "Zona edificada o urbana",
  "motivo.trazado_no_coincide": "El trazado real no coincide con la vía y no sé por qué (para revisar a mano)",
  "motivo.otro": "Otro",
});

// Cruce de cauce transversal (#1022): copia exacta de `WATERCOURSE_TRAVERSAL_REVIEW_TEXTS` de
// `domain/watercourse_crossing_review_texts.py` (marca `WATERCOURSE_TRAVERSAL_REVIEW_TEXT_VALIDATION`).
// `{cauce}` lleva el nombre del cauce; `motivo_sin_nombre` es el mismo texto sin él.
export const TEXTOS_CRUCE_CAUCE_TRANSVERSAL = Object.freeze({
  rotulo_cola: "Cruce de cauce (transversal)",
  motivo: "La vía cruza el río o arroyo {cauce} de lado a lado sin que haya un camino cartografiado en la orilla. Es lo normal donde no hay puente ni vado: compruébalo antes de darlo por corte.",
  motivo_sin_nombre: "La vía cruza el río o arroyo de lado a lado sin que haya un camino cartografiado en la orilla. Es lo normal donde no hay puente ni vado: compruébalo antes de darlo por corte.",
});

// Grupos de tramos contenidos (#1026): copia exacta de `INDICIO_GROUP_REVIEW_TEXTS` de
// `domain/indicio_group_review_texts.py` (marca `INDICIO_GROUP_REVIEW_TEXT_VALIDATION`, aún vacía).
// Con `CONFIG.grupos.activo` apagado no se usan. `cuerpo` lleva `{corto}` y `{largo}`.
export const TEXTOS_GRUPOS = Object.freeze({
  marca_fila: "2 fuentes",
  titulo: "Mismo trozo visto por dos fuentes",
  cuerpo: "Este tramo de {corto} queda casi entero (90 % o más) a 10 m o menos de otro tramo de {largo} de la misma vía, que sale de comparar con otra fuente. Se revisan juntos: tu decisión se registra en los dos.",
  en_1_de_2: "Tu decisión está registrada en uno solo de los dos tramos. Al confirmar se registra en los dos.",
  conflicto_propio: "Tus decisiones sobre los dos tramos no coinciden. Decide de nuevo: la nueva se registra en los dos.",
  conflicto_personas: "Hay decisiones distintas sobre los dos tramos de este grupo. Resuélvelo desde la ficha de cada tramo.",
  tramo_saltado: "Uno de los dos tramos ya tenía la revisión completa: la decisión se ha registrado solo en el otro.",
  incompleto_fila: "en 1 de 2 tramos",
  estado_conflicto: "En conflicto",
  estado_conflicto_corto: "en conflicto",
});

// Rótulos de interfaz de la cola única de indicios del ámbito (historia #969). Sin marca del
// fundador; pasan el veto de palabras y no nombran a nadie.
export const TEXTOS_COLA_AMBITO = Object.freeze({
  titulo: "Indicios del ámbito por confianza",
  nota: "Todos los indicios publicados, de menor a mayor confianza y, dentro de cada banda, en el orden del fichero publicado. Cada tramo es un indicio a verificar; el estado es el tuyo.",
  filtro_tanda: "Tanda",
  filtro_municipio: "Municipio",
  filtro_estado: "Estado",
  todas: "Todas",
  todos: "Todos",
  solo_pendientes: "Solo pendientes",
  col_municipio: "Municipio",
  col_tanda: "Tanda",
  contador_titulo: "Pendientes por tanda",
  contador_tanda: "{tanda}: {pendientes} de {total}",
  contador_total: "Total del ámbito: {pendientes} de {total} pendientes",
  falta_municipio: "Sin índice desplegado, no entra en la lista ni en el contador: {municipio}",
  sin_decisiones: "No se pudieron leer tus decisiones de {municipio}: su estado no está disponible.",
  precision_titulo: "Tus decisiones por tanda",
  precision_tanda: "{tanda}: {aprobados} aprobados, {rechazados} rechazados",
  muestra: "Muestra de {n}",
  muestra_semilla: "Semilla: {semilla}. Con la misma semilla sale la misma muestra.",
  muestra_salir: "Volver a la lista completa",
  sin_filas: "Ningún indicio cumple los filtros.",
});

// --- Historia #760 (ADR 0134): portada por municipio, mapa, nota propia y glosario --------------

// Rótulos de interfaz de la portada, la página de municipio, la nota propia y el calificativo.
// Son interfaz (como `TEXTOS`): sin marca del fundador. Pasan el veto de palabras.
export const TEXTOS_NAVEGACION = Object.freeze({
  portada_titulo: "Revisión por municipio",
  portada_intro: "Elige un municipio para revisar sus indicios y sus tramos a verificar.",
  buscar_rotulo: "Buscar municipio",
  buscar_ayuda: "Por nombre, provincia, comunidad o código INE; da igual tildes y mayúsculas.",
  resultados: "{n} de {total} municipios",
  sin_resultados: "Sin resultados",
  sin_resultados_ayuda: "Prueba con otra parte del nombre o con el código INE.",
  codigo_ine: "INE",
  todos_los_municipios: "Todos los municipios",
  municipio_cargando: "Cargando el municipio…",
  municipio_desconocido: "Este municipio no está en la tabla del backoffice. Vuelve a la lista de municipios.",
  pestanas_rotulo: "Qué revisar en este municipio",
  pestana_indicios: "Indicios",
  pestana_candidatos: "Tramos a verificar",
  sin_paquetes: "Sin paquetes desplegados",
  vista_rotulo: "Ver como",
  vista_lista: "Lista",
  vista_mapa: "Mapa",
  mapa_titulo: "Casos en el mapa",
  mapa_region: "Mapa de los casos del municipio",
  mapa_sin_posiciones: "Este despliegue no trae posiciones de los casos: usa la lista.",
  mapa_elige: "Elige un caso en el mapa para ver su resumen.",
  mapa_leyenda: "Tu estado",
  caso_estado: "Tu estado",
  caso_confianza: "Confianza",
  caso_tramo: "Tramo {n}",
  abrir_ficha: "Abrir la ficha",
  con_calificativo: "Con calificativo",
  solo_calificativo: "Solo con calificativo",
  calificativos: Object.freeze({
    estrechamiento_requiere_deslinde: "Estrechamiento de la franja",
    desplazado_transitable: "Trazado desplazado, transitable (informativo)",
    acceso_dificil_sin_ocupacion: "Acceso difícil, sin ocupación (informativo)",
    desdibujado_sin_ocupacion: "Camino desdibujado, sin ocupación (informativo)",
  }),
  calificativos_cortos: Object.freeze({
    estrechamiento_requiere_deslinde: "estrechamiento de la franja",
    desplazado_transitable: "desplazado, transitable",
    acceso_dificil_sin_ocupacion: "acceso difícil, sin ocupación",
    desdibujado_sin_ocupacion: "desdibujado, sin ocupación",
  }),
  calificativo_leyenda: "Calificativo de la aprobación",
  calificativo_solo_aprobar: "Solo se guarda si apruebas. Para rechazar, desmárcalo.",
  tu_motivo: "Tu motivo:",
  version_anterior: "de una versión anterior",
  mostrar_fuentes: "Fuentes y atribuciones de las capas",
  que_significa: "Qué significa «{termino}»",
  volver_al_municipio: "Volver al municipio",
  calificativo_con_rechazo: "El calificativo solo vale al aprobar: desmárcalo para rechazar.",
  // Calificativos informativos de un rechazo de tramo a verificar (#839, ADR 0156).
  calificativo_leyenda_rechazo: "Calificativo del rechazo",
  calificativo_solo_rechazar: "Solo se guarda si rechazas. Para aprobar o marcar dudoso, desmárcalo.",
  calificativo_sin_rechazo: "El calificativo solo vale al rechazar: desmárcalo para aprobar o marcar dudoso.",
  // Búsqueda de rechazos provisionales (#839, ADR 0156 §7): solo lee tus notas; no guarda nada.
  rechazos_provisionales_buscar: "Buscar mis rechazos provisionales",
  rechazos_provisionales_solo: "Solo rechazos provisionales",
  rechazos_provisionales_n: "{n} rechazos provisionales",
  rechazos_provisionales_buscando: "Buscando tus rechazos provisionales…",
  rechazos_provisionales_error: "No se pudieron leer todas tus notas; el recuento es solo de las leídas.",
  // Motivos rápidos de rechazo (#848): rellenan la nota; no guardan nada solos.
  // Texto propuesto (#840, ADR 0158): rellena la nota con el texto del paquete; no envía nada.
  notas_propuestas_leyenda: "Texto propuesto",
  nota_propuesta_aprobar: "Texto propuesto: aprobar",
  nota_propuesta_rechazar: "Texto propuesto: rechazar",
  notas_propuestas_ayuda: "Rellena la nota con un texto calculado de la evidencia; revísalo y confirma con Aprobar o Rechazar.",
  motivos_rapidos_leyenda: "Motivos rápidos de rechazo",
  motivos_rapidos_ayuda: "Rellena la nota; confirma con Rechazar.",
  motivos_rapidos: Object.freeze({
    transitable: "Transitable",
    va_por_carretera: "Va por carretera",
    cruce_o_glorieta: "Cruce o glorieta",
    artefacto_geometria: "Artefacto de geometría",
  }),
});

// Lista cerrada y ordenada de motivos rápidos de rechazo (#848).
export const MOTIVOS_RAPIDOS = Object.freeze(Object.keys(TEXTOS_NAVEGACION.motivos_rapidos));

// Calificativos informativos (#820): prioridad baja; en la cola van al final. Subconjunto de la lista
// de abajo; un test lo compara con `INFORMATIVE_QUALIFIERS` del dominio.
export const CALIFICATIVOS_INFORMATIVOS = Object.freeze(["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);

// Lista cerrada de calificativos de una aprobación de indicio (#760, ADR 0134 §3). Un test la
// compara con `INDICIO_QUALIFIERS` del dominio y con `CALIFICATIVOS_INDICIOS` del Worker.
export const CALIFICATIVOS_INDICIOS = Object.freeze(["estrechamiento_requiere_deslinde", "desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);

// Calificativos de un rechazo de tramo a verificar (#839, ADR 0156): los informativos, en su orden.
// Un test la compara con `CANDIDATE_QUALIFIERS` del dominio y `CALIFICATIVOS_CANDIDATOS` del Worker.
export const CALIFICATIVOS_CANDIDATOS = Object.freeze(["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);

// Glosario de términos técnicos y avisos de las imágenes de revisión (CA10, CA14). Explican la
// evidencia, así que llevan marca del fundador por huella (`textoCanonicoGuia()`, patrón de #510)
// y un interruptor (patrón de #682, sin bloqueo): con `GUIA_VALIDADA` apagado no se pinta ningún
// «?» ni ninguna imagen de revisión y la ficha queda como antes. Un test exige que el
// interruptor y la marca vayan a la par y que la huella sea la de estos textos.
export const TEXTOS_GUIA = Object.freeze({
  aviso_imagenes_revision:
    "Imágenes de revisión: se piden al servicio oficial para el cuadro del tramo porque la ficha publicada no trae ninguna. No las ha revisado una persona y no se publican. Si un vuelo no cubre la zona, su hueco sale vacío.",
  imagenes_recortadas: "El tramo es largo: solo se muestran sus cuatro primeras ventanas.",
});

export const GLOSARIO = Object.freeze({
  metodo: Object.freeze({
    termino: "método",
    texto: "La versión del procedimiento que generó este caso (por ejemplo, candidato_corte@2 o huella_indicio@1). Sirve para saber con qué reglas se calculó; no dice nada de si el camino está cortado.",
  }),
  huella: Object.freeze({
    termino: "huella",
    texto: "Código que resume la evidencia que tienes abierta. Si la evidencia cambia, cambia la huella y tu decisión anterior deja de valer. No identifica a ninguna persona.",
  }),
  version: Object.freeze({
    termino: "versión",
    texto: "La versión de la señal o de la regla que se aplicó. Dos versiones distintas pueden dar resultados distintos sobre el mismo tramo.",
  }),
  apoya: Object.freeze({
    termino: "apoya",
    texto: "Indica si esta señal refuerza el indicio. Que apoye no lo confirma: solo suma a lo que hay que comprobar.",
  }),
  contraparte: Object.freeze({
    termino: "contraparte",
    texto: "La fuente con la que se compara el trazado oficial (por ejemplo, el camino actual del IGN). Si no lo recoge, puede ser un hueco de esa fuente y no un cambio en el terreno.",
  }),
  conjunto: Object.freeze({
    termino: "conjunto",
    texto: "El conjunto de casos ya comprobados con el que se midió el método (por ejemplo, validacion-v1). Mide cuánto acierta en general, no en este tramo.",
  }),
  pesos: Object.freeze({
    termino: "pesos",
    texto: "Cuánto suma cada conexión del tramo con la red de caminos a su prioridad. Ordena la cola; no mide si el tramo está cortado.",
  }),
  condiciones: Object.freeze({
    termino: "condiciones",
    texto: "Las comprobaciones automáticas que cumple el tramo. Cada una es un motivo para mirarlo, no una prueba.",
  }),
  puntuacion: Object.freeze({
    termino: "prioridad",
    texto: "Orden de revisión según lo conectado que está el tramo con otros caminos. Más prioridad no significa más indicios.",
  }),
  confianza: Object.freeze({
    termino: "confianza",
    texto: "Lo fuerte que es el indicio según las fuentes que coinciden. Alta no es una certeza: sigue siendo algo a verificar.",
  }),
  criterio: Object.freeze({
    termino: "criterio",
    texto: "La regla con la que se comparan las fuentes y sus umbrales. Explica por qué salió el caso, no si lo que se ve es correcto.",
  }),
  tipo: Object.freeze({
    termino: "tipo",
    texto: "Qué se ha visto al comparar el trazado oficial con el camino actual: que falta en una fuente (AUSENTE_EN_FUENTE), que se solapa en parte (SOLAPE) o que está desplazado (DESPLAZAMIENTO).",
  }),
  muy_corto: Object.freeze({
    termino: "muy corto",
    texto: "El tramo mide poco y puede ser un ajuste del dibujo entre fuentes. Míralo con más cuidado antes de aprobarlo.",
  }),
  sin_eje: Object.freeze({
    termino: "sin eje",
    texto: "No se pudo situar el indicio sobre el eje de una vía, así que no tiene kilómetros. El motivo sale al lado.",
  }),
  franja: Object.freeze({
    termino: "época",
    texto: "El periodo de la serie de ortofotos (por ejemplo, 1956-1957 o reciente). Cada ventana es un recuadro del tramo; un tramo largo puede necesitar varias.",
  }),
  calificativo: Object.freeze({
    termino: "estrechamiento: requiere deslinde",
    texto: "La franja parece ocupada en parte (por ejemplo, una carretera a pocos metros). Ir al terreno no lo resuelve; solo un deslinde de la Administración. Nota interna de la revisión: no se publica ni es un dictamen.",
  }),
});

// Marca del fundador: la huella SHA-256 de `textoCanonicoGuia()`. Visto bueno del 2026-12-11:
// https://github.com/murcialito/paso-comun/issues/760#issuecomment-7616145118
export const GUIA_VALIDACION = "c383e5f576f1a655480b5b751ae67fd167b8139f3f476eca107166e3269a3561";
// Interruptor del glosario y de las imágenes de revisión: solo se enciende con la marca.
export const GUIA_VALIDADA = true;

export function textoCanonicoGuia() {
  const ordenado = (o) => Object.fromEntries(Object.entries(o).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
  const glosario = Object.fromEntries(
    Object.entries(ordenado(GLOSARIO)).map(([k, v]) => [k, { termino: v.termino, texto: v.texto }]),
  );
  return JSON.stringify({ glosario, textos: ordenado(TEXTOS_GUIA) });
}

// --- Historia #774 (ADR 0135 §5 y §7): cola y ficha de los indicios de franja -------------------

// Ruta de los paquetes de franjas en el despliegue (los coloca `armar-backoffice --municipio-franjas`).
export const RUTA_PAQUETES_FRANJAS = "/paquetes-franjas/";

// Copia de `STRIP_REVIEW_TEXTS` de `domain/strip_review_texts.py` (marca
// `STRIP_REVIEW_TEXT_VALIDATION`, que da el fundador); un test compara las dos.
export const TEXTOS_FRANJAS = Object.freeze({
  cola_titulo: "Indicios de franja a revisar",
  cola_nota: "Cola de los indicios de franja del municipio, de mayor a menor confianza y, dentro de cada banda, de mayor a menor fracción afectada. Cada pieza es un indicio a verificar; el estado es el tuyo.",
  cola_cargando: "Cargando la cola de indicios de franja…",
  cola_desconocida: "No se pudo mostrar la cola: el municipio del enlace no es válido o no está en el ámbito.",
  sin_paquetes: "Sin paquetes de franjas desplegados",
  col_franja: "Franja",
  col_senal: "Señal",
  col_afectada: "Fracción afectada",
  volver_al_municipio: "Volver al municipio",
  volver_a_municipios: "Ir a la lista de municipios",
  enlace_a_franjas_n: "Indicios de franja a revisar ({n})",
  ficha_titulo: "Indicio de franja",
  ficha_cargando: "Cargando la evidencia del indicio de franja…",
  ficha_error: "No se pudo mostrar la ficha de este indicio de franja: el enlace no es válido o su paquete de evidencia no está en este despliegue o no corresponde a la lista.",
  volver_a_franjas: "Volver a la cola de indicios de franja",
  seccion_resumen: "Resumen del indicio",
  seccion_mapa: "Mapa de la pieza",
  seccion_imagenes: "Antes y ahora",
  seccion_procedencia: "Procedencia de los datos",
  rotulo_senal: "Señal",
  rotulo_tipo: "Tipo de vía",
  rotulo_fraccion: "Fracción medida",
  rotulo_afectada: "Fracción afectada",
  rotulo_redistribucion: "Redistribución",
  senal_estrechamiento_via_pecuaria: "Estrechamiento de la vía pecuaria",
  senal_parcela_en_franja: "Parcela de camino en la franja",
  confianza_alta: "Confianza alta",
  confianza_media: "Confianza media",
  confianza_baja: "Confianza baja",
  porcentaje: "{n} %",
  menos_de_uno: "menos del 1 %",
  nota_indicio: "Indicio a verificar sobre el terreno: la medida sale de datos públicos y puede no reflejar la realidad.",
  capa_pieza: "Pieza de la franja",
  procedencia_senal: "Señal",
  procedencia_capa: "Capa de vías pecuarias",
  sin_imagenes: "Esta franja no lleva imágenes de revisión.",
  aviso_imagenes: "Imágenes de revisión: se piden al servicio oficial para el cuadro de la franja. No las ha revisado una persona y no se publican. Si un vuelo no cubre la zona, su hueco sale vacío.",
  imagenes_recortadas: "La franja es larga: solo se muestran sus primeras ventanas.",
  origen_retirado: "Trozo retirado del mapa",
  retirado_cola_nota: "Los trozos retirados del mapa llevan su motivo. Decidir sobre uno es un registro interno: no publica nada.",
  retirado_ficha_titulo: "Trozo retirado con señal de franja",
  retirado_seccion_resumen: "Resumen del trozo retirado",
  retirado_seccion_mapa: "Mapa de la pieza y del trozo retirado",
  seccion_senales: "Señales de franja que lo califican",
  rotulo_motivo: "Motivo de la retirada",
  rotulo_longitud: "Longitud del trozo",
  rotulo_km: "Posición sobre el eje",
  longitud_metros: "{n} m",
  km_rango: "de {a} m a {b} m",
  capa_trozo: "Trozo retirado",
  procedencia_retirada: "Retirada del mapa",
  rotulo_metodo_retirada: "Método",
  rotulo_huella_publicacion: "Huella de la publicación",
  aviso_sin_publicar: "Esta decisión no publica nada: es un registro interno y no cambia el mapa ni la ficha de la vía.",
  nota_retirado: "Indicio a verificar sobre el terreno: el trozo no se dibuja en el mapa público; la señal de franja sale de datos públicos y puede no reflejar la realidad.",
  boton_aprobar_retirado: "La señal de franja es real (a comprobar en campo)",
  boton_rechazar_retirado: "Es calle urbana",
  motivo_parcelacion_catalogada: "Retirado del mapa por parcelación catalogada; señal de franja media o alta",
  motivo_zona_edificada: "Retirado del mapa por zona edificada; señal de franja media o alta",
  motivo_suelo_urbano: "Retirado del mapa por suelo urbano; señal de franja media o alta",
  motivo_suelo_urbanizable: "Retirado del mapa por suelo urbanizable; señal de franja media o alta",
});
