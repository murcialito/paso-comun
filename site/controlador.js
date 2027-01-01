// Lógica del visor (historia #85, ADR 0037). Sin imports, sin `document` y sin la librería de
// mapas: el mapa, la carga de JSON y la vista se inyectan. Así se prueba con `node --test`.

const INE = /^\d{5}$/;

function rutaRelativaSegura(ruta) {
  return (
    typeof ruta === "string" &&
    ruta.length > 0 &&
    !ruta.startsWith("/") &&
    !ruta.includes("\\") &&
    !ruta.includes(":") &&
    !ruta.split("/").includes("..")
  );
}

function bboxValido(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4) return false;
  if (!bbox.every((n) => typeof n === "number" && Number.isFinite(n))) return false;
  const [oeste, sur, este, norte] = bbox;
  return oeste < este && sur < norte && sur >= -90 && norte <= 90 && oeste >= -180 && este <= 180;
}

// Historia #407: encuadres como [oeste, sur, este, norte] (EPSG:4326). Pura.
// Amplía la caja una fracción de su ancho y alto por cada lado.
export function ampliarBbox(bbox, margen) {
  const [oeste, sur, este, norte] = bbox;
  const dx = (este - oeste) * margen;
  const dy = (norte - sur) * margen;
  return [oeste - dx, sur - dy, este + dx, norte + dy];
}

// Dos cajas se cortan si comparten área o borde.
export function bboxesSeCortan(a, b) {
  return a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3];
}

// Municipios del índice (en su orden) cuyo `bbox` corta el encuadre ampliado. Pura.
export function municipiosEnZona(municipios, encuadre, margen = 0) {
  const caja = ampliarBbox(encuadre, margen);
  return municipios.filter((m) => bboxesSeCortan(m.bbox, caja));
}

// Valida `datos/indice.json` y devuelve la lista de municipios en el orden del índice.
// Lanza Error si la forma no es la del contrato de #84.
export function validarIndice(json) {
  if (json === null || typeof json !== "object" || !Array.isArray(json.municipios)) {
    throw new Error("índice sin lista «municipios»");
  }
  const vistos = new Set();
  return json.municipios.map((m, i) => {
    if (m === null || typeof m !== "object") throw new Error(`municipio ${i}: no es un objeto`);
    if (typeof m.ine !== "string" || !INE.test(m.ine)) throw new Error(`municipio ${i}: ine`);
    if (vistos.has(m.ine)) throw new Error(`municipio ${i}: ine repetido ${m.ine}`);
    vistos.add(m.ine);
    if (typeof m.nombre !== "string" || m.nombre.trim() === "") {
      throw new Error(`municipio ${m.ine}: nombre`);
    }
    if (!bboxValido(m.bbox)) throw new Error(`municipio ${m.ine}: bbox`);
    if (m.capas === null || typeof m.capas !== "object" || Array.isArray(m.capas)) {
      throw new Error(`municipio ${m.ine}: capas`);
    }
    const capas = {};
    for (const [id, ruta] of Object.entries(m.capas)) {
      if (!rutaRelativaSegura(ruta)) throw new Error(`municipio ${m.ine}: ruta de ${id}`);
      capas[id] = ruta;
    }
    return { ine: m.ine, nombre: m.nombre, bbox: [...m.bbox], capas };
  });
}

// Tamaño legible en español («812 bytes», «12,3 KB», «1,4 MB»).
export function tamanoLegible(bytes) {
  if (bytes < 1024) return `${bytes} bytes`;
  const unidad = bytes < 1024 * 1024 ? [1024, "KB"] : [1024 * 1024, "MB"];
  return `${(bytes / unidad[0]).toFixed(1).replace(".", ",")} ${unidad[1]}`;
}

// Valida `datos/kit/indice.json` (historia #223, contrato de #213). A diferencia de
// `validarIndice`, DESCARTA en vez de lanzar: una entrada con `ine` no válido o repetido, una
// clave fuera de `config.kit.formatos`, una ruta no segura o unos bytes que no sean un entero
// no negativo se ignoran, y nunca llegan a un enlace. Una entrada sin ningún fichero válido
// también se descarta. Lanza Error solo si el documento no tiene la forma básica.
export function validarIndiceKit(json, config) {
  if (json === null || typeof json !== "object" || !Array.isArray(json.municipios)) {
    throw new Error("índice del kit sin lista «municipios»");
  }
  const formatos = config.kit.formatos;
  const idsCapa = new Set(config.capas.map((c) => c.id));
  const nombres = (lista) =>
    Array.isArray(lista) ? lista.filter((id) => typeof id === "string" && idsCapa.has(id)) : [];
  const kit = new Map();
  for (const m of json.municipios) {
    if (m === null || typeof m !== "object") continue;
    if (typeof m.ine !== "string" || !INE.test(m.ine) || kit.has(m.ine)) continue;
    if (m.ficheros === null || typeof m.ficheros !== "object" || Array.isArray(m.ficheros)) continue;
    const ficheros = [];
    for (const [clave, fichero] of Object.entries(m.ficheros)) {
      if (!Object.hasOwn(formatos, clave)) continue;
      if (fichero === null || typeof fichero !== "object") continue;
      if (!rutaRelativaSegura(fichero.ruta)) continue;
      if (!Number.isInteger(fichero.bytes) || fichero.bytes < 0) continue;
      ficheros.push({ clave, ruta: fichero.ruta, bytes: fichero.bytes });
    }
    if (ficheros.length === 0) continue;
    // El orden es el de la lista blanca, no el del fichero.
    ficheros.sort((a, b) => Object.keys(formatos).indexOf(a.clave) - Object.keys(formatos).indexOf(b.clave));
    kit.set(m.ine, {
      ine: m.ine,
      capas: nombres(m.capas),
      capasNoPublicadas: nombres(m.capas_no_publicadas),
      ficheros,
    });
  }
  return kit;
}

// Valida `datos/inventario.json` (historia #238, ADR 0144). Devuelve `{ cabecera, entradas }`
// (entradas: Map ine -> { estado, texto, enlace }) o `null` si el documento no vale: entonces la
// sección no se pinta y no se avisa a la persona. Todo o nada, como el publicador.
const ESTADOS_INVENTARIO = new Set(["sin_localizar", "publicado", "solicitado"]);
const ENLACE_HTTPS = /^https:\/\/\S+$/;
const textoNoVacio = (v) => typeof v === "string" && v.trim() !== "";
export function validarInventario(documento, config) {
  if (!documento || typeof documento !== "object" || Array.isArray(documento)) return null;
  if (documento.formato !== config.inventario.formato) return null;
  const { titulo, aviso, rotulo_enlace: rotuloEnlace, municipios } = documento;
  if (![titulo, aviso, rotuloEnlace].every(textoNoVacio)) return null;
  if (!Array.isArray(municipios)) return null;
  const entradas = new Map();
  for (const m of municipios) {
    if (!m || typeof m !== "object") return null;
    if (typeof m.ine !== "string" || !INE.test(m.ine) || entradas.has(m.ine)) return null;
    if (!ESTADOS_INVENTARIO.has(m.estado) || !textoNoVacio(m.texto)) return null;
    const publicado = m.estado === "publicado";
    if (publicado && !(typeof m.enlace === "string" && ENLACE_HTTPS.test(m.enlace))) return null;
    if (!publicado && m.enlace !== undefined) return null;
    entradas.set(m.ine, { estado: m.estado, texto: m.texto, enlace: publicado ? m.enlace : null });
  }
  return { cabecera: { titulo, aviso, rotuloEnlace }, entradas };
}

// Modelo de la sección «Kit de campo» para la vista, o null si el municipio no tiene kit.
export function modeloKit(entrada, municipio, config) {
  if (!entrada) return null;
  const nombreCapa = (id) => config.capas.find((c) => c.id === id)?.kitNombre ?? id;
  return {
    municipio: municipio.nombre,
    capas: entrada.capas.map(nombreCapa),
    capasNoPublicadas: entrada.capasNoPublicadas.map(nombreCapa),
    enlaces: entrada.ficheros.map((f) => ({
      clave: f.clave,
      href: config.kit.base + f.ruta,
      archivo: `${entrada.ine}-${f.ruta.split("/").at(-1)}`,
      rotulo: config.kit.formatos[f.clave].replaceAll("{tamano}", tamanoLegible(f.bytes)),
    })),
  };
}

// Historia #886: función pura. Si la lista trae las frases de todas las capas de `unida.ids`,
// las sustituye por `unida.texto` en el lugar de la primera; si falta alguna, no toca nada.
export function unirAtribuciones(lista, config, unida) {
  if (!unida) return lista;
  const frases = unida.ids.map((id) => config.capas.find((c) => c.id === id)?.atribucion);
  if (frases.some((f) => f === undefined || !lista.includes(f))) return lista;
  const primera = lista.findIndex((t) => frases.includes(t));
  return lista.flatMap((t, i) => (i === primera ? [unida.texto] : frases.includes(t) ? [] : [t]));
}

// Capas cuya atribución se muestra: cargadas en el mapa y activas, sin las derivadas cuya fuente
// ya está (historia #825: comparten la atribución de su fuente; no se repite).
function capasAtribuidas(config, estado) {
  return config.capas
    .filter((capa) => {
      const e = estado.capas[capa.id];
      return Boolean(e && e.cargada && e.visible);
    })
    .filter((capa) => {
      const fuente = capa.datosDe === undefined ? undefined : estado.capas[capa.datosDe];
      return !(fuente && fuente.cargada && fuente.visible);
    });
}

// Lista completa de atribuciones a mostrar: las del fondo activo siempre, la de la cobertura
// si está dibujada, y la de cada capa solo si está cargada en el mapa y activa.
export function atribucionesVisibles(config, estado) {
  const fondo = config.fondos.find((f) => f.id === estado.fondo) ?? config.fondos[0];
  const deCapas = capasAtribuidas(config, estado).map((capa) => capa.atribucion);
  const cobertura = estado.cobertura ? [config.cobertura.atribucion] : [];
  // Historia #864: la del vuelo de la cortina, literal del SCNE, junto a la del fondo (la ortofoto).
  const cortina = typeof estado.cortina?.atribucion === "string" ? [estado.cortina.atribucion] : [];
  return unirAtribuciones([...cortina, ...fondo.atribuciones, ...cobertura, ...deCapas], config, config.atribucionUnida);
}

// Historia #1126 (CA9): entidad de la atribución de un vuelo, por el dominio con que acaba (tabla
// cerrada de `config.historia.entidades`); sin dominio conocido, la atribución entera.
export function entidadDelVuelo(config, atribucion) {
  const fila = (config.historia?.entidades ?? []).find((e) => atribucion.trimEnd().endsWith(e.dominio));
  return fila ? fila.entidad : atribucion;
}

// Historia #1126 (CA9): entidades de las atribuciones visibles, sin repetir y en el mismo orden (el
// vuelo de la cortina, el fondo, la cobertura y las capas), para la línea compacta en móvil. Mismo
// filtro que `atribucionesVisibles`: ninguna atribución se queda sin su entidad.
export function entidadesVisibles(config, estado) {
  const fondo = config.fondos.find((f) => f.id === estado.fondo) ?? config.fondos[0];
  const lista = [
    ...(typeof estado.cortina?.atribucion === "string" ? [entidadDelVuelo(config, estado.cortina.atribucion)] : []),
    fondo.entidad,
    ...(estado.cobertura ? [config.cobertura.entidad] : []),
    ...capasAtribuidas(config, estado).map((capa) => capa.entidad),
  ];
  return lista.filter((t, i) => typeof t === "string" && t !== "" && lista.indexOf(t) === i);
}

// Texto sin tildes ni mayúsculas, para buscar «chinchon» y encontrar «Chinchón».
export function normalizar(texto) {
  return String(texto)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

// Municipios cubiertos que casan con lo escrito: primero los que empiezan por ello, luego los
// que lo contienen; sin texto, todos en el orden del índice.
export function filtrarMunicipios(municipios, consulta) {
  const q = normalizar(consulta ?? "");
  if (q === "") return [...municipios];
  const empiezan = [];
  const contienen = [];
  for (const m of municipios) {
    const nombre = normalizar(m.nombre);
    if (nombre.startsWith(q) || m.ine === q) empiezan.push(m);
    else if (nombre.includes(q)) contienen.push(m);
  }
  return [...empiezan, ...contienen];
}

// Sustituye «{n}» en una plantilla de config.js.
export function conNumero(plantilla, n) {
  return String(plantilla).replaceAll("{n}", String(n));
}

// Ficha de un trazado: SOLO título y fuente de la capa y, si la capa lo define, el nombre del
// trazado. Cualquier otra propiedad del dato se ignora (CA6).
export function fichaDe(capa, propiedades) {
  const ficha = { titulo: capa.titulo, fuente: capa.fuente };
  if (capa.propiedadNombre && propiedades !== null && typeof propiedades === "object") {
    const nombre = propiedades[capa.propiedadNombre];
    if (typeof nombre === "string" && nombre.trim() !== "") ficha.nombre = nombre.trim();
  }
  // Historia #633: rótulo del subtipo solo si es una clave propia de la tabla de la capa; nunca el
  // valor crudo ni ninguna otra propiedad.
  if (capa.propiedadSubtipo && capa.rotulosSubtipo && propiedades !== null && typeof propiedades === "object") {
    const subtipo = propiedades[capa.propiedadSubtipo];
    if (typeof subtipo === "string" && Object.hasOwn(capa.rotulosSubtipo, subtipo)) {
      ficha.nombre = capa.rotulosSubtipo[subtipo];
    }
  }
  // Historia #226: número de catálogo, solo si la capa nombra su propiedad.
  if (capa.propiedadCodigo && propiedades !== null && typeof propiedades === "object") {
    const codigo = propiedades[capa.propiedadCodigo];
    if (typeof codigo === "string" && codigo.trim() !== "") ficha.codigo = codigo.trim();
    else if (typeof codigo === "number" && Number.isFinite(codigo)) ficha.codigo = String(codigo);
  }
  // Historia #355: texto aprobado de la ficha, de la configuración y no del dato.
  if (typeof capa.textoFicha === "string" && capa.textoFicha.trim() !== "") ficha.texto = capa.textoFicha;
  // Historia #402: campos de la ficha que la capa nombra, en su orden y solo esos. Valores como
  // texto; una cadena vacía o de otro tipo no se pinta.
  if (Array.isArray(capa.camposFicha) && propiedades !== null && typeof propiedades === "object") {
    const campos = [];
    for (const c of capa.camposFicha) {
      const v = propiedades[c.propiedad];
      if (typeof v !== "string" || v.trim() === "") continue;
      campos.push({ rotulo: c.rotulo, valor: c.fecha ? fechaLegible(v) : v.trim(), comillas: c.comillas === true });
    }
    if (campos.length > 0) ficha.campos = campos;
  }
  return ficha;
}

// Historia #405: `site/datos/vias.json` (`via_por_cd_vp@1`, ADR 0083). Devuelve el índice
// `(municipio, id del trozo) -> vía` y el aviso de la raíz, o `null` si el fichero no tiene la forma
// o el método esperados (la ficha de la vía no se ofrece; la del trazado sigue). No lee geometría.
export function validarVias(json, config) {
  if (json === null || typeof json !== "object" || json.metodo !== config.fichaVia.metodo) return null;
  if (!Array.isArray(json.vias) || typeof json.aviso !== "string" || json.aviso.trim() === "") return null;
  const porTrozo = new Map();
  const nombrePorId = new Map(); // historia #460: `vp-…` -> nombre, para la línea «Vía …» del tramo
  const porId = new Map(); // historia #865: `vp-…` -> vía (selector y cinta del modo Ruta)
  for (const via of json.vias) {
    if (via === null || typeof via !== "object" || !Array.isArray(via.trozos)) continue;
    if (typeof via.id === "string" && typeof via.nombre === "string" && via.nombre.trim() !== "") {
      nombrePorId.set(via.id, via.nombre.trim());
      if (Array.isArray(via.municipios)) porId.set(via.id, via);
    }
    for (const trozo of via.trozos) {
      if (trozo === null || typeof trozo !== "object") continue;
      if (typeof trozo.municipio !== "string" || typeof trozo.id !== "string") continue;
      porTrozo.set(`${trozo.municipio}|${trozo.id}`, via);
    }
  }
  return { aviso: json.aviso.trim(), porTrozo, nombrePorId, porId };
}

const conMiles = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");

const cadenaNoVacia = (v) => (typeof v === "string" && v.trim() !== "" ? v.trim() : null);
const HTTPS_ESTRICTO = /^https:\/\/\S+$/;
const urlSegura = (v) => (typeof v === "string" && HTTPS_ESTRICTO.test(v.trim()) ? v.trim() : null);
const esObjeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

// Historia #524: una ruta del propio sitio (relativa, sin esquema, sin `//`, sin `..`, sin barras
// invertidas ni espacios). Cualquier otra cosa no se pinta como enlace.
const RUTA_PROPIA = /^(?!.*(?:\.\.|\/\/|\\))[A-Za-z0-9][A-Za-z0-9._\-/]*(?:#[A-Za-z0-9_-]+)?$/;
export function rutaPropiaValida(ruta) {
  return typeof ruta === "string" && RUTA_PROPIA.test(ruta);
}

// «AAAA-MM-DD» -> «DD-MM-AAAA» (como las fechas de las órdenes); cualquier otra forma, tal cual.
function fechaLegible(valor) {
  const f = cadenaNoVacia(valor);
  if (f === null) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(f);
  return m ? `${m[3]}-${m[2]}-${m[1]}` : f;
}

// Historia #524: texto del tipo de vía (`divulgacion_tipo`, #522), ya aprobado en el dato. Campo
// ausente (vias.json anterior) -> `null` (no se pinta la sección). Presente pero sin la forma
// esperada -> «sin dato», nunca se infiere.
function tipoDivulgado(valor, textos) {
  if (valor === undefined) return null;
  const texto = esObjeto(valor) ? cadenaNoVacia(valor.texto) : null;
  if (texto === null) return { texto: textos.tipoSinDato, fuente: null };
  let fuente = null;
  if (esObjeto(valor.fuente)) {
    const norma = cadenaNoVacia(valor.fuente.norma);
    const articulo = cadenaNoVacia(valor.fuente.articulo);
    const rotulo = [norma, articulo].filter((x) => x !== null).join(", ");
    if (rotulo !== "") fuente = { texto: rotulo, url: urlSegura(valor.fuente.url) };
  }
  return { texto, fuente };
}

// Historia #524: anchura legal (`anchura_legal`, #469). El texto aprobado va tal cual; cada anchura
// aporta solo la cita de su orden (identificador, fecha y enlace al boletín).
function anchuraDivulgada(valor, textos) {
  const texto = esObjeto(valor) ? cadenaNoVacia(valor.texto) : null;
  if (texto === null) return { texto: textos.anchura, ordenes: [] };
  const ordenes = [];
  for (const a of Array.isArray(valor.anchuras) ? valor.anchuras : []) {
    const o = esObjeto(a) ? a.orden : null;
    if (!esObjeto(o)) continue;
    const identificador = cadenaNoVacia(o.identificador);
    if (identificador === null) continue;
    ordenes.push({
      texto: [cadenaNoVacia(o.boletin), identificador].filter((x) => x !== null).join(" "),
      fecha: fechaLegible(o.fecha),
      url: urlSegura(o.url),
    });
  }
  return { texto, ordenes };
}

// Historia #524: estado jurídico (`estado_juridico`, #523). Cada estado con su texto aprobado y sus
// actos citados. Campo ausente -> `null`; presente sin ningún estado válido -> «sin datos».
function estadoDivulgado(valor, textos) {
  if (valor === undefined) return null;
  const estados = [];
  const entradas = Array.isArray(valor) ? valor : [];
  // Si ningún tramo de la vía tiene estado, se dice con la frase completa (#1146), no con la del dato.
  if (entradas.every((e) => !esObjeto(e) || e.estado === "sin_datos")) {
    return [{ texto: textos.estadoSinDatos, actos: [] }];
  }
  for (const e of entradas) {
    const texto = esObjeto(e) ? cadenaNoVacia(e.texto) : null;
    if (texto === null) continue;
    const actos = [];
    for (const a of Array.isArray(e.actos) ? e.actos : []) {
      if (!esObjeto(a)) continue;
      const cita = cadenaNoVacia(a.cita);
      const tipo = cadenaNoVacia(a.tipo);
      if (cita === null && tipo === null) continue;
      actos.push({
        tipo: tipo === null ? null : (textos.tiposActo[tipo] ?? tipo.replaceAll("_", " ")),
        fecha: fechaLegible(a.fecha),
        cita,
        url: urlSegura(a.url),
      });
    }
    estados.push({ texto, actos });
  }
  return estados.length > 0 ? estados : [{ texto: textos.estadoSinDatos, actos: [] }];
}

// Relatos (historia #1112, `relatos@1`, ADR 0180). Se descarta, sin romper, lo que no tiene la forma
// esperada: un relato sin título o sin fragmentos útiles, un fragmento de otro tipo, sin texto o sin
// ninguna fuente con nombre. Las URL se filtran al pintar (`relatoModelo`), no aquí.
const TIPOS_FRAGMENTO = ["documentado", "tradicion"];
const textoLleno = (v) => (typeof v === "string" && v.trim() !== "" ? v.trim() : null);
const fuentesRelato = (lista) =>
  (Array.isArray(lista) ? lista : []).filter((f) => esObjeto(f) && textoLleno(f.nombre) !== null);

function relatoValido(relato) {
  if (!esObjeto(relato)) return null;
  const titulo = textoLleno(relato.titulo);
  const fragmentos = (Array.isArray(relato.fragmentos) ? relato.fragmentos : []).flatMap((f) => {
    if (!esObjeto(f) || !TIPOS_FRAGMENTO.includes(f.tipo)) return [];
    const texto = textoLleno(f.texto);
    const fuentes = fuentesRelato(f.fuentes);
    return texto === null || fuentes.length === 0 ? [] : [{ tipo: f.tipo, texto, fuentes }];
  });
  if (titulo === null || fragmentos.length === 0) return null;
  const noLocalizado = (Array.isArray(relato.no_localizado) ? relato.no_localizado : []).flatMap((n) => {
    const que = esObjeto(n) ? textoLleno(n.que) : null;
    return que === null ? [] : [{ que, fuentes: fuentesRelato(n.fuentes) }];
  });
  return { titulo, fragmentos, noLocalizado };
}

export function validarRelatos(json, config) {
  if (!esObjeto(json) || json.formato !== config.relatos.formato || !esObjeto(json.vias)) return null;
  const porVia = new Map();
  for (const [id, relato] of Object.entries(json.vias)) {
    const valido = relatoValido(relato);
    if (valido !== null) porVia.set(id, valido);
  }
  return { red: relatoValido(json.red), porVia };
}

// Lo que pinta la vista. Sin marca de validación de los textos fijos no hay modelo.
export function relatoModelo(relato, config) {
  if (!config.relatos?.validacion || !esObjeto(relato)) return null;
  const textos = config.relatos.textos;
  const fuente = (f) => {
    const licencia = Object.hasOwn(textos.licencias, f.tipo) ? textos.licencias[f.tipo] : textoLleno(f.licencia);
    const fecha = /^(\d{4})-(\d{2})-(\d{2})$/.exec(f.consultado ?? "");
    const consultado = fecha === null ? null : textos.consultado.replace("{fecha}", () => `${fecha[3]}/${fecha[2]}/${fecha[1]}`);
    return {
      nombre: f.nombre.trim(),
      detalle: [licencia, consultado].filter((x) => x).join(" · "),
      url: urlSegura(f.url),
    };
  };
  const fuentes = (lista) => lista.map(fuente);
  const delTipo = (tipo) =>
    relato.fragmentos.filter((f) => f.tipo === tipo).map((f) => ({ texto: f.texto, fuentes: fuentes(f.fuentes) }));
  return {
    titulo: relato.titulo,
    documentado: delTipo("documentado"),
    tradicion: delTipo("tradicion"),
    noLocalizado: relato.noLocalizado.map((n) => ({
      texto: textos.noLocalizado.replace("{que}", () => n.que.replace(/\.+$/, "")),
      fuentes: fuentes(n.fuentes),
    })),
    aviso: textos.aviso,
    rotulos: textos,
  };
}

// Ficha de una vía pecuaria entera (historia #405). Pura: los textos salen de config.js y solo el
// aviso sale del dato. Los municipios salen de `via.municipios` (sin astillas), en el orden del
// índice. Sin municipios (solo astillas) o sin forma esperada: `null` y se cae a la ficha del trazado.
// Historia #524: tipo, anchura legal y estado jurídico salen YA redactados del dato; aquí solo se copian.
export function fichaVia(via, municipios, aviso, config, contextoRetirado = null, relato = null) {
  if (via === null || typeof via !== "object" || !Array.isArray(via.municipios)) return null;
  const textos = config.fichaVia.textos;
  const nombres = municipios.filter((m) => via.municipios.includes(m.ine)).map((m) => m.nombre);
  if (nombres.length === 0) return null;
  const nombre = typeof via.nombre === "string" && via.nombre.trim() !== "" ? via.nombre.trim() : null;
  const tipo = typeof via.tipo === "string" && via.tipo.trim() !== "" ? via.tipo.trim() : null;
  const largo = Number(via.longitud_idem_m);
  const parte = Number(via.parte_en_ambito);
  const continua =
    Number.isFinite(parte) && parte >= 0 && parte < config.fichaVia.umbralContinuacion;
  const anchura = anchuraDivulgada(via.anchura_legal, textos);
  return {
    id: String(via.id),
    nombre,
    tipo,
    recorre: textos.municipios.replace("{lista}", nombres.join(", ")),
    longitud:
      Number.isFinite(largo) && largo >= 0 ? conNumero(textos.longitud, conMiles(largo)) : null,
    tipoVia: tipoDivulgado(via.divulgacion_tipo, textos),
    anchura: anchura.texto,
    ordenes: anchura.ordenes,
    estadoJuridico: estadoDivulgado(via.estado_juridico, textos),
    titulos: {
      tipo: textos.tituloTipo,
      estado: textos.tituloEstado,
      ordenes: textos.tituloOrdenes,
      fuente: textos.fuenteTipo,
    },
    historia: relatoModelo(relato, config),
    paginaHistoria: rutaPropiaValida(config.paginaHistoria)
      ? { href: config.paginaHistoria, texto: textos.historia }
      : null,
    competencia: textos.competencia,
    continuacion: continua ? conNumero(textos.continuacion, Math.floor(parte * 100)) : null,
    // #1156: con menos de una cuarta parte analizada, la ficha lo dice en vez de la continuación.
    pocoAnalizada: avisoPocoAnalizada(via, config.fichaVia.pocoAnalizada),
    // Historia #730: lo que ya viene redactado en el dato (`contexto_retirado@1` o `@2`); `null` sin entrada.
    contextoRetirado,
    aviso,
    boton: textos.verEntera,
  };
}

// Historias #730 y #751: qué comprobar donde #416 retiró trozos de indicio o un cruce con suelo de
// infraestructuras recortó algo. `colecciones` son las `properties` de las colecciones de
// `discrepancias` cargadas, en el orden del índice. Los textos y el encabezado viajan en el dato,
// ya aprobados por el fundador: el visor no guarda copia (solo las claves de motivo, para ordenar).
// `contexto_retirado@2` lleva cada texto con su motivo: se ordenan por `MOTIVOS_CONTEXTO_RETIRADO`
// (gana la primera colección en el orden del índice) y una entrada con motivo repetido,
// desconocido o fuera de orden, o con un texto vacío, no aporta nada en esa colección.
// `contexto_retirado@1` (textos sin clave) se une después con el algoritmo de #730, sin repetir
// textos, manteniendo el orden relativo de cada lista. Encabezado: el de la primera colección
// `@2` que aporta; si no hay, el de la primera `@1`. Sin ningún texto, `null`. Pura.
export const FORMATO_CONTEXTO_RETIRADO = "contexto_retirado@1";
export const FORMATO_CONTEXTO_RETIRADO_2 = "contexto_retirado@2";
export const FORMATOS_CONTEXTO_RETIRADO = [FORMATO_CONTEXTO_RETIRADO, FORMATO_CONTEXTO_RETIRADO_2];
export const MOTIVOS_CONTEXTO_RETIRADO = [
  "parcelacion_catalogada",
  "zona_edificada",
  "suelo_urbano_o_urbanizable",
  "infraestructura",
];

// Textos de una entrada `@2` por motivo (`[motivo, texto]`), o `null` si la forma no es válida.
function textosContextoV2(textos) {
  if (!Array.isArray(textos) || textos.length === 0) return null;
  const pares = [];
  let ultimo = -1;
  for (const t of textos) {
    if (!esObjeto(t)) return null;
    const posicion = MOTIVOS_CONTEXTO_RETIRADO.indexOf(t.motivo);
    const texto = cadenaNoVacia(t.texto);
    if (posicion <= ultimo || texto === null) return null;
    ultimo = posicion;
    pares.push([t.motivo, texto]);
  }
  return pares;
}

export function contextoRetiradoVia(viaId, colecciones) {
  let encabezadoV2 = null;
  let encabezadoV1 = null;
  const porMotivo = new Map();
  const listasV1 = [];
  for (const propiedades of Array.isArray(colecciones) ? colecciones : []) {
    const bloque = propiedades?.contexto_retirado;
    if (!esObjeto(bloque) || !FORMATOS_CONTEXTO_RETIRADO.includes(bloque.formato)) continue;
    const cabecera = cadenaNoVacia(bloque.encabezado);
    if (cabecera === null || !Array.isArray(bloque.vias)) continue;
    const entrada = bloque.vias.find((v) => esObjeto(v) && v.via === viaId);
    if (!entrada || !Array.isArray(entrada.textos)) continue;
    if (bloque.formato === FORMATO_CONTEXTO_RETIRADO_2) {
      const pares = textosContextoV2(entrada.textos);
      if (pares === null) continue;
      if (encabezadoV2 === null) encabezadoV2 = cabecera;
      for (const [motivo, texto] of pares) if (!porMotivo.has(motivo)) porMotivo.set(motivo, texto);
    } else {
      const propios = entrada.textos.map(cadenaNoVacia).filter((t) => t !== null);
      if (propios.length === 0) continue;
      if (encabezadoV1 === null) encabezadoV1 = cabecera;
      listasV1.push(propios);
    }
  }
  const textos = [];
  for (const motivo of MOTIVOS_CONTEXTO_RETIRADO) {
    if (porMotivo.has(motivo) && !textos.includes(porMotivo.get(motivo))) textos.push(porMotivo.get(motivo));
  }
  for (const propios of listasV1) {
    propios.forEach((t, i) => {
      if (textos.includes(t)) return;
      // Antes del primer texto posterior de esta lista que ya esté; si no, al final.
      const siguiente = propios.slice(i + 1).map((x) => textos.indexOf(x)).filter((k) => k >= 0);
      if (siguiente.length === 0) textos.push(t);
      else textos.splice(Math.min(...siguiente), 0, t);
    });
  }
  const encabezado = encabezadoV2 ?? encabezadoV1;
  return encabezado === null ? null : { encabezado, textos };
}

const CONFIANZAS = new Set(["baja", "media", "alta"]);

const texto = (valor) => (typeof valor === "string" ? valor : "");

// Historia #403 (ADR 0124): contexto de planeamiento de un tramo de indicio. Devuelve `{ texto }`
// solo si `planeamiento` trae `categoria === "parcelacion_catalogada"`, un `texto` no vacío y
// `metros_dentro` entero >= 10; si no, `null` (falla cerrado). El texto viaja en el dato, ya
// aprobado por el fundador: el visor no compone nada ni guarda copia. Pura.
export const PLANEAMIENTO_MIN_M = 10;

export function fichaPlaneamiento(propiedades) {
  const b = propiedades?.planeamiento;
  if (b === null || typeof b !== "object" || Array.isArray(b)) return null;
  if (
    b.categoria !== "parcelacion_catalogada" ||
    !cadenaNoVacia(b.texto) ||
    !Number.isInteger(b.metros_dentro) ||
    b.metros_dentro < PLANEAMIENTO_MIN_M
  ) {
    return null;
  }
  return { texto: b.texto };
}

// Ficha de un indicio de discrepancia (historia #95, ADR 0044 §2). Lista blanca cerrada: toda
// otra propiedad del dato se ignora. No redacta ni calcula nada: copia lo ya redactado en #16.
// El aviso va SIEMPRE: el de la feature o, si falta, el fijo de config.js. Una feature sin la
// forma esperada devuelve solo el aviso y `disponible: false`. Pura: se prueba sin DOM.
export function fichaIndicio(propiedades, config) {
  const aviso =
    propiedades !== null &&
    typeof propiedades === "object" &&
    typeof propiedades.aviso === "string" &&
    propiedades.aviso.trim() !== ""
      ? propiedades.aviso
      : config.textos.avisoIndicio;
  const p = propiedades;
  if (
    p === null ||
    typeof p !== "object" ||
    typeof p.texto !== "string" ||
    p.texto.trim() === "" ||
    !Array.isArray(p.evidencia)
  ) {
    return { aviso, disponible: false };
  }
  const evidencia = p.evidencia
    .filter((e) => e !== null && typeof e === "object")
    .map((e) => ({
      papel: texto(e.papel),
      fuente: texto(e.fuente),
      anio: typeof e.anio === "number" ? String(e.anio) : config.textos.anioNoDeclarado,
      fechaDescarga: texto(e.fecha_descarga),
      licencia: texto(e.licencia),
      atribucion: texto(e.atribucion),
      url: texto(e.url),
    }));
  return {
    aviso,
    disponible: true,
    etiqueta: texto(p.etiqueta),
    texto: p.texto,
    confianza: CONFIANZAS.has(p.confianza) ? `confianza ${p.confianza}` : "",
    evidencia,
    criterio: texto(p.criterio),
    descripcionCriterio: texto(p.descripcion_criterio),
    avisoOmision: typeof p.aviso_omision === "string" && p.aviso_omision.trim() !== ""
      ? p.aviso_omision
      : null,
    // Historia #403: solo si la feature trae un bloque válido (sin él, la ficha es la de antes).
    ...(fichaPlaneamiento(p) !== null ? { planeamiento: fichaPlaneamiento(p) } : {}),
  };
}

// Historia #460 (ADR 0097): lectura del bloque `tramo` de un indicio publicado por tramos. Lista
// blanca: `estado`, `via`, `km_inicio`, `km_fin`, `longitud_m`, `muy_corto`, `rotulo`, `aviso`. Devuelve
// `null` si no tiene la forma esperada (la ficha queda como antes), `{ estado: "sin_eje" }` para un
// indicio sin eje (el motivo y el detalle no se leen) o la ficha del tramo con eje. Pura.
const kmFinito = (n) => typeof n === "number" && Number.isFinite(n);

export function fichaTramo(propiedades) {
  const t = propiedades?.tramo;
  if (t === null || typeof t !== "object") return null;
  if (t.estado === "sin_eje") return { estado: "sin_eje" };
  if (t.estado !== "con_eje") return null;
  if (
    !cadenaNoVacia(t.rotulo) ||
    !cadenaNoVacia(t.aviso) ||
    !kmFinito(t.km_inicio) ||
    !kmFinito(t.km_fin) ||
    t.km_fin <= t.km_inicio ||
    !kmFinito(t.longitud_m) ||
    t.longitud_m < 0 ||
    typeof t.muy_corto !== "boolean"
  ) {
    return null;
  }
  return {
    estado: "con_eje",
    via: typeof t.via === "string" ? t.via : "",
    kmInicio: t.km_inicio,
    kmFin: t.km_fin,
    longitudM: t.longitud_m,
    muyCorto: t.muy_corto,
    rotulo: t.rotulo,
    aviso: t.aviso,
  };
}

// Número con coma decimal y hasta 3 decimales sin ceros de relleno.
const numeroEs = (n) => String(Number(n.toFixed(3))).replace(".", ",");

// Rótulo corto «km a–b» y longitud legible («850 m» o «1,2 km») de una fila de la lista.
export const rotuloCorto = (ficha) => `km ${numeroEs(ficha.kmInicio)}–${numeroEs(ficha.kmFin)}`;
export const longitudLegible = (m) => (m < 1000 ? `${Math.round(m)} m` : `${numeroEs(m / 1000)} km`);

// Los tramos hermanos de un indicio en el orden del fichero: las features con la misma propiedad
// `indicio` y un tramo con eje válido (una feature mala no estropea la lista de las demás).
// `admite(feature)` acota al municipio abierto. Devuelve `[{ idMapa, ficha }]`.
export function tramosHermanos(json, idIndicio, admite = () => true) {
  if (!cadenaNoVacia(idIndicio) || !Array.isArray(json?.features)) return [];
  const lista = [];
  for (const f of json.features) {
    const p = f?.properties;
    if (p === null || typeof p !== "object" || p.indicio !== idIndicio || !admite(f)) continue;
    const ficha = fichaTramo(p);
    if (ficha !== null && ficha.estado === "con_eje") lista.push({ idMapa: String(f.id), ficha });
  }
  return lista;
}

// Imágenes de comparación de un tramo a verificar (historia #178, ADR 0042 §6, ADR 0049). Pura y
// tolerante: no redacta nada, copia lo publicado en #172. Un campo ausente (fichero anterior a
// #172) o sin ninguna ventana válida da `null` y la ficha queda como antes.
const numeroPositivo = (n) => typeof n === "number" && Number.isFinite(n) && n > 0;
const punto = (p) =>
  Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && Number.isFinite(n));

function ventanaComparacion(v) {
  if (v === null || typeof v !== "object") return null;
  if (!numeroPositivo(v.ancho_px) || !numeroPositivo(v.alto_px)) return null;
  const partes = (Array.isArray(v.trazo_px) ? v.trazo_px : [])
    .filter((parte) => Array.isArray(parte) && parte.length >= 2 && parte.every(punto))
    .map((parte) => parte.map(([x, y]) => `${x},${y}`).join(" "));
  const imagenes = (Array.isArray(v.imagenes) ? v.imagenes : [])
    .filter((i) => i !== null && typeof i === "object")
    .map((i, orden) => ({
      url: texto(i.url),
      periodo: texto(i.periodo),
      atribucion: texto(i.atribucion),
      alt: texto(i.texto_alternativo),
      // Aviso obligatorio de la fuente (IDEM, historia #208); cadena vacía si no lo lleva.
      aviso: texto(i.aviso_fuente),
      inicio: Number.parseInt(texto(i.periodo), 10),
      orden,
    }))
    // Cronológico por el año con que empieza el periodo; a igualdad o sin año, el del fichero.
    .sort((a, b) => (a.inicio - b.inicio || 0) || a.orden - b.orden)
    .map(({ url, periodo, atribucion, alt, aviso }) => ({ url, periodo, atribucion, alt, aviso }));
  const omitidas = (Array.isArray(v.omitidas) ? v.omitidas : [])
    .filter((o) => o !== null && typeof o === "object" && cadenaNoVacia(o.texto))
    .map((o) => ({ franja: texto(o.franja), texto: o.texto }));
  if (imagenes.length === 0 && omitidas.length === 0) return null;
  return { ancho: v.ancho_px, alto: v.alto_px, partes, imagenes, omitidas };
}

// `notas` es el bloque `comparacion` de la colección (o null): huecos, quién sirve las
// imágenes y el texto de «imagen no disponible», todo tal cual.
export function notasComparacion(propiedadesColeccion) {
  const c = propiedadesColeccion?.comparacion;
  if (c === null || typeof c !== "object") return null;
  return {
    huecos: (Array.isArray(c.huecos) ? c.huecos : [])
      .map((h) => texto(h?.texto))
      .filter((t) => t.trim() !== ""),
    servidasPor: texto(c.servidas_por),
    noDisponible: texto(c.no_disponible),
  };
}

export function fichaComparacion(propiedades, notas, config) {
  const crudas = propiedades?.imagenes_comparacion;
  if (!Array.isArray(crudas)) return null;
  const ventanas = crudas.map(ventanaComparacion).filter((v) => v !== null);
  if (ventanas.length === 0) return null;
  return {
    ventanas,
    huecos: notas?.huecos ?? [],
    servidasPor: notas?.servidasPor ?? "",
    noDisponible: cadenaNoVacia(notas?.noDisponible)
      ? notas.noDisponible
      : config.textos.imagenNoDisponible,
  };
}

// Imágenes «antes y ahora» de un indicio (historia #457, ADR 0092). El bloque es un objeto
// `{aviso, ventanas, no_disponible}`. Estricto: sin el aviso aprobado literal, sin ventanas válidas,
// con una franja fuera de las dos épocas, una URL fuera de los servidores del IGN y la IDEM o una
// atribución sin «Obra derivada de», no se pinta nada (`null`).
const FRANJAS_INDICIO = new Set(["1956-1957", "reciente"]);
const SERVIDOR_IMAGEN = /^https:\/\/(www\.ign\.es|idem\.comunidad\.madrid)\//;
const imagenIndicioValida = (i) =>
  i !== null &&
  typeof i === "object" &&
  FRANJAS_INDICIO.has(i.franja) &&
  typeof i.url === "string" &&
  SERVIDOR_IMAGEN.test(i.url) &&
  typeof i.atribucion === "string" &&
  i.atribucion.startsWith("Obra derivada de ");

export function fichaImagenesIndicio(propiedades, notas, config) {
  const b = propiedades?.imagenes_comparacion;
  if (b === null || typeof b !== "object" || Array.isArray(b)) return null;
  // Historia #736: el de siempre, o el de un tramo revisado (copia aprobada en `config.textos`).
  if (
    b.aviso !== config.textos.avisoImagenesLimitadas &&
    !(revisionIndicio(propiedades, config) !== null && b.aviso === config.textos.revisionIndicios.avisoImagenes)
  ) {
    return null;
  }
  if (!Array.isArray(b.ventanas) || b.ventanas.length === 0) return null;
  for (const v of b.ventanas) {
    if (v === null || typeof v !== "object") return null;
    if (!(Array.isArray(v.imagenes) ? v.imagenes : []).every(imagenIndicioValida)) return null;
    if (!(Array.isArray(v.omitidas) ? v.omitidas : []).every((o) => o !== null && typeof o === "object" && FRANJAS_INDICIO.has(o.franja))) return null;
  }
  const ventanas = b.ventanas.map(ventanaComparacion).filter((v) => v !== null);
  if (ventanas.length === 0) return null;
  return {
    ventanas,
    huecos: [],
    servidasPor: notas?.servidasPor ?? "",
    noDisponible: cadenaNoVacia(b.no_disponible) ? b.no_disponible : config.textos.imagenNoDisponible,
    aviso: b.aviso,
  };
}

// Tabla «Qué fuentes muestran este trazado» (historia #248, ADR 0057). Lista blanca cerrada:
// de la tabla se copian `titulo`, `filas`, `imagenes` y `aviso`; de cada fila, `rotulo`, `texto`,
// `anio`, `fecha_consulta`, `enlaces` y `atribucion`. Todo tal cual y en el orden del fichero:
// no calcula ni reordena. Devuelve null si no hay tabla válida (sin título, sin aviso o sin filas
// válidas), y la ficha se ve como antes.
export function fichaConvergencia(propiedades) {
  const t = propiedades?.convergencia;
  if (t === null || typeof t !== "object" || Array.isArray(t)) return null;
  if (!cadenaNoVacia(t.titulo) || !cadenaNoVacia(t.aviso) || !Array.isArray(t.filas)) return null;
  const filas = t.filas
    .filter((f) => f !== null && typeof f === "object" && cadenaNoVacia(f.rotulo) && cadenaNoVacia(f.texto))
    .map((f) => ({
      rotulo: f.rotulo,
      texto: f.texto,
      anio: texto(f.anio),
      fechaConsulta: texto(f.fecha_consulta),
      enlaces: (Array.isArray(f.enlaces) ? f.enlaces : []).filter((e) => typeof e === "string"),
      atribucion: (Array.isArray(f.atribucion) ? f.atribucion : []).filter(cadenaNoVacia),
    }));
  if (filas.length === 0) return null;
  return {
    titulo: t.titulo,
    filas,
    imagenes: cadenaNoVacia(t.imagenes) ? t.imagenes : "",
    aviso: t.aviso,
  };
}

// Historia #1128: en la tabla de la ficha, las filas «Sin cobertura» (sin enlace ni atribución) no
// ocupan fila: sus rótulos, en el orden original, van en `sinCobertura`. No es «No aparece». Sin
// filas así devuelve la misma tabla. Pura.
const SIN_COBERTURA = "Sin cobertura";
export function separarSinCobertura(tabla) {
  if (tabla === null) return null;
  const vacia = (f) => f.texto === SIN_COBERTURA && f.enlaces.length === 0 && f.atribucion.length === 0;
  if (!tabla.filas.some(vacia)) return tabla;
  return {
    ...tabla,
    filas: tabla.filas.filter((f) => !vacia(f)),
    sinCobertura: tabla.filas.filter(vacia).map((f) => f.rotulo),
  };
}

// Historia #865 (modo Ruta): la capa cuyos rasgos van en la cinta (los indicios `con_eje` de una vía)
// y la de las vías pecuarias, que se eligen pulsándolas en el mapa.
export const CAPA_INDICIOS_RUTA = "discrepancias";

// Modelo de la tarjeta del modo Ruta (puro). `vias`: entradas de `vias.json` (`porId` de
// `validarVias`); `municipios`: los del índice; `longitudKm` y `tramosDeCinta`: los de cinta.js.
// Selector: solo vías con eje calculado y algún municipio con datos, por nombre (con municipio,
// tipo y km para distinguir las homónimas). `elegida`: null o la vía con su cinta y su estado
// (`cargando`, `error`). `textos`: los de la tarjeta (`sinSituar` solo con la marca del fundador).
// Historia #1156 (puro): parte del eje publicado (principal y secundarios) dentro de la zona
// analizada, de `longitud_eje_m` y `fuera_ambito_km_m` (lo mismo que pinta la cinta), o `null` sin
// eje o sin el dato. Los intervalos se recortan al eje y los no válidos se descartan.
export function parteMirada(via) {
  const largo = Number(via?.longitud_eje_m);
  if (via?.longitud_eje_m === null || !Number.isFinite(largo) || largo <= 0 || !Array.isArray(via?.fuera_ambito_km_m)) return null;
  const ejes = [{ largo, fuera: via.fuera_ambito_km_m }];
  for (const e of Array.isArray(via.ejes_secundarios) ? via.ejes_secundarios : []) {
    const l = Number(e?.longitud_eje_m);
    if (Number.isFinite(l) && l > 0) ejes.push({ largo: l, fuera: Array.isArray(e.fuera_ambito_km_m) ? e.fuera_ambito_km_m : [] });
  }
  let total = 0;
  let fuera = 0;
  for (const eje of ejes) {
    total += eje.largo;
    let previo = 0;
    for (const par of eje.fuera) {
      if (!Array.isArray(par) || par.length !== 2 || !par.every((x) => typeof x === "number" && Number.isFinite(x))) continue;
      const a = Math.max(par[0], previo, 0);
      const b = Math.min(par[1], eje.largo);
      if (b > a) {
        fuera += b - a;
        previo = b;
      }
    }
  }
  return Math.min(Math.max(1 - fuera / total, 0), 1);
}

// Historia #1156 (puro): aviso de una vía con menos de `textos.umbral` de su eje dentro de la zona
// analizada (`parteMirada`), o `null`. Sin el texto, sin umbral o sin dato válido, `null`.
// `conMarcas`: la vía tiene tramos por comprobar (o no se sabe, como en la ficha): no se dice «que
// aquí no haya marcas».
export function avisoPocoAnalizada(via, textos, { conMarcas = true } = {}) {
  const parte = parteMirada(via);
  const umbral = Number(textos?.umbral);
  if (typeof textos?.aviso !== "string" || !Number.isFinite(umbral) || parte === null || parte >= umbral) return null;
  const n = Math.floor(parte * 100);
  const cuanto = n < 1 ? textos.parteMenos : String(textos.parte).replaceAll("{n}", String(n));
  const plantilla = conMarcas && typeof textos.avisoConMarcas === "string" ? textos.avisoConMarcas : textos.aviso;
  return plantilla.replaceAll("{parte}", cuanto);
}

export function modeloRuta({ vias, municipios, via, features, cargando, error, seleccion, textos, seguimiento, cercana }, cinta) {
  const nombres = new Map(municipios.map((m) => [m.ine, m.nombre]));
  const dondeDe = (v) => (Array.isArray(v.municipios) ? v.municipios : []).map((ine) => nombres.get(ine)).filter(Boolean);
  const lista = [...vias.values()]
    .filter((v) => cinta.longitudKm(v) !== null && dondeDe(v).length > 0 && typeof v.nombre === "string")
    .map((v) => ({ id: v.id, nombre: v.nombre.trim(), tipo: typeof v.tipo === "string" ? v.tipo : "", municipios: dondeDe(v), km: cinta.longitudKm(v) }))
    .sort((a, b) => a.nombre.localeCompare(b.nombre, "es") || a.id.localeCompare(b.id));
  let elegida = null;
  if (via) {
    // #906: las cintas de los ejes secundarios solo con los rótulos aprobados (`ramal` y `parte`).
    const resultado = cinta.tramosDeCinta(via, features, { ejesSecundarios: Boolean(textos?.ramal && textos?.parte) });
    elegida = {
      id: via.id,
      nombre: typeof via.nombre === "string" ? via.nombre.trim() : via.id,
      tipo: typeof via.tipo === "string" ? via.tipo : "",
      municipios: dondeDe(via),
      ...resultado,
      cargando: cargando === true,
      error: error === true,
      // Sin la marca de los textos de los indicios sin situar no se dibuja una cinta que los
      // callaría (diría «sin indicios» en una vía que tiene indicios sin km).
      ocultarCinta: resultado.sinSituar.length > 0 && !textos?.sinSituar,
      // #1156: casi sin analizar, no se dice «sin marcas» como si la vía estuviera bien.
      pocoAnalizada: avisoPocoAnalizada(via, textos?.pocoAnalizada, {
        conMarcas: resultado.sinSituar.length > 0 || [resultado, ...resultado.secundarios].some((e) => e.tramos.some((t) => t.tipo === "indicio")),
      }),
    };
  }
  // #1147: estado del seguimiento (para «Seguir esta vía») y, sin vía elegida, la vía cercana.
  return {
    lista,
    elegida,
    seleccion: seleccion ?? null,
    seguimiento: seguimiento ?? null,
    cercana: elegida === null && cercana ? { id: cercana.id, nombre: cercana.nombre.trim() } : null,
  };
}

// Rótulo de un indicio o tramo en el mapa con su confianza en palabras (historia #866): la misma
// que publica la ficha (`CONFIANZAS`). Una confianza ausente o desconocida no lleva sufijo.
export function rotuloConConfianza(nombre, propiedades, plantilla) {
  const nivel = propiedades?.confianza;
  if (typeof nivel !== "string" || !CONFIANZAS.has(nivel) || !cadenaNoVacia(plantilla)) return nombre;
  return plantilla.replaceAll("{nombre}", nombre).replaceAll("{nivel}", nivel);
}

// Intervalo de desaparición de un tramo (historia #254, ADR 0063 §5, hija de #253). Pura y
// tolerante, en la línea de `fichaComparacion`: copia lo publicado (texto, años, periodo,
// atribución y URL) y no redacta nada. Devuelve null si falta el bloque o no cumple la forma
// (texto vacío, años que no son enteros o desde > hasta, un extremo sin periodo, sin atribución
// o sin ninguna URL https): la ficha queda como antes.
const URL_HTTPS = /^https:\/\/\S/;
const entero = (n) => Number.isInteger(n);

function extremoDesaparicion(e) {
  if (e === null || typeof e !== "object" || Array.isArray(e)) return null;
  if (!cadenaNoVacia(e.periodo) || !cadenaNoVacia(e.atribucion)) return null;
  const urls = (Array.isArray(e.urls) ? e.urls : []).filter(
    (u) => typeof u === "string" && URL_HTTPS.test(u),
  );
  if (urls.length === 0) return null;
  return { periodo: e.periodo, atribucion: e.atribucion, urls };
}

export function fichaDesaparicion(propiedades) {
  const d = propiedades?.desaparicion;
  if (d === null || typeof d !== "object" || Array.isArray(d)) return null;
  if (!cadenaNoVacia(d.texto) || !entero(d.desde_ano) || !entero(d.hasta_ano)) return null;
  if (d.desde_ano > d.hasta_ano) return null;
  const visible = extremoDesaparicion(d.visible);
  const noVisible = extremoDesaparicion(d.no_visible);
  if (visible === null || noVisible === null) return null;
  return { texto: d.texto, visible, noVisible };
}

// Una respuesta que no es un FeatureCollection es fallo, no «vacío».
export function esFeatureCollection(json) {
  return (
    json !== null &&
    typeof json === "object" &&
    json.type === "FeatureCollection" &&
    Array.isArray(json.features)
  );
}

export function mensajeErrorCapa(capa, municipio) {
  return `No se pudo cargar la capa «${capa.titulo}» de ${municipio.nombre}.`;
}

// Opciones de estilo que `mapa.anadirCapa` espera, a partir de la descripción de `config.js`
// (#165): `{ clave }` fija o `{ claveDe }`, que elige la clave por una propiedad del trazado.
// Historia #871 (ADR 0153): la marca de revisión no cambia el estilo; `config` se acepta por
// compatibilidad con las llamadas de siempre.
export function opcionesDeEstilo(capa, config = null) {
  const { clave, porPropiedad, claves, defecto } = capa.estilo;
  if (clave !== undefined) return { clave };
  return {
    claveDe: (propiedades) => {
      const valor = propiedades?.[porPropiedad];
      return typeof valor === "string" && Object.hasOwn(claves, valor) ? claves[valor] : defecto;
    },
  };
}

// Historia #736 (#515 §7): marca de revisión a mano de un indicio publicado (#735). Lista blanca
// cerrada: `revision = {estado, texto}` con estado «revisado» y el texto igual a la copia aprobada
// de `config.js`. Ausente: `null` sin ruido. De forma desconocida o con otro texto: `null` (el
// tramo se pinta y se muestra como antes) y un `console.error` por propiedad, sin el texto. No
// recalcula nada ni lee motivos. Historia #871 (ADR 0153 §5): un `sin_confirmar` de un fichero
// antiguo es una forma desconocida (ADR 0129 §9).
const ESTADOS_REVISION = Object.freeze({ revisado: "revisado" });
const registradas = new WeakSet();

function registrarUna(propiedades, mensaje) {
  if (propiedades !== null && typeof propiedades === "object") {
    if (registradas.has(propiedades)) return;
    registradas.add(propiedades);
  }
  console.error(mensaje);
}

export function revisionIndicio(propiedades, config) {
  const r = propiedades?.revision;
  if (r === undefined || r === null) return null;
  const copias = config.textos.revisionIndicios;
  const clave = r !== null && typeof r === "object" && !Array.isArray(r) ? ESTADOS_REVISION[r.estado] : undefined;
  if (typeof r.estado !== "string" || !Object.hasOwn(ESTADOS_REVISION, r.estado) || r.texto !== copias[clave]) {
    registrarUna(propiedades, "Indicio con marca de revisión de forma desconocida: se muestra sin marca");
    return null;
  }
  return { estado: r.estado, texto: r.texto };
}

// Historia #825 (ADR 0145): textos de la capa informativa de un tramo de indicio. Lista blanca
// cerrada: `informativo = {textos}` con `textos` un array no vacío, sin repetidos, de copias
// aprobadas de `config.textos.informativos` en su orden. Ausente: `null` sin ruido. De forma
// desconocida o con un texto no aprobado: `null` (el tramo se queda en la capa de indicios, sin
// marca) y un `console.error` por feature, sin el texto.
export function informativoIndicio(propiedades, config) {
  const i = propiedades?.informativo;
  if (i === undefined || i === null) return null;
  const aprobados = Object.values(config.textos.informativos ?? {});
  const objeto = typeof i === "object" && !Array.isArray(i);
  const textos = objeto ? i.textos : undefined;
  const valido =
    objeto &&
    Object.keys(i).length === 1 &&
    Array.isArray(textos) &&
    textos.length > 0 &&
    textos.every((t) => typeof t === "string" && aprobados.includes(t)) &&
    textos.every((t, k) => k === 0 || aprobados.indexOf(textos[k - 1]) < aprobados.indexOf(t));
  if (!valido) {
    registrarUna(propiedades, "Indicio con marca informativa de forma desconocida: se muestra en la capa de indicios");
    return null;
  }
  return { textos: [...textos] };
}

// Historia #736: marca de comprobación sobre el terreno de un indicio (#735, ADR 0123). El texto
// publicado debe ser la plantilla aprobada con el mes del propio dato; si no, no hay marca.
export function marcaCampo(propiedades, config) {
  const c = propiedades?.campo;
  if (c === undefined || c === null) return null;
  const { plantilla, meses } = config.textos.revisionIndicios.campo;
  const m = c !== null && typeof c === "object" ? /^(\d{4})-(0[1-9]|1[0-2])$/.exec(String(c.mes)) : null;
  if (
    c === null || typeof c !== "object" ||
    c.valor !== "comprobado_en_campo" ||
    m === null ||
    c.texto !== plantilla.replace("{mes}", meses[Number(m[2]) - 1]).replace("{anio}", m[1])
  ) {
    registrarUna(propiedades, "Indicio con marca de campo de forma desconocida: se muestra sin marca");
    return null;
  }
  return { texto: c.texto };
}


// Resumen de la medición de la capa de tramos a verificar (historia #171, ADR 0048). Valida la
// forma y devuelve las frases y la marca tal cual vienen: no calcula ni reformula cifras.
// Lanza Error si falta `medicion.texto` (cuatro cadenas no vacías) o `revisado_a_mano`.
export function resumenMedicion(propiedadesColeccion) {
  const p = propiedadesColeccion;
  const frases = p?.medicion?.texto;
  if (
    !Array.isArray(frases) ||
    frases.length !== 4 ||
    !frases.every(cadenaNoVacia) ||
    !cadenaNoVacia(p.revisado_a_mano)
  ) {
    throw new Error("sin medición o sin «revisado a mano»");
  }
  return { frases: [...frases], revisadoAMano: p.revisado_a_mano };
}

// Marca de revisión de un tramo (historia #244): el texto aprobado de su modalidad, o `null` si
// falta o no es un valor conocido (el visor falla cerrado: ese tramo no se pinta).
export function marcaRevision(propiedades, config) {
  const valor = propiedades?.revision;
  const marcas = config.textos.marcasRevision;
  return typeof valor === "string" && Object.hasOwn(marcas, valor) ? marcas[valor] : null;
}

// `avisos` (historia #369): `{abiertos, avisable(capaId, id, municipio), alCambiarFicha()}`. Lo
// inyecta app.js desde config.js y avisos.js; por defecto está cerrado y ninguna ficha es avisable.
// --- modo Cuida (historia #1127) ------------------------------------------------------------
const RADIO_TIERRA_M = 6371008.8;
const lineasDe = (g) => (g?.type === "LineString" ? [g.coordinates] : g?.type === "MultiLineString" ? g.coordinates : []);
const tramoMetros = ([x1, y1], [x2, y2]) => {
  const rad = Math.PI / 180;
  return Math.hypot((x2 - x1) * rad * Math.cos(((y1 + y2) / 2) * rad), (y2 - y1) * rad) * RADIO_TIERRA_M;
};

// Longitud en metros y punto medio `[lon, lat]` (a la mitad del recorrido) de una línea o
// multilínea en EPSG:4326. Sin geometría de línea, `{ metros: 0, medio: null }`.
export function medidaDeTramo(geometria) {
  const segmentos = [];
  let total = 0;
  for (const linea of lineasDe(geometria)) {
    for (let i = 1; i < linea.length; i += 1) {
      const largo = tramoMetros(linea[i - 1], linea[i]);
      segmentos.push([linea[i - 1], linea[i], largo]);
      total += largo;
    }
  }
  if (segmentos.length === 0) return { metros: 0, medio: null };
  let resto = total / 2;
  for (const [a, b, largo] of segmentos) {
    if (resto <= largo) {
      const t = largo === 0 ? 0 : resto / largo;
      return { metros: total, medio: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t] };
    }
    resto -= largo;
  }
  return { metros: total, medio: segmentos.at(-1)[1] };
}

const ORDEN_CONFIANZA = Object.freeze({ alta: 3, media: 2, baja: 1 });

// Filas y recuento de la tarjeta de Cuida (puro). `candidatos` y `discrepancias`: listas de
// `{ idMapa, feature }` del municipio elegido. Los informativos válidos no entran (ADR 0145). N son
// las filas; M, las de `candidatos` más las de `discrepancias` marcadas como revisadas. El orden es
// por confianza (`invertido`: de menos a más), sin dato siempre al final y, a igualdad, el más largo.
export function modeloCuida({ candidatos = [], discrepancias = [], nombreVia = () => null, invertido = false, config }) {
  const textos = config.textos.cuida;
  const filas = [];
  for (const [capaId, lista] of [["candidatos", candidatos], ["discrepancias", discrepancias]]) {
    for (const { idMapa, feature } of lista) {
      const p = feature?.properties ?? {};
      if (informativoIndicio(p, config) !== null) continue;
      const confianza = Object.hasOwn(ORDEN_CONFIANZA, p.confianza) ? p.confianza : null;
      const { metros, medio } = medidaDeTramo(feature.geometry);
      const tramo = fichaTramo(p);
      const via = tramo?.estado === "con_eje" ? nombreVia(tramo.via) : null;
      const etiqueta = typeof p.etiqueta === "string" && p.etiqueta.trim() !== "" ? p.etiqueta : textos.titulo;
      filas.push({
        clave: `${capaId}|${idMapa}`,
        capaId,
        idMapa: String(idMapa),
        confianza,
        confianzaTexto: textos.confianza[confianza ?? "sin"],
        metros,
        longitud: metros > 0 ? longitudLegible(metros) : null,
        medio,
        nombre: via ? `${via} · ${rotuloCorto(tramo)}` : etiqueta,
        revisado: capaId === "candidatos" || revisionIndicio(p, config) !== null,
      });
    }
  }
  const signo = invertido ? -1 : 1;
  filas.sort((a, b) => {
    if ((a.confianza === null) !== (b.confianza === null)) return a.confianza === null ? 1 : -1;
    const dif = (ORDEN_CONFIANZA[b.confianza] ?? 0) - (ORDEN_CONFIANZA[a.confianza] ?? 0);
    return signo * dif || b.metros - a.metros || (a.clave < b.clave ? -1 : a.clave > b.clave ? 1 : 0);
  });
  const n = filas.length;
  const m = filas.filter((f) => f.revisado).length;
  const revisados = m === 1 ? textos.revisadoUno : textos.revisados.replaceAll("{m}", String(m));
  return { n, m, recuento: `${textos.porComprobar.replaceAll("{n}", String(n))} · ${revisados}`, filas };
}

// Historia #1129 (puro): vías pecuarias de un municipio según `vias.json` (las que tienen algún
// trozo suyo que no es astilla), sus km (suma por vía de `longitud_idem_m` × `parte_del_tramo` de
// esos trozos) y cuántas de ellas tienen relato.
export function resumenMunicipio({ ine, vias, relatos = null }) {
  let numero = 0;
  let metros = 0;
  let conRelato = 0;
  for (const [id, via] of vias) {
    const propios = (via.trozos ?? []).filter((t) => t?.municipio === ine && t.astilla !== true);
    if (propios.length === 0) continue;
    numero += 1;
    const largo = Number(via.longitud_idem_m);
    for (const t of propios) {
      const parte = Number(t.parte_del_tramo);
      if (Number.isFinite(largo) && Number.isFinite(parte)) metros += largo * parte;
    }
    if (relatos?.has(id)) conRelato += 1;
  }
  return { vias: numero, km: metros / 1000, relatos: conRelato };
}

// Historia #1129 (puro): tramos por comprobar de una vía entre los ficheros de indicios de sus
// municipios (`[{ ine, features }]`, el primero manda ante un id repetido en la linde), sin
// informativos. Orden y datos de cada fila, los de la lista de Cuida (`modeloCuida`).
export function tramosDeVia(viaId, porMunicipio, config) {
  const vistos = new Map();
  for (const { ine, features } of porMunicipio) {
    for (const f of features) {
      if (f?.properties?.tramo?.via !== viaId || f.id === undefined || f.id === null || vistos.has(String(f.id))) continue;
      vistos.set(String(f.id), { idMapa: `${ine}:${f.id}`, feature: f });
    }
  }
  const lista = [...vistos.values()];
  const propiedades = new Map(lista.map((x) => [x.idMapa, x.feature.properties]));
  return modeloCuida({ discrepancias: lista, config }).filas.map((fila) => {
    const [ine, ...resto] = fila.idMapa.split(":");
    const tramo = fichaTramo(propiedades.get(fila.idMapa));
    return { ...fila, ine, id: resto.join(":"), nombre: tramo?.estado === "con_eje" ? rotuloCorto(tramo) : fila.nombre };
  });
}

export function crearControlador({
  mapa,
  cargarJson,
  vista,
  config,
  alCambiarEnlace,
  avisos = { abiertos: false },
  // Historia #412: `{ crear, procedenciaUtil, hoy, entregar }` (gpx.js y el navegador). Sin él, no hay botón.
  gpx = null,
  // Reloj inyectable: el retardo tras parar el mapa se prueba sin esperar (#407).
  reloj = {
    poner: (fn, ms) => setTimeout(fn, ms),
    quitar: (id) => clearTimeout(id),
  },
  // Historia #856 (ADR 0154): `{ lista, porDefecto, modoDe, visiblesDelModo, contarMas,
  // estadoAjustes, leyendaDe }` de modos.js, inyectado por app.js (este módulo no importa). Sin él,
  // el visor se comporta como antes de los modos (los tests de historias anteriores).
  modos = null,
  // Historia #862 (ADR 0157): `{ ficha, abrir }`, inyectado por app.js. `ficha(propiedades,
  // coleccion, config)` es `fichaRecorrido` de reproductor.js; `abrir(recorrido, { alCerrar,
  // desdeEnlace })` monta el reproductor y devuelve `{ cerrar }`. Sin él (o sin la marca de los
  // textos), no hay botón ni `historia=1`: la ficha es la de siempre.
  recorridos = null,
  // Historia #865 (modo Ruta): `{ tramosDeCinta, longitudKm, vista: { poner(modelo), marcar(id) } }`
  // de cinta.js y vista-cinta.js, inyectado por app.js. Sin él no hay tarjeta ni cinta.
  ruta = null,
  // Historia #864 (ADR 0161; desde #1126, ADR 0181, la comparación de la ficha de un tramo):
  // `{ modelo, textos, zoomMinimo, fondo, paleta, vista: { poner(modelo) } }` con `modelo` =
  // `modeloCortina` de cortina.js, `fondo` = `FONDO_CORTINA` de modos.js y la vista de
  // vista-cortina.js, inyectado por app.js. Sin él (o sin la marca de sus textos) no hay comparación
  // y el botón de la ficha abre el reproductor. `avisoVuelo` (#912): el texto del aviso de fallo de
  // la cortina, o `null` si su marca no está (no se muestra nada).
  historia = null,
  // Historia #1147: se llama al cambiar la vía elegida, para que el seguimiento vuelva a medir.
  alCambiarViaElegida = null,
  // Historia #1150: `{ validar, extremos, rotulo }` de eje.js. Sin él no se pide `ejes.json`.
  // Historia #1151: `ejes.contactos` = `{ validar, punto, central, rotulo }`, o null sin su marca.
  ejes = null,
}) {
  const estado = {
    municipios: [],
    actual: null, // ine del municipio abierto; null = vista de España
    peticion: 0,
    avisoBase: false,
    capas: {},
    datos: {}, // id de capa -> GeoJSON cargado del municipio actual
    seleccion: null, // { capaId, id }
    fondo: config.fondoInicial,
    fondoElegido: false, // la persona eligió fondo: ya no se cambia solo
    cobertura: false,
    kit: new Map(), // ine -> entrada validada del índice del kit (#223)
    // Historia #406: capas de ámbito global (cargadas una vez, de todos los municipios).
    origen: {}, // id de capa global -> Map(id de feature en el mapa -> { ine, id del fichero })
    erroresGlobales: [], // mensajes de las cargas globales fallidas (se mantienen a la vista)
    // Historia #407: capas por zona. Una entrada por (capa, municipio) en `zonaCargada`.
    zonaCargada: new Map(), // `capa|ine` -> features del fichero, tal cual
    zonaPropiedades: new Map(), // `capa|ine` -> `properties` de la colección (#730)
    zonaEnCurso: new Map(), // `capa|ine` -> ficha de la petición (anulable)
    zonaFallida: new Map(), // `capa|ine` -> mensaje de error
    zonaConservar: new Set(), // ine cuyas cargas se aceptan y se conservan
    zonaVista: new Set(), // ine que cortaban el encuadre en la última pasada
    zonaLejos: false, // aviso de zoom bajo mostrado (#878)
    zonaOmitidos: new Set(), // ine en pantalla sin pedir por el zoom o el tope (#878)
    tramoPendiente: false, // #1108: se está abriendo el tramo de un enlace
    ordenInvertido: false, // #1127: orden de la lista de Cuida
    fallidasMunicipio: new Set(), // #1127: capas por municipio que no cargaron
    procedencias: new Map(), // `capa|ine` -> `.procedencia.json` válida o null (#412)
    erroresMunicipio: [], // fallos de las capas por municipio elegido (montes, cauces, tramos)
    temporizador: null,
    // Historia #405: `null` = aún sin cargar; `false` = no disponible; si no, `validarVias`.
    vias: null,
    viaResaltada: false,
    // Historia #856: modo activo (id) y capas ofrecidas (las de `ocultarSiAusente` sin datos salen).
    modo: null,
    disponibles: new Set(config.capas.map((c) => c.id)),
    // Historia #862: reproductor del recorrido abierto (`{ cerrar }`) o null.
    reproductor: null,
    // Historia #865: vía elegida en el modo Ruta (id `vp-…`) o null.
    via: null,
    // Historia #1147: lo que cuenta el seguimiento; `cercana` es un id de vía `vp-…` o null. Sin posición.
    seguimiento: { activo: false, disponible: true, cercana: null },
    relatos: null, // #1112: null sin pedir, false no disponible
    relatoRed: false, // #1112: el panel de la red está abierto
    rutaIds: new Set(), // ids del mapa de los indicios de la vía elegida (atenuado del resto)
    // Historia #864: periodo del vuelo de la izquierda elegido (o del enlace) y vuelo de la cortina
    // dibujada (`{ periodo, capa, atribucion, ine }`) o null.
    vuelo: null,
    cortina: null,
    // Historia #1126 (ADR 0181): comparación abierta en la ficha: lo que había antes de abrirla
    // (`{ fondo, paleta, fondoElegido }`) o null.
    comparacion: null,
    capasMunicipioListas: null, // ine cuyas capas por municipio ya terminaron de cargar (o fallar)
  };
  for (const capa of config.capas) {
    estado.capas[capa.id] = { cargada: false, visible: capa.visibleInicial ?? true };
  }
  // Los tipos con la ficha de #94/#169 (misma forma, `fichaIndicio`).
  const esIndicio = (capa) => capa.tipo === "indicio" || capa.tipo === "candidato";
  const esCandidato = (capa) => capa.tipo === "candidato";
  const estadoVacio = (capa) =>
    esCandidato(capa) ? "sin_candidatos" : esIndicio(capa) ? "sin_indicios" : "vacia";
  const capaPorId = (id) => config.capas.find((c) => c.id === id);
  const esGlobal = (capa) => capa.ambito === "global";
  const esZona = (capa) => capa.ambito === "zona";
  const capasZona = config.capas.filter(esZona);
  const capasPorMunicipio = config.capas.filter((c) => !esGlobal(c) && !esZona(c));
  const margenZona = config.zona?.margen ?? 0.1;
  const retardoZona = config.zona?.retardoMs ?? 300;
  // Historia #878: límites de carga. Sin `zoomMinimo` o sin zoom del mapa no se limita por zoom.
  const zoomMinimoZona = config.zona?.zoomMinimo ?? null;
  const maxMunicipiosZona = config.zona?.maxMunicipios ?? Infinity;
  // Una capa por zona se pide solo si ella, o una derivada de su fichero, está encendida.
  const soloEncendidas = config.zona?.soloEncendidas ?? true;
  // #865: con una vía elegida en el modo Ruta, los indicios se piden aunque estén apagados: la cinta
  // los necesita (sin ellos diría «sin indicios» donde no lo sabe).
  const quiereCapaZona = (capa) =>
    !soloEncendidas || estado.capas[capa.id].visible || derivadasDe(capa).some((d) => estado.capas[d.id].visible) ||
    // #864: su tabla `recorrido`. #1108: y para abrir el tramo de un enlace, aunque nazcan apagados.
    (capa.id === CAPA_INDICIOS_RUTA && (rutaConVia() || enComparacion() || estado.tramoPendiente || enCuida()));
  // Historia #1129: la tarjeta de Conoce cuenta los tramos del municipio elegido (solo ese).
  const enResumen = () => config.textos.municipio !== undefined && modoActual()?.enlaces === true;
  // #1127: la lista de Cuida no depende de los interruptores, así que sus indicios se piden siempre.
  const enCuida = () => modoActual()?.tramos === true;
  const claveZona = (capaId, ine) => `${capaId}|${ine}`;
  // Historia #825: una capa derivada (`datosDe`) no tiene fichero propio; se alimenta del de su
  // fuente. `ficheroDe` es la capa cuyo fichero se pide; `derivadasDe`, las que reparten el suyo.
  const ficheroDe = (capa) => capa.datosDe ?? capa.id;
  const derivadasDe = (capa) => capasZona.filter((c) => c.datosDe === capa.id);
  // Features de una capa por zona en un municipio: la derivada recibe las de `informativo` válido
  // y su fuente el resto; `undefined` si el fichero no está cargado.
  function featuresDeZona(capa, ine) {
    const todas = estado.zonaCargada.get(claveZona(ficheroDe(capa), ine));
    if (todas === undefined) return undefined;
    const derivada = capa.datosDe !== undefined;
    if (!derivada && derivadasDe(capa).length === 0) return todas;
    return todas.filter((f) => (informativoIndicio(f?.properties, config) !== null) === derivada);
  }
  // Id de un rasgo en el mapa -> `{ine, id}` del fichero de origen. En las capas globales y por
  // zona el id del mapa lleva el prefijo `<ine>:` (los ids se repiten en las lindes); en las demás
  // capas es el del fichero y el municipio es el elegido.
  const origenDe = (capaId, idMapa) =>
    estado.origen[capaId]?.get(String(idMapa)) ?? { ine: estado.actual, id: idMapa };

  function actualizarAtribuciones() {
    const lista = atribucionesVisibles(config, estado);
    const entidades = entidadesVisibles(config, estado); // #1126: línea compacta en móvil
    mapa.ponerAtribuciones(lista, entidades);
    vista.ponerAtribuciones?.(lista, entidades); // pie de las hojas en móvil (#185)
    refrescarModo(); // #856: se llama tras cada cambio de capa visible, cargada o de fondo
  }

  // --- modos (historia #856, ADR 0154) -----------------------------------------------------
  const modoActual = () => (modos === null || estado.modo === null ? null : modos.modoDe(modos.lista, estado.modo, modos.porDefecto));
  // Fondo automático: el del modo activo (#980: `fondoMunicipio` al entrar en un municipio, si el modo
  // lo declara); sin modos, el de antes (ADR 0051 §3).
  const fondoAutomatico = (enMunicipio) => {
    const modo = modoActual();
    if (modo === undefined || modo === null) return enMunicipio ? config.fondoMunicipio : config.fondoInicial;
    return enMunicipio ? (modo.fondoMunicipio ?? modo.fondo) : modo.fondo;
  };
  const visibles = () => Object.fromEntries(config.capas.map((c) => [c.id, estado.capas[c.id].visible]));

  // Fila de ajustes y leyenda compacta: reflejan el estado actual de las capas y del fondo (CA8).
  function refrescarModo() {
    const modo = modoActual();
    if (modo === null) return;
    vista.ponerAjustes?.(modos.estadoAjustes(modo, visibles(), estado.fondo, config.fondos, config.capas));
    // #866: bloque «Confianza del indicio» solo en un modo con `confianza` y el indicio cargado.
    const conConfianza = modos.confianzaEnLeyenda?.(modo, estado.capas) === true && config.textos.leyendaConfianza;
    vista.ponerLeyenda?.(modos.leyendaDe(config.capas, estado.capas), conConfianza ? config.textos.leyendaConfianza : null);
  }

  function ponerMas() {
    const modo = modoActual();
    if (modo === null) return;
    const n = modos.contarMas(modo, estado.disponibles);
    vista.ponerMas?.(n, n === 1 ? config.textos.masCapa : conNumero(config.textos.masCapas, n));
  }

  // Elegir una pestaña aplica sus capas (por la misma vía que el interruptor), su fondo, su paleta y
  // sus rótulos, sin memoria por pestaña (ADR 0181 §4). Elegir la que ya está activa no hace nada:
  // los cambios de la persona se conservan mientras no cambie (CA6 de #856). `forzar` la aplica de
  // nuevo (al arrancar). Se conservan la ficha abierta (y su capa encendida, #973), el seguimiento
  // GPS y, en Recorre, la vía del tramo abierto; la comparación de vuelos se cierra (CA12 de #1126).
  function elegirModo(id, { forzar = false } = {}) {
    if (modos === null) return;
    const modo = modos.modoDe(modos.lista, id, modos.porDefecto);
    if (modo.id === estado.modo && !forzar) return;
    const cambia = estado.modo !== null && modo.id !== estado.modo;
    // #973: el indicio con la ficha abierta se conserva al cambiar de pestaña (Recorre: su vía; todas: su capa).
    const indicio = !forzar && cambia && estado.seleccion !== null ? estado.seleccion : null;
    const viaDelIndicio =
      indicio?.capaId === CAPA_INDICIOS_RUTA && modo.cinta === true
        ? estado.datos[CAPA_INDICIOS_RUTA]?.features.find((f) => String(f?.id) === String(indicio.id))?.properties?.tramo?.via ?? null
        : null;
    if (modo.cinta !== true) soltarVia(); // #865
    // #1126 (CA12): la comparación se cierra sin restaurar: manda el fondo y la paleta de la pestaña.
    if (cambia) cerrarComparacion({ restaurar: false, avisar: false });
    estado.modo = modo.id;
    const quiere = modos.visiblesDelModo(modo, config.capas);
    // #973, generalizado en #1126: la capa de la ficha abierta se queda encendida en cualquier pestaña.
    if (indicio !== null) quiere[indicio.capaId] = true;
    for (const capa of config.capas) {
      cambiarCapa(capa.id, quiere[capa.id]);
      vista.marcarCapa?.(capa.id, quiere[capa.id]);
    }
    estado.fondoElegido = false;
    ponerFondo(fondoAutomatico(estado.actual !== null)); // #980: Caminos, la ortofoto si hay municipio
    mapa.ponerPaleta?.(modo.paleta);
    mapa.ponerEtiquetas?.(
      Object.fromEntries(
        (modo.etiquetas ?? []).map((capaId) => {
          const nombre = capaPorId(capaId)?.nombre ?? capaPorId(capaId)?.titulo;
          // #866: con `confianza`, el rótulo de cada rasgo lleva la suya (función de sus propiedades).
          if (modo.confianza !== true || typeof nombre !== "string") return [capaId, nombre];
          return [capaId, (propiedades) => rotuloConConfianza(nombre, propiedades, config.textos.rotuloConfianza)];
        }),
      ),
    );
    vista.ponerModos?.(modos.lista.map((m) => ({ id: m.id, nombre: m.nombre })), modo.id);
    vista.ponerModoActivo?.(modo.id, modo.paleta);
    vista.ponerConoce?.(modo.enlaces === true); // #1126: «Las vías, una a una» y «La historia de la red»
    ponerMas();
    refrescarModo();
    refrescarRuta(); // #865: tarjeta de Recorre (o nada en las demás); #1127: y la de Cuida
    refrescarHistoria(); // #864: sin comparación abierta, la tarjeta y la cortina se ocultan
    // #1129: al entrar en Recorre desde España, sin vía ni municipio, los municipios con datos.
    if (cambia && modo.cinta === true && estado.actual === null && estado.via === null) verHito();
    // #1129: el recuento de Conoce necesita los indicios del municipio aunque aún no se hayan pedido.
    if (cambia && enResumen() && estado.actual !== null) {
      const encuadre = mapa.encuadreActual?.() ?? estado.municipios.find((m) => m.ine === estado.actual)?.bbox;
      if (encuadre) cargarZona(encuadre);
    }
    if (cambia) vista.anunciar?.(config.textos.modoActivo.replaceAll("{nombre}", modo.nombre));
    if (!forzar) avisarEnlace();
    if (viaDelIndicio !== null) {
      // elegirVia cierra la ficha al reencuadrar: se vuelve a abrir el mismo indicio cuando la vía está elegida.
      elegirVia(viaDelIndicio, { anunciar: false }).then((ok) => {
        if (ok && estado.modo === modo.id) abrirIndicioDeRuta(indicio.id);
      });
    }
  }

  // Un ajuste de capas enciende todas sus capas si alguna está apagada y las apaga si todas están
  // encendidas. El de fondo se cambia con `cambiarFondo`.
  function cambiarAjuste(id) {
    const ajuste = modoActual()?.ajustes.find((a) => a.id === id);
    if (!ajuste || ajuste.tipo !== "capas") return;
    const vistas = ajuste.capas.filter((capaId) => estado.capas[capaId]?.visible === true).length;
    const encender = ajuste.cualquiera === true ? vistas === 0 : vistas < ajuste.capas.length;
    for (const capaId of ajuste.capas) {
      cambiarCapa(capaId, encender);
      vista.marcarCapa?.(capaId, encender);
    }
  }

  function ponerCapaDisponible(id, disponible) {
    if (disponible) estado.disponibles.add(id);
    else estado.disponibles.delete(id);
    vista.ponerCapaDisponible?.(id, disponible);
  }

  // Sección «Kit de campo» del municipio actual; sin kit (o en España) se vacía (#223).
  function mostrarKit() {
    const municipio = estado.municipios.find((m) => m.ine === estado.actual);
    vista.ponerKit?.(municipio ? modeloKit(estado.kit.get(municipio.ine), municipio, config) : null);
  }

  // El kit es un extra: si falta, no es válido o tarda, el visor sigue y solo se avisa en consola.
  // Si no está publicado (`config.kit.publicado`), ni se pide: así no hay 404 (historia #602).
  async function cargarKit() {
    if (!config.kit.publicado) return;
    try {
      estado.kit = validarIndiceKit(await cargarJson(config.kit.indice), config);
    } catch (error) {
      console.warn("Kit de campo no disponible:", error?.message ?? error);
    }
  }

  // Historia #238: estado del inventario de caminos del municipio elegido. Se pide perezosamente
  // la primera vez que se elige un municipio y solo si está publicado (sin 404). Si falta o no
  // vale, la sección no se pinta y el visor sigue igual (solo `console`).
  let inventarioPendiente = null;
  function cargarInventario() {
    if (!config.inventario?.publicado) return Promise.resolve(null);
    inventarioPendiente ??= (async () => {
      try {
        return validarInventario(await cargarJson(config.inventario.ruta), config);
      } catch (error) {
        console.warn("Inventario de caminos no disponible:", error?.message ?? error);
        return null;
      }
    })();
    return inventarioPendiente;
  }

  async function mostrarInventario(ine) {
    if (ine === null) {
      vista.ponerInventario?.(null);
      return;
    }
    vista.ponerInventario?.(null);
    const inventario = await cargarInventario();
    if (estado.actual !== ine) return; // otra elección más reciente manda
    const entrada = inventario?.entradas.get(ine) ?? null;
    const solicitud = config.solicitudInventario?.publicado ? config.solicitudInventario : null;
    // #1129: lo no localizado se cuenta en metodologia/; aquí solo si hay algo que enlazar.
    if (entrada?.estado !== "publicado" && solicitud === null) return;
    vista.ponerInventario?.(entrada, inventario?.cabecera, solicitud);
  }

  // Se enlazan los indicios y tramos y, desde #405, los trozos de vía pecuaria (con su id de trozo).
  const admiteEnlace = (capa) => esIndicio(capa) || capa.id === config.fichaVia.capaId;

  // Historia #405: se pide una vez, al arrancar. Si falta, no es JSON o no es `via_por_cd_vp@1`,
  // las fichas siguen siendo las del trazado, con su aviso.
  let viasPendiente = Promise.resolve();
  async function cargarVias() {
    try {
      const validas = validarVias(await cargarJson(config.datos + config.fichaVia.ruta), config);
      estado.vias = validas ?? false;
    } catch {
      estado.vias = false;
    }
    refrescarRuta(); // #865: el selector de la tarjeta del modo Ruta sale de aquí
  }

  // --- eje aproximado (historia #1150) ------------------------------------------------------
  // Se pide al elegir la primera vía; si falla, sin km ni extremos, y se reintenta con otra vía.
  let ejesPorVia = null;
  let contactosPorVia = null; // #1151: null si el fichero no trae `contactos` o no hay marca
  let ejesPendiente = null;
  function cargarEjes() {
    if (ejes === null || ejesPendiente !== null) return;
    ejesPendiente = (async () => {
      try {
        const json = await cargarJson(config.datos + config.fichaVia.ficheroEjes);
        ejesPorVia = ejes.validar(json);
        try {
          contactosPorVia = ejesPorVia === null || !ejes.contactos ? null : ejes.contactos.validar(json, ejesPorVia);
        } catch {
          contactosPorVia = null;
        }
      } catch {
        ejesPorVia = null;
        contactosPorVia = null;
      }
      if (ejesPorVia === null) {
        ejesPendiente = null;
        return;
      }
      refrescarRuta();
      alCambiarViaElegida?.();
    })();
  }
  const ejesDeVia = () => (rutaConVia() ? (ejesPorVia?.get(estado.via) ?? null) : null);
  // Los dos extremos de la vía elegida con sus rótulos, o `[]`.
  function extremosDeRuta() {
    const de = ejesDeVia();
    return de === null ? [] : ejes.extremos(de).map((e) => ({ lonlat: e.lonlat, ...ejes.rotulo(e) }));
  }
  function irAExtremo(i) {
    const extremo = extremosDeRuta()[i];
    if (!extremo) return false;
    mapa.ponerExtremo?.(extremo.lonlat, extremo.marca);
    vista.anunciar?.(extremo.boton);
    return true;
  }

  // --- contactos con otras vías (historia #1151, ADR 0185) -----------------------------------
  // Km de cada eje de la vía elegida fuera de la zona analizada (`fuera_ambito_km_m` de `vias.json`).
  function fueraDeZona(via, n, kmM) {
    const fuera = n === 0 ? via?.fuera_ambito_km_m : via?.ejes_secundarios?.find?.((e) => e?.n === n)?.fuera_ambito_km_m;
    return Array.isArray(fuera) && fuera.some((par) => Array.isArray(par) && par[0] <= kmM && kmM <= par[1]);
  }
  // La lista de la vía elegida con sus rótulos y su punto, `[]` si no se toca con ninguna, o `null`
  // si no hay bloque (sin eje, sin marca o sin `contactos` en el fichero). Una otra vía que no esté
  // en `vias.json` no sale. `elegible`: la otra vía se puede elegir en Recorre (algún municipio con
  // datos, como pide `elegirVia`); las que solo tienen astillas en el ámbito (`municipios: []`) salen
  // con su nombre y su punto, sin «Elegir».
  function contactosDeRuta() {
    const de = ejesDeVia();
    if (de === null || contactosPorVia === null || !ejes?.contactos) return null;
    const via = viaElegida();
    const lista = [];
    for (const c of contactosPorVia.get(estado.via) ?? []) {
      const otra = estado.vias?.porId?.get(c.otra);
      const eje = de.find((e) => e.n === c.n);
      if (!otra || !eje) continue;
      const nombre = typeof otra.nombre === "string" ? otra.nombre.trim() : c.otra;
      const fuera = fueraDeZona(via, c.n, ejes.contactos.central(c));
      const elegible = (otra.municipios ?? []).some((ine) => estado.municipios.some((m) => m.ine === ine));
      lista.push({ otra: c.otra, nombre, elegible, lonlat: ejes.contactos.punto(eje, ejes.contactos.central(c)), ...ejes.contactos.rotulo(c, eje, nombre, fuera) });
    }
    return lista;
  }
  // Centra el mapa en el contacto (la misma marca puntual que los extremos).
  function irAContacto(i) {
    const contacto = contactosDeRuta()?.[i];
    if (!contacto) return false;
    mapa.ponerExtremo?.(contacto.lonlat, contacto.marca);
    vista.anunciar?.(contacto.texto);
    return true;
  }
  // Elige la otra vía del contacto por el flujo de elección de siempre.
  function elegirContacto(i) {
    const contacto = contactosDeRuta()?.[i];
    return contacto?.elegible ? elegirVia(contacto.otra) : Promise.resolve(false);
  }

  // --- relatos (historia #1112) ------------------------------------------------------------
  // Se piden la primera vez que hacen falta; si fallan, no se reintenta en la sesión.
  let relatosPendiente = null;
  function cargarRelatos() {
    if (!config.relatos?.validacion) return Promise.resolve();
    relatosPendiente ??= (async () => {
      try {
        estado.relatos = validarRelatos(await cargarJson(config.datos + config.relatos.ruta), config) ?? false;
      } catch {
        estado.relatos = false;
      }
    })();
    return relatosPendiente;
  }

  const relatoDe = (viaId) => (estado.relatos ? (estado.relatos.porVia.get(viaId) ?? null) : null);

  // Ficha de vía abierta antes de tener el fichero: la sección se añade al llegar, sin repintar.
  async function completarHistoria(viaId) {
    const seleccion = estado.seleccion;
    await cargarRelatos();
    if (estado.seleccion !== seleccion) return;
    const modelo = relatoModelo(relatoDe(viaId), config);
    if (modelo !== null) vista.ponerHistoriaVia?.(modelo);
  }

  function pintarFicha(modelo) {
    estado.relatoRed = false;
    vista.abrirFicha(modelo);
    if (modelo.tipo === "via" && estado.relatos === null) completarHistoria(modelo.via.id);
    if (modelo.tipo === "via") completarTramosDeVia(modelo.via.id);
  }

  // `?relato=red`: el panel «La historia de la red», en el contenedor de la ficha. Sin relato o sin
  // fichero no se abre nada. Si al llegar el fichero la persona ya tiene una ficha abierta, se queda.
  const relatoRedModelo = () => (estado.relatos ? relatoModelo(estado.relatos.red, config) : null);

  function pintarRelatoRed(modelo, extra = {}) {
    estado.relatoRed = true;
    const enlaceFuentes = config.relatos.enlaceFuentes ?? null;
    vista.abrirFicha({ tipo: "relato", nombreCapa: config.relatos.textos.panel, historia: modelo, enlaceFuentes, ...extra });
    avisarEnlace();
  }

  async function abrirRelatoRed() {
    await cargarRelatos();
    const modelo = relatoRedModelo();
    if (modelo === null || estado.seleccion !== null) {
      avisarEnlace();
      return false;
    }
    pintarRelatoRed(modelo);
    return true;
  }

  // Historia #1122: el botón de la cabecera. Lo pide la persona, así que sustituye la ficha abierta.
  async function verRelatoRed(origen = null) {
    await cargarRelatos();
    const modelo = relatoRedModelo();
    if (modelo === null) return false;
    cerrarFicha();
    pintarRelatoRed(modelo, { origen });
    return true;
  }

  // El botón solo se ofrece si hay historia de la red que abrir (#1122). Nada lo espera.
  async function ofrecerRelatoRed() {
    await cargarRelatos();
    vista.ponerRelatoRed?.(relatoRedModelo() === null ? null : config.relatos.textos.panel);
  }

  function avisarEnlace() {
    if (typeof alCambiarEnlace !== "function") return;
    const relato = estado.relatoRed ? { relato: "red" } : {};
    // El enlace señala un único municipio: el del tramo seleccionado, sea el elegido o un vecino
    // (#972; antes un tramo ajeno se descartaba, #407 CA6), y si no hay tramo, el elegido.
    let tramo = null;
    let municipio = estado.actual;
    if (estado.seleccion && admiteEnlace(capaPorId(estado.seleccion.capaId))) {
      const origen = origenDe(estado.seleccion.capaId, estado.seleccion.id);
      tramo = origen.id;
      municipio = origen.ine;
    }
    // #856: el modo solo va en el enlace si no es el de por defecto.
    // Sin modos (tests de historias anteriores) el estado es el de siempre, sin la clave `modo`.
    // #862: `historia` solo con el reproductor abierto (y un tramo); si no, la clave ni aparece.
    const historia = estado.reproductor !== null && tramo !== null ? { historia: true } : {};
    if (modos === null) {
      alCambiarEnlace({ municipio, tramo, ...historia, ...relato });
      return;
    }
    const modo = estado.modo !== null && estado.modo !== modos.porDefecto ? estado.modo : null;
    // #865: en Ruta con una vía, `via=`; el municipio sale de la vía, así que solo va con un tramo.
    if (rutaConVia()) {
      alCambiarEnlace({ municipio: tramo === null ? null : municipio, tramo, modo, ...historia, via: estado.via, ...relato });
      return;
    }
    // #864, #1126: con la comparación abierta, `vuelo=` con el periodo elegido (validado contra la
    // tabla al cargarla); es lo que dice en el enlace que la comparación está abierta.
    const vuelo = enComparacion() && tramo !== null && estado.vuelo !== null ? { vuelo: estado.vuelo } : {};
    alCambiarEnlace({ municipio, tramo, modo, ...historia, ...vuelo, ...relato });
  }

  function ponerFondo(id, porPersona = false) {
    if (!config.fondos.some((f) => f.id === id)) return;
    // #864, #1126 (CA12): con la comparación abierta la base no cambia (la derecha es la ortofoto actual).
    if (porPersona && estado.comparacion !== null && id !== fondoComparacion()) return;
    if (porPersona) estado.fondoElegido = true;
    estado.fondo = id;
    mapa.ponerFondo(id);
    vista.ponerFondo?.(id);
    actualizarAtribuciones();
  }

  async function cargarCapa(capa, ruta) {
    const json = await cargarJson(config.datos + ruta);
    if (!esFeatureCollection(json)) throw new Error("no es un FeatureCollection");
    // Sin medición no se enseña ningún tramo: la capa va a error (CA4 de #171).
    const resumen = esCandidato(capa) ? resumenMedicion(json.properties) : null;
    // Sin una modalidad conocida el tramo no se pinta y se registra el error (CA8 de #244).
    if (esCandidato(capa)) {
      const validos = json.features.filter((f) => {
        if (marcaRevision(f?.properties, config) !== null) return true;
        console.error(`Tramo ${String(f?.id)} sin modalidad de revisión válida: no se muestra`);
        return false;
      });
      return { json: { ...json, features: validos }, resumen };
    }
    return { json, resumen };
  }

  // Modelo de la ficha de un trazado, para el panel (historia #185). Los indicios y tramos
  // llevan la ficha de #94/#169 y los tramos además sus imágenes de comparación (#178).
  // Se puede enviar un aviso sobre un indicio o tramo publicado del municipio abierto, solo con
  // el interruptor encendido (CA1 y CA7 de #369).
  const esAvisable = (capa, idMapa) => {
    const origen = origenDe(capa.id, idMapa);
    return (
      avisos.abiertos === true &&
      esIndicio(capa) &&
      typeof avisos.avisable === "function" &&
      avisos.avisable(capa.id, origen.id, origen.ine) === true
    );
  };

  // Historia #460: el tramo de un indicio publicado por tramos, con la lista de sus hermanos del
  // municipio abierto. `null` si es un tramo a verificar o la feature no trae un `tramo` válido.
  function modeloTramo(capa, json, propiedades, id) {
    if (esCandidato(capa)) return null;
    const ficha = fichaTramo(propiedades);
    if (ficha === null) return null;
    const textos = config.tramos?.textos;
    if (textos === undefined) return null;
    if (ficha.estado === "sin_eje") return { estado: "sin_eje", textos };
    const ine = origenDe(capa.id, String(id)).ine;
    // Historia #825: en una capa por zona, los hermanos salen del fichero entero del municipio,
    // así que la lista cruza la capa de indicios y la informativa (abrirTramo enciende la suya).
    const todas = esZona(capa) ? estado.zonaCargada.get(claveZona(ficheroDe(capa), ine)) : undefined;
    const hermanos =
      todas !== undefined
        ? tramosHermanos({ features: todas.map((f) => ({ ...f, id: `${ine}:${f?.id}` })) }, propiedades.indicio)
        : tramosHermanos(json, propiedades.indicio, (f) => origenDe(capa.id, String(f.id)).ine === ine);
    const idDelFichero = (idMapa) =>
      todas !== undefined ? idMapa.slice(String(ine).length + 1) : origenDe(capa.id, idMapa).id;
    const pos = hermanos.findIndex((h) => h.idMapa === String(id));
    const lista =
      pos < 0 || hermanos.length < 2
        ? []
        : hermanos.map((h, i) => ({
            id: idDelFichero(h.idMapa),
            rotulo: rotuloCorto(h.ficha),
            longitud: longitudLegible(h.ficha.longitudM),
            muyCorto: h.ficha.muyCorto,
            actual: i === pos,
          }));
    const idDe = (i) => (i >= 0 && i < lista.length ? lista[i].id : null);
    return {
      estado: "con_eje",
      textos,
      rotulo: ficha.rotulo,
      aviso: ficha.aviso,
      muyCorto: ficha.muyCorto,
      nombreVia: (estado.vias && estado.vias.nombrePorId?.get(ficha.via)) || null,
      n: hermanos.length,
      lista,
      anteriorId: idDe(pos - 1),
      siguienteId: idDe(pos + 1),
    };
  }

  // --- recorrido por los vuelos (historia #862, ADR 0157) ------------------------------------
  // Las `properties` de la colección del tramo: en una capa por zona, las del fichero de su
  // municipio; en las demás, las del fichero cargado.
  function coleccionDe(capa, idMapa) {
    if (esZona(capa)) return estado.zonaPropiedades.get(claveZona(ficheroDe(capa), origenDe(capa.id, idMapa).ine)) ?? null;
    return estado.datos[capa.id]?.properties ?? null;
  }

  function recorridoDe(capa, propiedades, idMapa) {
    if (recorridos === null || !esIndicio(capa)) return null;
    return recorridos.ficha(propiedades, coleccionDe(capa, idMapa), config);
  }

  // Abre el reproductor del tramo de la ficha abierta. Devuelve false si no tiene recorrido válido.
  function abrirRecorrido({ desdeEnlace = false } = {}) {
    if (estado.reproductor !== null) return true;
    const elegida = featureSeleccionada();
    if (elegida === null) return false;
    const recorrido = recorridoDe(elegida.capa, elegida.feature.properties ?? {}, estado.seleccion.id);
    if (recorrido === null) return false;
    const handle = recorridos.abrir(recorrido, {
      desdeEnlace,
      alCerrar: () => {
        estado.reproductor = null;
        avisarEnlace();
      },
    });
    if (!handle) return false;
    estado.reproductor = handle;
    avisarEnlace();
    return true;
  }

  // Cierra el reproductor si está abierto (Escape lo cierra antes que la ficha). True si lo cerró.
  function cerrarRecorrido() {
    if (estado.reproductor === null) return false;
    estado.reproductor.cerrar();
    estado.reproductor = null; // por si `cerrar` no avisa
    return true;
  }

  function modeloFicha(capa, json, propiedades, id) {
    if (esIndicio(capa)) {
      const notas = notasComparacion(json?.properties);
      const delFichero = estado.origen[capa.id]?.get(String(id));
      return {
        tipo: capa.tipo,
        capaId: capa.id,
        id: delFichero ? delFichero.id : id,
        ...(delFichero ? { municipio: delFichero.ine } : {}),
        avisable: esAvisable(capa, id),
        nombreCapa: capa.nombre ?? capa.titulo,
        ficha: fichaIndicio(propiedades, config),
        comparacion: esCandidato(capa)
          ? fichaComparacion(propiedades, notas, config)
          : fichaImagenesIndicio(propiedades, notas, config),
        convergencia: separarSinCobertura(fichaConvergencia(propiedades)),
        desaparicion: fichaDesaparicion(propiedades),
        revision: esCandidato(capa) ? marcaRevision(propiedades, config) : null,
        revisionIndicio: esCandidato(capa) ? null : revisionIndicio(propiedades, config),
        campo: esCandidato(capa) ? null : marcaCampo(propiedades, config),
        informativo: esCandidato(capa) ? null : informativoIndicio(propiedades, config),
        tramo: modeloTramo(capa, json, propiedades, id),
        // #862: solo con un recorrido válido; sin él, el modelo es el de siempre (sin la clave).
        // #1126: con la comparación disponible (sus textos validados), el botón la abre.
        ...(recorridoDe(capa, propiedades, id) !== null ? { recorrido: true, ...(historia !== null ? { comparar: true } : {}) } : {}),
      };
    }
    // Capa global (#406): el id del mapa lleva el municipio; la ficha recibe el id del fichero
    // y el `ine` como dato del tramo (la vista no lo muestra).
    const origen = estado.origen[capa.id]?.get(String(id));
    const modelo = {
      tipo: "trazado",
      capaId: capa.id,
      id: origen ? origen.id : id,
      ...(origen ? { municipio: origen.ine } : {}),
      nombreCapa: capa.nombre ?? capa.titulo,
      ficha: fichaDe(capa, propiedades),
      atribucion: capa.atribucion,
    };
    if (capa.id !== config.fichaVia.capaId || !origen) return modelo;
    // Historia #405: la vía entera si `vias.json` la conoce; si no carga, la ficha del trazado con
    // un aviso; si el trozo no está en el fichero (o la vía no tiene municipios), la del trazado.
    if (estado.vias === false) return { ...modelo, nota: config.fichaVia.textos.noDisponible };
    if (estado.vias === null) return modelo;
    const via = estado.vias.porTrozo.get(`${origen.ine}|${origen.id}`);
    const ficha = via
      ? fichaVia(via, estado.municipios, estado.vias.aviso, config, contextoRetiradoDe(via.id), relatoDe(via.id))
      : null;
    return ficha === null ? modelo : { ...modelo, tipo: "via", via: ficha };
  }

  // Historia #730: las propiedades de las colecciones de indicios cargadas, en el orden del índice.
  function contextoRetiradoDe(viaId) {
    const colecciones = estado.municipios
      .map((m) => estado.zonaPropiedades.get(claveZona("discrepancias", m.ine)))
      .filter((p) => p !== undefined);
    return contextoRetiradoVia(viaId, colecciones);
  }

  // Historia #405: la vía resaltada deja de estarlo al abrir otra ficha o cerrarla.
  function quitarResaltadoVia({ forzar = false } = {}) {
    if (!estado.viaResaltada) return;
    if (!forzar && rutaConVia()) return; // #865: en Ruta la vía elegida sigue resaltada
    estado.viaResaltada = false;
    mapa.quitarResaltadoVia?.();
  }

  // El botón de la vía entera: resalta y encuadra todos los trozos no astilla de la vía de la ficha abierta, de
  // cualquier municipio (las vías ya están cargadas). No cambia el municipio ni pide nada.
  function verViaEntera() {
    const s = estado.seleccion;
    if (s === null || s.capaId !== config.fichaVia.capaId || !estado.vias) return false;
    const origen = origenDe(s.capaId, s.id);
    const via = estado.vias.porTrozo.get(`${origen.ine}|${origen.id}`);
    if (!via) return false;
    const ids = via.trozos
      .filter((t) => t.astilla !== true && estado.origen[s.capaId]?.has(`${t.municipio}:${t.id}`))
      .map((t) => `${t.municipio}:${t.id}`);
    if (ids.length === 0 || typeof mapa.resaltarVia !== "function") return false;
    estado.viaResaltada = mapa.resaltarVia(s.capaId, ids) === true;
    return estado.viaResaltada;
  }

  // --- modo Ruta (historia #865) -----------------------------------------------------------
  // Una vía pecuaria elegida (selector, mapa o enlace): se cargan sus municipios (como mucho 2), el
  // mapa la resalta y encuadra, atenúa las demás vías y los indicios de otras, y la tarjeta pinta su
  // cinta. Los datos son los ya publicados (`vias.json` y los indicios del municipio).
  function enRuta() {
    return ruta !== null && modoActual()?.cinta === true;
  }
  function rutaConVia() {
    return estado.via !== null && enRuta();
  }
  const viaElegida = () => (estado.via !== null && estado.vias ? (estado.vias.porId.get(estado.via) ?? null) : null);
  function municipiosDeVia() {
    if (!rutaConVia()) return [];
    const via = viaElegida();
    return (via?.municipios ?? []).filter((ine) => estado.municipios.some((m) => m.ine === ine));
  }
  // Indicios de la vía cargados, uno por id del fichero (un tramo en la linde está en los dos), con
  // el id del mapa: primero el del municipio elegido.
  function featuresDeRuta() {
    const todas = estado.datos[CAPA_INDICIOS_RUTA]?.features ?? [];
    const porOrigen = new Map();
    for (const f of todas) {
      const origen = estado.origen[CAPA_INDICIOS_RUTA]?.get(String(f?.id));
      if (!origen) continue;
      const previo = porOrigen.get(origen.id);
      if (previo === undefined || (origen.ine === estado.actual && previo.ine !== estado.actual)) porOrigen.set(origen.id, { ine: origen.ine, f });
    }
    return [...porOrigen.values()].map((x) => x.f);
  }
  // Historia #1127: tarjeta de Cuida y puntos de sus tramos en el mapa. Fuera de Cuida no hay nada.
  function modeloDeCuida() {
    const textos = config.textos.cuida;
    const municipio = estado.municipios.find((m) => m.ine === estado.actual);
    if (!municipio) return { estado: "sin_municipio", filas: [] };
    const base = { municipio: municipio.nombre, ine: municipio.ine, filas: [] };
    const listas = estado.capasMunicipioListas === municipio.ine;
    const indicios = capaPorId(CAPA_INDICIOS_RUTA);
    const clave = claveZona(CAPA_INDICIOS_RUTA, municipio.ine);
    const conIndicios = indicios !== undefined && CAPA_INDICIOS_RUTA in municipio.capas;
    const conCandidatos = "candidatos" in municipio.capas;
    // Un fichero caído: se dice y no se muestra un recuento parcial.
    if ((conIndicios && estado.zonaFallida.has(clave)) || estado.fallidasMunicipio.has("candidatos")) {
      return { ...base, estado: "error", mensaje: textos.error.replaceAll("{municipio}", municipio.nombre) };
    }
    if ((conIndicios && !estado.zonaCargada.has(clave)) || (conCandidatos && !listas)) return { ...base, estado: "cargando" };
    const modelo = modeloCuida({
      candidatos: (estado.datos.candidatos?.features ?? []).map((f) => ({ idMapa: f.id, feature: f })),
      discrepancias: conIndicios
        ? featuresDeZona(indicios, municipio.ine).map((f) => ({ idMapa: `${municipio.ine}:${f.id}`, feature: f }))
        : [],
      nombreVia: (id) => (estado.vias && estado.vias.nombrePorId?.get(id)) || null,
      invertido: estado.ordenInvertido,
      config,
    });
    if (modelo.n === 0) return { ...base, estado: "vacio", mensaje: textos.vacio.replaceAll("{municipio}", municipio.nombre) };
    return { ...base, ...modelo, estado: "ok" };
  }

  // Historia #1129: resumen del municipio en la tarjeta de Conoce. Sin municipio o en otra pestaña
  // no hay nada; los relatos se piden aquí la primera vez.
  function modeloDeResumen() {
    const textos = config.textos.municipio;
    const municipio = estado.municipios.find((m) => m.ine === estado.actual);
    if (!enResumen() || !municipio) return null;
    const base = { ine: municipio.ine, municipio: municipio.nombre, titulo: textos.resumen.replaceAll("{municipio}", municipio.nombre) };
    if (config.relatos?.validacion && estado.relatos === null) {
      cargarRelatos().then(() => vista.ponerResumenMunicipio?.(modeloDeResumen()));
    }
    const tramos = modeloDeCuida();
    const relatosListos = !config.relatos?.validacion || estado.relatos !== null;
    if (estado.vias === null || !relatosListos || tramos.estado === "cargando") return { ...base, cargando: textos.cargando };
    const uno = (n, singular, plural) => (n === 1 ? singular : plural.replaceAll("{n}", String(n)));
    const lineas = [];
    let error = estado.vias === false || tramos.estado === "error";
    let sinVias = null;
    if (estado.vias) {
      const r = resumenMunicipio({ ine: municipio.ine, vias: estado.vias.porId, relatos: estado.relatos ? estado.relatos.porVia : null });
      if (r.vias === 0) sinVias = textos.sinVias;
      else {
        lineas.push(uno(r.vias, textos.viaUna, textos.vias));
        lineas.push(r.km < 0.5 ? textos.kmMenos : textos.km.replaceAll("{n}", String(Math.round(r.km))));
        if (r.relatos > 0) lineas.push(uno(r.relatos, textos.relatoUno, textos.relatos));
      }
    }
    return {
      ...base,
      lineas,
      sinVias,
      tramos: tramos.estado === "ok" ? uno(tramos.n, textos.tramoUno, textos.tramos) : null,
      error: error ? textos.error.replaceAll("{municipio}", municipio.nombre) : null,
    };
  }

  // Historia #1129: «Esta vía tiene N tramos por comprobar». Los indicios de sus municipios salen de
  // lo ya cargado y, si falta alguno, de su fichero (una vez por municipio).
  const indiciosDeVia = new Map(); // ine -> promesa de features
  function indiciosDe(municipio) {
    const cargados = estado.zonaCargada.get(claveZona(CAPA_INDICIOS_RUTA, municipio.ine));
    if (cargados !== undefined) return Promise.resolve(cargados);
    if (!indiciosDeVia.has(municipio.ine)) {
      const capa = capaPorId(CAPA_INDICIOS_RUTA);
      const promesa = cargarCapa(capa, municipio.capas[CAPA_INDICIOS_RUTA]).then(({ json }) => json.features);
      promesa.catch(() => indiciosDeVia.delete(municipio.ine)); // lo que falló se vuelve a pedir
      indiciosDeVia.set(municipio.ine, promesa);
    }
    return indiciosDeVia.get(municipio.ine);
  }

  async function completarTramosDeVia(viaId) {
    const textos = config.textos.municipio;
    if (textos === undefined || capaPorId(CAPA_INDICIOS_RUTA) === undefined) return;
    const seleccion = estado.seleccion;
    await viasPendiente;
    const via = estado.vias ? estado.vias.porId.get(viaId) : undefined;
    if (!via) return;
    const municipios = estado.municipios
      .filter((m) => (via.municipios ?? []).includes(m.ine) && CAPA_INDICIOS_RUTA in m.capas)
      .sort((a, b) => (b.ine === estado.actual) - (a.ine === estado.actual));
    let porMunicipio;
    try {
      porMunicipio = await Promise.all(municipios.map(async (m) => ({ ine: m.ine, features: await indiciosDe(m) })));
    } catch {
      if (estado.seleccion === seleccion) vista.ponerTramosVia?.({ error: textos.viaError });
      return;
    }
    if (estado.seleccion !== seleccion) return;
    const filas = tramosDeVia(viaId, porMunicipio, config);
    if (filas.length === 0) return;
    const actual = estado.municipios.find((m) => m.ine === estado.actual);
    const revisados = estado.capasMunicipioListas === estado.actual
      ? (estado.datos.candidatos?.features ?? []).filter((f) => informativoIndicio(f?.properties, config) === null).length
      : 0;
    const uno = (n, singular, plural) => (n === 1 ? singular : plural).replaceAll("{n}", String(n)).replaceAll("{municipio}", actual?.nombre ?? "");
    vista.ponerTramosVia?.({
      texto: uno(filas.length, textos.viaTramoUno, textos.viaTramos),
      verlos: textos.verlos,
      ocultarlos: textos.ocultarlos,
      lista: textos.viaLista,
      // La fila que lleva a otro municipio lo dice (su tramo cambia el municipio elegido).
      filas: filas.map((f) =>
        f.ine === estado.actual ? f : { ...f, municipio: municipios.find((m) => m.ine === f.ine)?.nombre },
      ),
      revisados: revisados > 0 ? uno(revisados, textos.viaRevisadoUno, textos.viaRevisados) : null,
      verEnCuida: textos.verEnCuida,
    });
  }

  // La fila de la ficha de vía: como en la lista de Cuida; si su municipio no está dibujado, se
  // elige y se abre el tramo al cargar.
  function abrirTramoDeVia(ine, id) {
    if (abrirTramoDeCapa(CAPA_INDICIOS_RUTA, `${ine}:${id}`)) return;
    elegirMunicipio(ine, { tramo: id });
  }

  const verCuida = () => elegirModo("cuida");

  function refrescarCuida() {
    vista.ponerResumenMunicipio?.(modeloDeResumen());
    if (!config.textos.cuida) return;
    if (!enCuida()) {
      vista.ponerCuida?.(null);
      mapa.ponerPuntosTramos?.([]);
      return;
    }
    const modelo = modeloDeCuida();
    vista.ponerCuida?.({ ...modelo, invertido: estado.ordenInvertido, conKit: estado.kit.has(estado.actual) });
    mapa.ponerPuntosTramos?.(
      modelo.filas
        .filter((f) => f.medio !== null && estado.capas[f.capaId]?.visible === true)
        .map((f) => ({ clave: f.clave, capaId: f.capaId, idMapa: f.idMapa, lonlat: f.medio })),
      (punto) => abrirTramoDeCapa(punto.capaId, punto.idMapa, vista.origenCuida?.(punto.clave)),
    );
  }

  function invertirOrdenCuida() {
    estado.ordenInvertido = !estado.ordenInvertido;
    refrescarCuida();
    vista.anunciar?.(estado.ordenInvertido ? config.textos.cuida.ordenMenos : config.textos.cuida.ordenMas);
  }

  function refrescarRuta() {
    refrescarCuida();
    if (ruta === null) return;
    if (!enRuta() || !estado.vias) {
      ruta.vista.poner(enRuta() ? { lista: [], elegida: null, seleccion: null } : null);
      return;
    }
    const via = viaElegida();
    const ines = municipiosDeVia().filter((ine) => CAPA_INDICIOS_RUTA in (estado.municipios.find((m) => m.ine === ine)?.capas ?? {}));
    const clave = (ine) => claveZona(CAPA_INDICIOS_RUTA, ine);
    const features = via ? featuresDeRuta() : [];
    const antes = [...estado.rutaIds].join("|");
    estado.rutaIds = new Set(features.filter((f) => f?.properties?.tramo?.via === via?.id).map((f) => String(f.id)));
    if (rutaConVia() && [...estado.rutaIds].join("|") !== antes) mapa.reestilar?.(CAPA_INDICIOS_RUTA, atenuadoZona(CAPA_INDICIOS_RUTA));
    const sel = estado.seleccion?.capaId === CAPA_INDICIOS_RUTA ? String(estado.seleccion.id) : null;
    const modelo = modeloRuta(
        {
          vias: estado.vias.porId,
          municipios: estado.municipios,
          via,
          features,
          cargando: ines.some((ine) => !estado.zonaCargada.has(clave(ine)) && !estado.zonaFallida.has(clave(ine))),
          error: ines.some((ine) => estado.zonaFallida.has(clave(ine))),
          seleccion: sel,
          textos: ruta.textos,
          seguimiento: { activo: estado.seguimiento.activo, disponible: estado.seguimiento.disponible },
          cercana: estado.seguimiento.cercana ? (estado.vias.porId.get(estado.seguimiento.cercana) ?? null) : null,
        },
        ruta,
    );
    // Historia #1108: con «Estado de los caminos» apagado, la cinta no marca tramos ni dice que no los haya.
    // Los revisados a mano no llevan km: la cinta no los pinta y lo dice. El estado de la cinta es
    // el del control: encendido si alguna de sus dos capas lo está.
    const conRevisados = municipiosDeVia().some((ine) => "candidatos" in (estado.municipios.find((m) => m.ine === ine)?.capas ?? {}));
    const apagado = ![CAPA_INDICIOS_RUTA, "candidatos"].some((id) => estado.capas[id]?.visible === true);
    ruta.vista.poner({ ...modelo, apagado, conRevisados, extremos: extremosDeRuta(), contactos: contactosDeRuta() });
  }
  // Resalta la vía elegida (sus trozos no astilla de cualquier municipio) y atenúa lo demás.
  function pintarViaDeRuta({ encuadrar = true } = {}) {
    const capaVias = config.fichaVia.capaId;
    const via = rutaConVia() ? viaElegida() : null;
    const ids = new Set(
      (via?.trozos ?? []).filter((t) => t.astilla !== true && estado.origen[capaVias]?.has(`${t.municipio}:${t.id}`)).map((t) => `${t.municipio}:${t.id}`),
    );
    quitarResaltadoVia({ forzar: true });
    if (ids.size > 0 && typeof mapa.resaltarVia === "function") {
      estado.viaResaltada = mapa.resaltarVia(capaVias, [...ids], { encuadrar }) === true;
    }
    mapa.reestilar?.(capaVias, via ? (f) => !ids.has(String(f?.id)) : null);
    mapa.reestilar?.(CAPA_INDICIOS_RUTA, atenuadoZona(CAPA_INDICIOS_RUTA));
  }
  async function elegirVia(id, { anunciar = true, encuadrar = true } = {}) {
    if (!enRuta()) return false;
    await viasPendiente;
    const via = estado.vias ? estado.vias.porId.get(id) : undefined;
    const ines = (via?.municipios ?? []).filter((ine) => estado.municipios.some((m) => m.ine === ine));
    if (!via || ines.length === 0 || !enRuta()) return false; // desconocida: se ignora
    estado.via = via.id;
    estado.rutaIds = new Set();
    mapa.quitarExtremo?.();
    cargarEjes();
    refrescarRuta();
    if (!ines.includes(estado.actual)) {
      await elegirMunicipio(ines[0]);
    } else {
      cerrarFicha();
      const elegido = estado.municipios.find((m) => m.ine === estado.actual);
      cargarZona(mapa.encuadreActual?.() ?? elegido.bbox);
    }
    if (estado.via !== via.id || !enRuta()) return false; // otra elección más reciente manda
    refrescarRuta(); // primero la tarjeta: el encuadre cuenta con su alto (móvil)
    pintarViaDeRuta({ encuadrar }); // #1147: siguiendo la posición no se mueve el mapa
    alCambiarViaElegida?.();
    avisarEnlace();
    if (anunciar) vista.anunciar?.(via.nombre);
    return true;
  }
  // Al salir del modo Ruta, todo vuelve a como estaba: sin vía, sin resaltado ni atenuado.
  function soltarVia() {
    if (estado.via === null) return;
    estado.via = null;
    estado.rutaIds = new Set();
    mapa.quitarExtremo?.();
    quitarResaltadoVia({ forzar: true });
    mapa.reestilar?.(config.fichaVia.capaId, null);
    mapa.reestilar?.(CAPA_INDICIOS_RUTA, atenuadoZona(CAPA_INDICIOS_RUTA));
    alCambiarViaElegida?.();
  }

  // --- recorrer una vía (historia #1147) ----------------------------------------------------
  // Los trozos (ids del mapa) de la vía elegida en Recorre, para que el seguimiento mida solo esa.
  function viaParaSeguir() {
    const via = rutaConVia() ? viaElegida() : null;
    if (!via) return null;
    const ids = (via.trozos ?? []).filter((t) => t.astilla !== true).map((t) => `${t.municipio}:${t.id}`);
    const de = ejesDeVia();
    return { ids, nombre: typeof via.nombre === "string" ? via.nombre.trim() : null, ...(de === null ? {} : { ejes: de }) };
  }
  // Lo que cambia en el seguimiento. `cercana` llega como id de trozo del mapa y se guarda como vía.
  function ponerSeguimiento({ activo, disponible, cercana }) {
    let via = null;
    if (cercana !== null && cercana !== undefined && estado.vias) {
      const origen = origenDe(config.fichaVia.capaId, cercana);
      via = estado.vias.porTrozo.get(`${origen.ine}|${origen.id}`)?.id ?? null;
    }
    estado.seguimiento = { activo: activo === true, disponible: disponible !== false, cercana: via };
    if (enRuta()) refrescarRuta();
  }
  // La persona acepta la vía cercana: nunca se elige sola.
  const elegirViaCercana = (id) => elegirVia(id, { encuadrar: false });
  // «Ver la ficha de la vía»: la ficha de siempre, sobre un trozo cargado (antes, del municipio elegido).
  function verFichaVia(origen = null) {
    const via = rutaConVia() ? viaElegida() : null;
    const capaId = config.fichaVia.capaId;
    const trozos = (via?.trozos ?? []).filter((t) => t.astilla !== true && estado.origen[capaId]?.has(`${t.municipio}:${t.id}`));
    const trozo = trozos.find((t) => t.municipio === estado.actual) ?? trozos[0];
    return trozo === undefined ? false : abrirTramoDeCapa(capaId, `${trozo.municipio}:${trozo.id}`, origen, { encuadrar: false });
  }
  // --- comparación de vuelos (historia #864, ADR 0161; en la ficha desde #1126, ADR 0181) ------
  // La cortina enseña a la izquierda un vuelo antiguo del IGN de la tabla `recorrido` del municipio
  // abierto (la de su fichero de indicios; si aún no está, la de sus tramos revisados) y a la derecha
  // la ortofoto actual. Solo existe con la ficha de un tramo con recorrido abierta y la comparación
  // pedida. Sin municipio, sin tabla o sin zoom suficiente no hay capa ni teselas.
  function enComparacion() {
    return historia !== null && estado.comparacion !== null;
  }
  const fondoComparacion = () => historia?.fondo ?? "ortofoto";
  // `undefined` mientras no se sabe (cargando), `null` si el municipio no tiene tabla.
  function tablaDeVuelos() {
    if (estado.actual === null) return null;
    const clave = claveZona(CAPA_INDICIOS_RUTA, estado.actual);
    const indicios = estado.zonaPropiedades.get(clave);
    if (indicios?.recorrido !== undefined) return indicios.recorrido;
    const candidatos = estado.datos.candidatos?.properties?.recorrido;
    if (candidatos !== undefined) return candidatos;
    const municipio = estado.municipios.find((m) => m.ine === estado.actual);
    if (!municipio) return null;
    // Sin tabla en lo cargado: se espera a lo que falta; con todo cargado (o fallido), no hay vuelos.
    const indiciosPendientes =
      CAPA_INDICIOS_RUTA in municipio.capas && !estado.zonaCargada.has(clave) && !estado.zonaFallida.has(clave);
    const candidatosPendientes = "candidatos" in municipio.capas && estado.capasMunicipioListas !== estado.actual;
    return indiciosPendientes || candidatosPendientes ? undefined : null;
  }
  function refrescarHistoria() {
    if (historia === null) return;
    if (!enComparacion()) {
      historia.vista.poner(null);
      ponerCortina(null);
      return;
    }
    const tabla = tablaDeVuelos();
    const modelo = historia.modelo({
      municipio: estado.actual !== null,
      tabla,
      zoom: mapa.zoomActual?.() ?? null,
      zoomMinimo: historia.zoomMinimo,
      pedido: estado.vuelo,
      textos: historia.textos,
    });
    // CA8 de #864, CA13 de #1126: un vuelo del enlace (o elegido) que no está en la tabla ya cargada
    // se olvida; sin vuelo pedido, el enlace lleva el que se ve (el más antiguo con cobertura).
    if (tabla !== undefined) {
      const periodo = modelo.vuelo?.periodo ?? null;
      if (estado.vuelo !== periodo) {
        estado.vuelo = periodo;
        avisarEnlace();
      }
    }
    historia.vista.poner(modelo);
    ponerCortina(modelo.estado === "lista" ? modelo.vuelo : null);
  }
  // Abre la comparación del tramo de la ficha (CA5 de #1126): guarda el fondo y la paleta, pone la
  // ortofoto y el trazo fino y acerca el mapa si hace falta. False si no hay tramo con recorrido.
  function abrirComparacion() {
    if (historia === null) return false;
    if (estado.comparacion !== null) return true;
    const elegida = featureSeleccionada();
    if (elegida === null || recorridoDe(elegida.capa, elegida.feature.properties ?? {}, estado.seleccion.id) === null) return false;
    const paleta = modoActual()?.paleta ?? null;
    estado.comparacion = { fondo: estado.fondo, paleta, fondoElegido: estado.fondoElegido };
    ponerFondo(fondoComparacion());
    const paletaComparacion = historia.paleta ?? "hiloFino";
    mapa.ponerPaleta?.(paletaComparacion);
    vista.ponerComparacion?.(true, paletaComparacion);
    const zoom = mapa.zoomActual?.();
    if (Number.isFinite(historia.zoomMinimo) && !(Number.isFinite(zoom) && zoom >= historia.zoomMinimo)) {
      mapa.encuadrarRasgo?.(estado.seleccion.capaId, estado.seleccion.id);
    }
    // Su tabla de vuelos va en el fichero de indicios del municipio, que se pide aunque esté apagado.
    if (estado.actual !== null) {
      const municipio = estado.municipios.find((m) => m.ine === estado.actual);
      const encuadre = mapa.encuadreActual?.() ?? municipio?.bbox;
      if (encuadre) cargarZona(encuadre);
    }
    refrescarHistoria();
    avisarEnlace();
    return true;
  }
  // Cierra la comparación: quita la cortina y, con `restaurar`, vuelve al fondo y la paleta de antes
  // (al cambiar de pestaña no se restaura: mandan los de la pestaña nueva). True si estaba abierta.
  function cerrarComparacion({ restaurar = true, avisar = true } = {}) {
    if (estado.comparacion === null) return false;
    const previa = estado.comparacion;
    estado.comparacion = null;
    estado.vuelo = null;
    refrescarHistoria();
    vista.ponerComparacion?.(false, previa.paleta);
    if (restaurar) {
      ponerFondo(previa.fondo);
      estado.fondoElegido = previa.fondoElegido;
      if (previa.paleta !== null) mapa.ponerPaleta?.(previa.paleta);
    }
    if (avisar) avisarEnlace();
    return true;
  }
  // Pone (o quita, con `null`) la capa del vuelo; la atribución del vuelo entra con la capa.
  function ponerCortina(vuelo) {
    const actual = estado.cortina;
    if (vuelo === null) {
      if (actual === null) return;
      estado.cortina = null;
      historia?.vista.avisarVuelo?.(null);
      mapa.quitarCortina?.();
      actualizarAtribuciones();
      return;
    }
    if (actual !== null && actual.capa === vuelo.capa && actual.ine === estado.actual) return;
    const municipio = estado.municipios.find((m) => m.ine === estado.actual);
    if (!municipio) return;
    const nueva = { periodo: vuelo.periodo, capa: vuelo.capa, atribucion: vuelo.atribucion, ine: municipio.ine, fallo: false };
    estado.cortina = nueva;
    historia.vista.avisarVuelo?.(null); // cortina nueva: el aviso de la anterior se va
    // #912: una vez por capa y solo con el texto aprobado (`historia.avisoVuelo`, no nulo).
    const alFallar = () => {
      if (estado.cortina !== nueva || nueva.fallo || typeof historia.avisoVuelo !== "string") return;
      nueva.fallo = true;
      historia.vista.avisarVuelo?.(historia.avisoVuelo);
    };
    mapa.ponerCortina?.({ servidor: vuelo.servidor, capaWms: vuelo.capa, limites: municipio.bbox, zoomMinimo: historia.zoomMinimo, alFallar });
    actualizarAtribuciones();
  }
  // El selector de la tarjeta: el vuelo de la izquierda (y del enlace).
  function elegirVuelo(periodo) {
    if (!enComparacion() || typeof periodo !== "string") return;
    estado.vuelo = periodo;
    refrescarHistoria();
    avisarEnlace();
  }

  // En Ruta, pulsar una vía pecuaria en el mapa la elige; pulsar la ya elegida abre su ficha.
  function viaPulsadaEnRuta(capa, id) {
    if (!enRuta() || capa.id !== config.fichaVia.capaId || !estado.vias) return false;
    const origen = origenDe(capa.id, id);
    const via = estado.vias.porTrozo.get(`${origen.ine}|${origen.id}`);
    if (!via || via.id === estado.via) return false;
    mapa.deseleccionar?.();
    elegirVia(via.id);
    return true;
  }
  // Un tramo de la cinta: centra el indicio y abre su ficha de siempre (enciende la capa si hace falta).
  const abrirIndicioDeRuta = (idMapa) => abrirTramoDeCapa(CAPA_INDICIOS_RUTA, idMapa);
  // #865, #1127: lo mismo para un tramo de la lista de Cuida (de cualquiera de sus dos capas).
  // `origen`: a quién devolver el foco al cerrar la ficha.
  function abrirTramoDeCapa(capaId, idMapa, origen = null, { encuadrar = true } = {}) {
    const capa = capaPorId(capaId);
    const feature = estado.datos[capaId]?.features.find((f) => String(f.id) === String(idMapa));
    if (!capa || !feature) return false;
    if (!estado.capas[capa.id].visible) {
      cambiarCapa(capa.id, true);
      vista.marcarCapa?.(capa.id, true);
    }
    mapa.seleccionar(capa.id, String(idMapa));
    abrirFicha(capa, feature.properties ?? {}, String(idMapa), origen);
    if (encuadrar) mapa.encuadrarRasgo?.(capa.id, String(idMapa));
    return true;
  }

  function abrirFicha(capa, propiedades, id, origen = null) {
    if (viaPulsadaEnRuta(capa, id)) return;
    cerrarRecorrido();
    cerrarComparacion({ avisar: false }); // #1126: la comparación es del tramo de la ficha
    avisos.alCambiarFicha?.();
    quitarResaltadoVia();
    estado.seleccion = { capaId: capa.id, id };
    const modelo = modeloFicha(capa, estado.datos[capa.id], propiedades, id);
    pintarFicha(origen === null ? modelo : { ...modelo, origen });
    ruta?.vista.marcar?.(capa.id === CAPA_INDICIOS_RUTA ? String(id) : null);
    avisarEnlace();
    prepararGpx(capa, id);
  }

  // --- GPX de un tramo (historia #412) ----------------------------------------------------
  // El `.procedencia.json` del fichero del tramo se pide una vez al abrir su ficha (y se guarda);
  // al pulsar el botón no hay ninguna petición. Sin procedencia válida y publicable, no hay botón.
  async function procedenciaGpx(capa, ine) {
    const clave = claveZona(capa.id, ine);
    if (estado.procedencias.has(clave)) return estado.procedencias.get(clave);
    const ruta = estado.municipios.find((m) => m.ine === ine)?.capas?.[capa.id];
    let json = null;
    if (typeof ruta === "string") {
      try {
        const leida = await cargarJson(`${config.datos}${ruta}.procedencia.json`);
        json = gpx.procedenciaUtil(leida) === null ? null : leida;
      } catch {
        json = null; // sin procedencia legible no se ofrece la descarga
      }
    }
    estado.procedencias.set(clave, json);
    return json;
  }

  async function prepararGpx(capa, idMapa) {
    if (gpx === null || !config.gpx.capas.includes(capa.id)) return;
    const procedencia = await procedenciaGpx(capa, origenDe(capa.id, idMapa).ine);
    const vigente = () => {
      const s = estado.seleccion;
      return s !== null && s.capaId === capa.id && s.id === idMapa;
    };
    if (procedencia === null || !vigente()) return;
    vista.ponerGpx?.(true);
    await prepararGpxVia(capa, vigente);
  }

  // Historia #413: la vía de la ficha abierta (con sus trozos no astilla en el orden determinista:
  // municipios de `via.municipios`, después `id`), o null si no hay ficha de vía.
  function viaDeSeleccion() {
    const s = estado.seleccion;
    if (s === null || s.capaId !== config.fichaVia.capaId || !estado.vias) return null;
    const origen = origenDe(s.capaId, s.id);
    const via = estado.vias.porTrozo.get(`${origen.ine}|${origen.id}`);
    if (!via || !Array.isArray(via.municipios)) return null;
    const orden = (m) => via.municipios.indexOf(m);
    const trozos = via.trozos
      .filter((t) => t.astilla !== true)
      .sort((a, b) => orden(a.municipio) - orden(b.municipio) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    if (trozos.length === 0 || trozos.some((t) => orden(t.municipio) < 0)) return null;
    return { via, trozos };
  }

  // El botón de la vía entera solo sale si cada municipio que aporta trozos tiene procedencia publicable.
  async function prepararGpxVia(capa, vigente) {
    if (typeof gpx.crearVia !== "function" || capa.id !== config.fichaVia.capaId) return;
    const elegida = viaDeSeleccion();
    if (elegida === null) return;
    for (const m of new Set(elegida.trozos.map((t) => t.municipio))) {
      if ((await procedenciaGpx(capa, m)) === null) return;
    }
    if (vigente()) vista.ponerGpxVia?.(true);
  }

  // Genera y entrega el GPX de la vía entera de la ficha abierta. Sin un trozo cargado o con una
  // geometría no válida no se entrega nada: siempre el mismo mensaje genérico.
  function descargarGpxVia() {
    const fallo = () => {
      vista.mostrarMensaje(config.gpx.textos.falloVia);
      return false;
    };
    if (gpx === null || typeof gpx.crearVia !== "function") return fallo();
    const elegida = viaDeSeleccion();
    if (elegida === null) return fallo();
    const capaId = estado.seleccion.capaId;
    const features = estado.datos[capaId]?.features ?? [];
    const trozos = [];
    const procedencias = new Map();
    for (const t of elegida.trozos) {
      const feature = features.find((f) => String(f.id) === `${t.municipio}:${t.id}`);
      if (!feature) return fallo();
      trozos.push({ municipio: t.municipio, feature });
      procedencias.set(t.municipio, estado.procedencias.get(claveZona(capaId, t.municipio)) ?? null);
    }
    const ficha = fichaVia(elegida.via, estado.municipios, estado.vias.aviso, config);
    try {
      const { xml, nombre } = gpx.crearVia({
        via: { id: elegida.via.id, nombre: elegida.via.nombre },
        trozos,
        procedencias,
        continuacion: ficha?.continuacion ?? null,
        fecha: gpx.hoy(),
      });
      gpx.entregar(nombre, xml);
      return true;
    } catch {
      return fallo();
    }
  }

  // Genera y entrega el GPX del tramo seleccionado. Un fallo es siempre el mismo mensaje genérico.
  function descargarGpx() {
    const textos = config.gpx.textos;
    const elegida = gpx === null ? null : featureSeleccionada();
    if (elegida === null) {
      vista.mostrarMensaje(config.textos.tramoNoPublicado);
      return false;
    }
    const { capa, feature } = elegida;
    const origen = origenDe(capa.id, estado.seleccion.id);
    try {
      const { xml, nombre } = gpx.crear({
        capaId: capa.id,
        municipio: origen.ine,
        id: origen.id,
        feature,
        procedencia: estado.procedencias.get(claveZona(capa.id, origen.ine)) ?? null,
        fecha: gpx.hoy(),
      });
      gpx.entregar(nombre, xml);
      return true;
    } catch (error) {
      vista.mostrarMensaje(error?.codigo === "vacia" ? textos.vacio : textos.fallo);
      return false;
    }
  }

  // `opciones.devolverFoco`: solo cuando la persona cierra con el botón de cerrar o con Escape.
  function cerrarFicha(opciones) {
    if (estado.seleccion === null) {
      if (!estado.relatoRed) return;
      estado.relatoRed = false;
      vista.cerrarFicha(opciones);
      avisarEnlace();
      return;
    }
    cerrarRecorrido();
    cerrarComparacion({ avisar: false }); // #1126: con la ficha se va la comparación
    avisos.alCambiarFicha?.();
    quitarResaltadoVia();
    estado.seleccion = null;
    mapa.deseleccionar();
    vista.cerrarFicha(opciones);
    ruta?.vista.marcar?.(null);
    avisarEnlace();
  }

  function quitarCapasDelMunicipio() {
    for (const capa of capasPorMunicipio) {
      mapa.quitarCapa(capa.id);
      estado.capas[capa.id].cargada = false;
      delete estado.datos[capa.id];
      if (esCandidato(capa)) vista.ponerResumenCapa(capa.id, null);
      vista.ponerRecuentoCapa?.(capa.id, null);
    }
  }

  // El fallo de una capa global sigue a la vista al cambiar de municipio (#406, CA6).
  function mostrarErroresGlobales(extra = []) {
    const todos = [...estado.erroresGlobales, ...estado.zonaFallida.values(), ...extra];
    if (todos.length > 0) vista.mostrarMensaje(todos.join(" "));
  }

  // Tras cambiar los fallos de la zona (nuevo, reintentado o liberado), el mensaje se rehace con
  // todo lo que sigue fallando. Sin fallos no se toca (puede haber otro aviso a la vista).
  let hayErroresZonaMostrados = false;
  function refrescarMensajes() {
    const hay = estado.zonaFallida.size > 0;
    if (!hay && !hayErroresZonaMostrados) return;
    hayErroresZonaMostrados = hay;
    vista.limpiarMensaje();
    mostrarErroresGlobales(estado.erroresMunicipio);
  }

  // Historia #406: una vez, todos los municipios del índice que listan la capa, en una sola
  // colección. Los ids de feature se repiten entre municipios (una vía en la linde está en los
  // dos ficheros), así que en el mapa llevan el `ine` como prefijo; los ficheros no cambian.
  async function cargarCapasGlobales() {
    for (const capa of config.capas.filter(esGlobal)) {
      const con = estado.municipios.filter((m) => capa.id in m.capas);
      if (con.length === 0) {
        vista.ponerEstadoCapa(capa.id, estadoVacio(capa));
        continue;
      }
      vista.ponerEstadoCapa(capa.id, "cargando");
      const resultados = await Promise.allSettled(con.map((m) => cargarCapa(capa, m.capas[capa.id])));
      const origen = new Map();
      const features = [];
      const errores = [];
      resultados.forEach((resultado, i) => {
        const municipio = con[i];
        if (resultado.status === "rejected") {
          errores.push(mensajeErrorCapa(capa, municipio));
          return;
        }
        for (const f of resultado.value.json.features) {
          if (f?.id === undefined || f?.id === null) {
            features.push(f);
            continue;
          }
          const idMapa = `${municipio.ine}:${f.id}`;
          origen.set(idMapa, { ine: municipio.ine, id: String(f.id) });
          features.push({ ...f, id: idMapa });
        }
      });
      estado.erroresGlobales.push(...errores);
      if (errores.length === con.length) {
        vista.ponerEstadoCapa(capa.id, "error");
        continue;
      }
      const geojson = { type: "FeatureCollection", features };
      estado.origen[capa.id] = origen;
      estado.datos[capa.id] = geojson;
      mapa.anadirCapa(capa.id, geojson, {
        ...opcionesDeEstilo(capa, config),
        orden: capa.orden,
        alPulsar: (propiedades, id) => abrirFicha(capa, propiedades, id),
      });
      mapa.mostrarCapa(capa.id, estado.capas[capa.id].visible);
      estado.capas[capa.id].cargada = true;
      vista.ponerEstadoCapa(
        capa.id,
        errores.length > 0 ? "error_parcial" : features.length === 0 ? estadoVacio(capa) : "ok",
      );
      vista.ponerRecuentoCapa?.(capa.id, features.length);
    }
    mostrarErroresGlobales();
    actualizarAtribuciones();
  }

  // --- capas por zona (historia #407) ------------------------------------------------------
  const municipiosCargados = (capa) =>
    estado.municipios.filter((m) => estado.zonaCargada.has(claveZona(ficheroDe(capa), m.ine)));

  // Estado de la capa en el panel, a partir de lo cargado, lo que carga y lo que falla.
  function actualizarVistaZona(capa) {
    if (capa.id === CAPA_INDICIOS_RUTA) refrescarCuida(); // #1127
    const total = estado.datos[capa.id]?.features.length ?? 0;
    // Una capa derivada (#825) carga y falla con su fuente.
    const delElegido = claveZona(ficheroDe(capa), estado.actual);
    const fallos = [...estado.zonaFallida.keys()].some((k) => k.startsWith(`${ficheroDe(capa)}|`));
    let valor;
    if (estado.zonaEnCurso.has(delElegido)) valor = "cargando";
    else if (fallos) valor = total > 0 ? "error_parcial" : "error";
    else if (total === 0) valor = estadoVacio(capa);
    else valor = "ok";
    // #878: una capa apagada y sin pedir no está «vacía»: simplemente no se ha descargado.
    if (!estado.zonaCargada.has(delElegido) && !fallos && !quiereCapaZona(capa)) valor = "ok";
    // #878: aviso neutro junto a la capa cuando el zoom deja fuera a los vecinos en pantalla.
    if (
      valor !== "cargando" && valor !== "error" && estado.zonaLejos && estado.capas[capa.id].visible &&
      config.textos.zonaLejos?.[capa.id] !== undefined
    ) valor = "lejos";
    vista.ponerEstadoCapa(capa.id, valor);
  }

  // Historia #478: un rasgo de una capa por zona se atenúa si su municipio de origen no es el
  // elegido. Lee `estado.actual` en cada llamada, así que sirve tal cual tras cambiar de municipio.
  const atenuadoZona = (capaId) => (feature) => {
    const origen = estado.origen[capaId]?.get(String(feature?.id));
    // #865: en Ruta con una vía, se atenúan los indicios de otras vías (de cualquier municipio).
    if (capaId === CAPA_INDICIOS_RUTA && rutaConVia()) return origen !== undefined && !estado.rutaIds.has(String(feature?.id));
    return origen !== undefined && origen.ine !== estado.actual;
  };

  // Recuento del panel: solo los rasgos del municipio elegido (los vecinos son contexto).
  function actualizarRecuentoZona(capa) {
    const delElegido = featuresDeZona(capa, estado.actual);
    vista.ponerRecuentoCapa?.(capa.id, delElegido ? delElegido.length : null);
  }

  // Al elegir otro municipio se intercambia el estilo de lo ya cargado, sin pedir ni redibujar nada.
  function reestilarZona() {
    for (const capa of capasZona) {
      mapa.reestilar?.(capa.id, atenuadoZona(capa.id));
      actualizarRecuentoZona(capa);
    }
  }

  function quitarCapaZona(capa) {
    mapa.quitarCapa(capa.id);
    estado.capas[capa.id].cargada = false;
    delete estado.datos[capa.id];
    delete estado.origen[capa.id];
    vista.ponerRecuentoCapa?.(capa.id, null);
  }

  // Una sola colección por capa con todo lo cargado, en el orden del índice: el trazo es continuo
  // en las lindes y se conservan el orden de dibujo y la selección por id. Los ids llevan el
  // prefijo `<ine>:` (se repiten entre municipios); los ficheros no cambian.
  function dibujarZona(capa) {
    const municipios = municipiosCargados(capa);
    if (municipios.length === 0) {
      quitarCapaZona(capa);
      if (estado.seleccion?.capaId === capa.id) cerrarFicha();
      actualizarVistaZona(capa);
      actualizarAtribuciones();
      return;
    }
    const origen = new Map();
    const features = [];
    for (const m of municipios) {
      for (const f of featuresDeZona(capa, m.ine)) {
        if (f?.id === undefined || f?.id === null) {
          features.push(f);
          continue;
        }
        const idMapa = `${m.ine}:${f.id}`;
        origen.set(idMapa, { ine: m.ine, id: String(f.id) });
        features.push({ ...f, id: idMapa });
      }
    }
    if (capa.datosDe !== undefined && features.length === 0) {
      // Historia #825: una capa derivada sin tramos no se dibuja; su recuento es 0, no «sin cargar».
      quitarCapaZona(capa);
      if (estado.seleccion?.capaId === capa.id) cerrarFicha();
      actualizarRecuentoZona(capa);
      actualizarVistaZona(capa);
      actualizarAtribuciones();
      return;
    }
    const geojson = { type: "FeatureCollection", features };
    estado.origen[capa.id] = origen;
    estado.datos[capa.id] = geojson;
    mapa.anadirCapa(capa.id, geojson, {
      ...opcionesDeEstilo(capa, config),
      orden: capa.orden,
      alPulsar: (propiedades, id) => abrirFicha(capa, propiedades, id),
      atenuar: atenuadoZona(capa.id),
    });
    mapa.mostrarCapa(capa.id, estado.capas[capa.id].visible);
    estado.capas[capa.id].cargada = true;
    if (estado.seleccion?.capaId === capa.id) {
      // La ficha abierta sigue marcada al redibujar; si su rasgo ya no está, se cierra.
      if (origen.has(String(estado.seleccion.id))) mapa.seleccionar(capa.id, estado.seleccion.id);
      else cerrarFicha();
    }
    actualizarRecuentoZona(capa);
    actualizarVistaZona(capa);
    actualizarAtribuciones();
    if (capa.id === CAPA_INDICIOS_RUTA) {
      refrescarRuta();
      refrescarHistoria(); // #864: llega la tabla de vuelos del municipio
    }
  }

  async function cargarClaveZona(capa, municipio) {
    const clave = claveZona(capa.id, municipio.ine);
    const ficha = {};
    estado.zonaEnCurso.set(clave, ficha);
    estado.zonaFallida.delete(clave);
    let features = null;
    let propiedades = null;
    let fallo = false;
    try {
      const { json } = await cargarCapa(capa, municipio.capas[capa.id]);
      features = json.features;
      propiedades = json.properties ?? null;
    } catch {
      fallo = true;
    }
    if (estado.zonaEnCurso.get(clave) !== ficha) return; // anulada: se limpió la zona
    estado.zonaEnCurso.delete(clave);
    if (!estado.zonaConservar.has(municipio.ine)) {
      // Ya no interesa (otro municipio elegido o salió de pantalla): no se guarda ni se avisa.
      for (const c of [capa, ...derivadasDe(capa)]) actualizarVistaZona(c);
      return;
    }
    if (fallo) estado.zonaFallida.set(clave, mensajeErrorCapa(capa, municipio));
    else {
      estado.zonaCargada.set(clave, features);
      if (propiedades !== null) estado.zonaPropiedades.set(clave, propiedades);
    }
    for (const c of [capa, ...derivadasDe(capa)]) dibujarZona(c);
    refrescarMensajes();
  }

  // Libera lo cargado (y lo fallido) de los municipios que ya no se conservan.
  function soltarZona() {
    const afectadas = new Set();
    for (const claves of [estado.zonaCargada, estado.zonaFallida]) {
      for (const clave of [...claves.keys()]) {
        const [capaId, ine] = clave.split("|");
        if (estado.zonaConservar.has(ine)) continue;
        claves.delete(clave);
        estado.zonaPropiedades.delete(clave);
        afectadas.add(capaId);
      }
    }
    for (const capaId of afectadas) {
      const capa = capaPorId(capaId);
      for (const c of [capa, ...derivadasDe(capa)]) dibujarZona(c);
    }
    if (afectadas.size > 0) refrescarMensajes();
  }

  // Carga lo que falta de las capas por zona: el municipio elegido y los municipios cuyo `bbox`
  // corta el encuadre ampliado (`bbox`, EPSG:4326). Lo ya cargado o en curso no se vuelve a pedir;
  // lo que falló solo se reintenta si el municipio vuelve a entrar. Sin municipio elegido, nada.
  async function cargarZona(bbox) {
    const elegido = estado.municipios.find((m) => m.ine === estado.actual);
    if (!elegido) return;
    const enZona = municipiosEnZona(estado.municipios, bbox, margenZona);
    const vecinos = municipiosEnZona(estado.municipios, elegido.bbox, margenZona).map((m) => m.ine);
    // Historia #878: bajo el zoom mínimo solo se pide el elegido (lo ya cargado se conserva);
    // por encima, como mucho `maxMunicipios`: el elegido y los más cercanos al centro del encuadre.
    const zoom = mapa.zoomActual?.();
    const lejos = zoomMinimoZona !== null && typeof zoom === "number" && zoom < zoomMinimoZona;
    const centro = [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2];
    const distancia = (m) =>
      Math.hypot((m.bbox[0] + m.bbox[2]) / 2 - centro[0], (m.bbox[1] + m.bbox[3]) / 2 - centro[1]);
    const candidatos = enZona
      .filter((m) => m.ine !== elegido.ine)
      .sort((a, b) => distancia(a) - distancia(b))
      .map((m) => m.ine);
    // #865: los municipios de la vía elegida en Ruta (como mucho 2) van justo tras el elegido.
    const deVia = municipiosDeVia().filter((ine) => ine !== elegido.ine);
    const sinVia = candidatos.filter((ine) => !deVia.includes(ine));
    const quiere = lejos
      ? [elegido.ine, ...deVia].slice(0, Math.max(1, maxMunicipiosZona))
      : [elegido.ine, ...deVia, ...sinVia].slice(0, Math.max(1, maxMunicipiosZona));
    estado.zonaOmitidos = new Set(sinVia.filter((ine) => !quiere.includes(ine)));
    estado.zonaLejos = lejos && estado.zonaOmitidos.size > 0;
    estado.zonaConservar = new Set([...quiere, ...vecinos, ...(lejos ? estado.zonaConservar : [])]);
    const previos = estado.zonaVista;
    estado.zonaVista = new Set(quiere); // lo omitido cuenta como fuera de pantalla (reintento al volver)
    soltarZona();

    const cargas = [];
    for (const ine of quiere) {
      const municipio = estado.municipios.find((m) => m.ine === ine);
      for (const capa of capasZona) {
        // Una capa derivada (#825) no se pide: llega con el fichero de su fuente.
        if (capa.datosDe !== undefined || !(capa.id in municipio.capas)) continue;
        // #878: apagada, no se descarga. #1129: salvo los indicios del elegido, para su recuento.
        if (!quiereCapaZona(capa) && !(capa.id === CAPA_INDICIOS_RUTA && ine === elegido.ine && enResumen())) continue;
        const clave = claveZona(capa.id, ine);
        if (estado.zonaCargada.has(clave) || estado.zonaEnCurso.has(clave)) continue;
        if (estado.zonaFallida.has(clave) && previos.has(ine)) continue; // sigue en pantalla
        cargas.push(cargarClaveZona(capa, municipio));
      }
    }
    for (const capa of capasZona) actualizarVistaZona(capa);
    await Promise.all(cargas);
  }

  // Vacía la zona: se vuelve a la vista de España.
  function limpiarZona() {
    estado.zonaCargada.clear();
    estado.zonaPropiedades.clear();
    estado.zonaEnCurso.clear();
    estado.zonaFallida.clear();
    estado.zonaConservar = new Set();
    estado.zonaVista = new Set();
    estado.zonaOmitidos = new Set();
    estado.zonaLejos = false;
    for (const capa of capasZona) quitarCapaZona(capa);
  }

  // Fin de un movimiento del mapa: con un municipio elegido, carga lo que entra en pantalla
  // pasado un pequeño retardo (varios movimientos seguidos dan una sola carga).
  function alTerminarMovimiento() {
    if (estado.temporizador !== null) reloj.quitar(estado.temporizador);
    refrescarHistoria(); // #864: la cortina depende del zoom (y no espera al retardo de la zona)
    estado.temporizador = reloj.poner(() => {
      estado.temporizador = null;
      if (estado.actual === null) return;
      const encuadre = mapa.encuadreActual?.();
      if (encuadre) cargarZona(encuadre);
    }, retardoZona);
  }

  function verEspana() {
    ++estado.peticion; // anula cargas en curso
    soltarVia(); // #865: la vía elegida en Ruta necesita sus municipios
    refrescarRuta();
    cerrarComparacion({ avisar: false }); // #1126
    if (estado.seleccion !== null) {
      avisos.alCambiarFicha?.();
      estado.seleccion = null;
      vista.cerrarFicha();
    }
    estado.actual = null;
    estado.erroresMunicipio = [];
    limpiarZona();
    vista.limpiarMensaje();
    hayErroresZonaMostrados = false;
    mostrarErroresGlobales();
    quitarCapasDelMunicipio();
    for (const capa of [...capasZona, ...capasPorMunicipio]) vista.ponerEstadoCapa(capa.id, "sin_municipio");
    vista.seleccionarMunicipio(null);
    mostrarKit();
    mostrarInventario(null);
    mapa.resaltarMunicipio?.(null);
    if (!estado.fondoElegido) ponerFondo(fondoAutomatico(false));
    actualizarAtribuciones();
    mapa.encuadrar(config.espana);
    refrescarHistoria(); // #864: sin municipio no hay cortina
    avisarEnlace();
    refrescarCuida(); // #1127: sin municipio, sin cifras
  }

  // Encuadra los municipios cubiertos sin abrir ninguno (etiqueta del primer hito).
  function verHito() {
    if (estado.municipios.length === 0) return;
    const cajas = estado.municipios.map((m) => m.bbox);
    mapa.encuadrar([
      Math.min(...cajas.map((b) => b[0])),
      Math.min(...cajas.map((b) => b[1])),
      Math.max(...cajas.map((b) => b[2])),
      Math.max(...cajas.map((b) => b[3])),
    ]);
  }

  // `tramo`: id de un indicio o tramo a verificar que abrir al terminar de cargar (enlace).
  // `comparar` (#1126): con el tramo abierto, su comparación de vuelos (en `vuelo`, si se pide).
  async function elegirMunicipio(ine, { tramo = null, historia = false, comparar = false, vuelo = null } = {}) {
    const municipio = estado.municipios.find((m) => m.ine === ine);
    if (!municipio) return;
    if (estado.actual === municipio.ine && tramo === null) {
      cerrarFicha();
      return;
    }
    const peticion = ++estado.peticion;
    cerrarComparacion({ avisar: false }); // #1126: otro municipio, otra tabla
    if (estado.seleccion !== null) {
      avisos.alCambiarFicha?.();
      estado.seleccion = null;
      vista.cerrarFicha();
    }
    estado.actual = municipio.ine;
    estado.erroresMunicipio = [];
    estado.fallidasMunicipio.clear();
    estado.capasMunicipioListas = null;
    // Elegir un municipio vuelve a pedir lo que falló: es una petición explícita de la persona.
    estado.zonaFallida.clear();
    estado.zonaVista = new Set();
    vista.limpiarMensaje();
    hayErroresZonaMostrados = false;
    mostrarErroresGlobales();
    vista.seleccionarMunicipio(municipio.ine, municipio.nombre);
    mostrarKit();
    refrescarCuida(); // #1127: «Cargando…» desde el primer momento
    // Sin bloquear la elección: la guarda de `mostrarInventario` descarta respuestas tardías (#238).
    mostrarInventario(municipio.ine).catch((error) => {
      console.warn("Inventario de caminos no disponible:", error?.message ?? error);
    });
    mapa.resaltarMunicipio?.(municipio.ine);
    reestilarZona();
    quitarCapasDelMunicipio();
    if (!estado.fondoElegido) ponerFondo(fondoAutomatico(true));
    actualizarAtribuciones();
    mapa.encuadrar(municipio.bbox);
    refrescarHistoria(); // #864: otro municipio, otra tabla de vuelos (y otro rectángulo)
    avisarEnlace();

    const pendientes = capasPorMunicipio.filter((capa) => capa.id in municipio.capas);
    for (const capa of capasPorMunicipio) {
      // Una capa que el índice no lista no se publicó: #84 no publica capas vacías.
      vista.ponerEstadoCapa(capa.id, capa.id in municipio.capas ? "cargando" : estadoVacio(capa));
    }
    // Capas por zona (#407): el elegido y los vecinos que entran en el encuadre de destino.
    estado.tramoPendiente = tramo !== null;
    const zona = cargarZona(municipio.bbox);
    const resultados = await Promise.allSettled(
      pendientes.map((capa) => cargarCapa(capa, municipio.capas[capa.id])),
    );
    await zona;
    if (peticion !== estado.peticion) return; // otra elección más reciente manda
    estado.tramoPendiente = false;

    const errores = [];
    resultados.forEach((resultado, i) => {
      const capa = pendientes[i];
      if (resultado.status === "rejected") {
        estado.fallidasMunicipio.add(capa.id);
        vista.ponerEstadoCapa(capa.id, "error");
        errores.push(mensajeErrorCapa(capa, municipio));
        return;
      }
      const { json: geojson, resumen } = resultado.value;
      // Cero tramos: el mismo estado vacío y sin resumen (CA6 de #171); nada que dibujar.
      if (esCandidato(capa) && geojson.features.length === 0) {
        vista.ponerEstadoCapa(capa.id, estadoVacio(capa));
        return;
      }
      estado.datos[capa.id] = geojson;
      mapa.anadirCapa(capa.id, geojson, {
        ...opcionesDeEstilo(capa, config),
        orden: capa.orden,
        alPulsar: (propiedades, id) => abrirFicha(capa, propiedades, id),
      });
      mapa.mostrarCapa(capa.id, estado.capas[capa.id].visible);
      estado.capas[capa.id].cargada = true;
      vista.ponerEstadoCapa(capa.id, geojson.features.length === 0 ? estadoVacio(capa) : "ok");
      vista.ponerRecuentoCapa?.(capa.id, geojson.features.length);
      if (resumen) vista.ponerResumenCapa(capa.id, resumen);
    });
    estado.erroresMunicipio = errores;
    if (errores.length > 0 || estado.zonaFallida.size > 0) {
      vista.limpiarMensaje();
      hayErroresZonaMostrados = estado.zonaFallida.size > 0;
      mostrarErroresGlobales(errores);
    }
    actualizarAtribuciones();
    estado.capasMunicipioListas = municipio.ine;
    refrescarCuida();
    refrescarHistoria(); // #864: la tabla de los tramos a verificar, si la de indicios aún no está
    if (tramo !== null) {
      // Un enlace a un trozo de vía abre su ficha de vía: espera a `vias.json` (#405, CA6).
      await viasPendiente;
      if (peticion !== estado.peticion) return;
      // #862: con `historia=1`, el reproductor; sin recorrido válido, la ficha de siempre y el
      // enlace ya se reescribió sin `historia` (lo hace abrirFicha). #1126: antes, la comparación.
      if (abrirTramo(tramo) === true) {
        if (comparar === true) {
          estado.vuelo = vuelo;
          if (!abrirComparacion()) estado.vuelo = null;
        }
        if (historia === true) abrirRecorrido({ desdeEnlace: true });
      }
    }
  }

  // Abre por id un indicio o tramo del municipio actual; enciende su capa si estaba apagada.
  function abrirTramo(id) {
    for (const capa of config.capas.filter(admiteEnlace)) {
      const json = estado.datos[capa.id];
      // En las capas globales y por zona el id del mapa lleva el municipio elegido (el enlace solo señala uno).
      const idMapa = esZona(capa) || esGlobal(capa) ? `${estado.actual}:${id}` : String(id);
      const feature = json?.features.find((f) => String(f.id) === idMapa);
      if (!feature) continue;
      if (!estado.capas[capa.id].visible) {
        cambiarCapa(capa.id, true);
        vista.marcarCapa?.(capa.id, true);
      }
      mapa.seleccionar(capa.id, idMapa);
      // Primero la ficha: así el encuadre ya cuenta con el panel o la hoja que ocupa.
      abrirFicha(capa, feature.properties ?? {}, idMapa);
      mapa.encuadrarRasgo?.(capa.id, idMapa);
      return true;
    }
    // Historia #459: un id antiguo de indicio abre el primer tramo (orden del fichero, el de menor
    // km) que lo lleva en `ids_anteriores`; la ficha reescribe el enlace con el id nuevo.
    // Historia #825: se busca en el fichero entero del municipio, así que también encuentra los
    // tramos de la capa informativa, que se alimenta del mismo fichero.
    const heredera = estado.zonaCargada.get(claveZona("discrepancias", estado.actual))?.find((f) => {
      const anteriores = f?.properties?.ids_anteriores;
      return (
        f?.id !== undefined &&
        f?.id !== null &&
        Array.isArray(anteriores) &&
        anteriores.every((a) => typeof a === "string") &&
        anteriores.includes(id)
      );
    });
    if (heredera) return abrirTramo(String(heredera.id));
    vista.mostrarMensaje(config.textos.tramoNoPublicado);
    avisarEnlace();
    return false;
  }

  // Historia #460: elegir otro tramo del mismo indicio desde la lista o los botones. Reutiliza
  // `abrirTramo`: selecciona, abre la ficha, se acerca y reescribe el enlace; sin recargar.
  function elegirTramo(id) {
    if (typeof id !== "string" || id === "") return false;
    return abrirTramo(id);
  }

  // La feature seleccionada, solo si sigue publicada en el municipio abierto.
  function featureSeleccionada() {
    const s = estado.seleccion;
    if (s === null) return null;
    const capa = capaPorId(s.capaId);
    const json = estado.datos[s.capaId];
    const feature = json?.features.find((f) => String(f.id) === String(s.id));
    return capa && feature ? { capa, feature } : null;
  }

  // Historia #410: ¿hay un tramo publicado y avisable elegido? Sin efectos (no muestra mensajes).
  function puedeAvisar() {
    const elegida = featureSeleccionada();
    return elegida !== null && esAvisable(elegida.capa, estado.seleccion.id);
  }

  // Historia #369: datos del tramo sobre el que se abre el formulario de aviso, o null (y el
  // mensaje «ya no está publicado») si ya no está publicado o no es avisable (CA1).
  function abrirAviso() {
    const elegida = featureSeleccionada();
    if (elegida === null || !esAvisable(elegida.capa, estado.seleccion.id)) {
      vista.mostrarMensaje(config.textos.tramoNoPublicado);
      return null;
    }
    const origen = origenDe(elegida.capa.id, estado.seleccion.id);
    return {
      municipio: origen.ine,
      capa: elegida.capa.id,
      trailId: origen.id,
      geometria: elegida.feature.geometry ?? null,
    };
  }

  // Vuelve del formulario a la ficha del mismo tramo (o la cierra si ya no está publicado).
  function cerrarAviso() {
    const elegida = featureSeleccionada();
    if (elegida === null) {
      cerrarFicha();
      return;
    }
    const { capa, feature } = elegida;
    pintarFicha(modeloFicha(capa, estado.datos[capa.id], feature.properties ?? {}, estado.seleccion.id));
    prepararGpx(capa, estado.seleccion.id);
  }

  function acercarSeleccion() {
    if (estado.seleccion) mapa.encuadrarRasgo?.(estado.seleccion.capaId, estado.seleccion.id);
  }

  // `modo` (#856): id leído del enlace; uno desconocido o `null` abre el de por defecto. Se aplica
  // antes de abrir el municipio: así un tramo enlazado de una capa que el modo no enciende la
  // enciende encima, como un cambio de la persona (ADR 0051 §8).
  // `via` (#865): id de una vía pecuaria del enlace; solo se usa en un modo con cinta (Ruta). Una
  // desconocida o sin municipios con datos se ignora. Con municipio y tramo, la ficha del tramo
  // se abre como siempre y la vía se resalta sin volver a encuadrar.
  // `vuelo` (#864): periodo del vuelo de la izquierda del enlace; desde #1126 solo con `comparar`
  // (comparación del tramo abierta). Si no está en la tabla del municipio, se ignora al cargarla y el
  // enlace se reescribe sin él.
  async function iniciar(enlace = {}) {
    await iniciarVisor(enlace);
    if (enlace.relato === "red") await abrirRelatoRed();
    ofrecerRelatoRed();
  }

  async function iniciarVisor({ municipio = null, tramo = null, modo = null, historia = false, via = null, vuelo = null, comparar = false } = {}) {
    if (modos !== null) elegirModo(modo ?? modos.porDefecto, { forzar: true });
    const opciones = { tramo, ...(historia === true ? { historia } : {}), ...(comparar === true && tramo !== null ? { comparar, vuelo } : {}) };
    actualizarAtribuciones();
    const kitCargado = cargarKit(); // en paralelo al índice; nunca rechaza
    let municipios;
    try {
      municipios = validarIndice(await cargarJson(config.indice));
    } catch {
      vista.mostrarMensaje(config.textos.errorIndice);
      return;
    }
    estado.municipios = municipios;
    for (const capa of config.capas.filter((c) => c.ocultarSiAusente)) {
      ponerCapaDisponible(capa.id, municipios.some((m) => ficheroDe(capa) in m.capas));
    }
    ponerMas();
    vista.ponerMunicipios(municipios.map((m) => ({ ine: m.ine, nombre: m.nombre })));
    vista.ponerResumenCobertura?.(conNumero(config.textos.resumenCobertura, municipios.length));
    const globalesCargadas = cargarCapasGlobales(); // en paralelo a la cobertura (#406)
    viasPendiente = cargarVias(); // #405; nunca rechaza, y nada de lo demás la espera
    await cargarCobertura();
    await kitCargado;
    await globalesCargadas;
    const conMunicipio = municipio !== null && municipios.some((m) => m.ine === municipio);
    if (via !== null && enRuta()) {
      await viasPendiente;
      const conocida = estado.vias ? estado.vias.porId.get(via) : undefined;
      if (conocida && conMunicipio && (conocida.municipios ?? []).includes(municipio)) {
        estado.via = conocida.id; // así la zona del municipio ya pide los de la vía
        cargarEjes(); // #1150: esta rama no pasa por `elegirVia`
        await elegirMunicipio(municipio, opciones);
        if (estado.via === conocida.id) {
          refrescarRuta();
          pintarViaDeRuta({ encuadrar: tramo === null });
          alCambiarViaElegida?.();
          avisarEnlace();
        }
        return;
      }
      if (conocida && (await elegirVia(conocida.id, { anunciar: false }))) return;
    }
    if (conMunicipio) {
      await elegirMunicipio(municipio, opciones);
    } else {
      verEspana();
      if (modoActual()?.cinta === true) verHito(); // #1129: enlace a Recorre sin municipio
    }
    refrescarRuta();
  }

  async function cargarCobertura() {
    let json;
    try {
      json = await cargarJson(config.cobertura.ruta);
      if (!esFeatureCollection(json)) throw new Error("no es un FeatureCollection");
    } catch {
      vista.mostrarAvisoBase(config.textos.errorCobertura);
      return;
    }
    mapa.ponerCobertura?.(json, {
      etiqueta: vista.nodoEtiquetaHito?.(
        conNumero(config.textos.etiquetaHito, estado.municipios.length),
      ),
      zoomEtiqueta: config.cobertura.zoomEtiqueta,
      alPulsarMunicipio: (ine) => elegirMunicipio(ine),
      alPulsarEtiqueta: verHito,
    });
    estado.cobertura = true;
    actualizarAtribuciones();
  }

  function cambiarCapa(id, visible) {
    const e = estado.capas[id];
    if (!e) return;
    e.visible = Boolean(visible);
    if (e.cargada) mapa.mostrarCapa(id, e.visible);
    if (!e.visible && estado.seleccion?.capaId === id) cerrarFicha();
    actualizarAtribuciones();
    // Historia #878: al encender una capa por zona se carga lo que toque al encuadre actual.
    const capa = capaPorId(id);
    if (e.visible && capa && esZona(capa) && estado.actual !== null) {
      const municipio = estado.municipios.find((m) => m.ine === estado.actual);
      const encuadre = mapa.encuadreActual?.() ?? municipio?.bbox;
      if (encuadre) cargarZona(encuadre);
    }
    if (capa && esZona(capa)) for (const c of capasZona) actualizarVistaZona(c);
    if (id === CAPA_INDICIOS_RUTA || id === "candidatos") refrescarRuta(); // #1108: la cinta sigue al control
  }

  function buscar(texto) {
    return filtrarMunicipios(estado.municipios, texto).map((m) => ({ ine: m.ine, nombre: m.nombre }));
  }

  function falloTesela() {
    if (estado.avisoBase) return;
    estado.avisoBase = true;
    vista.mostrarAvisoBase(config.textos.mapaBaseNoDisponible);
  }

  return {
    verRelatoRed,
    iniciar,
    elegirMunicipio,
    verEspana,
    verHito,
    cambiarCapa,
    cambiarFondo: (id) => ponerFondo(id, true),
    elegirModo: (id) => elegirModo(id),
    cambiarAjuste,
    cerrarFicha,
    abrirRecorrido: () => abrirRecorrido(),
    cerrarRecorrido,
    abrirComparacion, // #1126
    cerrarComparacion: () => cerrarComparacion(), // #1126
    abrirAviso,
    puedeAvisar,
    cerrarAviso,
    descargarGpx,
    descargarGpxVia,
    verViaEntera,
    elegirVia: (id) => elegirVia(id), // #865
    elegirViaCercana, // #1147
    irAExtremo, // #1150
    irAContacto, // #1151
    elegirContacto,
    viaParaSeguir,
    ponerSeguimiento,
    verFichaVia,
    elegirVuelo, // #864
    abrirIndicioDeRuta, // #865
    abrirTramoDeCapa, // #1127
    invertirOrdenCuida,
    verCuida,
    abrirTramoDeVia,
    elegirTramo,
    acercarSeleccion,
    buscar,
    falloTesela,
    cargarZona,
    alTerminarMovimiento,
    estado,
  };
}
