// Capturas de la historia #760 (ADR 0134): portada, municipio en lista y en mapa, fichas con glosario,
// motivo propio, imágenes de revisión y franja de fuentes. Se lanza A MANO en local; no es un test.
//
// Uso, desde la raíz del repositorio (Playwright o playwright-core en PW_DIR; usa el Chrome del
// sistema):
//   GUIA=1 PW_DIR=<dir> node infra/revision-worker/test/capturar-municipio.mjs . <salida> [escenas]
//
// Sirve una copia de `public/` con los paquetes SINTÉTICOS de `tests/fixtures/` y una API simulada
// (mis-decisiones, mi-nota y decisiones). Con GUIA=1 sirve un `config.js` con el glosario encendido
// (el del repositorio lo deja apagado hasta la marca del fundador). Las teselas y las imágenes de
// los servicios oficiales se desvían a imágenes neutras. Escenas en escritorio (1440×900) y móvil
// (390×844), tema claro y oscuro; los errores de consola, las respuestas 4xx/5xx inesperadas y
// cualquier desborde horizontal van a <salida>/errores.txt.
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";

const RAIZ = process.argv[2];
const salida = resolve(process.argv[3]);
const soloEscenas = process.argv[4] ? process.argv[4].split(",") : null;
const PUBLIC = join(RAIZ, "infra/revision-worker/public");
const PAQ_I = join(RAIZ, "tests/fixtures/backoffice_indicios/paquetes");
const SIN_V = join(RAIZ, "tests/fixtures/backoffice_indicios/paquetes_sin_ventana");
const PAQ_C = join(RAIZ, "tests/fixtures/backoffice_ficha/completa");
const INE = "28043";
const requerir = createRequire(join(process.env.PW_DIR ?? ".", "/"));
let chromium;
try {
  ({ chromium } = requerir("playwright"));
} catch {
  ({ chromium } = requerir("playwright-core"));
}

const TIPOS = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json", ".woff2": "font/woff2", ".txt": "text/plain" };
const TESELA = '<svg xmlns="http:' + '//www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e8e5dc"/><path d="M0 128H256M128 0V256" stroke="#d6d2c6" stroke-width="1"/></svg>';
const NEUTRA = '<svg xmlns="http:' + '//www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256"><rect width="256" height="256" fill="#c9c3b3"/><path d="M0 0L256 256M256 0L0 256" stroke="#b5ae9b" stroke-width="2"/><text x="128" y="134" font-family="sans-serif" font-size="20" text-anchor="middle" fill="#4d554f">imagen de prueba</text></svg>';

const indiceI = JSON.parse(readFileSync(join(PAQ_I, INE, "indice.json"), "utf-8"));
const sinV = JSON.parse(readFileSync(join(SIN_V, INE, "c3d4e5f607182930-2.json"), "utf-8"));
indiceI.indicios.find((c) => c.tramo_id === sinV.tramo_id).tramo_sha256 = sinV.tramo_sha256;
const ids = indiceI.indicios.map((c) => c.tramo_id);
const sha = (id) => indiceI.indicios.find((c) => c.tramo_id === id).tramo_sha256;
const dec = (id, d, vigente = true, cal) => ({ tramo_id: id, tramo_sha256: sha(id), decision: d, decidido_en: "2026-12-10T10:05:30Z", decision_id: "0123456789abcdef", vigente, ...(cal ? { calificativos: cal } : {}) });
const MIS_I = { esquema: "mis_decisiones_indicios@1", municipio: INE, decisiones: [dec(ids[0], "rechazado"), dec(ids[1], "aprobado", true, ["estrechamiento_requiere_deslinde"]), dec(ids[3], "aprobado", false)], cerrados: [] };
const indiceC = JSON.parse(readFileSync(join(PAQ_C, INE, "indice.json"), "utf-8"));
const MIS_C = { esquema: "mis_decisiones@1", municipio: INE, decisiones: [{ candidate_id: indiceC.candidatos[0].candidate_id, candidate_sha256: indiceC.candidatos[0].candidate_sha256, decision: "dudoso", decidido_en: "2026-12-09T08:00:00Z", vigente: true }], cerrados: [] };

// config.js con la guía encendida y su huella (solo para las capturas; el repo la deja apagada).
function configConGuia() {
  const texto = readFileSync(join(PUBLIC, "js/config.js"), "utf-8");
  return texto
    .replace("export const GUIA_VALIDACION = null;", "export const GUIA_VALIDACION = \"captura\";")
    .replace("export const GUIA_VALIDADA = false;", "export const GUIA_VALIDADA = true;");
}

function servir() {
  return new Promise((ok) => {
    const s = createServer((req, res) => {
      const url = new URL(req.url, "http://x");
      const ruta = decodeURIComponent(url.pathname);
      const json = (c, o) => res.writeHead(c, { "content-type": "application/json" }).end(JSON.stringify(o));
      if (ruta === "/api/indicios/mis-decisiones") return url.searchParams.get("municipio") === INE ? json(200, MIS_I) : json(404, { error: "no" });
      if (ruta === "/api/mis-decisiones") return url.searchParams.get("municipio") === INE ? json(200, MIS_C) : json(404, { error: "no" });
      if (ruta === "/api/indicios/mi-nota") {
        const id = url.searchParams.get("tramo_id");
        const d = MIS_I.decisiones.find((x) => x.tramo_id === id);
        return json(200, { esquema: "mi_nota_indicio@1", municipio: INE, tramo_id: id, tramo_sha256: d?.tramo_sha256, decision: d?.decision ?? null, decidido_en: d?.decidido_en, nota: d?.decision === "rechazado" ? "La vía se corta junto a la nave: en la ortofoto de 1956 el camino sigue recto hasta el arroyo." : null });
      }
      if (ruta === "/api/mi-nota") {
        const id = url.searchParams.get("candidate_id");
        return json(200, { esquema: "mi_nota@1", municipio: INE, candidate_id: id, candidate_sha256: MIS_C.decisiones[0].candidate_sha256, decision: "dudoso", decidido_en: "2026-12-09T08:00:00Z", nota: "Linde dudosa: mirar en campo." });
      }
      if (ruta.endsWith("/decisiones") && req.method === "POST") return json(201, { decision_id: "0123456789abcdef", decidido_en: "2026-12-11T09:00:00Z" });
      if (ruta === "/js/config.js" && process.env.GUIA === "1") return res.writeHead(200, { "content-type": TIPOS[".js"] }).end(configConGuia());
      let base = PUBLIC;
      let rel = { "/": "/index.html", "/municipio": "/municipio.html", "/ficha": "/ficha.html", "/ficha-indicio": "/ficha-indicio.html", "/indicios": "/indicios.html" }[ruta] ?? ruta;
      if (ruta === `/paquetes-indicios/${INE}/indice.json`) return json(200, indiceI);
      if (ruta === `/paquetes-indicios/${INE}/${sinV.tramo_id}.json`) return json(200, sinV);
      if (ruta.startsWith("/paquetes-indicios/")) { base = PAQ_I; rel = ruta.slice("/paquetes-indicios".length); }
      else if (ruta.startsWith("/paquetes/")) { base = PAQ_C; rel = ruta.slice("/paquetes".length); }
      const f = normalize(join(base, rel));
      try { statSync(f); res.writeHead(200, { "content-type": TIPOS[extname(f)] || "application/octet-stream" }).end(readFileSync(f)); }
      catch { res.writeHead(404).end(); }
    });
    s.listen(0, "127.0.0.1", () => ok(s));
  });
}

const srv = await servir();
const B = `http://127.0.0.1:${srv.address().port}`;
const T = ids[0];
const escenas = [
  { nombre: "portada", url: `${B}/` },
  { nombre: "portada-buscar", url: `${B}/`, despues: async (p) => { await p.fill("#buscar-municipio", "chinchon"); } },
  { nombre: "municipio-lista", url: `${B}/municipio?ine=${INE}` },
  { nombre: "municipio-mapa", url: `${B}/municipio?ine=${INE}&vista=mapa&sel=${ids[1]}` },
  { nombre: "municipio-candidatos", url: `${B}/municipio?ine=${INE}&pestana=candidatos` },
  { nombre: "municipio-vacio", url: `${B}/municipio?ine=28013` },
  { nombre: "ficha-indicio", url: `${B}/ficha-indicio?municipio=${INE}&tramo=${T}&desde=indicios&vista=mapa` , despues: async (p) => { await p.locator('[data-guia="metodo"]').first().click().catch(() => {}); } },
  { nombre: "ficha-indicio-decision", url: `${B}/ficha-indicio?municipio=${INE}&tramo=${ids[0]}`, despues: async (p) => { await p.locator('[data-seccion="decision"]').scrollIntoViewIfNeeded(); } },
  { nombre: "ficha-revision", url: `${B}/ficha-indicio?municipio=${INE}&tramo=${sinV.tramo_id}`, despues: async (p) => { await p.locator('[data-seccion="imagenes"]').scrollIntoViewIfNeeded(); } },
  { nombre: "ficha-mapa-fuentes", url: `${B}/ficha-indicio?municipio=${INE}&tramo=${T}`, despues: async (p) => { await p.locator('[data-plegable="fuentes-mapa"]').click(); await p.locator('[data-seccion="mapa"]').scrollIntoViewIfNeeded(); } },
  { nombre: "ficha-candidato", url: `${B}/ficha?municipio=${INE}&candidato=${indiceC.candidatos[0].candidate_id}&desde=candidatos&vista=lista` },
].filter((e) => !soloEscenas || soloEscenas.includes(e.nombre));

mkdirSync(salida, { recursive: true });
const PANT = { escritorio: { width: 1440, height: 900 }, movil: { width: 390, height: 844 } };
const temas = (process.env.TEMAS ?? "claro,oscuro").split(",");
const errores = [];
const nav = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const e of escenas) for (const [pant, vp] of Object.entries(PANT)) for (const tema of temas) {
    const ctx = await nav.newContext({ viewport: vp, colorScheme: tema === "oscuro" ? "dark" : "light", isMobile: pant === "movil", hasTouch: pant === "movil", deviceScaleFactor: 1, locale: "es-ES" });
    await ctx.route((u) => new URL(u).hostname !== "127.0.0.1", (r) => r.fulfill({ status: 200, contentType: "image/svg+xml", body: r.request().url().includes("wmts") ? TESELA : NEUTRA }));
    const p = await ctx.newPage();
    const et = `${e.nombre}-${pant}-${tema}`;
    p.on("console", (m) => { if (m.type() === "error" && !/404/.test(m.text())) errores.push(`${et}: consola: ${m.text()}`); });
    p.on("pageerror", (x) => errores.push(`${et}: excepción: ${x.message}`));
    p.on("response", (r) => { if (r.status() >= 400 && !/paquetes(-indicios)?\/28013|mis-decisiones\?municipio=28013|cruces\.json/.test(r.url())) errores.push(`${et}: HTTP ${r.status()}: ${r.url()}`); });
    await p.goto(e.url, { waitUntil: "networkidle", timeout: 60000 }).catch((x) => errores.push(`${et}: carga: ${x.message}`));
    if (e.despues) await e.despues(p).catch((x) => errores.push(`${et}: escena: ${x.message}`));
    await p.waitForTimeout(600);
    const anchos = await p.evaluate((w) => {
      const fuera = [];
      for (const el of document.querySelectorAll("body *")) {
        const b = el.getBoundingClientRect();
        if (b.right > w + 1 && !el.closest(".leaflet-pane, .leaflet-control-container") && getComputedStyle(el).visibility !== "hidden") fuera.push(`${el.tagName}.${String(el.className).slice(0, 40)} right=${Math.round(b.right)}`);
      }
      return { sw: document.documentElement.scrollWidth, fuera: fuera.slice(0, 6) };
    }, vp.width);
    if (anchos.sw > vp.width) errores.push(`${et}: desborda en horizontal (${anchos.sw}px): ${anchos.fuera.join("; ")}`);
    await p.screenshot({ path: join(salida, `${et}.png`) });
    await ctx.close();
  }
} finally { await nav.close(); srv.close(); }
writeFileSync(join(salida, "errores.txt"), errores.join("\n") + (errores.length ? "\n" : ""));
process.stdout.write(`${errores.length} errores\n`);
