# ADR 0172 — Indicios contenidos en otro de la misma vía: grupo de revisión en el backoffice (`tramo_contenido@1`, `grupos.json`) y una decisión registrada en los dos tramos

- Estado: propuesta (la acepta el fundador al aprobar la PR de la hija A)
- Fecha: 2026-12-25
- Historia: #1018 (madre). Hijas: A #1024 (regla, documento y despliegue), B #1025 (API del Worker), C #1026 (cola), D #1027 (ficha, decisión y encendido).
- No cambia los ADR 0133, 0140 ni 0163 (unión publicada), 0089 (registro ciego), 0094 ni 0127 (importación), 0148 ni 0164 (traslados). Sigue el patrón de documento junto a los paquetes de los ADR 0131 §2 y 0169 §4.

## Contexto

La unión por casi igualdad (ADR 0140) junta solo pares con Hausdorff ≤ 100 m. Un tramo corto que queda casi entero dentro de uno largo de la misma vía, comparado con otra fuente, sale dos veces en la cola: en Ciempozuelos, un corto de unos 260 m está a menos de 5 m de un largo de unos 376 m que sobresale 116 m. Medido sobre la caché real (paquetes de indicios): 58 pares contenidos en el piloto y 54 en el lote 1. De ellos, 8 y 8 tienen el corto ≥ 50 m y ≥ 50 % del largo; el resto son trozos pequeños dentro de tramos largos. Alargar la unión publicada cambiaría geometría, km y aprobaciones del mapa público, y el ADR 0163 ya decidió no hacerlo. El fundador decidió (2026-12-25) tocar solo la cola y la ficha del backoffice, con una decisión por grupo registrada en los dos tramos.

## Decisión

1. **Regla `tramo_contenido@1`.** Sobre la colección revisable de un municipio (ADR 0153), dos tramos forman grupo si tienen la misma `tramo.via` no nula, geometría solo de línea, conjuntos de contraparte (`origen` de la evidencia con papel `contraparte`) disjuntos y no vacíos, el corto ≥ 50 m y ≥ 50 % del largo, y ≥ 90 % de su longitud a ≤ 10 m del largo. Se mide en EPSG:25830 con `overlap_fraction` (muestreo a 1 m, ADR 0038 y 0140 §3), en el dominio y con stdlib. Los grupos son pares: un tramo que cumple con más de uno no se agrupa y se cuenta como ambiguo. Cada cambio de umbral o de regla sube la versión.
2. **Documento `grupos_tramos_backoffice@1`** (`grupos.json`, junto a `indice.json`). Lo calculan en el mismo proceso que los paquetes `paquete-indicios`, `preparar-despliegue-backoffice` y `revision-tanda`, con `MetricProjection` y sin port nuevo. Claves cerradas, sin fecha ni geometría, tope de 200 000 bytes. Solo se escribe si hay algún grupo. El lector del despliegue lo separa de los paquetes, y `armar-backoffice` y `subir-paquetes-revision` lo validan con lista blanca y casación con el índice. Uno que no vale rechaza el armado; no poder calcularlo nunca hace caer el despliegue horario (aviso fijo).
3. **Una decisión, dos registros.** `POST /api/indicios/decisiones-grupo` (hija B) comprueba el grupo desplegado, las dos huellas y la puerta de cada tramo antes de escribir. Después escribe dos `decision_indicio@1` ordinarias, una por tramo, con su id, su huella y el mismo instante. Un tramo con la revisión completa se salta. Exportación, `exportacion_indicios@1`, importador y `curated/indicios` no cambian: el grupo no existe fuera del backoffice.
4. **Estado de grupo para quien mira**: conflicto (decisiones propias distintas o, para quien desempata, `conflictos_grupo`) > decisión propia, con la marca «en 1 de 2» si solo está en uno > caducada > en disputa > completo (los dos) > pendiente. El conflicto y «en 1 de 2» cuentan como pendientes. Las decisiones trasladadas cuentan (ADR 0164 §5). El registro ciego no cambia: solo quien desempata ve decisiones ajenas.
5. **Cola y ficha.** Una fila por grupo, en la posición del largo. La ficha de cualquiera de los dos muestra los dos tramos, sus fuentes y longitudes y un único formulario. Detrás de `CONFIG.grupos.activo`, que va a la par con la marca del fundador sobre `TEXTOS_GRUPOS`. Apagado, todo queda como antes byte a byte.
6. **Nada sale del backoffice.** Ni `site/`, ni la unión, ni ids, ni `huella_indicio@1`, ni la confianza, ni el kit de campo, ni `revision-indicios`. Sin LLM.

## Alternativas descartadas

- **Alargar la unión publicada (`union_contraste`)**: cambia el mapa público, la geometría y los km, caduca aprobaciones y contradice el ADR 0163. Queda para otra historia si esto se queda corto.
- **Dos `POST` por tramo desde el navegador**: no puede comprobar los dos tramos antes de escribir el primero, y un fallo a mitad deja grupos a medias sin aviso.
- **Una clave `grupo` en `decision_indicio@1` o en la exportación**: obliga a cambiar el importador y `curated/` para algo que solo es presentación.
- **Grupos por componente conexa (cadenas A ⊃ B ⊃ C)**: complica la decisión y el conflicto para casos que no se han visto. Se cuentan como ambiguos.
- **Calcular sobre `tramos-indicio`**: los ids `ti-…` no llegan al backoffice (lección de #1009).
- **Sin umbral de tamaño**: agruparía trozos pequeños dentro de tramos largos y escondería que las fuentes ven sitios de distinto tamaño.

## Consecuencias

- Menos entradas en la cola. Medido con la implementación (2026-12-25, sin ids ni coordenadas): piloto 16 grupos (6, 3, 6, 1 y 0 por municipio, 0 ambiguos, 7 con Hausdorff ≤ 100 m, 1 con `tipo` distinto en sus dos tramos) y lote 1 12 grupos (8, 4 y 0, 0 ambiguos, 4 con Hausdorff ≤ 100 m, 1 con `tipo` distinto). Es más que los 8 y 8 de la medición previa de la madre; no se ha investigado la diferencia (la medición previa pudo contar de otro modo los pares que ya cubre la unión). La huella del despliegue cambia una vez en los municipios con grupos.
- Las dos decisiones de un grupo llegan a `curated/` como dos entradas, por los importadores de siempre y en la PR del fundador.
- Si el segundo registro falla, el grupo queda «en 1 de 2» hasta que alguien lo repite.
- Coste 0 €. Sin dependencias, proveedores ni red nuevos. Unos KB por municipio.
- Riesgo residual: un grupo con tipos distintos (ausente frente a solape parcial) se decide de una vez. La ficha enseña el tipo de cada tramo.

## Valores iniciales a revisar con el fundador

No bloquean el desarrollo. Son la marca de la PR de la hija D: los textos de `TEXTOS_GRUPOS`. Los umbrales (0,9, 10 m, 50 m, 0,5) son los aprobados el 2026-12-25 y los fija el método `tramo_contenido@1`.
