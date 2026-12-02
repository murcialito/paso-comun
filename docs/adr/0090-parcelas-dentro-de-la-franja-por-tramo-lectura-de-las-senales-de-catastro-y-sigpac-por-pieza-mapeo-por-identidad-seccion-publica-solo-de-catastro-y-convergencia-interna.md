# ADR 0090 — Parcelas dentro de la franja por tramo: lectura de las señales de Catastro y SIGPAC por pieza, mapeo por identidad, sección pública solo de Catastro y convergencia interna

- Estado: aceptado
- Fecha: 2026-12-01 (diseño e implementación)
- Historias: #445 (madre; hijas #467 y #468), hija de #442. Publicación en #446.
- Desarrolla: ADR 0057 (sin modificar la tabla de convergencia), ADR 0069 (SIGPAC solo interno), ADR 0071 y 0087 (las dos señales), ADR 0080 (paquete de evidencia) y ADR 0088 (mapeo por identidad de las piezas).

Numeración: el diseño de #467 pedía «el número libre al crearlo». Al crear el fichero, `main` llegaba al 0088 y la PR abierta #465 (historia #463) ya traía el 0089, así que este es el 0090.

## Contexto

Hay dos señales internas sobre la franja de las vías pecuarias, las dos por pieza `via` de la capa de #36:
- **#241 (ADR 0071)**: recintos SIGPAC agrícolas. El fichero lista solo las piezas con indicio.
- **#443 (ADR 0087)**: parcelas de Catastro que no son camino. El fichero lista todas las piezas, incluidas las `sin_datos`.

Que coincidan en la misma pieza vale más que cada una por separado, porque son fuentes independientes. La tabla de convergencia (ADR 0054/0057) responde a otra pregunta («qué fuentes muestran este trazado») y su texto está validado (#198).

Decisiones del fundador en #445 (2026-12-01): sección aparte con el título «Qué fuentes muestran parcelas dentro de la franja»; SIGPAC solo interno (licencia `asumido`, ADR 0069); texto público aprobado tal cual, sin porcentajes ni geometría y con el aviso fijo de la tabla.

En la primera pasada real (#451, Colmenar) la señal de Catastro sale indicio en 13 de 14 piezas, con umbrales sin calibrar (#444). La medida es media por pieza: una pieza puede medir kilómetros (ADR 0087, límite c).

## Decisión

1. **Lectura por pieza, sin recalcular.** `ReadStripParcelSourcesUseCase` (`application/read_strip_parcel_sources.py`) lee los dos ficheros internos con un port (`StripSignalSource`; `GeoJsonParcelStripReader` y `GeoJsonStripOccupationReader`) y la capa derivada con `LivestockTrailPiecesPort` (#399). No usa Catastro, SIGPAC ni geometría. Método `fuentes_parcelas_franja@1`, dominio en `domain/strip_parcel_sources.py`.
2. **Mapeo pieza→tramo por identidad**, como el ADR 0088. Las piezas de un tramo son los `trail_id` de vías pecuarias del sujeto o de las contrapartes de sus registros base (`discrepancy_livestock_piece_ids`), filtrados al papel `via`. El `id` de la capa derivada coincide con el de los ficheros de señal porque el papel solo depende de (DS_TIPO, CD_VP). Un test lo fija con las fixtures reales, y la lectura comprueba `codigo_via` y `nombre` pieza a pieza; además, el conjunto de piezas de #443 debe ser el de la capa. Si no casan, falla y pide regenerar.
3. **Valores cerrados por fuente**: `indicio`, `sin_indicio`, `no_evaluable` y `sin_cobertura`.
   - `sin_datos` o fichero ausente es `sin_cobertura`, nunca `sin_indicio`. El motivo del fichero (lleva el texto del error de la tesela) no se copia.
   - Una pieza que no figura en el fichero de SIGPAC es `sin_indicio`, con el motivo «no figura como indicio», porque ese fichero no distingue la astilla.
   - **Coincidencia por pieza**: `convergente` (indicio en las dos), `solo_catastro`, `solo_sigpac`, `ninguna` (sin indicio en las dos) o `no_comparable` (el resto).
   - Un tramo es `convergente` si alguna de sus piezas lo es. Las confianzas no se suman ni se combinan.
4. **Sección pública solo de Catastro y solo en un tramo publicado tras revisión humana cuya geometría es la pieza entera** (el tramo a verificar de #446).
   - Ni los indicios de `publicar-discrepancias` (sin revisión humana) ni los tramos de `publicar-candidatos` la llevan: la frase «parte de la franja de este tramo» atribuiría a un tramo corto lo medido en toda la pieza.
   - Con `indicio` lleva el título, el texto aprobado, la cita «Dirección General del Catastro, dd/mm/aaaa» con la fecha de descarga **más antigua** de `procedencia_catastro`, `CATASTRO_ATTRIBUTION` y `CONVERGENCE_WARNING`.
   - Con `sin_cobertura` lleva «Sin cobertura» sin cita.
   - Con `sin_indicio` o `no_evaluable` no hay sección.
   - No lleva porcentajes, confianza, geometría ni ningún campo de SIGPAC.
   - Marca de validación propia (`STRIP_PARCELS_TEXT_VALIDATION`), cuya huella cubre el título, la frase, «Sin cobertura», el aviso y la atribución. `PublicStripParcelSection` revalida en su constructor (última barrera: texto, cita, palabras vetadas, titularidad, referencias, «SIGPAC» y «recinto»).
5. **Convergencia interna en el paquete de evidencia** (ADR 0080, enmienda de #468: `paquete@2`, bloque `parcelas_franja`): por pieza, vía, valor, confianza y fracción de cada fuente (núcleo de Catastro, agrícola de SIGPAC) y coincidencia; por tramo, la marca; las procedencias de Catastro (con cita) y de SIGPAC, y un aviso fijo de medida por pieza con umbrales sin validar. No lleva geometría, usos SIGPAC, identificadores de recinto o de parcela ni número de parcelas. No cambia la confianza del candidato ni el orden de la cola. #467 deja solo la lectura; el paquete es de #468.
6. **La tabla de convergencia no se toca**: ni el código, ni el método (`convergencia_fuentes` v2), ni los textos de #198.
7. **Lectura perezosa y fallos.** Sin tramos con piezas `via` no se lee nada. Un fichero no válido o que no casa, una capa ausente, antigua o no válida, o un `DS_TIPO` desconocido hacen fallar el municipio con un motivo fijo (sin ids, nombres ni rutas). Un fichero de señal ausente no es un fallo: da `sin_cobertura`.

## Consecuencias

- La revisora ve en el backoffice dónde coinciden Catastro y SIGPAC sin que nada de SIGPAC salga del portátil del fundador.
- #446 recibe la sección pública hecha; solo la pone en los tramos a verificar que publica.
- Antes de generar paquetes con #468 hay que ejecutar en local `parcela-en-franja` y `ocupacion-franja` sobre los mismos datos de la capa de vías pecuarias. Si se regenera la capa, hay que repetirlos (si no, falla «no casa»).
- La señal sigue siendo amplia hasta que #444 calibre. La sección interna lo dice y la pública solo sale tras revisión humana.
- Cambiar un texto público exige un nuevo visto bueno del fundador y renovar la marca. Cambiar la regla de coincidencia o de mapeo sube `fuentes_parcelas_franja`.
- Límite: la lectura es por pieza entera. Una lectura por tramo (ventana sobre la franja) sería otra versión que recalcula con Catastro y SIGPAC (ADR 0087 §7).
- Límite conocido, resuelto con #477: la capa de Chinchón traía un `DS_TIPO` (`Colada-Abrevadero`) fuera de la tabla cerrada y `parcela-en-franja` fallaba en ese municipio. Entra como `via` (enmienda del ADR 0029); la lectura sigue fallando con «tipo desconocido» ante un valor realmente nuevo.

## Alternativas descartadas

- Fila nueva en la tabla de convergencia: cambia un texto validado y mezcla «trazado» con «parcela» (lo descartó el fundador).
- Mapeo geométrico por ventana del tramo: necesita recalcular con Catastro y SIGPAC al publicar, porque el núcleo no se guarda.
- Publicar la sección en indicios y candidatos: atribuiría al tramo lo medido en la pieza entera, sin revisión humana en el caso de los indicios.
- Texto público para «sin indicio»: no está aprobado y sería una afirmación.
- Combinar confianzas (suma o producto): no son probabilidades calibradas.
