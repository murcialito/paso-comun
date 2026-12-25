# ADR 0173 — Reglas candidatas aprendidas de las decisiones de revisión: minado determinista de condiciones de hasta dos señales, catálogo cerrado de señales e informe interno sin ids

- Estado: propuesta (la acepta el fundador al aprobar la PR de #1048)
- Fecha: 2026-12-25
- Historia: #1041 (épica #1040). Hijas: #1048 (A, comando y señales de la feature), #1049 (B, cruce de cauce, cruce con infraestructura y varias entradas).
- Relacionados: ADR 0019 (autoría de reglas con revisión humana), 0078 §5 (el motivo vive en el registro privado), 0107, 0131 §1, 0133 §6, 0134 §7, 0148, 0153, 0169.

## Contexto
Cada duda recurrente del fundador al revisar el piloto y el lote 1 ha acabado en una regla determinista (#1006, #1017–#1020, #1039), descubierta a mano. Las decisiones están en `curated/indicios/<ine>/revisiones/` (191 en el piloto, 46 rechazos), pero el motivo de un rechazo no está en ellas (ADR 0078 §5) y los calificativos solo acompañan a las aprobaciones (ADR 0134 §7). Lo que sí está es estructurado: cada decisión se une por huella al tramo de la colección revisable (ADR 0153) y cada tramo lleva propiedades cerradas (confianza, tipo, longitud, convergencia de fuentes, estado jurídico…) y señales internas (cruce de cauce, ADR 0169). Medido el 2026-12-25 sobre el piloto: 124 tramos decididos (24 rechazados) y 67 revisiones huérfanas de la publicación anterior a `@4`; la mejor condición de dos señales cubre 8 rechazos con precisión 0,57.

## Decisión
1. **Sin LLM y sin motivo.** El minado usa solo el estado resuelto de cada tramo (`reconcile_indicios`, sin reimplementarla), sus calificativos y un catálogo cerrado de señales (`senales_revision@1`). `review_note` y cualquier texto libre no se leen.
2. **Unidad: el tramo decidido** (`approved` o `rejected`), no la decisión. Cada revisión leída se cuenta en una sola clase (unida, heredada, trasladada, caducada, en disputa, no decisiva o huérfana por motivo) y la suma cuadra con las leídas.
3. **Catálogo cerrado de señales** con valores cerrados; un valor desconocido sale `otro` y no forma condiciones. Los calificativos son objetivos, nunca señales (serían el propio veredicto). Fuera, con su motivo en el informe: NDVI, zona edificada, planeamiento y callejero por trozo (unidad `ti-…`) y barreras OSM.
4. **Método `candidatas_reglas@1`.** Objetivos: `rechazado` y uno por calificativo. Condiciones de 1 o 2 pares (señal, valor), todas. Por condición: cubiertos del objetivo (soporte), del resto y precisión. Clases exclusivas y en orden: descartada por soporte (< 5), por precisión (< 0,75), por redundancia (no mejora a sus partes o repite una cobertura ya vista) y propuesta. Tope 20, más las 5 descartadas más cercanas. Umbrales parámetro, `umbral_validado: false`. Cada cambio de regla de minado, catálogo o umbral por defecto sube la versión.
5. **Impacto, nunca efecto.** Cada candidata lleva por entrada los tramos que cambiarían de estado, los rechazos que coinciden, los aprobados que se perderían y los pendientes afectados, con estado «candidata, no activa». Ninguna candidata cambia `confidence`, la cola, `curated/` ni lo publicado: para usarse pasa por su historia, su medición y la aprobación humana (ADR 0019).
6. **Reglas activas.** Catálogo `ACTIVE_RULES` (hoy `cruce_cauce@1`). Por regla y entrada, el informe dice si salió como candidata, por qué se descartó o que no es medible (`sin_senal`, `sin_publicacion_previa`). Una regla que retira tramos solo se mide sobre una entrada declarada previa a ella. Cada historia de regla nueva añade su entrada y su señal.
7. **Entradas.** Una por defecto (lo de hoy). Con `entradas_candidatas_reglas@1`, varias (piloto, lote 1, publicación anterior), unidas sin duplicar tramos. El comando solo lee directorios locales que se le dan: nunca `gh`, R2 ni el repo privado por su cuenta.
8. **Informe interno** `informe_candidatas_reglas@1` en `data/derived/candidatas_reglas/informe.json`: procedencia por huellas (de la publicación, ADR 0131 §1, y de las revisiones sin notas), umbrales, recuentos y condiciones descritas con las etiquetas fijas del catálogo. Sin ids, coordenadas, referencias, rutas ni fecha. Lista blanca y barrera de valores antes de escribir. Salida bajo `site/` o `curated/`: sale con 1.
9. **Solo local.** Guarda `CI`/`GITHUB_ACTIONS`. Sin red, LLM ni reloj; misma entrada, mismo fichero byte a byte.

## Alternativas descartadas
- **Un LLM que lea los motivos o agrupe los rechazos**: los motivos no están en `curated/` y leerlos de R2 saca datos del registro privado; además no es reproducible. Si se quiere, motivo estructurado con lista cerrada e historia y ADR propios.
- **Árboles de decisión o aprendizaje estadístico con una dependencia**: con 24 rechazos sobreajustan, y una dependencia nueva para el dominio rompe la regla de stdlib. Las conjunciones de dos señales se leen y se convierten en historia directamente.
- **Usar calificativos como señal**: es el propio veredicto de la revisora.
- **Unidad por decisión**: una doble revisión pesaría el doble.
- **Señales de la unidad `ti-…`**: lo que retiran ya no está en lo publicado y hay que reproducir la tubería de retirada para casarlas.
- **Reconstruir la publicación anterior desde git dentro del comando**: añade un adapter de git y lógica de tubería; basta con apuntar una entrada a un `git worktree`.

## Consecuencias
- Coste 0 €: unos KB y segundos en el portátil. Sin proveedor ni dependencia nueva.
- Con los datos de hoy el informe saldrá casi seguro sin candidatas de rechazo: es el resultado esperado con 24 rechazos y lo dice el informe con sus descartadas cercanas. Gana valor con la publicación anterior y el lote 1.
- Una candidata es una pregunta con datos, no una regla: ≈ 1 800 condiciones probadas sobre una muestra pequeña dan falsos positivos; el informe da la tasa base y el ADR obliga a medir cada regla en su historia.
- El catálogo de señales y `ACTIVE_RULES` hay que mantenerlos con cada regla nueva.

## Valores iniciales a revisar con el fundador
No bloquean el desarrollo: `soporte_minimo` 5, `precision_minima` 0,75, `maximo` 20, cortes de longitud 50/150/500 m y la distancia de adyacencia de 10 m para los cruces con infraestructura.

## Notas de la implementación (historia #1048, hija A)
- La clase `no_decisiva` (la revisión está en un tramo pero no fija su estado: p. ej. la primera de las dos del régimen doble) se añade a las clases del recuento de §2: sin ella las clases no sumarían las leídas. En el piloto son decenas.
- Las revisiones se comparan por valor, no por identidad: el caso de uso lee los ficheros de revisiones por segunda vez para el recuento, y una comparación por identidad dejaba todas las unidas como «no decisivas».
- `procedencia.fuentes` no lleva rutas (`curated/indicios`): la barrera del informe rechaza `/` en cualquier cadena. Se usan nombres fijos sin barra.
- `unida` vale `si` solo con el bloque `union`; un resto de unión (que también tiene dos orígenes) es `resto_union=si` y `unida=no`. Para `eje`, un tramo sin eje sale `sin_dato`.
- La lista blanca y la barrera viven en `domain/rule_candidate_report.py` (no en `rule_mining.py`, que ya es el minado); el informe cuenta además `condiciones_evaluadas` por objetivo (las que cubren algún tramo decidido).
- Medido el 2026-12-25 sobre el piloto con la revisable real: 191 revisiones leídas, 123 `unida_por_traslado` y 68 `no_decisiva` (la primera revisora de un tramo con doble régimen); ninguna huérfana. `rechazado`: 24 casos y 100 de resto, ninguna candidata (la mejor, con 8 rechazos y precisión 0,57, sale en `descartadas_cercanas`); `cruce_cauce@1`: `no_medible` por `sin_senal` hasta la hija #1049.
