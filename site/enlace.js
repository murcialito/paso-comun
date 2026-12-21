// Estado del visor en el enlace (historia #185): `?municipio=<ine>&tramo=<id>`; desde #856,
// también `modo=<id>` si no es el de por defecto. Puro: sin DOM ni `location`; app.js le pasa la
// cadena de búsqueda y escribe el resultado en el historial.
// Lo que no tiene la forma esperada se ignora, nunca llega al controlador.

const INE = /^\d{5}$/;
// Id de un indicio o tramo (16 hexadecimales) o de un trozo de vía pecuaria (CD_VP de 7 caracteres,
// con «,n» si la vía se parte; historia #405). Un id de indicio puede llevar el sufijo de colisión
// «-N» (ADR 0044; historia #459). Los enlaces antiguos siguen valiendo.
const TRAMO = /^(?:[0-9a-f]{16}(?:-[1-9]\d*)?|[0-9A-Z]{7}(?:,\d{1,2})?)$/;
// Historia #856: id de un modo. Este módulo no conoce `MODOS`: el controlador resuelve un id
// desconocido al modo por defecto y el enlace se reescribe sin `modo`.
const MODO = /^[a-z]{1,20}$/;

export function leerEnlace(busqueda) {
  const parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  const municipio = parametros.get("municipio");
  const tramo = parametros.get("tramo");
  const modo = parametros.get("modo");
  const municipioValido = municipio !== null && INE.test(municipio) ? municipio : null;
  return {
    municipio: municipioValido,
    tramo: municipioValido !== null && tramo !== null && TRAMO.test(tramo) ? tramo : null,
    modo: modo !== null && MODO.test(modo) ? modo : null,
  };
}

// Cadena de búsqueda («?…» o «» para la vista de España). Orden: municipio, tramo, modo; sin
// `modo` la salida es byte a byte la de antes de #856.
export function escribirEnlace({ municipio = null, tramo = null, modo = null } = {}) {
  const parametros = new URLSearchParams();
  if (municipio !== null && INE.test(municipio)) {
    parametros.set("municipio", municipio);
    if (tramo !== null && TRAMO.test(tramo)) parametros.set("tramo", tramo);
  }
  if (modo !== null && MODO.test(modo)) parametros.set("modo", modo);
  const texto = parametros.toString();
  return texto === "" ? "" : `?${texto}`;
}
