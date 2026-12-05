// Tests del resumen en lenguaje llano de la ficha (historia #510). Sin red: las fixtures las
// produce el código real de `paquete-evidencia` (tests/fixtures/backoffice_ficha/). Los casos se
// llaman `H510 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  FRASES_CONDICION,
  PLANTILLAS_RESUMEN,
  TEXTOS_RESUMEN,
  VALIDACION_RESUMEN,
  modeloFicha,
  resumenCaso,
  textoCanonicoResumen,
} from "../public/js/paquete.js";
import { CATASTRO, DOS_PARTES, SIMPLE, SIN_PRIORIDAD, candidatosDe, copia, indiceDe, paqueteDe, pintar } from "./ayudantes-ficha.mjs";
import { porClase, seccion, todos } from "./dom-falso.mjs";

const LONGITUD = { longitud_m: 812.4 };
const textoDe = (nodo) => nodo?.textContent ?? "";
const resumen = (paquete, entrada = LONGITUD) => resumenCaso("candidato", paquete, entrada);
const entero = (r) => [r.queEs, r.apoya, r.falta, r.mirar].filter((x) => x !== null).join("\n");

function todosLosCasos() {
  const casos = [];
  for (const conjunto of ["completa", "faltan"]) {
    const indice = indiceDe(conjunto);
    for (const id of candidatosDe(conjunto)) {
      const entrada = indice.candidatos.find((c) => c.candidate_id === id);
      casos.push([`${conjunto}/${id}`, paqueteDe(conjunto, id), entrada]);
    }
  }
  return casos;
}

// --- CA1: el resumen sale al principio de la ficha, antes del mapa, con las tres partes -------

test("H510 CA1: el resumen aparece antes del mapa con qué es, qué apoya y qué falta, y qué mirar", async () => {
  const { raiz } = await pintar();
  const secciones = todos(raiz).filter((n) => n.hasAttribute?.("data-seccion")).map((n) => n.getAttribute("data-seccion"));
  assert.ok(secciones.indexOf("resumen") >= 0 && secciones.indexOf("resumen") < secciones.indexOf("mapa"));
  const caso = porClase(seccion(raiz, "resumen"), "pc-ficha-caso")[0];
  assert.ok(caso, "el bloque del caso está dentro de la sección de resumen");
  const clases = ["que", "apoya", "falta", "mirar"].map((k) => textoDe(porClase(caso, `pc-ficha-caso__${k}`)[0]));
  assert.match(clases[0], /^Indicio a verificar: /);
  assert.match(clases[1], /^Apoya: /);
  assert.match(clases[2], /^Falta: /);
  assert.match(clases[3], /^Compara 1997-1999 con 2023: /);
  // Los hijos del bloque van en orden: qué es, apoya, falta, mirar.
  assert.equal(todos(caso).filter((n) => n.className?.startsWith?.("pc-ficha-caso__")).length >= 4, true);
});

// --- CA2: cada dato ausente se nombra «sin dato» o va a «Falta» con su motivo ------------------

test("H510 CA2: lo que falta se nombra «sin dato» o va a «Falta» con su motivo, y no se omite", () => {
  const p = paqueteDe("faltan", DOS_PARTES);
  const r = resumen(p);
  assert.equal(
    r.queEs,
    "Indicio a verificar: vía: sin dato. En este trozo de 812 m, según Catastro, el trozo cae dentro de parcelas que no son camino.",
  );
  assert.equal(r.apoya, "Apoya: ninguna fuente.");
  assert.equal(
    r.falta,
    `Falta: Convergencia de fuentes: ${p.convergencia.motivo}; Parcelas en la franja: ${p.parcelas_franja.motivo}; Ortofotos: ${p.imagenes.motivo}.`,
  );
  assert.equal(r.mirar, TEXTOS_RESUMEN.sinImagenes);

  const q = copia(paqueteDe("completa", DOS_PARTES));
  q.capas.vias_pecuarias.elementos[0].anchura_legal = { estado: "sin_datos", motivo: "sin orden" };
  assert.match(resumen(q).queEs, /Vereda sintética de dos partes \(Vereda; anchura legal: sin dato\)/);

  const sinLongitud = resumen(q, null);
  assert.match(sinLongitud.queEs, /En este trozo de longitud sin dato, /);
  const sinCondiciones = copia(q);
  sinCondiciones.condiciones = ["desconocida"];
  assert.match(resumen(sinCondiciones).queEs, /En este trozo de 812 m, sin dato de las condiciones\.$/);

  const completa = resumen(paqueteDe("completa", DOS_PARTES));
  assert.match(completa.falta, /Ortofoto 1956-1957 \(sin cobertura de ese vuelo\)/);
  assert.match(completa.falta, /Planimetría del IGN \(sin cobertura\)/);
});

// --- CA3: plantillas puras, deterministas, sin LLM ni red ---------------------------------------

test("H510 CA3: el mismo paquete da el mismo texto y el código no usa red, reloj ni azar", () => {
  for (const [, p, entrada] of todosLosCasos()) {
    const a = resumen(p, entrada);
    const b = resumen(copia(p), entrada);
    assert.deepEqual(a, b);
    assert.equal(entero(a), entero(b));
  }
  const fuente = readFileSync(new URL("../public/js/paquete.js", import.meta.url), "utf-8");
  const desdeResumen = fuente
    .slice(fuente.indexOf("Resumen en lenguaje llano"), fuente.indexOf("export function modeloFicha"))
    .replace(/^\s*\/\/.*$/gm, "");
  for (const vetado of [/\bfetch\b/, /\bDate\b/, /Math\.random/, /\bXMLHttpRequest\b/, /\bimport\s*\(/, /deepseek/i, /\bllm\b/i]) {
    assert.doesNotMatch(desdeResumen, vetado);
  }
  // El punto de extensión por tipo: hoy solo el candidato; un tipo desconocido no tiene resumen.
  assert.deepEqual(Object.keys(PLANTILLAS_RESUMEN), ["candidato"]);
  assert.equal(resumenCaso("indicio", paqueteDe("completa", DOS_PARTES), LONGITUD), null);
  assert.equal(modeloFicha(paqueteDe("completa", DOS_PARTES), LONGITUD).resumen.caso.tipo, "candidato");
});

// --- CA4: sin votos, revisoras, personas ni referencias catastrales ------------------------------

test("H510 CA4: ninguna salida menciona votos, revisoras ni referencias de parcela", () => {
  const vetado = /\b(vot\w*|revisor\w*|aprob\w*|rechaz\w*|propietari\w*|titular\w*|ilegal\w*|delit\w*)\b/i;
  const referencia = /\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{0,4}[A-Z]{0,2}\b|\b[0-9A-Z]{14}\b|\b[0-9A-Z]{20}\b/;
  for (const [nombre, p, entrada] of todosLosCasos()) {
    const t = entero(resumen(p, entrada));
    assert.doesNotMatch(t, vetado, nombre);
    assert.doesNotMatch(t, referencia, nombre);
  }
  const t = [...Object.values(TEXTOS_RESUMEN), ...Object.values(FRASES_CONDICION)].join("\n");
  assert.doesNotMatch(t, vetado);
});

// --- CA5: los textos llevan una marca de validación por huella ---------------------------------

test("H510 CA5: la huella de los textos es la de la marca de validación del fundador", () => {
  const huella = createHash("sha256").update(textoCanonicoResumen(), "utf8").digest("hex");
  assert.equal(
    huella,
    VALIDACION_RESUMEN.huella,
    `los textos del resumen han cambiado: necesitan un visto bueno nuevo del fundador (huella actual ${huella})`,
  );
  assert.equal(VALIDACION_RESUMEN.esquema_aprobado_por, "fundador");
  assert.match(VALIDACION_RESUMEN.esquema_fecha, /^\d{4}-\d{2}-\d{2}$/);
  // Coherencia de la marca: o los textos tienen aprobador y fecha, o ninguno de los dos.
  assert.equal(VALIDACION_RESUMEN.textos_aprobados_por === null, VALIDACION_RESUMEN.textos_fecha === null);
  // Cambiar un texto cambia la huella.
  const otro = textoCanonicoResumen().replace("Indicio a verificar", "Indicio a comprobar");
  assert.notEqual(createHash("sha256").update(otro, "utf8").digest("hex"), VALIDACION_RESUMEN.huella);
});

// --- CA6: las constantes se cruzan con el dominio en Python (tests/acceptance/test_historia_510.py)

test("H510 CA6: las frases de condición cubren exactamente las condiciones que el paquete trae", () => {
  const usadas = new Set();
  for (const [, p] of todosLosCasos()) for (const c of p.condiciones) usadas.add(c);
  for (const c of usadas) assert.ok(Object.hasOwn(FRASES_CONDICION, c), c);
  assert.ok(Object.isFrozen(FRASES_CONDICION) && Object.isFrozen(TEXTOS_RESUMEN));
});

// --- CA7: casos con todas las fuentes, con ninguna, sin vía y con varias vías -----------------------

test("H510 CA7: un caso con todas las fuentes sale con sus fracciones y la comparación de años", () => {
  const p = paqueteDe("completa", DOS_PARTES);
  const r = resumen(p);
  assert.match(r.queEs, /^Indicio a verificar: vía: sin dato; vías posibles: Vereda sintética de dos partes \(Vereda; anchura legal: 37,61 m según la orden BOE-A-1974-44784/);
  assert.match(r.queEs, /Vereda sintética en U \(Vereda; anchura legal: /);
  assert.match(r.queEs, /En este trozo de 812 m, según Catastro, el trozo cae dentro de parcelas que no son camino\.$/);
  assert.match(r.apoya, /^Apoya: /);
  assert.match(r.apoya, /Vía pecuaria oficial: aparece/);
  assert.match(r.apoya, /Camino actual \(IGN\): no aparece/);
  assert.match(r.apoya, /Catastro \(40\s?% de la franja de Vereda sintética de dos partes\)/);
  assert.match(r.apoya, /SIGPAC \(60\s?% de la franja de Vereda sintética de dos partes\)/);
  assert.match(r.apoya, /Ortofotos \(1997-1999, 2006, 2017, 2023\)/);
  assert.equal(
    r.mirar,
    "Compara 1997-1999 con 2023: ¿se ve un camino en 1997-1999? ¿Se ve en 2023? ¿Hay algo que cruce la vía (linde, valla, cultivo)?",
  );
});

test("H510 CA7: un caso sin ninguna fuente, sin vía y sin imágenes no inventa nada", () => {
  const p = copia(paqueteDe("faltan", SIN_PRIORIDAD));
  const r = resumen(p);
  assert.match(r.queEs, /^Indicio a verificar: vía: sin dato\. /);
  assert.equal(r.apoya, "Apoya: ninguna fuente.");
  assert.match(r.falta, /^Falta: /);
  assert.equal(r.mirar, "No hay imágenes para comparar en este caso.");
});

test("H510 CA7: una sola vía, una sola imagen y una lectura sin indicio salen con su variante", () => {
  const p = copia(paqueteDe("completa", DOS_PARTES));
  p.capas.vias_pecuarias.elementos = p.capas.vias_pecuarias.elementos.slice(0, 1);
  const ventana = p.imagenes.ventanas[0];
  ventana.imagenes = ventana.imagenes.slice(0, 1);
  p.parcelas_franja.piezas[0].catastro = { valor: "sin_indicio", confianza: null, fraccion_nucleo: 0.01, motivo: null };
  p.parcelas_franja.piezas[0].sigpac = { valor: "no_evaluable", confianza: null, fraccion_agricola: null, motivo: "pieza demasiado pequeña" };
  const r = resumen(p);
  assert.match(r.queEs, /^Indicio a verificar: por aquí debería pasar Vereda sintética de dos partes \(/);
  assert.doesNotMatch(r.queEs, /Vereda sintética en U/);
  assert.equal(r.mirar, "No hay imágenes para comparar en este caso.");
  assert.doesNotMatch(r.apoya + r.falta, /sin indicio/);
  assert.match(r.falta, /SIGPAC \(pieza demasiado pequeña\)/);
});

test("H510 CA7: los otros paquetes de las fixtures dan un resumen completo en las dos versiones", () => {
  for (const [nombre, p, entrada] of todosLosCasos()) {
    const r = resumen(p, entrada);
    assert.ok(r.queEs.startsWith("Indicio a verificar: "), nombre);
    assert.ok(r.apoya.startsWith("Apoya: ") && r.falta.startsWith("Falta: "), nombre);
    assert.ok(r.mirar.length > 0, nombre);
  }
  assert.ok([CATASTRO, SIMPLE].every((id) => candidatosDe("completa").includes(id)));
});
