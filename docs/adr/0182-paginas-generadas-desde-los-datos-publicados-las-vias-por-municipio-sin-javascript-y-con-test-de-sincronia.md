# ADR 0182 — Páginas generadas desde los datos publicados: «Las vías» por municipio, sin JavaScript y con test de sincronía

- Estado: aceptado
- Fecha: 2026-12-31
- Historia: #1132 (épica #1136)
- Enmienda: ADR 0106 §1 (la página `vias-de-la-comarca` pasa a ser una redirección a `/vias/`) y ADR 0108 §4 (marca de textos fijos de una página generada)

## Contexto

`divulgacion/vias-de-la-comarca.html` se escribía a mano: copiaba el estado jurídico y la anchura de `vias.json`, se centraba en un municipio y había que reescribirla y volver a aprobarla con cada tanda de municipios nuevos (#961). La historia #1132 pide una lista de las vías por municipio que salga de los datos ya publicados (`vias.json`, `indice.json`, `relatos.json`). El refinado proponía un módulo ES que leyera los JSON en el navegador, con CSP propia. Eso supondría la primera página de texto con scripts, contra el ADR 0106 §2 y el ADR 0108 §1.

## Decisión

1. **Páginas estáticas generadas.** El comando `publicar-pagina-vias` escribe `site/vias/index.html` y una página por municipio con vías, `site/vias/<ine>/index.html`. Lee solo `site/datos/` y escribe solo `site/vias/`, del que es dueño exclusivo. Sustituye el directorio de forma atómica (directorio hermano temporal y dos renombrados) y falla cerrado ante cualquier incoherencia: fichero que falta o no se lee, municipio fuera de `indice.json`, destacada sin vía o sin relato, vía sin trozo no astilla en un municipio suyo, nombre con palabra vetada o con forma de referencia catastral, id con una forma que el enlace del visor no admite, o marca de los textos fijos que no es la vigente. No usa red, LLM ni `data/`. La lógica (`domain/trail_listing.py`) y el render (`domain/trail_listing_page.py`) son puros, y el render escapa todos los datos con `html.escape`.
2. **Sin JavaScript.** Mismo régimen que las páginas de texto (CSP fija del ADR 0106, sin scripts). Para elegir municipio se usa una página por municipio enlazada desde `/vias/`. Dentro de cada una, la lista va por orden alfabético (clave sin tildes y en minúsculas, independiente de la configuración regional; a igualdad, el id). No hay buscador por nombre entre municipios: con 8 municipios y 22 vías como mucho no compensa una excepción a la regla. Si hiciera falta, sería otra decisión.
3. **Sincronía.** Las páginas generadas se versionan. Un test (`tests/site/vias.py`, `problemas_sincronia`) regenera las páginas en memoria desde `site/datos/` y exige los mismos ficheros y bytes que hay en `site/vias/`. Su mensaje dice qué comando ejecutar. Por eso no se generan al desplegar: lo que se publica es lo que se revisó en la PR.
4. **Marca de los textos fijos.** La huella cubre solo los textos fijos del dominio (`TEXTS` y `compute_text_hash()`), no los datos ni la cabecera y el pie comunes. Va en `curated/paginas/validaciones.json` con la clave `vias`, y se fija también en el dominio (`TRAIL_LISTING_TEXT_VALIDATION_HASH`) para que el comando no lea `curated/`. Un test exige que las dos coincidan. Publicar datos nuevos no invalida la marca; cambiar un texto fijo, sí.
5. **Redirecciones estáticas.** Una URL retirada queda como página de redirección (`meta refresh` inmediato, `canonical` al destino, `noindex`, la CSP fija y un enlace visible con el título del destino), en una clase aparte del comprobador de páginas (`REDIRECCIONES` y `problemas_redirecciones` en `tests/site/divulgacion.py`) que exige la forma fija exacta y que el destino exista. No va en el sitemap ni lleva marca. La primera es `divulgacion/vias-de-la-comarca.html` → `../vias/`.
6. **Secuencia de Divulgación.** `/vias/` cuelga de Divulgación («Divulgación» marcada con `aria-current="true"`). El índice de Divulgación y el «Siguiente» de «Cómo leer el mapa» llevan a `../vias/`, y `/vias/` lleva un «Anterior» a «Cómo leer el mapa». El comprobador de la secuencia admite vecinos fuera de `divulgacion/` con `SECUENCIA_FUERA` (rótulo = el `<h1>` de la página de destino); así no hizo falta dejar `como-leer-el-mapa` como última.

## Alternativas descartadas

- Módulo ES que lee los JSON en el navegador: necesita una excepción a las páginas sin scripts, deja la página vacía sin JavaScript o si falla una descarga, y se indexa peor.
- Generar al desplegar en `construir_sitio.py`: el HTML publicado no se vería en ninguna PR, y el script de construcción pasaría de comprobar a generar.
- Una sola página con todas las vías y anclas por municipio: crece con cada tanda.
- Encadenar la generación dentro de `publicar-vias` y `publicar-relatos`: acopla comandos de datos con HTML, y sus tests escribirían en `site/vias/` real si no pasan la ruta.

## Consecuencias

- La tubería de publicación termina con `publicar-pagina-vias` tras `publicar-vias` y `publicar-relatos`. Si se olvida, la PR no pasa CI.
- `sitemap.xml` lista `/vias/` y cada `/vias/<ine>/`: un municipio nuevo con vías exige añadir su línea (lo pide el test de cobertura del sitemap) hasta que #1134 genere los metadatos. **Enmienda (ADR 0183):** desde #1134 el sitemap lo genera `publicar-metadatos-sitio`; ya no se escribe ninguna línea a mano.
- La cabecera, la navegación y el pie de `/vias/` son constantes del dominio. Un cambio del menú común (#1131) las cambia y regenera, y los tests de navegación común lo exigen.
- El patrón (render puro, huella de la plantilla y test de sincronía) sirve para otras páginas o metadatos que salgan de los datos (#1134).
