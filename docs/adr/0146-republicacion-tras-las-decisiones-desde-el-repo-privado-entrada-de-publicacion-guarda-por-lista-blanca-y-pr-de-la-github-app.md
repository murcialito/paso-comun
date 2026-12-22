# ADR 0146 — Republicación tras las decisiones desde el repo privado: entrada de publicación por municipio, guarda por lista blanca y PR de la GitHub App

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-17
- Historias: #823 (hijas A, B y C)
- Enmienda: ADR 0055 §4 (tercera excepción a «de lo derivado interno no se copia nada» y copia de una fuente pública), ADR 0122 §2 (reparto local/CI) y ADR 0127 §6 (la PR de decisiones ya no es el último paso manual)
- Relacionados: ADR 0048, 0129, 0131, 0145
- Enmendado por: ADR 0153 (#871, 2026-12-21) en §1 y §2: `subir-entrada-publicacion` escribe `huella_publicado@2`, que no cuenta las features de `discrepancias/<ine>.geojson`; `republicar-decisiones` acepta `@1` o `@2` mientras queden entradas antiguas, y la guarda admite que desaparezca un tramo solo con su rechazo vigente sobre la colección revisable del ensayo. El resumen pasa a `republicacion@2` (`retirados_por_revision`).

## Contexto
Tras fusionar las decisiones del backoffice hay que correr `publicar-candidatos` y `publicar-discrepancias` y abrir otra PR (#822, #829). Los dos leen derivados de la cadena de Catastro, que solo existen en el equipo donde se generó. El fundador decidió el 2026-12-17 que este paso no dependa de ningún equipo de desarrollo (opción B de #823). En #829 una capa derivada desactualizada cambió una `fecha_consulta` publicada: la automatización no puede publicar con derivados distintos de los ya publicados.

## Opciones
- Tarea programada en un portátil (opción A): coste 0 y sin piezas nuevas, pero depende de un equipo concreto. Descartada por el fundador.
- Workflow del privado que regenera los derivados: Catastro rechaza las IP de Actions (ADR 0122). Imposible.
- Workflow del privado que republica desde una copia de las entradas de publicación subida en la pasada local. **Elegida.**
- Imágenes históricas pedidas al IGN desde Actions: red y una dependencia más. Se suben al privado.

## Decisión
1. **Entrada de publicación.** En la pasada de publicación, la sesión local sube por municipio un `.tar.gz` reproducible, espejo de `data/derived/` con solo lo que leen los dos comandos, y su manifiesto `entrada_publicacion@1` con `huella_publicado@1` (huella de lo publicado sin lo que depende de las decisiones). Catálogo `publicacion_entradas`, destino `derived/publicacion_entrada/<ine>`. La caché `data/raw/ign_planimetrias` va aparte (`publicacion_historico`, destino `raw/ign_planimetrias`). Es paso obligatorio de la pasada, como `subir-cruces`; solo local.
2. **Comando `republicar-decisiones`.** Por municipio y en secuencia: comprueba la entrada, compara `huella_publicado` con `site/datos`, ensaya los dos comandos en un temporal con un reloj que lanza (salvo la fecha de procedencia de una cobertura histórica vacía, constante `1970-01-01` y que no llega a lo publicado) y escribe solo si el diff cae en la lista blanca: `revision`, `campo`, `informativo`, el aviso de imágenes entre sus dos textos aprobados, los bloques de revisión de la procedencia, altas y bajas de tramos a verificar (los que siguen, iguales salvo `revision`), el borrado de la capa de candidatos sin aprobados y las entradas del municipio en `indice.json`. Cualquier otra diferencia, y siempre una `fecha_consulta` o una procedencia de fuente, deja el municipio sin publicar.
3. **Workflow `republicar-decisiones` del privado** (plantilla en `docs/plantillas/paso-comun-datos/`). Se dispara tras cada «Exportar decisiones», con cada push de los catálogos de entradas y a mano. Una clave (commit y árboles de `curated/{candidatos,indicios,campo}` y `site/datos/…`, más los catálogos) evita repetir trabajo. Reparto de poderes: `clave` y `republicar` sin credenciales (salvo `github.token` del privado para sincronizar); `abrir-pr`, único con el token de la GitHub App de ADR 0127, sin checkout del público ni Python.
4. **La PR.** Una sola, rama `republicacion-decisiones`, solo `site/datos/**`, borrados solo de `candidatos/<ine>.geojson[.procedencia.json]`, cuerpo de texto fijo con recuentos tras una barrera. La fusiona el fundador.
5. **Credenciales:** ninguna nueva (la App y `github.token`). En el público, ninguna.
6. **Coste:** 0 €. Unos 420 min al mes de Actions del privado, dentro de lo incluido junto a ADR 0122 y 0127. El presupuesto sigue a 0 USD.

## Consecuencias
- Tras fusionar las decisiones, la republicación llega en una PR en 6 h como mucho, sin ningún equipo encendido. Cualquier persona con acceso al privado puede hacer la pasada local; el workflow no depende de quién.
- Si se olvida subir la entrada, o la PR de publicación local no está fusionada, ese municipio no se republica y el privado avisa.
- Las capas derivadas internas de los municipios publicados pasan a tener copia en el privado (solo fundador, `publicable: false`, sin titularidad).
- Un cambio de formato de un derivado hace fallar la republicación hasta la siguiente pasada local con subida.

## Decisiones a revisar con el fundador (no bloquean)
- Disparo tras «Exportar decisiones» (≤ 6 h) en vez de un sondeo propio, para no gastar minutos. Si hace falta menos latencia: sondeo cada 2-3 h (≈ +240 min al mes).

## No verificado
- Que Linux y macOS escriban los mismos bytes en los dos comandos (CA11, primera pasada real).

**Límite conocido.** Una primera aprobación (`before is None`, sin versión previa publicada de ese bloque) acepta cualquier procedencia: la lista blanca compara contra lo publicado y no hay nada con lo que comparar. Esa primera publicación la revisa el fundador en la PR.

## Enmienda (2026-12-21, historia #863): sondeo `schedule`

El workflow del privado añade un `schedule` de 4 sondeos al día (`41 3,9,15,21 * * *`) porque no se entera de la
fusión de la PR de decisiones (la exportación acaba antes). El sondeo compara solo las entradas (hashes de
`curated/candidatos`, `indicios`, `campo` y los dos catálogos), no el commit de `main` ni `site/datos`. Un sondeo
sin trabajo es un job `clave` (≈ 1 min; ≈ 120 min/mes), por encima del §coste anterior de «sin sondeo propio». No
cambia el reparto de poderes ni añade credenciales. Descartado por ahora el webhook de la GitHub App (credencial
nueva con poder de ejecución en el privado; ADR propio si el sondeo resulta caro).

## Enmienda 2026-12-21 (historia #844): ver ADR 0150
