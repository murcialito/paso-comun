# ADR 0112: Catálogo curado de citas de archivo de PARES: solo cita, formato `catalogo_archivo@1` y fichas multimunicipio

Fecha: 2026-12-05 · Estado: aceptado · Historia #623 (verificación #590)

## Contexto
La verificación #590 encontró en PARES 59 fichas de archivo sobre el territorio de los 7
municipios del piloto: expedientes de vías pecuarias y ejecutorias de la Mesta (AHN), pleitos
de la Real Chancillería de Valladolid y las Respuestas Generales del Catastro de Ensenada (AGS).
Son útiles para el dossier y la divulgación (#527, #530) y para saber qué pedir (#531), pero:
las condiciones de PARES permiten reutilizar la información citando la fuente («Origen de los
datos: Ministerio de Cultura»; FAQ 9 con fórmula de cita obligatoria), y la reproducción de
imágenes depende de que cada unidad sea de dominio público, cosa que la fuente no dice y que
decide el fundador; los títulos de muchas fichas llevan nombres de personas, sociedades y lugares
concretos; Ensenada no tiene URL persistente por localidad; una misma ficha afecta a varios
municipios y una misma ejecutoria consta en dos fondos.

## Decisión
1. **Solo cita.** El sistema guarda y compone citas: archivo, signatura, URL persistente de la
   ficha y fecha de consulta, con la fórmula del portal
   `MINISTERIO DE CULTURA, <nombre completo del archivo>, <signatura>. Disponible en: <URL> [consulta: dd/mm/aaaa]`.
   Nunca imágenes, transcripciones, títulos ni descripciones de las fichas. No hay adapter de red
   a PARES: la entrada es humana.
2. **Entrada curada por municipio**: `curated/archivo/<ine>/pares.json`, formato cerrado
   `catalogo_archivo@1`, bajo la guardia de `curated/**` (la edita una persona en una PR que
   aprueba el fundador; ningún agente escribe ahí). Sin fichero = «sin catálogo», no es fallo.
3. **Lista blanca y valores cerrados.** Claves exactas; `fondo` ∈ {mesta, chancilleria, ensenada}
   con su archivo fijo (AHN, ARCHV, AGS); `tema` de una lista cerrada de ocho (sustituye al título);
   `observaciones` de una lista cerrada de tres (`ficha_contradictoria`, `misma_unidad_en_otro_fondo`,
   `sin_cotejar`); `signatura` con forma cerrada por fondo (`SIGNATURE_PATTERNS`); URL exacta
   (`…/ParesBusquedas20/catalogo/description/<id_ficha>` o, en Ensenada, el micrositio con el número
   de `localidad`); fecha del documento como texto (`AAAA`, `AAAA-MM`, `AAAA-MM-DD`, `AAAA-AAAA`,
   `sin_fecha`). Barrera sobre toda cadena: referencia catastral, localizador, DNI/NIE/NIF, correo,
   sociedad. Lector con stdlib `json`, todo o nada, mensajes con posición y campo, nunca valores ni
   nombres de claves desconocidas. La licencia es una constante (`PARES_LICENCE`) que el fichero repite.
4. **La signatura del ARCHV puede llevar la escribanía** (`PL CIVILES,<escribanía> (F),CAJA n,m`):
   es el nombre del escribano que forma parte de la signatura oficial, no un propietario. Se admite
   solo con esa forma cerrada. Mostrarla en un texto público lo decide el fundador al aprobar los
   textos del consumidor.
5. **Fichas multimunicipio**: se repiten en el fichero de cada municipio afectado, con la lista
   `municipios` (ordenada, del ámbito, con el propio); deben coincidir entre ficheros (salvo
   `consultado` y `observaciones`), y el comando lo comprueba. Una misma ejecutoria en dos fondos
   son dos entradas, marcables con `misma_unidad_en_otro_fondo`.
6. **Ensenada** se cita por la signatura AGS en rango de imágenes y la localidad del micrositio,
   con tema `respuestas_generales` obligatorio. Las Respuestas del campo de Madrid (AHN, libro
   7463 bis) quedan fuera hasta que una historia las verifique (añadirlas exige enmendar este ADR).
7. **Sin consumidor público en esta historia.** El port `ArchiveCatalogSource` lo leerán #527, #530
   y, si procede, el dossier, cada uno con sus textos aprobados por el fundador. Un test de datos
   ata el catálogo real a la tabla verificada de `REGISTRY.md`: una ficha nueva exige antes
   verificarla y anotarla allí.

## Consecuencias
- Coste cero y ningún proveedor nuevo con coste: PARES se cita, no se consulta en línea.
- El catálogo no puede describir qué dice cada documento; para eso hace falta leerlo (#531) y,
  para reproducir, la decisión del fundador sobre su dominio público.
- Añadir un fondo, un tema, una observación o una forma de signatura es cambiar una tabla cerrada
  del dominio y enmendar este ADR; un `@2` si cambia la forma del fichero.
- Las fichas compartidas se mantienen a mano en varios ficheros; la comprobación de coherencia lo
  hace seguro, a cambio de repetir datos.

## Notas de implementación (historia #623)
- Dominio `domain/archive_citation.py` (`ArchiveCitation`, `ArchiveCatalog`, `format_archive_citation`,
  `shared_citation_problems`), port `ports/archive_catalog_source.py`, caso de uso
  `application/archive_catalog.py`, lector `adapters/curated_archive/files.py` y comando
  `catalogo-archivo` (solo imprime; sin red, LLM ni escritura).
- Un código del ámbito que no es INE válido o está fuera del ámbito falla solo ese municipio
  («fuera del ámbito»); el lote sigue.
