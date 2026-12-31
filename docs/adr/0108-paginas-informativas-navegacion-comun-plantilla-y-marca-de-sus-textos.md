# ADR 0108 — Páginas informativas: navegación común, plantilla compartida y marca de sus textos

- Estado: aceptado
- Fecha: 2026-12-05
- Historia: #602
- Enmienda: ADR 0106 §3 (navegación de Divulgación) y el enlace suelto «Divulgación» del visor (#525)

El 0107 lo usa la PR abierta #578, así que este es el 0108.

## Contexto

El sitio tenía dos piezas sin nada en común: el visor (`index.html`, con un enlace suelto
«Divulgación» en la cabecera) y la sección de Divulgación, con su propia cabecera («Volver al mapa»,
«Índice»). La historia #602 añade cuatro páginas informativas (Quiénes somos, Cómo funciona,
Colabora, Contacto) y una navegación común que tiene que estar en todas las páginas, visor
incluido. Sus textos son públicos y, como todo texto público del proyecto, necesitan el visto bueno
del fundador con fecha, enlace y huella. Además, el visor pedía `datos/kit/indice.json` en cada
visita aunque el kit no estuviera publicado, y dejaba un 404 y un error en la consola.

El diseño está en `docs/diseno/paginas-informativas.md`.

## Decisión

1. **Rutas.** Una carpeta por página, con solo su `index.html`: `site/quienes-somos/`,
   `site/metodologia/`, `site/colabora/` y `site/contacto/`. La URL de «Cómo funciona» es
   `/metodologia/` (decisión del fundador: el menú dice «Cómo funciona»). Mismo régimen que
   Divulgación (ADR 0106 §2): HTML y CSS sin JavaScript, la misma CSP en un `<meta>`, sin recursos de
   terceros, cookies ni medición, sin formularios (`form-action 'none'`).
2. **Navegación común.** Seis entradas, siempre en este orden: Mapa, Divulgación, Cómo funciona,
   Colabora, Quiénes somos y Contacto.
   - **Páginas de texto** (Divulgación y las informativas): la lista va dos veces en la cabecera:
     en línea en escritorio (`.pc-sitio-nav`) y plegada en un `<details class="pc-menu">` en móvil
     (por debajo de 900 px). Cada copia se oculta con `display: none` en el ancho que no le toca,
     así que el lector de pantalla solo encuentra una. Hacen falta dos porque un `<details>` cerrado
     no muestra su contenido y no hay JavaScript para abrirlo en escritorio. `aria-current="page"`
     marca la página actual; en las subpáginas de Divulgación, `aria-current="true"` marca la sección.
   - **Pie común**: entidad («Asociación Paso Común (en constitución)»), lema, la misma lista,
     correo, GitHub y licencias.
   - **Visor**: un `<details id="menu" class="pc-menu">` con el botón «Menú» en la tarjeta de la
     cabecera. En móvil es un icono al final de la píldora. Lista: Divulgación, Cómo funciona,
     Colabora, Quiénes somos, Contacto y, separado, el repositorio. Sin «Mapa», porque ya se está en él.
     Funciona sin JavaScript. `app.js` y `vista.js` solo lo cierran con Escape (devolviendo el foco
     al botón) o al pulsar fuera. Sustituye al enlace suelto de #525.
   - **Divulgación** pierde «Volver al mapa» e «Índice» (ADR 0106 §3): ahora son «Mapa» y
     «Divulgación» de la navegación común. Se mantienen el índice como única fuente del orden y
     `rel="prev"`/`rel="next"`.
3. **Plantilla compartida.** `site/css/paginas.css` contiene:
   - el cuerpo, la columna de lectura (`--pc-columna: 49rem`, unos 70 caracteres) y la cabecera;
   - el menú y el pie;
   - el foco, el enlace para saltar al contenido y los movimientos reducidos;
   - los colores forzados;
   - los componentes de las informativas: `.pc-nota`, `.pc-en-esta-pagina`, `.pc-fuentes`,
     `.pc-tarjetas`, `.pc-estado--proximamente` y `.pc-correo`.

   `divulgacion.css` queda solo con lo propio de la sección. Todas las hojas usan solo tokens
   (`css/tokens.css`). No se reutiliza `estilo.css`, que fija la maqueta del mapa.
4. **Marca de los textos.** Es el mismo mecanismo que en el ADR 0106 §4–§8, con su propio fichero:
   - el fichero es `curated/paginas/validaciones.json`, con formato `validaciones_paginas@1` y,
     por slug, `fecha`, `comentario` (enlace a la aprobación del fundador en #602) y `sha256`;
   - el artículo de cada página es `<article data-pc-pagina="<slug>" data-pc-estado="contenido">`,
     y la huella es la forma canónica de `tests/site/divulgacion.py`;
   - las comprobaciones viven en `tests/site/paginas.py`, que reutiliza ese módulo;
   - el test de #602 falla si falta una marca o su huella no coincide, y da la huella calculada;
   - ningún agente escribe la marca: la añade el fundador o, cuando él lo pide en el chat, quien
     trabaja con él, y la PR pasa por la guardia de `curated/**`.
5. **Lenguaje.** Las páginas no usan ninguna palabra vetada, tampoco en negativo (decisión del
   fundador). El test las busca, igual que las referencias catastrales, en el texto visible, los
   `alt`, las etiquetas accesibles y los metadatos de todas las páginas de texto.
6. **Kit de campo.** `CONFIG.kit.publicado` indica si el kit está publicado. Cuando es falso, el
   controlador no pide el índice. Un test exige que el valor coincida con la existencia de
   `site/datos/kit/indice.json`: quien publique el kit lo enciende en el mismo cambio.

## Alternativas descartadas

- **Una sola lista de navegación con JavaScript** para abrirla o cerrarla según el ancho: las
  páginas de texto no llevan scripts (ADR 0106 §2), y una sola lista dentro de `<details>` no se ve
  cerrada en escritorio.
- **Barra de enlaces en el visor**: le quita alto al mapa en móvil y compite con el buscador.
- **Las páginas informativas dentro de `divulgacion/`**: mezclan explicar las vías pecuarias con
  explicar el proyecto, y alargan la secuencia anterior y siguiente.
- **Formulario de contacto**: necesita un backend (fuera de alcance, ADR 0021).
- **Capturar el 404 del kit con try/catch**: el navegador registra el fallo de red de todos modos.

## Consecuencias

- **Añadir una sección** obliga a cambiar `SECCIONES` en `tests/site/paginas.py`, el menú del
  visor y las tres listas de cada página de texto en el mismo cambio. El test de #602 señala
  cualquier página desalineada.
- **Cambiar el texto de una informativa** exige una marca nueva del fundador.
- **Las historias de contenido de Divulgación** heredan la cabecera y el pie comunes: al pasar una
  página a `contenido` se copia la plantilla de una vecina.

## Nota (2026-12-31, historia #1131)

La sección «Divulgación» pasa a llamarse «Conoce» y vive en `site/conoce/`. Las URL antiguas de `site/divulgacion/` quedan como redirecciones estáticas (`meta refresh` 0, `canonical`, `noindex` y enlace visible; clase `REDIRECCIONES` del ADR 0182 §5), porque GitHub Pages no admite reglas de servidor; no van en el sitemap. La marca por huella cubre ahora también la portada (clave `conoce`). «Cómo leer el mapa» deja de ser página: es un desplegable junto a la leyenda del visor, sin marca propia (texto del visor). Las imágenes de la portada son locales, con `.procedencia.json`.
