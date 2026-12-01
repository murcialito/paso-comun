// Ayudantes de los tests de la ficha (historia #394): fixtures producidas por el código real de
// `paquete-evidencia` (tests/fixtures/backoffice_ficha/, CA14), un `pedir` falso que las sirve
// como el despliegue y la ficha pintada con el documento y el Leaflet falsos. Sin red.

import { readFileSync, readdirSync } from "node:fs";

import { arrancarFicha } from "../public/js/pagina-ficha.js";
import { documentoFalso } from "./dom-falso.mjs";
import { crearLFalso } from "./leaflet-falso.mjs";

export const FIXTURES = new URL("../../../tests/fixtures/backoffice_ficha/", import.meta.url);
export const INE = "28043";
// Papeles de la fixture sintética de #393 (tests/fixtures/backoffice/generar.py).
export const DOS_PARTES = "86222d6687cc556a";
export const CATASTRO = "d4130b427bc790b8";
export const SIN_PRIORIDAD = "e0371ba6ffb5f340";
export const SIMPLE = "9c56850443fa6b27";

export const directorio = (conjunto) => new URL(`${conjunto}/`, FIXTURES);

export function leerJson(conjunto, fichero) {
  return JSON.parse(readFileSync(new URL(`${conjunto}/${INE}/${fichero}`, FIXTURES), "utf-8"));
}

export const paqueteDe = (conjunto, id) => leerJson(conjunto, `${id}.json`);
export const indiceDe = (conjunto) => leerJson(conjunto, "indice.json");

export function candidatosDe(conjunto) {
  return readdirSync(new URL(`${conjunto}/${INE}/`, FIXTURES))
    .filter((f) => f.endsWith(".json") && f !== "indice.json")
    .map((f) => f.slice(0, -5))
    .sort();
}

export const copia = (x) => JSON.parse(JSON.stringify(x));

// `pedir` falso: `/paquetes/<ine>/<f>` → la fixture del conjunto, o lo que diga `respuestas`
// (ruta → objeto JSON, texto crudo, número de estado o función que lanza). Registra las rutas.
export function pedirFalso(conjunto = "completa", respuestas = {}) {
  const llamadas = [];
  const pedir = async (ruta, init) => {
    llamadas.push(ruta);
    if (Object.hasOwn(respuestas, ruta)) {
      const r = respuestas[ruta];
      if (typeof r === "function") return r(init);
      if (typeof r === "number") return new Response("", { status: r });
      if (typeof r === "string") return new Response(r, { status: 200 });
      return new Response(JSON.stringify(r), { status: 200 });
    }
    const m = /^\/paquetes\/([0-9]{5})\/([^/]+\.json)$/.exec(ruta);
    if (!m) return new Response("", { status: 404 });
    try {
      return new Response(readFileSync(new URL(`${conjunto}/${m[1]}/${m[2]}`, FIXTURES)), { status: 200 });
    } catch {
      return new Response("", { status: 404 });
    }
  };
  pedir.llamadas = llamadas;
  return pedir;
}

export const busquedaDe = (id, municipio = INE) => `?municipio=${municipio}&candidato=${id}`;

// Ficha pintada con el documento y el Leaflet falsos.
export async function pintar({ conjunto = "completa", id = DOS_PARTES, respuestas = {}, busqueda, abiertas = true, conMapa = true } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso(conjunto, respuestas);
  const { L, reg } = crearLFalso();
  const resultado = await arrancarFicha({
    documento,
    pedir,
    busqueda: busqueda ?? busquedaDe(id),
    L: conMapa ? L : null,
    abiertas,
  });
  return { documento, raiz: documento.elementos.ficha, pedir, reg, resultado };
}
