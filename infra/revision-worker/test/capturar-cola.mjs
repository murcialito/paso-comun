// Capturas de la cola y de la decisión del backoffice (historia #464, CA6). Se lanza A MANO en
// local (en las Actions de los agentes el navegador pide aprobación); no es un test.
//
// Uso, desde la raíz del repositorio:
//   PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-cola.mjs \
//       [--salida docs/diseno/capturas/cola-backoffice]
//
// Sirve, sin el Worker (la CSP no se aplica aquí: la cubren los tests estáticos), una copia de
// `public/` con los paquetes de `tests/fixtures/backoffice_ficha/completa/` en `/paquetes/` y una
// API SIMULADA: `GET /api/mis-decisiones` devuelve un estado de cada clase (el índice de la cola
// se amplía con candidatos sintéticos hasta tener los siete) y `POST /api/decisiones` responde
// `409 huella_caducada`. Toda petición a los servicios oficiales (IGN, IDEM, Catastro) se desvía
// a una imagen neutra con el texto «imagen de prueba» (lección de #185). Escenas: la cola con
// todos los estados y la ficha tras rechazar con la huella caducada, en escritorio (1440×900) y
// móvil (390×844), tema claro: 4 PNG. Errores de consola y peticiones fallidas o con 4xx/5xx
// (salvo el 409 esperado) van a <salida>/errores.txt.

import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const opcion = (nombre, porDefecto) => {
  const i = args.indexOf(nombre);
  return i >= 0 ? args[i + 1] : porDefecto;
};
const salida = resolve(opcion("--salida", "docs/diseno/capturas/cola-backoffice"));
const PUBLIC = resolve("infra/revision-worker/public");
const PAQUETES = resolve("tests/fixtures/backoffice_ficha/completa");
const INE = "28043";
const DOS_PARTES = "86222d6687cc556a"; // candidato de la fixture sintética de #393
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

// Índice ampliado: los 4 candidatos de la fixture y 4 sintéticos (ids y huellas inventados).
const indice = JSON.parse(readFileSync(join(PAQUETES, INE, "indice.json"), "utf-8"));
const sinteticos = ["0a1b2c3d4e5f6071", "1b2c3d4e5f607182", "2c3d4e5f60718293", "3d4e5f6071829304"].map((id, i) => ({
  candidate_id: id,
  candidate_sha256: String(i + 1).repeat(64),
  condiciones: ["dentro_de_cierre"],
  confianza: 0.35 - i * 0.05,
  fichero: `${id}.json`,
  longitud_m: 80 + i * 25,
  puntuacion: i === 3 ? null : 2 - Math.min(i, 2),
  sin_prioridad: i === 3 ? "no consta en el informe de prioridad" : null,
}));
indice.candidatos.push(...sinteticos);
const ids = indice.candidatos.map((c) => c.candidate_id);
const decision = (id, d, vigente = true) => ({
  candidate_id: id,
  candidate_sha256: indice.candidatos.find((c) => c.candidate_id === id).candidate_sha256,
  decision: d,
  decidido_en: "2026-12-01T10:05:30Z",
  decision_id: "0123456789abcdef",
  vigente,
});
// Un estado de cada clase; el de DOS_PARTES queda «pendiente» para la escena de la ficha.
const MIS = {
  esquema: "mis_decisiones@1",
  municipio: INE,
  decisiones: [
    decision(ids[0], "aprobado"),
    decision(ids[2], "rechazado"),
    decision(ids[3], "dudoso"),
    decision(ids[4], "aprobado", false),
  ],
  cerrados: [ids[5]],
  disputas: [{ candidate_id: ids[6], candidate_sha256: indice.candidatos[6].candidate_sha256, decisiones: [] }],
};

function servir() {
  const servidor = createServer((req, res) => {
    const ruta = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (ruta === "/api/mis-decisiones" && req.method === "GET") {
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(MIS));
      return;
    }
    if (ruta === "/api/decisiones" && req.method === "POST") {
      res.writeHead(409, { "content-type": "application/json" }).end(JSON.stringify({ error: "huella_caducada" }));
      return;
    }
    if (ruta === `/paquetes/${INE}/indice.json`) {
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(indice));
      return;
    }
    let base = PUBLIC;
    let relativa = ruta === "/" ? "/index.html" : ruta === "/ficha" ? "/ficha.html" : ruta;
    if (ruta.startsWith("/paquetes/")) {
      base = PAQUETES;
      relativa = ruta.slice("/paquetes".length);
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
  { nombre: "cola", url: `${base}/` },
  {
    nombre: "huella-caducada",
    url: `${base}/ficha?municipio=${INE}&candidato=${DOS_PARTES}`,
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
      const etiqueta = `cola-backoffice-${escena.nombre}-${pantalla}-claro`;
      pagina.on("console", (m) => {
        if (m.type() === "error" && !m.text().includes("409")) errores.push(`${etiqueta}: consola: ${m.text()}`);
      });
      pagina.on("pageerror", (e) => errores.push(`${etiqueta}: excepción: ${e.message}`));
      pagina.on("requestfailed", (r) => errores.push(`${etiqueta}: petición fallida: ${r.url()}`));
      pagina.on("response", (r) => {
        const esperado = r.status() === 409 && r.url().endsWith("/api/decisiones");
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
