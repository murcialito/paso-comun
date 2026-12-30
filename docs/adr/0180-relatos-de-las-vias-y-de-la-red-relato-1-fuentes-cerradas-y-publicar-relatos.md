# ADR 0180 — Relatos de las vías y de la red: formato relato@1, tabla cerrada de fuentes, marca por huella y publicar-relatos

- Estado: aceptado (implementado en la historia #1111)
- Fecha: 2026-12-29
- Historias: #1111 (hija A de #979, épica #1107)
- Extiende: ADR 0093/0100/0103 (dato público por vía), ADR 0106 (marca en curated/ por huella), ADR 0088 (BOE y BOPM en textos públicos), ADR 0060/0137 (BOCM solo cita)

## Contexto
El fundador pidió (2026-12-24 y 2026-12-29) narrar la historia de cada vía y de la red con la documentación
ya leída: clasificaciones, deslindes, el inventario de la Comunidad, el BOPM de 1913 y la cartografía del IGN.
Hasta ahora los textos públicos de una vía eran plantillas del dominio (tipo, anchura, estado jurídico).
Un relato es texto libre: hace falta decidir dónde vive, qué fuentes admite según su licencia, cómo se aprueba
y cómo llega al visor, sin LLM y sin backend.

## Decisión
1. Un fichero por relato en `curated/relatos/<clave>.json` (`relato@1`), con clave `red` o el id `vp-…` de
   `vias.json`. Se redacta y se revisa en el repo, en una PR que toca `curated/` y que fusiona el fundador.
   No hay backoffice de relatos.
2. Cada fragmento es `documentado` o `tradicion`, con un texto de hasta 600 caracteres y de 1 a 4 fuentes.
   Lo no localizado va en `no_localizado` (qué y canales consultados), y el visor lo enuncia con la frase
   fija «No localizado en las fuentes consultadas».
3. Las fuentes salen de una tabla cerrada de seis tipos (IDEM, BOE, BOCM, Biblioteca Digital de Madrid,
   inventario de la Comunidad e IGN), cada uno con su licencia literal, ya existente en el dominio, y su
   prefijo de URL. Del BOCM solo se usan datos de cita. Catastro, OSM, la bibliografía y las webs no entran.
4. Texto vetado: `BANNED_WORDS`, términos de titularidad, `PERSON_MARKERS`, referencias catastrales y la
   lista cerrada `RELATO_VETOED_TERMS` (el relato no trata de indicios ni de tramos por comprobar, ni
   acusa). Se casa por palabra entera, así que la lista lleva cada forma flexionada: los plurales de
   «finca», «parcela», «sociedad» y «polígono» (solo en los relatos; `PERSON_MARKERS` no cambia) y las
   formas de «ocupar», «usurpar», «invadir», «cortar», «vallar» y «cerrado al paso». No se vetan, por
   tener usos neutros, «corte», «corta», «valla» ni «cerrado» a secas. Los
   mensajes nunca repiten el valor. Los nombres de persona los vigila la revisión humana.
5. Hay una marca por relato en `curated/relatos/validaciones.json` (`validaciones_relatos@1`, con las
   mismas claves que ADR 0106), sobre la huella sha256 de una forma canónica de líneas. Sin marca vigente
   el relato no se publica, y eso no es un error.
6. `publicar-relatos` (sin red) escribe `site/datos/relatos.json` (`relatos@1`) y su procedencia, de forma
   determinista y todo o nada. Comprueba que cada clave de vía existe en `vias.json`. Es un fichero aparte
   de `vias.json`: `publicar-vias` depende de `data/raw` y de la pasada de publicación, y un relato solo
   cambia con `curated/relatos/`.
7. El visor lo carga al abrir la ficha de una vía o con `?relato=red`, y pinta «Su historia» solo con
   `textContent`, con enlaces https (hija B).

## Alternativas descartadas
- Campo `relato` en `vias.json`: ataría cada corrección de texto a `publicar-vias` y a `data/raw`, y la red
  no es una vía.
- Página de divulgación estática (ADR 0106) para el relato de la red: sin JS no lee el dato y duplicaría la
  marca. Se enlaza desde `vias-de-la-comarca` a `?relato=red`.
- Licencia como texto libre: dejaría pasar fuentes no publicables.
- Generar los relatos con un LLM al publicar: prohibido (CLAUDE.md). Se pueden redactar fuera de línea, pero
  se publican ya escritos y aprobados.

## Consecuencias
- Un tipo de fuente nuevo, o un término vetado nuevo, exige enmendar este ADR.
- Cada cambio de texto caduca su marca, y el relato desaparece del sitio hasta renovarla.
- `site/datos/relatos.json` no entra en `indice.json` ni en la pasada de publicación. Lo regenera la PR de
  contenido, y un test de invariante comprueba que coincide con `curated/relatos/`.

## Visor (historia #1112, enmienda de 2026-12-29)

- `relatos.json` se pide una sola vez, cuando la primera pantalla ya está cargada y sin que nada la
  espere (o antes, si se abre una ficha de vía o el panel de la red). Enmienda de #1122: el botón
  «La historia de la red» de la cabecera solo se ofrece si el fichero trae `red` (unos 5 KB
  comprimido). Si falla, no se reintenta en la sesión y no se muestra ningún mensaje.
- En la ficha, «Su historia» va al final, tras el estado jurídico y las acciones, con un atajo arriba.
  Las fuentes de cada fragmento van plegadas («Fuentes (n)»).
- `?relato=red` abre «La historia de la red» en el contenedor de la ficha; es independiente del
  municipio, va el último en el enlace y se quita al cerrar.
- La licencia de cada fuente se dice en llano por su tipo (`CONFIG.relatos.textos.licencias`); la
  literal se conserva en el dato y en su procedencia. Así, «uso interno» del BOCM, que es una nota del
  proyecto, no se lee como una condición para quien visita.
- Los textos fijos llevan marca por huella (`RELATOS_TEXTOS_VALIDACION`); sin marca no se pinta nada.
