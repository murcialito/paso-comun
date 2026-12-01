// Lista de revisoras del secreto `REVISORAS` (historia #417, ADR 0078 §3).
//
// Lectura estricta, todo o nada: cualquier desviación (o el secreto ausente) da `null`, y el
// Worker responde 403 a todo el mundo. El correo solo se usa para calcular su huella; a los
// manejadores se pasa la revisora encontrada (alias y roles), nunca el correo.

export const ROLES = Object.freeze(["revisora", "desempate", "exportar"]);
// El mismo patrón que GITHUB_USER_RE de src/parcel_intel/domain/human_review.py.
export const ALIAS_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
const HUELLA_RE = /^[0-9a-f]{64}$/;
const CLAVES = ["alias", "correo_sha256", "roles"];

function entradaValida(entrada) {
  if (entrada === null || typeof entrada !== "object" || Array.isArray(entrada)) return false;
  const claves = Object.keys(entrada).sort();
  if (claves.length !== CLAVES.length || claves.some((c, i) => c !== CLAVES[i])) return false;
  const { correo_sha256: huella, alias, roles } = entrada;
  if (typeof huella !== "string" || !HUELLA_RE.test(huella)) return false;
  if (typeof alias !== "string" || !ALIAS_RE.test(alias)) return false;
  if (!Array.isArray(roles) || roles.length === 0) return false;
  if (!roles.every((r) => typeof r === "string" && ROLES.includes(r))) return false;
  return new Set(roles).size === roles.length;
}

export function leerRevisoras(texto) {
  if (typeof texto !== "string") return null;
  let lista;
  try {
    lista = JSON.parse(texto);
  } catch {
    return null;
  }
  if (!Array.isArray(lista) || lista.length === 0) return null;
  if (!lista.every(entradaValida)) return null;
  const huellas = new Set(lista.map((e) => e.correo_sha256));
  const alias = new Set(lista.map((e) => e.alias.toLowerCase()));
  if (huellas.size !== lista.length || alias.size !== lista.length) return null;
  return Object.freeze(
    lista.map((e) =>
      Object.freeze({
        correo_sha256: e.correo_sha256,
        alias: e.alias,
        roles: Object.freeze([...e.roles]),
      }),
    ),
  );
}

function hex(bytes) {
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
}

// Huella: sha256 de `correo.toLowerCase()` en UTF-8, en hex minúsculas. Solo `toLowerCase()`,
// sin recortar ni otra normalización: el runbook la calcula igual.
export async function huellaCorreo(correo, subtle) {
  return hex(await subtle.digest("SHA-256", new TextEncoder().encode(correo.toLowerCase())));
}

export async function buscarRevisora(revisoras, correo, subtle) {
  if (revisoras === null || typeof correo !== "string") return null;
  const huella = await huellaCorreo(correo, subtle);
  const encontrada = revisoras.find((r) => r.correo_sha256 === huella);
  if (encontrada === undefined) return null;
  return Object.freeze({ alias: encontrada.alias, roles: encontrada.roles });
}

export function tieneRol(revisora, rol) {
  return revisora !== null && revisora !== undefined && revisora.roles.includes(rol);
}
