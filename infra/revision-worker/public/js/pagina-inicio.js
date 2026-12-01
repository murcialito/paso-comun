// Flujo de la lista provisional (historia #394, ADR 0086), con el documento y `pedir` inyectados.
// El composition root real es `inicio.js`.

import { MUNICIPIOS, RUTA_PAQUETES, TEXTOS } from "./config.js";
import { pedirJson } from "./pagina-ficha.js";
import { modeloInicio, rutaIndice, validarIndice } from "./paquete.js";
import { crearVistaInicio } from "./vista-inicio.js";

export async function arrancarInicio({ documento, pedir, municipios = MUNICIPIOS }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaInicio(documento, TEXTOS);
  const resultados = await Promise.all(
    municipios.map(async (municipio) => {
      const indice = validarIndice(await pedirJson(pedir, rutaIndice(RUTA_PAQUETES, municipio)), municipio);
      return { municipio, modelo: indice.ok ? modeloInicio(indice.indice) : null };
    }),
  );
  vista.pintarLista(raiz, resultados);
  return resultados;
}
