// Configuración del visor (historia #85, ADR 0037). Solo datos: sin imports, sin DOM, sin Leaflet.
//
// Los textos de atribución se copian LITERALMENTE de `NOTICE` (fuente única). Un test
// (tests/acceptance/test_historia_85.py, CA4) los compara con `NOTICE`: si uno cambia sin el
// otro, CI falla. No se generan para no necesitar un paso de compilación ni un `.json` más.

// Historia #369: interruptor de los avisos con foto. APAGADO hasta que exista la asociación
// responsable del tratamiento (docs/asociacion.md). Se enciende solo con una PR que cumpla CA10.
export const AVISOS_ABIERTOS = false;

// Marca de validación del fundador de `CONFIG.avisos.textos`: `null` hasta que los valide; luego
// `Object.freeze({ fecha: "AAAA-MM-DD", comentario: "<enlace al comentario de la issue>",
// sha256: "<huella>" })`.
export const AVISOS_TEXTOS_VALIDACION = null;

// Historia #499: marca de validación del fundador de `CONFIG.avisos.uso` (los textos del formulario
// «aquí se pasaba», incluido el aviso fijo): `null` hasta que los valide; luego la misma forma que
// `AVISOS_TEXTOS_VALIDACION` (fecha, enlace al comentario y sha256 de la forma canónica de
// `CONFIG.avisos.uso.textos`). Sin ella, el interruptor `AVISOS_ABIERTOS` no se puede encender.
export const AVISOS_USO_TEXTOS_VALIDACION = null;

// Historia #480 (ADR 0095): medición de visitas con GoatCounter. APAGADA hasta que el fundador cree
// la cuenta y valide los textos de la nota de privacidad. Se enciende solo con una PR que cumpla
// CA8 (`docs/runbook-medicion.md`).
export const MEDICION_ACTIVA = false;

// Marca de validación del fundador de `CONFIG.medicion.textos`: `null` hasta que los valide; luego
// la misma forma que `AVISOS_TEXTOS_VALIDACION` (fecha, enlace al comentario y sha256 de la forma
// canónica de los textos). Cambiar un texto la invalida.
export const MEDICION_TEXTOS_VALIDACION = null;

// Historia #1112: marca de validación de `CONFIG.relatos.textos` (aprobación permanente del fundador
// de 2026-12-29, registrada en un comentario de la PR). La huella es el sha256 del JSON de los textos
// con claves ordenadas, sin espacios y sin escapar lo no ASCII. Sin marca no se pinta ningún relato.
export const RELATOS_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-30",
  comentario: "comentario de la sesión en la PR #1119",
  sha256: "147c19aa0cc35578c0ecfcf19a20f73efe6b50820a88874ae45389fe3c184535",
});

// Historia #1129: marca de validación de `CONFIG.textos.municipio` (huella de su JSON con las
// claves ordenadas). Aprobación permanente del fundador; la renueva quien cambia un texto.
export const MUNICIPIO_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-31",
  comentario: "https://github.com/murcialito/paso-comun/issues/1129#issuecomment-8237941140",
  sha256: "132cb64a76a5c42ce5490867cf89b0ed38dca9fb1307a36d193ee1880f725a02",
});

// Historia #460: marca de validación del fundador de `CONFIG.tramos.textos` (aprobados el 2026-12-02
// en la issue). Cambiar un texto sin renovar la huella hace fallar el test de CA8.
export const TRAMOS_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-29",
  comentario: "issue #460, textos renovados por encargo del fundador en la historia #1108",
  sha256: "70d4ed9241495b9d4611e62c3fab0f85e788137e004d7d50eae2a3b4ffea45a8",
});

// Historia #1127: marca de validación de `CONFIG.textos.cuida` (huella de su JSON con las claves
// ordenadas). Aprobación permanente del fundador; la renueva quien cambia un texto.
export const CUIDA_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-31",
  comentario: "historia #1130, aprobación permanente de textos del fundador",
  sha256: "5c162ec1ab8af2e811893f7d7cfc9ae2abd0d38ff4db4b2bd6ae6e7c4b07a62e",
});

// Historia #1128: marca de validación de `CONFIG.textos.fichaNiveles` (huella de su JSON con las
// claves ordenadas). Aprobación permanente del fundador; la renueva quien cambia un texto.
export const FICHA_NIVELES_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-30",
  comentario: "historia #1128, aprobación permanente de textos del fundador",
  sha256: "43777995b1c05885fc309f84f5694e62c9fefde5a61cc277adead7c6d1fc8487",
});

// Historia #825 (ADR 0145): marca de validación del fundador de los textos de la capa informativa
// (título, nota y los tres textos de ficha de `CONFIG.textos.informativos`), aprobados el
// 2026-12-16 en #820. Es la misma huella que `INDICIO_INFORMATIVE_TEXT_VALIDATION` de
// `domain/indicio_informative_texts.py`; un test la recalcula y compara las copias.
export const INFORMATIVOS_VALIDACION = Object.freeze({
  fecha: "2026-12-30",
  comentario: "textos renovados en la historia #1125 (aprobación permanente); origen: issues #820, #862 y #864",
  sha256: "7393795b53a9e72eea69bb89d837a4b36c7c120a31eadae17feb22510ccbc128",
});

// Historia #862 (ADR 0157): marca de validación del fundador de `CONFIG.textos.recorrido`
// (fecha, comentario y sha256 del JSON con claves ordenadas, sin espacios y sin escapar lo no
// ASCII). Mientras sea `null`, app.js no ofrece el reproductor. Aprobados por el fundador el
// 2026-12-22 (comentario de la PR #898). Cambiar un texto sin renovar la huella hace fallar
// el test de CA10 de #862.
export const RECORRIDO_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-30",
  comentario: "textos renovados en la historia #1125 (aprobación permanente); origen: issues #820, #862 y #864",
  sha256: "5a1294aaca5fc9796d86c8f14809cc6aaadea85b025264da98b4c6d5494516ce",
});
// Historia #865 (modo Ruta): textos que NO estaban en la propuesta comentada en la issue (los pide el
// CA8 o el selector). Con la marca a `null`, app.js no los entrega: sin «N indicios … no se pueden
// situar» no se dibuja la cinta de una vía con indicios sin km (se callaría), y el selector sin
// coincidencias no dice nada. Aprobados tal cual por el fundador el 2026-12-22 (comentario de la PR
// #901). La marca lleva el sha256 del JSON de `RUTA_PENDIENTES` con claves ordenadas, sin espacios y
// sin escapar lo no ASCII: cambiar un texto sin renovarla hace fallar el test de CA8 de #865.
export const RUTA_PENDIENTES = Object.freeze({
  sinSituar: "{n} tramos por comprobar de esta vía no se pueden situar en la cinta",
  sinSituarUno: "1 tramo por comprobar de esta vía no se puede situar en la cinta",
  sinResultados: "Ninguna vía pecuaria con ese nombre",
});
export const RUTA_PENDIENTES_VALIDACION = Object.freeze({
  fecha: "2026-12-29",
  comentario: "encargo del fundador en la historia #1108",
  sha256: "1850a6f0fd616cfbdb08a75e06e984f3c51311b0a0d7d9f553e89b56ad8d851a",
});

// Historia #1147 (ADR 0181, enmienda): recorrer una vía aunque no haya tramos por comprobar a la
// vista. `{nombre}` = nombre de la vía. La marca lleva el sha256 del JSON de `RECORRE_VIA_TEXTOS` con
// claves ordenadas, sin espacios y sin escapar lo no ASCII: cambiar un texto exige renovarla.
export const RECORRE_VIA_TEXTOS = Object.freeze({
  cercana: "Tienes cerca la {nombre}.",
  lejosVia: "Estás lejos de la {nombre}.",
  recorrerCercana: "Recorrer esta vía",
  seguir: "Seguir esta vía",
  verFicha: "Ver la ficha de la vía",
});
export const RECORRE_VIA_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-31",
  comentario: "encargo del fundador en la historia #1147",
  sha256: "0030ea766d9927a2754b8dc843563374d65ba85155b256bf8647acfe64856239",
});

// Historia #1150: extremos y km aproximado de la vía en Recorre, sobre el eje de `datos/ejes.json`
// (ADR 0184), que nunca se dibuja. `{x}` `{y}` km con coma y un decimal; `{a}` `{b}` lo que falta.
// Los extremos son los del trazado en la cartografía, no los del camino, y no hay hitos. La marca
// lleva el sha256 del JSON de `RECORRE_KM_TEXTOS` con claves ordenadas, sin espacios y sin escapar
// lo no ASCII: cambiar un texto exige renovarla. Sin marca no se pide el eje.
export const RECORRE_KM_TEXTOS = Object.freeze({
  extremo: "{orientacion} · km {km}",
  extremoSinRumbo: "Extremo · km {km}",
  extremosTitulo: "Extremos del trazado en la cartografía, no siempre los del camino; sin hitos",
  falta: "Faltan {a} km al extremo {inicio} y {b} km al {fin}.",
  faltaRamal: "Faltan {a} km hasta donde sale de la vía y {b} km hasta el final del ramal.",
  faltaSinRumbo: "Faltan {a} km hasta el km 0 y {b} km hasta el km {y}.",
  km: "Km aproximado {x} de {y}",
  kmParte: "Estás en una parte separada de la vía: km aproximado {x} de {y} de esa parte",
  kmRamal: "Estás en un ramal: km aproximado {x} de {y} del ramal",
  marca: "km {km}",
  orientativo: "Km orientativo, calculado sobre cartografía informativa; sin hitos.",
  volver: "Volver a mi posición",
  rumbos: Object.freeze({
    e: "este",
    n: "norte",
    ne: "noreste",
    no: "noroeste",
    o: "oeste",
    s: "sur",
    se: "sureste",
    so: "suroeste",
  }),
});
export const RECORRE_KM_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-31",
  comentario: "encargo del fundador en la historia #1150",
  sha256: "dc81b38ef821065c4e5d440856f7d657f3f742773c7e0468763d2874a9099f5c",
});

// Historia #1151: con qué otras vías pecuarias se cruza o se junta la vía elegida en Recorre
// (`contactos` de `datos/ejes.json`, ADR 0185). El km es el del eje de la vía elegida; nada se dibuja
// entre vías y tocarse en el mapa no dice que se pueda ir de una a otra. `{nombre}` la otra vía;
// `{x}` el km central y `{a}` `{b}` los de un intervalo, con coma y un decimal. La marca lleva el
// sha256 del JSON de `RECORRE_CONTACTOS_TEXTOS` con claves ordenadas, sin espacios y sin escapar lo
// no ASCII: cambiar un texto exige renovarla. Sin marca no sale el bloque.
export const RECORRE_CONTACTOS_TEXTOS = Object.freeze({
  aviso: "Sale de las franjas de la cartografía informativa de vías pecuarias. Que dos vías se toquen en el mapa no dice que en el terreno se pueda ir de una a otra. Solo salen vías pecuarias de este mapa: puede haber otras, y otros caminos.",
  elegir: "Elegir {nombre}",
  fuera: "fuera de la zona analizada",
  intervalo: "{nombre} · del km aproximado {a} al {b}",
  intervaloParte: "{nombre} · del km aproximado {a} al {b} de una parte separada",
  intervaloRamal: "{nombre} · del km aproximado {a} al {b} del ramal",
  km: "{nombre} · km aproximado {x}",
  kmParte: "{nombre} · km aproximado {x} de una parte separada",
  kmRamal: "{nombre} · km aproximado {x} del ramal",
  marca: "{nombre} · km {x}",
  ninguno: "No se cruza ni se junta con otras vías pecuarias de este mapa.",
  titulo: "Se cruza o se junta con",
  verEnMapa: "Ver en el mapa",
});
export const RECORRE_CONTACTOS_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2027-01-01",
  comentario: "encargo del fundador en la historia #1151",
  sha256: "37d5d92e2d95e78336700f22f82724c2e1630ab29bfbaafb98423bc847c8b45d",
});

// Historia #1156: una vía con menos de `umbral` de su eje dentro de la zona analizada (medido
// sobre el eje, como la cinta: `longitud_eje_m` y `fuera_ambito_km_m` de `vias.json`) no dice «sin
// marcas» como si estuviera bien: lo dice Recorre (encima de la cinta y en su leyenda) y la ficha de
// la vía. 0,25: entre las vías que se pueden recorrer hay un hueco entre el 8 % y el 48 % analizado; por debajo de una cuarta parte, casi
// toda la vía queda sin mirar. `{parte}` = `parte` o `parteMenos` (con `{n}` = % entero). La marca
// lleva el sha256 del JSON de `RECORRE_POCO_ANALIZADA` con claves ordenadas, sin espacios y sin
// escapar lo no ASCII: cambiar un texto exige renovarla. `avisoConMarcas` va cuando la vía tiene
// tramos por comprobar y en la ficha (que no los mira); `fuera` es la clave de la leyenda de los km
// de la cinta fuera de la zona analizada (`fuera_ambito_km_m` de `vias.json`), en toda vía.
export const RECORRE_POCO_ANALIZADA = Object.freeze({
  aviso:
    "Solo hemos podido mirar una parte pequeña de esta vía ({parte} de su recorrido): el resto queda fuera de la zona que analizamos. Que aquí no haya marcas no dice cómo está el camino.",
  avisoConMarcas:
    "Solo hemos podido mirar una parte pequeña de esta vía ({parte} de su recorrido): el resto queda fuera de la zona que analizamos. Lo que no hemos mirado no dice cómo está el camino.",
  fuera: "Fuera de la zona analizada",
  parte: "el {n} %",
  parteMenos: "menos del 1 %",
  sinMarcas: "Sin marcas en la parte que hemos podido mirar",
  umbral: 0.25,
});
export const RECORRE_POCO_ANALIZADA_VALIDACION = Object.freeze({
  fecha: "2026-12-31",
  comentario: "encargo del fundador en la issue #1156",
  sha256: "133386dbceccca84a7070ee212ecafa6c453075aa2c5a96bdab6db9cca8990b2",
});

// Historia #906 (ADR 0160 §6 y §8): rótulos de las cintas de los ejes secundarios del modo Ruta
// (`{n}` = número del eje, `{km}` = km del eje del que sale, con coma decimal). Copia literal de
// `SECONDARY_RIBBON_BRANCH_TEMPLATE` y `SECONDARY_RIBBON_PART_TEMPLATE` (domain/published_stretches.py,
// marca `SECONDARY_STRETCH_TEXT_VALIDATION`). Aprobados tal cual por el fundador el 2026-12-22 (comentario
// de #902). La marca lleva el sha256 del JSON de `RUTA_EJES_SECUNDARIOS` con claves ordenadas, sin
// espacios y sin escapar lo no ASCII: cambiar un texto sin renovarla hace fallar el test de CA10 de #906.
// Mientras sea `null`, app.js no entrega los rótulos: no se dibujan las cintas de los ejes secundarios
// ni sus tramos (van a «no se pueden situar»).
export const RUTA_EJES_SECUNDARIOS = Object.freeze({
  parte: "Parte {n} · separada del resto de la vía",
  ramal: "Ramal {n} · sale del km {km}",
});
export const RUTA_EJES_SECUNDARIOS_VALIDACION = Object.freeze({
  fecha: "2026-12-22",
  comentario: "comentario del fundador en la issue #902 (issuecomment-7949059347)",
  sha256: "5e08c8306acc53a6df7d5872f3a60eca30a71a73187c1e27fb5d73b1accab83c",
});

// Historia #864 (ADR 0161): marca de validación del fundador de `CONFIG.textos.historia` (fecha,
// comentario y sha256 del JSON con claves ordenadas, sin espacios y sin escapar lo no ASCII, como
// `RECORRIDO_TEXTOS_VALIDACION`). Mientras sea `null`, no hay comparación de vuelos en la ficha
// (desde #1126 su botón abre directamente el reproductor). Aprobados tal cual por el fundador el
// 2026-12-22 (comentario de la issue #864). Cambiar un texto sin renovar la huella hace fallar el
// test de CA11 de #864.
export const HISTORIA_TEXTOS_VALIDACION = Object.freeze({
  fecha: "2026-12-30",
  comentario: "textos renovados en la historia #1126 (aprobación permanente; antes #1125); origen: issues #820, #862 y #864",
  sha256: "114aaf1ef5003173666a2b1763d3b9878e5cd76976e0359d13b299dd559f51cd",
});

// Historia #912: marca de validación del aviso «el vuelo de la cortina no ha cargado»
// (`CONFIG.textos.vueloNoDisponible`, fuera de `CONFIG.textos.historia` para no romper la huella
// sellada de #864). Fecha, comentario y sha256 del texto en UTF-8. Mientras sea `null`, el
// controlador no lee el texto y la cortina falla en silencio como antes. Aprobado tal cual por el
// fundador el 2026-12-22 (comentario de la issue #912). Cambiar el texto sin renovar la huella hace
// fallar el test de CA6 de #912.
export const HISTORIA_AVISO_VUELO_VALIDACION = Object.freeze({
  fecha: "2026-12-22",
  comentario: "comentario del fundador en la issue #912 (issuecomment-7957266322)",
  sha256: "bc7d0ec6be378fb6e79e0bbd5df10f602c969ff756d7d880b14af21026b3406c",
});

export const CONFIG = Object.freeze({
  // Índice de municipios publicado por `publicar-capas` (#84). Rutas relativas al sitio.
  indice: "datos/indice.json",
  datos: "datos/",

  // Fondos del mapa (historia #185, ADR 0051). WMTS del IGN, solo KVP. Cada fondo lleva sus
  // atribuciones, visibles mientras está activo (NOTICE). «mapa» para ver España y la
  // cobertura; «ortofoto» para leer el terreno en un municipio.
  fondos: Object.freeze([
    Object.freeze({
      id: "mapa",
      titulo: "Mapa",
      // Historia #1126: entidad que nombran sus atribuciones, para la línea compacta en móvil.
      entidad: "IGN",
      // Verificado 2026-11-27, REGISTRY.md «WMTS IGN-Base gris».
      url: "https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBase-gris&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}",
      minZoom: 5,
      maxZoom: 19,
      atribuciones: Object.freeze(["IGNBase-gris CC BY 4.0 scne.es"]),
    }),
    Object.freeze({
      id: "ortofoto",
      titulo: "Ortofoto",
      entidad: "IGN",
      // Verificado 2026-11-26, REGISTRY.md «PNOA», WMTS visor #85.
      url: "https://www.ign.es/wmts/pnoa-ma?service=WMTS&request=GetTile&version=1.0.0&layer=OI.OrthoimageCoverage&style=default&tilematrixset=GoogleMapsCompatible&format=image/jpeg&tilematrix={z}&tilerow={y}&tilecol={x}",
      minZoom: 5,
      maxZoom: 19,
      // Rótulos y carreteras del IGN sobre la ortofoto, para no perder la orientación al entrar
      // en un municipio (PNG transparente; verificado 2026-11-27, REGISTRY.md «IGN-Base»).
      rotulos:
        "https://www.ign.es/wmts/ign-base?service=WMTS&request=GetTile&version=1.0.0&layer=IGNBaseOrto&style=default&tilematrixset=GoogleMapsCompatible&format=image/png&tilematrix={z}&tilerow={y}&tilecol={x}",
      atribuciones: Object.freeze([
        "PNOA 2023 CC-BY 4.0 scne.es",
        "MosaicoSentinel2 2018-2026 CC-BY 4.0 ign.es",
        "IGNBaseOrto CC BY 4.0 scne.es",
      ]),
    }),
  ]),
  // Fondo de la vista de España; al entrar en un municipio se pasa a `fondoMunicipio` salvo que
  // la persona haya elegido uno (decisión del fundador, 2026-11-27).
  // Historia #856 (ADR 0154, enmienda del ADR 0051 §3): con modos, el fondo automático es el del
  // modo activo (`fondo` en modos.js), en España y en un municipio; estos dos quedan para el
  // controlador sin modos (los tests de historias anteriores).
  fondoInicial: "mapa",
  fondoMunicipio: "ortofoto",

  // Vista de España (peninsular y Baleares) como [oeste, sur, este, norte], lon/lat.
  espana: Object.freeze([-9.6, 35.9, 4.4, 43.9]),

  // Cobertura (historia #185): contornos de los municipios con datos, de `publicar-cobertura`.
  // Historia #886: con las dos capas encendidas, sus dos frases se leen como una sola.
  atribucionUnida: Object.freeze({
    ids: Object.freeze(["discrepancias", "candidatos"]),
    texto: "Tramos por comprobar y tramos revisados elaborados por Paso Común a partir de las fuentes que cita cada ficha",
  }),
  cobertura: Object.freeze({
    ruta: "datos/cobertura.geojson",
    atribucion: "CC BY 4.0 ign.es",
    entidad: "IGN",
    // Por debajo de este zoom se ve la etiqueta del primer hito en lugar de los contornos.
    zoomEtiqueta: 9,
  }),

  // Historia #238 (ADR 0144): estado del inventario de caminos por municipio, de
  // `publicar-inventario`. Fichero global sin geometría (no está en `indice.json`). Solo se pide si
  // está publicado; un test ata este valor a que exista `site/datos/inventario.json` y a que la
  // marca de los textos (`INVENTORY_TEXT_VALIDATION`) esté vigente. Los textos vienen del fichero.
  inventario: Object.freeze({
    publicado: true,
    ruta: "datos/inventario.json",
    formato: "inventario_caminos@1",
  }),

  // Historia #249: página del modelo de solicitud del inventario (Ley 19/2013). Solo se enlaza si
  // `publicado`; un test exige que coincida con la existencia de `site/modelo-solicitud-inventario.html`
  // (que `publicar-solicitud-inventario` genera solo con revisión jurídica vigente) y que el rótulo
  // sea el del texto con huella. Sin revisión: `false` y ningún enlace.
  solicitudInventario: Object.freeze({
    publicado: false,
    ruta: "modelo-solicitud-inventario.html",
    rotulo: "Modelo de solicitud del inventario de caminos (para presentar por la asociación)",
  }),

  // Kit de campo (historia #223): índice publicado por `publicar-kit-campo` (#213). Solo se enlaza
  // una clave de `ficheros` que esté aquí; `{tamano}` es el tamaño legible. Rótulos aprobados por
  // el fundador el 2026-11-27. El de QField no lleva tamaño y solo sale si el índice trae la clave.
  kit: Object.freeze({
    // Historia #602: el kit solo se pide si está publicado en `site/datos/kit/`. Sin él, pedir el
    // índice daba un 404 y un error de consola en cada visita. Un test exige que este valor
    // coincida con la existencia de `site/datos/kit/indice.json`: quien publique el kit lo enciende.
    publicado: false,
    indice: "datos/kit/indice.json",
    base: "datos/kit/",
    formatos: Object.freeze({
      gpx: "Descargar GPX ({tamano})",
      kml: "Descargar KML ({tamano})",
      qfield: "Descargar proyecto de campo (QField)",
    }),
  }),

  // Historia #407: carga por zona de las capas con `ambito: "zona"`. `margen` es la fracción del
  // encuadre con que se amplía para decidir qué municipios entran; `retardoMs`, la espera tras
  // parar el movimiento antes de cargar.
  // Historia #878: límites de carga. Por debajo de `zoomMinimo` solo se pide el municipio elegido;
  // por encima, como mucho `maxMunicipios` (el elegido y los más cercanos al centro del encuadre).
  zona: Object.freeze({ margen: 0.1, retardoMs: 300, zoomMinimo: 12, maxMunicipios: 4 }),

  // Historia #856 (ADR 0154): grupos de la hoja «+N», en este orden. Un grupo sin capas ofrecidas
  // no se muestra (hoy «historicas» no tiene ninguna y no está en index.html). Las capas de
  // «contexto» no pertenecen a ningún modo: solo se encienden desde la hoja (decisión del fundador).
  grupos: Object.freeze([
    Object.freeze({ id: "oficiales", titulo: "Oficiales" }),
    Object.freeze({ id: "actuales", titulo: "Actuales" }),
    Object.freeze({ id: "historicas", titulo: "Históricas" }),
    Object.freeze({ id: "indicios", titulo: "Estado de los caminos" }),
    Object.freeze({ id: "contexto", titulo: "Contexto" }),
  ]),
  // Historia #856: rótulos «Indicio a verificar» / «Tramo a verificar» en el mapa desde este zoom
  // (valor inicial a revisar con el fundador).
  etiquetas: Object.freeze({ zoomMin: 15 }),

  capas: Object.freeze([
    Object.freeze({
      id: "vias_pecuarias",
      titulo: "Vías pecuarias (Comunidad de Madrid)",
      nombre: "Vía pecuaria",
      kitNombre: "Vías pecuarias",
      fuente: "Red de Vías Pecuarias, IDEM, Comunidad de Madrid",
      atribucion: "CC BY 4.0 Comunidad de Madrid",
      propiedadNombre: "nombre",
      tipo: "poligono",
      // Los colores y trazos viven en estilos-capas.js (#165); aquí solo se nombra la clave.
      estilo: Object.freeze({ clave: "viasPecuarias" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "oficiales",
      muestra: "pc-muestra--vias",
      entidad: "Comunidad de Madrid", // #1126: línea compacta de la atribución en móvil
      orden: 10,
      // Historia #406: se carga una vez para todo el ámbito (sin corte en las lindes).
      ambito: "global",
    }),
    Object.freeze({
      id: "camino_actual",
      titulo: "Camino actual (red de transporte del IGN, sin asfaltar)",
      // Historia #490: `nota` y `textoFicha` literales, aprobados por el fundador el 2026-12-02 en la
      // issue. Estar en la red del IGN no indica que el camino sea público.
      nota: "Camino sobre el terreno según el IGN. No indica que sea público",
      nombre: "Camino actual",
      kitNombre: "Camino actual",
      fuente: "Red de transporte, IGN",
      atribucion: "Obra derivada de IGR-RT 2026 CC-BY 4.0 Instituto Geográfico Nacional",
      propiedadNombre: null,
      textoFicha:
        "Camino sin asfaltar que existe sobre el terreno según la red de transporte del IGN. El IGN registra los caminos que se ven, sean públicos o privados: estar en esta capa no indica que el camino sea público ni que se pueda pasar.",
      tipo: "linea",
      estilo: Object.freeze({ clave: "caminoActual" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "actuales",
      muestra: "pc-muestra--camino",
      entidad: "IGN", // #1126: línea compacta de la atribución en móvil
      orden: 30,
      // Historia #407: se carga por zona (el municipio elegido y los que entran en pantalla).
      ambito: "zona",
    }),
    // Historia #226: montes de utilidad pública (#224, ADR 0067). Capa de contexto, apagada: no es un
    // indicio (sin halo ni punteado) y no afirma qué régimen de paso tiene cada monte. Título y nota
    // aprobados por el fundador el 2026-11-27 (también valen para #197).
    Object.freeze({
      id: "montes_utilidad_publica",
      titulo: "Montes de utilidad pública (catálogo)",
      nota: "Capa de contexto. Consulta la normativa aplicable en cada caso",
      nombre: "Monte de utilidad pública",
      kitNombre: "Montes de utilidad pública (catálogo)",
      fuente: "Montes de utilidad pública, IDEM, Comunidad de Madrid",
      atribucion: "CC BY 4.0 Comunidad de Madrid",
      propiedadNombre: "nombre",
      propiedadCodigo: "codigo_monte",
      // Sin la capa en ningún municipio del índice, el panel no ofrece el interruptor (CA4 de #226).
      ocultarSiAusente: true,
      tipo: "poligono",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "montesUtilidadPublica" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "contexto",
      muestra: "pc-muestra--monte",
      entidad: "Comunidad de Madrid", // #1126: línea compacta de la atribución en móvil
      orden: 20,
    }),
    // Historia #355: zona de servidumbre aproximada de los cauces (#354, ADR 0068). Capa de contexto,
    // apagada y debajo de todas. El texto de la ficha es el aprobado por el fundador en #196, literal
    // (un test lo compara con el dominio y con lo publicado).
    Object.freeze({
      id: "servidumbre_cauces",
      titulo: "Zona de servidumbre aproximada de los cauces",
      nota: "Capa de contexto. Es una aproximación, no un deslinde",
      nombre: "Zona de servidumbre aproximada",
      kitNombre: "Zona de servidumbre aproximada de los cauces",
      fuente: "Cursos de agua (Hidrografía), IGN",
      atribucion: "Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es",
      propiedadNombre: "nombre",
      textoFicha:
        "Zona de servidumbre aproximada de la margen de un cauce (art. 6 TRLA), calculada a partir del eje del cauce de la capa del IGN. Es una aproximación, no un deslinde.",
      ocultarSiAusente: true,
      tipo: "poligono",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "servidumbreCauces" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "contexto",
      muestra: "pc-muestra--servidumbre",
      entidad: "IGN", // #1126: línea compacta de la atribución en móvil
      orden: 5,
    }),
    // Historia #402: planeamiento (#401, ADR 0119). Capa de contexto, apagada y debajo de los trazados.
    // La ficha muestra el texto oficial literal del dato entre comillas con su fuente; ningún texto
    // propio de la capa califica nada. Sin cálculo en el visor.
    Object.freeze({
      id: "planeamiento",
      titulo: "Planeamiento",
      nota: "Capa de contexto. La fecha es la del instrumento, no prueba su vigencia actual",
      nombre: "Planeamiento",
      kitNombre: "Planeamiento",
      fuente: "Clasificación del suelo, IDEM, Comunidad de Madrid",
      atribucion: "CC BY 4.0 Comunidad de Madrid",
      propiedadNombre: null,
      // Campos de la ficha, en este orden y solo estos (historia #402): propiedad del dato -> rótulo.
      camposFicha: Object.freeze([
        Object.freeze({ propiedad: "texto_oficial", rotulo: "Texto oficial", comillas: true }),
        Object.freeze({ propiedad: "instrumento", rotulo: "Instrumento" }),
        Object.freeze({ propiedad: "fecha_instrumento", rotulo: "Fecha del instrumento", fecha: true }),
        Object.freeze({ propiedad: "fecha_consulta", rotulo: "Fecha de consulta", fecha: true }),
      ]),
      ocultarSiAusente: true,
      tipo: "poligono",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "planeamiento" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "contexto",
      muestra: "pc-muestra--planeamiento",
      entidad: "Comunidad de Madrid", // #1126: línea compacta de la atribución en móvil
      orden: 6,
    }),
    // Historia #633: puntos del NGBE (#632). Capa de contexto, apagada y de puntos. `textoFicha` y la
    // atribución son literales del dominio (`NAMED_PLACE_CARD`, `NAMED_PLACE_ATTRIBUTION`); un test
    // los compara. No entra en el kit de campo ni en el GPX. Nunca se muestra el nombre del lugar.
    Object.freeze({
      id: "nomenclator_ngbe",
      titulo: "Fuentes y puentes (NGBE)",
      nombre: "Lugar con nombre (NGBE)",
      kitNombre: "Fuentes y puentes (NGBE)",
      fuente: "Nomenclátor Geográfico Básico de España, IGN",
      atribucion: "Obra derivada de NGBE Continua CC-BY 4.0 ign.es",
      propiedadNombre: null,
      propiedadSubtipo: "subtipo",
      rotulosSubtipo: Object.freeze({
        fuente: "Fuente",
        manantial: "Manantial",
        pozo: "Pozo",
        puente: "Puente",
      }),
      textoFicha:
        "Lugares con nombre del Nomenclátor Geográfico Básico del IGN. Es un topónimo: no prueba que el punto exista hoy ni que se pueda acceder a él. No modifica la confianza de ningún tramo por comprobar.",
      ocultarSiAusente: true,
      tipo: "punto",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "nomenclatorNgbe" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "contexto",
      muestra: "pc-muestra--ngbe",
      entidad: "IGN", // #1126: línea compacta de la atribución en móvil
      orden: 35,
    }),
    // Historia #95: indicios de discrepancia publicados por #94 (ADR 0044). Nace apagada: un
    // indicio no debe ser lo primero que se lea del mapa. Su trazo punteado la distingue
    // de una vía pecuaria y del camino actual.
    Object.freeze({
      id: "discrepancias",
      titulo: "Tramos por comprobar",
      nombre: "Tramo por comprobar",
      kitNombre: "Tramos por comprobar",
      fuente: "Paso Común, tramos por comprobar",
      atribucion: "Tramos por comprobar elaborados por Paso Común a partir de las fuentes que cita cada ficha",
      propiedadNombre: null,
      tipo: "indicio",
      visibleInicial: false,
      // Confianza ausente o desconocida: el nivel menos enfático, no se oculta el indicio.
      estilo: Object.freeze({
        porPropiedad: "confianza",
        claves: Object.freeze({
          baja: "indicioBaja",
          media: "indicioMedia",
          alta: "indicioAlta",
        }),
        defecto: "indicioBaja",
      }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "indicios",
      muestra: "pc-muestra--indicio pc-muestra--media",
      entidad: "Paso Común", // #1126: línea compacta de la atribución en móvil
      orden: 40,
      ambito: "zona",
    }),
    // Historia #825 (ADR 0145): tramos de indicio revisados con un calificativo informativo (#820).
    // Sin fichero propio: `datosDe` la alimenta del fichero de indicios (una sola petición); el
    // controlador le da las features con `informativo` válido. Nace apagada; sin GPX ni avisos.
    // Título y nota: literales aprobados por el fundador (`INFORMATIVOS_VALIDACION`).
    Object.freeze({
      id: "discrepancias_informativas",
      titulo: "Trazados informativos (prioridad baja)",
      datosDe: "discrepancias",
      nota: "Tramos revisados por una persona que difieren del trazado oficial pero no impiden el paso. Son informativos: no indican ninguna irregularidad. Pueden interesar al ayuntamiento para aclarar el trazado.",
      fuente: "Paso Común, tramos por comprobar",
      atribucion: "Tramos por comprobar elaborados por Paso Común a partir de las fuentes que cita cada ficha",
      propiedadNombre: null,
      tipo: "indicio",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "indicioInformativo" }),
      // Valor inicial a revisar con el fundador: debajo de los indicios (40).
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "indicios",
      muestra: "pc-muestra--informativo",
      entidad: "Paso Común", // #1126: línea compacta de la atribución en móvil
      orden: 38,
      ambito: "zona",
    }),
    // Historia #171: tramos a verificar aprobados a mano y publicados por #170 (ADR 0048). Nace
    // apagada, como los indicios; su ficha es la de los indicios (misma forma, ADR 0044).
    Object.freeze({
      id: "candidatos",
      titulo: "Tramos por comprobar revisados por una persona",
      nombre: "Tramo revisado, por comprobar",
      kitNombre: "Tramos por comprobar revisados por una persona",
      fuente: "Paso Común, tramos por comprobar revisados por una persona",
      atribucion: "Tramos revisados, por comprobar, elaborados por Paso Común a partir de las fuentes que cita cada ficha",
      propiedadNombre: null,
      tipo: "candidato",
      visibleInicial: false,
      estilo: Object.freeze({ clave: "candidato" }),
      // Historia #856: grupo de la hoja «+N» y clases de su muestra (las de su fila en index.html).
      grupo: "indicios",
      muestra: "pc-muestra--candidato",
      entidad: "Paso Común", // #1126: línea compacta de la atribución en móvil
      orden: 50,
    }),
  ]),

  // Historia #369 (ADR 0058, ADR 0077 y el ADR de #369): formulario de avisos con foto. Detrás del
  // interruptor `AVISOS_ABIERTOS` (abajo), apagado hasta que exista la asociación responsable.
  // Encenderlo exige una PR con `receptor` (el Worker de #368), `sitekey` de Turnstile,
  // `responsable`, `informacionCompleta` (ruta de una página de `site/`) y la marca de validación
  // del fundador de `textos` (`AVISOS_TEXTOS_VALIDACION`); un test lo comprueba (CA10).
  avisos: Object.freeze({
    receptor: null,
    sitekey: null,
    // Script de Turnstile: debe cargarse de su origen, sin proxy ni caché (ADR de #369). Solo se
    // inserta al abrir el formulario por primera vez con el interruptor encendido.
    scriptTurnstile: "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit",
    accionTurnstile: "aviso",
    responsable: null,
    informacionCompleta: null,
    // Plantillas públicas y nombres de mes: copia LITERAL de `domain/notice.py` (`PUBLIC_TEMPLATES`,
    // `MONTH_NAMES`; validadas en el ADR 0058). Un test las compara (CA12).
    plantillas: Object.freeze({
      confirma:
        "Aviso ciudadano ({mes_anyo}): quien lo envía indica que en su visita no se podía pasar por este tramo. Es una pista más que hay que comprobar; no es un dictamen.",
      desmiente:
        "Aviso ciudadano ({mes_anyo}): quien lo envía indica que en su visita el camino se podía recorrer por este tramo. El tramo puede estar despejado; hay que comprobarlo.",
      no_concluyente:
        "Aviso ciudadano ({mes_anyo}): la visita no permitió saber si se puede pasar por este tramo. Hace falta comprobarlo sobre el terreno.",
    }),
    meses: Object.freeze([
      "enero",
      "febrero",
      "marzo",
      "abril",
      "mayo",
      "junio",
      "julio",
      "agosto",
      "septiembre",
      "octubre",
      "noviembre",
      "diciembre",
    ]),
    // Textos del formulario: BORRADOR pendiente de validación del fundador (diseño de #369). Su
    // huella (sha256 del JSON con claves ordenadas, sin espacios y sin escapar lo no ASCII) va en
    // `AVISOS_TEXTOS_VALIDACION` al validarlos; cambiar uno exige validarlos otra vez.
    textos: Object.freeze({
      boton: "Enviar un aviso",
      titulo: "Aviso sobre este tramo",
      introduccion:
        "Cuéntanos qué viste en tu visita. Un aviso no es un dictamen ni una acusación contra nadie: es información para verificar el tramo. Nada se publica sin que lo revise una persona.",
      sentidoLeyenda: "¿Qué viste?",
      // En el orden en que se muestran.
      sentidos: Object.freeze({
        desmiente: "Se podía pasar",
        confirma: "No se podía pasar",
        no_concluyente: "No pude saberlo",
      }),
      plantillaPrevia: "Si se publica, se leerá así:",
      mesEtiqueta: "Mes de la visita",
      fotosEtiqueta: "Fotos del tramo (1 o 2)",
      fotosAyuda:
        "Antes de enviarlas, el navegador las reduce y les quita la ubicación, la fecha y los datos del dispositivo. Evita que salgan personas, matrículas o carteles con nombres.",
      fotoAlt: "Foto {n}, ya preparada para el envío",
      quitarFoto: "Quitar la foto {n}",
      preparandoFoto: "Preparando la foto…",
      fotoNoPreparada: "No se ha podido preparar esta foto. Prueba con otra.",
      puntoMarcar: "Marcar un punto en el mapa (opcional)",
      puntoQuitar: "Quitar el punto",
      puntoInstrucciones: "Pulsa sobre el tramo en el mapa. Con Escape se cancela.",
      puntoMarcado: "Punto marcado en el mapa.",
      puntoFuera: "Marca el punto sobre el tramo.",
      correoEtiqueta: "Correo (opcional)",
      correoAyuda: "Solo para preguntarte por este aviso y decirte qué se decidió. Nunca se publica.",
      edad: "Tengo 14 años o más.",
      cesion:
        "Si se publica, la foto se cede con licencia CC0 (dominio público) y no lleva tu nombre: figura como «aviso ciudadano».",
      // `{responsable}` y `{enlace}` (enlace a `informacionCompleta` con el texto `capasEnlace`).
      capasResumen:
        "Responsable: {responsable}. Finalidad: revisar tu aviso y, si se aprueba, publicar la foto (con caras y matrículas tapadas) y el texto de arriba junto al tramo. Derechos: puedes acceder, rectificar, suprimir, limitar u oponerte y pedir la portabilidad (art. 15 a 22 del RGPD); con tu código de aviso puedes pedir el borrado sin dar más datos. Información completa: {enlace}.",
      capasEnlace: "cómo tratamos tus datos",
      capasMas: "Dónde se guardan tus datos y cuánto tiempo",
      capasDetalle:
        "Los avisos se reciben y guardan en Cloudflare, en servidores de la Unión Europea; al abrir este formulario se carga su verificación contra abusos (Turnstile). Plazos: una foto sin revisar se borra a los 3 meses; una rechazada, en 7 días; la publicada sigue mientras el tramo esté publicado o hasta que pidas retirarla; el punto se borra al decidir el aviso; el correo, 30 días después de la decisión y nunca más de 120 días después del envío. También puedes reclamar ante la Agencia Española de Protección de Datos. Si guardas un aviso para enviarlo más tarde, se guarda solo en este dispositivo, sin tu correo, y se borra al enviarlo, si lo borras o a los 7 días.",
      enviar: "Enviar",
      volver: "Volver a la ficha",
      enviando: "Enviando el aviso…",
      noDisponible: "El envío no está disponible ahora mismo. Puedes intentarlo más tarde.",
      erroresResumen: "Revisa estos campos:",
      errorSentido: "Elige qué viste en tu visita.",
      errorMes: "Elige el mes de la visita.",
      errorFotos: "Añade una o dos fotos.",
      errorCorreo: "Escribe un correo válido o deja el campo vacío.",
      errorEdad: "Para enviar un aviso tienes que tener 14 años o más.",
      exitoTitulo: "Aviso recibido",
      // `{codigo}` es el código que devuelve el receptor; no se guarda en el navegador.
      exito:
        "Aviso recibido. Tu código es {codigo}. Guárdalo: con él puedes pedir que se borre tu aviso, sin dar más datos. Nada se publica sin que lo revise una persona. Este código no se guarda en este dispositivo.",
      copiarCodigo: "Copiar el código",
      codigoCopiado: "Código copiado",
      // Historia #541 (ADR 0109 y ADR 0111): fallo de conexión y borrador en el dispositivo. Los
      // textos son los del ADR 0109; `borradoresCerrar` y `borradorResumen` los añade el diseño de
      // #541. `{n}` es un número; `borradorResumen` lleva `{municipio}`, `{sentido}`, `{mes}` y
      // `{fecha}` (dd/mm/aaaa). Todos entran en la huella de `AVISOS_TEXTOS_VALIDACION`.
      noDisponibleRed:
        "Ahora no se puede enviar el aviso: no hay conexión con el servicio que lo recibe. Puede ser un fallo de la red o una interrupción temporal del servicio. Tu aviso no se ha enviado.",
      receptorNoAlcanzable:
        "Ahora mismo no hay conexión con el servicio que recibe los avisos. Puedes preparar el aviso y guardarlo en este dispositivo para enviarlo más tarde.",
      guardarOfrecer:
        "Puedes guardarlo en este dispositivo y enviarlo tú más tarde. Se guardan las fotos ya preparadas (sin ubicación ni datos del dispositivo) y lo que has elegido, pero no tu correo. Se borra al enviarlo, si lo borras o a los 7 días.",
      guardar: "Guardar en este dispositivo",
      guardado:
        "Aviso guardado en este dispositivo. Todavía no se ha enviado: pulsa «Enviar» cuando haya conexión.",
      borradoresTitulo: "Avisos guardados sin enviar ({n})",
      enviarBorrador: "Enviar",
      borrarBorrador: "Borrar",
      borradorBorrado: "Aviso guardado borrado de este dispositivo.",
      borradoresCaducados: "Se han borrado {n} avisos guardados que tenían más de 7 días sin enviar.",
      limiteBorradores:
        "Ya hay 5 avisos guardados en este dispositivo. Envía o borra alguno para guardar otro.",
      noSePuedeGuardar:
        "Este navegador no permite guardar el aviso en el dispositivo. No cierres esta página si quieres volver a intentarlo.",
      borradoresCerrar: "Cerrar",
      borradorResumen: "{municipio} · {sentido} · {mes} · guardado el {fecha}",
    }),

    // Historia #499 (ADR 0098): formulario del aviso de uso «aquí se pasaba». Las listas cerradas
    // (`modos`, `estados`, `roles`) son las de `CONTRATO_USO` del receptor; un test las compara.
    // Textos: BORRADOR pendiente de validación del fundador (`AVISOS_USO_TEXTOS_VALIDACION`).
    // No nombran propietarios ni fincas, no dicen que un camino sea público ni que alguien lo haya
    // cortado. Marcadores: `{decada}`, `{rol}`, `{responsable}`, `{enlace}`, `{codigo}`.
    uso: Object.freeze({
      textos: Object.freeze({
        enlace: "Contar que aquí se pasaba",
        titulo: "Aquí se pasaba",
        introduccion:
          "Si conoces este tramo y recuerdas que se pasaba por aquí, cuéntalo con unas pocas opciones y, si quieres, con hasta dos fotos (de antes y de ahora). Es una pista más para buscar documentos y verificar el tramo. No se publica nada de lo que envías ni se muestra en el mapa.",
        avisoFijo:
          "Que pasara gente no hace público un camino. Tu aviso es solo una pista que una persona revisará: no es un dictamen ni una acusación contra nadie.",
        decadaDesdeEtiqueta: "Desde qué década se pasaba",
        decadaHastaEtiqueta: "Hasta qué década se pasaba",
        decadaElige: "Elige una década",
        decadaRotulo: "Década de {decada}",
        modoLeyenda: "¿Cómo se pasaba? (puedes marcar varias)",
        modos: Object.freeze({
          a_pie: "A pie",
          bici: "En bici",
          caballo: "A caballo",
          ganado: "Con ganado",
          vehiculo: "En vehículo",
        }),
        estadoLeyenda: "¿Cómo está hoy el paso? (puedes marcar varias, salvo «nada» y «no lo sé», que van solas)",
        estados: Object.freeze({
          valla: "Hay una valla",
          cancela: "Hay una cancela",
          cartel: "Hay un cartel",
          cultivo: "Hay un cultivo",
          nada: "No hay nada que lo impida",
          no_se: "No lo sé",
        }),
        fotosLeyenda: "Fotos (opcionales, una de antes y otra de ahora)",
        fotosAyuda:
          "Antes de enviarlas, el navegador las reduce y les quita la ubicación, la fecha y los datos del dispositivo. Evita que salgan personas, matrículas o carteles con nombres.",
        roles: Object.freeze({ antes: "antes", ahora: "ahora" }),
        fotoEtiqueta: "Foto de {rol}",
        fotoAlt: "Foto de {rol}, ya preparada para el envío",
        quitarFoto: "Quitar la foto de {rol}",
        preparandoFoto: "Preparando la foto…",
        fotoNoPreparada: "No se ha podido preparar esta foto. Prueba con otra.",
        correoEtiqueta: "Correo (opcional)",
        correoAyuda: "Solo para preguntarte por este aviso. Nunca se publica.",
        edad: "Tengo 14 años o más.",
        consentimiento: "Puede citarse, sin mi nombre, en un expediente.",
        consentimientoAyuda: "Es opcional: sin marcarla, el aviso se envía igual.",
        // `{responsable}` y `{enlace}` (enlace a `informacionCompleta` con el texto `capasEnlace`).
        capasResumen:
          "Responsable: {responsable}. Finalidad: revisar tu aviso como pista para verificar el tramo; no se publica nada de lo que envías. Derechos: puedes acceder, rectificar, suprimir, limitar u oponerte y pedir la portabilidad (art. 15 a 22 del RGPD); con tu código de aviso puedes pedir el borrado sin dar más datos. Información completa: {enlace}.",
        capasEnlace: "cómo tratamos tus datos",
        capasMas: "Dónde se guardan tus datos y cuánto tiempo",
        capasDetalle:
          "Los avisos se reciben y guardan en Cloudflare, en servidores de la Unión Europea; al abrir este formulario se carga su verificación contra abusos (Turnstile). Los plazos de conservación son los que figuran en la información completa. También puedes reclamar ante la Agencia Española de Protección de Datos.",
        enviar: "Enviar",
        volver: "Volver a la ficha",
        enviando: "Enviando el aviso…",
        noDisponible: "El envío no está disponible ahora mismo. Puedes intentarlo más tarde.",
        // Errores del receptor (CA6): el límite diario y el de un aviso por tramo y día comparten código.
        errorLimite:
          "Hoy ya se han enviado los avisos permitidos desde este dispositivo, o ya hay un aviso tuyo sobre este tramo hoy. Puedes intentarlo mañana.",
        errorVerificacion: "No se ha podido comprobar que eres una persona. Vuelve a intentarlo.",
        errorTamano: "El envío es demasiado grande. Prueba con fotos más pequeñas o sin fotos.",
        erroresResumen: "Revisa estos campos:",
        errorDecada: "Elige las décadas «desde» y «hasta»; «hasta» no puede ser anterior a «desde».",
        errorModo: "Marca al menos una forma de pasar.",
        errorEstado: "Marca cómo está hoy el paso; «nada» y «no lo sé» van solas.",
        errorFotos: "Las fotos no son válidas: puede haber como mucho una de antes y otra de ahora.",
        errorCorreo: "Escribe un correo válido o deja el campo vacío.",
        errorEdad: "Para enviar un aviso tienes que tener 14 años o más.",
        errorTramo: "Este tramo no admite avisos.",
        exitoTitulo: "Aviso recibido",
        // `{codigo}` es el código que devuelve el receptor; no se guarda en el navegador.
        exito:
          "Aviso recibido. Tu código es {codigo}. Guárdalo: con él puedes pedir que se borre tu aviso, sin dar más datos. No se publica nada en el visor: una persona lo revisará como pista. Este código no se guarda en este dispositivo.",
        copiarCodigo: "Copiar el código",
        codigoCopiado: "Código copiado",
      }),
    }),
  }),

  // Historia #480 (ADR 0095): medición de visitas sin cookies. Detrás de `MEDICION_ACTIVA`
  // (apagado). Encender exige `endpoint` (el `/count` de la cuenta de GoatCounter, único origen
  // externo nuevo y solo aquí), `dominio` y la marca `MEDICION_TEXTOS_VALIDACION`; un test lo
  // comprueba (CA8). `maxEventos`: tope de eventos por carga de página.
  medicion: Object.freeze({
    endpoint: null,
    dominio: "pasocomun.org",
    maxEventos: 30,
    // Nota de privacidad del pie: BORRADOR pendiente de validación del fundador (diseño de #480).
    textos: Object.freeze({
      resumen: "Privacidad",
      parrafos: Object.freeze([
        "Para saber si este mapa le sirve a alguien, contamos las visitas con GoatCounter, un servicio de estadísticas de código abierto que guarda los datos en servidores de la Unión Europea (Finlandia y Alemania).",
        "Se cuentan, solo en totales: las visitas al mapa; qué municipios, tramos y vías pecuarias se abren; el sitio web desde el que se llega, sin la dirección completa de la página; y el navegador, el sistema, el idioma y el país aproximado.",
        "No usamos cookies ni guardamos nada en tu navegador para contar. GoatCounter no guarda tu dirección IP ni la identificación completa de tu navegador; solo las usa unas horas, sin escribirlas en disco, para no contar dos veces la misma visita.",
        "No se cuenta nada si tu navegador pide no ser rastreado (Global Privacy Control o «Do Not Track»), ni mientras usas el modo recorrer. Tu posición en ese modo nunca sale de tu dispositivo, y los avisos con foto no se cuentan.",
        "Si bloqueas el contador, el mapa funciona igual.",
      ]),
    }),
  }),

  // Historia #408: modo recorrer. Umbrales: valores iniciales, no validados. Los textos no
  // mencionan fincas, propietarios ni cortes. `{n}` son metros; `{nombre}`, el de la vía.
  recorrer: Object.freeze({
    cercaM: 100,
    margenAmbitoM: 500,
    precisionBajaM: 50,
    maximumAgeMs: 5000,
    timeoutMs: 20000,
    // Historia #409: capa que se resalta como franja en modo recorrer y aviso de precisión. El texto es
    // LITERAL, aprobado por el fundador en la issue #409 (2026-12-01): cambiar una palabra exige una
    // aprobación nueva (como `CONNECTION_TEXT_VALIDATION`). No menciona fincas, propietarios ni cortes.
    capaViasId: "vias_pecuarias",
    avisoPrecision: Object.freeze({
      texto:
        "La franja dibujada es la de la cartografía informativa de la Comunidad de Madrid (IDEM): no es un deslinde y puede no coincidir con el terreno. Un desvío aparente puede seguir dentro de la anchura legal de la vía.",
      validacion: Object.freeze({ fecha: "2026-12-01", comentario: "comentario del fundador en la issue #409" }),
    }),
    // Historia #411: partes de la franja oficial que no se proponen para recorrer. Las categorías son
    // las del planeamiento publicado (#402); sin dato de planeamiento no se excluye nada. El texto es
    // LITERAL, aprobado por el fundador en la issue #411 (2026-12-12): cambiar una palabra exige una
    // aprobación nueva. No menciona fincas, propietarios ni cortes.
    exclusion: Object.freeze({
      capaPlaneamientoId: "planeamiento",
      categorias: Object.freeze(["urbano", "urbanizable", "parcelacion_catalogada"]),
      texto:
        "En este tramo la cartografía oficial pasa por una zona urbanizada. No lo proponemos para recorrer; puede pasar por calles o por terrenos con acceso privado.",
      validacion: Object.freeze({ fecha: "2026-12-12", comentario: "comentario del fundador en la issue #411" }),
    }),
    textos: Object.freeze({
      // Historia #1126: «Seguir mi posición» para que no se confunda con la pestaña Recorre.
      boton: "Seguir mi posición",
      botonActivo: "Dejar de seguir",
      buscando: "Buscando tu posición…",
      cerca: "Estás a {n} m de la {nombre}.",
      dentro: "Estás dentro de la franja de la {nombre}.",
      lejos: "Estás lejos de cualquier vía pecuaria del mapa.",
      fuera: "Estás fuera de la zona con datos del visor.",
      permiso: "Para ver tu posición, permite el acceso a la ubicación en el navegador.",
      sinGeolocalizacion: "Este dispositivo no permite obtener la ubicación.",
      noDisponible: "No se puede obtener tu posición ahora mismo. Seguimos intentándolo.",
      tiempoAgotado: "Tardamos en obtener tu posición. Seguimos intentándolo.",
      viasSinCargar: "Las vías pecuarias aún se están cargando.",
      viaSinNombre: "vía pecuaria",
      precisionBaja: "Precisión baja (±{n} m).",
      nota: "La posición se calcula en tu teléfono y no se envía ni se guarda. La cartografía es orientativa.",
    }),
  }),

  // Historia #405: ficha de la vía pecuaria entera (`site/datos/vias.json`, ADR 0083). Valores
  // iniciales: textos y umbral aprobados por el fundador el 2026-12-01 (`FICHA_VIA_VALIDACION`);
  // cambiar uno exige un visto bueno nuevo. «{n}» y «{lista}» los pone el controlador.
  // Historia #524: ruta de la página de historia de las vías pecuarias (#520) o `null` mientras no exista:
  // sin ella no se pinta enlace. Activarlo es una historia posterior.
  paginaHistoria: null,

  // Historia #1112 (ADR 0180): «Su historia» en la ficha de la vía y el panel de la red. El fichero se
  // pide la primera vez que hace falta. `licencias` dice en llano la licencia de cada tipo de fuente
  // (la literal está en el dato y en su procedencia).
  relatos: Object.freeze({
    ruta: "relatos.json",
    formato: "relatos@1",
    textos: Object.freeze({
      seccion: "Su historia",
      panel: "La historia de la red",
      documentado: "Documentado",
      tradicion: "De la tradición",
      noLocalizado: "No localizado en las fuentes consultadas: {que}.",
      fuentes: "Fuentes ({n})",
      buscado: "Dónde se ha buscado ({n})",
      consultado: "consultado el {fecha}",
      aviso: "Relato redactado por Paso Común a partir de las fuentes citadas; cartografía informativa, no deslinde",
      licencias: Object.freeze({
        idem: "CC BY 4.0, Comunidad de Madrid",
        boe: "Basado en datos de la Agencia Estatal Boletín Oficial del Estado",
        bocm: "El BOCM no publica condiciones de reutilización: aquí solo se cita",
        biblioteca_digital_madrid: "Obra de dominio público, Biblioteca Digital de Madrid",
        inventario_cm: "Reutilizable citando fuente y fecha, sin alterar su sentido (Comunidad de Madrid)",
        ign: "CC BY 4.0, Instituto Geográfico Nacional de España",
      }),
    }),
    validacion: RELATOS_TEXTOS_VALIDACION,
    // Historia #1131: el panel de la red enlaza a las citas completas, en `conoce/historia.html`.
    enlaceFuentes: Object.freeze({ rotulo: "Fuentes de la historia", ruta: "conoce/historia.html" }),
  }),

  fichaVia: Object.freeze({
    ruta: "vias.json",
    // #1150: eje aproximado; se pide solo al elegir una vía en Recorre.
    ficheroEjes: "ejes.json",
    metodo: "via_por_cd_vp@1",
    capaId: "vias_pecuarias",
    umbralContinuacion: 0.98,
    // #1156: aviso de vía casi sin analizar, solo con su marca.
    pocoAnalizada: RECORRE_POCO_ANALIZADA_VALIDACION === null ? null : RECORRE_POCO_ANALIZADA,
    validacion: "2026-12-31",
    textos: Object.freeze({
      competencia:
        "Las vías pecuarias son bienes de dominio público de las comunidades autónomas; en Madrid, de la Comunidad de Madrid. Los caminos municipales dependen del ayuntamiento.",
      continuacion:
        "Esta vía continúa fuera de la zona con datos del visor (aquí se muestra el {n} % de su longitud).",
      longitud: "Longitud total según la IDEM: {n} m (de toda la vía, no solo de la parte visible).",
      // «anchura» solo se usa si `vias.json` no trae `anchura_legal` (versión anterior): desde #524 el texto sale del dato.
      anchura: "Anchura legal: sin dato.",
      // Historia #524: rótulos y textos fijos de las secciones nuevas. BORRADOR pendiente del visto bueno del fundador
      // (los textos de tipo, anchura y estado salen aprobados del dato y no se tocan aquí).
      tituloTipo: "Tipo de vía",
      fuenteTipo: "Fuente citada",
      tituloOrdenes: "Órdenes citadas",
      tituloEstado: "Estado jurídico",
      tipoSinDato: "Tipo de vía: sin dato.",
      estadoSinDatos:
        "Sin datos de estado jurídico. Eso no significa que no exista una disposición: no la hemos localizado.",
      historia: "Historia de las vías pecuarias",
      tiposActo: Object.freeze({
        clasificacion: "Clasificación",
        deslinde_inicio: "Inicio del deslinde",
        deslinde_informacion_publica: "Información pública del deslinde",
        deslinde_aprobado: "Deslinde aprobado",
        amojonamiento: "Amojonamiento",
        antecedente_acuerdo_municipal: "Antecedente: acuerdo municipal",
      }),
      municipios: "Recorre: {lista}.",
      verEntera: "Ver entera",
      noDisponible: "La ficha de la vía no está disponible ahora mismo.",
    }),
  }),

  // Historia #460: textos de la lista de tramos de un indicio (aprobados por el fundador el
  // 2026-12-02; la huella está en `TRAMOS_TEXTOS_VALIDACION`). «{n}» es el número de tramos.
  tramos: Object.freeze({
    textos: Object.freeze({
      titulo: "Partes de esta zona por comprobar",
      muyCorto: "muy corto (menos de 50 m)",
      herencia:
        "La ficha, las fuentes, el estado jurídico y las imágenes son los de la zona completa, que abarca {n} tramos. No son específicos de este tramo.",
      sinEje:
        "Esta zona no se ha podido ordenar a lo largo de una vía, así que se muestra completa, sin tramos ni kilómetros.",
      anterior: "Tramo anterior",
      siguiente: "Tramo siguiente",
    }),
  }),

  // Historia #412: GPX de un tramo generado en el navegador (`gpx.js`). Solo las capas de la lista;
  // el aviso del fichero es el de #213 (`GPX_AVISO`) y no se escribe texto nuevo sobre fincas o cortes.
  gpx: Object.freeze({
    capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]),
    textos: Object.freeze({
      boton: "Descargar GPX",
      botonVia: "Descargar GPX de la vía entera",
      aviso: "Tramos y trazados por comprobar sobre el terreno; no son un dictamen ni un deslinde.",
      fallo: "No se ha podido generar el GPX de este tramo.",
      falloVia: "No se ha podido generar el GPX de la vía entera.",
      vacio: "Este tramo no tiene líneas que descargar.",
    }),
  }),

  // Historia #862 (ADR 0157): ritmo del reproductor del recorrido. Valores iniciales, a ajustar
  // con el ritmo real del IGN; la pausa es función pura de los años (`pausaDelPaso`).
  recorrido: Object.freeze({
    pausaBaseMs: 900,
    porAnioMs: 120,
    topeMs: 2200,
    primeroMs: 1800,
    ultimoMs: 3500,
    // Al arrastrar el deslizador, la imagen se pide cuando el dedo se detiene.
    esperaArrastreMs: 150,
    // Peticiones de imagen a la vez como mucho: la del paso y la precarga del siguiente.
    precarga: 1,
  }),

  // Historia #864 (ADR 0161): cortina del modo Historia. Por debajo de este zoom no se dibuja ni se
  // pide ninguna tesela del vuelo (a menos zoom un vuelo antiguo no deja leer los caminos y cada
  // pantalla serían decenas de `GetMap`). Valor inicial del diseñador, a revisar con el uso.
  // Historia #1126: `entidad` del vuelo en la línea compacta de la atribución en móvil (CA9).
  // Historia #1126 (CA9): la entidad de cada vuelo sale de su atribución, por el dominio que la cierra
  // (tabla cerrada); un vuelo sin dominio conocido muestra su atribución entera.
  historia: Object.freeze({
    zoomMinimo: 13,
    entidades: Object.freeze([
      Object.freeze({ dominio: "ejercito.defensa.gob.es", entidad: "Ejército de Tierra" }),
      Object.freeze({ dominio: "scne.es", entidad: "IGN" }),
      Object.freeze({ dominio: "ign.es", entidad: "IGN" }),
    ]),
  }),

  textos: Object.freeze({
    // Historia #856 (ADR 0154): barra de modos, fila de ajustes y hoja «+N». Desde #1126 (ADR 0181),
    // pestañas.
    modos: "Pestañas del mapa",
    modoActivo: "Pestaña {nombre}",
    ajustes: "Ajustes de la pestaña",
    fondo: "Fondo",
    leyenda: "Leyenda",
    masCapas: "+{n} capas",
    masCapa: "+1 capa",
    // Historia #866 (modo Evidencia): textos PROPUESTOS, los aprueba el fundador con la PR. El
    // rótulo usa el nombre de la capa y la confianza en palabras tal cual la publica la ficha.
    rotuloConfianza: "{nombre} · confianza {nivel}",
    leyendaConfianza: Object.freeze({
      titulo: "Confianza de cada tramo",
      // Comprobada contra `descripcion_criterio` y la metodología publicada (ADR 0154, enmienda #866).
      frase: "La confianza dice cómo de clara es la diferencia entre las fuentes. No es un dictamen.",
      niveles: Object.freeze(["alta", "media", "baja"]),
    }),
    // Historia #862 (ADR 0157): reproductor del recorrido. Textos aprobados el 2026-12-22
    // (marca `RECORRIDO_TEXTOS_VALIDACION`). Los dos
    // cierres son copia de rótulos ya aprobados (`nombre` de las capas de indicios y de tramos).
    recorrido: Object.freeze({
      boton: "Ver cómo ha cambiado",
      nombre: "Recorrido por los vuelos de este tramo",
      reproducir: "Reproducir",
      pausar: "Pausar",
      repetir: "Repetir",
      cerrar: "Cerrar recorrido",
      anterior: "Vuelo anterior",
      siguiente: "Vuelo siguiente",
      parteAnterior: "Parte anterior",
      parteSiguiente: "Parte siguiente",
      ocultarTrazo: "Ocultar trazo",
      lineaVuelo: "Vuelo {n} de {N} · {r} m por píxel",
      parte: "Parte {k} de {n}",
      deslizador: "Vuelo",
      valorDeslizador: "{periodo}, vuelo {n} de {N}",
      abierto: "Recorrido abierto",
      pausado: "Pausado en {periodo}",
      fin: "Fin del recorrido",
      cerrado: "Has salido del recorrido",
      cierre: Object.freeze({ indicio: "Tramo por comprobar", tramo: "Tramo revisado, por comprobar" }),
    }),
    // Historia #864 (comparación de vuelos): literales del comentario del refinador en la issue (#864,
    // issuecomment-7954284055), aprobados tal cual por el fundador el 2026-12-22 (marca
    // `HISTORIA_TEXTOS_VALIDACION`). `aviso` es copia de `revisionIndicios.avisoImagenes` (aprobado el
    // 2026-12-21, ADR 0155 §4): un test compara las copias. Desde #1126, `boton` es distinto de
    // `recorrido.boton` (el de la ficha abre la comparación; este, el reproductor).
    historia: Object.freeze({
      titulo: "¿Cómo era antes?",
      linea: "Izquierda: {periodo}. Derecha: ortofoto actual.",
      selector: "Vuelo de la izquierda",
      cortina: "Posición de la cortina",
      valor: "{p} % con {periodo}",
      lejos: "Acércate más para ver la cortina.",
      // Historia #1126 (ADR 0181): el botón del reproductor dentro de la comparación, distinto del de
      // la ficha que la abre; el cierre y la frase sin vuelos del IGN para la cortina.
      boton: "Ver vuelo a vuelo",
      cerrar: "Cerrar la comparación",
      sinVuelos: "No hay vuelos antiguos del IGN para comparar aquí. Puedes verlos vuelo a vuelo.",
      aviso: "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no se pueda pasar.",
    }),
    // Historia #865 (modo Ruta): literales del comentario del refinador en la issue (#865),
    // recomendados tal cual; los confirma el fundador al aprobar la PR. `avisoKm` es copia literal
    // de `STRETCH_KM_WARNING` (domain/published_stretches.py, aprobado el 2026-12-01 en #459): el
    // mismo aviso que ya lleva cada tramo publicado. Un test compara las dos copias.
    ruta: Object.freeze({
      titulo: "Elige una vía pecuaria",
      indicio: "Tramo por comprobar",
      sinIndicio: "Sin marcas automáticas en las fuentes consultadas",
      revisados: "Los tramos revisados por una persona no salen en esta cinta: míralos en el mapa.",
      apagado: "Para ver los tramos por comprobar de esta vía, enciende «Estado de los caminos».",
      nota: "Esto no dice si se puede o no pasar: señala qué partes conviene comprobar",
      sinEje: "Esta vía no tiene eje calculado: no podemos dibujar su cinta",
      avisoKm:
        "Los km se miden sobre un eje calculado a partir de la vía pecuaria completa de la cartografía de la Comunidad de Madrid (IDEM), desde su extremo oeste. Son orientativos: no son un deslinde ni corresponden a hitos sobre el terreno.",
    }),
    sinIndicios: "sin tramos por comprobar publicados",
    sinCandidatos: "sin tramos revisados por una persona publicados",
    // Historia #1108: invitación de las fichas; con avisos apagados lleva a `contacto/`.
    invitacion: "¿Has pasado por aquí? Cuéntanos cómo está",
    invitacionRuta: "contacto/",
    // Historia #1128: la ficha de un tramo en tres niveles (huella en `FICHA_NIVELES_TEXTOS_VALIDACION`).
    fichaNiveles: Object.freeze({
      porQue: "Por qué lo marcamos",
      tramosZona: "Tramos de esta zona ({n})",
      sinCoberturaAqui: "Sin cobertura aquí: {lista}.",
      avisoCorto: "Es una marca automática para comprobar, no un dictamen.",
    }),
    // Historia #1127: tarjeta de Cuida (huella en `CUIDA_TEXTOS_VALIDACION`). `enlace` es la parte de
    // `frase` que lleva a `contacto/`.
    cuida: Object.freeze({
      titulo: "Tramos por comprobar",
      frase: "Son sitios donde no está claro si el camino sigue: si pasas por allí, míralo y cuéntanos cómo está.",
      enlace: "cuéntanos cómo está",
      porComprobar: "{n} por comprobar",
      revisados: "{m} revisados por una persona",
      revisadoUno: "1 revisado por una persona",
      confianza: Object.freeze({ alta: "Confianza alta", media: "Confianza media", baja: "Confianza baja", sin: "Sin dato de confianza" }),
      revisado: "Revisado por una persona",
      ordenMas: "Orden: más confianza primero",
      ordenMenos: "Orden: menos confianza primero",
      verLista: "Ver la lista",
      ocultarLista: "Ocultar la lista",
      elegir: "Elige un municipio para ver sus tramos por comprobar.",
      buscar: "Buscar municipio",
      vacio: "No hay tramos por comprobar publicados en {municipio}. Eso no quiere decir que todo esté comprobado.",
      error: "No se pudieron cargar los tramos de {municipio}. Recarga la página para volver a intentarlo.",
      cargando: "Cargando…",
      kit: "Kit de campo",
      lista: "Tramos por comprobar de {municipio}",
      comoCuidar: "Cómo cuidar los caminos",
      comoCuidarRuta: "cuidar/",
    }),
    // Historia #1129: resumen del municipio (Conoce), tramos en la ficha de vía y ejemplo del
    // buscador de vías (huella en `MUNICIPIO_TEXTOS_VALIDACION`).
    municipio: Object.freeze({
      resumen: "En {municipio}",
      viaUna: "1 vía pecuaria",
      vias: "{n} vías pecuarias",
      km: "unos {n} km",
      kmMenos: "menos de 1 km",
      relatoUno: "1 relato",
      relatos: "{n} relatos",
      tramoUno: "1 tramo por comprobar",
      tramos: "{n} tramos por comprobar",
      sinVias: "En la cartografía que usamos no figuran vías pecuarias aquí.",
      cargando: "Cargando…",
      error: "No se pudieron cargar todos los datos de {municipio}. Recarga la página para volver a intentarlo.",
      viaTramoUno: "Esta vía tiene 1 tramo por comprobar",
      viaTramos: "Esta vía tiene {n} tramos por comprobar",
      verlos: "Verlos",
      ocultarlos: "Ocultarlos",
      viaLista: "Tramos por comprobar de esta vía",
      viaRevisadoUno: "{municipio} tiene además 1 tramo revisado por una persona, sin vía asignada.",
      viaRevisados: "{municipio} tiene además {n} tramos revisados por una persona, sin vía asignada.",
      verEnCuida: "Ver en Cuida",
      viaError: "No se pudieron cargar los tramos de esta vía.",
      ejemploVia: "Por ejemplo, Galiana",
    }),
    anioNoDeclarado: "año no declarado",
    // Historia #178: rótulos del visor para las imágenes de comparación. Los demás textos
    // (atribución, huecos, omitidas, «no disponible») vienen del fichero publicado.
    tituloComparacion: "Imágenes de comparación",
    mostrarTrazo: "Mostrar el trazo sobre las imágenes",
    imagenNoDisponible: "Imagen no disponible",
    // Historia #457: aviso aprobado por el fundador (INDICIO_IMAGES_WARNING, #456, ADR 0092); el
    // visor solo pinta el bloque de un indicio si el fichero trae exactamente este texto. Texto
    // nuevo desde #880 (ADR 0155 §4), aprobado el 2026-12-21 (comentario de #861).
    avisoImagenesLimitadas:
      "Este tramo no ha sido revisado por una persona. Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no se pueda pasar.",
    fichaNoDisponible: "ficha no disponible",
    // Historia #736 (#515 §7, #735): marcas de revisión y de campo de los indicios. `revisado` y
    // `avisoImagenes` los aprobó el fundador el 2026-12-09 (comentario de #735) y son copia literal de
    // `indicio_public_review_texts.py`; `campo` es la plantilla aprobada de `field_check_texts.py`.
    // Historia #871 (ADR 0153): un tramo rechazado ya no se publica; no hay marca «sin confirmar».
    revisionIndicios: Object.freeze({
      revisado: "Revisado por una persona.",
      // `avisoImagenes`: texto nuevo desde #880 (ADR 0155 §4), aprobado el 2026-12-21.
      avisoImagenes:
        "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no se pueda pasar.",
      campo: Object.freeze({
        plantilla: "Comprobado sobre el terreno, {mes} de {anio}",
        meses: Object.freeze(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]),
      }),
    }),

    // Historia #825 (ADR 0145): textos de ficha de la capa informativa, copia literal de
    // `INFORMATIVE_CARD_TEXTS` (aprobados en #820; huella en `INFORMATIVOS_VALIDACION`), en el orden
    // de `INDICIO_QUALIFIERS`. El visor solo acepta en `informativo.textos` estas copias.
    informativos: Object.freeze({
      desplazado_transitable: "Informativo: trazado desplazado respecto al oficial, transitable.",
      acceso_dificil_sin_ocupacion: "Informativo: acceso difícil por una obra o un desnivel; no se observa ocupación.",
      desdibujado_sin_ocupacion: "Informativo: el camino se ha ido desdibujando con el tiempo; no se observa ocupación.",
    }),

    // Historia #244: marca de revisión de cada tramo (valores cerrados; frases aprobadas por el
    // fundador el 2026-11-29, sin nombres ni fechas). Un test las compara con el dominio.
    marcasRevision: Object.freeze({
      simple: "Revisión simple: aprobado por una persona.",
      doble: "Doble revisión: aprobado por dos personas de forma independiente.",
      desempate: "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
    }),
    // Copia literal del aviso de #16 (ficha pública; también en cada feature y en el sidecar de
    // `datos/discrepancias/`). Un test lo compara con el fichero publicado.
    avisoIndicio:
      "Esto no es un dictamen ni afirma que haya ninguna irregularidad. Es una marca automática, con la confianza indicada, que debe contrastarse con la administración competente.",
    sinTrazados: "sin trazados de esta capa en el municipio",
    errorCapa: "no se pudo cargar",
    // Historia #406: capa global de la que fallan algunos municipios (se muestran los demás).
    errorCapaParcial: "no se pudo cargar en algunos municipios",
    cargando: "cargando…",
    mapaBaseNoDisponible:
      "Mapa base no disponible ahora mismo: las capas se dibujan sobre fondo neutro.",
    // Historia #912: fallo de la capa de la cortina (el fondo sigue sano); tras `HISTORIA_AVISO_VUELO_VALIDACION`.
    vueloNoDisponible:
      "No se ha podido cargar el vuelo de la izquierda ahora mismo. La ortofoto actual sigue a la derecha.",
    errorIndice: "No se pudo cargar la lista de municipios. Prueba a recargar la página.",
    // Historia #185: rediseño (buscador, cobertura, ficha en panel).
    sinMunicipio: "elige un municipio",
    // Historia #878: aviso neutro por capa cuando el zoom deja sin pedir los municipios vecinos.
    // Texto aprobado por el fundador el 2026-12-21 en la PR #890 (sin huella de validación propia).
    zonaLejos: Object.freeze({
      camino_actual: "Acerca el mapa para ver el camino actual de los municipios vecinos",
    }),
    espana: "España",
    // «{n}» es el número de municipios con datos.
    resumenCobertura:
      "{n} municipios con datos; el resto de España, aún sin cobertura. Elige uno en el buscador o en el mapa.",
    etiquetaHito: "Hoy hay datos de {n} municipios",
    sinCoincidencias: "Aún sin cobertura. Hoy hay datos de {n} municipios.",
    tramoNoPublicado: "Ese tramo ya no está publicado en este municipio.",
    enlaceCopiado: "Enlace copiado",
    errorCobertura: "No se pudo cargar el mapa de cobertura.",
    // Historia #223: kit de campo. El aviso lo aprobó el fundador el 2026-11-27 y va literal (no se
    // reescribe ni se acorta): `kitAvisoTitulo` (en negrita) + un espacio + `kitAvisoCuerpo`, con
    // `{municipio}` por el nombre del municipio actual; después va `avisoIndicio`.
    kitTitulo: "Kit de campo",
    kitAvisoTitulo: "Kit de campo de {municipio}.",
    kitAvisoCuerpo:
      "Descarga los tramos publicados para llevarlos al campo. Lo que recojas se queda en tu dispositivo: este kit no envía nada a ningún sitio. Si haces fotos o notas, no fotografíes ni nombres a nadie, y evita matrículas y rostros: pueden identificar a personas. Los tramos están por comprobar: no son un dictamen.",
    kitIncluye: "Incluye",
    kitSinPublicar: "Sin publicar",
    // Rótulos de la ficha.
    fuentes: "Fuentes",
    comoSeCalcula: "Cómo se ha calculado",
    comoSeMide: "Cómo se ha medido",
    abrirConsulta: "Abrir la consulta original",
    acercar: "Acercar",
    copiarEnlace: "Copiar enlace",
    cerrar: "Cerrar la ficha",
    fuente: "Fuente",
    // Historia #226: ficha de un monte de utilidad pública.
    codigoCatalogo: "Número de catálogo",
  }),
});
