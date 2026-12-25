// Vuelca el texto de cada vista pintada con las fixtures (historia #394, CA4 y CA5): la ficha de
// cada paquete de `completa` y `faltan`, la página de error y la lista `/`. Por vista, el
// textContent y los valores de los atributos (title, alt, href, src, aria-label…), los textos del
// tooltip de cada vía y las atribuciones del mapa. Lo lanza pytest, que pasa sobre cada texto el
// veto de palabras y las formas de referencia catastral, localizador y DNI/NIE/NIF. Sin red.

import { MUNICIPIOS } from "./ambito-piloto.mjs";
import { arrancarInicio } from "../public/js/pagina-cola.js";
import { candidatosDe, pedirFalso, pintar } from "./ayudantes-ficha.mjs";
import { documentoFalso, todos } from "./dom-falso.mjs";

function volcado(raiz, reg = null) {
  const partes = [raiz.textContent];
  for (const nodo of todos(raiz)) {
    for (const valor of Object.values(nodo.atributos ?? {})) partes.push(valor);
  }
  if (reg) {
    for (const control of reg.controles) partes.push(...control.textos);
    for (const capa of reg.geojsons) {
      for (const sub of capa.subcapas) {
        for (const t of sub.tooltips) partes.push(t.contenido().textContent);
      }
    }
  }
  return partes.join("\n");
}

const vistas = {};
for (const conjunto of ["completa", "faltan"]) {
  for (const id of candidatosDe(conjunto)) {
    const { raiz, reg, resultado } = await pintar({ conjunto, id });
    if (resultado.estado !== "ficha") throw new Error(`no se pintó ${conjunto}/${id}`);
    vistas[`ficha/${conjunto}/${id}`] = volcado(raiz, reg);
  }
}
vistas.error = volcado((await pintar({ busqueda: "" })).raiz);
const documento = documentoFalso();
await arrancarInicio({ municipios: MUNICIPIOS, documento, pedir: pedirFalso("completa") });
vistas.lista = volcado(documento.elementos.lista);

process.stdout.write(JSON.stringify(vistas));
