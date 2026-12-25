// Flujo de la cola `/indicios` (historia #567, ADR 0107 §5), con el documento y `pedir` inyectados.
// El composition root real es `inicio-indicios.js`. Por municipio: el índice desplegado (orden de
// la cola) y `GET /api/indicios/mis-decisiones` (solo las decisiones propias y, si puede
// desempatar, las disputas). Un municipio sin índice desplegado sale «sin paquetes desplegados» sin
// romper los demás.

import { arrancarConAmbito, tandasDe } from "./ambito.js";
import { modeloColaIndicios, validarMisDecisionesIndicios } from "./cola-indicios.js";
import { filasDelAmbito, parametrosMuestra } from "./cola-ambito-indicios.js";
import { cargarCauces } from "./cauces.js";
import { cargarGrupos } from "./grupos.js";
import { CONFIG, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_COLA_AMBITO, TEXTOS_CRUCE_CAUCE, TEXTOS_CRUCES, TEXTOS_GRUPOS, TEXTOS_INDICIOS } from "./config.js";
import { rutaMisDecisionesIndicios } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import { rutaIndiceIndicios, validarIndiceIndicios } from "./paquete-indicio.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { crearVistaColaAmbitoIndicios, crearVistaColaIndicios } from "./vista-cola-indicios.js";

// Índice y decisiones propias de un municipio (también lo usa la página del municipio, #760).
// Con `caucesActivo` (#1010) pide también `cauces.json`: ausente, sin señal; no válido, sin
// reordenar y con `caucesError` para la nota fija.
// Con `gruposActivo` (#1026) pide también `grupos.json`: ausente o no válido, la cola de siempre
// (sin nota); válido, una fila por grupo. Apagado, no se pide.
export async function cargarColaIndiciosMunicipio(pedir, municipio, { caucesActivo = CONFIG.cauces.activo, gruposActivo = CONFIG.grupos.activo } = {}) {
  const indicePromesa = pedirJson(pedir, rutaIndiceIndicios(RUTA_PAQUETES_INDICIOS, municipio));
  const [jsonIndice, cauces, gruposCargados] = await Promise.all([
    indicePromesa,
    caucesActivo ? cargarCauces(pedir, RUTA_PAQUETES_INDICIOS, municipio) : null,
    gruposActivo
      ? cargarGrupos(pedir, RUTA_PAQUETES_INDICIOS, municipio, indicePromesa.then((j) => {
          const v = validarIndiceIndicios(j, municipio);
          return v.ok ? v.indice : null;
        }))
      : null,
  ]);
  const indice = validarIndiceIndicios(jsonIndice, municipio);
  // Sin índice válido no se piden las decisiones de ese municipio (la API responde 404).
  if (!indice.ok) return { municipio, modelo: null };
  const mis = validarMisDecisionesIndicios(await pedirJson(pedir, rutaMisDecisionesIndicios(municipio)), municipio);
  const grupos = gruposCargados?.grupos ?? null;
  if (cauces === null) return { municipio, modelo: modeloColaIndicios(indice.indice, mis, null, grupos) };
  const modelo = modeloColaIndicios(indice.indice, mis, cauces.cauces, grupos);
  return { municipio, modelo: cauces.estado === "invalido" ? { ...modelo, caucesError: true } : modelo };
}

export async function arrancarInicioIndicios({ documento, pedir, municipios, crucesActivo = CONFIG.cruces.activo, caucesActivo = CONFIG.cauces.activo, gruposActivo = CONFIG.grupos.activo, almacen = almacenNavegador() }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaColaIndicios(documento, TEXTOS, TEXTOS_INDICIOS, crucesActivo ? TEXTOS_CRUCES : null, null, almacen, caucesActivo ? TEXTOS_CRUCE_CAUCE : null, gruposActivo ? TEXTOS_GRUPOS : null);
  vista.pintarCargando(raiz);
  const resultados = await Promise.all(municipios.map((municipio) => cargarColaIndiciosMunicipio(pedir, municipio, { caucesActivo, gruposActivo })));
  vista.pintarCola(raiz, resultados);
  return resultados;
}

// Cola única del ámbito (historia #969): todos los municipios de `tandas` en paralelo (un índice y,
// si el índice vale, una respuesta de decisiones por municipio) y una sola lista por confianza con
// filtros, contadores y, con `?muestra=<n>&semilla=<texto>`, una muestra al azar repetible.
export async function arrancarColaAmbitoIndicios({
  documento,
  pedir,
  busqueda = "",
  tandas,
  almacen = almacenNavegador(),
  generarSemilla,
  caucesActivo = CONFIG.cauces.activo,
  gruposActivo = CONFIG.grupos.activo,
}) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaColaAmbitoIndicios(documento, TEXTOS, TEXTOS_INDICIOS, TEXTOS_COLA_AMBITO, almacen, caucesActivo ? TEXTOS_CRUCE_CAUCE : null, gruposActivo ? TEXTOS_GRUPOS : null);
  vista.pintarCargando(raiz);
  const municipios = tandas.flatMap((t) => t.municipios.map((m) => m.ine));
  const resultados = await Promise.all(municipios.map((ine) => cargarColaIndiciosMunicipio(pedir, ine, { caucesActivo, gruposActivo })));
  const datos = { tandas, ...filasDelAmbito(tandas, resultados), caucesError: resultados.some((r) => r.modelo?.caucesError === true) };
  const muestra = parametrosMuestra(busqueda, generarSemilla);
  vista.pintarColaAmbito(raiz, datos, muestra);
  return { ...datos, muestra, resultados };
}

// Con el ámbito del despliegue (historia #987): las tandas salen de `/ambito.json`, que se pide
// antes que nada.
export function iniciarColaAmbitoIndicios({ documento, pedir, busqueda, almacen, generarSemilla, caucesActivo, gruposActivo }) {
  return arrancarConAmbito({
    documento,
    pedir,
    idRaiz: "lista",
    arrancar: (ambito) => arrancarColaAmbitoIndicios({ documento, pedir, busqueda, tandas: tandasDe(ambito), almacen, generarSemilla, ...(caucesActivo === undefined ? {} : { caucesActivo }), ...(gruposActivo === undefined ? {} : { gruposActivo }) }),
  });
}
