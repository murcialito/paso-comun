// Dobles de prueba del backoffice (historia #417): claves RSA y JWT sintéticos generados aquí,
// un ASSETS falso que registra sus llamadas y una petición de claves falsa. Sin red.

import { webcrypto } from "node:crypto";
import { readFileSync, statSync } from "node:fs";
import { extname } from "node:path";

import { urlCerts } from "../src/claves.js";
import { crearManejador } from "../src/worker.js";

export const subtle = webcrypto.subtle;
export const EQUIPO = "pruebas";
export const AUD = "aud-pruebas";
export const CORREO = "Revisora@Ejemplo.test"; // dominio reservado .test, con mayúsculas
export const INICIO_MS = 1_800_000_000_000;
export const INDEX_HTML = readFileSync(new URL("../public/index.html", import.meta.url), "utf-8");
export const ROBOTS_TXT = readFileSync(new URL("../public/robots.txt", import.meta.url), "utf-8");

const codificador = new TextEncoder();

export function base64url(bytes) {
  const datos = typeof bytes === "string" ? codificador.encode(bytes) : new Uint8Array(bytes);
  let binario = "";
  for (const b of datos) binario += String.fromCharCode(b);
  return btoa(binario).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function generarClaves(kid) {
  const par = await subtle.generateKey(
    {
      name: "RSASSA-PKCS1-v1_5",
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: "SHA-256",
    },
    true,
    ["sign", "verify"],
  );
  const jwk = await subtle.exportKey("jwk", par.publicKey);
  return {
    kid,
    privada: par.privateKey,
    jwk: { kty: "RSA", kid, alg: "RS256", use: "sig", n: jwk.n, e: jwk.e },
  };
}

export async function firmarJwt({ cabecera, carga, clavePrivada }) {
  const entrada = base64url(JSON.stringify(cabecera)) + "." + base64url(JSON.stringify(carga));
  const firma = await subtle.sign({ name: "RSASSA-PKCS1-v1_5" }, clavePrivada, codificador.encode(entrada));
  return entrada + "." + base64url(firma);
}

// Un valor `undefined` en `cambios` borra esa clave.
function aplicar(base, cambios) {
  const resultado = { ...base, ...cambios };
  for (const [k, v] of Object.entries(cambios)) if (v === undefined) delete resultado[k];
  return resultado;
}

export function cargaValida(cambios = {}, ahoraMs = INICIO_MS) {
  const ahoraS = Math.floor(ahoraMs / 1000);
  return aplicar(
    {
      iss: "https://" + EQUIPO + ".cloudflareaccess.com",
      aud: [AUD],
      exp: ahoraS + 600,
      iat: ahoraS - 10,
      nbf: ahoraS - 10,
      email: CORREO,
      sub: "sujeto-sintetico",
    },
    cambios,
  );
}

export async function jwtValido(claves, { carga = {}, cabecera = {}, ahoraMs = INICIO_MS } = {}) {
  return firmarJwt({
    cabecera: aplicar({ alg: "RS256", kid: claves.kid, typ: "JWT" }, cabecera),
    carga: cargaValida(carga, ahoraMs),
    clavePrivada: claves.privada,
  });
}

export function jwks(...claves) {
  return JSON.stringify({
    keys: claves.map((c) => c.jwk),
    public_cert: { kid: "otro", cert: "-----NO-ES-UN-CERTIFICADO-----" },
    public_certs: [],
  });
}

// `responder(n, url)` devuelve una Response, o lanza; por defecto, el JWKS de `claves`.
export function pedirCertsFalso({ claves = [], responder } = {}) {
  const llamadas = [];
  const pedir = async (url, opciones) => {
    llamadas.push({ url, signal: opciones?.signal });
    if (responder) return responder(llamadas.length, url, opciones);
    return new Response(jwks(...claves), { status: 200 });
  };
  pedir.llamadas = llamadas;
  return pedir;
}

const PUBLIC = new URL("../public/", import.meta.url);
const TIPOS = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".woff2": "font/woff2",
  ".txt": "text/plain",
};

// Fichero de `base` para `ruta`, sin salir de `base`; `null` si no existe.
function leerDe(base, ruta) {
  if (ruta.includes("..") || ruta.includes("\\") || ruta.includes("//")) return null;
  const url = new URL("." + ruta, base);
  if (!url.href.startsWith(base.href)) return null;
  try {
    if (!statSync(url).isFile()) return null;
    return readFileSync(url);
  } catch {
    return null;
  }
}

// Imita al binding ASSETS con html_handling = "auto-trailing-slash": `/index.html` redirige
// a `/` (aquí con una Set-Cookie, para probar que se borra). Historia #394: sirve además
// cualquier fichero de `public/` (`/ficha` es `ficha.html`) y, con `paquetes` (URL de un
// directorio con `<ine>/…json`), los paquetes en `/paquetes/…`, como el armado de #436.
//
// Historia #943: `traslados` = { "<colección>/<ine>": objeto | texto } sirve `/traslados/<colección>/<ine>.json`.
//
// Historia #1025: `gruposIndicios` = { "<ine>": objeto | texto } sirve `/paquetes-indicios/<ine>/grupos.json`.
export function assetsFalso({ paquetes = null, indices = {}, indicesIndicios = {}, indicesFranjas = {}, traslados = {}, gruposIndicios = {} } = {}) {
  const llamadas = [];
  return {
    llamadas,
    async fetch(request) {
      const ruta = new URL(request.url).pathname;
      llamadas.push(ruta);
      if (ruta === "/") {
        return new Response(request.method === "HEAD" ? null : INDEX_HTML, {
          status: 200,
          headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=0" },
        });
      }
      if (ruta === "/index.html") {
        return new Response(null, {
          status: 307,
          headers: { Location: "/", "Set-Cookie": "rastreo=1; Path=/" },
        });
      }
      if (ruta === "/robots.txt") {
        return new Response(ROBOTS_TXT, { status: 200, headers: { "Content-Type": "text/plain" } });
      }
      const mi = /^\/paquetes\/([0-9]{5})\/indice\.json$/.exec(ruta);
      if (mi && Object.hasOwn(indices, mi[1])) {
        return new Response(JSON.stringify(indices[mi[1]]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      const mx = /^\/paquetes-indicios\/([0-9]{5})\/indice\.json$/.exec(ruta);
      if (mx && Object.hasOwn(indicesIndicios, mx[1])) {
        return new Response(JSON.stringify(indicesIndicios[mx[1]]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      const mg = /^\/paquetes-indicios\/([0-9]{5})\/grupos\.json$/.exec(ruta);
      if (mg && Object.hasOwn(gruposIndicios, mg[1])) {
        const t = gruposIndicios[mg[1]];
        return new Response(typeof t === "string" ? t : JSON.stringify(t), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      const mf = /^\/paquetes-franjas\/([0-9]{5})\/indice\.json$/.exec(ruta);
      if (mf && Object.hasOwn(indicesFranjas, mf[1])) {
        return new Response(JSON.stringify(indicesFranjas[mf[1]]), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      const mt = /^\/traslados\/([a-z]+\/[0-9]{5})\.json$/.exec(ruta);
      if (mt && Object.hasOwn(traslados, mt[1])) {
        const t = traslados[mt[1]];
        return new Response(typeof t === "string" ? t : JSON.stringify(t), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      let datos = null;
      let fichero = ruta;
      if (ruta.startsWith("/paquetes/")) {
        if (paquetes !== null) datos = leerDe(paquetes, ruta.slice("/paquetes".length));
      } else {
        fichero = ruta === "/ficha" ? "/ficha.html" : ruta;
        datos = leerDe(PUBLIC, fichero);
      }
      if (datos !== null) {
        const tipo = TIPOS[extname(fichero)] ?? "application/octet-stream";
        return new Response(request.method === "HEAD" ? null : datos, { status: 200, headers: { "Content-Type": tipo } });
      }
      return new Response("no encontrado", { status: 404, headers: { "Set-Cookie": "x=1" } });
    },
  };
}

// Bucket R2 falso (historia #463): `put` con `onlyIf.etagDoesNotMatch = "*"` (null si ya existe),
// `list` con prefijo, cursor, límite y `customMetadata`, y `get`. Cuenta cada operación.
export function bucketFalso() {
  const objetos = new Map();
  const bucket = {
    operaciones: 0,
    objetos,
    async put(clave, valor, opciones = {}) {
      bucket.operaciones += 1;
      if (opciones.onlyIf?.etagDoesNotMatch === "*" && objetos.has(clave)) return null;
      objetos.set(clave, { valor, customMetadata: opciones.customMetadata });
      return { key: clave };
    },
    async get(clave) {
      bucket.operaciones += 1;
      const o = objetos.get(clave);
      return o === undefined ? null : { text: async () => o.valor };
    },
    async list({ prefix = "", limit = 1000, cursor, include = [] } = {}) {
      bucket.operaciones += 1;
      const claves = [...objetos.keys()].filter((k) => k.startsWith(prefix)).sort();
      const desde = cursor === undefined ? 0 : Number(cursor);
      const pagina = claves.slice(desde, desde + limit);
      const truncated = desde + limit < claves.length;
      return {
        objects: pagina.map((key) => ({
          key,
          ...(include.includes("customMetadata") ? { customMetadata: objetos.get(key).customMetadata } : {}),
        })),
        truncated,
        cursor: truncated ? String(desde + limit) : undefined,
      };
    },
  };
  return bucket;
}

export async function huella(correo) {
  const digest = await subtle.digest("SHA-256", codificador.encode(correo.toLowerCase()));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

// `entradas`: [{correo, alias, roles}] → texto del secreto REVISORAS.
export async function revisorasPara(entradas) {
  const lista = [];
  for (const { correo, alias, roles } of entradas) {
    lista.push({ correo_sha256: await huella(correo), alias, roles });
  }
  return JSON.stringify(lista);
}

export function reloj(inicio = INICIO_MS) {
  let t = inicio;
  return {
    ahoraMs: () => t,
    avanzar(ms) {
      t += ms;
    },
  };
}

// Escenario completo: manejador con dobles, entorno y ASSETS falsos.
export async function escenario({ claves, env = {}, pedir, revisoras, paquetes = null, indices = {}, indicesIndicios = {}, indicesFranjas = {}, traslados = {}, gruposIndicios = {}, exigirMotivoRechazo } = {}) {
  const tiempo = reloj();
  const certs = pedir ?? pedirCertsFalso({ claves: [claves] });
  const assets = assetsFalso({ paquetes, indices, indicesIndicios, indicesFranjas, traslados, gruposIndicios });
  const decisiones = bucketFalso();
  const textoRevisoras =
    revisoras !== undefined
      ? revisoras
      : await revisorasPara([{ correo: CORREO, alias: "murcialito", roles: ["revisora"] }]);
  const entorno = aplicar(
    { ACCESS_EQUIPO: EQUIPO, ACCESS_AUD: AUD, REVISORAS: textoRevisoras, REVISION_DOBLE: "0", ASSETS: assets, DECISIONES: decisiones },
    env,
  );
  let contador = 0;
  const aleatorio = (n) => {
    contador += 1;
    const bytes = new Uint8Array(n);
    for (let i = 0; i < n; i += 1) bytes[i] = (contador * 37 + i * 11) % 256;
    return bytes;
  };
  const manejar = crearManejador({ pedir: certs, subtle, ahoraMs: tiempo.ahoraMs, aleatorio, exigirMotivoRechazo });
  return {
    tiempo,
    certs,
    assets,
    decisiones,
    env: entorno,
    pedir: (ruta, { jwt, metodo = "GET", cabeceras = {}, cuerpo: texto } = {}) => {
      const h = new Headers(cabeceras);
      if (jwt !== undefined) h.set("Cf-Access-Jwt-Assertion", jwt);
      const init = { method: metodo, headers: h };
      if (texto !== undefined) init.body = texto;
      return manejar(new Request("https://paso-comun-revision.ejemplo.workers.dev" + ruta, init), entorno, {});
    },
  };
}

export async function cuerpo(respuesta) {
  return new Uint8Array(await respuesta.arrayBuffer());
}

export function prohibirRed() {
  const original = globalThis.fetch;
  globalThis.fetch = () => {
    throw new Error("los tests no usan la red");
  };
  return () => {
    globalThis.fetch = original;
  };
}

export { urlCerts };
