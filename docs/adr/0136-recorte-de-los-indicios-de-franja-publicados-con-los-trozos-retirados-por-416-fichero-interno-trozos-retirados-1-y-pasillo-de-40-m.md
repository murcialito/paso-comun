# 0136. Recorte de los indicios de franja publicados con los trozos retirados por #416: fichero interno trozos_retirados@1 y pasillo de 40 m

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-12
- Historia: #772 (hija F de #769). Precisa el ADR 0104 (pieza entera) con el ADR 0128; patrón del ADR 0131.

## Contexto

`publicar-franja` publica la geometría de la pieza entera (ADR 0104). #416 (ADR 0128) retira los trozos de indicio en zona edificada, parcelación catalogada, suelo urbano o urbanizable, pero solo en `discrepancias`. Una pieza de franja aprobada sobre una urbanización volvería a dibujar la vía sobre casas. El fundador decidió el 2026-12-12 recortar la pieza con los mismos trozos retirados.

## Decisión

1. **Fichero interno**: `publicar-discrepancias` escribe, junto a su publicación y con el mismo todo o nada que los cruces, `data/derived/retirada/interno/<ine>.json` con formato `trozos_retirados@1`. Contiene `municipio`, `metodo` (`WITHDRAWAL_METHOD`), `huella_publicacion` (`publication_fingerprint` de la colección escrita, como el ADR 0131) y `trozos`. Cada trozo es `{via, motivo, longitud_m, km, linea}`, con la línea del trozo de `indicio_pieces` en EPSG:25830 a 0,01 m, ordenada por (`via`, `km`, `linea`). Solo cuentan los trozos con motivo de #416; los cruces de infraestructura (#706) no. Sin `record_id` ni ids internos. Un municipio sin trozos retirados escribe la lista vacía. Nunca va a `site/` ni al backoffice; #770 decidirá si lo usa.
2. **Coherencia**: `publicar-franja` lee el fichero de cada municipio con piezas aprobadas y compara su `huella_publicacion` con la de `site/datos/discrepancias/<ine>.geojson` (`--publicado`). Si falta, es de otro método o de otra publicación, falla el municipio con un motivo fijo que pide volver a ejecutar `publicar-discrepancias`.
3. **Recorte**: a cada pieza aprobada se le resta la unión de los pasillos de `STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M = 40` m a cada lado de cada trozo retirado del municipio, sea de la vía que sea, con extremos planos (`CorridorSubtractionPort`). Son 40 m porque la cañada mide 75,22 m: el pasillo cruza la franja entera desde su eje. Es un valor inicial no validado. Una pieza que no queda a menos de 40 m de ningún trozo sale con la geometría original, sin pasar por el recorte.
4. **Residuos**: una parte con hueco no se publica: el pasillo queda dentro y su contorno rodearía las casas. Tampoco una parte de menos de `WITHDRAWAL_SLIVER_M × anchura media de la pieza` (`2·área/perímetro`), el análogo en superficie del residuo de 25 m del ADR 0128. Una pieza sin partes no sale. Su aprobación sigue vigente (no es huérfana) y se cuenta.
5. **Huella y textos**: la huella de revisión sigue siendo la de la pieza entera (ADR 0101 §3): recortar al publicar no caduca nada. El aviso «media de toda la pieza» sigue siendo cierto, y no cambia ningún texto ni el id público.
6. **Procedencia**: bloque `retirada` en el `.procedencia.json` de `franjas`: método `recorte_franja@1`, semiancho del pasillo, residuo, método y `huella_publicacion` del fichero, y recuentos de trozos retirados, piezas recortadas, piezas retiradas y partes con hueco descartadas. Sin km, ids ni geometrías.
7. **Sin trozos retirados cerca**: el GeoJSON sale byte a byte igual que antes.

## Consecuencias

- Ninguna aprobación de franja vuelve a dibujar la vía sobre lo que #416 retiró.
- Riesgo residual aceptado: donde no hubo indicio (el camino existe) no hay trozo retirado, y una pieza que cruza casas sale entera.
- Sesgo hacia retirar de más: el pasillo de 40 m corta también la parte de franja de una vía estrecha y el interior de las curvas.
- `publicar-franja` gana dos entradas (`--retirados` y `--publicado`) y debe correr después de `publicar-discrepancias`; un municipio con aprobados sin esos ficheros falla.
- Sin red, sin LLM y sin coste recurrente. Shapely ya es dependencia de los adapters.

## Alternativas descartadas

- Recalcular la retirada en `publicar-franja` con los ficheros de zona edificada y de planeamiento por trozo: duplica la decisión del ADR 0128 y su coherencia.
- Cortar la pieza por km sobre el eje: la pieza es un polígono, y haría falta el eje y un corte perpendicular.
- Restar zonas de Catastro o del planeamiento directamente: deja de ser «los mismos trozos» y obliga a leer Catastro al publicar.
- Retirar la pieza entera si toca un trozo retirado: perdería kilómetros rurales de piezas largas.

Trozos retirados en el backoffice: ADR 0138.
