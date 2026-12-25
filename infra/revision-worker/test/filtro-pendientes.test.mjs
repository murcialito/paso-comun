// Historia #841: «Solo pendientes» marcada por defecto y recordada. DOM falso, sin red.

import { MUNICIPIOS } from "./ambito-piloto.mjs";
import assert from "node:assert/strict";
import test from "node:test";

import { TEXTOS } from "../public/js/config.js";
import { CLAVE_PENDIENTES, crearFiltros } from "../public/js/filtro-pendientes.js";
import { arrancarInicio } from "../public/js/pagina-cola.js";
import { INE, SIMPLE, indiceDe, pedirFalso } from "./ayudantes-ficha.mjs";
import { documentoFalso, porClase, porEtiqueta } from "./dom-falso.mjs";

const textoDe = (n) => n?.textContent ?? "";
const RUTA_MIS = `/api/mis-decisiones?municipio=${INE}`;

function almacenFalso(inicial = {}) {
  const datos = { ...inicial };
  return { datos, getItem: (k) => datos[k] ?? null, setItem: (k, v) => void (datos[k] = String(v)) };
}

function filasFalsas(documento, estados) {
  return estados.map((estado) => ({ nodo: documento.createElement("tr"), estado }));
}

function montar(estados, { almacen = null, tipo = "tramos" } = {}) {
  const documento = documentoFalso();
  const filas = filasFalsas(documento, estados);
  const contenedor = crearFiltros({ documento, textos: TEXTOS, almacen, tipo, filas, id: "x" });
  const cajas = porEtiqueta(contenedor, "input");
  const visibles = () => filas.filter((f) => !f.nodo.hasAttribute("hidden")).map((f) => f.estado);
  const cambiar = (caja, valor) => {
    caja.checked = valor;
    caja.disparar("change");
  };
  return { contenedor, cajas, visibles, cambiar };
}

const ESTADOS = ["pendiente", "aprobado", "rechazado", "caducada"];

test("H841 CA1: marcada por defecto, oculta las decididas y deja pendiente y caducada", () => {
  const { cajas, visibles } = montar(ESTADOS);
  assert.equal(cajas[0].checked, true);
  assert.deepEqual(visibles(), ["pendiente", "caducada"]);
});

test("H841 CA2: desmarcarla muestra todo y guarda «desmarcada»", () => {
  const almacen = almacenFalso();
  const { cajas, visibles, cambiar } = montar(ESTADOS, { almacen });
  cambiar(cajas[0], false);
  assert.equal(visibles().length, 4);
  assert.equal(almacen.datos[CLAVE_PENDIENTES + "tramos"], "0");
});

test("H841 CA3: la preferencia guardada se aplica y es independiente por lista", () => {
  const almacen = almacenFalso({ [CLAVE_PENDIENTES + "tramos"]: "0" });
  assert.equal(montar(ESTADOS, { almacen, tipo: "tramos" }).cajas[0].checked, false);
  assert.equal(montar(ESTADOS, { almacen, tipo: "indicios" }).cajas[0].checked, true);
  assert.equal(montar(ESTADOS, { almacen, tipo: "franjas" }).cajas[0].checked, true);
  const { cajas, cambiar } = montar(ESTADOS, { almacen, tipo: "indicios" });
  cambiar(cajas[0], false);
  assert.equal(almacen.datos[CLAVE_PENDIENTES + "franjas"], undefined);
  assert.equal(almacen.datos[CLAVE_PENDIENTES + "tramos"], "0");
  assert.deepEqual(Object.keys(almacen.datos).sort(), [CLAVE_PENDIENTES + "indicios", CLAVE_PENDIENTES + "tramos"]);
});

test("H841 CA3: a través de la cola real, se recuerda al recargar", async () => {
  const almacen = almacenFalso();
  const propia = { candidate_id: SIMPLE, candidate_sha256: indiceDe("completa").candidatos.find((c) => c.candidate_id === SIMPLE).candidate_sha256, decision: "aprobado", decidido_en: "2026-12-01T10:05:30Z", decision_id: "0123456789abcdef", vigente: true };
  const respuestas = { [RUTA_MIS]: { esquema: "mis_decisiones@1", municipio: INE, decisiones: [propia], cerrados: [] } };
  const pintar = async () => {
    const documento = documentoFalso();
    await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir: pedirFalso("completa", respuestas), almacen });
    return documento.elementos.lista;
  };
  const r1 = await pintar();
  const [caja] = porEtiqueta(r1, "input");
  assert.equal(caja.checked, true);
  assert.equal(porEtiqueta(r1, "tr").filter((tr) => tr.hasAttribute("hidden")).length, 1);
  caja.checked = false;
  caja.disparar("change");
  const r2 = await pintar();
  assert.equal(porEtiqueta(r2, "input")[0].checked, false);
  assert.equal(porEtiqueta(r2, "tr").filter((tr) => tr.hasAttribute("hidden")).length, 0);
});

test("H841 CA4: almacenamiento roto, inválido o ausente usa el valor por defecto sin error", () => {
  const roto = { getItem() { throw new Error("denegado"); }, setItem() { throw new Error("lleno"); } };
  for (const almacen of [null, roto, almacenFalso({ [CLAVE_PENDIENTES + "tramos"]: "basura" })]) {
    const { cajas, cambiar } = montar(ESTADOS, { almacen });
    assert.equal(cajas[0].checked, true);
    cambiar(cajas[0], false);
  }
});

test("H841 CA5: «Solo a revisar de nuevo» desmarca la otra y al soltarla vuelve la preferencia", () => {
  const { cajas, visibles, cambiar } = montar(ESTADOS);
  cambiar(cajas[1], true);
  assert.equal(cajas[0].checked, false);
  assert.deepEqual(visibles(), ["caducada"]);
  cambiar(cajas[1], false);
  assert.equal(cajas[0].checked, true);
  assert.deepEqual(visibles(), ["pendiente", "caducada"]);
  const almacen = almacenFalso({ [CLAVE_PENDIENTES + "tramos"]: "0" });
  const m = montar(ESTADOS, { almacen });
  m.cambiar(m.cajas[1], true);
  m.cambiar(m.cajas[1], false);
  assert.equal(m.cajas[0].checked, false);
  assert.equal(m.visibles().length, 4);
  assert.equal(almacen.datos[CLAVE_PENDIENTES + "tramos"], "0");
});

test("H841 CA6: el recuento «N pendientes de M» se ve y acompaña a las casillas", () => {
  const { contenedor, cajas, cambiar } = montar(ESTADOS);
  const recuento = () => textoDe(porClase(contenedor, "pc-cola-recuento")[0]);
  assert.equal(recuento(), "2 pendientes de 4");
  cambiar(cajas[0], false);
  assert.equal(recuento(), "2 pendientes de 4");
  cambiar(cajas[1], true);
  assert.equal(recuento(), "1 pendientes de 4");
});

test("H841 CA7: sin pendientes y con la casilla marcada sale el texto de config.js", () => {
  const { contenedor, cajas, cambiar } = montar(["aprobado", "rechazado"]);
  const vacio = porClase(contenedor, "pc-cola-vacio")[0];
  assert.equal(textoDe(vacio), TEXTOS.nadaPendiente);
  assert.equal(vacio.hasAttribute("hidden"), false);
  cambiar(cajas[0], false);
  assert.equal(vacio.hasAttribute("hidden"), true);
  assert.equal(montar(ESTADOS).contenedor && porClase(montar(ESTADOS).contenedor, "pc-cola-vacio")[0].hasAttribute("hidden"), true);
});

test("H841 CA8: sin decisiones disponibles no hay casilla ni se oculta nada", async () => {
  const documento = documentoFalso();
  await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir: pedirFalso("completa", { [RUTA_MIS]: 404 }), almacen: almacenFalso() });
  const raiz = documento.elementos.lista;
  assert.equal(porEtiqueta(raiz, "input").length, 0);
  assert.equal(porEtiqueta(raiz, "tr").filter((tr) => tr.hasAttribute("hidden")).length, 0);
});

test("H841 CA9: cambiar una fila a decidida no la oculta en caliente", () => {
  const documento = documentoFalso();
  const filas = filasFalsas(documento, ["pendiente", "pendiente"]);
  crearFiltros({ documento, textos: TEXTOS, tipo: "tramos", filas, id: "x" });
  filas[0].estado = "aprobado";
  assert.equal(filas[0].nodo.hasAttribute("hidden"), false);
});
