// Dobles de R2 y de Turnstile para los tests del Worker (historia #368, CA8).

function aBytes(valor) {
  if (valor instanceof Uint8Array) return new Uint8Array(valor);
  if (valor instanceof ArrayBuffer) return new Uint8Array(valor.slice(0));
  if (typeof valor === "string") return new TextEncoder().encode(valor);
  throw new Error("valor no admitido por el doble de R2");
}

function objetoR2(clave, bytes, opciones) {
  return {
    key: clave,
    size: bytes.length,
    httpMetadata: opciones?.httpMetadata,
    customMetadata: opciones?.customMetadata,
    async text() {
      return new TextDecoder().decode(bytes);
    },
    async arrayBuffer() {
      return bytes.slice().buffer;
    },
  };
}

// Bucket en memoria. Registra cada operación en `operaciones` (para CA9). `fallarEn: n` hace
// fallar la n-ésima escritura (1 = la primera); `fallarLecturas` hace fallar get y head.
export function crearBucketMemoria({ fallarEn = null, fallarLecturas = false, previos = {} } = {}) {
  const objetos = new Map();
  const opciones = new Map();
  for (const [clave, valor] of Object.entries(previos)) objetos.set(clave, aBytes(valor));
  const operaciones = [];
  let escrituras = 0;
  return {
    objetos,
    opciones,
    operaciones,
    async put(clave, valor, opts) {
      operaciones.push({ op: "put", clave });
      escrituras += 1;
      if (fallarEn !== null && escrituras === fallarEn) throw new Error("fallo simulado de R2");
      objetos.set(clave, aBytes(valor));
      opciones.set(clave, opts ?? {});
      return objetoR2(clave, objetos.get(clave), opts);
    },
    async get(clave) {
      operaciones.push({ op: "get", clave });
      if (fallarLecturas) throw new Error("fallo simulado de R2");
      return objetos.has(clave) ? objetoR2(clave, objetos.get(clave), opciones.get(clave)) : null;
    },
    async head(clave) {
      operaciones.push({ op: "head", clave });
      if (fallarLecturas) throw new Error("fallo simulado de R2");
      return objetos.has(clave) ? objetoR2(clave, objetos.get(clave), opciones.get(clave)) : null;
    },
    async delete(clave) {
      operaciones.push({ op: "delete", clave });
      objetos.delete(clave);
    },
    texto(clave) {
      return new TextDecoder().decode(objetos.get(clave));
    },
  };
}

// Verificador de Turnstile falso: devuelve siempre `resultado` y registra los tokens.
export function crearTurnstileFalso(resultado = "ok") {
  const tokens = [];
  const verificar = async (token) => {
    tokens.push(token);
    return resultado;
  };
  verificar.tokens = tokens;
  return verificar;
}

// `fetch` falso para probar `turnstile.js` sin red: registra las peticiones y responde lo dado.
export function crearFetchFalso(responder) {
  const peticiones = [];
  const pedir = async (url, opciones) => {
    peticiones.push({ url, opciones });
    return responder(url, opciones);
  };
  pedir.peticiones = peticiones;
  return pedir;
}
