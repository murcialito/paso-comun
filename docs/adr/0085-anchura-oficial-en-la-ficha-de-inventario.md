# ADR 0085 — Anchura oficial en la ficha de inventario: vías coincidentes de #292, asociación por `CD_VP` publicado, una fuente por vía y cita literal del art. 4

Estado: propuesto
Fecha: 2026-11-29
Historias: #290 (feature #277; ficha de ADR 0070, anchura curada de ADR 0073, conexiones de ADR 0076, catálogo de ADR 0060). La conecta al comando `dossier` #381.

Numeración: se abrió como 0077, el siguiente libre al abrir la PR. #375 se fusionó antes con su propio 0077 (receptor de avisos), así que al poner la rama al día pasó al 0085, el siguiente al mayor de `main` (0084) y de las PR abiertas (0082) (lección de #354).

## Contexto

La ficha de inventario (ADR 0070) tiene el campo «Anchura oficial», que hasta ahora siempre decía «sin dato en
las fuentes consultadas». El fundador decidió (#277, 2026-11-27) que, para las vías pecuarias con las que
coincide el tramo, se cite la anchura de la orden de clasificación si #283 la trae y, si no, el tope por tipo
de la Ley 3/1995, art. 4, sin interpretarla. #292 sabe con qué vías coincide un tramo, pero solo devolvía
texto. La capa publicada no trae `CD_MUNI`, y el catálogo normativo no tenía el art. 4.

## Decisión

1. **Vías coincidentes**: `ConnectionsResult.livestock_matches` (#292) da, en el orden de las líneas de
   coincidencia mostradas, cada vía con los elementos que participan en la coincidencia (`id`, `nombre`,
   `tipo` de la capa publicada). `connections` no cambia. Los enlaces en un extremo no dan anchura, y las vías
   que el tope resume en «Y n coincidencias o conexiones más» tampoco.
2. **Identidad IDEM**: el `id` publicado es el `CD_VP` y `nombre` lleva el sufijo de tramo. La pertenencia al
   municipio se decide por `CD_VP[:5] == INE`. Es un patrón que cumplen las 170 features de las fixtures de la
   IDEM (test de CA15). Un elemento ajeno, sin `CD_VP` válido (`^[0-9]{5}[0-9A-Z]{2}(,[0-9]+)?$`), sin nombre o
   sin tipo no se asocia con ninguna orden.
3. **Asociación exacta de un tramo**: `match_idem_section` (las reglas 2–6 de `associate_legal_widths`,
   extraídas sin cambio de comportamiento; los tests de #283 pasan sin tocarlos) y `unit_legal_width` para las
   candidatas de un `ambigua`.
4. **Una fuente por vía**: orden > ley > sin dato. Si la vía tiene alguna anchura de orden, salen solo esas, sin
   repetir (misma orden, tramo, estado y cifras) y ordenadas por (orden, tramo). Un `ambigua` da todas las
   candidatas con cifra, precedidas de un texto que dice que no se elige ninguna. Si no hay anchura de orden, sale
   el art. 4 para cada tipo `Cañada`, `Cordel` o `Vereda` del grupo (en ese orden). Si no, «sin dato». Si ninguna
   vía tiene anchura, el campo es `None`. Fallan, en vez de recortar: más de 6 anchuras en una vía
   (`MAX_INVENTORY_WIDTH_VALUES`), un curado no válido, una cita ausente o sin la línea del tipo, y un `DS_TIPO`
   desconocido en un elemento propio de un municipio con orden (`OfficialWidthError`, sin el valor).
5. **Redacción**: la cifra de una orden solo la redacta `describe_legal_width`. Si la orden da anchuras por
   tramo, lleva delante el prefijo fijo «Tramo n de la orden». La cifra de la ley solo aparece dentro de la línea
   literal de la cita `ley-3-1995-art-04`. `LAW_PHRASES` dice qué línea buscar, que tiene que estar entera en el
   texto del catálogo, y lo que se muestra es la línea del catálogo. Ninguna constante redacta una cifra de ley.
   La atribución sale literal del dato curado (orden: ficha, PDF, atribución y condiciones del BOE) o de
   `citation_attribution` (ley: norma y artículo con su URL, fechas de consulta y de actualización, y los dos
   avisos del BOE).
6. **Catálogo normativo v3**: una cita nueva con el artículo 4 entero (seis párrafos unidos con `\n`, como las
   demás), fuente `via_pecuaria_oficial`, leída el 2026-11-29 (ver REGISTRY.md). El bloque «Normativa aplicable»
   de #189 la mostrará en los dossiers de vías pecuarias cuando se monte.
7. **Entidades** (sustituyen al contrato orientativo de ADR 0070 §5):
   - `InventoryWidth(entries)`: de 1 a `MAX_INVENTORY_CONNECTIONS` entradas, al menos una con valores.
   - `InventoryWidthEntry(trail_name, trail_type, note, values)`: de 0 a 6 valores, todos de la misma fuente; la
     nota exige valores.
   - `InventoryWidthValue(source ∈ {orden, ley}, text, quote, attribution)`. En la orden, el texto lleva un
     `BOE-A-…` y no hay `quote`; en la ley, `quote` es obligatoria. Las cifras van con coma decimal y como mucho
     dos decimales. No se admite una referencia catastral ni un localizador. La atribución tiene al menos una
     línea. Solo `quote` (el literal) queda sin filtro de palabras vetadas.

   El render usa solo `ul`, `li` y `blockquote`, sin clases nuevas (`atribucion` ya existía) ni enlaces: las URL
   van en texto. Sin anchura, el HTML no cambia (huellas de `main` fijadas en el test de CA12).
8. **Textos fijos** propios (`OFFICIAL_WIDTH_TEXTS`, fuera de `INVENTORY_TEXTS` para no invalidar la huella de
   #289), con huella y visto bueno del fundador (`OFFICIAL_WIDTH_TEXT_VALIDATION`). El caso de uso lanza
   `OfficialWidthError` si falta la marca o su huella no es la de los textos actuales.
9. **Caso de uso** `ComputeInventoryOfficialWidthUseCase(LegalWidthCatalogPort, NormativeCatalogSource)`. No
   añade port, adapter ni fuente. Sin red ni LLM. Si no hay vías coincidentes, no lee nada. Un fichero curado no
   válido es un fallo, no «sin orden».

### Textos de producto (con el visto bueno del fundador)

El fundador dio su visto bueno a los once textos tal cual, sin cambios (incluido `WIDTH_ORDER_SEVERAL`), el
2026-11-30 en https://github.com/murcialito/paso-comun/pull/382#issuecomment-7279646984.
`OFFICIAL_WIDTH_TEXT_VALIDATION` lleva esa fecha, esa URL y la huella de `compute_official_width_text_hash()`:
`549086ab7606f55692148104fa60f86b840fbdb7453f358a2f82e51f69664c47`. Cualquier cambio de un texto cambia la huella y
exige un visto bueno nuevo.

| Constante | Texto |
|---|---|
| `WIDTH_TRAIL` | Vía pecuaria «{nombre}» ({tipo}) |
| `WIDTH_TRAIL_NO_TYPE` | Vía pecuaria «{nombre}» |
| `WIDTH_TRAIL_UNNAMED` | Una vía pecuaria ({tipo}) |
| `WIDTH_TRAIL_UNNAMED_NO_TYPE` | Una vía pecuaria |
| `WIDTH_ORDER_SECTION` | Tramo {n} de la orden: {anchura} |
| `WIDTH_ORDER_SEVERAL` | La orden da más de una anchura que puede corresponder a esta vía; se citan todas, sin elegir ninguna. |
| `WIDTH_LAW` | Máximo que fija la Ley 3/1995, de Vías Pecuarias (art. 4), para este tipo de vía; no es la anchura de este tramo. |
| `WIDTH_ORDER_RECORD` | Orden {identificador}, de {fecha}: {url} |
| `WIDTH_ORDER_PDF` | Texto de la orden (PDF): {url} |
| `WIDTH_LAW_RECORD` | {norma}, {articulo}: {url} |
| `WIDTH_RETRIEVED` | Consultado el {fecha}; última actualización del texto consolidado: {actualizacion} |

## Alternativas descartadas

- **Volver a leer la capa publicada en #290**: repetiría el muestreo de #292 y podría discrepar de él.
- **Leer `data/derived/` o la caché cruda de la IDEM para tener `CD_MUNI`**: el dossier se apoya en lo
  publicado (ADR 0076) y el comando no necesita hoy la caché cruda.
- **Mostrar todas las anchuras de una vía por tramos cuando la IDEM no da número de tramo**: sería una
  asociación nueva por nombre, no la exacta de ADR 0073.
- **Una cita por tipo (tres citas del art. 4)**: rompería la convención del catálogo (artículo entero) y
  el cotejo de integración con el BOE.
- **Redactar «hasta 75 m» desde una constante**: una cifra sin cita literal; la ley ya lo dice.
- **Mezclar orden y ley en una vía**: el fundador pidió una fuente por vía.
- **Recortar las anchuras de más**: ocultaría una cifra sin decirlo.
- **Añadir los textos a `INVENTORY_TEXTS`**: invalidaría la aprobación de #289.

## Consecuencias

- La ficha cita la anchura de la orden en los municipios con orden curada (hoy 28052, 28170, 28180) y el
  tope por tipo en los demás. En Colmenar de Oreja (28043), que por ahora es el único municipio con tramos
  aprobados, solo puede salir el tope de ley o «sin dato».
- Nombres que la orden escribe distinto que la IDEM («Cañada Galiana», «Vereda de Molincaldo») salen por
  la ley aunque la orden tenga cifra; una tabla de equivalencias sería otra decisión. Con la capa real de
  Chinchón, el oráculo de CA19 lo deja fijado.
- El patrón `CD_VP` ↔ `CD_MUNI` es observado, no documentado. Si un día falla, el test lo dirá, y el caso cae a
  la ley, nunca a la orden de otro término.
- El ayudante del cotejo de integración de #188 (`_boe_article`) paraba solo en el siguiente artículo; tras el
  art. 4 vienen «TÍTULO I» y «CAPÍTULO I», así que ahora para en cualquier párrafo que no sea `parrafo*`.
- Los dossiers con anchura cambian de HTML; los que no la tienen, no.
- Hasta que #381 conecte la ficha al comando `dossier`, nada de esto sale en un dossier real.
