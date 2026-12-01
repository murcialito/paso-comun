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
    "Lista provisional, en el orden de la cola de revisión (prioridad de red, confianza). Cada tramo es un indicio a verificar.",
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
