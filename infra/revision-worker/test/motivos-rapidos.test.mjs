// Motivos rápidos de rechazo de «Tu decisión» (historia #848). DOM falso, sin red.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { MOTIVOS_RAPIDOS, TEXTOS, TEXTOS_NAVEGACION } from "../public/js/config.js";
import { MAX_NOTA, notaConMotivo } from "../public/js/decision.js";
import { crearControlDecision } from "../public/js/pagina-decision.js";
import { crearVistaDecision } from "../public/js/vista-decision.js";
import { notaProblema } from "../src/decisiones.js";
import { documentoFalso, porEtiqueta, todos } from "./dom-falso.mjs";

const HUELLA = "a".repeat(64);
const TEXTO = (id) => TEXTOS_NAVEGACION.motivos_rapidos[id];

function montar({ decisiones, motivos = MOTIVOS_RAPIDOS, respuesta = null, cerrado = false } = {}) {
  const documento = documentoFalso();
  const vista = crearVistaDecision(documento, TEXTOS, decisiones, { nav: TEXTOS_NAVEGACION, motivosRapidos: motivos });
  let foco = null;
  const boton = vista.botones.rechazado;
  boton.focus = () => {
    foco = boton;
  };
  const peticiones = [];
  const pedir = async (ruta, init) => {
    peticiones.push({ ruta, init });
    return respuesta ?? { status: 201, json: async () => ({ decidido_en: "2026-12-21T10:00:00Z" }) };
  };
  const mis = { propias: new Map(), cerrados: new Set(cerrado ? ["c1"] : []), disputas: new Map() };
  const control = crearControlDecision({ vista, pedir, municipio: "28043", candidato: "c1", huella: HUELLA, mis });
  return { vista, control, peticiones, foco: () => foco, documento };
}

const pulsar = (m, id) => m.vista.botonesMotivo[id].disparar("click");

test("H848 CA1: «Tu decisión» muestra el grupo de motivos rápidos con un botón por motivo", () => {
  for (const decisiones of [undefined, ["aprobado", "rechazado"]]) {
    const { vista } = montar({ decisiones });
    const grupo = todos(vista.raiz).find((n) => n.getAttribute?.("data-motivos-rapidos") !== null && n.tagName === "fieldset");
    assert.ok(grupo, "hay fieldset");
    assert.equal(grupo.children[0].tagName, "legend");
    assert.equal(grupo.children[0].textContent, "Motivos rápidos de rechazo");
    assert.deepEqual(Object.keys(vista.botonesMotivo), [...MOTIVOS_RAPIDOS]);
    for (const id of MOTIVOS_RAPIDOS) assert.equal(vista.botonesMotivo[id].textContent, TEXTO(id));
  }
  assert.deepEqual([...MOTIVOS_RAPIDOS], ["transitable", "va_por_carretera", "cruce_o_glorieta", "artefacto_geometria"]);
});

test("H848 CA2: con la nota vacía el motivo la rellena, actualiza el contador, da el foco a Rechazar y no envía", () => {
  const m = montar();
  pulsar(m, "transitable");
  assert.equal(m.vista.leerNota(), "Transitable");
  const contador = todos(m.vista.raiz).find((n) => n.getAttribute?.("id") === "decision-contador");
  assert.equal(contador.textContent, TEXTOS.notaContador.replace("{n}", "11"));
  assert.equal(m.foco(), m.vista.botones.rechazado);
  assert.equal(m.peticiones.length, 0);
});

test("H848 CA3: sustituye la nota vacía u otro motivo y añade en línea nueva a un texto propio", () => {
  const m = montar();
  pulsar(m, "transitable");
  pulsar(m, "va_por_carretera");
  assert.equal(m.vista.leerNota(), "Va por carretera");
  m.vista.ponerNota("Lo vi en campo.");
  pulsar(m, "cruce_o_glorieta");
  assert.equal(m.vista.leerNota(), "Lo vi en campo.\nCruce o glorieta");
  assert.equal(notaConMotivo("  ", "X", ["Y"]), "X");
});

test("H848 CA4: si el motivo haría pasar de 500 la nota no cambia y sale el aviso de nota larga", () => {
  const m = montar();
  const larga = "a".repeat(MAX_NOTA - 3);
  m.vista.ponerNota(larga);
  pulsar(m, "transitable");
  assert.equal(m.vista.leerNota(), larga);
  const aviso = porEtiqueta(m.vista.raiz, "p").find((n) => n.getAttribute("role") === "alert");
  assert.equal(aviso.textContent, TEXTOS.notaLarga);
  assert.equal(notaConMotivo(larga, "Transitable", []), null);
  assert.equal(m.peticiones.length, 0);
});

test("H848 CA5: con un motivo puesto, Rechazar envía rechazado con esa nota por el flujo de siempre", async () => {
  const m = montar();
  pulsar(m, "transitable");
  await m.control.decidir("rechazado");
  assert.equal(m.peticiones.length, 1);
  assert.equal(m.peticiones[0].ruta, "/api/decisiones");
  const cuerpo = JSON.parse(m.peticiones[0].init.body);
  assert.equal(cuerpo.decision, "rechazado");
  assert.equal(cuerpo.nota, "Transitable");
  assert.deepEqual(Object.keys(cuerpo).sort(), ["candidate_id", "candidate_sha256", "decision", "municipio", "nota"]);
});

test("H848 CA6: los motivos no pulsan Aprobar ni Dudoso y ninguno incumple las reglas de nota del Worker", async () => {
  const m = montar();
  for (const id of MOTIVOS_RAPIDOS) {
    pulsar(m, id);
    assert.equal(notaProblema(TEXTO(id)), null, id);
  }
  assert.equal(m.peticiones.length, 0);
  for (const b of [m.vista.botones.aprobado, m.vista.botones.dudoso]) assert.equal(b.hasAttribute("disabled"), false);
  assert.equal(m.vista.leerCalificativos().length, 0);
});

test("H848 CA7: fieldset con legend, botones type=button con --tap y deshabilitados al enviar", () => {
  const m = montar();
  for (const b of Object.values(m.vista.botonesMotivo)) {
    assert.equal(b.tagName, "button");
    assert.equal(b.getAttribute("type"), "button");
  }
  m.vista.actualizar({ propia: null, cerrado: false, disputa: null, enviando: true, mensaje: null, motivo: null });
  for (const b of Object.values(m.vista.botonesMotivo)) assert.equal(b.hasAttribute("disabled"), true);
  m.vista.actualizar({ propia: null, cerrado: false, disputa: null, enviando: false, mensaje: null, motivo: null });
  for (const b of Object.values(m.vista.botonesMotivo)) assert.equal(b.hasAttribute("disabled"), false);
  const css = readFileSync(new URL("../public/css/ficha.css", import.meta.url), "utf8");
  assert.match(css, /\.pc-boton \{[^}]*min-height: var\(--tap\)/s);
});

test("H848 CA8: con la decisión cerrada el grupo queda dentro del formulario oculto", () => {
  const m = montar({ cerrado: true });
  const formulario = todos(m.vista.raiz).find((n) => n.className === "pc-decision__formulario");
  assert.equal(formulario.hasAttribute("hidden"), true);
  assert.ok(todos(formulario).includes(m.vista.botonesMotivo.transitable));
});
