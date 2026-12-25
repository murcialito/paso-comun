// Tests de los cruces de cauce en la cola y la ficha de indicios del backoffice (historia #1010,
// hija C de #1006). Sin red: un `cauces.json` sintético (`cruces_cauce_backoffice@1`; la hija B aún no
// lo produce) y el documento falso. Los casos se llaman `H1010 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { filasDelAmbito } from "../public/js/cola-ambito-indicios.js";
import { modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import { rutaCauces, tramosCruceCauce, validarCauces } from "../public/js/cauces.js";
import { CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS_CRUCE_CAUCE } from "../public/js/config.js";
import { arrancarColaAmbitoIndicios, arrancarInicioIndicios } from "../public/js/pagina-cola-indicios.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { arrancarMunicipio } from "../public/js/pagina-municipio.js";
import { MUNICIPIOS_AMBITO } from "./ambito-piloto.mjs";
import { INE, RUTA_MIS, TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D, busquedaDe, copia, indiceDe, mis, pedirFalso, propia } from "./ayudantes-indicios.mjs";
import { documentoFalso, porClase, seccion, todos } from "./dom-falso.mjs";

const RUTA_CAUCES = rutaCauces(RUTA_PAQUETES_INDICIOS, INE);
const SHA = "b".repeat(64);
// Palabras vetadas del proyecto (`BANNED_WORDS` de `domain/public_card.py`) más las de corte.
const VETADAS = ["ilegal", "ilegalidad", "usurpacion", "usurpado", "delito", "invasion", "apropiacion", "propietario", "dueno", "titular", "corte", "cortad"];
const sinTildes = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function caucesDePrueba(ids = [TRAMO_B, TRAMO_C]) {
  const f = (id, i) => ({ tramo_id: id, fraccion: 0.93 - i * 0.1, metros_dentro: 352 - i * 50, longitud_m: 380, cauce: i === 0 ? "Río Jarama" : null });
  return {
    esquema: "cruces_cauce_backoffice@1",
    municipio: INE,
    metodo: "cruce_cauce@1",
    umbrales: { fraccion_minima: 0.5, metros_minimos: 50, validados: false },
    capa: { sha256: SHA, fecha_descarga: "2026-11-29" },
    tramos: ids.map(f),
  };
}

const val = (decisiones) => validarMisDecisionesIndicios(mis({ decisiones }), INE);
const mapa = (ids) => tramosCruceCauce(validarCauces(caucesDePrueba(ids), INE).doc);
const orden = (m) => m.filas.map((f) => f.tramo);
const texto = (n) => n?.textContent ?? "";

async function ficha({ id = TRAMO_B, cauces, activo = true } = {}) {
  const documento = documentoFalso();
  const rs = { [RUTA_MIS]: mis() };
  if (cauces !== undefined) rs[RUTA_CAUCES] = cauces;
  const pedir = pedirFalso(rs);
  await arrancarFichaIndicio({ documento, pedir, busqueda: busquedaDe(id), L: null, caucesActivo: activo });
  return { raiz: documento.elementos.ficha, pedir };
}

async function cola({ cauces, activo = true } = {}) {
  const documento = documentoFalso();
  const rs = { [RUTA_MIS]: mis() };
  if (cauces !== undefined) rs[RUTA_CAUCES] = cauces;
  const pedir = pedirFalso(rs);
  const extra = activo === "defecto" ? {} : { caucesActivo: activo };
  const resultados = await arrancarInicioIndicios({ documento, pedir, municipios: [INE], ...extra });
  return { raiz: documento.elementos.lista, pedir, resultados };
}

// --- CA1: orden en tres grupos --------------------------------------------------------------------

test("H1010 CA1: la cola pone los cruces de cauce antes de los informativos y después del resto", () => {
  const sin = modeloColaIndicios(indiceDe(), val([]), null);
  assert.deepEqual(orden(sin), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  const m = modeloColaIndicios(indiceDe(), val([]), mapa([TRAMO_A, TRAMO_C]));
  assert.deepEqual(orden(m), [TRAMO_B, TRAMO_D, TRAMO_A, TRAMO_C]);
  // `confianza` y `posicion` siguen siendo las del índice.
  const a = m.filas.find((f) => f.tramo === TRAMO_A);
  assert.equal(a.posicion, 1);
  assert.equal(a.confianza, indiceDe().indicios[0].confianza);
  assert.equal(m.conCruceCauce, 2);
  // Un tramo de los dos grupos va con los informativos.
  const inf = { ...propia(TRAMO_A, "aprobado"), calificativos: ["desplazado_transitable"] };
  const dos = modeloColaIndicios(indiceDe(), val([inf]), mapa([TRAMO_A, TRAMO_C]));
  assert.deepEqual(orden(dos), [TRAMO_B, TRAMO_D, TRAMO_C, TRAMO_A]);
});

test("H1010 CA1: la cola del ámbito ordena informativo, cruce de cauce, banda y orden", () => {
  const indice = copia(indiceDe());
  indice.indicios[0].confianza = "alta";
  indice.indicios[1].confianza = "baja";
  indice.indicios[2].confianza = "baja";
  indice.indicios[3].confianza = "media";
  const m = modeloColaIndicios(indice, val([]), mapa([TRAMO_A, TRAMO_C]));
  const tandas = [{ tanda: "t1", estado: "en_revision", municipios: [{ ine: INE, nombre: "Colmenar" }] }];
  const { filas } = filasDelAmbito(tandas, [{ municipio: INE, modelo: m }]);
  // Un `alta` con cruce de cauce va detrás de todos los `baja` y `media` sin él; entre los de
  // cruce de cauce manda la banda (el `baja` C antes que el `alta` A).
  assert.deepEqual(filas.map((f) => f.tramo), [TRAMO_B, TRAMO_D, TRAMO_C, TRAMO_A]);
  assert.ok(filas.every((f) => typeof f.cruceCauce === "boolean"));
});

// --- CA2: rótulo en la cola y sección en la ficha -------------------------------------------------

test("H1010 CA2: la fila lleva el rótulo y la ficha, el motivo, el cauce y los metros", async () => {
  const c = await cola({ cauces: caucesDePrueba() });
  const rotulos = porClase(c.raiz, "pc-cola__cauce");
  assert.equal(rotulos.length, 2);
  assert.ok(rotulos.every((r) => texto(r).includes("Cruce de cauce")));
  const f = await ficha({ id: TRAMO_B, cauces: caucesDePrueba() });
  const s = seccion(f.raiz, "cruce-cauce");
  assert.ok(s, "hay sección");
  const t = texto(s) + todos(s).map(texto).join(" ");
  assert.ok(t.includes("El eje cae dentro del cauce de un río: puede ser un vado o un puente, o el cauce haber cambiado de sitio"));
  assert.ok(t.includes("Río Jarama") && t.includes("352 m") && t.includes("93 %"));
  const sin = await ficha({ id: TRAMO_C, cauces: caucesDePrueba() });
  assert.ok(todos(seccion(sin.raiz, "cruce-cauce")).map(texto).join(" ").includes("cauce sin nombre"));
  // El tramo que no está marcado no lleva sección.
  assert.equal(seccion((await ficha({ id: TRAMO_A, cauces: caucesDePrueba() })).raiz, "cruce-cauce"), null);
});

test("H1010 CA2: ningún texto habla de corte, ilegalidad ni propietarios", () => {
  for (const [clave, valor] of Object.entries(TEXTOS_CRUCE_CAUCE)) {
    const t = sinTildes(valor);
    for (const v of VETADAS) assert.ok(!t.includes(v), `${clave}: ${v}`);
  }
});

// --- CA3: fichero ausente o no válido -------------------------------------------------------------

test("H1010 CA3: sin cauces.json (404) no se reordena y no hay error; con uno no válido, la nota fija", async () => {
  const base = await cola({ activo: false });
  const ausente = await cola({ cauces: 404 });
  assert.equal(JSON.stringify(ausente.resultados[0].modelo.filas.map((f) => f.tramo)), JSON.stringify(base.resultados[0].modelo.filas.map((f) => f.tramo)));
  assert.equal(porClase(ausente.raiz, "pc-cola__cauce").length, 0);
  assert.ok(!todos(ausente.raiz).some((n) => n.getAttribute?.("data-cauces") === "error"));
  const fichaAusente = await ficha({ cauces: 404 });
  assert.equal(seccion(fichaAusente.raiz, "cruce-cauce"), null);
  for (const malo of [{ ...caucesDePrueba(), municipio: "28001" }, { ...caucesDePrueba(), extra: 1 }, "no es json"]) {
    const c = await cola({ cauces: malo });
    assert.deepEqual(orden(c.resultados[0].modelo), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
    const nota = todos(c.raiz).filter((n) => n.getAttribute?.("data-cauces") === "error");
    assert.equal(nota.length, 1);
    assert.equal(texto(nota[0]), "No se pudo leer el fichero de cruces de cauce: la cola va en su orden de siempre");
    assert.equal(seccion((await ficha({ cauces: malo })).raiz, "cruce-cauce"), null);
  }
});

test("H1010 CA3: la cola del ámbito pinta la nota fija con un fichero no válido", async () => {
  const documento = documentoFalso();
  const pedir = pedirFalso({ [RUTA_MIS]: mis(), [RUTA_CAUCES]: { esquema: "otro" } });
  const tandas = [{ tanda: "t1", estado: "en_revision", municipios: [{ ine: INE, nombre: "Colmenar" }] }];
  const r = await arrancarColaAmbitoIndicios({ documento, pedir, tandas, caucesActivo: true });
  assert.equal(r.caucesError, true);
  assert.ok(todos(documento.elementos.lista).some((n) => n.getAttribute?.("data-cauces") === "error"));
});

// --- CA4: apagado, nada cambia --------------------------------------------------------------------

test("H1010 CA4: con el interruptor apagado no se pide cauces.json y el HTML es el de siempre", async () => {
  const arbol = (n) => JSON.stringify((function v(x) { return { t: x.tagName, c: x.className, x: x.texto, a: x.atributos, h: x.children.map(v) }; })(n));
  const apagada = await cola({ cauces: caucesDePrueba(), activo: false });
  const porDefecto = await cola({ cauces: caucesDePrueba(), activo: "defecto" });
  const encendida = await cola({ cauces: caucesDePrueba(), activo: CONFIG.cauces.activo });
  assert.ok(!apagada.pedir.rutas().includes(RUTA_CAUCES));
  // Sin argumento manda `CONFIG.cauces.activo` (#1011: encendido con la marca del fundador).
  assert.equal(porDefecto.pedir.rutas().includes(RUTA_CAUCES), CONFIG.cauces.activo);
  assert.equal(arbol(encendida.raiz), arbol(porDefecto.raiz));
  assert.deepEqual(orden(apagada.resultados[0].modelo), [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  assert.equal(porClase(apagada.raiz, "pc-cola__cauce").length, 0);
  const f = await ficha({ cauces: caucesDePrueba(), activo: false });
  assert.ok(!f.pedir.rutas().includes(RUTA_CAUCES));
  assert.equal(seccion(f.raiz, "cruce-cauce"), null);
  // Encendido pero ausente, el HTML de la cola es el mismo que apagado.
  assert.equal(arbol((await cola({ cauces: 404 })).raiz), arbol(apagada.raiz));
});

// --- CA5: los textos y el interruptor -------------------------------------------------------------

test("H1010 CA5: los textos del Worker tienen todas las claves y el interruptor va encendido con la marca del fundador", () => {
  assert.deepEqual(Object.keys(TEXTOS_CRUCE_CAUCE).sort(), ["cauce_sin_nombre", "error_cola", "metros", "motivo", "rotulo_cola", "titulo"]);
  assert.ok(TEXTOS_CRUCE_CAUCE.metros.includes("{metros}") && TEXTOS_CRUCE_CAUCE.metros.includes("{porcentaje}"));
  // Encendido con la marca del fundador (2026-12-25); el test de Python exige que vayan a la par.
  assert.equal(CONFIG.cauces.activo, true);
});

// --- CA6: validación ------------------------------------------------------------------------------

test("H1010 CA6: validarCauces rechaza cada violación de la lista blanca y acepta la fixture", () => {
  assert.equal(validarCauces(caucesDePrueba(), INE).ok, true);
  assert.equal(validarCauces(caucesDePrueba([TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]), INE).ok, true);
  const malo = (cambio) => {
    const d = caucesDePrueba();
    cambio(d);
    return validarCauces(d, INE).ok;
  };
  const casos = {
    "esquema": (d) => { d.esquema = "cruces_cauce_backoffice@2"; },
    "municipio de otro": (d) => { d.municipio = "28001"; },
    "metodo": (d) => { d.metodo = ""; },
    "clave de más": (d) => { d.otra = 1; },
    "clave de menos": (d) => { delete d.capa; },
    "umbrales de más": (d) => { d.umbrales.x = 1; },
    "umbrales validados": (d) => { d.umbrales.validados = "no"; },
    "umbrales fraccion": (d) => { d.umbrales.fraccion_minima = "0.5"; },
    "capa sha": (d) => { d.capa.sha256 = "abc"; },
    "capa fecha": (d) => { d.capa.fecha_descarga = "ayer"; },
    "tramos vacío": (d) => { d.tramos = []; },
    "tramos no lista": (d) => { d.tramos = {}; },
    "tramo repetido": (d) => { d.tramos.push({ ...d.tramos[0] }); },
    "tramo_id": (d) => { d.tramos[0].tramo_id = "xyz"; },
    "fraccion mayor que 1": (d) => { d.tramos[0].fraccion = 1.01; },
    "fraccion negativa": (d) => { d.tramos[0].fraccion = -0.1; },
    "fraccion con 3 decimales": (d) => { d.tramos[0].fraccion = 0.123; },
    "metros_dentro no entero": (d) => { d.tramos[0].metros_dentro = 10.5; },
    "metros_dentro negativo": (d) => { d.tramos[0].metros_dentro = -1; },
    "longitud_m no entero": (d) => { d.tramos[0].longitud_m = "380"; },
    "metros_dentro mayor que longitud": (d) => { d.tramos[0].metros_dentro = 400; },
    "cauce vacío": (d) => { d.tramos[0].cauce = ""; },
    "cauce largo": (d) => { d.tramos[0].cauce = "x".repeat(121); },
    "cauce no texto": (d) => { d.tramos[0].cauce = 3; },
    "tramo con clave de más": (d) => { d.tramos[0].extra = 1; },
  };
  for (const [nombre, cambio] of Object.entries(casos)) assert.equal(malo(cambio), false, nombre);
  assert.equal(validarCauces(null, INE).ok, false);
  assert.equal(validarCauces([], INE).ok, false);
});

// --- #1011: la página del municipio también pide, ordena y rotula --------------------------------

test("H1011 CA9: la página del municipio pide cauces.json y rotula los cruces de cauce de su cola", async () => {
  const misCandidatos = { esquema: "mis_decisiones@1", municipio: INE, decisiones: [], cerrados: [] };
  const rutas = { [RUTA_MIS]: mis(), [`/api/mis-decisiones?municipio=${INE}`]: misCandidatos, [RUTA_CAUCES]: caucesDePrueba() };
  const encendida = documentoFalso(["municipio"]);
  const pedir = pedirFalso(rutas);
  await arrancarMunicipio({ documento: encendida, pedir, municipios: MUNICIPIOS_AMBITO, busqueda: `?ine=${INE}`, L: null, crucesActivo: false, caucesActivo: true });
  assert.ok(pedir.rutas().includes(RUTA_CAUCES));
  assert.ok(porClase(encendida.elementos.municipio, "pc-cola__cauce").length >= 1);
  const apagada = documentoFalso(["municipio"]);
  const pedirApagada = pedirFalso(rutas);
  await arrancarMunicipio({ documento: apagada, pedir: pedirApagada, municipios: MUNICIPIOS_AMBITO, busqueda: `?ine=${INE}`, L: null, crucesActivo: false, caucesActivo: false });
  assert.ok(!pedirApagada.rutas().includes(RUTA_CAUCES));
  assert.equal(porClase(apagada.elementos.municipio, "pc-cola__cauce").length, 0);
});
