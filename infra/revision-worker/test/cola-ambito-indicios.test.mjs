// Historia #969 (hija A de #968): cola única de indicios del ámbito, por confianza, con filtros,
// contador y muestra. Lógica pura en `cola-ambito-indicios.js`; vista y página con el documento
// falso y un `pedir` falso. Sin red.

import assert from "node:assert/strict";
import test from "node:test";

import { TEXTOS_COLA_AMBITO } from "../public/js/config.js";
import { AMBITO_TANDAS, MUNICIPIOS_AMBITO, MUNICIPIOS_INDICIOS } from "./ambito-piloto.mjs";
import {
  contadorPorTanda,
  filasDelAmbito,
  filtrar,
  muestraAlAzar,
  ordenarPorConfianza,
  parametrosMuestra,
  precisionPorTanda,
} from "../public/js/cola-ambito-indicios.js";
import { CLAVE_FILTROS_AMBITO } from "../public/js/vista-cola-indicios.js";
import { arrancarColaAmbitoIndicios, cargarColaIndiciosMunicipio } from "../public/js/pagina-cola-indicios.js";
import { arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { enlaceFichaIndicio } from "../public/js/paquete-indicio.js";
import { documentoFalso, porClase, porEtiqueta } from "./dom-falso.mjs";

const SHA = "a".repeat(64);
const TANDAS = [
  { tanda: "t1", estado: "en_revision", municipios: [{ ine: "28043", nombre: "Colmenar de Oreja" }, { ine: "28013", nombre: "Aranjuez" }] },
  { tanda: "t2", estado: "en_revision", municipios: [{ ine: "28052", nombre: "Chinchón" }] },
];
const id = (ine, k) => `${ine.slice(2)}${String(k).padStart(2, "0")}aabbccddeeff`.slice(0, 16);
const indice = (ine, nombre, confianzas) => ({
  esquema: "indice_paquetes_indicios@1",
  municipio: ine,
  nombre_municipio: nombre,
  indicios: confianzas.map((confianza, k) => ({
    centro: [-3.3, 40.1],
    confianza,
    estado_tramo: "con_eje",
    fichero: `${id(ine, k)}.json`,
    indicio: id(ine, k),
    km_fin: 1,
    km_inicio: 0,
    longitud_m: 100,
    muy_corto: false,
    rotulo: `rotulo ${ine}-${k}`,
    tipo: "solape_parcial",
    tramo_id: id(ine, k),
    tramo_sha256: SHA,
    via: "vp-1",
  })),
});
const decision = (ine, k, d, extra = {}) => ({
  tramo_id: id(ine, k),
  tramo_sha256: SHA,
  decision: d,
  decidido_en: "2026-12-01T10:05:30Z",
  decision_id: "0123456789abcdef",
  vigente: true,
  ...extra,
});
const mis = (ine, decisiones = [], extra = {}) => ({ esquema: "mis_decisiones_indicios@1", municipio: ine, decisiones, cerrados: [], ...extra });

// Respuestas por defecto: t1 = 28043 [media, alta, baja], 28013 [baja, media]; t2 = 28052 [alta, baja].
const BASE = {
  "28043": ["media", "alta", "baja"],
  "28013": ["baja", "media"],
  "28052": ["alta", "baja"],
};
const NOMBRES = { "28043": "Colmenar de Oreja", "28013": "Aranjuez", "28052": "Chinchón" };

function pedirDe({ confianzas = BASE, decisiones = {}, sin = [], extraMis = {} } = {}) {
  const rutas = [];
  const pedir = async (ruta) => {
    rutas.push(ruta);
    const idx = /^\/paquetes-indicios\/(\d{5})\/indice\.json$/.exec(ruta);
    if (idx) {
      if (sin.includes(idx[1]) || !confianzas[idx[1]]) return new Response("", { status: 404 });
      return new Response(JSON.stringify(indice(idx[1], NOMBRES[idx[1]], confianzas[idx[1]])), { status: 200 });
    }
    const m = /^\/api\/indicios\/mis-decisiones\?municipio=(\d{5})$/.exec(ruta);
    if (m) {
      if (decisiones[m[1]] === 503) return new Response("", { status: 503 });
      return new Response(JSON.stringify(mis(m[1], decisiones[m[1]] ?? [], extraMis[m[1]] ?? {})), { status: 200 });
    }
    return new Response("", { status: 404 });
  };
  pedir.rutas = rutas;
  return pedir;
}

function almacenFalso(inicial = {}) {
  const datos = { ...inicial };
  return { datos, getItem: (k) => datos[k] ?? null, setItem: (k, v) => void (datos[k] = String(v)) };
}

async function pintar({ busqueda = "", almacen = almacenFalso(), tandas = TANDAS, ...opciones } = {}) {
  const documento = documentoFalso();
  const pedir = pedirDe(opciones);
  const datos = await arrancarColaAmbitoIndicios({ documento, pedir, busqueda, tandas, almacen, generarSemilla: () => "semilla-generada" });
  return { documento, raiz: documento.elementos.lista, pedir, datos, almacen };
}

const filasDe = (raiz) => porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");
const idsDe = (raiz) => filasDe(raiz).map((tr) => porEtiqueta(tr, "a")[0].getAttribute("href").split("tramo=")[1]);
const textoDe = (n) => n?.textContent ?? "";
const selector = (raiz, idSel) => porEtiqueta(raiz, "select").find((s) => s.getAttribute("id") === idSel);
function elegir(raiz, idSel, valor) {
  const s = selector(raiz, idSel);
  s.value = valor;
  s.disparar("change");
}

// Con todo pendiente: baja (28043#2, 28013#0, 28052#1), media (28043#0, 28013#1), alta (28043#1, 28052#0).
const ORDEN_CONFIANZA = [id("28043", 2), id("28013", 0), id("28052", 1), id("28043", 0), id("28013", 1), id("28043", 1), id("28052", 0)];

test("H969 CA1: una sola lista de todos los municipios por confianza ascendente, con el orden publicado y el del ámbito dentro de cada banda", async () => {
  const { raiz } = await pintar({ almacen: almacenFalso({ [CLAVE_FILTROS_AMBITO]: JSON.stringify({ tanda: "", municipio: "", estado: "" }) }) });
  assert.deepEqual(idsDe(raiz), ORDEN_CONFIANZA);
  const filas = filasDe(raiz);
  assert.equal(porEtiqueta(raiz, "table").length, 1);
  assert.ok(textoDe(filas[0]).includes("Colmenar de Oreja") && textoDe(filas[0]).includes("t1"));
  assert.ok(textoDe(filas[2]).includes("Chinchón") && textoDe(filas[2]).includes("t2"));
});

test("H969 CA1: una confianza desconocida va después de alta", () => {
  const filas = ordenarPorConfianza([
    { confianza: "rara", informativo: false, orden: 0 },
    { confianza: "alta", informativo: false, orden: 1 },
    { confianza: "baja", informativo: false, orden: 2 },
  ]);
  assert.deepEqual(filas.map((f) => f.confianza), ["baja", "alta", "rara"]);
});

test("H969 CA2: un tramo con calificativo informativo vigente propio va al final, con el mismo orden relativo", async () => {
  const decisiones = {
    "28043": [decision("28043", 2, "aprobado", { calificativos: ["desplazado_transitable"] })],
    "28013": [decision("28013", 0, "aprobado", { calificativos: ["estrechamiento_requiere_deslinde"] })],
  };
  const { raiz } = await pintar({ decisiones, almacen: almacenFalso({ [CLAVE_FILTROS_AMBITO]: JSON.stringify({ estado: "" }) }) });
  const ids = idsDe(raiz);
  // El informativo (28043#2, antes el primero) pasa al final; el de calificativo no informativo no se mueve.
  assert.equal(ids.at(-1), id("28043", 2));
  assert.deepEqual(ids.slice(0, -1), ORDEN_CONFIANZA.filter((x) => x !== id("28043", 2)));
});

test("H969 CA3: los filtros de tanda, municipio y estado se combinan sin cambiar el orden", async () => {
  const decisiones = { "28043": [decision("28043", 2, "aprobado"), decision("28043", 0, "rechazado")] };
  const { raiz, almacen } = await pintar({ decisiones });
  // Estado inicial: solo pendientes.
  assert.equal(selector(raiz, "filtro-estado").value, "solo_pendientes");
  assert.deepEqual(idsDe(raiz), ORDEN_CONFIANZA.filter((x) => x !== id("28043", 2) && x !== id("28043", 0)));
  elegir(raiz, "filtro-estado", "");
  elegir(raiz, "filtro-tanda", "t1");
  assert.deepEqual(idsDe(raiz), ORDEN_CONFIANZA.filter((x) => x !== id("28052", 0) && x !== id("28052", 1)));
  elegir(raiz, "filtro-municipio", "28043");
  elegir(raiz, "filtro-estado", "aprobado");
  assert.deepEqual(idsDe(raiz), [id("28043", 2)]);
  elegir(raiz, "filtro-estado", "rechazado");
  assert.deepEqual(idsDe(raiz), [id("28043", 0)]);
  // La elección queda en el navegador.
  assert.deepEqual(JSON.parse(almacen.datos[CLAVE_FILTROS_AMBITO]), { tanda: "t1", municipio: "28043", estado: "rechazado" });
  assert.ok(!selector(raiz, "filtro-estado").children.some((o) => o.getAttribute("value") === "en_disputa"));
});

test("H969 CA3: «en disputa» solo se ofrece a quien desempata; el filtro recuerda la elección al volver", async () => {
  const disputa = [{ tramo_id: id("28043", 0), decisiones: [{ revisora: "x", decision: "aprobado", decidido_en: "2026-12-01T09:00:00Z" }] }];
  const { raiz } = await pintar({ extraMis: { "28043": { disputas: disputa } } });
  assert.ok(selector(raiz, "filtro-estado").children.some((o) => o.getAttribute("value") === "en_disputa"));
  elegir(raiz, "filtro-estado", "en_disputa");
  assert.deepEqual(idsDe(raiz), [id("28043", 0)]);
  const almacen = almacenFalso({ [CLAVE_FILTROS_AMBITO]: JSON.stringify({ tanda: "t2", municipio: "", estado: "" }) });
  const otra = await pintar({ almacen });
  assert.deepEqual(idsDe(otra.raiz), [id("28052", 1), id("28052", 0)]);
});

test("H969 CA4: el contador da pendientes de total por tanda y en el ámbito; un municipio sin índice se avisa sin romper", async () => {
  const decisiones = { "28043": [decision("28043", 2, "aprobado"), decision("28043", 0, "aprobado", { vigente: false })] };
  const { raiz, pedir } = await pintar({ decisiones, sin: ["28013"] });
  const porTanda = porClase(raiz, "pc-cola-resumen__estado").filter((n) => n.hasAttribute("data-tanda"));
  assert.ok(textoDe(porTanda[0]).includes("t1: 2 de 3"), textoDe(porTanda[0]));
  assert.ok(textoDe(porTanda[1]).includes("t2: 2 de 2"));
  assert.ok(textoDe(raiz).includes("Total del ámbito: 4 de 5 pendientes"));
  assert.ok(textoDe(raiz).includes("Aranjuez (28013)") && textoDe(raiz).includes("Sin índice desplegado"));
  assert.equal(idsDe(raiz).length, 4);
  // Sin índice no se piden las decisiones de ese municipio.
  assert.ok(!pedir.rutas.some((r) => r.includes("mis-decisiones") && r.endsWith("28013")));
});

test("H969 CA4: sin respuesta de la API de un municipio se avisa y no se inventan estados", async () => {
  const { raiz } = await pintar({ decisiones: { "28052": 503 } });
  assert.ok(textoDe(raiz).includes("No se pudieron leer tus decisiones de Chinchón"));
});

test("H969 CA5: la muestra al azar es determinista por semilla, solo pendientes, y se indica", async () => {
  const decisiones = { "28043": [decision("28043", 2, "aprobado")] };
  const a = await pintar({ busqueda: "?muestra=3&semilla=abc", decisiones });
  const b = await pintar({ busqueda: "?muestra=3&semilla=abc", decisiones });
  assert.equal(idsDe(a.raiz).length, 3);
  assert.deepEqual(idsDe(a.raiz), idsDe(b.raiz));
  assert.ok(!idsDe(a.raiz).includes(id("28043", 2)));
  assert.ok(textoDe(a.raiz).includes("Muestra de 3") && textoDe(a.raiz).includes("abc"));
  // Sin semilla se genera una y se muestra.
  const c = await pintar({ busqueda: "?muestra=2" });
  assert.equal(c.datos.muestra.semilla, "semilla-generada");
  assert.ok(textoDe(c.raiz).includes("semilla-generada"));
  // Otra semilla da, en general, otra muestra; el generador no depende del orden de entrada.
  const filas = a.datos.filas;
  assert.deepEqual(muestraAlAzar(filas, 3, "abc").map((f) => f.tramo), muestraAlAzar([...filas].reverse(), 3, "abc").map((f) => f.tramo));
  assert.notDeepEqual(
    [...Array(20).keys()].map((k) => muestraAlAzar(filas, 3, `s${k}`).map((f) => f.tramo).join()).filter((x, i, v) => v.indexOf(x) === i).length,
    1,
  );
  assert.equal(muestraAlAzar(filas, 100, "abc").length, filas.filter((f) => f.estado === "pendiente").length);
});

test("H969 CA5: parametrosMuestra ignora una muestra no válida y recorta la semilla", () => {
  assert.equal(parametrosMuestra("?muestra=0"), null);
  assert.equal(parametrosMuestra("?muestra=abc"), null);
  assert.equal(parametrosMuestra("?muestra=5000"), null);
  assert.equal(parametrosMuestra(""), null);
  assert.deepEqual(parametrosMuestra("?muestra=7&semilla=%20x%20", () => "g"), { n: 7, semilla: "x" });
  assert.equal(parametrosMuestra(`?muestra=7&semilla=${"y".repeat(200)}`).semilla.length, 64);
});

test("H969 CA6: se muestra por tanda el recuento propio de aprobados y rechazados, solo decisiones propias vigentes", async () => {
  const decisiones = {
    "28043": [decision("28043", 0, "aprobado"), decision("28043", 1, "rechazado"), decision("28043", 2, "aprobado", { vigente: false })],
    "28052": [decision("28052", 0, "rechazado")],
  };
  const { raiz, datos } = await pintar({ decisiones });
  const precision = porClase(raiz, "pc-cola-resumen__estado").filter((n) => n.hasAttribute("data-tanda")).slice(2).map(textoDe);
  assert.deepEqual(precision, ["t1: 1 aprobados, 1 rechazados", "t2: 0 aprobados, 1 rechazados"]);
  assert.deepEqual(precisionPorTanda(datos.filas, TANDAS), [
    { tanda: "t1", aprobados: 1, rechazados: 1 },
    { tanda: "t2", aprobados: 0, rechazados: 1 },
  ]);
  assert.deepEqual(contadorPorTanda(datos.filas, TANDAS).total, { pendientes: 4, total: 7 });
});

test("H969 CA7: el enlace a la ficha es el de siempre y la lista conserva los filtros al volver", async () => {
  const almacen = almacenFalso();
  const { raiz } = await pintar({ almacen });
  elegir(raiz, "filtro-estado", "");
  elegir(raiz, "filtro-municipio", "28013");
  const [primera] = filasDe(raiz);
  assert.equal(porEtiqueta(primera, "a")[0].getAttribute("href"), enlaceFichaIndicio("28013", id("28013", 0)));
  const vuelta = await pintar({ almacen });
  assert.equal(selector(vuelta.raiz, "filtro-municipio").value, "28013");
  assert.equal(selector(vuelta.raiz, "filtro-estado").value, "");
  assert.deepEqual(idsDe(vuelta.raiz), [id("28013", 0), id("28013", 1)]);
});

test("H969 CA8: la cola por municipio sigue igual y el módulo nuevo es puro; las tandas salen de ambito.json", async () => {
  const documento = documentoFalso();
  const pedir = pedirDe();
  const resultados = await arrancarInicioIndicios({ documento, pedir, municipios: ["28043"] });
  assert.equal(resultados[0].modelo.filas.length, 3);
  assert.equal((await cargarColaIndiciosMunicipio(pedir, "28043")).modelo.filas.length, 3);
  assert.deepEqual(
    AMBITO_TANDAS.flatMap((t) => t.municipios.map((m) => [m.ine, m.nombre])),
    MUNICIPIOS_AMBITO.map((m) => [m.ine, m.nombre]),
  );
  assert.deepEqual(MUNICIPIOS_INDICIOS, MUNICIPIOS_AMBITO.map((m) => m.ine));
  assert.equal(AMBITO_TANDAS[0].tanda, "piloto");
  const { filas } = filasDelAmbito(TANDAS, []);
  assert.deepEqual(filas, []);
  assert.deepEqual(filtrar([{ tanda: "a", municipio: "1", estado: "pendiente" }], { tanda: "b" }), []);
  const veto = /\b(fraude|ilegal|delito|culpable|propietari[oa]s?)\b/i;
  for (const t of Object.values(TEXTOS_COLA_AMBITO)) assert.ok(!veto.test(t), t);
});
