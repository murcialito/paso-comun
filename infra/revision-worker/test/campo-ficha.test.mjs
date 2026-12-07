// Tests de la sección «Comprobación de campo» de las fichas (historia #657, ADR 0123 §5). Sin red:
// el `pedir` falso sirve las fixtures de #394 y #567 más una API simulada de `/api/campo/…`, con el
// documento falso. Los casos se llaman `H657 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  claveDeErrorCampo,
  comprobadoEn,
  desfaseTexto,
  fechaDeHoy,
  leerFotos,
  prepararComprobacion,
  validarMisRegistrosCampo,
} from "../public/js/campo.js";
import { CONFIG, TEXTOS_CAMPO } from "../public/js/config.js";
import { arrancarFicha } from "../public/js/pagina-ficha.js";
import { arrancarFichaIndicio } from "../public/js/pagina-ficha-indicio.js";
import { DOS_PARTES, INE, busquedaDe, paqueteDe, pedirFalso } from "./ayudantes-ficha.mjs";
import * as ind from "./ayudantes-indicios.mjs";
import { documentoFalso, seccion, todos } from "./dom-falso.mjs";

const RUTA_MIS_CAMPO = `/api/campo/mis-registros?municipio=${INE}`;
const RUTA_CAMPO = "/api/campo/registros";
const AHORA = () => new Date(2027, 0, 14, 9, 30, 0);
const HOY = "2027-01-14";
const HUELLA_CAND = paqueteDe("completa", DOS_PARTES).candidate_sha256;
const HUELLA_TRAMO = ind.huellaDe(ind.TRAMO_A);
const textoDe = (n) => n?.textContent ?? "";
const esperado = (dia) => {
  const [a, m, d] = dia.split("-").map(Number);
  return `${dia}T12:00:00${desfaseTexto(-new Date(a, m - 1, d, 12, 0, 0).getTimezoneOffset())}`;
};

const misCampo = (registros = []) => ({ esquema: "mis_registros_campo@1", municipio: INE, registros });
const registro = (coleccion, id, resultado = "comprobado_en_campo", mes = "2026-12", vigente = true) => ({
  coleccion,
  id,
  resultado,
  mes,
  registrado_en: "2026-12-03T10:00:00Z",
  vigente,
});

// Ficha del candidato con la sección activa y la API simulada (`escribir` responde al POST).
async function fichaCandidato({ campoActivo = true, mis = misCampo(), respuestas = {}, escribir } = {}) {
  const documento = documentoFalso();
  const envios = [];
  const pedir = pedirFalso("completa", {
    [RUTA_MIS_CAMPO]: mis,
    ...(escribir ? { [RUTA_CAMPO]: anotar(envios, escribir) } : {}),
    ...respuestas,
  });
  const resultado = await arrancarFicha({
    documento,
    pedir,
    busqueda: busquedaDe(DOS_PARTES),
    L: null,
    campoActivo,
    ahora: AHORA,
  });
  return { documento, raiz: documento.elementos.ficha, pedir, resultado, envios };
}

async function fichaIndicio({ campoActivo = true, mis = misCampo(), respuestas = {}, escribir } = {}) {
  const documento = documentoFalso();
  const envios = [];
  const pedir = ind.pedirFalso({
    [ind.RUTA_MIS]: ind.mis(),
    [RUTA_MIS_CAMPO]: mis,
    ...(escribir ? { [RUTA_CAMPO]: anotar(envios, escribir) } : {}),
    ...respuestas,
  });
  const resultado = await arrancarFichaIndicio({
    documento,
    pedir,
    busqueda: ind.busquedaDe(ind.TRAMO_A),
    L: null,
    campoActivo,
    ahora: AHORA,
  });
  return { documento, raiz: documento.elementos.ficha, pedir, resultado, envios };
}

// Anota cada POST recibido por la API simulada (el `pedir` del candidato no guarda el cuerpo).
const anotar = (envios, f) => (init) => {
  envios.push({ ruta: RUTA_CAMPO, cuerpo: init.body });
  return f(init);
};
const respuestaJson = (estado, cuerpo) => () => new Response(JSON.stringify(cuerpo), { status: estado });

function rellenar(campo, { resultado = "comprobado_en_campo", fecha, nota, fotos } = {}) {
  const v = campo.vista;
  if (resultado !== null) v.radios[resultado].checked = true;
  if (fecha !== undefined) v.campoFecha.value = fecha;
  if (nota !== undefined) v.campoNota.value = nota;
  if (fotos !== undefined) v.campoFotos.value = fotos;
}

// --- CA1: enviar el cuerpo cerrado y mostrar el resultado o un error fijo ---------------------------

test("H657 CA1: el cuerpo cerrado lleva la fecha a las 12:00:00 con el desfase del navegador", () => {
  assert.equal(desfaseTexto(0), "Z");
  assert.equal(desfaseTexto(60), "+01:00");
  assert.equal(desfaseTexto(120), "+02:00");
  assert.equal(desfaseTexto(-300), "-05:00");
  assert.equal(desfaseTexto(-330), "-05:30");
  assert.equal(comprobadoEn("2027-01-14", 60), "2027-01-14T12:00:00+01:00");
  assert.equal(comprobadoEn("2027-01-14", 0), "2027-01-14T12:00:00Z");
  assert.equal(comprobadoEn("2027-02-30", 60), null);
  assert.equal(comprobadoEn("14/01/2027", 60), null);
  assert.equal(fechaDeHoy(new Date(2027, 0, 4, 23, 59, 59)), "2027-01-04");
  const base = { municipio: INE, coleccion: "candidatos", id: "0000000000000001", huella: "a".repeat(64), minutosAlEste: 60 };
  const completa = prepararComprobacion({ ...base, resultado: "no_comprobable", fecha: "2027-01-14", nota: "  Portillo cerrado.  ", fotos: "uno.jpg\n\n  dos.PNG \r\n" });
  assert.deepEqual(completa, {
    ok: true,
    peticion: {
      municipio: INE,
      coleccion: "candidatos",
      id: "0000000000000001",
      huella: "a".repeat(64),
      resultado: "no_comprobable",
      comprobado_en: "2027-01-14T12:00:00+01:00",
      nota: "Portillo cerrado.",
      fotos: ["uno.jpg", "dos.PNG"],
    },
  });
  const minima = prepararComprobacion({ ...base, resultado: "comprobado_en_campo", fecha: "2027-01-14", nota: "   ", fotos: "" });
  assert.deepEqual(Object.keys(minima.peticion).sort(), ["coleccion", "comprobado_en", "huella", "id", "municipio", "resultado"]);
  assert.deepEqual(leerFotos("a.jpg\n b.png "), ["a.jpg", "b.png"]);
});

test("H657 CA1: antes de enviar se piden resultado, fecha real, nota de 1000 como máximo y hasta 10 nombres de foto válidos", async () => {
  const base = { municipio: INE, coleccion: "candidatos", id: "0000000000000001", huella: "a".repeat(64), minutosAlEste: 0, fecha: "2027-01-14" };
  const motivo = (extra) => prepararComprobacion({ ...base, resultado: "comprobado_en_campo", ...extra }).motivo;
  assert.equal(motivo({ resultado: null }), "falta_resultado");
  assert.equal(motivo({ resultado: "confirmado" }), "falta_resultado");
  assert.equal(motivo({ fecha: "" }), "fecha_no_valida");
  assert.equal(motivo({ fecha: "2027-13-01" }), "fecha_no_valida");
  assert.equal(motivo({ nota: "x".repeat(1001) }), "nota_larga");
  assert.equal(prepararComprobacion({ ...base, resultado: "comprobado_en_campo", nota: "x".repeat(1000) }).ok, true);
  const once = Array.from({ length: 11 }, (_, i) => `f${i}.jpg`).join("\n");
  assert.equal(motivo({ fotos: once }), "fotos_muchas");
  assert.equal(prepararComprobacion({ ...base, resultado: "comprobado_en_campo", fotos: once.split("\n").slice(0, 10).join("\n") }).ok, true);
  for (const malo of ["../x.jpg", "carpeta/x.jpg", "x.gif", ".oculta.jpg", "con espacio.jpg", "x"]) {
    assert.equal(motivo({ fotos: malo }), "fotos_nombre", malo);
  }
  // Ningún motivo sin envío llega a la red.
  const { resultado, pedir, envios } = await fichaCandidato({ escribir: respuestaJson(201, { registro_id: "0".repeat(16) }) });
  const antes = pedir.llamadas.length;
  rellenar(resultado.campo, { resultado: null });
  const r = await resultado.campo.control.guardar();
  assert.deepEqual([r.estado, r.motivo], ["no_enviada", "falta_resultado"]);
  assert.equal(pedir.llamadas.length, antes);
  assert.equal(envios.length, 0);
});

test("H657 CA1: en la ficha del candidato se envía el cuerpo de la API con su huella y se muestra el resultado", async () => {
  const { raiz, envios, resultado } = await fichaCandidato({
    escribir: respuestaJson(201, { registro_id: "0123456789abcdef", registrado_en: "2027-01-14T09:30:00Z" }),
  });
  const campo = resultado.campo;
  assert.equal(campo.vista.leerFecha(), HOY, "fecha por defecto: hoy");
  rellenar(campo, { fecha: "2027-01-13", nota: "Portillo cerrado con alambre.", fotos: "IMG_0001.jpg\nIMG_0002.heic" });
  const r = await campo.control.guardar();
  assert.equal(r.estado, "registrada");
  const [envio] = envios;
  assert.equal(envio.ruta, RUTA_CAMPO);
  assert.deepEqual(JSON.parse(envio.cuerpo), {
    municipio: INE,
    coleccion: "candidatos",
    id: DOS_PARTES,
    huella: HUELLA_CAND,
    resultado: "comprobado_en_campo",
    comprobado_en: esperado("2027-01-13"),
    nota: "Portillo cerrado con alambre.",
    fotos: ["IMG_0001.jpg", "IMG_0002.heic"],
  });
  const texto = textoDe(seccion(raiz, "campo"));
  assert.ok(texto.includes(TEXTOS_CAMPO.registrada + TEXTOS_CAMPO.resultado_comprobado_en_campo));
  assert.ok(texto.includes(`${TEXTOS_CAMPO.propio_vigente}${TEXTOS_CAMPO.resultado_comprobado_en_campo} · 2027-01`));
  assert.ok(!texto.includes("Portillo"), "la nota enviada no se repite en pantalla");
  assert.equal(campo.vista.leerNota(), "", "el formulario queda limpio");
});

test("H657 CA1: en la ficha del indicio la colección es indicios y la huella la del paquete abierto", async () => {
  const { envios, resultado } = await fichaIndicio({ escribir: respuestaJson(201, { registro_id: "0123456789abcdef" }) });
  rellenar(resultado.campo, { resultado: "no_comprobable", fecha: HOY });
  assert.equal((await resultado.campo.control.guardar()).estado, "registrada");
  assert.deepEqual(JSON.parse(envios[0].cuerpo), {
    municipio: INE,
    coleccion: "indicios",
    id: ind.TRAMO_A,
    huella: HUELLA_TRAMO,
    resultado: "no_comprobable",
    comprobado_en: esperado(HOY),
  });
});

test("H657 CA1: cada código de error de la API sale con su texto fijo, sin repetir lo recibido", async () => {
  const casos = [
    [409, "huella_caducada", "error_huella_caducada"],
    [409, "conflicto", "error_conflicto"],
    [422, "nota_no_valida", "error_nota_no_valida"],
    [422, "fotos_no_validas", "error_fotos_no_validas"],
    [422, "fecha_no_valida", "error_fecha_no_valida"],
    [403, "sin_permiso", "error_sin_permiso"],
    [404, "municipio_desconocido", "error_general"],
    [500, "interno", "error_general"],
  ];
  for (const [estado, codigo, clave] of casos) {
    assert.equal(claveDeErrorCampo(estado, codigo), clave);
    const { raiz, resultado } = await fichaCandidato({ escribir: respuestaJson(estado, { error: codigo, detalle: "SECRETO-DEL-SERVIDOR" }) });
    rellenar(resultado.campo, { nota: "NOTA-PROPIA" });
    const r = await resultado.campo.control.guardar();
    assert.deepEqual([r.estado, r.clave], ["error", clave]);
    const texto = textoDe(seccion(raiz, "campo"));
    assert.ok(texto.includes(TEXTOS_CAMPO[clave]), clave);
    assert.ok(!texto.includes("SECRETO-DEL-SERVIDOR") && !texto.includes(codigo), clave);
    assert.ok(!texto.includes("NOTA-PROPIA"), clave);
  }
  // Un 201 sin cuerpo válido no cuenta como registrado.
  const sinCuerpo = await fichaCandidato({ escribir: respuestaJson(201, {}) });
  rellenar(sinCuerpo.resultado.campo);
  assert.equal((await sinCuerpo.resultado.campo.control.guardar()).estado, "error");
  // Error de red.
  const caida = await fichaCandidato({
    escribir: () => {
      throw new Error("sin red");
    },
  });
  rellenar(caida.resultado.campo);
  const r = await caida.resultado.campo.control.guardar();
  assert.deepEqual([r.estado, r.clave], ["error", "error_red"]);
  assert.ok(textoDe(seccion(caida.raiz, "campo")).includes(TEXTOS_CAMPO.error_red));
});

test("H657 CA1: el botón envía una sola vez aunque se pulse dos veces seguidas", async () => {
  let liberar;
  const espera = new Promise((ok) => {
    liberar = ok;
  });
  const { envios, resultado } = await fichaCandidato({
    escribir: async () => {
      await espera;
      return new Response(JSON.stringify({ registro_id: "0123456789abcdef" }), { status: 201 });
    },
  });
  rellenar(resultado.campo);
  resultado.campo.vista.boton.disparar("click");
  resultado.campo.vista.boton.disparar("click");
  await new Promise((ok) => setTimeout(ok, 0));
  assert.ok(resultado.campo.vista.boton.hasAttribute("disabled"));
  liberar();
  await new Promise((ok) => setTimeout(ok, 5));
  assert.equal(envios.length, 1);
  assert.ok(!resultado.campo.vista.boton.hasAttribute("disabled"));
});

// --- CA2: solo lo propio de este elemento, con el aviso de las fotos --------------------------------

test("H657 CA2: muestra solo el último registro propio de este elemento (resultado y mes), nunca nota ni fotos", async () => {
  const mis = misCampo([
    { ...registro("candidatos", DOS_PARTES, "no_comprobable", "2026-11"), nota: "NOTA-GUARDADA", fotos: ["secreta.jpg"], revisora: "otra-persona" },
    registro("candidatos", "ffffffffffffffff", "comprobado_en_campo", "2026-10"),
    registro("indicios", DOS_PARTES, "comprobado_en_campo", "2026-09"),
  ]);
  const { raiz } = await fichaCandidato({ mis });
  const texto = textoDe(seccion(raiz, "campo"));
  assert.ok(texto.includes(`${TEXTOS_CAMPO.propio_vigente}${TEXTOS_CAMPO.resultado_no_comprobable} · 2026-11`));
  for (const ajeno of ["NOTA-GUARDADA", "secreta.jpg", "otra-persona", "2026-10", "2026-09"]) {
    assert.ok(!texto.includes(ajeno), ajeno);
  }
});

test("H657 CA2: sin registro propio, con un registro caducado y con la lectura fallida", async () => {
  const sin = await fichaCandidato({ mis: misCampo() });
  assert.ok(textoDe(seccion(sin.raiz, "campo")).includes(TEXTOS_CAMPO.propio_sin));
  const caducado = await fichaIndicio({ mis: misCampo([registro("indicios", ind.TRAMO_A, "comprobado_en_campo", "2026-12", false)]) });
  assert.ok(textoDe(seccion(caducado.raiz, "campo")).includes(`${TEXTOS_CAMPO.propio_caducada}${TEXTOS_CAMPO.resultado_comprobado_en_campo} · 2026-12`));
  for (const roto of [500, "no es json", { esquema: "otro@1" }, misCampo([{ coleccion: "x", id: "1" }])]) {
    const f = await fichaCandidato({ mis: roto });
    const texto = textoDe(seccion(f.raiz, "campo"));
    assert.ok(texto.includes(TEXTOS_CAMPO.error_lectura));
    assert.equal(f.resultado.estado, "ficha");
    assert.ok(f.resultado.campo.vista.boton, "se puede registrar igualmente");
  }
  assert.equal(validarMisRegistrosCampo(misCampo(), "28013"), null);
});

test("H657 CA2: la sección advierte, con el texto aprobado, de que las fotos no se suben", async () => {
  const { raiz } = await fichaCandidato();
  const s = seccion(raiz, "campo");
  assert.ok(textoDe(s).includes(TEXTOS_CAMPO.fotos_aviso));
  assert.ok(TEXTOS_CAMPO.fotos_aviso.includes("no se suben") && TEXTOS_CAMPO.fotos_aviso.includes("su nombre"));
  const nodos = todos(s);
  assert.equal(nodos.filter((n) => n.getAttribute?.("type") === "radio").length, 2);
  assert.deepEqual(
    nodos.filter((n) => n.getAttribute?.("type") === "radio").map((n) => n.getAttribute("value")),
    ["comprobado_en_campo", "no_comprobable"],
  );
  assert.equal(nodos.filter((n) => n.tagName === "textarea").length, 2);
  assert.equal(nodos.filter((n) => n.getAttribute?.("type") === "file").length, 0, "no hay subida de ficheros");
});

test("H657 CA2: la ficha pide solo lo propio: un único GET de mis-registros y nada de otras personas", async () => {
  const { pedir } = await fichaCandidato();
  const campo = pedir.llamadas.filter((r) => r.includes("/api/campo/"));
  assert.deepEqual(campo, [RUTA_MIS_CAMPO]);
  const i = await fichaIndicio();
  assert.deepEqual(i.pedir.rutas().filter((r) => r.includes("/api/campo/")), [RUTA_MIS_CAMPO]);
});

// --- CA3: interruptor apagado por defecto ----------------------------------------------------------

test("H657 CA3: con CONFIG.campo.activo apagado (valor por defecto) la ficha no pinta ni pide nada de campo", async () => {
  assert.equal(CONFIG.campo.activo, false);
  assert.ok(Object.isFrozen(CONFIG) && Object.isFrozen(CONFIG.campo));
  for (const f of [
    async () => {
      const documento = documentoFalso();
      const pedir = pedirFalso("completa");
      const resultado = await arrancarFicha({ documento, pedir, busqueda: busquedaDe(DOS_PARTES), L: null });
      return { raiz: documento.elementos.ficha, rutas: pedir.llamadas, resultado };
    },
    async () => {
      const documento = documentoFalso();
      const pedir = ind.pedirFalso({ [ind.RUTA_MIS]: ind.mis() });
      const resultado = await arrancarFichaIndicio({ documento, pedir, busqueda: ind.busquedaDe(ind.TRAMO_A), L: null });
      return { raiz: documento.elementos.ficha, rutas: pedir.rutas(), resultado };
    },
  ]) {
    const { raiz, rutas, resultado } = await f();
    assert.equal(resultado.estado, "ficha");
    assert.equal(seccion(raiz, "campo"), null);
    assert.equal(resultado.campo, null);
    assert.ok(!JSON.stringify(rutas).includes("/api/campo/"));
    assert.ok(!textoDe(raiz).includes(TEXTOS_CAMPO.titulo));
  }
});

// --- CA4: textos ------------------------------------------------------------------------------------

test("H657 CA4: toda clave de TEXTOS_CAMPO que usa el código existe y el aviso de las fotos no usa lenguaje de dictamen", () => {
  const fuentes = ["pagina-campo.js", "vista-campo.js"].map((f) => readFileSync(new URL(`../public/js/${f}`, import.meta.url), "utf-8")).join("\n");
  for (const [, clave] of fuentes.matchAll(/textos\.([a-z_]+)|TEXTOS_CAMPO\.([a-z_]+)/g).map((m) => [m[0], m[1] ?? m[2]])) {
    assert.ok(Object.hasOwn(TEXTOS_CAMPO, clave), clave);
  }
  const todo = Object.values(TEXTOS_CAMPO).join("\n").toLowerCase();
  for (const prohibida of ["confirmado", "cerrado", "ilegal", "usurpa", "delito", "infracci"]) {
    assert.ok(!todo.includes(prohibida), prohibida);
  }
  for (const clave of ["resultado_comprobado_en_campo", "resultado_no_comprobable"]) {
    assert.ok(Object.hasOwn(TEXTOS_CAMPO, clave));
  }
});

// --- CA5: apagada, la ficha es la de antes; encendida, solo se añade la sección --------------------

function serializar(nodo) {
  const attrs = Object.entries(nodo.atributos ?? {}).sort().map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(" ");
  return `<${nodo.tagName} class=${JSON.stringify(nodo.className)} ${attrs}>${JSON.stringify(nodo.texto)}${(nodo.children ?? []).map(serializar).join("")}</${nodo.tagName}>`;
}

test("H657 CA5: encendida, la ficha solo añade la sección tras «Tu decisión»; quitándola queda idéntica a la apagada", async () => {
  for (const [apagada, encendida] of [
    [await fichaCandidato({ campoActivo: false }), await fichaCandidato()],
    [await fichaIndicio({ campoActivo: false }), await fichaIndicio()],
  ]) {
    const ids = encendida.raiz.children.map((n) => n.getAttribute?.("data-seccion"));
    const i = ids.indexOf("decision");
    assert.ok(i >= 0 && ids[i + 1] === "campo");
    assert.equal(ids.filter((x) => x === "campo").length, 1);
    const resto = encendida.raiz.children.filter((n) => n.getAttribute?.("data-seccion") !== "campo");
    assert.equal(resto.map(serializar).join("\n"), apagada.raiz.children.map(serializar).join("\n"));
    assert.deepEqual(
      apagada.pedir.llamadas.map((l) => l.ruta ?? l),
      encendida.pedir.llamadas.map((l) => l.ruta ?? l).filter((r) => !String(r).includes("/api/campo/")),
    );
  }
});
