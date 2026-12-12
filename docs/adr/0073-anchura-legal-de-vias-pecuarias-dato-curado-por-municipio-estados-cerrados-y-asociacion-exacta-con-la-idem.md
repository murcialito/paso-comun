# ADR 0073 — Anchura legal de vías pecuarias: dato curado por municipio, estados cerrados y asociación exacta con la IDEM

- Estado: aceptado
- Fecha: 2026-11-27 (diseño); 2026-11-29 (implementación)
- Historias: #283 (feature #280)
- Enmendado por: ADR 0139 (clasificación anulada por sentencia, #794)
- Número: el diseño de #283 decía «el siguiente libre». El 0064 lo ocupa la PR abierta de #104, el 0070 la de
  #289 y el 0071 las de #354 y #241; se escribió como 0072. Renumerado a **0073** al fusionar `main` (2026-11-29):
  `main` ya trae el ADR 0072 (zona de servidumbre de los cauces, #251/#354) y la PR abierta #360 ocupa el 0071.

## Contexto

La capa de vías pecuarias de la IDEM (ADR 0014, 0032) no trae anchura legal; `NM_AREA / NM_LONG` es la franja
cartografiada, no la anchura de la orden. La historia #281 leyó en el BOE las órdenes de clasificación de
Chinchón (BOE-A-1974-44784), Villarejo de Salvanés (BOE-A-1969-49149 y BOE-A-1974-44786) y Villaconejos
(BOE-A-1972-46448): 17 vías y 20 anchuras por tramo. Las tres órdenes de clasificación dicen que la anchura
«quedará definitivamente fijada al practicarse el deslinde»; hay anchuras variables con mínimo y tramos sin anchura.
Los nombres de la orden y de la IDEM coinciden casi siempre, pero no siempre, y `CD_VP` es un código de la IDEM,
no de la orden. Los otros cuatro municipios del ámbito no tienen orden localizada (#282).

## Decisión

1. **Dato curado en git, un fichero por municipio**: `curated/vias_pecuarias/<ine>/anchuras.json`, con
   `municipio`, `ordenes` (identificador BOE, tipo, fecha de la orden, URL de ficha y PDF, fecha de descarga,
   licencia y atribución del BOE literales, `frase_deslinde`) y `vias` (nombre como en la imagen de la orden,
   clase, orden, anchuras por tramo y `cd_vp_idem` opcional). Sin campos de texto libre. Un municipio sin fichero
   es «sin orden localizada en las fuentes consultadas»; un fichero inválido es un fallo, nunca «sin orden».
   Al estar bajo `curated/**`, cada cambio necesita la aprobación del fundador (ADR 0024, enmienda; #50).
2. **Lector con stdlib**, formato cerrado, mensajes con campo y posición y sin valores (como ADR 0047). Licencia
   y atribución deben ser iguales a las constantes del dominio (denegar por defecto). El texto entero se rechaza
   si contiene una referencia catastral o un localizador de parcela.
3. **Estados cerrados de la anchura**: `fijada_en_orden`, `pendiente_de_deslinde`, `variable_con_minimo`,
   `sin_anchura_en_orden`. Un valor nuevo detiene la carga. En una orden con la frase de deslinde, toda anchura
   con cifra es `pendiente_de_deslinde`; y a la inversa, `pendiente_de_deslinde` solo vale en una orden con la frase.
   Las cifras llevan dos decimales como mucho (las órdenes dan centímetros). Las anchuras de una vía se conservan
   todas, en orden de tramo. Un único punto de redacción (`describe_legal_width`) acompaña siempre la cifra de su
   estado y su orden; ningún texto de los módulos dice la palabra que convertiría la cifra en definitiva.
4. **Asociación determinista y exacta** con los tramos de la IDEM del mismo `CD_MUNI`: clave = nombre normalizado
   (NFC, sin tildes, sin mayúsculas, espacios colapsados, sin puntuación de borde) y tramo (sufijo «Tramo n» del
   nombre o `,n` de `CD_VP`; si discrepan, `sin_casar`). Una vía con una sola anchura casa sin tramo; con n ≥ 2,
   cada tramo es una unidad. Resultado por tramo: `casada` (una unidad), `ambigua` (varias, sin elegir) o
   `sin_casar` (con motivo: sin orden, anejo, sin coincidencia, tramo contradictorio). Las unidades sin tramo
   asociado son `huerfana`. Nunca similitud aproximada; ningún LLM.
5. **`CD_VP` no decide**: `cd_vp_idem` es un dato curado opcional; si no coincide con el de un tramo casado, se
   anota la discrepancia y el resultado no cambia. Los ficheros reales lo dejan ausente.
6. **Anejos**: un tramo con papel `anejo` no recibe anchura (`sin_casar`, «anejo: la orden da superficie, no
   anchura»). `Abrevadero-Descansadero` entra en `LIVESTOCK_TRAIL_TYPE_ROLE` como `anejo` (mismo elemento que
   `Descansadero-Abrevadero`, ADR 0029). `Colada-Abrevadero` no entró entonces (solo aparece fuera del ámbito); entra como `via` con #477 (enmienda del ADR 0029).
7. **Comando `anchuras-legales`** que valida y asocia por municipio y solo imprime; reutiliza la tubería de capas
   de #36 (`build_municipal_layers`) y la misma caché cruda. No escribe en `site/` ni en `data/derived/`. Un código
   fuera del ámbito se valida en el caso de uso (no en `argparse`) y falla solo ese municipio sin repetir el código.
8. **Uso interno**: la procedencia de cada orden queda `INTERNAL_ONLY`. Publicar la anchura (visor, ficha #290,
   dossier) es otra historia que citará las condiciones de reutilización del BOE.
   *Nota de #290 (ADR 0085)*: la ficha de inventario del dossier (local, entregado tras revisión humana) cita ya la
   anchura de la orden con su ficha, su PDF, la atribución y las condiciones de reutilización del BOE del dato curado;
   el PDF no se copia. `match_idem_section` (las reglas 2–6 para un tramo) y `unit_legal_width` (las candidatas de un
   `ambigua`) se extrajeron de `associate_legal_widths` sin cambiar su resultado. Sigue sin publicarse en el visor ni
   en el kit de campo.

## Desviaciones del diseño de la issue, tomadas al implementar

- `LegalWidthMatch` lleva también la `ClassificationOrder` de la unidad casada (`order`), para que quien lo
  consuma (la CLI, #290) pueda llamar a `describe_legal_width` sin volver a buscarla en el catálogo.
- `MunicipalLegalWidthFailure.municipality_code` es `str | None`: `None` cuando el código pedido no es del ámbito,
  para no repetir el valor rechazado (lección de #168).
- `pendiente_de_deslinde` exige `survey_clause=True` (además de CA13 en el sentido contrario), y las cifras
  rechazan más de dos decimales para que el texto de `describe_legal_width` sea exacto.

## Resultado con los datos reales

Pipeline real sobre las fixtures de la IDEM (2026-11-29), igual al oráculo del diseño: Chinchón 9 casadas,
0 ambiguas, 7 sin casar (4 anejos y 3 sin coincidencia), 3 huérfanas; Villaconejos 2 / 0 / 0 / 0; Villarejo
4 / 0 / 0 / 2. Detalle en `REGISTRY.md`, «Anchura legal curada de las vías pecuarias (historia #283)».

## Consecuencias

- «La orden dice X m» se puede citar con su orden y su estado sin deducirlo de la franja cartografiada.
- La anchura histórica documentada (p. ej. el Avance catastral de 1910 de Villaconejos) **no** entra en este
  fichero ni en estas entidades: si se cura, será otra entidad y otro fichero, nunca una anchura legal.
- Tampoco entra aún la categoría de clasificación por vía o tramo (necesaria, excesiva con su anchura reducida,
  innecesaria o «sobrante»; comentario del fundador en #283 del 2026-11-28, posterior al diseño, sobre el mapa
  provincial del MITECO). En la imagen de las cuatro órdenes leídas, todas sus vías van bajo «Vías pecuarias
  necesarias» y ninguna bajo «excesivas» ni «innecesarias» (otras órdenes de la misma página del BOE sí usan
  «excesivas … que se reduce a»), así que las 20 anchuras curadas ya son la anchura que la orden conserva. Si una
  orden o un proyecto da otra categoría, ampliar el formato con un campo cerrado es una decisión aparte que cambia
  este ADR; hasta entonces el formato cerrado rechaza cualquier clave nueva.
- Con los datos reales, la asociación exacta deja sin casar «Cañada Galiana» (IDEM: «Senda Galiana o Cañada de
  las Merinas») y «Vereda de Molincaldo» (IDEM: «Vereda del Molino Caido»), y deja «Vereda de las Esperillas» (1969)
  huérfana frente a «Vereda de las Asperillas» (1974). Es el resultado esperado de no asociar por parecido; una
  tabla de equivalencias curada con revisión humana sería una decisión aparte.
- #243 (hoy usa `NM_AREA/NM_LONG`) y #290 podrán consumir el dato por `LegalWidthCatalogPort` y
  `associate_legal_widths`; esta decisión no los cambia.
- Añadir una orden (p. ej. tras #284) es añadir o ampliar un fichero curado en una PR que revisa el fundador,
  comprobando las cifras contra la imagen del PDF.
- Riesgo residual: la frase de deslinde se registra por orden según su texto; si una modificación hereda la regla
  de la orden que modifica es una cuestión jurídica no estudiada (la modificación de Villarejo de 1974 no la repite
  y su 33,43 m queda `fijada_en_orden`, «según la orden», nunca como cifra definitiva).
