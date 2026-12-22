// Flujo de la página de cruces `/cruces?municipio=<ine>` (historia #747, hija de #737), con el
// documento y `pedir` inyectados. El composition root real es `inicio-cruces.js`.
//
// Orden: interruptor → parámetros → `cruces.json` → validar → pintar. Con el interruptor apagado
// no se pide nada ni se crea ningún nodo. Sin fichero (404) sale «sin cruces»; con uno que no vale,
// el error fijo. Es ciega: no pide decisiones ni nada más.

import { CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_CRUCES, TEXTOS_CRUCES_ORIGEN } from "./config.js";
import { modeloCruces, rutaCruces, validarCruces, validarParametrosCruces } from "./cruces.js";
import { pedirJson } from "./pagina-ficha.js";
import { crearVistaCruces } from "./vista-cruces.js";

export async function arrancarPaginaCruces({ documento, pedir, busqueda, crucesActivo = CONFIG.cruces.activo, redIgnActivo = CONFIG.cruces.redIgn.activo }) {
  if (!crucesActivo) return { estado: "apagado" };
  const raiz = documento.getElementById("lista");
  const vista = crearVistaCruces(documento, TEXTOS_CRUCES, null, redIgnActivo ? TEXTOS_CRUCES_ORIGEN : null);
  const parametros = validarParametrosCruces(busqueda);
  if (!parametros.ok) {
    vista.pintarError(raiz, TEXTOS.aviso);
    return { estado: "error" };
  }
  vista.pintarCargando(raiz, TEXTOS.aviso);
  const json = await pedirJson(pedir, rutaCruces(RUTA_PAQUETES_INDICIOS, parametros.municipio));
  if (json === null) {
    vista.pintarSinCruces(raiz, TEXTOS.aviso);
    return { estado: "sin_cruces" };
  }
  const valido = validarCruces(json, parametros.municipio);
  if (!valido.ok) {
    vista.pintarError(raiz, TEXTOS.aviso);
    return { estado: "error" };
  }
  const modelo = modeloCruces(valido.doc, { redIgn: redIgnActivo });
  vista.pintarPagina(raiz, TEXTOS.aviso, modelo);
  return { estado: "pagina", modelo };
}
