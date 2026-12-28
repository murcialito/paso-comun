// Equivalencia del cierre de una tanda con `copiasDeTanda` (historia #1080, hija 3 de #1077,
// ADR 0179 §3). Lee el fixture común `tests/fixtures/tanda_closure/equivalencia.json`, que lee
// también `tests/domain/test_tanda_closure.py`: aquí se comprueba que el Worker da las copias y
// las raíces esperadas; allí, que los pasos de `domain/tanda_closure.py` dan las mismas copias.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { copiasDeTanda, validarTrasladosTanda } from "../src/decisiones.js";

const FIXTURE = JSON.parse(
  readFileSync(new URL("../../../tests/fixtures/tanda_closure/equivalencia.json", import.meta.url), "utf-8"),
);
const INE = FIXTURE.municipio;

const huellas = new Map(FIXTURE.indice.map((t) => [t.tramo_id, t.tramo_sha256]));
const mapa = validarTrasladosTanda(FIXTURE.mapa, INE, huellas);

function porId(lista, clave, entrada) {
  const m = new Map();
  for (const x of lista) {
    const personas = m.get(clave(x)) ?? new Map();
    personas.set(x.persona, entrada(x));
    m.set(clave(x), personas);
  }
  return m;
}

const decisionesPorId = porId(
  FIXTURE.decisiones,
  (x) => x.id,
  (x) => ({ candidato: x.id, alias: x.persona, decidido_en: x.decidido_en, decision: x.decision, sha: x.sha, nota: false }),
);
const campoPorId = porId(
  FIXTURE.campo,
  (x) => `indicios|${x.id}`,
  (x) => ({ alias: x.persona, registrado_en: x.registrado_en, resultado: x.resultado, sha: x.sha, mes: x.mes }),
);

const ordenado = (lista) => [...lista].sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));

test("H1080 CA2: el fixture común es un mapa válido para el Worker", () => {
  assert.notEqual(mapa, null);
  assert.equal(mapa.pares.size, FIXTURE.mapa.pares.length);
  assert.ok(FIXTURE.mapa.pares.some((p) => p.origenes.length === 8));
});

test("H1080 CA2: copiasDeTanda da las decisiones, los registros de campo y las raíces del fixture", () => {
  const r = copiasDeTanda(mapa, INE, decisionesPorId, campoPorId);
  const decisiones = [...r.decisiones].flatMap(([destino, personas]) =>
    [...personas].map(([persona, v]) => ({
      destino,
      persona,
      decision: v.decision,
      sha: v.sha,
      origen_id: v.origen.id,
      origen_sha: v.decision === "rechazado" ? null : v.origen.sha,
      instante: v.decidido_en,
    })),
  );
  assert.deepEqual(ordenado(decisiones), ordenado(FIXTURE.esperado.decisiones));
  const campo = [...r.campo].flatMap(([, personas]) =>
    [...personas].map(([persona, v]) => ({
      destino: v.id,
      persona,
      resultado: v.resultado,
      sha: v.sha,
      origen_id: v.origen.id,
      origen_sha: v.origen.sha,
      instante: v.registrado_en,
      mes: v.mes,
    })),
  );
  assert.deepEqual(ordenado(campo), ordenado(FIXTURE.esperado.campo));
  assert.deepEqual([...r.raices].sort(), FIXTURE.esperado.raices);
});
