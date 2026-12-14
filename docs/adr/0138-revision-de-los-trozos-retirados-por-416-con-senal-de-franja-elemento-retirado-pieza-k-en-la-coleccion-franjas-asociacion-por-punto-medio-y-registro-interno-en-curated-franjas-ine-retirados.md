# 0138. Revisión de los trozos retirados por #416 con señal de franja: elemento retirado/<pieza>/<k> en la colección franjas, asociación por punto medio y registro interno en curated/franjas/<ine>/retirados

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-12
- Historia: #770 (hijas #783, #784, #785); implementado en #783 (paquetes) — #784 y #785 añaden su línea. Aplica los ADR 0128, 0135 y 0136; ADR 0078, 0127 y 0134.

## Contexto

La regla de #416 (ADR 0128) retira de lo publicado los trozos de indicio en zona edificada, parcelación catalogada o suelo urbano o urbanizable. Es correcto no dibujarlos, pero nadie los mira: en el piloto se retiró casi entero un tramo cuya pieza tiene señal de parcela en la franja media o alta. El fundador decidió el 2026-12-12 que esos trozos lleguen al backoffice cuando su pieza tenga señal de franja media o alta (sin SIGPAC) y que la decisión sea un registro interno que no publica nada. #772 ya escribe los trozos retirados en `trozos_retirados@1` (ADR 0136).

## Decisión

1. **Elemento**: (municipio, pieza, trozo), id `retirado/<pieza>/<k>`, con `k` el ordinal del trozo entre los asociados a la pieza en el orden del fichero `trozos_retirados@1`. Vive en la colección `franjas` del ADR 0135 (misma cola, Worker, exportación e importador).
2. **Asociación**: el trozo se asocia a la pieza de su vía (`vp-<CD_VP>`) cuyo polígono contiene su punto medio; sin rescate por distancia. Los trozos sin vía, sin pieza o sin señal se cuentan y no entran.
3. **Señal**: entran los trozos cuya pieza tiene `parcela_en_franja` o `estrechamiento_via_pecuaria` con resultado `indicio` y confianza alta o media, sea cual sea el estado de revisión de la franja. `ocupacion_franja_sigpac` no cuenta nunca.
4. **Huella**: cubre pieza, ordinal, vía, motivo, km, longitud, línea a 0,01 m y la huella de cada señal que lo califica.
5. **Paquete**: `paquete_trozo_retirado@1`, en el mismo directorio e índice que los de franja (entradas con `origen: "retirado"` y `motivo`). Lleva la pieza y la línea del trozo en EPSG:4326 solo para el backoffice; misma barrera de lista blanca que el ADR 0135. Nunca va a `site/`.
6. **Coherencia**: el fichero de trozos se comprueba contra lo publicado con la misma pieza que `publicar-franja` (ADR 0136 §2). Un municipio sin ninguno de los dos ficheros se arma solo con franjas.
7. **Registro**: `importar-decisiones-franja` escribe `curated/franjas/<ine>/retirados/<alias>.json` con pieza, ordinal, decisión, revisora, fecha, huella y nota. Sin km, geometría ni motivo. Aprobado significa «la señal de franja es real, a comprobar en campo»; rechazado, «es calle urbana». Ningún comando de publicación lee ese directorio.

## Consecuencias

- Los trozos que la retirada quitaba en silencio llegan a una revisora; nada de lo publicado cambia.
- La cola de franjas crece con los trozos; `paquete-franjas` imprime su recuento por motivo de exclusión.
- El registro sirve para planificar comprobaciones de campo; usarlo para publicar algo exigiría otro ADR.
- Un cambio en la retirada, la capa o las señales caduca las decisiones afectadas (huella), y renumerar trozos no arrastra decisiones.
- Sin red, sin LLM, sin coste recurrente y sin dependencias nuevas.

## Alternativas descartadas

- Una quinta colección en el Worker: duplica páginas, exportación, importador y transporte para el mismo flujo.
- Id con km o con hash de la línea: el km localiza la zona retirada en un fichero público de git; el hash no aporta frente al ordinal con huella.
- Recalcular la retirada al armar el paquete: duplica la decisión del ADR 0128 (mismo motivo que en el ADR 0136).
- Asociar por distancia al eje o con tolerancia amplia: puede atribuir el trozo a la pieza vecina con señal.
- Que aprobar añada una frase a la ficha de la vía o publique el trozo: descartado por el fundador el 2026-12-12.

## Implementación

- #783: paquetes de trozo, entidades, reconciliación y lector del registro.
- #784: el Worker admite `retirado/<pieza>/<k>` en la colección `franjas` (`WITHDRAWN_STRIP_ID_RE` y `STRIP_ITEM_ID_RE` en `colecciones.js`; `STRIP_ID_RE` sigue siendo solo el de las señales), la cola marca el origen y el motivo del índice, y `ficha-franja` despacha por id a `vista-ficha-retirado.js` con los textos de `STRIP_REVIEW_TEXTS`. `paquete-franjas` lee por defecto `data/derived/retirada/interno` y `site/datos` (`--sin-retirados` los desactiva).
- #785: `importar-decisiones-franja` separa por id: `STRIP_ID_RE` va a `revisiones/` y `WITHDRAWN_STRIP_ID_RE` a `retirados/<alias>.json` (`pieza` y ordinal `trozo`, nada que localice). Sustitución atómica de los dos directorios del municipio a la vez. Las huellas de los trozos salen del índice de paquetes o, en local, de `--retirados` y `--publicado` (la asociación y la comprobación de coherencia de `paquete-franjas`, extraídas a `trail_piece_refs` y `checked_withdrawn_pieces`). `--resumen` da ids `franjas/retirado/<pieza>/<k>` y `cuerpo-pr-decisiones` los presenta como registro interno.
