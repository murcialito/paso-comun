// Capturas de la sección «Comprobación de campo» de las fichas del backoffice (historia #657,
// CA6). Se lanza A MANO en local (en las Actions de los agentes el navegador pide aprobación); no
// es un test.
//
// Uso, desde la raíz del repositorio:
//   PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-campo.mjs \
//       [--salida docs/diseno/capturas/comprobacion-campo-backoffice]
//
// La sección está APAGADA en el código (`CONFIG.campo.activo = false`, ADR 0123 §5): solo este
// guion la enciende, y solo en la copia de `config.js` que sirve a Playwright; ningún fichero de
// `public/` cambia. Sirve, sin el Worker (la CSP no se aplica aquí: la cubren los tests estáticos),
// `public/` con los paquetes sintéticos de candidatos (`tests/fixtures/backoffice_ficha/completa/`)
// y de indicios (`tests/fixtures/backoffice_indicios/paquetes/`) y una API SIMULADA: las decisiones
// vacías, `GET /api/campo/mis-registros` con un registro propio de cada ficha y
// `POST /api/campo/registros` que responde 201. Toda petición a los servicios oficiales se desvía a
// una imagen neutra «imagen de prueba» (lección de #185). Escenas, en escritorio (1440×900) y móvil
// (390×844), tema claro: la ficha del candidato con el formulario relleno y la del indicio tras
// guardar una comprobación: 4 PNG. Errores de consola y peticiones fallidas o con 4xx/5xx van a
// <salida>/errores.txt.

import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const opcion = (nombre, porDefecto) => {
  const i = args.indexOf(nombre);
  return i >= 0 ? args[i + 1] : porDefecto;
};
const salida = resolve(opcion("--salida", "docs/diseno/capturas/comprobacion-campo-backoffice"));
const PUBLIC = resolve("infra/revision-worker/public");
const PAQUETES = resolve("tests/fixtures/backoffice_indicios/paquetes");
const CANDIDATOS = resolve("tests/fixtures/backoffice_ficha/completa");
const INE = "28043";
const CANDIDATO = "86222d6687cc556a"; // candidato multiparte de la fixture sintética de #393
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

const json = (res, estado, cuerpo) => res.writeHead(estado, { "content-type": "application/json" }).end(JSON.stringify(cuerpo));
const MIS_CAMPO = {
  esquema: "mis_registros_campo@1",
  municipio: INE,
  registros: [
    { coleccion: "candidatos", id: CANDIDATO, resultado: "no_comprobable", mes: "2026-11", registrado_en: "2026-11-20T10:00:00Z", vigente: true },
  ],
};

function servir() {
  const servidor = createServer((req, res) => {
    const ruta = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (ruta === "/api/campo/mis-registros" && req.method === "GET") return json(res, 200, MIS_CAMPO);
    if (ruta === "/api/campo/registros" && req.method === "POST") {
      return json(res, 201, { registro_id: "0123456789abcdef", registrado_en: "2026-12-07T09:00:00Z" });
    }
    if (ruta === "/api/mis-decisiones") {
      return json(res, 200, { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] });
    }
    if (ruta === "/api/indicios/mis-decisiones") {
      return json(res, 200, { esquema: "mis_decisiones_indicios@1", municipio: INE, decisiones: [], cerrados: [] });
    }
    let base = PUBLIC;
    let relativa = ruta === "/ficha" ? "/ficha.html" : ruta === "/ficha-indicio" ? "/ficha-indicio.html" : ruta;
    if (ruta.startsWith("/paquetes-indicios/")) {
      base = PAQUETES;
      relativa = ruta.slice("/paquetes-indicios".length);
    } else if (ruta.startsWith("/paquetes/")) {
      base = CANDIDATOS;
      relativa = ruta.slice("/paquetes".length);
    }
    const fichero = normalize(join(base, relativa));
    if (!fichero.startsWith(base)) {
      res.writeHead(403).end();
      return;
    }
    try {
      statSync(fichero);
      let cuerpo = readFileSync(fichero);
      // Único sitio donde se enciende la sección: la copia servida de `config.js`.
      if (ruta === "/js/config.js") {
        const texto = cuerpo.toString("utf-8");
        if (!texto.includes("activo: false")) throw new Error("config.js ya no trae el interruptor apagado");
        cuerpo = Buffer.from(texto.replace("activo: false", "activo: true"));
      }
      res.writeHead(200, { "content-type": TIPOS[extname(fichero)] || "application/octet-stream" });
      res.end(cuerpo);
    } catch {
      res.writeHead(404).end();
    }
  });
  return new Promise((ok) => servidor.listen(0, "127.0.0.1", () => ok(servidor)));
}

const servidor = await servir();
const base = `http://127.0.0.1:${servidor.address().port}`;
const abrirSeccion = (pagina) =>
  // Deja la barra fija sobre el título de la sección (64 px de margen), no encima.
  pagina.locator('[data-seccion="campo"]').evaluate((n) => window.scrollTo(0, n.getBoundingClientRect().top + window.scrollY - 64));
const escenas = [
  {
    nombre: "candidato",
    url: `${base}/ficha?municipio=${INE}&candidato=${CANDIDATO}`,
    // Formulario relleno, sin enviar: el resultado, la fecha por defecto, una nota y dos nombres de foto.
    despues: async (pagina) => {
      await pagina.locator('[data-resultado="comprobado_en_campo"]').check();
      await pagina.locator("#campo-nota").fill("Se llega a pie desde la carretera; el paso está libre hasta el arroyo.");
      await pagina.locator("#campo-fotos").fill("IMG_0412.jpg\nIMG_0413.heic");
      await abrirSeccion(pagina);
    },
  },
  {
    nombre: "indicio",
    url: `${base}/ficha-indicio?municipio=${INE}&tramo=${TRAMO}`,
    // Guarda una comprobación: la API simulada responde 201 y la sección muestra la última propia.
    despues: async (pagina) => {
      await pagina.locator('[data-resultado="no_comprobable"]').check();
      await pagina.locator("#campo-nota").fill("No pude llegar: el acceso estaba lleno de maleza.");
      await pagina.locator('[data-accion="guardar-campo"]').click();
      await pagina.locator(".pc-decision__mensaje--ok").waitFor();
      await abrirSeccion(pagina);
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
      const etiqueta = `comprobacion-campo-${escena.nombre}-${pantalla}-claro`;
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
