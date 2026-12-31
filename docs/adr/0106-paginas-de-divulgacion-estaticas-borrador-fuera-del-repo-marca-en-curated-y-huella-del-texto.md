# ADR 0106 — Páginas de divulgación estáticas: borrador fuera del repo, marca en curated/ y huella del texto

- Estado: aceptado
- Fecha: 2026-12-02
- Historia: #525 (feature #520, épica #518)
- Enmendado por: ADR 0108 (§3: la navegación de Divulgación y el enlace del visor pasan a la navegación común del sitio, historia #602)

El diseño de #525 lo reservaba como ADR 0096; ese número lo usa la PR abierta #496 (historia #415),
del 0097 al 0099 ya están en `main` y el 0100 lo usa la PR abierta #553. Se creó como 0101; al
fusionar `main` el 0101 ya era el de la revisión de los indicios de franja (#534) y el 0103 el del
estado jurídico en `vias.json`, y las PR abiertas #557, #559 y #574 traían el 0102, el 0104 y el
0105, así que es el 0106.

## Contexto

La épica #518 añade al sitio una sección de divulgación sobre las vías pecuarias (cinco páginas,
#520). Todo texto público del proyecto lleva el visto bueno del fundador con fecha, enlace y huella
(`TextValidation`, lección de #16), pero hasta ahora esos textos eran constantes del dominio o de
`site/config.js` que el código publica. Una página estática de texto largo no pasa por ningún
comando: el HTML de `site/` se despliega tal cual (`scripts/construir_sitio.py`, `desplegar.yml`).
Hacía falta decidir dónde vive el borrador, dónde va la marca y qué barrera impide que una página
sin visto bueno llegue al sitio, además de la plantilla común y el enlace desde el visor.

## Decisión

1. **Ubicación.** `site/divulgacion/index.html` y una página por tema `site/divulgacion/<slug>.html`
   (`que-es-una-via-pecuaria`, `historia`, `como-se-protegen`, `como-leer-el-mapa`,
   `vias-de-la-comarca`), con `divulgacion.css` propio y las imágenes en `site/divulgacion/img/`.
2. **Sin JavaScript.** Las páginas son HTML y CSS. Cada una lleva la CSP
   `default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'`
   en un `<meta>`. Sin recursos de terceros, sin cookies y sin medición (la sección no se cuenta).
   Claro y oscuro vienen de `tokens.css` por `prefers-color-scheme` (el logo oscuro, por un
   `<picture>` con `media`).
3. **Navegación.** Estructura fija: «Volver al mapa» (`../`), «Índice» (`./`) y
   `rel="prev"`/`rel="next"`, cuyo texto termina en el `<h1>` de la página destino. El orden es el
   del `<ol>` del índice, única fuente. El índice solo lleva el `<h1>` «Divulgación» y la lista.
   El visor enlaza el índice desde su cabecera (`<nav aria-label="Secciones">`, clase
   `pc-enlace-seccion`), porque el pie está dentro del panel plegado en móvil.
4. **Estados.** El `<article data-pc-pagina="<slug>" data-pc-estado="…">` de cada página es
   `en-preparacion` (solo el `<h1>` y el texto fijo «En preparación. Publicaremos esta página
   cuando su texto esté redactado y revisado.», exento de marca) o `contenido` (necesita marca).
   Ningún otro valor; un solo artículo marcado por página; nada de texto en `<main>` fuera de él ni
   comentarios HTML dentro.
5. **El borrador no entra en el repositorio.** Se redacta (fuera de línea, con ayuda de IA si se
   quiere) y se aprueba en la issue de su historia, con un comentario del fundador. La PR de
   contenido lleva a la vez la página y su marca.
6. **Marca.** `curated/divulgacion/validaciones.json` (`validaciones_divulgacion@1`): por slug,
   `fecha` (`AAAA-MM-DD`), `comentario` (enlace al comentario o la revisión de aprobación en
   `github.com/murcialito/paso-comun`) y `sha256`. Lista cerrada de claves en los dos niveles. Está
   bajo `curated/**`, así que `fusionar.yml` no fusiona la PR sin la review `APPROVED` del fundador
   sobre el último commit: el fundador comprueba ahí que la página es el texto que aprobó. Sin
   fichero no hay marcas.
7. **Huella.** El sha256 (UTF-8) de una forma canónica: `HTMLParser(convert_charrefs=True)`,
   cadenas en NFC; primera línea `TITULO|<title>`, segunda `DESCRIPCION|<description>` (espacios
   colapsados); dentro del artículo, el texto se acumula y se emite `T|<texto>` al abrir o cerrar
   `p, h1–h6, li, ol, ul, dl, dt, dd, blockquote, figure, figcaption, table, tr, th, td, section, br`
   o un `a`; `<a href="X">` emite `A|X`; `<img>` emite `I|<src>|<alt>|<sha256 de los bytes>`. Las
   líneas se unen con `\n`. No la cubren las clases, la sangría ni los envoltorios. Un cambio de
   texto, cita o imagen exige una marca nueva.
8. **Barreras.** Un módulo de tests (`tests/site/divulgacion.py`, usado por el test de #525 y por
   los de cada historia de contenido) hace fallar CI si una página `contenido` no tiene marca o su
   huella no coincide, si una «En preparación» trae algo más que el texto fijo, o si una marca está
   huérfana o mal formada. Los mensajes nombran la página y el campo, nunca el texto ni el valor;
   dan la huella calculada para copiarla tras comprobar el texto. No se añade barrera en
   `construir_sitio.py`: tendría que leer `curated/` fuera de su origen o cambiar el workflow, y
   solo el fundador empuja a `main` directamente.
9. **Imágenes.** Solo PNG o WebP en `img/` (JPG lo prohíbe #85; SVG puede llevar script), cada una
   con `<nombre>.procedencia.json` (`fuente`, `url`, `fecha_descarga`, `licencia`, `atribucion`,
   `redistribucion: "publicable"`) y, en la página, en un `<figure>` cuyo `<figcaption>` lleva la
   atribución literal y con `alt` no vacío.

## Alternativas descartadas

- Borrador en `site/` con el test como única barrera: la PR nacería en rojo por diseño y Fusionar la
  devolvería al agente con `cambios-pedidos` en bucle.
- Borrador en `docs/` y una segunda PR para pasarlo a `site/`: dos PR por página sin más garantía.
- Marca dentro del propio HTML: no pasaría por la guardia de `curated/**`.
- Huella del HTML en bruto: cualquier ajuste de diseño obligaría a revalidar.
- Reutilizar `estilo.css`: fija `body { overflow: hidden }` y la maqueta del mapa.

## Consecuencias

- Las historias de contenido siguen este orden: refinado con el borrador y sus fuentes primarias en
  la issue → `estado:necesita-fundador` → aprobación del fundador en un comentario → desarrollo
  (página, marca con el enlace a ese comentario y huella calculada por el test) → PR que pasa por la
  guardia de `curated/**`.
- La primera historia de contenido crea `curated/divulgacion/validaciones.json` y trae la pregunta de
  la licencia de los textos (hasta entonces el pie no declara ninguna).
- La sección no se mide. Si algún día se quiere medir, hace falta otra decisión (ADR 0095).
- Añadir una página es cambiar `PAGINAS`, el índice y la navegación de sus vecinas en el mismo commit.
- Enmienda (ADR 0182, historia #1132): `vias-de-la-comarca` deja de ser una página de contenido y queda como redirección estática a `/vias/` («Las vías», generada desde los datos).
