// Ayudantes de los tests de la cola y la ficha de los indicios (historia #567): fixtures producidas
// por el código real de `paquete-indicios` (#563; tests/fixtures/backoffice_indicios/paquetes/),
// un `pedir` falso que las sirve como el despliegue y la ficha pintada con el documento y el
// Leaflet falsos. Sin red.

import { readFileSync } from "node:fs";

import { pedirJson } from "../public/js/pagina-ficha.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { documentoFalso } from "./dom-falso.mjs";
import { crearLFalso } from "./leaflet-falso.mjs";

export { pedirJson };

export const FIXTURES = new URL("../../../tests/fixtures/backoffice_indicios/paquetes/", import.meta.url);
export const INE = "28043";
// Ids de la fixture sintética de #563 (tests/fixtures/backoffice_indicios/generar.py).
export const TRAMO_A = "a1b2c3d4e5f60718"; // con eje, con estado jurídico
export const TRAMO_B = "b2c3d4e5f6071829"; // con eje, muy corto
export const TRAMO_C = "c3d4e5f607182930-2"; // sin eje, id con sufijo
export const TRAMO_D = "d4e5f60718293041"; // con eje, de otro indicio

export const RUTA_INDICE = `/paquetes-indicios/${INE}/indice.json`;
export const RUTA_MIS = `/api/indicios/mis-decisiones?municipio=${INE}`;
export const RUTA_DECISIONES = "/api/indicios/decisiones";
export const rutaPaquete = (id) => `/paquetes-indicios/${INE}/${id}.json`;

export const copia = (x) => JSON.parse(JSON.stringify(x));
export const leerJson = (fichero) => JSON.parse(readFileSync(new URL(`${INE}/${fichero}`, FIXTURES), "utf-8"));
export const paqueteDe = (id) => leerJson(`${id}.json`);
export const indiceDe = () => leerJson("indice.json");
export const huellaDe = (id) => indiceDe().indicios.find((c) => c.tramo_id === id).tramo_sha256;

export function mis({ decisiones = [], cerrados = [], disputas, municipio = INE } = {}) {
  const cuerpo = { esquema: "mis_decisiones_indicios@1", municipio, decisiones, cerrados };
  if (disputas !== undefined) cuerpo.disputas = disputas;
  return cuerpo;
}

export const propia = (id, decision, vigente = true) => ({
  tramo_id: id,
  tramo_sha256: huellaDe(id),
  decision,
  decidido_en: "2026-12-01T10:05:30Z",
  decision_id: "0123456789abcdef",
  vigente,
});

// `pedir` falso: `/paquetes-indicios/<ine>/<f>` → la fixture; `respuestas` (ruta → objeto JSON,
// texto crudo, número de estado o función) manda sobre ella. Registra las rutas pedidas.
export function pedirFalso(respuestas = {}) {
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
    const m = /^\/paquetes-indicios\/([0-9]{5})\/([^/]+\.json)$/.exec(ruta);
    if (!m || m[1] !== INE) return new Response("", { status: 404 });
    try {
      return new Response(readFileSync(new URL(`${m[1]}/${m[2]}`, FIXTURES)), { status: 200 });
    } catch {
      return new Response("", { status: 404 });
    }
  };
  pedir.llamadas = llamadas;
  pedir.rutas = () => llamadas.map((l) => l.ruta);
  return pedir;
}

export const busquedaDe = (id, municipio = INE) => `?municipio=${municipio}&tramo=${id}`;

export async function pintarFichaIndicio({ id = TRAMO_A, respuestas = {}, busqueda, abiertas = true, conMapa = true, motivoRechazoActivo = false } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), ...respuestas });
  const { L, reg } = crearLFalso();
  const resultado = await arrancarFichaIndicio({
    documento,
    pedir,
    busqueda: busqueda ?? busquedaDe(id),
    L: conMapa ? L : null,
    abiertas,
    // #1047: estos casos no eligen motivo; la ficha con el motivo se prueba en motivo-rechazo.test.mjs.
    motivoRechazoActivo,
  });
  return { documento, raiz: documento.elementos.ficha, pedir, reg, resultado };
}

export async function pintarColaIndicios({ respuestas = {}, municipios = [INE] } = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), ...respuestas });
  const resultados = await arrancarInicioIndicios({ documento, pedir, municipios });
  return { documento, raiz: documento.elementos.lista, pedir, resultados };
}
