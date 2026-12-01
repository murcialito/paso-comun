// Medición de visitas del visor (historia #480, ADR 0095). Puro: sin imports, sin DOM, sin red, sin
// almacenamiento y sin leer el entorno del navegador. app.js le inyecta lo que hace falta (el
// nombre de host, las preferencias de privacidad, si el modo recorrer está activo, el referente y
// la función que hace la petición) y es el único que llama a la red.
//
// Qué se envía: una visita por carga (`p=/` y, si se llega desde otro sitio, `r` con su nombre de
// host) y, en cada cambio del enlace, un evento con nombre propio (`e=true`). Nunca la consulta de
// la URL, la dirección completa, el título, el tamaño de pantalla, una posición ni un dato de avisos.

// Mismas expresiones que enlace.js (copiadas, sin importar: un test compara las dos).
const INE = /^\d{5}$/;
const FICHA = /^[0-9a-f]{16}$/;
const VIA = /^[0-9A-Z]{7}(?:,\d{1,2})?$/;

// Nombres de evento que puede producir `eventoDeEstado` (y nada más llega a `urlDeMedicion`).
const EVENTO = /^(?:municipio-\d{5}|ficha-[0-9a-f]{16}|via-[0-9A-Z]{7}(?:-\d{1,2})?)$/;
const HOST = /^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$/;
const OPCIONES_URL = new Set(["ruta", "evento", "referente"]);

// Nombre del evento de un estado del enlace (el objeto de leerEnlace/escribirEnlace) o null.
export function eventoDeEstado({ municipio = null, tramo = null } = {}) {
  if (typeof municipio !== "string" || !INE.test(municipio)) return null;
  if (tramo === null) return `municipio-${municipio}`;
  if (typeof tramo !== "string") return null;
  if (FICHA.test(tramo)) return `ficha-${tramo}`;
  if (VIA.test(tramo)) return `via-${tramo.replace(",", "-")}`;
  return null;
}

// ¿Se puede medir? Todo inyectado (CA9 y CA6): solo con el interruptor encendido, en el dominio
// exacto, sin navegador automatizado, sin Global Privacy Control ni «Do Not Track» y fuera del
// modo recorrer.
export function puedeMedir({ activa, dominio, hostname, webdriver, gpc, dnt, recorriendo } = {}) {
  return (
    activa === true &&
    typeof dominio === "string" &&
    dominio !== "" &&
    hostname === dominio &&
    webdriver !== true &&
    gpc !== true &&
    dnt !== "1" &&
    recorriendo !== true
  );
}

// Nombre de host del referente si es de otro sitio; si no, null (CA10).
export function hostReferente(referrer, dominio) {
  if (typeof referrer !== "string" || referrer === "") return null;
  let url;
  try {
    url = new URL(referrer);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  const host = url.hostname.toLowerCase();
  if (host === "" || host === dominio || !HOST.test(host)) return null;
  return host;
}

// URL de la petición. Lista blanca de parámetros: p, e y r (CA6). Lanza ante cualquier otra cosa.
export function urlDeMedicion(endpoint, opciones = {}) {
  for (const clave of Object.keys(opciones)) {
    if (!OPCIONES_URL.has(clave)) throw new Error(`opción de medición no admitida: ${clave}`);
  }
  const { ruta, evento = false, referente = null } = opciones;
  if (typeof endpoint !== "string") throw new Error("sin endpoint de medición");
  const base = new URL(endpoint);
  if (base.protocol !== "https:" || base.search !== "" || base.hash !== "") {
    throw new Error("endpoint de medición no válido");
  }
  const parametros = new URLSearchParams();
  if (evento === true) {
    if (typeof ruta !== "string" || !EVENTO.test(ruta)) throw new Error("evento no válido");
    if (referente !== null) throw new Error("un evento no lleva referente");
    parametros.set("p", ruta);
    parametros.set("e", "true");
  } else if (evento === false) {
    if (ruta !== "/") throw new Error("la visita solo admite la ruta /");
    parametros.set("p", "/");
    if (referente !== null) {
      if (typeof referente !== "string" || !HOST.test(referente)) throw new Error("referente no válido");
      parametros.set("r", referente);
    }
  } else {
    throw new Error("evento debe ser true o false");
  }
  return `${endpoint}?${parametros.toString()}`;
}

// Contador por carga de página, solo en memoria: cada nombre una vez y como mucho `maximo` en total.
export function crearRegistroEventos(maximo) {
  const vistos = new Set();
  return {
    admitir(nombre) {
      if (vistos.has(nombre) || vistos.size >= maximo) return false;
      vistos.add(nombre);
      return true;
    },
  };
}

// Medidor de una carga de página. `entorno()` devuelve { hostname, webdriver, gpc, dnt, recorriendo,
// referrer } y se lee en CADA envío; `enviar(url)` hace la petición (en app.js). Nada sale de aquí:
// ni excepciones ni promesas rechazadas (CA2), y no hay reintentos.
export function crearMedidor({ config, activa, entorno, enviar }) {
  const registro = crearRegistroEventos(config.maxEventos);
  let visitaEnviada = false;

  function permitido(e) {
    return (
      typeof config.endpoint === "string" &&
      puedeMedir({
        activa,
        dominio: config.dominio,
        hostname: e.hostname,
        webdriver: e.webdriver,
        gpc: e.gpc,
        dnt: e.dnt,
        recorriendo: e.recorriendo,
      })
    );
  }

  function mandar(url) {
    try {
      const resultado = enviar(url);
      if (resultado !== null && typeof resultado?.then === "function") resultado.then(undefined, () => {});
    } catch {
      // Bloqueada o sin red: el visor sigue igual y no se reintenta.
    }
  }

  return {
    visita() {
      if (visitaEnviada) return;
      try {
        const e = entorno();
        if (!permitido(e)) return;
        visitaEnviada = true;
        const referente = hostReferente(e.referrer, config.dominio);
        mandar(urlDeMedicion(config.endpoint, { ruta: "/", referente }));
      } catch {
        // Nunca rompe la carga.
      }
    },
    estado(estado) {
      try {
        const nombre = eventoDeEstado(estado);
        if (nombre === null) return;
        if (!permitido(entorno())) return;
        if (!registro.admitir(nombre)) return;
        mandar(urlDeMedicion(config.endpoint, { ruta: nombre, evento: true }));
      } catch {
        // Nunca rompe el visor.
      }
    },
  };
}
