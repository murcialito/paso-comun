// Capturas de la cola y de la ficha de los indicios del backoffice (historia #567, CA7). Se lanza A
// MANO en local (en las Actions de los agentes el navegador pide aprobación); no es un test.
//
// Uso, desde la raíz del repositorio:
//   PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-indicio.mjs \
//       [--salida docs/diseno/capturas/ficha-indicio-backoffice]
//
// Sirve, sin el Worker (la CSP no se aplica aquí: la cubren los tests estáticos), una copia de
// `public/` con los paquetes de `tests/fixtures/backoffice_indicios/paquetes/` en
// `/paquetes-indicios/` (datos SINTÉTICOS) y una API SIMULADA: `GET /api/indicios/mis-decisiones`
// devuelve un estado de cada clase y `POST /api/indicios/decisiones` responde
// `409 huella_caducada`. Toda petición a los servicios oficiales (IGN, IDEM, Catastro), también los
// WMS de «antes y ahora», se desvía a una imagen neutra con el texto «imagen de prueba» (lección
// de #185). Escenas: la cola con todos los estados y la ficha del indicio tras rechazar con la
// huella caducada, en escritorio (1440×900) y móvil (390×844), tema claro: 4 PNG. Errores de
// consola y peticiones fallidas o con 4xx/5xx (salvo el 409 esperado) van a <salida>/errores.txt.

import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const opcion = (nombre, porDefecto) => {
  const i = args.indexOf(nombre);
  return i >= 0 ? args[i + 1] : porDefecto;
};
const salida = resolve(opcion("--salida", "docs/diseno/capturas/ficha-indicio-backoffice"));
const PUBLIC = resolve("infra/revision-worker/public");
const PAQUETES = resolve("tests/fixtures/backoffice_indicios/paquetes");
const INE = "28043";
const TRAMO = "a1b2c3d4e5f60718"; // tramo con eje y estado jurídico de la fixture sintética de #563
const HOSTS = ["www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"];

const pwDir = process.env.PW_DIR;
if (!pwDir) {
  process.stderr.write("Falta PW_DIR: la ruta donde está instalado Playwright (npm install --prefix <dir> playwright).\n");
  process.exit(2);
}
const { chromium } = createRequire(join(pwDir, "/"))("playwright");

const TIPOS = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json",
  ".woff2": "font/woff2",
  ".txt": "text/plain",
};

const NEUTRA =
  '<svg xmlns="http:' + '//www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">' +
  '<rect width="256" height="256" fill="#d9d6cf"/><path d="M0 0L256 256M256 0L0 256" stroke="#c4c0b6" stroke-width="2"/>' +
  '<text x="128" y="134" font-family="sans-serif" font-size="20" text-anchor="middle" fill="#5d655f">imagen de prueba</text></svg>';

const indice = JSON.parse(readFileSync(join(PAQUETES, INE, "indice.json"), "utf-8"));
const ids = indice.indicios.map((c) => c.tramo_id);
const decision = (id, d, vigente = true) => ({
  tramo_id: id,
  tramo_sha256: indice.indicios.find((c) => c.tramo_id === id).tramo_sha256,
  decision: d,
  decidido_en: "2026-12-01T10:05:30Z",
  decision_id: "0123456789abcdef",
  vigente,
});
// Un estado distinto por tramo; el primero (TRAMO) queda «pendiente» para la escena de la ficha.
const MIS = {
  esquema: "mis_decisiones_indicios@1",
  municipio: INE,
  decisiones: [decision(ids[1], "aprobado"), decision(ids[2], "rechazado"), decision(ids[3], "aprobado", false)],
  cerrados: [],
};

function servir() {
  const servidor = createServer((req, res) => {
    const ruta = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (ruta === "/api/indicios/mis-decisiones" && req.method === "GET") {
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(MIS));
      return;
    }
    if (ruta === "/api/indicios/decisiones" && req.method === "POST") {
      res.writeHead(409, { "content-type": "application/json" }).end(JSON.stringify({ error: "huella_caducada" }));
      return;
    }
    let base = PUBLIC;
    let relativa = ruta === "/" ? "/index.html" : ruta === "/indicios" ? "/indicios.html" : ruta === "/ficha-indicio" ? "/ficha-indicio.html" : ruta;
    if (ruta.startsWith("/paquetes-indicios/")) {
      base = PAQUETES;
      relativa = ruta.slice("/paquetes-indicios".length);
    }
    const fichero = normalize(join(base, relativa));
    if (!fichero.startsWith(base)) {
      res.writeHead(403).end();
      return;
    }
    try {
      statSync(fichero);
      res.writeHead(200, { "content-type": TIPOS[extname(fichero)] || "application/octet-stream" });
      res.end(readFileSync(fichero));
    } catch {
      res.writeHead(404).end();
    }
  });
  return new Promise((ok) => servidor.listen(0, "127.0.0.1", () => ok(servidor)));
}

const servidor = await servir();
const base = `http://127.0.0.1:${servidor.address().port}`;
const escenas = [
  { nombre: "cola", url: `${base}/indicios` },
  {
    nombre: "huella-caducada",
    url: `${base}/ficha-indicio?municipio=${INE}&tramo=${TRAMO}`,
    // Rechaza con una nota: la API simulada responde 409 huella_caducada.
    despues: async (pagina) => {
      await pagina.locator("#decision-nota").fill("Sin continuidad en la ortofoto de 1956.");
      await pagina.locator('[data-decision="rechazado"]').click();
      await pagina.locator(".pc-decision__mensaje--error").waitFor();
      await pagina.locator('[data-seccion="decision"]').scrollIntoViewIfNeeded();
    },
  },
];

mkdirSync(salida, { recursive: true });
const PANTALLAS = { escritorio: { width: 1440, height: 900 }, movil: { width: 390, height: 844 } };
const errores = [];

// La fixture sintética solo trae paquetes de 28043: el índice de los demás municipios de la cola
// responde 404 y la cola los pinta «sin paquetes desplegados», que es lo esperado (no un error).
const sinPaquetesEsperado = (url) => {
  const m = /\/paquetes-indicios\/(\d{5})\/indice\.json$/.exec(url);
  return m !== null && m[1] !== INE;
};
const navegador = await chromium.launch();
try {
  for (const escena of escenas) {
    for (const [pantalla, viewport] of Object.entries(PANTALLAS)) {
      const contexto = await navegador.newContext({
        viewport,
        colorScheme: "light",
        isMobile: pantalla === "movil",
        hasTouch: pantalla === "movil",
        deviceScaleFactor: 1,
        locale: "es-ES",
      });
      await contexto.route(
        (u) => HOSTS.includes(new URL(u).hostname),
        (ruta) => ruta.fulfill({ status: 200, contentType: "image/svg+xml", body: NEUTRA }),
      );
      const pagina = await contexto.newPage();
      const etiqueta = `ficha-indicio-backoffice-${escena.nombre}-${pantalla}-claro`;
      pagina.on("console", (m) => {
        if (m.type() !== "error" || m.text().includes("409")) return;
        if (m.text().includes("404") && sinPaquetesEsperado(m.location().url || "")) return;
        errores.push(`${etiqueta}: consola: ${m.text()}`);
      });
      pagina.on("pageerror", (e) => errores.push(`${etiqueta}: excepción: ${e.message}`));
      pagina.on("requestfailed", (r) => errores.push(`${etiqueta}: petición fallida: ${r.url()}`));
      pagina.on("response", (r) => {
        const esperado =
          (r.status() === 409 && r.url().endsWith("/api/indicios/decisiones")) ||
          (r.status() === 404 && sinPaquetesEsperado(r.url()));
        if (r.status() >= 400 && !esperado) errores.push(`${etiqueta}: HTTP ${r.status()}: ${r.url()}`);
      });
      await pagina
        .goto(escena.url, { waitUntil: "networkidle", timeout: 60000 })
        .catch((e) => errores.push(`${etiqueta}: carga: ${e.message}`));
      if (escena.despues) await escena.despues(pagina).catch((e) => errores.push(`${etiqueta}: escena: ${e.message}`));
      await pagina.waitForTimeout(800);
      await pagina.screenshot({ path: join(salida, `${etiqueta}.png`) });
      await contexto.close();
    }
  }
} finally {
  await navegador.close();
  servidor.close();
}
writeFileSync(join(salida, "errores.txt"), errores.join("\n") + (errores.length ? "\n" : ""));
process.stdout.write(`${escenas.length * 2} capturas en ${salida}; ${errores.length} errores (errores.txt).\n`);
