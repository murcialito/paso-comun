// El ámbito del despliegue como dato (historia #987, ADR 0168): `/ambito.json` (`ambito@1`), que
// escribe el armado a partir de `domain/scope.py`. Módulo puro (sin DOM): valida el documento con
// las mismas reglas y los mismos motivos que `backoffice_scope_problems` de
// `domain/backoffice_scope.py` (un fichero de formas rotas compartido los compara), deriva las
// listas que usan las páginas y carga el fichero una vez. Nunca lleva datos de personas, referencias ni
// códigos de Catastro: solo lo que el Worker muestra.

import { AMBITO_ESQUEMA, AMBITO_MAX_BYTES, RUTA_AMBITO, TEXTOS } from "./config.js";

const COLECCIONES = Object.freeze(["candidatos", "indicios", "franjas"]);
const ESTADOS = Object.freeze(["publicada", "revision"]);
const NOMBRE_MAX = 80;
const CLAVES_DOCUMENTO = Object.freeze(["esquema", "tandas"]);
const CLAVES_TANDA = Object.freeze(["tanda", "estado", "municipios"]);
const CLAVES_MUNICIPIO = Object.freeze(["ine", "nombre", "provincia", "comunidad", "colecciones"]);
const ID_TANDA = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const INE = /^[0-9]{5}$/;

const esObjeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

// Texto de 1 a 80 caracteres, sin control y con algo más que espacios.
function esTexto(v) {
  if (typeof v !== "string") return false;
  const caracteres = [...v];
  if (caracteres.length === 0 || caracteres.length > NOMBRE_MAX) return false;
  if (v.replaceAll(" ", "") === "") return false;
  return !caracteres.some((c) => {
    const n = c.codePointAt(0);
    return n < 0x20 || (n >= 0x7f && n <= 0x9f);
  });
}

function comprobarClaves(objeto, permitidas, nivel, anadir) {
  const claves = Object.keys(objeto);
  if (claves.some((k) => !permitidas.includes(k))) anadir(`${nivel}: clave no permitida`);
  if (permitidas.some((k) => !claves.includes(k))) anadir(`${nivel}: falta una clave`);
}

function comprobarMunicipio(m, vistos, anadir) {
  if (!esObjeto(m)) {
    anadir("municipio: no es un objeto");
    return;
  }
  comprobarClaves(m, CLAVES_MUNICIPIO, "municipio", anadir);
  if (typeof m.ine !== "string" || !INE.test(m.ine)) anadir("municipio: ine no son cinco dígitos");
  else if (vistos.has(m.ine)) anadir("municipio: ine repetido");
  else vistos.add(m.ine);
  for (const clave of ["nombre", "provincia", "comunidad"]) {
    if (!esTexto(m[clave])) anadir(`municipio: ${clave} no válido`);
  }
  if (!Array.isArray(m.colecciones)) {
    anadir("municipio: colecciones no es una lista");
    return;
  }
  const nombres = new Set();
  for (const nombre of m.colecciones) {
    if (typeof nombre !== "string" || !COLECCIONES.includes(nombre)) anadir("municipio: colección desconocida");
    else if (nombres.has(nombre)) anadir("municipio: colección repetida");
    else nombres.add(nombre);
  }
}

// Motivos fijos (sin valores y sin repetir, en orden de aparición) de un documento que no vale.
export function motivosAmbito(documento, bytes) {
  const motivos = [];
  const anadir = (m) => {
    if (!motivos.includes(m)) motivos.push(m);
  };
  if (!(bytes <= AMBITO_MAX_BYTES)) anadir("documento: supera el tope de 64 KiB");
  if (!esObjeto(documento)) {
    anadir("documento: no es un objeto");
    return motivos;
  }
  comprobarClaves(documento, CLAVES_DOCUMENTO, "documento", anadir);
  if (documento.esquema !== AMBITO_ESQUEMA) anadir("documento: esquema distinto de ambito@1");
  if (!Array.isArray(documento.tandas)) {
    anadir("documento: tandas no es una lista");
    return motivos;
  }
  const tandas = new Set();
  const codigos = new Set();
  for (const t of documento.tandas) {
    if (!esObjeto(t)) {
      anadir("tanda: no es un objeto");
      continue;
    }
    comprobarClaves(t, CLAVES_TANDA, "tanda", anadir);
    if (typeof t.tanda !== "string" || !ID_TANDA.test(t.tanda)) anadir("tanda: id no válido");
    else if (tandas.has(t.tanda)) anadir("tanda: id repetido");
    else tandas.add(t.tanda);
    if (!ESTADOS.includes(t.estado)) anadir("tanda: estado fuera de publicada/revision");
    if (!Array.isArray(t.municipios)) {
      anadir("tanda: municipios no es una lista");
      continue;
    }
    for (const m of t.municipios) comprobarMunicipio(m, codigos, anadir);
  }
  return motivos;
}

// `{ ok: true, ambito }` o `{ ok: false, motivos }`.
export function validarAmbito(documento, bytes) {
  const motivos = motivosAmbito(documento, bytes);
  return motivos.length === 0 ? { ok: true, ambito: documento } : { ok: false, motivos };
}

// Las tandas con la forma que lee la cola única de indicios: [{ tanda, estado, municipios: [{ ine, nombre }] }].
export function tandasDe(ambito) {
  return ambito.tandas.map((t) => ({
    tanda: t.tanda,
    estado: t.estado,
    municipios: t.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre })),
  }));
}

// Los municipios de todas las tandas, en el orden de la tabla: [{ ine, nombre, provincia, comunidad }].
export function municipiosDe(ambito) {
  return ambito.tandas.flatMap((t) =>
    t.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre, provincia: m.provincia, comunidad: m.comunidad })),
  );
}

// Los INE de los municipios con paquetes de una colección (`candidatos`, `indicios` o `franjas`).
export function municipiosCon(ambito, coleccion) {
  return ambito.tandas.flatMap((t) => t.municipios.filter((m) => m.colecciones.includes(coleccion)).map((m) => m.ine));
}

// Pide `/ambito.json` una vez. Un fallo de red, un estado distinto de 200, un JSON roto o un
// documento que no vale dan `{ ok: false, motivos }`; el arranque no pide nada más.
export async function cargarAmbito(pedir) {
  let texto;
  try {
    const respuesta = await pedir(RUTA_AMBITO);
    if (!respuesta || !respuesta.ok) return { ok: false, motivos: ["ámbito: no se pudo leer"] };
    texto = await respuesta.text();
  } catch {
    return { ok: false, motivos: ["ámbito: no se pudo leer"] };
  }
  let documento;
  try {
    documento = JSON.parse(texto);
  } catch {
    return { ok: false, motivos: ["ámbito: no es un JSON legible"] };
  }
  return validarAmbito(documento, new TextEncoder().encode(texto).length);
}

// Carga el ámbito y arranca la página con él. Si no vale, escribe el texto fijo de error en `idRaiz`
// y no hace nada más (ninguna petición de paquetes).
export async function arrancarConAmbito({ documento, pedir, idRaiz, arrancar }) {
  const cargado = await cargarAmbito(pedir);
  if (!cargado.ok) {
    const raiz = documento.getElementById(idRaiz);
    if (raiz) raiz.textContent = TEXTOS.ambito_ilegible;
    return { estado: "ambito_ilegible" };
  }
  return arrancar(cargado.ambito);
}
