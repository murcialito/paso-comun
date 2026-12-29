// Estado del visor en el enlace (historia #185): `?municipio=<ine>&tramo=<id>`; desde #856,
// también `modo=<id>` si no es el de por defecto; desde #862, `historia=1` con un tramo (el
// reproductor del recorrido abierto); desde #864, `vuelo=<periodo>` con `modo=historia`. Puro:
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
// como en `vias.json`). Solo con `modo=ruta`: en otro modo no significa nada y no se lee ni se escribe.
const VIA = /^vp-[0-9A-Z]{7}(?:-\d{1,2})?$/;
const MODO_RUTA = "ruta";
// Historia #864: periodo del vuelo de la izquierda de la cortina («1956-1957», «2009»). Solo con
// `modo=historia`; si no está en la tabla del municipio, el controlador lo ignora y el enlace se
// reescribe sin él. La posición de la cortina no va al enlace.
const VUELO = /^\d{4}(?:-\d{4})?$/;
const MODO_HISTORIA = "historia";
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
  // Historia #865: sin `via` válida (o fuera de Ruta) la clave ni aparece: los enlaces de antes se
  // leen igual.
  const viaValida = modoValido === MODO_RUTA && via !== null && VIA.test(via) ? via : null;
  const vuelo = parametros.get("vuelo");
  const vueloValido = modoValido === MODO_HISTORIA && vuelo !== null && VUELO.test(vuelo) ? vuelo : null;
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
  if (modo === MODO_HISTORIA && vuelo !== null && VUELO.test(vuelo)) parametros.set("vuelo", vuelo); // #864
  if (historia === true && conTramo) parametros.set("historia", "1");
  if (modo === MODO_RUTA && via !== null && VIA.test(via)) parametros.set("via", via); // #865
  if (relato !== null && RELATO.test(relato)) parametros.set("relato", relato); // #1112, el último
  const texto = parametros.toString();
  return texto === "" ? "" : `?${texto}`;
}
