// Estado del visor en el enlace (historia #185): `?municipio=<ine>&tramo=<id>`; desde #856,
// también `modo=<id>` si no es el de por defecto; desde #862, `historia=1` con un tramo (el
// reproductor del recorrido abierto); desde #864, `vuelo=<periodo>` (desde #1126, con un tramo y su
// comparación abierta; `normalizarEnlace` traduce los enlaces de antes a la forma nueva). Puro:
// sin DOM ni `location`; app.js le pasa la cadena de búsqueda y escribe el resultado en el historial.
// Lo que no tiene la forma esperada se ignora, nunca llega al controlador.

const INE = /^\d{5}$/;
// Id de un indicio o tramo (16 hexadecimales) o de un trozo de vía pecuaria (CD_VP de 7 caracteres,
// con «,n» si la vía se parte; historia #405). Un id de indicio puede llevar el sufijo de colisión
// «-N» (ADR 0044; historia #459). Los enlaces antiguos siguen valiendo.
const TRAMO = /^(?:[0-9a-f]{16}(?:-[1-9]\d*)?|[0-9A-Z]{7}(?:,\d{1,2})?)$/;
// Historia #856: id de un modo. Este módulo no conoce `MODOS`: el controlador resuelve un id
// desconocido al modo por defecto y el enlace se reescribe sin `modo`.
const MODO = /^[a-z]{1,20}$/;
// Historia #865: id de una vía pecuaria (`vp-` + CD_VP de 7 caracteres, con «-n» si la vía se parte,
// como en `vias.json`). Desde #1126 se lee siempre (los enlaces `modo=ruta` la traen) y solo se
// escribe con `modo=recorre`.
const VIA = /^vp-[0-9A-Z]{7}(?:-\d{1,2})?$/;
// Historia #864: periodo del vuelo de la izquierda de la cortina («1956-1957», «2009»). Desde #1126
// se lee solo con un tramo válido y se escribe solo con un tramo (el controlador lo pasa solo con la
// comparación abierta); si no está en la tabla del municipio, el controlador lo ignora y el enlace se
// reescribe sin él. La posición de la cortina no va al enlace.
const VUELO = /^\d{4}(?:-\d{4})?$/;
// Historia #1126 (ADR 0181): pestañas y modos de antes.
export const MODO_CONOCE = "conoce";
export const MODO_RECORRE = "recorre";
export const MODO_CUIDA = "cuida";
const MODO_RUTA = "ruta";
const MODO_HISTORIA = "historia";
// Id de un indicio o tramo (no de un trozo de vía pecuaria, que tiene 7 caracteres).
const TRAMO_INDICIO = /^[0-9a-f]{16}(?:-[1-9]\d*)?$/;
// Historia #1112: `relato=red` abre «La historia de la red»; cualquier otro valor se ignora.
const RELATO = /^red$/;

export function leerEnlace(busqueda) {
  const parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  const municipio = parametros.get("municipio");
  const tramo = parametros.get("tramo");
  const modo = parametros.get("modo");
  const municipioValido = municipio !== null && INE.test(municipio) ? municipio : null;
  const tramoValido = municipioValido !== null && tramo !== null && TRAMO.test(tramo) ? tramo : null;
  // Historia #862: `historia=1` solo vale con un tramo; sin él, la clave ni aparece (los enlaces
  // de antes se leen igual, también con `deepEqual`).
  const historia = tramoValido !== null && parametros.get("historia") === "1";
  const modoValido = modo !== null && MODO.test(modo) ? modo : null;
  const via = parametros.get("via");
  // Historia #865: sin `via` válida la clave ni aparece: los enlaces de antes se leen igual.
  const viaValida = via !== null && VIA.test(via) ? via : null;
  const vuelo = parametros.get("vuelo");
  // Historia #1126 (CA13): un `vuelo=` sin tramo se ignora.
  const vueloValido = tramoValido !== null && vuelo !== null && VUELO.test(vuelo) ? vuelo : null;
  const relato = parametros.get("relato");
  return {
    municipio: municipioValido,
    tramo: tramoValido,
    modo: modoValido,
    ...(historia ? { historia: true } : {}),
    ...(viaValida !== null ? { via: viaValida } : {}),
    ...(vueloValido !== null ? { vuelo: vueloValido } : {}),
    ...(relato !== null && RELATO.test(relato) ? { relato } : {}),
  };
}

// Cadena de búsqueda («?…» o «» para la vista de España). Orden: municipio, tramo, modo, vuelo,
// historia, via, relato; sin `modo`, `vuelo`, `historia`, `via` ni `relato` la salida es byte a byte la de antes de #856.
export function escribirEnlace({ municipio = null, tramo = null, modo = null, historia = false, via = null, vuelo = null, relato = null } = {}) {
  const parametros = new URLSearchParams();
  let conTramo = false;
  if (municipio !== null && INE.test(municipio)) {
    parametros.set("municipio", municipio);
    if (tramo !== null && TRAMO.test(tramo)) {
      parametros.set("tramo", tramo);
      conTramo = true;
    }
  }
  if (modo !== null && MODO.test(modo)) parametros.set("modo", modo);
  if (conTramo && vuelo !== null && VUELO.test(vuelo)) parametros.set("vuelo", vuelo); // #864, #1126
  if (historia === true && conTramo) parametros.set("historia", "1");
  if (modo === MODO_RECORRE && via !== null && VIA.test(via)) parametros.set("via", via); // #865, #1126
  if (relato !== null && RELATO.test(relato)) parametros.set("relato", relato); // #1112, el último
  const texto = parametros.toString();
  return texto === "" ? "" : `?${texto}`;
}

// Historia #1126 (ADR 0181): traduce lo que da `leerEnlace` a la forma nueva de las pestañas. Pura.
// - sin `modo`, `caminos`, `evidencia`, `conoce` o desconocido: Conoce (`modo: null`), salvo con un
//   `tramo=` de indicio o tramo, que abre Cuida; un `tramo=` de vía pecuaria se queda en Conoce;
// - `ruta` o `recorre`: Recorre, con su `via`;
// - `historia` con tramo: Cuida con la comparación abierta (`comparar`) en su `vuelo`; sin tramo, Conoce;
// - `cuida` con tramo y `vuelo` (forma nueva): la comparación abierta en ese vuelo.
// `via` solo se conserva en Recorre y `vuelo` solo con la comparación. `comparar` no va al enlace.
export function normalizarEnlace(leido = {}) {
  const { municipio = null, tramo = null, modo = null, historia, via, vuelo, relato } = leido ?? {};
  let nuevo = null;
  let comparar = false;
  if (modo === MODO_RUTA || modo === MODO_RECORRE) nuevo = MODO_RECORRE;
  else if (modo === MODO_HISTORIA) {
    if (tramo !== null) {
      nuevo = MODO_CUIDA;
      comparar = true;
    }
  } else if (modo === MODO_CUIDA) nuevo = MODO_CUIDA;
  else if (tramo !== null && TRAMO_INDICIO.test(tramo)) nuevo = MODO_CUIDA;
  if (nuevo === MODO_CUIDA && tramo !== null && typeof vuelo === "string") comparar = true;
  return {
    municipio,
    tramo,
    modo: nuevo,
    ...(historia === true ? { historia: true } : {}),
    ...(nuevo === MODO_RECORRE && typeof via === "string" ? { via } : {}),
    ...(comparar && typeof vuelo === "string" ? { vuelo } : {}),
    ...(comparar ? { comparar: true } : {}),
    ...(typeof relato === "string" ? { relato } : {}),
  };
}
