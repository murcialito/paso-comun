// Historia #987 (hija 1 de #970, ADR 0168): `ambito.json` como dato del Worker. La validación es la
// misma que la de Python (`backoffice_scope_problems`): las formas rotas viven en una fixture
// compartida con los motivos esperados. Sin red.

import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";

import { arrancarConAmbito, cargarAmbito, motivosAmbito, municipiosCon, municipiosDe, tandasDe, validarAmbito } from "../public/js/ambito.js";
import { AMBITO_ESQUEMA, AMBITO_MAX_BYTES, RUTA_AMBITO, TEXTOS } from "../public/js/config.js";
import { iniciarCola } from "../public/js/pagina-cola.js";
import { iniciarColaAmbitoIndicios } from "../public/js/pagina-cola-indicios.js";
import { iniciarColaFranjas } from "../public/js/pagina-cola-franjas.js";
import { iniciarMunicipio } from "../public/js/pagina-municipio.js";
import { iniciarPortada } from "../public/js/pagina-portada.js";
import { AMBITO_PILOTO, AMBITO_PILOTO_TEXTO, RUTA_FORMAS_ROTAS } from "./ambito-piloto.mjs";
import { documentoFalso, porEtiqueta } from "./dom-falso.mjs";

const FORMAS = JSON.parse(readFileSync(RUTA_FORMAS_ROTAS, "utf-8")).casos;
const PILOTO = ["28043", "28013", "28052", "28019", "28170", "28180", "28157"];
const textoDe = (n) => n?.textContent ?? "";

test("H987 CA5: las constantes del Worker son las del esquema", () => {
  assert.equal(AMBITO_ESQUEMA, "ambito@1");
  assert.equal(AMBITO_MAX_BYTES, 65536);
  assert.equal(RUTA_AMBITO, "/ambito.json");
});

test("H987 CA5: cada forma rota de la fixture compartida da los mismos motivos que en Python", () => {
  assert.ok(FORMAS.length >= 30);
  for (const caso of FORMAS) {
    const bytes = caso.bytes ?? new TextEncoder().encode(JSON.stringify(caso.documento)).length;
    assert.deepEqual(motivosAmbito(caso.documento, bytes), caso.motivos, caso.caso);
    const veredicto = validarAmbito(caso.documento, bytes);
    assert.equal(veredicto.ok, caso.motivos.length === 0, caso.caso);
  }
});

test("H987 CA3: el ámbito del piloto da las listas de siempre", () => {
  const v = validarAmbito(AMBITO_PILOTO, new TextEncoder().encode(AMBITO_PILOTO_TEXTO).length);
  assert.equal(v.ok, true);
  assert.deepEqual(municipiosDe(AMBITO_PILOTO).map((m) => m.ine), PILOTO);
  assert.deepEqual(municipiosCon(AMBITO_PILOTO, "candidatos"), ["28043"]);
  assert.deepEqual(tandasDe(AMBITO_PILOTO).map((t) => t.tanda), ["piloto"]);
  assert.equal(tandasDe(AMBITO_PILOTO)[0].municipios.length, 7);
  assert.deepEqual(municipiosDe(AMBITO_PILOTO)[0], { ine: "28043", nombre: "Colmenar de Oreja", provincia: "Madrid", comunidad: "Comunidad de Madrid" });
});

function pedirConAmbito(ambito = AMBITO_PILOTO_TEXTO) {
  const llamadas = [];
  const pedir = async (ruta) => {
    llamadas.push(ruta);
    if (ruta === RUTA_AMBITO) {
      if (typeof ambito === "number") return new Response("", { status: ambito });
      return new Response(ambito, { status: 200 });
    }
    return new Response("", { status: 404 });
  };
  pedir.llamadas = llamadas;
  return pedir;
}

test("H987 CA5: sin ámbito legible no se pide nada más", async () => {
  for (const roto of [404, "{roto", JSON.stringify({ esquema: "ambito@2", tandas: [] }), JSON.stringify({ ...AMBITO_PILOTO, extra: 1 })]) {
    const pedir = pedirConAmbito(roto);
    const resultado = await cargarAmbito(pedir);
    assert.equal(resultado.ok, false);
    assert.deepEqual(pedir.llamadas, [RUTA_AMBITO]);
  }
  const grande = JSON.stringify({ ...AMBITO_PILOTO, relleno: "x".repeat(70000) });
  assert.equal((await cargarAmbito(pedirConAmbito(grande))).ok, false);
  const documento = documentoFalso(["lista"]);
  const pedir = pedirConAmbito(404);
  const salida = await arrancarConAmbito({ documento, pedir, idRaiz: "lista", arrancar: () => assert.fail("no debe arrancar") });
  assert.equal(salida.estado, "ambito_ilegible");
  assert.equal(textoDe(documento.elementos.lista), TEXTOS.ambito_ilegible);
});

const PAGINAS = [
  ["portada", ["lista"], (documento, pedir) => iniciarPortada({ documento, pedir })],
  ["cola de candidatos", ["lista"], (documento, pedir) => iniciarCola({ documento, pedir, almacen: null })],
  ["cola de indicios", ["lista"], (documento, pedir) => iniciarColaAmbitoIndicios({ documento, pedir, busqueda: "", caucesActivo: false, almacen: null })],
  ["cola de franjas", ["lista"], (documento, pedir) => iniciarColaFranjas({ documento, pedir, busqueda: "?municipio=28013", almacen: null })],
  ["página de municipio", ["municipio"], (documento, pedir) => iniciarMunicipio({ documento, pedir, busqueda: "?ine=28043", crucesActivo: false, caucesActivo: false, almacen: null })],
];

test("H987 CA3: las cinco páginas piden /ambito.json antes que nada", async () => {
  for (const [nombre, ids, iniciar] of PAGINAS) {
    const pedir = pedirConAmbito();
    await iniciar(documentoFalso(ids), pedir);
    assert.equal(pedir.llamadas[0], RUTA_AMBITO, nombre);
    assert.equal(pedir.llamadas.filter((r) => r === RUTA_AMBITO).length, 1, nombre);
  }
});

test("H987 CA3: con el ámbito del piloto piden los mismos municipios que con las listas fijas", async () => {
  const pedidos = async (iniciar, ids) => {
    const pedir = pedirConAmbito();
    await iniciar(documentoFalso(ids), pedir);
    return pedir.llamadas.slice(1);
  };
  const indices = (ruta, ines) => ines.map((ine) => `${ruta}${ine}/indice.json`).sort();
  const candidatos = await pedidos(PAGINAS[1][2], ["lista"]);
  assert.deepEqual([...candidatos].sort(), [...indices("/paquetes/", ["28043"]), "/api/mis-decisiones?municipio=28043"].sort());
  const indicios = await pedidos(PAGINAS[2][2], ["lista"]);
  assert.deepEqual([...indicios].sort(), indices("/paquetes-indicios/", PILOTO));
  const franjas = await pedidos(PAGINAS[3][2], ["lista"]);
  assert.deepEqual(franjas, ["/paquetes-franjas/28013/indice.json"]);
  const municipio = await pedidos(PAGINAS[4][2], ["municipio"]);
  assert.deepEqual(
    [...municipio].sort(),
    ["/paquetes-indicios/28043/indice.json", "/paquetes/28043/indice.json", "/api/mis-decisiones?municipio=28043", "/paquetes-franjas/28043/indice.json"].sort(),
  );
  const documento = documentoFalso(["lista"]);
  await iniciarPortada({ documento, pedir: pedirConAmbito() });
  assert.equal(porEtiqueta(documento.elementos.lista, "a").length, 7);
});

test("H987 CA5: las cinco páginas con un ámbito roto muestran el mensaje fijo y no piden paquetes", async () => {
  for (const [nombre, ids, iniciar] of PAGINAS) {
    const documento = documentoFalso(ids);
    const pedir = pedirConAmbito(JSON.stringify({ ...AMBITO_PILOTO, extra: 1 }));
    await iniciar(documento, pedir);
    assert.deepEqual(pedir.llamadas, [RUTA_AMBITO], nombre);
    assert.equal(textoDe(documento.elementos[ids[0]]), TEXTOS.ambito_ilegible, nombre);
  }
});

test("H987 CA3: ni config.js ni el resto de módulos llevan listas de municipios ni literales INE", () => {
  const dir = new URL("../public/js/", import.meta.url);
  for (const nombre of readdirSync(dir).filter((f) => f.endsWith(".js"))) {
    const texto = readFileSync(new URL(nombre, dir), "utf-8");
    assert.doesNotMatch(texto, /\b(MUNICIPIOS|AMBITO_TANDAS|MUNICIPIOS_INDICIOS|MUNICIPIOS_AMBITO)\b/, nombre);
    assert.doesNotMatch(texto, /["'`][0-9]{5}["'`]/, nombre);
  }
});
