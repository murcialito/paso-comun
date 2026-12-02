// Escritura de un aviso de uso en el bucket privado (historia #498, ADR 0098).
//
// Objetos de un aviso de uso, todos bajo subprefijos `uso/` de los prefijos que ya tienen regla de
// ciclo de vida (`pendientes/` 88 días, `contacto/` 119), así que no hay reglas nuevas:
//   pendientes/uso/<código>/foto-1.jpg, foto-2.jpg   (opcionales; sha256 de R2, image/jpeg)
//   contacto/uso/<código>.json                       (solo si hay correo; aparte del aviso)
//   pendientes/uso/<código>/aviso.json               (el último, cuando lo demás está guardado)
// La moderación de `aviso@1` (#428) solo mira `pendientes/<código>/` con el código en forma
// `XXXX-XXXX-XXXX`; `uso` no tiene esa forma, así que no ve estos avisos. `aviso.json` nunca lleva
// IP, huella, agente de usuario, token, nombre de fichero original, correo, punto ni texto libre.
// Si falla una escritura, se borra lo ya escrito de ese código.

import { claveAviso, INTENTOS_CODIGO } from "./almacen.js";
import { generarCodigo } from "./contrato.js";

export function claveAvisoUso(codigo) {
  return `pendientes/uso/${codigo}/aviso.json`;
}

export function claveFotoUso(codigo, n) {
  return `pendientes/uso/${codigo}/foto-${n}.jpg`;
}

export function claveContactoUso(codigo) {
  return `contacto/uso/${codigo}.json`;
}

// Un código que no esté en uso ni por un aviso con foto ni por uno de uso (el código es la
// credencial de borrado: no se comparte nunca entre los dos tipos), o `null` tras
// `INTENTOS_CODIGO` intentos.
export async function codigoLibreUso(bucket, aleatorio) {
  for (let intento = 0; intento < INTENTOS_CODIGO; intento += 1) {
    const codigo = generarCodigo(aleatorio);
    if ((await bucket.head(claveAviso(codigo))) !== null) continue;
    if ((await bucket.head(claveAvisoUso(codigo))) === null) return codigo;
  }
  return null;
}

// `aviso`: el que devuelve `validarAvisoUso` (con `fotos` = roles en orden de las partes).
// `fotos`: [{bytes, ancho, alto, sha256}] ya comprobadas, en el mismo orden. `despues`: escrituras
// que van tras el aviso (los contadores) y que, si fallan, también deshacen el aviso.
export async function guardarAvisoUso(bucket, { codigo, aviso, fotos, correo, recibido }, despues) {
  if (fotos.length !== aviso.fotos.length) throw new Error("fotos y roles no casan");
  const escritas = [];
  const poner = async (clave, valor, opciones) => {
    escritas.push(clave);
    await bucket.put(clave, valor, opciones);
  };
  try {
    const descritas = [];
    for (const [k, foto] of fotos.entries()) {
      const nombre = `foto-${k + 1}.jpg`;
      await poner(claveFotoUso(codigo, k + 1), foto.bytes, {
        sha256: foto.sha256,
        httpMetadata: { contentType: "image/jpeg" },
      });
      descritas.push({
        nombre,
        rol: aviso.fotos[k],
        sha256: foto.sha256,
        bytes: foto.bytes.length,
        ancho: foto.ancho,
        alto: foto.alto,
      });
    }
    const json = { httpMetadata: { contentType: "application/json" } };
    if (correo !== null) {
      await poner(claveContactoUso(codigo), JSON.stringify({ codigo, correo, recibido }), json);
    }
    const documento = {
      contrato: aviso.contrato,
      codigo,
      recibido,
      municipio: aviso.municipio,
      capa: aviso.capa,
      trail_public_id: aviso.trail_public_id,
      decada_desde: aviso.decada_desde,
      decada_hasta: aviso.decada_hasta,
      modo: [...aviso.modo],
      estado_actual: [...aviso.estado_actual],
      mayor_14: true,
      consentimiento_cita: aviso.consentimiento_cita,
      fotos: descritas,
      tiene_contacto: correo !== null,
    };
    await poner(claveAvisoUso(codigo), JSON.stringify(documento), json);
    if (despues) await despues();
  } catch (fallo) {
    for (const clave of escritas.reverse()) {
      try {
        await bucket.delete(clave);
      } catch {
        // Lo que no se pueda borrar caduca por el ciclo de vida.
      }
    }
    throw fallo;
  }
}
