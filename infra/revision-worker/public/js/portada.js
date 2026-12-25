// Portada del backoffice (historia #760, ADR 0134 §1): buscador de municipios sobre la tabla
// de `/ambito.json` (`municipiosDe`). Puro: sin DOM, sin red.

// Sin marcas diacríticas y en minúsculas: «Chinchón» y «CHINCHON» casan con «chinchon».
export function normalizar(texto) {
  return String(texto ?? "")
    .normalize("NFD")
    .replace(/\p{Mn}/gu, "")
    .toLowerCase()
    .trim();
}

// Municipios cuyo nombre, provincia, comunidad o código INE contienen la consulta (subcadena,
// sin tildes ni mayúsculas), en el orden de la tabla. Consulta vacía: todos.
export function buscarMunicipios(municipios, consulta) {
  const q = normalizar(consulta);
  if (q === "") return [...municipios];
  return municipios.filter((m) =>
    [m.nombre, m.provincia, m.comunidad, m.ine].some((campo) => normalizar(campo).includes(q)),
  );
}

export const enlaceMunicipio = (ine) => `/municipio?${new URLSearchParams({ ine }).toString()}`;
