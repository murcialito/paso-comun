// Tests de los calificativos informativos (historia #820, ADR 0134 §7). Sin red. Los casos se llaman
// `H820 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { modeloColaIndicios, validarMisDecisionesIndicios } from "../public/js/cola-indicios.js";
import { CALIFICATIVOS_INDICIOS, CALIFICATIVOS_INFORMATIVOS, TEXTOS_NAVEGACION } from "../public/js/config.js";
import { CALIFICATIVOS_INDICIOS as DEL_WORKER } from "../src/colecciones.js";
import { INE, TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D, indiceDe, mis, propia } from "./ayudantes-indicios.mjs";

const val = (decisiones) => validarMisDecisionesIndicios(mis({ decisiones }), INE);
const con = (id, calificativos) => ({ ...propia(id, "aprobado"), calificativos });

test("H820 CA2: el Worker y el front comparten la lista cerrada y los rótulos de interfaz", () => {
  assert.deepEqual([...CALIFICATIVOS_INDICIOS], [
    "estrechamiento_requiere_deslinde",
    "desplazado_transitable",
    "acceso_dificil_sin_ocupacion",
    "desdibujado_sin_ocupacion",
  ]);
  assert.deepEqual([...DEL_WORKER], [...CALIFICATIVOS_INDICIOS]);
  for (const c of CALIFICATIVOS_INDICIOS) {
    assert.ok(TEXTOS_NAVEGACION.calificativos[c], c);
    assert.ok(TEXTOS_NAVEGACION.calificativos_cortos[c], c);
  }
  assert.ok(CALIFICATIVOS_INFORMATIVOS.every((c) => CALIFICATIVOS_INDICIOS.includes(c)));
});

test("H820 CA3: en la cola los tramos con calificativo informativo van al final, sin alterar el resto", () => {
  const sinNada = modeloColaIndicios(indiceDe(), val([]));
  const orden = sinNada.filas.map((f) => f.tramo);
  assert.deepEqual(orden, [TRAMO_A, TRAMO_B, TRAMO_C, TRAMO_D]);
  const m = modeloColaIndicios(
    indiceDe(),
    val([con(TRAMO_A, ["desplazado_transitable"])]),
  );
  assert.deepEqual(m.filas.map((f) => f.tramo), [TRAMO_B, TRAMO_C, TRAMO_D, TRAMO_A]);
  assert.equal(m.filas.at(-1).posicion, 1);
  // El estrechamiento no es informativo: no se mueve.
  const e = modeloColaIndicios(indiceDe(), val([con(TRAMO_A, ["estrechamiento_requiere_deslinde"])]));
  assert.deepEqual(e.filas.map((f) => f.tramo), orden);
  // Dos informativos (uno de cada) conservan entre sí el orden publicado.
  const dos = modeloColaIndicios(
    indiceDe(),
    val([con(TRAMO_B, ["acceso_dificil_sin_ocupacion"]), con(TRAMO_A, ["desplazado_transitable"])]),
  );
  assert.deepEqual(dos.filas.map((f) => f.tramo), [TRAMO_C, TRAMO_D, TRAMO_A, TRAMO_B]);
  // Una aprobación caducada no cuenta.
  const cad = { ...con(TRAMO_A, ["desplazado_transitable"]), vigente: false };
  assert.deepEqual(modeloColaIndicios(indiceDe(), val([cad])).filas.map((f) => f.tramo), orden);
});

test("H820 CA2: la cola acepta los calificativos nuevos y rechaza uno fuera de la lista", () => {
  const ok = validarMisDecisionesIndicios(mis({ decisiones: [con(TRAMO_A, ["acceso_dificil_sin_ocupacion"])] }), INE);
  assert.deepEqual(ok.propias.get(TRAMO_A).calificativos, ["acceso_dificil_sin_ocupacion"]);
  assert.equal(validarMisDecisionesIndicios(mis({ decisiones: [con(TRAMO_A, ["desuso"])] }), INE), null);
});
