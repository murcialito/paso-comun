// Manejador del receptor de avisos (historia #368, ADR 0077).
//
// Orden fijo, lo barato primero y ninguna operación de R2 antes de Turnstile (CA9):
//   1. ruta y método            5. partes y contrato (400)
//   2. origen (403)             6. fotos (400)
//   3. tipo y longitud          7. Turnstile (403 / 503)
//   4. cuerpo con tope (413)    8. límites diarios (429)
//                               9. código, escrituras y contadores (201)
// El paso 5 despacha por el valor de `contrato`: `aviso@1` (#368) o `aviso_uso@1` (#498, ADR
// 0098); los dos comparten los pasos 1–4, 6 y 7 y los contadores de #368.
// Recibe sus colaboradores por inyección (`deps`): el Worker no toca la red ni el reloj aquí.

import { CONTRATO, validarAviso } from "./contrato.js";
import { CONTRATO_USO, validarAvisoUso } from "./contrato_uso.js";
import { inspeccionarJpeg } from "./jpeg.js";
import {
  comprobarLimites,
  comprobarLimitesUso,
  diaUtc,
  huellaIp,
  huellaIpTramo,
  incrementar,
  incrementarUso,
  ipDe,
} from "./limite.js";
import { codigoLibre, guardarAviso, recibidoUtc, sha256Hex } from "./almacen.js";
import { codigoLibreUso, guardarAvisoUso } from "./almacen_uso.js";
import { frontera, leerMultipart } from "./multipart.js";
import { creado, error, preflight } from "./respuestas.js";

export const RUTA = "/avisos";
export const TOPE_ENVIO = 2_100_000;

class Rechazo extends Error {
  constructor(codigo) {
    super(codigo);
    this.codigo = codigo;
  }
}

async function leerConTope(request) {
  if (request.body === null) return new Uint8Array(0);
  const lector = request.body.getReader();
  const trozos = [];
  let total = 0;
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    total += value.length;
    if (total > TOPE_ENVIO) {
      await lector.cancel().catch(() => {});
      throw new Rechazo("envio_demasiado_grande");
    }
    trozos.push(value);
  }
  // Un solo trozo (lo habitual con el cuerpo ya en memoria): sin copia.
  if (trozos.length === 1) return trozos[0];
  const bytes = new Uint8Array(total);
  let desde = 0;
  for (const trozo of trozos) {
    bytes.set(trozo, desde);
    desde += trozo.length;
  }
  return bytes;
}

function leerPartes(bytes, tipo) {
  const partes = leerMultipart(bytes, tipo);
  if (partes === null) throw new Rechazo("fuera_de_contrato");
  const avisos = [];
  const fotos = [];
  for (const parte of partes) {
    // El nombre de fichero de una foto no se lee: solo si la parte es un fichero.
    if (parte.nombre === "aviso" && !parte.fichero) avisos.push(parte.datos);
    else if (parte.nombre === "foto" && parte.fichero) fotos.push(parte.datos);
    else throw new Rechazo("fuera_de_contrato");
  }
  // Exactamente una parte `aviso` y como mucho 2 `foto` (el mismo tope en los dos contratos);
  // el mínimo de fotos depende del contrato y se comprueba al despachar.
  if (avisos.length !== CONTRATO.partes.aviso) throw new Rechazo("fuera_de_contrato");
  if (fotos.length > CONTRATO.partes.foto_max) throw new Rechazo("fuera_de_contrato");
  return { texto: avisos[0], fotos };
}

// Lee el JSON de la parte `aviso` y despacha por `contrato`. Todo rechazo es `fuera_de_contrato`.
function leerAviso(bytes, numeroFotos, ahora) {
  if (bytes.length > CONTRATO.tope_aviso_bytes) throw new Rechazo("fuera_de_contrato");
  let objeto;
  try {
    objeto = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    throw new Rechazo("fuera_de_contrato");
  }
  const contrato = typeof objeto === "object" && objeto !== null ? objeto.contrato : undefined;
  if (contrato === CONTRATO.version) {
    if (numeroFotos < CONTRATO.partes.foto_min) throw new Rechazo("fuera_de_contrato");
    const resultado = validarAviso(objeto, ahora);
    if (!resultado.ok) throw new Rechazo("fuera_de_contrato");
    return { ...resultado, uso: false };
  }
  if (contrato === CONTRATO_USO.version) {
    const resultado = validarAvisoUso(objeto, ahora);
    if (!resultado.ok) throw new Rechazo("fuera_de_contrato");
    if (resultado.aviso.fotos.length !== numeroFotos) throw new Rechazo("fuera_de_contrato");
    return { ...resultado, uso: true };
  }
  throw new Rechazo("fuera_de_contrato");
}

function leerFotos(partes) {
  const fotos = [];
  for (const bytes of partes) {
    // Solo los bytes: ni el nombre ni el `Content-Type` de la parte se leen.
    if (bytes.length > CONTRATO.tope_foto_bytes) throw new Rechazo("foto_no_valida");
    const inspeccion = inspeccionarJpeg(bytes);
    if (!inspeccion.ok) throw new Rechazo("foto_no_valida");
    fotos.push({ bytes, ancho: inspeccion.ancho, alto: inspeccion.alto });
  }
  return fotos;
}

async function procesar(request, env, deps) {
  const ruta = new URL(request.url).pathname;
  if (ruta !== RUTA) throw new Rechazo("no_encontrado");
  if (request.method !== "POST" && request.method !== "OPTIONS") {
    throw new Rechazo("metodo_no_permitido");
  }
  if (request.headers.get("Origin") !== env.ORIGEN_PERMITIDO) {
    throw new Rechazo("origen_no_permitido");
  }
  if (request.method === "OPTIONS") return preflight(env);

  const tipo = request.headers.get("Content-Type") ?? "";
  if (frontera(tipo) === null) throw new Rechazo("tipo_no_permitido");
  const longitud = request.headers.get("Content-Length");
  if (longitud === null || !/^[0-9]{1,12}$/.test(longitud)) throw new Rechazo("falta_longitud");
  if (Number(longitud) > TOPE_ENVIO) throw new Rechazo("envio_demasiado_grande");

  const ahora = deps.ahora();
  const bytes = await leerConTope(request);
  const partes = leerPartes(bytes, tipo);
  const contrato = leerAviso(partes.texto, partes.fotos.length, ahora);
  const fotos = leerFotos(partes.fotos);

  const turnstile = await deps.verificarTurnstile(contrato.turnstile);
  if (turnstile === "caido") throw new Rechazo("no_disponible");
  if (turnstile !== "ok") throw new Rechazo("verificacion_fallida");

  const ip = ipDe(request);
  if (ip === null) throw new Rechazo("no_disponible");
  const bucket = env.PENDIENTES;
  const dia = diaUtc(ahora);
  const huella = await huellaIp(env.LIMITE_SECRETO, dia, ip);
  if (contrato.uso) return guardarUso({ env, deps, contrato, fotos, ahora, ip, huella });
  const limites = await comprobarLimites(bucket, env, huella, dia);
  if (!limites.permitido) throw new Rechazo("limite_diario");

  const huellas = await Promise.all(fotos.map((foto) => sha256Hex(foto.bytes)));
  fotos.forEach((foto, k) => {
    foto.sha256 = huellas[k];
  });
  const codigo = await codigoLibre(bucket, deps.aleatorio);
  if (codigo === null) throw new Rechazo("no_disponible");
  await guardarAviso(
    bucket,
    {
      codigo,
      aviso: contrato.aviso,
      fotos,
      correo: contrato.correo,
      recibido: recibidoUtc(ahora),
    },
    () => incrementar(bucket, limites),
  );
  return creado(codigo, env);
}

// Pasos 8 y 9 de un aviso de uso (historia #498, ADR 0098): los límites de #368 más uno por
// origen, tramo y día, y la escritura bajo los subprefijos `uso/`.
async function guardarUso({ env, deps, contrato, fotos, ahora, ip, huella }) {
  const bucket = env.PENDIENTES;
  const dia = diaUtc(ahora);
  const huellaTramo = await huellaIpTramo(env.LIMITE_SECRETO, dia, ip, contrato.aviso);
  const limites = await comprobarLimitesUso(bucket, env, huella, huellaTramo, dia);
  if (!limites.permitido) throw new Rechazo("limite_diario");

  const huellas = await Promise.all(fotos.map((foto) => sha256Hex(foto.bytes)));
  fotos.forEach((foto, k) => {
    foto.sha256 = huellas[k];
  });
  const codigo = await codigoLibreUso(bucket, deps.aleatorio);
  if (codigo === null) throw new Rechazo("no_disponible");
  await guardarAvisoUso(
    bucket,
    {
      codigo,
      aviso: contrato.aviso,
      fotos,
      correo: contrato.correo,
      recibido: recibidoUtc(ahora),
    },
    () => incrementarUso(bucket, limites),
  );
  return creado(codigo, env);
}

export async function manejar(request, env, deps) {
  try {
    return await procesar(request, env, deps);
  } catch (fallo) {
    if (fallo instanceof Rechazo) return error(fallo.codigo, env);
    return error("no_disponible", env);
  }
}
