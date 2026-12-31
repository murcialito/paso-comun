# ADR 0183 — Metadatos del sitio generados desde los datos: sitemap, llms.txt y cabecera de la portada, con marca de la plantilla

- Estado: aceptado
- Fecha: 2026-12-31
- Historia: #1134 (épica #1136)
- Enmienda: diseño de #685 (la marca de `curated/descubribilidad/validaciones.json` cubre la plantilla, no el contenido) y ADR 0182, consecuencias (el sitemap deja de llevar una línea a mano por municipio)

## Contexto

`sitemap.xml`, `llms.txt`, el JSON-LD y las meta-descripciones de `site/index.html` se escribían a mano: «diez municipios», la lista de nombres y una línea por cada `/vias/<ine>/`. La marca del fundador (#685) era la huella del contenido, así que cada tanda de municipios nuevos (#961) obligaba a reescribirlos y a pedir otra aprobación. El ADR 0182 dejó el patrón para resolverlo: render puro, huella de la plantilla y test de sincronía.

## Decisión

1. **Comando `publicar-metadatos-sitio`.** Lee `site/datos/indice.json` y el árbol de `site/`, y escribe `site/sitemap.xml`, `site/llms.txt` y un bloque delimitado de `site/index.html`. Sin red, sin LLM, sin `data/` y sin fecha: dos pasadas dan los mismos bytes. Va en la tubería tras `publicar-pagina-vias` y no entra en `pasada-publicacion`. La lógica y el render son puros (`domain/site_metadata.py`).
2. **Propiedad parcial de `index.html`.** El comando solo es dueño de lo que hay entre `<!-- metadatos: inicio (lo genera publicar-metadatos-sitio; no editar a mano) -->` y `<!-- metadatos: fin -->`, dentro de `<head>`: `description`, `og:description` y el JSON-LD. Si el bloque falta, está repetido o está fuera de `<head>`, falla cerrado. El resto de la página sigue a mano y no cambia ni un byte. `sitemap.xml` y `llms.txt` son enteros del comando.
3. **Cobertura desde el índice.** El número va en letras hasta 99 y en cifras desde 100. Los nombres van por orden alfabético sin tildes. La frase «(todos) en la Comunidad de Madrid» solo sale si todos los INE empiezan por `28`; no se infiere otra comunidad. Un índice que falta, ilegible, vacío o con un municipio no válido hace fallar el comando sin escribir nada.
4. **Sitemap desde el árbol.** Lista cada `*.html` propio, sin `vendor/` ni las páginas `noindex` (las redirecciones del ADR 0182 §5).
5. **Sincronía, no generación al desplegar.** Los ficheros generados se versionan. Un test los regenera en memoria y exige los mismos bytes, y su mensaje dice qué comando lanzar. `scripts/construir_sitio.py` sigue solo comprobando (ADR 0182, alternativas).
6. **Marca de la plantilla.** `validaciones_descubribilidad@2` tiene una sola clave, `metadatos`, con la huella de los textos fijos (`TEXTS`, `compute_text_hash()`), fijada también en el dominio (`SITE_METADATA_TEXT_VALIDATION_HASH`). Un test exige que coincidan. Publicar municipios no la caduca; cambiar un texto fijo, sí.

## Alternativas descartadas

- **Marcadores en `site/` que `construir_sitio.py` sustituye al desplegar**: lo publicado no se ve en la PR, y la construcción pasaría a generar.
- **Generar el `<head>` entero de la portada**: el comando pisaría `title`, `canonical`, `og:image` e iconos, que no dependen de los datos.
- **Mantener la huella del contenido y renovarla en cada tanda**: es la fricción que se quiere quitar.
- **Encadenarlo dentro de `publicar-pagina-vias`**: acopla dos salidas con dueños distintos.

## Consecuencias

- Publicar un municipio nuevo ya no pide editar ni aprobar metadatos: basta con lanzar el comando en la PR, y si se olvida, CI falla.
- Cambiar un texto de los metadatos se hace en `TEXTS` y pide una marca nueva.
- La lección de #1083 («añadir municipios caduca la marca de `llms.txt` y del JSON-LD») deja de aplicar a estos ficheros. Sigue aplicando a `metodologia/` y `quienes-somos/` mientras escriban cobertura a mano.
