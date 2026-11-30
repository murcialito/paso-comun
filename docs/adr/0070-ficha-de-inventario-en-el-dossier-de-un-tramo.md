# ADR 0070 — Ficha de inventario en el dossier de un tramo: sección opcional, campos de la guía y huecos para #290 y #292

Estado: aceptado
Fecha: 2026-11-29
Historias: #289 (feature #277; hermanas #288, #290, #292; dossier del ADR 0061)

Numeración: el diseño de #289 proponía «ADR 0062», que ya ocupa #218; el 0064 lo tiene la PR
abierta de #104. Este es el siguiente libre. Cuando #290 o #292 citen «el ADR de la ficha de
inventario» o «ADR 0062» en el sentido del diseño de #289, es este.

## Contexto

El fundador decidió el 2026-11-27 (#277) que el dossier de un tramo a verificar aprobado (ADR 0061)
siga la ficha de inventario de caminos de la guía de Ecologistas en Acción (2016), para que el
ayuntamiento reciba los datos ordenados como los espera. La guía tiene siete bloques: datos básicos,
descripción del recorrido, características técnicas, entorno, elementos funcionales, fotografía aérea
y forma de obtención. El sistema solo sabe una parte: inicio y fin, longitud, documentación de la
ficha, el código de inventario (#288), las conexiones con capas publicadas (#292) y, más adelante, la
anchura oficial citada (#290). Lo demás es observación de campo. «Forma de obtención» es una
calificación jurídica y le toca al ayuntamiento. La definición de «limitaciones de paso» de la guía
afirma una ilegalidad y no se copia.

## Decisión

1. **Sección opcional** `Dossier.inventory: InventorySheet | None = None`, solo con una ficha de tramo
   a verificar (`PublicCandidateCard`); con una ficha de discrepancia, `Dossier` lanza
   `InvalidDossierError("inventario", "solo para la ficha de un tramo a verificar")`. Sin ficha de
   inventario, el HTML es el de ADR 0061 byte a byte. Con ella, la sección `inventario` («Ficha de
   inventario») va entre la ficha de evidencia y la serie de imágenes.
2. **Bloques**: datos básicos; descripción del recorrido; características técnicas; entorno y
   elementos funcionales (juntos); fotografía aérea, que remite con texto a la serie de imágenes sin
   repetirla (o dice que el documento no la incluye). **Forma de obtención no existe**: ni campo, ni
   encabezado, ni texto.
3. **Tres valores para lo que falta**, nunca vacío: «sin dato en las fuentes consultadas» (el
   sistema podría saberlo y sus fuentes no lo dicen: código, parajes, conexiones, anchura oficial),
   «a rellenar tras la visita» (características y entorno) y «a rellenar por quien verifique sobre el
   terreno» (señalización, limitaciones de paso, observaciones). Las dos últimas van en casillas con
   borde (`dd class="casilla"`), para escribir a mano sobre el papel.
4. **El dominio calcula lo geométrico simple** sobre el trazado en EPSG:25830: longitud (suma de
   partes, sin los huecos entre ellas; un decimal, «1.234,5 m»; las décimas son
   `floor(v * 10 + 0.5)` sobre el `float`) e inicio y fin (primer punto de la primera parte, último de
   la última; metros enteros, redondeo de la mitad hacia arriba, sin separador de miles). Una guarda
   de rango (X en −100.000…1.100.000 m, Y en 3.900.000…4.900.000 m, inclusivo) rechaza un trazado en
   otro CRS (p. ej. grados de EPSG:4326). Lo que exige capas (#292) o documentos (#290) entra ya
   redactado.
5. **Contratos**: `InventoryConnection(kind ∈ {via_pecuaria, red_ign}, description)` para #292, como
   mucho `MAX_INVENTORY_CONNECTIONS = 12`, mostradas en el orden de entrada; la descripción no puede
   estar vacía, pasar de 200 caracteres, llevar palabras vetadas ni la forma de una referencia
   catastral o un localizador de parcela. `InventoryWidth(text, attribution)` para #290, orientativo
   (#290 puede ampliarlo en su PR y lo anota aquí); sin filtro de palabras vetadas, porque puede ser
   un literal citado. *Nota de #290*: el contrato de `InventoryWidth` lo fija ahora el ADR 0085
   (`InventoryWidth(entries)`, una `InventoryWidthEntry` por vía coincidente y valores
   `InventoryWidthValue` de una sola fuente, `orden` o `ley`; solo la cita literal de la ley queda sin
   filtro de palabras vetadas). El código entra como texto y se valida con `inventory_code_problem` de #288
   (mismas reglas y motivos que `InventoryCode.from_text`) contra el prefijo del municipio de la
   identificación; el `candidate_id` no entra en el dossier. Además se rechaza un código que, sin
   espacios ni guiones, tenga la forma de una referencia catastral (`COL-001-Carrasca` →
   `COL001Carrasca`), para que quien lo asigna elija otro nombre en vez de un fallo opaco al final.
6. **Sin ciclo de imports**: `InvalidDossierError`, `MAX_SHORT_TEXT` y las comprobaciones
   (`check_text`, `check_int`, `check_positive_float`, `check_lines`, `check_tuple`) pasan a
   `domain/dossier_validation.py` (módulo hoja, sin imports de `parcel_intel`); `dossier.py` reexporta
   `InvalidDossierError` y `MAX_SHORT_TEXT` con alias explícito. Grafo: `dossier` →
   `dossier_inventory` → `dossier_validation`; `dossier_render` → `dossier`, `dossier_inventory`.
7. **CSS aparte**: las reglas nuevas (`.casilla`, `.leyenda` y `.casilla { break-inside: avoid; }` en
   `@media print`) van en `INVENTORY_CSS`, que la plantilla añade a `<style>` solo si hay ficha de
   inventario. El diseño las ponía en `DOSSIER_CSS`, pero eso cambiaría el HTML de todos los dossiers
   sin ficha y rompería el punto 1.
8. **Quién construye la ficha**: el comando `dossier` (#192, composition root), con el trazado del
   fichero interno de candidatos (#128, ya en EPSG:25830), el código de
   `reconcile_inventory(...).assigned` (#288, solo aprobados vigentes; sin código, `None`), las
   conexiones de #292 y la anchura de #290. Esta historia no lo conecta: sin CLI ni adapters.

### Textos de producto a revisar por el fundador

Todos los de `INVENTORY_TEXTS` en `domain/dossier_inventory.py`. Los propuso el arquitecto. No se
fusionan sin visto bueno explícito del fundador (#277). `INVENTORY_TEXT_VALIDATION` queda `None` hasta
entonces; al aprobarlos se rellena con la fecha, la URL del comentario y la huella de
`compute_inventory_text_hash()` (sha256 de las líneas `CLAVE|texto` ordenadas por clave). Si pide
cambios, se cambian el texto, esta tabla y la huella.

**Aprobados el 2026-11-29** por el fundador, tal cual, en
https://github.com/murcialito/paso-comun/pull/358#issuecomment-7253263676 (también los dos umbrales
de abajo). `INVENTORY_TEXT_VALIDATION` lleva esa fecha, esa URL y la huella
`43444d1fed23f7c6d2675d463cce022ae70c21be6fcb310ea825732b9ae60c53`. Cambiar cualquier texto exige
otra aprobación y otra huella.

| Constante | Texto |
|---|---|
| `SECTION_INVENTORY` | Ficha de inventario |
| `INVENTORY_INTRO` | Campos ordenados según la ficha de inventario de caminos de la guía de Ecologistas en Acción (2016). Cada campo lleva el dato de las fuentes consultadas o indica que queda pendiente. |
| `BLOCK_BASIC` | Datos básicos |
| `BLOCK_ROUTE` | Descripción del recorrido |
| `BLOCK_TECHNICAL` | Características técnicas |
| `BLOCK_SURROUNDINGS` | Entorno y elementos funcionales |
| `BLOCK_AERIAL` | Fotografía aérea |
| `LABEL_INVENTORY_CODE` | Código de inventario |
| `LABEL_LOCATION` | Localización |
| `LABEL_DOCUMENTATION` | Documentación |
| `LABEL_PARTS` | Tramos |
| `LABEL_SIGNAGE` | Señalización |
| `LABEL_PASSAGE_LIMITS` | Limitaciones de paso |
| `LABEL_OBSERVATIONS` | Observaciones |
| `LABEL_START` | Inicio |
| `LABEL_END` | Fin |
| `LABEL_CRS` | Sistema de referencia |
| `LABEL_PLACES` | Parajes |
| `LABEL_CONNECTIONS` | Conexiones y coincidencias con las capas consultadas |
| `LABEL_LENGTH` | Longitud |
| `LABEL_OFFICIAL_WIDTH` | Anchura oficial |
| `LABEL_REAL_WIDTH` | Anchura real (máxima y mínima) |
| `LABEL_SURFACE` | Pavimento |
| `LABEL_SLOPES` | Pendientes |
| `LABEL_WORKS` | Obras |
| `LABEL_PASSABILITY` | Transitabilidad |
| `LABEL_SURROUNDINGS` | Entorno |
| `LABEL_FUNCTIONAL` | Elementos funcionales (fuentes, abrevaderos, puentes…) |
| `NO_DATA_TEXT` | sin dato en las fuentes consultadas |
| `VISIT_TEXT` | a rellenar tras la visita |
| `FIELD_CHECK_TEXT` | a rellenar por quien verifique sobre el terreno |
| `PARTS_ONE_TEXT` | 1 parte |
| `PARTS_TEXT` | {n} partes |
| `COORDINATES_TEXT` | X: {x} m · Y: {y} m |
| `CRS_TEXT` | ETRS89 / UTM huso 30N (EPSG:25830) |
| `LENGTH_TEXT` | {metros} m, medida sobre el trazado del tramo |
| `AERIAL_TEXT` | Las imágenes del tramo están en la sección «{seccion}» de este documento. |

También a revisar (umbrales de producto, no de arquitectura; aprobados el 2026-11-29 en el mismo
comentario): la guarda de rango de EPSG:25830 y el tope de 12 conexiones (`MAX_INVENTORY_CONNECTIONS`).

## Alternativas descartadas

- **Ampliar `DOSSIER_STRUCTURE_TEXTS`**: mezclaría textos con aprobación pendiente con los de
  ADR 0061 y rompería su test; van en una lista propia con su huella.
- **Reglas nuevas en `DOSSIER_CSS`**: cambiarían el HTML de los dossiers sin ficha de inventario.
- **Pasar un `InventoryCode` de #288**: llevaría el `candidate_id` interno al dossier.
- **Calcular conexiones en el dominio del dossier**: exige leer capas; es #292.
- **Una tabla HTML por bloque**: `table` no está en `DOSSIER_ALLOWED_ELEMENTS`; `dl` ya lo resuelve y
  se imprime bien.
- **Enlace interno a la sección de imágenes**: #191 solo admite el enlace al sitio.
- **Campo «forma de obtención» vacío o con un texto neutro**: el fundador lo excluyó; un campo vacío
  invitaría a rellenarlo con una calificación jurídica.
- **Romper el ciclo con imports dentro de funciones**: frágil (lección de #316); el módulo hoja lo
  resuelve.

## Consecuencias

- Un dossier con ficha de inventario se entrega al ayuntamiento con la estructura de la guía y deja
  hueco para la visita. Los dossiers sin ella no cambian (el test de CA1 de #289 fija las huellas del
  HTML de #190).
- #290 y #292 rellenan sus huecos sin tocar la plantilla; #292 importa `MAX_INVENTORY_CONNECTIONS` de
  `domain/dossier_inventory.py`.
- Un código de inventario cuyo nombre, sin espacios ni guiones, tenga 14 o 20 caracteres
  alfanuméricos con letras y cifras no entra en el dossier; quien lo asigna elige otro nombre.
- La sección añade un bloque de pocos kilobytes; el tope de ADR 0061 no cambia.
- Hasta que el fundador apruebe los textos, la PR de #289 lleva `veto` y no se fusiona.
