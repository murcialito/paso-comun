// Modos del visor (historia #856, ADR 0154). Módulo puro: sin DOM, sin imports y sin globales.
// Lo importa solo app.js, que lo inyecta en el controlador (el controlador no importa nada).
//
// Un modo es una entrada de `MODOS`; la barra de modos se construye solo con lo que hay aquí
// (decisión del fundador, 21-12-2026: sin botones «próximamente»). Un modo nuevo (Historia, Ruta)
// añade su entrada y, si hace falta, su paleta en `PALETAS` de estilos-capas.js. Un campo opcional
// (`confianza` de #866, `cinta` de #865, `cortina` y `apagadas` de #864) lo valida `validarModos` y lo lee la vista o el controlador.

export const MODO_POR_DEFECTO = "caminos";

export const MODOS = Object.freeze([
  Object.freeze({
    id: "caminos", // [a-z]{1,20}; es el valor de `modo=` en el enlace
    nombre: "Caminos",
    // Decisión del fundador (21-12-2026): vías pecuarias, camino actual e indicios.
    capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]),
    ajustes: Object.freeze([
      Object.freeze({
        id: "indicios",
        tipo: "capas",
        texto: "Indicios a verificar",
        capas: Object.freeze(["discrepancias", "candidatos"]),
      }),
      Object.freeze({ id: "camino", tipo: "capas", texto: "Camino actual", capas: Object.freeze(["camino_actual"]) }),
      Object.freeze({ id: "fondo", tipo: "fondo" }), // Mapa / Ortofoto, rótulos de CONFIG.fondos
    ]),
    fondo: "mapa", // en España y en un municipio (enmienda del ADR 0051 §3)
    paleta: "hiloRoto",
    etiquetas: Object.freeze(["discrepancias", "candidatos"]), // rótulo en el mapa = capa.nombre
  }),
  // Historia #866: «¿en qué se apoya esto?». Las mismas capas que Caminos; cada fuente del mapa (vía
  // pecuaria oficial, Camino actual del IGN) es una hebra con color propio y el indicio, lo único
  // ámbar, lleva su confianza en palabras en el rótulo, la leyenda y la tabla de la ficha.
  Object.freeze({
    id: "evidencia",
    nombre: "Evidencia",
    capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]),
    ajustes: Object.freeze([
      Object.freeze({ id: "fuentes", tipo: "capas", texto: "Fuentes del mapa", capas: Object.freeze(["vias_pecuarias", "camino_actual"]) }),
      Object.freeze({
        id: "indicios",
        tipo: "capas",
        texto: "Indicios a verificar",
        capas: Object.freeze(["discrepancias", "candidatos"]),
      }),
      Object.freeze({ id: "fondo", tipo: "fondo" }),
    ]),
    fondo: "mapa",
    paleta: "hebras",
    etiquetas: Object.freeze(["discrepancias", "candidatos"]),
    // Campo de #866: el rótulo lleva «· confianza alta|media|baja» y la leyenda, su bloque de confianza.
    confianza: true,
  }),
  // Historia #865: «¿qué partes de este camino conviene comprobar?». El camino con nombre es la vía
  // pecuaria oficial; la cinta (cinta.js) la pinta de 0 a la longitud de su eje con los indicios en
  // su km. Sin candidatos (no tienen vía ni km): se pueden encender desde «+N».
  Object.freeze({
    id: "ruta",
    nombre: "Ruta",
    capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias"]),
    ajustes: Object.freeze([
      Object.freeze({ id: "indicios", tipo: "capas", texto: "Indicios a verificar", capas: Object.freeze(["discrepancias"]) }),
      Object.freeze({ id: "fondo", tipo: "fondo" }),
    ]),
    fondo: "mapa",
    paleta: "hiloRoto",
    etiquetas: Object.freeze(["discrepancias"]),
    // Campo de #865: la vista muestra la tarjeta del modo con el selector de vía y la cinta.
    cinta: true,
  }),
  // Historia #864 (ADR 0161): «¿cómo era antes?». La base es la ortofoto actual y la cortina deja ver
  // a su izquierda un vuelo antiguo del IGN. Los trazados van en trazo fino (paleta `hiloFino`) para
  // que se lea la imagen; los indicios se ofrecen en un ajuste, apagado al entrar. Sin ajuste de
  // fondo: la base la fija el modo. Solo entra en la barra con sus textos validados (app.js).
  Object.freeze({
    id: "historia",
    nombre: "Historia",
    capas: Object.freeze(["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]),
    ajustes: Object.freeze([
      Object.freeze({ id: "vias", tipo: "capas", texto: "Vías pecuarias", capas: Object.freeze(["vias_pecuarias"]) }),
      Object.freeze({ id: "camino", tipo: "capas", texto: "Camino actual", capas: Object.freeze(["camino_actual"]) }),
      Object.freeze({
        id: "indicios",
        tipo: "capas",
        texto: "Indicios a verificar",
        capas: Object.freeze(["discrepancias", "candidatos"]),
      }),
    ]),
    // Campo de #864: capas del modo que nacen apagadas (se encienden con su ajuste).
    apagadas: Object.freeze(["discrepancias", "candidatos"]),
    fondo: "ortofoto",
    paleta: "hiloFino",
    etiquetas: Object.freeze(["discrepancias", "candidatos"]),
    // Campo de #864: la vista muestra la tarjeta con el selector de vuelo y la cortina.
    cortina: true,
  }),
]);

// Historia #864: fondo que exige un modo con cortina (la derecha de la cortina es la ortofoto actual).
export const FONDO_CORTINA = "ortofoto";

const ID = /^[a-z]{1,20}$/;
const GRUPO_CONTEXTO = "contexto";

// Error con mensaje si la tabla no es coherente con las capas, los fondos y las paletas. La usan
// los tests y app.js al arrancar (solo `console.error`: el visor no se cae por esto).
export function validarModos(modos, capas, fondos, paletas, porDefecto = MODO_POR_DEFECTO) {
  if (!Array.isArray(modos) || modos.length === 0) throw new Error("MODOS está vacía");
  const capaPorId = new Map((capas ?? []).map((c) => [c.id, c]));
  const idsFondo = new Set((fondos ?? []).map((f) => f.id));
  const vistos = new Set();
  const capaDelModo = (modo, id, donde) => {
    const capa = capaPorId.get(id);
    if (capa === undefined) throw new Error(`El modo ${modo.id} nombra en ${donde} una capa que no existe: ${id}`);
    if (capa.grupo === GRUPO_CONTEXTO) {
      throw new Error(`El modo ${modo.id} nombra en ${donde} una capa de contexto: ${id}`);
    }
    return capa;
  };
  for (const modo of modos) {
    if (typeof modo?.id !== "string" || !ID.test(modo.id)) {
      throw new Error(`Modo con id mal formado: ${String(modo?.id)}`);
    }
    if (vistos.has(modo.id)) throw new Error(`Modo repetido: ${modo.id}`);
    vistos.add(modo.id);
    if (typeof modo.nombre !== "string" || modo.nombre.trim() === "") {
      throw new Error(`El modo ${modo.id} no tiene nombre`);
    }
    if (!Array.isArray(modo.capas)) throw new Error(`El modo ${modo.id} no lista sus capas`);
    for (const id of modo.capas) capaDelModo(modo, id, "capas");
    if (!Array.isArray(modo.ajustes) || modo.ajustes.length < 2 || modo.ajustes.length > 3) {
      throw new Error(`El modo ${modo.id} debe declarar dos o tres ajustes`);
    }
    const ajustesVistos = new Set();
    for (const ajuste of modo.ajustes) {
      if (typeof ajuste?.id !== "string" || !ID.test(ajuste.id) || ajustesVistos.has(ajuste.id)) {
        throw new Error(`El modo ${modo.id} tiene un ajuste con id mal formado o repetido`);
      }
      ajustesVistos.add(ajuste.id);
      if (ajuste.tipo === "fondo") continue;
      if (ajuste.tipo !== "capas") throw new Error(`Ajuste de tipo desconocido en ${modo.id}: ${ajuste.tipo}`);
      if (typeof ajuste.texto !== "string" || ajuste.texto.trim() === "") {
        throw new Error(`El ajuste ${ajuste.id} de ${modo.id} no tiene texto`);
      }
      if (!Array.isArray(ajuste.capas) || ajuste.capas.length === 0) {
        throw new Error(`El ajuste ${ajuste.id} de ${modo.id} no lista capas`);
      }
      for (const id of ajuste.capas) {
        capaDelModo(modo, id, `el ajuste ${ajuste.id}`);
        if (!modo.capas.includes(id)) {
          throw new Error(`El ajuste ${ajuste.id} de ${modo.id} nombra una capa que el modo no enciende: ${id}`);
        }
      }
    }
    for (const id of modo.etiquetas ?? []) {
      capaDelModo(modo, id, "etiquetas");
      if (!modo.capas.includes(id)) {
        throw new Error(`El modo ${modo.id} rotula una capa que no enciende: ${id}`);
      }
    }
    if (modo.confianza !== undefined && typeof modo.confianza !== "boolean") {
      throw new Error(`El modo ${modo.id} declara «confianza» sin ser booleano`);
    }
    if (modo.cinta !== undefined && typeof modo.cinta !== "boolean") {
      throw new Error(`El modo ${modo.id} declara «cinta» sin ser booleano`);
    }
    // #865: la cinta coloca indicios sobre vías pecuarias; sin esas dos capas no tiene sentido.
    if (modo.cinta === true && !(modo.capas.includes(CAPA_VIAS) && modo.capas.includes(CAPA_CONFIANZA))) {
      throw new Error(`El modo ${modo.id} tiene cinta sin encender ${CAPA_VIAS} y ${CAPA_CONFIANZA}`);
    }
    // #864: `apagadas` son capas del modo que nacen apagadas; cada una tiene que tener su ajuste.
    if (modo.apagadas !== undefined) {
      if (!Array.isArray(modo.apagadas)) throw new Error(`El modo ${modo.id} declara «apagadas» sin ser lista`);
      const enAjustes = new Set(capasDeAjustes(modo));
      for (const id of modo.apagadas) {
        if (!modo.capas.includes(id)) throw new Error(`El modo ${modo.id} apaga una capa que no enciende: ${id}`);
        if (!enAjustes.has(id)) throw new Error(`El modo ${modo.id} apaga una capa sin ajuste: ${id}`);
      }
    }
    if (modo.cortina !== undefined && typeof modo.cortina !== "boolean") {
      throw new Error(`El modo ${modo.id} declara «cortina» sin ser booleano`);
    }
    // #864: la cortina compara un vuelo con la ortofoto actual: el modo fija ese fondo, no deja
    // cambiarlo desde la fila y dibuja algo encima.
    if (modo.cortina === true) {
      if (modo.capas.length === 0) throw new Error(`El modo ${modo.id} tiene cortina sin capas`);
      if (modo.fondo !== FONDO_CORTINA) throw new Error(`El modo ${modo.id} tiene cortina sin el fondo ${FONDO_CORTINA}`);
      if (modo.ajustes.some((a) => a.tipo === "fondo")) {
        throw new Error(`El modo ${modo.id} tiene cortina y un ajuste de fondo`);
      }
    }
    if (!idsFondo.has(modo.fondo)) throw new Error(`El modo ${modo.id} usa un fondo que no existe: ${modo.fondo}`);
    if (!Object.hasOwn(paletas ?? {}, modo.paleta)) {
      throw new Error(`El modo ${modo.id} usa una paleta que no existe: ${modo.paleta}`);
    }
  }
  if (!vistos.has(porDefecto)) throw new Error(`Falta el modo por defecto: ${porDefecto}`);
  return true;
}

// La entrada del modo `id`, o la del modo por defecto si no existe (enlace con `modo=` desconocido).
export function modoDe(modos, id, porDefecto = MODO_POR_DEFECTO) {
  return modos.find((m) => m.id === id) ?? modos.find((m) => m.id === porDefecto) ?? modos[0];
}

// { id de capa: visible } para todas las capas: solo las del modo encendidas (#864: menos las que el
// modo declara `apagadas`, que se encienden con su ajuste).
export function visiblesDelModo(modo, capas) {
  const apagadas = modo.apagadas ?? [];
  return Object.fromEntries(capas.map((c) => [c.id, modo.capas.includes(c.id) && !apagadas.includes(c.id)]));
}

// Ids de las capas que cubren los ajustes de la fila (sin repetir, en orden de aparición).
export function capasDeAjustes(modo) {
  const ids = [];
  for (const ajuste of modo.ajustes) {
    if (ajuste.tipo !== "capas") continue;
    for (const id of ajuste.capas) if (!ids.includes(id)) ids.push(id);
  }
  return ids;
}

// N del «+N»: capas ofrecidas (las de `ocultarSiAusente` sin datos ya no están en `disponibles`)
// que no tienen ajuste en la fila. No cambia al encender o apagar capas.
export function contarMas(modo, disponibles) {
  const enFila = new Set(capasDeAjustes(modo));
  return [...disponibles].filter((id) => !enFila.has(id)).length;
}

// Estado de cada ajuste de la fila, en su orden. Uno de capas está activo si TODAS sus capas están
// visibles; el de fondo lleva sus opciones con la activa marcada. `muestra`: la de su primera capa.
export function estadoAjustes(modo, visibles, fondo, fondos = [], capas = []) {
  return modo.ajustes.map((ajuste) => {
    if (ajuste.tipo === "fondo") {
      return {
        id: ajuste.id,
        tipo: "fondo",
        opciones: fondos.map((f) => ({ id: f.id, texto: f.titulo, activo: f.id === fondo })),
      };
    }
    const primera = capas.find((c) => c.id === ajuste.capas[0]);
    return {
      id: ajuste.id,
      tipo: "capas",
      texto: ajuste.texto,
      activo: ajuste.capas.every((id) => visibles[id] === true),
      muestra: primera?.muestra ?? null,
    };
  });
}

// Entradas de la leyenda: solo las capas visibles y cargadas (`estados[id] = {visible, cargada}`),
// por `orden` de mayor a menor (lo que se dibuja encima va primero). Texto: `nombre` o `titulo`;
// muestra: las mismas clases `pc-muestra--*` de su fila en la hoja.
export function leyendaDe(capas, estados) {
  return capas
    .filter((c) => estados[c.id]?.visible === true && estados[c.id]?.cargada === true)
    .sort((a, b) => (b.orden ?? 0) - (a.orden ?? 0))
    .map((c) => ({ id: c.id, texto: c.nombre ?? c.titulo, muestra: c.muestra ?? null }));
}

// Historia #866: el bloque «Confianza del indicio» de la leyenda solo va en un modo con
// `confianza: true` y con la capa de indicios (`discrepancias`, la que varía el punteado con la
// confianza) encendida y cargada.
export const CAPA_CONFIANZA = "discrepancias";
// Historia #865: capa de las vías pecuarias (pulsar una en el modo Ruta la elige).
export const CAPA_VIAS = "vias_pecuarias";
export function confianzaEnLeyenda(modo, estados) {
  return modo?.confianza === true && estados[CAPA_CONFIANZA]?.visible === true && estados[CAPA_CONFIANZA]?.cargada === true;
}
