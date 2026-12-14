// Capturas de la cola y de la ficha de los indicios de franja del backoffice (historia #774, CA6).
// Se lanza A MANO en local; no es un test.
//
// Uso, desde la raíz del repositorio:
//   PW_DIR=<dir con playwright> node infra/revision-worker/test/capturar-franja.mjs \
//       [--salida docs/diseno/capturas/ficha-franja-backoffice]
//   node infra/revision-worker/test/capturar-franja.mjs --servir [--puerto 8791]
//       (solo sirve la maqueta, para abrirla en el navegador integrado con `preview_start`)
//   Con `--retirados` (historia #784, CA8) usa `tests/fixtures/backoffice_franjas/paquetes_retirados/`
//   (la misma fixture con dos trozos retirados por #416) y la ficha es la del primer trozo; la
//   salida por defecto pasa a `docs/diseno/capturas/ficha-retirado-backoffice`.
//
// Sirve, sin el Worker (la CSP no se aplica aquí: la cubren los tests estáticos), una copia de
// `public/` con los paquetes de `tests/fixtures/backoffice_franjas/paquetes/` en `/paquetes-franjas/`
// (datos SINTÉTICOS) y una API SIMULADA: `GET /api/franjas/mis-decisiones` devuelve un estado de
// cada clase y `POST /api/franjas/decisiones` responde 201. Toda petición a los servicios oficiales
// (IGN, IDEM, Catastro), también los WMS de «antes y ahora», se desvía a una imagen neutra. Escenas:
// la cola con todos los estados y la ficha de una franja, en escritorio (1440×900) y móvil
// (390×844), tema claro: 4 PNG. Errores de consola y peticiones fallidas o con 4xx/5xx (salvo los
// 404 esperados de los demás municipios y de las colas vacías) van a <salida>/errores.txt.

import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const args = process.argv.slice(2);
const opcion = (nombre, porDefecto) => {
  const i = args.indexOf(nombre);
  return i >= 0 ? args[i + 1] : porDefecto;
};
const soloServir = args.includes("--servir");
const conRetirados = args.includes("--retirados");
const salida = resolve(opcion("--salida", `docs/diseno/capturas/ficha-${conRetirados ? "retirado" : "franja"}-backoffice`));
const PUBLIC = resolve("infra/revision-worker/public");
const PAQUETES = resolve(`tests/fixtures/backoffice_franjas/${conRetirados ? "paquetes_retirados" : "paquetes"}`);
const INE = "28043";
const HOSTS = ["www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"];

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
const ids = indice.franjas.map((c) => c.franja_id);
// La ficha de la escena: la primera franja o, con `--retirados`, el primer trozo retirado.
const idFicha = conRetirados ? indice.franjas.find((c) => c.origen === "retirado").franja_id : ids[0];
const decision = (id, d, vigente = true) => ({
  franja_id: id,
  franja_sha256: indice.franjas.find((c) => c.franja_id === id).franja_sha256,
  decision: d,
  decidido_en: "2026-12-01T10:05:30Z",
  vigente,
});
// Un estado distinto por franja; la primera queda «pendiente» para la escena de la ficha.
const MIS = {
  esquema: "mis_decisiones_franjas@1",
  municipio: INE,
  decisiones: [decision(ids[1], "aprobado"), decision(ids[2], "rechazado"), decision(ids[3], "aprobado", false)],
  cerrados: [],
};

function servir(puerto = 0) {
  const servidor = createServer((req, res) => {
    const ruta = decodeURIComponent(new URL(req.url, "http://x").pathname);
    if (ruta === "/api/franjas/mis-decisiones" && req.method === "GET") {
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(MIS));
      return;
    }
    if (ruta === "/api/franjas/decisiones" && req.method === "POST") {
      res.writeHead(201, { "content-type": "application/json" }).end(JSON.stringify({ decidido_en: "2026-12-12T10:00:00Z" }));
      return;
    }
    let base = PUBLIC;
    const paginas = { "/": "/index.html", "/franjas": "/franjas.html", "/ficha-franja": "/ficha-franja.html", "/municipio": "/municipio.html" };
    let relativa = paginas[ruta] ?? ruta;
    if (ruta.startsWith("/paquetes-franjas/")) {
      base = PAQUETES;
      relativa = ruta.slice("/paquetes-franjas".length);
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
  return new Promise((ok) => servidor.listen(puerto, "127.0.0.1", () => ok(servidor)));
}

if (soloServir) {
  const s = await servir(Number(opcion("--puerto", "8791")));
  process.stdout.write(`Maqueta en http://127.0.0.1:${s.address().port}/franjas?municipio=${INE}\n`);
} else {
  const pwDir = process.env.PW_DIR;
  if (!pwDir) {
    process.stderr.write("Falta PW_DIR: la ruta donde está instalado Playwright (npm install --prefix <dir> playwright).\n");
    process.exit(2);
  }
  const { chromium } = createRequire(join(pwDir, "/"))("playwright");
  const servidor = await servir();
  const base = `http://127.0.0.1:${servidor.address().port}`;
  const escenas = [
    { nombre: "cola", url: `${base}/franjas?municipio=${INE}` },
    {
      nombre: "ficha",
      url: `${base}/ficha-franja?${new URLSearchParams({ municipio: INE, id: idFicha })}`,
      despues: async (pagina) => {
        await pagina.locator('[data-seccion="decision"]').scrollIntoViewIfNeeded();
      },
    },
  ];
  mkdirSync(salida, { recursive: true });
  const PANTALLAS = { escritorio: { width: 1440, height: 900 }, movil: { width: 390, height: 844 } };
  const errores = [];
  const esperado404 = (url) => /\/paquetes-franjas\/\d{5}\/indice\.json$/.test(url);
  const navegador = await chromium.launch();
  try {
    for (const escena of escenas) {
      for (const [pantalla, viewport] of Object.entries(PANTALLAS)) {
        const contexto = await navegador.newContext({ viewport, colorScheme: "light", isMobile: pantalla === "movil", hasTouch: pantalla === "movil", deviceScaleFactor: 1, locale: "es-ES" });
        await contexto.route(
          (u) => HOSTS.includes(new URL(u).hostname),
          (ruta) => ruta.fulfill({ status: 200, contentType: "image/svg+xml", body: NEUTRA }),
        );
        const pagina = await contexto.newPage();
        const etiqueta = `ficha-${conRetirados ? "retirado" : "franja"}-backoffice-${escena.nombre}-${pantalla}-claro`;
        pagina.on("console", (m) => {
          if (m.type() === "error" && !(m.text().includes("404") && esperado404(m.location().url || ""))) errores.push(`${etiqueta}: consola: ${m.text()}`);
        });
        pagina.on("pageerror", (e) => errores.push(`${etiqueta}: excepción: ${e.message}`));
        pagina.on("requestfailed", (r) => errores.push(`${etiqueta}: petición fallida: ${r.url()}`));
        pagina.on("response", (r) => {
          if (r.status() >= 400 && !(r.status() === 404 && esperado404(r.url()))) errores.push(`${etiqueta}: HTTP ${r.status()}: ${r.url()}`);
        });
        await pagina.goto(escena.url, { waitUntil: "networkidle", timeout: 60000 }).catch((e) => errores.push(`${etiqueta}: carga: ${e.message}`));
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
}
