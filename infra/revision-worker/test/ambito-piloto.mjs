// El `ambito.json` del piloto que leen los tests (historia #987, ADR 0168): la fixture que escribe
// Python con `backoffice_scope_document` (un test de Python la compara byte a byte con la salida
// del armado). Las listas derivadas son las que antes eran constantes de `config.js`.

import { readFileSync } from "node:fs";

import { municipiosCon, municipiosDe, tandasDe } from "../public/js/ambito.js";

export const RUTA_AMBITO_PILOTO = new URL("../../../tests/fixtures/backoffice_ambito/ambito_piloto.json", import.meta.url);
export const RUTA_FORMAS_ROTAS = new URL("../../../tests/fixtures/backoffice_ambito/formas_rotas.json", import.meta.url);
export const AMBITO_PILOTO_TEXTO = readFileSync(RUTA_AMBITO_PILOTO, "utf-8");
export const AMBITO_PILOTO = JSON.parse(AMBITO_PILOTO_TEXTO);

export const MUNICIPIOS = municipiosCon(AMBITO_PILOTO, "candidatos");
export const AMBITO_TANDAS = tandasDe(AMBITO_PILOTO);
export const MUNICIPIOS_AMBITO = municipiosDe(AMBITO_PILOTO);
export const MUNICIPIOS_INDICIOS = MUNICIPIOS_AMBITO.map((m) => m.ine);
