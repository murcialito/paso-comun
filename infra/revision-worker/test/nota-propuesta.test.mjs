// Texto de nota propuesto en «Tu decisión» de la ficha de un tramo (historia #840, ADR 0158). DOM
// falso, sin red: los paquetes son las fixtures regeneradas por el código real de
// `paquete-evidencia` (tests/fixtures/backoffice_ficha/).

import assert from "node:assert/strict";
import { test } from "node:test";

import { TEXTOS, TEXTOS_NAVEGACION } from "../public/js/config.js";
import { MAX_NOTA } from "../public/js/decision.js";
import { crearControlDecision } from "../public/js/pagina-decision.js";
import { CLAVES_OPCIONALES_PAQUETE, notaPropuesta, validarPaquete } from "../public/js/paquete.js";
import { crearVistaDecision } from "../public/js/vista-decision.js";
import { notaProblema } from "../src/decisiones.js";
import { candidatosDe, copia, INE, paqueteDe, pintar, SIMPLE } from "./ayudantes-ficha.mjs";
import { documentoFalso, porEtiqueta, todos } from "./dom-falso.mjs";

const HUELLA = "a".repeat(64);
const RUTA_PAQUETE = (id) => `/paquetes/${INE}/${id}.json`;
const NOTAS = { aprobado: "Se mantiene como indicio a verificar (tramo de 90 m).", rechazado: "Va por carretera: el 80 % del tramo." };

function montar({ notas = NOTAS, decisiones } = {}) {
  const documento = documentoFalso();
  const vista = crearVistaDecision(documento, TEXTOS, decisiones, {
    nav: TEXTOS_NAVEGACION,
    notasPropuestas: notas,
    motivosRapidos: Object.keys(TEXTOS_NAVEGACION.motivos_rapidos),
  });
  let foco = null;
  for (const id of ["aprobado", "rechazado"]) {
    vista.botones[id].focus = () => {
      foco = id;
    };
  }
  const peticiones = [];
  const pedir = async (ruta, init) => {
    peticiones.push({ ruta, init });
    return { status: 201, json: async () => ({ decidido_en: "2026-12-22T10:00:00Z" }) };
  };
  const mis = { propias: new Map(), cerrados: new Set(), disputas: new Map() };
  const control = crearControlDecision({ vista, pedir, municipio: INE, candidato: "c1", huella: HUELLA, mis, coleccion: { calificable: "rechazado" } });
  return { vista, control, peticiones, foco: () => foco };
}

const pulsar = (m, id) => m.vista.botonesPropuesta[id].disparar("click");
const grupoDe = (raiz) => todos(raiz).find((n) => n.tagName === "fieldset" && n.getAttribute?.("data-notas-propuestas") !== null);
const aviso = (raiz) => porEtiqueta(raiz, "p").find((n) => n.getAttribute("role") === "alert");

async function sinErroresDeConsola(fn) {
  const original = console.error;
  const errores = [];
  console.error = (...args) => errores.push(args);
  try {
    return { resultado: await fn(), errores };
  } finally {
    console.error = original;
  }
}

test("H840 CA6: un paquete antiguo sin nota_propuesta abre la ficha sin controles nuevos ni errores", async () => {
  const p = copia(paqueteDe("completa", SIMPLE));
  delete p.nota_propuesta;
  const { resultado, errores } = await sinErroresDeConsola(() => pintar({ id: SIMPLE, respuestas: { [RUTA_PAQUETE(SIMPLE)]: p } }));
  assert.equal(resultado.resultado.estado, "ficha");
  assert.equal(grupoDe(resultado.raiz), undefined);
  assert.deepEqual(resultado.resultado.vistaDecision.botonesPropuesta, {});
  assert.equal(notaPropuesta(p), null);
  assert.deepEqual(errores, []);
});

test("H840 CA6: un bloque mal formado se ignora en silencio", async () => {
  const base = paqueteDe("completa", SIMPLE);
  const malos = [
    "texto",
    null,
    [],
    { ...base.nota_propuesta, metodo: "nota_propuesta@9" },
    { ...base.nota_propuesta, aprobado: "" },
    { ...base.nota_propuesta, rechazado: 5 },
    { ...base.nota_propuesta, rechazado: "x".repeat(MAX_NOTA + 1) },
  ];
  for (const malo of malos) {
    const p = copia(base);
    p.nota_propuesta = malo;
    assert.equal(notaPropuesta(p), null);
    const { resultado, errores } = await sinErroresDeConsola(() => pintar({ id: SIMPLE, respuestas: { [RUTA_PAQUETE(SIMPLE)]: p } }));
    assert.equal(resultado.resultado.estado, "ficha");
    assert.equal(grupoDe(resultado.raiz), undefined);
    assert.deepEqual(errores, []);
  }
});

test("H840 CA7: con nota_propuesta la ficha muestra los dos botones antes de los motivos rápidos", async () => {
  const { raiz, resultado } = await pintar({ id: SIMPLE });
  const grupo = grupoDe(raiz);
  assert.ok(grupo, "hay fieldset de texto propuesto");
  assert.equal(grupo.children[0].tagName, "legend");
  assert.equal(grupo.children[0].textContent, "Texto propuesto");
  const { botonesPropuesta } = resultado.vistaDecision;
  assert.deepEqual(Object.keys(botonesPropuesta), ["aprobado", "rechazado"]);
  assert.equal(botonesPropuesta.aprobado.textContent, "Texto propuesto: aprobar");
  assert.equal(botonesPropuesta.rechazado.textContent, "Texto propuesto: rechazar");
  for (const b of Object.values(botonesPropuesta)) assert.equal(b.getAttribute("type"), "button");
  const formulario = todos(raiz).find((n) => n.className === "pc-decision__formulario");
  const hijos = formulario.children;
  const motivos = hijos.findIndex((n) => n.getAttribute?.("data-motivos-rapidos") !== null);
  assert.ok(hijos.indexOf(grupo) < motivos);
});

test("H840 CA7: el botón rellena la caja vacía con el texto del paquete y no envía nada", async () => {
  const { resultado, pedir } = await pintar({ id: SIMPLE });
  const vista = resultado.vistaDecision;
  const antes = pedir.llamadas.length;
  const textos = paqueteDe("completa", SIMPLE).nota_propuesta;
  vista.botonesPropuesta.rechazado.disparar("click");
  assert.equal(vista.leerNota(), textos.rechazado);
  vista.botonesPropuesta.aprobado.disparar("click");
  assert.equal(vista.leerNota(), textos.aprobado);
  assert.equal(pedir.llamadas.length, antes);
});

test("H840 CA7: sustituye un texto propuesto o un motivo sin tocar y añade en línea nueva a un texto propio", () => {
  const m = montar();
  pulsar(m, "aprobado");
  assert.equal(m.vista.leerNota(), NOTAS.aprobado);
  assert.equal(m.foco(), "aprobado");
  pulsar(m, "rechazado");
  assert.equal(m.vista.leerNota(), NOTAS.rechazado);
  assert.equal(m.foco(), "rechazado");
  m.vista.botonesMotivo.transitable.disparar("click");
  assert.equal(m.vista.leerNota(), "Transitable");
  pulsar(m, "rechazado");
  assert.equal(m.vista.leerNota(), NOTAS.rechazado);
  m.vista.ponerNota("Lo vi en campo.");
  pulsar(m, "rechazado");
  assert.equal(m.vista.leerNota(), `Lo vi en campo.\n${NOTAS.rechazado}`);
  assert.equal(m.peticiones.length, 0);
});

test("H840 CA7: si pasaría de 500 la nota no cambia y avisa", () => {
  const m = montar();
  const larga = "a".repeat(MAX_NOTA - 5);
  m.vista.ponerNota(larga);
  pulsar(m, "rechazado");
  assert.equal(m.vista.leerNota(), larga);
  assert.equal(aviso(m.vista.raiz).textContent, TEXTOS.notaLarga);
  assert.equal(m.peticiones.length, 0);
});

test("H840 CA7: los botones de propuesta se desactivan al enviar y confirmar sigue siendo Rechazar", async () => {
  const m = montar();
  m.vista.actualizar({ propia: null, cerrado: false, disputa: null, enviando: true, mensaje: null, motivo: null });
  for (const b of Object.values(m.vista.botonesPropuesta)) assert.equal(b.hasAttribute("disabled"), true);
  m.vista.actualizar({ propia: null, cerrado: false, disputa: null, enviando: false, mensaje: null, motivo: null });
  pulsar(m, "rechazado");
  await m.control.decidir("rechazado");
  assert.equal(m.peticiones.length, 1);
  assert.equal(JSON.parse(m.peticiones[0].init.body).nota, NOTAS.rechazado);
});

test("H840 CA8: el texto depende solo del paquete, es igual con cualquier decisión propia y no pide nada nuevo", async () => {
  const conDecision = {
    esquema: "mis_decisiones@1",
    municipio: INE,
    decisiones: [{ candidate_id: SIMPLE, candidate_sha256: paqueteDe("completa", SIMPLE).candidate_sha256, decision: "aprobado", decidido_en: "2026-12-20T10:00:00Z" }],
  };
  const sin = await pintar({ id: SIMPLE });
  const con = await pintar({ id: SIMPLE, respuestas: { [`/api/mis-decisiones?municipio=${INE}`]: conDecision } });
  for (const r of [sin, con]) {
    const vista = r.resultado.vistaDecision;
    const textos = paqueteDe("completa", SIMPLE).nota_propuesta;
    assert.equal(vista.textoPropuesto("aprobado"), textos.aprobado);
    assert.equal(vista.textoPropuesto("rechazado"), textos.rechazado);
  }
  const rutasSin = sin.pedir.llamadas.filter((r) => !r.startsWith("/api/campo"));
  assert.deepEqual(rutasSin.sort(), [RUTA_PAQUETE(SIMPLE), `/paquetes/${INE}/indice.json`, `/api/mis-decisiones?municipio=${INE}`].sort());
});

test("H840 CA9: la decisión enviada con el texto propuesto sin editar lleva el cuerpo de siempre", async () => {
  const m = montar();
  pulsar(m, "aprobado");
  await m.control.decidir("aprobado");
  const cuerpo = JSON.parse(m.peticiones[0].init.body);
  assert.deepEqual(Object.keys(cuerpo).sort(), ["candidate_id", "candidate_sha256", "decision", "municipio", "nota"]);
  assert.equal(cuerpo.nota, NOTAS.aprobado);
});

test("H840 CA12: validarPaquete acepta el paquete con o sin nota_propuesta y con un bloque mal formado", () => {
  assert.deepEqual([...CLAVES_OPCIONALES_PAQUETE], ["nota_propuesta"]);
  const p = paqueteDe("completa", SIMPLE);
  const ids = { municipio: INE, candidato: SIMPLE };
  assert.ok("nota_propuesta" in p);
  assert.equal(validarPaquete(p, ids).ok, true);
  const sin = copia(p);
  delete sin.nota_propuesta;
  assert.equal(validarPaquete(sin, ids).ok, true);
  const roto = copia(p);
  roto.nota_propuesta = { metodo: 3 };
  assert.equal(validarPaquete(roto, ids).ok, true);
  const otra = copia(p);
  otra.bloque_nuevo = {};
  assert.equal(validarPaquete(otra, ids).ok, false);
});

test("H840 CA13: los textos de las fixtures regeneradas pasan notaProblema del Worker", () => {
  let vistos = 0;
  for (const conjunto of ["completa", "faltan"]) {
    for (const id of candidatosDe(conjunto)) {
      const bloque = paqueteDe(conjunto, id).nota_propuesta;
      assert.equal(bloque.metodo, "nota_propuesta@1");
      for (const clave of ["aprobado", "rechazado", "dudoso"]) {
        assert.equal(notaProblema(bloque[clave]), null, `${conjunto}/${id}/${clave}`);
        vistos += 1;
      }
    }
  }
  assert.ok(vistos >= 12);
});

test("H840 CA3: las etiquetas de los motivos rápidos son los prefijos de las reglas del dominio", () => {
  const { motivos_rapidos: m } = TEXTOS_NAVEGACION;
  assert.equal(m.va_por_carretera, "Va por carretera");
  assert.equal(m.cruce_o_glorieta, "Cruce o glorieta");
  assert.equal(m.artefacto_geometria, "Artefacto de geometría");
});
