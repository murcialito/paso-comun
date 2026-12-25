// Tests de la lista provisional `/` (historia #394, ADR 0086) y del acceso a las páginas nuevas
// a través del Worker de #417, que no cambia (CA15). Sin red.

import assert from "node:assert/strict";
import test from "node:test";

import { TEXTOS } from "../public/js/config.js";
import { MUNICIPIOS } from "./ambito-piloto.mjs";
import { modeloCola } from "../public/js/cola.js";
import { arrancarInicio } from "../public/js/pagina-cola.js";
import { validarIndice } from "../public/js/paquete.js";
import { CATASTRO, DOS_PARTES, INE, SIN_PRIORIDAD, directorio, indiceDe, pedirFalso } from "./ayudantes-ficha.mjs";
import { cuerpo, escenario, generarClaves, jwtValido, prohibirRed } from "./dobles.mjs";
import { documentoFalso, porEtiqueta } from "./dom-falso.mjs";

const textoDe = (n) => n?.textContent ?? "";

async function lista(conjunto = "completa", respuestas = {}) {
  const documento = documentoFalso();
  const pedir = pedirFalso(conjunto, respuestas);
  const resultados = await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir });
  return { raiz: documento.elementos.lista, pedir, resultados };
}

test("H394 CA1: la lista enlaza cada candidato a su ficha, en el orden del índice", async () => {
  const { raiz, pedir } = await lista();
  assert.deepEqual(
    [...pedir.llamadas].sort(),
    MUNICIPIOS.flatMap((m) => [`/api/mis-decisiones?municipio=${m}`, `/paquetes/${m}/indice.json`]).sort(),
  );
  const filas = porEtiqueta(porEtiqueta(raiz, "tbody")[0], "tr");
  const indice = indiceDe("completa");
  assert.equal(filas.length, indice.candidatos.length);
  filas.forEach((tr, i) => {
    const c = indice.candidatos[i];
    const [a] = porEtiqueta(tr, "a");
    assert.equal(a.getAttribute("href"), `/ficha?municipio=${INE}&candidato=${c.candidate_id}`);
    assert.equal(textoDe(a), c.candidate_id);
  });
});

test("H394 CA3: cada fila muestra la puntuación o «sin prioridad: motivo», la confianza y la longitud", async () => {
  const { raiz } = await lista();
  const texto = textoDe(raiz);
  const indice = indiceDe("completa");
  const sinPrioridad = indice.candidatos.find((c) => c.candidate_id === SIN_PRIORIDAD);
  assert.ok(texto.includes(TEXTOS.sinPrioridad + sinPrioridad.sin_prioridad));
  const modelo = modeloCola(validarIndice(indice, INE).indice, null);
  const dos = modelo.filas.find((f) => f.candidato === DOS_PARTES);
  assert.equal(dos.prioridad, "3");
  assert.equal(dos.confianza, "0,45");
  assert.equal(dos.longitud, "160 m");
  assert.ok(modelo.filas.some((f) => f.candidato === CATASTRO));
});

test("H394 CA5: la lista lleva arriba el aviso de indicio a verificar", async () => {
  const { raiz } = await lista();
  assert.equal(textoDe(raiz.children[0]), TEXTOS.aviso);
});

test("H394 CA9: un índice ausente, roto o de otro municipio da «No hay paquetes de este municipio»", async () => {
  const otro = indiceDe("completa");
  otro.municipio = "28052";
  for (const respuesta of [404, "{roto", otro, { esquema: "indice_paquetes@2" }]) {
    const { raiz } = await lista("completa", { [`/paquetes/${INE}/indice.json`]: respuesta });
    assert.ok(textoDe(raiz).includes(TEXTOS.errorLista));
    assert.equal(porEtiqueta(raiz, "a").length, 0);
  }
  const vacio = indiceDe("completa");
  vacio.candidatos = [];
  const { raiz } = await lista("completa", { [`/paquetes/${INE}/indice.json`]: vacio });
  assert.ok(textoDe(raiz).includes(TEXTOS.errorLista));
});

// --- CA15: el acceso de #417 no cambia --------------------------------------------------------

const RUTAS = ["/", "/ficha", "/js/ficha.js", "/css/ficha.css", "/vendor/leaflet/leaflet.js", "/paquetes/28043/indice.json"];

test("H394 CA15: sin JWT válido, la ficha, sus activos y los paquetes dan 403 vacío sin llegar a ASSETS", async () => {
  const restaurar = prohibirRed();
  try {
    const claves = await generarClaves("k1");
    const otras = await generarClaves("k2");
    const e = await escenario({ claves, paquetes: directorio("completa") });
    for (const ruta of RUTAS) {
      for (const jwt of [undefined, "no-es-un-jwt", await jwtValido(otras)]) {
        const r = await e.pedir(ruta, { jwt });
        assert.equal(r.status, 403, ruta);
        assert.equal((await cuerpo(r)).length, 0, ruta);
      }
    }
    assert.deepEqual(e.assets.llamadas, []);
  } finally {
    restaurar();
  }
});

test("H394 CA15: con JWT válido se sirven la ficha, sus módulos y los paquetes del despliegue", async () => {
  const restaurar = prohibirRed();
  try {
    const claves = await generarClaves("k1");
    const e = await escenario({ claves, paquetes: directorio("completa") });
    const jwt = await jwtValido(claves);
    for (const ruta of [...RUTAS, `/paquetes/${INE}/${DOS_PARTES}.json`]) {
      const r = await e.pedir(ruta, { jwt });
      assert.equal(r.status, 200, ruta);
      assert.equal(r.headers.get("Cache-Control"), "private, no-store", ruta);
    }
    const ficha = new TextDecoder().decode(await cuerpo(await e.pedir("/ficha", { jwt })));
    assert.ok(ficha.includes('<script type="module" src="js/ficha.js"></script>'));
    assert.equal((await e.pedir("/paquetes/28043/no-existe.json", { jwt })).status, 404);
  } finally {
    restaurar();
  }
});
