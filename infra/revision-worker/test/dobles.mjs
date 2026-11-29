// Dobles de prueba del backoffice (historia #417): claves RSA y JWT sintéticos generados aquí,
// un ASSETS falso que registra sus llamadas y una petición de claves falsa. Sin red.

import { webcrypto } from "node:crypto";
import { readFileSync } from "node:fs";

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

// Imita al binding ASSETS con html_handling = "auto-trailing-slash": `/index.html` redirige
// a `/` (aquí con una Set-Cookie, para probar que se borra).
export function assetsFalso() {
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
      return new Response("no encontrado", { status: 404, headers: { "Set-Cookie": "x=1" } });
    },
  };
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
export async function escenario({ claves, env = {}, pedir, revisoras } = {}) {
  const tiempo = reloj();
  const certs = pedir ?? pedirCertsFalso({ claves: [claves] });
  const assets = assetsFalso();
  const textoRevisoras =
    revisoras !== undefined
      ? revisoras
      : await revisorasPara([{ correo: CORREO, alias: "murcialito", roles: ["revisora"] }]);
  const entorno = aplicar(
    { ACCESS_EQUIPO: EQUIPO, ACCESS_AUD: AUD, REVISORAS: textoRevisoras, ASSETS: assets },
    env,
  );
  const manejar = crearManejador({ pedir: certs, subtle, ahoraMs: tiempo.ahoraMs });
  return {
    tiempo,
    certs,
    assets,
    env: entorno,
    pedir: (ruta, { jwt, metodo = "GET", cabeceras = {} } = {}) => {
      const h = new Headers(cabeceras);
      if (jwt !== undefined) h.set("Cf-Access-Jwt-Assertion", jwt);
      return manejar(new Request("https://paso-comun-revision.ejemplo.workers.dev" + ruta, { method: metodo, headers: h }), entorno, {});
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
