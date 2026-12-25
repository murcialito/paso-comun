// Ayudantes de los tests de la cola y la ficha de los indicios de franja (historia #774):
// fixtures producidas por el código real de `paquete-franjas` (#771;
// tests/fixtures/backoffice_franjas/, se regeneran con `generar.py`), un `pedir` falso que las sirve
// como el despliegue (con las rutas codificadas) y las páginas pintadas con el documento y el
// Leaflet falsos. Sin red.

import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import { readFileSync } from "node:fs";

import { arrancarColaFranjas } from "../public/js/pagina-cola-franjas.js";
import { arrancarFichaFranja } from "../public/js/pagina-ficha-franja.js";
import { documentoFalso } from "./dom-falso.mjs";
import { crearLFalso } from "./leaflet-falso.mjs";

export const FIXTURES = new URL("../../../tests/fixtures/backoffice_franjas/paquetes/", import.meta.url);
// Historia #784: la misma fixture con dos trozos retirados por #416 (`generar_con_retirados`).
export const FIXTURES_RETIRADOS = new URL("../../../tests/fixtures/backoffice_franjas/paquetes_retirados/", import.meta.url);
export const INE = "28043";
export const ID_A = "estrechamiento_via_pecuaria/2804301";
export const ID_B = "parcela_en_franja/2804301";
export const ID_C = "estrechamiento_via_pecuaria/2804302-1";
export const ID_D = "parcela_en_franja/2804302-2";
// Un id con «,» (la pieza `2804301,1`) derivado del paquete A: la fixture del pipeline no la genera.
export const ID_COMA = "estrechamiento_via_pecuaria/2804301,1";

export const RUTA_INDICE = `/paquetes-franjas/${INE}/indice.json`;
export const RUTA_MIS = `/api/franjas/mis-decisiones?municipio=${INE}`;
export const RUTA_DECISIONES = "/api/franjas/decisiones";
// Ruta del paquete como la pide la página: la barra entre señal y pieza, la pieza codificada.
export const rutaPaquete = (id) => {
  const [senal, pieza, trozo] = id.split("/");
  return `/paquetes-franjas/${INE}/${senal}/${encodeURIComponent(pieza)}${trozo === undefined ? "" : `/${trozo}`}.json`;
};

export const copia = (x) => JSON.parse(JSON.stringify(x));
export const leerJson = (fichero, fixtures = FIXTURES) => JSON.parse(readFileSync(new URL(`${INE}/${fichero}`, fixtures), "utf-8"));
export const indiceReal = () => leerJson("indice.json");
export const paqueteReal = (id) => leerJson(`${id}.json`);
export const indiceRetirados = () => leerJson("indice.json", FIXTURES_RETIRADOS);
export const paqueteRetirado = (id) => leerJson(`${id}.json`, FIXTURES_RETIRADOS);

// El paquete de A con la pieza `2804301,1`, y el índice con la entrada correspondiente.
export function paqueteComa() {
  const p = paqueteReal(ID_A);
  p.franja_id = ID_COMA;
  p.pieza = "2804301,1";
  return p;
}
export function indiceDe({ conComa = false } = {}) {
  const indice = indiceReal();
  if (!conComa) return indice;
  const entrada = { ...indice.franjas[0], franja_id: ID_COMA, pieza: "2804301,1", fichero: `${ID_COMA}.json` };
  return { ...indice, franjas: [entrada, ...indice.franjas.slice(1)] };
}
export const huellaDe = (id) => indiceReal().franjas.find((c) => c.franja_id === id).franja_sha256;

export function mis({ decisiones = [], cerrados = [], disputas, municipio = INE } = {}) {
  const cuerpo = { esquema: "mis_decisiones_franjas@1", municipio, decisiones, cerrados };
  if (disputas !== undefined) cuerpo.disputas = disputas;
  return cuerpo;
}

export const propia = (id, decision, vigente = true) => ({
  franja_id: id,
  franja_sha256: huellaDe(id),
  decision,
  decidido_en: "2026-12-01T10:05:30Z",
  vigente,
});

// `pedir` falso: `/paquetes-franjas/<ine>/<señal>/<pieza>.json` → la fixture (la pieza se
// descodifica para leer el fichero); `respuestas` (ruta → objeto JSON, texto crudo, número de
// estado o función) manda sobre ella. Registra las rutas pedidas.
export const pedirFalso = (respuestas = {}) => pedirFalsoEn(FIXTURES, respuestas);

export function pedirFalsoEn(fixtures, respuestas = {}) {
  const llamadas = [];
  const pedir = async (ruta, init) => {
    llamadas.push({ ruta, metodo: init?.method ?? "GET", cuerpo: init?.body ?? null });
    if (Object.hasOwn(respuestas, ruta)) {
      const r = respuestas[ruta];
      if (typeof r === "function") return r(init);
      if (typeof r === "number") return new Response("", { status: r });
      if (typeof r === "string") return new Response(r, { status: 200 });
      return new Response(JSON.stringify(r), { status: 200 });
    }
    const m = /^\/paquetes-franjas\/([0-9]{5})\/(.+\.json)$/.exec(ruta);
    if (!m || m[1] !== INE) return new Response("", { status: 404 });
    try {
      return new Response(readFileSync(new URL(`${m[1]}/${decodeURIComponent(m[2])}`, fixtures)), { status: 200 });
    } catch {
      return new Response("", { status: 404 });
    }
  };
  pedir.llamadas = llamadas;
  pedir.rutas = () => llamadas.map((l) => l.ruta);
  return pedir;
}

export const busquedaDe = (id, municipio = INE) => `?${new URLSearchParams({ municipio, id })}`;

export async function pintarFichaFranja({ id = ID_A, respuestas = {}, busqueda, abiertas = true, conMapa = true, fixtures = FIXTURES } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalsoEn(fixtures, { [RUTA_MIS]: mis(), ...respuestas });
  const { L, reg } = crearLFalso();
  const resultado = await arrancarFichaFranja({ documento, pedir, busqueda: busqueda ?? busquedaDe(id), L: conMapa ? L : null, abiertas });
  return { documento, raiz: documento.elementos.ficha, pedir, reg, resultado };
}

export async function pintarColaFranjas({ respuestas = {}, busqueda = `?municipio=${INE}`, fixtures = FIXTURES } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalsoEn(fixtures, { [RUTA_MIS]: mis(), ...respuestas });
  const resultado = await arrancarColaFranjas({ documento, pedir, busqueda, municipios: MUNICIPIOS_AMBITO });
  return { documento, raiz: documento.elementos.lista, pedir, resultado };
}
