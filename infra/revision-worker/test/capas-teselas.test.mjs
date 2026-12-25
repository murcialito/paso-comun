// Tests de las capas WMS superpuestas de la ficha (historia #1004, ADR 0086): planeamiento (IDEM)
// y Catastro. Sin red: Leaflet falso que registra cada `L.tileLayer.wms`. Los casos se llaman
// `H1004 CA<n>: …` y pytest los cuenta por nombre.

import assert from "node:assert/strict";
import test from "node:test";

import { CAPAS_TESELAS, TEXTOS } from "../public/js/config.js";
import { HOSTS_IMAGEN } from "../public/js/paquete.js";
import { pintar } from "./ayudantes-ficha.mjs";
import { pintarFichaIndicio } from "./ayudantes-indicios.mjs";
import { porClase, porEtiqueta } from "./dom-falso.mjs";

const FICHAS = [
  ["candidato", () => pintar()],
  ["indicio", () => pintarFichaIndicio()],
];
const casilla = (raiz, id) => porEtiqueta(raiz, "input").find((i) => i.getAttribute("value") === id);
const wmsDe = (reg) => reg.tiles.filter((t) => t.tipo === "wms");

for (const [nombre, abrir] of FICHAS) {
  test(`H1004 CA1: la ficha de ${nombre} tiene «Planeamiento» y «Catastro», apagadas y sin pedir teselas`, async () => {
    const { raiz, reg } = await abrir();
    const [mapa] = reg.mapas;
    for (const c of CAPAS_TESELAS) {
      const caja = casilla(raiz, c.id);
      assert.ok(caja, c.id);
      assert.ok(!caja.hasAttribute("checked") && !caja.hasAttribute("disabled"), c.id);
    }
    assert.equal(wmsDe(reg).length, 2);
    for (const t of wmsDe(reg)) assert.ok(!mapa.hasLayer(t));
  });

  test(`H1004 CA2+CA3: marcar y desmarcar en la ficha de ${nombre} pone y quita la capa, su atribución y el aviso`, async () => {
    const { raiz, reg } = await abrir();
    const [mapa] = reg.mapas;
    assert.ok(porClase(raiz, "pc-ficha-nota-capas")[0].textContent.includes(TEXTOS.avisoCapasTeselas));
    for (const c of CAPAS_TESELAS) {
      const capa = wmsDe(reg).find((t) => t.datos === c.url);
      const caja = casilla(raiz, c.id);
      caja.checked = true;
      caja.disparar("change");
      assert.ok(mapa.hasLayer(capa), c.id);
      assert.ok(reg.controles[0].textos.includes(c.atribucion), c.id);
      caja.checked = false;
      caja.disparar("change");
      assert.ok(!mapa.hasLayer(capa), c.id);
      assert.ok(!reg.controles[0].textos.includes(c.atribucion), c.id);
      caja.checked = true;
      caja.disparar("change");
      assert.ok(mapa.hasLayer(capa), c.id);
    }
  });

  test(`H1004 CA8: una tesela que falla en la ficha de ${nombre} enseña el aviso de fondo y no rompe el mapa`, async () => {
    const { raiz, reg } = await abrir();
    const [mapa] = reg.mapas;
    const caja = casilla(raiz, "catastro");
    caja.checked = true;
    caja.disparar("change");
    const aviso = porClase(raiz, "pc-ficha-mapa__aviso")[0];
    assert.ok(aviso.hasAttribute("hidden"));
    wmsDe(reg).find((t) => mapa.hasLayer(t)).disparar("tileerror");
    assert.ok(!aviso.hasAttribute("hidden"));
    for (const grupo of reg.grupos) assert.ok(mapa.hasLayer(grupo));
  });
}

test("H1004 CA2: parámetros WMS de cada capa (1.1.1, capas indicadas, transparente, sin TIME)", async () => {
  const { reg } = await pintar();
  const [plan, cat] = ["planeamiento", "catastro"].map((id) => {
    const c = CAPAS_TESELAS.find((x) => x.id === id);
    return wmsDe(reg).find((t) => t.datos === c.url);
  });
  assert.equal(plan.opciones.layers, "VPLA_V_CLASIFICACION_REF_25");
  assert.equal(cat.opciones.layers, "PARCELA,TXTPARCELA");
  for (const t of [plan, cat]) {
    assert.equal(t.opciones.version, "1.1.1");
    assert.equal(t.opciones.transparent, true);
    assert.equal(t.opciones.format, "image/png");
    assert.ok(!("time" in t.opciones) && !("TIME" in t.opciones));
    assert.ok(t.opciones.zIndex >= 3);
  }
});

test("H1004 CA5: cada URL de capa es https y de un host de HOSTS_IMAGEN", () => {
  for (const c of CAPAS_TESELAS) {
    const url = new URL(c.url);
    assert.equal(url.protocol, "https:");
    assert.ok(HOSTS_IMAGEN.includes(url.host), c.id);
  }
});

test("H1004 CA6: las capas no dependen del paquete ni de la tanda (misma lista en cualquier ficha)", async () => {
  const a = await pintar();
  const b = await pintarFichaIndicio();
  assert.deepEqual(
    wmsDe(a.reg).map((t) => t.datos),
    wmsDe(b.reg).map((t) => t.datos),
  );
});
