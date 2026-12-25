# ADR 0168 — Ámbito del backoffice como dato (`ambito.json`) y fase `revision` de tanda: paquetes de indicios al despliegue sin publicar ni curar

- Estado: aceptada
- Fecha: 2026-12-24
- Historia: #970 (hijas #987, #988, #989 y #990), hija B de #968. Amplía el ADR 0166 (ámbito por tandas) y aplica los ADR 0078, 0122, 0127 y 0055.

## Contexto
El Worker del backoffice llevaba los municipios en cuatro listas fijas de `config.js`. Añadir una tanda (ADR 0166) obligaba a tocar el front. Además, el ADR 0166 dejaba sin resolver cómo llega al backoffice una tanda que no está publicada: `armar-backoffice` y `preparar-despliegue-backoffice` la rechazan, `paquete-indicios` parte de lo publicado y el despliegue horario del repo privado (ADR 0122) sustituye entero cualquier armado local.

## Decisión
1. **`ambito.json`.** El armado escribe `public/ambito.json` (`ambito@1`), derivado de `domain/scope.py` con `domain/backoffice_scope.py`. Lleva las tandas incluidas, en el orden de la tabla, y por municipio solo INE, nombre del límite del IGN, provincia, comunidad y colecciones desplegadas. La lista blanca es exacta, con un tope de 64 KiB y la misma validación en Python (antes de escribir) y en el Worker (al cargar). Si no vale, no se arma, y la página no pide paquetes. `config.js` no lleva municipios. Todo directorio de paquetes del despliegue tiene su INE en `ambito.json`.
2. **Tercera fase `revision`.** `ScopeStage` es `preparacion`, `revision` o `publicada`. En `revision`, una tanda puede llevar sus paquetes de indicios al despliegue del backoffice, y nada más: no entra en `site/`, `curated/` ni ninguna otra fuente del repo privado. Pasar a `revision` es una decisión del fundador con fecha, en una PR que fusiona él. `unpublished_codes` no cambia, y todos los comandos que publican o curan siguen rechazando con 2 una tanda en `revision`.
3. **Tres clases de comando.** Junto a los internos y a los que publican o curan (ADR 0166 §5), `REVIEW_DEPLOYMENT_COMMANDS` (`armar-backoffice`, `preparar-despliegue-backoffice`, `revision-tanda` y `datos-privados subir-paquetes-revision`) admiten `--tanda` (o `--tandas-revision`) solo para tandas en `revision`, y mantienen la guarda de `--municipio*`. Hace falta la fase y además la opción explícita.
4. **Paquetes sin publicar.** `revision-tanda` monta los casos de uso de `publicar-capas`, `publicar-discrepancias` y `paquete-indicios` con todas las salidas bajo `data/derived/revision/`, y nunca bajo `site/`, `curated/` ni `infra/`. Los comandos de publicación no cambian.
5. **Por el repo privado.** Los paquetes de una tanda en `revision` se suben a la fuente `backoffice_paquetes_revision`. Lo hace una sesión local solo cuando el fundador lo pide (ADR 0055 §5). `desplegar-backoffice` los baja si existe el catálogo y arma con `--tandas-revision`. Los INE que no están en revisión se ignoran. Ni secretos, ni variables, ni permisos nuevos.
6. **Decisiones.** `estado/backoffice.json` lista aparte `municipios_revision`, y `exportar-decisiones` no lo lee: las decisiones de una tanda en revisión se quedan en el Worker hasta que la tanda pase a `publicada`, en una historia propia que decidirá su exportación.

## Alternativas descartadas
- **Una marca `en_backoffice` aparte de la fase**: permite combinaciones sin sentido (`publicada` con o sin marca) y duplica la fuente de verdad.
- **`--tanda` en `armar-backoffice` para tandas en `preparacion`**: bastaría una opción para sacar del portátil un lote que nadie ha decidido revisar, y el ADR 0166 §7 define `preparacion` como solo interna.
- **`publicar-discrepancias --salida` interna**: obligaría a abrir `--tanda` en un comando que publica y debilitaría la guarda de #963.
- **Armar y desplegar en local la tanda**: el despliegue horario del privado la borraría en una hora, y desplegar desde el portátil es solo para emergencias (ADR 0122).
- **Generar `config.js` en el armado**: mezcla código y dato en el mismo fichero, y los tests de `config.js` no podrían fijar el código.
- **Leer las tandas de `curated/`**: `curated/` no debe tener nada de una tanda no publicada (ADR 0166).

## Consecuencias
- Añadir municipios o tandas no toca el Worker. El despliegue lleva un fichero más y cada página hace una petición más.
- Revisar un lote antes de publicarlo pide: la PR de la fase, `revision-tanda`, la subida al privado y el despliegue horario. Publicarlo sigue siendo otra historia.
- Riesgo residual: hasta que la tanda pase a `publicada`, sus decisiones solo están en el almacenamiento del Worker.
- Sin dependencias nuevas, sin proveedor nuevo, sin red ni LLM, sin coste recurrente.

## Nota de enmienda del ADR 0171 (historia #1043)

El ADR 0171 enmienda §6: las decisiones de una tanda en `revision` siguen solo en R2, pero al regenerar la tanda con un criterio nuevo viajan a los ids nuevos con el mapa `traslados_tanda@1` (`trasladar-tanda`), que va junto a los paquetes. La historia que pase la tanda a `publicada` tendrá que llevar a `curated/` esos traslados o emitir las copias.
