# Páginas informativas del sitio (historia #602)

El fundador revisó esta propuesta el 2026-12-05 ([sus decisiones](https://github.com/murcialito/paso-comun/issues/602#issuecomment-7440327991), resumidas en la sección 11) y se construyó en la misma historia. Las decisiones técnicas están en el [ADR 0108](../adr/0108-paginas-informativas-navegacion-comun-plantilla-y-marca-de-sus-textos.md), que amplía el [ADR 0106](../adr/0106-paginas-de-divulgacion-estaticas-borrador-fuera-del-repo-marca-en-curated-y-huella-del-texto.md) (páginas estáticas de Divulgación).

Los textos de la sección 6 son **borradores de diseño**. Se quedan en `docs/diseno/`, que no se publica (decisión 10). El texto final de cada página solo entra en `site/` con la marca de validación del fundador (sección 7).

## 1. Qué falta hoy

| Visor, escritorio (Colmenar) | Visor, móvil (España) |
|---|---|
| ![](capturas/antes-602/visor-escritorio-claro.jpg) | ![](capturas/antes-602/visor-movil-claro.jpg) |

| Divulgación, índice (escritorio) | Divulgación, una página (móvil, oscuro) |
|---|---|
| ![](capturas/antes-602/divulgacion-escritorio-claro.jpg) | ![](capturas/antes-602/divulgacion-pagina-movil-oscuro.jpg) |

1. **No se sabe quién hay detrás.** El sitio solo dice «proyecto abierto y sin ánimo de lucro» y enlaza a GitHub desde el pie del panel, que en móvil está plegado. Para un ayuntamiento o un periodista, un repositorio de código no responde a «¿quién es esta gente?».
2. **No se explica cómo se llega a un indicio.** El mapa muestra «Indicios a verificar», la mayoría con confianza «alta», pero el método solo está en los ADR y en `REGISTRY.md`. Sin explicación, «confianza alta» se lee como «aquí hay algo seguro».
3. **No hay forma de contactar ni de colaborar.** No hay correo en el sitio, los avisos con foto están apagados (`AVISOS_ABIERTOS = false`) y el único canal es GitHub.
4. **La navegación no es común.** El visor solo enlaza «Divulgación», y en móvil ese enlace le quita sitio al buscador, que se queda en «Buscar mu». Divulgación tiene su propia cabecera («Volver al mapa · Índice») sin salida a otras secciones, y cada sección tiene un pie distinto.
5. **No hay ningún texto explicativo.** Las cinco páginas de Divulgación están «En preparación».
6. **El visor da un error de consola** al pedir `datos/kit/indice.json`, que no está publicado (decisión 11).

Lo que funciona y se reutiliza: la plantilla de Divulgación (medida de 70 caracteres, tema claro y oscuro, sin JavaScript y con una CSP estricta) y los tokens del sistema de diseño.

## 2. Principios

- **El mapa sigue siendo la portada.** Las páginas nuevas se abren desde un menú, y nada tapa el mapa.
- **Una sola navegación, igual en todas partes.** El visor, Divulgación y las páginas nuevas tienen los mismos destinos, en el mismo orden y con los mismos nombres.
- **Decir solo lo que existe hoy.** Lo que aún no existe (los avisos, los tramos a verificar publicados) se marca como «Próximamente» y no se describe como si funcionara.
- **Lenguaje llano y de indicio.** Frases cortas, sin la jerga de los ADR y sin ninguna palabra vetada (sección 7).
- **Páginas de texto ligeras.** HTML y CSS sin JavaScript, como Divulgación. Primero móvil (390 px), en tema claro y oscuro, y con nivel AA.

## 3. Mapa del sitio

```
/                    Mapa (visor)                         ← portada; solo cambia el menú
/divulgacion/        Divulgación (índice + 5 páginas)     ← existe; cambian su cabecera y su pie
/metodologia/        Cómo funciona                        ← nueva (decisión 1: la URL no cambia)
/colabora/           Colabora                             ← nueva
/quienes-somos/      Quiénes somos                        ← nueva
/contacto/           Contacto                             ← nueva
```

- Cada página tiene su carpeta con un `index.html`. Así las direcciones son cortas y fáciles de dictar (`pasocomun.org/contacto/`). Las rutas internas siguen siendo relativas (ADR 0053).
- **Orden del menú**: Mapa · Divulgación · Cómo funciona · Colabora · Quiénes somos · Contacto. Va de lo que se usa a quién lo hace.

## 4. Navegación

### 4.1 Cabecera común de las páginas de texto

Escritorio (≥ 900 px):

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ ◢ Paso Común        Mapa   Divulgación   Cómo funciona   Colabora   Quiénes somos   Contacto │
└─────────────────────────────────────────────────────────────────────────────────────────┘
                                         ▔▔▔▔▔▔▔▔▔▔▔ página actual: fondo suave + aria-current
```

Móvil (< 900 px): un botón «Menú» que funciona sin JavaScript (`<details>`).

```
┌──────────────────────────┐        ┌──────────────────────────┐
│ ◢ Paso Común    [≡ Menú] │        │ ◢ Paso Común    [✕ Menú] │
├──────────────────────────┤        ├──────────────────────────┤
│                          │        │ Mapa                     │  filas de 48 px,
│ Cómo funciona            │  ──►   │ Divulgación              │  separador fino
│ ...                      │        │ Cómo funciona          ▍ │  ▍ = página actual
│                          │        │ Colabora                 │
│                          │        │ Quiénes somos            │
│                          │        │ Contacto                 │
└──────────────────────────┘        └──────────────────────────┘
```

- El logo lleva al mapa (`alt="Paso Común · ir al mapa"`).
- La página actual lleva `aria-current="page"`. En las páginas de Divulgación, «Divulgación» lleva `aria-current="true"`.
- La lista va **dos veces** en el HTML: en línea para escritorio (`.pc-sitio-nav`) y dentro del `<details>` para móvil. Cada copia se oculta con `display: none` en el ancho que no le toca, así que el lector de pantalla solo lee una. Una sola lista no basta: un `<details>` cerrado no muestra su contenido y las páginas no llevan JavaScript para abrirlo en escritorio.
- En móvil, el menú abierto se superpone al contenido como una hoja bajo la cabecera, con sombra; no lo empuja. Así el botón no salta de sitio.

### 4.2 Visor: un botón «Menú» que no estorba al mapa

Escritorio: el botón va a la derecha de la fila del logo, en la tarjeta de control. Sustituye al enlace «Divulgación» que había bajo el buscador, así que la tarjeta ocupa una línea menos.

```
┌─────────────────────────────┐
│ ◢ Paso Común       [≡ Menú] │      ┌─────────────────────────┐
│ Señala indicios a verificar │      │ Divulgación             │
│ ┌─────────────────────────┐ │      │ Cómo funciona           │  ← tarjeta flotante bajo el botón;
│ │ 🔍 Buscar municipio     │ │      │ Colabora                │     se cierra con Esc, al pulsar
│ └─────────────────────────┘ │      │ Quiénes somos           │     fuera o al elegir una opción
│ Colmenar de Oreja           │      │ Contacto                │
│ CAPAS ...                   │      │ ─────────────────────── │
                                     │ Código y datos en GitHub│
                                     └─────────────────────────┘
```

Móvil: en la píldora superior, el botón ≡ (44 × 44 px, nombre accesible «Menú») sustituye a «Divulgación». El buscador vuelve a leerse entero. El menú baja como una tarjeta del ancho de la pantalla, por encima del aviso del mapa, que queda tapado solo mientras el menú está abierto.

- En el visor el menú no incluye «Mapa», porque ya se está en él.
- Abrir el menú no cambia el estado del mapa. Desde una página, el logo y «Mapa» abren el mapa en España; la flecha «atrás» del navegador vuelve al enlace que se tenía.
- Se usa el mismo `<details>` que en las páginas. `vista.js` añade el cierre con Esc (devolviendo el foco al botón) y al pulsar fuera. Elegir una opción ya cambia de página.

### 4.3 Pie común de las páginas de texto

```
──────────────────────────────────────────────────────────────
Paso Común · Asociación Paso Común (en constitución)
Herramienta abierta y sin ánimo de lucro. Señala indicios a verificar, nunca dictámenes.
Mapa · Divulgación · Cómo funciona · Colabora · Quiénes somos · Contacto
contacto@pasocomun.org · Código y datos en GitHub
Datos con licencia CC BY 4.0 · Código con licencia Apache 2.0
──────────────────────────────────────────────────────────────
```

El pie repite los enlaces para quien termina de leer una página larga en el móvil y no quiere volver arriba. El pie del panel del visor no cambia, porque ya tiene las licencias y el enlace a GitHub.

### 4.4 Divulgación

- Su cabecera propia («Volver al mapa · Índice») se sustituye por la común. «Índice» ya no hace falta, porque «Divulgación» en el menú lleva al índice.
- Se mantienen los enlaces de anterior y siguiente, el índice como única fuente del orden y los estados de página del ADR 0106 (§4 a §9). Solo cambia el §3 (navegación).

## 5. Plantilla de página

```
┌──────────────────────── cabecera común ───────────────────────┐
│   Cómo funciona                              ← h1             │
│   Cómo reúne Paso Común las fuentes y cómo   ← entradilla     │
│   llega a un indicio.                                         │
│   ┌ ▍ Indicios a verificar, nunca dictámenes. ┐ ← nota        │
│   ┌ En esta página ───────────────────────┐ ← páginas largas  │
│   │ En resumen · De dónde salen ...       │                   │
│   └───────────────────────────────────────┘                   │
│   ## De dónde salen los trazados             ← h2 con ancla   │
│   ┌ fuente ──────────────────────────────┐                    │
│   │ Vías pecuarias                       │  ← pc-fuente (<dl>) │
│   │ Qué aporta · Fecha · Licencia · Enlace│                   │
│   └──────────────────────────────────────┘                    │
│   ┌ tarjeta ─────────┐  ┌ tarjeta ──────────┐  ← Colabora     │
│   │ Título           │  │ Título            │                 │
│   │ [Próximamente]   │  │ Dos líneas        │                 │
│   │ Dos líneas       │  │ Escríbenos        │                 │
│   └──────────────────┘  └───────────────────┘                 │
└───────────────────────── pie común ───────────────────────────┘
```

Los componentes se documentan en `docs/design-system/README.md` y solo usan tokens. No hace falta ningún token nuevo.

| Componente | Uso | Accesibilidad |
|---|---|---|
| `pc-sitio-cabecera`, `pc-menu` | Cabecera y menú comunes (`pc-menu` también en el visor) | `<nav aria-label="Secciones del sitio">`; enlaces de `--tap` |
| `pc-pagina`, `pc-pagina__entradilla` | Cuerpo a unos 70 caracteres (`--pc-columna: 49rem`, el mismo ancho que el pie) y entradilla | Un solo `h1`; cada `h2` con `id` para el índice |
| `pc-en-esta-pagina` | Índice de la página (Cómo funciona) | `<nav aria-label="En esta página">` |
| `pc-nota` | Avisos («nunca dictámenes», «no es un deslinde») | Colores de nota (7,4:1); nunca rojo |
| `pc-tarjetas`, `pc-tarjeta` | Formas de colaborar | Una columna en móvil y dos en escritorio; título en `h3` |
| `pc-estado` | «Próximamente» (lo que está disponible no lleva etiqueta: con seis «Disponible» la página era ruido) | El estado se dice con texto; el color solo lo refuerza |
| `pc-fuente` | Ficha de cada fuente (`<dl>`) | Sin tablas anchas, para que no haya scroll horizontal a 390 px |
| `pc-correo` | Bloque grande con la dirección | Un `mailto:` cuyo texto es la propia dirección |
| `pc-sitio-pie` | Pie común | Texto de 14 px o más en `--color-muted` |

## 6. Las páginas (borradores)

### 6.1 Quiénes somos (`/quienes-somos/`)

> **Entradilla.** Paso Común es una herramienta abierta y sin ánimo de lucro para defender los caminos públicos y las vías pecuarias. La impulsa un conjunto de ciudadanos que está constituyendo la Asociación Paso Común.
>
> **Qué hacemos.** Reunimos en un mapa lo que dicen las fuentes públicas sobre los trazados que deberían ser de paso libre: vías pecuarias, caminos y cartografía antigua. Señalamos los tramos donde esas fuentes no coinciden o donde el trazado parece haberse perdido. Así, quien defiende un camino puede ir al ayuntamiento con indicios ordenados y sus fuentes, y no solo con sospechas.
>
> **Qué no hacemos.** No damos dictámenes: decidir si un camino es público y si está cortado corresponde a la administración y, llegado el caso, a un juez. No identificamos a personas: el mapa trata de trazados, no de quién posee cada finca. No emprendemos acciones legales: las acciones de defensa las llevan las asociaciones y las personas que usan la herramienta.
>
> **Principios.** Sin ánimo de lucro. Independencia. Transparencia. Indicios, nunca dictámenes. Revisión humana.
>
> **La asociación.** Está en constitución. Cuando esté inscrita publicaremos aquí su número de registro y su NIF, y cada año sus cuentas. Hasta entonces no aceptamos dinero.
>
> **Dónde trabajamos.** En Colmenar de Oreja y seis municipios vecinos. Antes de ampliar la zona, queremos que el método sea lo más preciso posible aquí.

### 6.2 Cómo funciona (`/metodologia/`)

Índice: En resumen · De dónde salen los trazados · Cómo se detecta un indicio · Qué significa la confianza · Tramos a verificar · Revisión humana · Cómo medimos si funciona · Límites · Datos abiertos.

- **Fuentes**, una ficha por cada una:
  - Vías pecuarias (IDEM), cartografía informativa;
  - camino actual (red del IGN), que muestra que hay camino, no que sea público;
  - ortofoto PNOA (2023, y vuelos antiguos desde 1956);
  - cartografía histórica (decisión 9): hoy aporta las imágenes de comparación de antes y de ahora, y su capa propia de trazados está **en preparación**;
  - capas de contexto;
  - Catastro, que solo se usa internamente y no se publica.
- **Indicio**: los tres tipos con sus etiquetas de la ficha (#16). Es un cálculo fijo, sin IA.
- **Confianza**: dice cuánto se separan las fuentes en relación con su precisión. No dice si un camino es público ni si está cortado.
- **Tramos a verificar**: se señalan con varias señales, los revisa una persona y solo se publican los aprobados. Hoy no hay ninguno publicado.
- **Medición** (decisión 7): el conjunto de validación se congeló el 26 de noviembre de 2026 y tiene 6 casos, 2 de ellos en la zona. Se explican sus límites (es pequeño, no mide todo lo que se señala y la lista de casos no se publica).
- **Límites**: la ortofoto de 2023, las vallas que no se ven, ningún inventario municipal publicado, la cartografía informativa y los falsos positivos.

### 6.3 Colabora (`/colabora/`)

Tarjetas:

| Tarjeta | Estado | Texto |
|---|---|---|
| Comprueba un tramo sobre el terreno | Disponible | Modo «Recorrer» del mapa; leer el aviso de respeto antes de salir |
| Envía un aviso sobre un tramo | Próximamente | Los avisos ciudadanos llegarán; hasta entonces, por correo con el enlace del tramo (decisión 4) |
| Ayuda a revisar | — | Mención genérica, sin detalles ni promesas (decisión 8) |
| Aporta casos documentados | Disponible | Mandar la fuente pública |
| Código y datos | Disponible | GitHub |
| Asociaciones y ayuntamientos | Disponible | Hablemos |

Va seguida de «Cómo se sostiene»: la colaboración es altruista y por ahora no se aceptan donaciones (ADR 0056). No se menciona ninguna regla sobre pagos: sonaba amenazante y solo tendría sentido si se fuera a pagar algo (fundador, 2026-12-05).

### 6.4 Contacto (`/contacto/`)

- Un bloque grande con `contacto@pasocomun.org`.
- **Sobre un tramo concreto**: abrir su ficha, pulsar «Copiar enlace» y pegarlo en el correo. Los avisos ciudadanos desde la ficha llegarán («Próximamente», decisión 4).
- **Fallos de la web y propuestas técnicas**: en GitHub, o por correo si no se tiene cuenta.
- **Asociaciones, ayuntamientos y prensa**: por correo.
- **Antes de escribir**: no mandar nombres de personas, datos de quién posee una finca ni referencias catastrales, y que en las fotos no se vean caras ni matrículas.
- **Tu correo** (decisión 5): «Usamos tu dirección solo para responderte; no la publicamos ni la cedemos.»

## 7. Textos: validación y palabras vetadas

- **Validación** (decisión 3). Se usa el mecanismo del ADR 0106 tal cual:
  - cada página lleva `<article data-pc-pagina="<slug>" data-pc-estado="contenido">`;
  - la huella es la de su forma canónica;
  - la marca va en `curated/paginas/validaciones.json` (`validaciones_paginas@1`), bajo la guardia de `curated/**`.

  El fundador aprueba cada texto en local con un comentario en #602. La marca lleva el enlace a ese comentario y la escribe él, no un agente. Hasta que exista, el test de marcas falla y su mensaje da la huella calculada.
- **Palabras vetadas** (decisión 2). Las páginas nuevas no usan ninguna palabra de `BANNED_WORDS`, ni siquiera para negarla. Un test pasa la lista por todo el texto visible y por los metadatos de las cuatro páginas. Tampoco usan «denuncia» (guía de marca).

## 8. Estados

| Situación | Qué se ve |
|---|---|
| Algo que aún no existe (avisos, tramos publicados, cuentas, NIF) | La etiqueta «Próximamente» o «cuando esté inscrita», sin fechas inventadas |
| Sin JavaScript | Todo funciona: las páginas no lo usan y el menú es un `<details>` |
| Sin cliente de correo | La dirección se ve como texto y se puede copiar |
| Página de Divulgación «En preparación» | Igual que hoy, con la cabecera y el pie comunes |
| Kit de campo sin publicar | El visor no lo pide (`CONFIG.kit.publicado = false`) y no hay error de consola (decisión 11) |

## 9. Técnica (detalle en el ADR 0108)

- **Ficheros nuevos.**
  - `site/{metodologia,colabora,quienes-somos,contacto}/index.html`.
  - `site/css/paginas.css`, con la plantilla común: cabecera, menú, pie, tipografía y los componentes de la sección 5.
  - `divulgacion.css` se queda solo con lo propio de su sección.
- **CSP.** Sin JavaScript ni paso de compilación, y con la CSP de Divulgación.
- **Navegación.** La cabecera y el pie van copiados en cada HTML. Un test comprueba que las once páginas y el menú del visor tienen los mismos destinos en el mismo orden, y que cada página marca la suya.
- **Visor.**
  - `<nav class="pc-secciones">` pasa a ser `<details class="pc-menu">`.
  - El cierre del menú lo hace `vista.js` (con DOM inyectado y test en `visor.test.mjs`).
  - El kit de campo solo se pide si `CONFIG.kit.publicado` está a verdadero. Un test exige que ese valor coincida con la existencia de `site/datos/kit/indice.json`.
- **Validación.** `tests/site/paginas.py` reutiliza el analizador de `tests/site/divulgacion.py`. Lleva sus propias páginas, su propio fichero de marcas y la lista blanca de enlaces externos (`https://` y el `mailto:` del proyecto).
- **Tests que cambian**, cada uno actualizado a lo que de verdad prueba:
  - #525: la navegación (ahora la común), la hoja de estilos (ahora las dos) y el enlace del visor (ahora en el menú);
  - #85 CA1: los enlaces relativos admitidos son los del menú.

## 10. Qué resuelve cada criterio

| Criterio | Dónde | Test |
|---|---|---|
| CA1 navegación común | §4 | `test_historia_602.py::test_ca1_*` |
| CA2 Quiénes somos | §6.1 | `::test_ca2_*` |
| CA3 Cómo funciona | §6.2 | `::test_ca3_*` |
| CA4 Colabora | §6.3 | `::test_ca4_*` |
| CA5 Contacto | §6.4 | `::test_ca5_*` |
| CA6 invariantes | §7, §9 | `::test_ca6_*` (incluye el kit, decisión 11) |
| CA7 accesibilidad, móvil y temas | §4, §5 | `::test_ca7_*` y las capturas |

## 11. Decisiones del fundador (2026-12-05)

1. El menú dice «Cómo funciona»; la URL sigue siendo `/metodologia/`.
2. Las páginas nuevas nunca usan palabras vetadas, ni siquiera en negativo, y el test pasa por todas.
3. Los textos se validan con huella y marca en `curated/`, como Divulgación. El fundador aprueba cada texto en local con un comentario en #602.
4. Para un tramo concreto, se escribe a `contacto@pasocomun.org` con el enlace de «Copiar enlace». Se menciona que los avisos ciudadanos llegarán («Próximamente»).
5. Privacidad del correo: solo la frase breve, sin nombrar a ningún responsable.
6. Equipo: se describe de forma genérica («un conjunto de ciudadanos»). No se dan cifras de fundadores, no se dice quién paga el dominio ni se explica cómo se desarrolla el software.
7. Se publican el tamaño del conjunto de validación (6 casos, 2 en la zona) y sus límites. La lista de casos no se publica.
8. La revisión por voluntarios se menciona en Colabora de forma genérica.
9. La cartografía histórica aporta hoy las imágenes de comparación; su capa propia está en preparación.
10. Los borradores se quedan en `docs/diseno/`.
11. El 404 de `datos/kit/indice.json` se arregla en esta historia.

## 12. Resultado

Capturas finales (Chromium sin interfaz, 1440 × 900 y 390 × 844, sin errores de consola ni peticiones fallidas; el 404 del kit ya no sale):

| | |
|---|---|
| ![Visor con el menú abierto, escritorio claro](capturas/602/visor-menu-escritorio-claro.png) | ![Visor con el menú abierto, móvil oscuro](capturas/602/visor-menu-movil-oscuro.png) |
| ![Cómo funciona, escritorio claro](capturas/602/como-funciona-escritorio-claro.png) | ![Colabora, escritorio oscuro](capturas/602/colabora-escritorio-oscuro.png) |
| ![Contacto, móvil claro](capturas/602/contacto-movil-claro.png) | ![Menú de una página, móvil claro](capturas/602/menu-pagina-movil-claro.png) |
| ![Quiénes somos, móvil oscuro](capturas/602/quienes-somos-movil-oscuro.png) | ![Página de Divulgación en preparación, móvil oscuro](capturas/602/divulgacion-pagina-movil-oscuro.png) |

Lo que cambiaron las dos pasadas visuales:

1. En el visor de escritorio, el botón «Menú» pisaba el lema. Ahora la fila del logo mide lo mismo que el botón y deja su hueco a la derecha.
2. Los `h3` de Contacto quedaban pegados al párrafo anterior. Las páginas cortas dejaban un hueco bajo el pie. Ahora el cuerpo es una columna flexible de alto mínimo de pantalla.
3. Seis etiquetas «Disponible» en Colabora eran ruido: solo queda «Próximamente».
4. El pie usaba `70ch` a tamaño pequeño y quedaba más estrecho que el texto. Ahora los dos comparten `--pc-columna`.

Las capturas de antes están en `capturas/antes-602/`; las finales, en `capturas/602/`.
