// Capturas de la ficha del backoffice (historia #394, CA6). Se lanza A MANO en local (en las
// Actions de los agentes el navegador pide aprobación); no es un test.
//
// Uso, desde la raíz del repositorio:
//   PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-ficha.mjs \
//       [--salida docs/diseno/capturas/ficha-backoffice] [--reales]
//
// Sirve, sin el Worker (la CSP no se aplica aquí: la cubren los tests de CA11), una copia de
// `public/` con los paquetes de `tests/fixtures/backoffice_ficha/<conjunto>/` en `/paquetes/`, un
// servidor por conjunto. Escenas: la lista `/`, la ficha completa (`dos_partes`), la misma
// desplazada hasta la serie de ortofotos y la ficha con datos que faltan, en escritorio
// (1440×900) y móvil (390×844), en tema claro y oscuro: 16 PNG, de los que se versionan los 8
// que lista docs/diseno/ficha-backoffice.md.
//
// Sin `--reales`, toda petición a los servicios oficiales (IGN, IDEM, Catastro) se desvía a una
// imagen neutra local con el texto «imagen de prueba»: no se ve terreno real bajo un tramo
// sintético (lección de #185). Esas son las que se versionan (como mucho 8 PNG de < 400 KB; el
// resto se borra). Con `--reales` se piden los WMS de verdad: solo para mirarlas en local, NUNCA
// se suben. Errores de consola y peticiones fallidas o con 4xx/5xx van a <salida>/errores.txt.

import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const opcion = (nombre, porDefecto) => {
  const i = args.indexOf(nombre);
  return i >= 0 ? args[i + 1] : porDefecto;
};
const reales = args.includes("--reales");
const salida = resolve(opcion("--salida", reales ? "capturas-reales" : "docs/diseno/capturas/ficha-backoffice"));
const PUBLIC = resolve("infra/revision-worker/public");
const FIXTURES = resolve("tests/fixtures/backoffice_ficha");
const INE = "28043";
const DOS_PARTES = "86222d6687cc556a"; // candidato multiparte de la fixture sintética de #393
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

function servir(conjunto) {
  const paquetes = join(FIXTURES, conjunto);
  const servidor = createServer((req, res) => {
    const ruta = decodeURIComponent(new URL(req.url, "http://x").pathname);
    let base = PUBLIC;
    let relativa = ruta === "/" ? "/index.html" : ruta === "/ficha" ? "/ficha.html" : ruta;
    if (ruta.startsWith("/paquetes/")) {
      base = paquetes;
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

const completa = await servir("completa");
const faltan = await servir("faltan");
const url = (s, ruta) => `http://127.0.0.1:${s.address().port}${ruta}`;
const ficha = `/ficha?municipio=${INE}&candidato=${DOS_PARTES}`;
const escenas = [
  { nombre: "inicio", url: url(completa, "/") },
  { nombre: "completa", url: url(completa, ficha) },
  { nombre: "serie", url: url(completa, ficha), desplazar: '[data-seccion="imagenes"]' },
  { nombre: "faltan", url: url(faltan, ficha) },
];

mkdirSync(salida, { recursive: true });
const PANTALLAS = { escritorio: { width: 1440, height: 900 }, movil: { width: 390, height: 844 } };
const errores = [];
const navegador = await chromium.launch();
try {
  for (const escena of escenas) {
    for (const [pantalla, viewport] of Object.entries(PANTALLAS)) {
      for (const tema of ["light", "dark"]) {
        const contexto = await navegador.newContext({
          viewport,
          colorScheme: tema,
          isMobile: pantalla === "movil",
          hasTouch: pantalla === "movil",
          deviceScaleFactor: 1,
          locale: "es-ES",
        });
        if (!reales) {
          await contexto.route(
            (u) => HOSTS.includes(new URL(u).hostname),
            (ruta) => ruta.fulfill({ status: 200, contentType: "image/svg+xml", body: NEUTRA }),
          );
        }
        const pagina = await contexto.newPage();
        const etiqueta = `ficha-backoffice-${escena.nombre}-${pantalla}-${tema === "light" ? "claro" : "oscuro"}`;
        pagina.on("console", (m) => {
          if (m.type() === "error") errores.push(`${etiqueta}: consola: ${m.text()}`);
        });
        pagina.on("pageerror", (e) => errores.push(`${etiqueta}: excepción: ${e.message}`));
        pagina.on("requestfailed", (r) => errores.push(`${etiqueta}: petición fallida: ${r.url()}`));
        pagina.on("response", (r) => {
          if (r.status() >= 400) errores.push(`${etiqueta}: HTTP ${r.status()}: ${r.url()}`);
        });
        await pagina
          .goto(escena.url, { waitUntil: "networkidle", timeout: 60000 })
          .catch((e) => errores.push(`${etiqueta}: carga: ${e.message}`));
        if (escena.desplazar) {
          await pagina
            .locator(escena.desplazar)
            .scrollIntoViewIfNeeded()
            .catch((e) => errores.push(`${etiqueta}: desplazar: ${e.message}`));
        }
        await pagina.waitForTimeout(800);
        await pagina.screenshot({ path: join(salida, `${etiqueta}.png`) });
        await contexto.close();
      }
    }
  }
} finally {
  await navegador.close();
  completa.close();
  faltan.close();
}
writeFileSync(join(salida, "errores.txt"), errores.join("\n") + (errores.length ? "\n" : ""));
process.stdout.write(`${escenas.length * 4} capturas en ${salida}; ${errores.length} errores (errores.txt).\n`);
