# ADR 0166 — Ámbito por tandas: una tabla en el dominio, tandas en preparación o publicadas y guarda en los comandos que publican o curan

- Estado: aceptada
- Fecha: 2026-12-24
- Historia: #963, hija A de #961 (y #961, el primer lote). Amplía el ADR 0021 (ámbito del primer hito) y la enmienda del ADR 0048 §7 de #511 (tabla de códigos de Catastro).

- Nota: Ampliado por el ADR 0168 (fase `revision`): una tercera fase de tanda, `revision`, lleva sus paquetes de indicios al despliegue del backoffice sin publicar ni curar (historia #988). El §2 («dos estados») y el §5 («interno o publica o cura») se leen con ella: `revision` se trata como `preparacion` para todo lo que publica o cura, y `armar-backoffice`, `preparar-despliegue-backoffice` y `revision-tanda` forman una tercera clase, `REVIEW_DEPLOYMENT_COMMANDS`.

## Contexto
El ámbito del primer hito eran 7 municipios cableados: `HITO_MUNICIPALITY_CODES` en `domain/municipality.py`, `AMBITO_HITO_INE` en el CLI (45 comandos con `--ambito`) y `CADASTRE_MUNICIPALITIES`, que exigía el mismo conjunto. El fundador decidió el 2026-12-24 (#961) ampliar por tandas pequeñas y ajustar el método en cada una. El primer lote (Ciempozuelos, Titulcia y Morata de Tajuña) se prepara sin publicar. Ese conjunto tenía dos papeles mezclados: qué municipios se calculan y qué municipios se publican o se curan. Ampliarlo sin más habría publicado el lote por 15 sitios a la vez.

## Decisión
1. **Una tabla.** `domain/scope.py` guarda `SCOPE_BATCHES` (tandas: id, estado, fecha y dónde consta la decisión) y `SCOPE_MUNICIPALITIES` (por municipio: tanda, INE, código y nombre de Catastro, nombre del límite del IGN, estado del código y procedencia). Añadir un municipio es añadir una entrada; añadir una tanda, una entrada en `SCOPE_BATCHES`. Las invariantes se comprueban al importar.
2. **Dos estados de tanda.** `preparacion`: solo tubería interna en `data/derived/`. `publicada`: entra en lo publicado y en `curated/`. El piloto es `publicada`. Pasar una tanda a `publicada` es una historia propia, con la revisión de su lote hecha, en una PR que fusiona el fundador.
3. **Derivación.** `HITO_MUNICIPALITY_CODES`, `AMBITO_HITO_INE` y `CADASTRE_MUNICIPALITIES` son las tandas publicadas (mismo valor y orden que antes). `SCOPE_MUNICIPALITY_CODES` son todas. Las búsquedas por INE o por código de Catastro miran todas las tandas. `verified_municipality_names()`, y con ella la guarda de publicación de candidatos, mira solo las publicadas.
4. **Regla de pertenencia.** Lo que construye una capa o un informe interno desde fuentes públicas usa todas las tandas. Lo que valida `curated/` o itera para publicar usa solo las publicadas.
5. **CLI.** `--ambito` sigue siendo el ámbito publicado. Los comandos internos ganan `--tanda <id>` (repetible). Cada subcomando está clasificado como interno o como «publica o cura» (escribe en `site/`, `curated/`, el repo privado o el despliegue del backoffice), y un test exige la clasificación. Los segundos no tienen `--tanda` y salen con 2 si reciben un municipio de una tanda en preparación.
6. **Límites del IGN.** La caja de búsqueda del WFS no cambia: su respuesta ya trae el primer lote. Una tanda fuera de ella fallará con «municipio no encontrado» hasta que otra decisión la amplíe.
7. **Lote preparado.** Una tanda en preparación está preparada cuando, para cada municipio: su código de Catastro está `verificado` con la comprobación local de #511; se han generado en local las capas y los informes internos de la tubería del piloto hasta `candidatos-corte` y la serie de vuelos de los indicios; y `resumen-tanda` (hija B de #961) ha escrito su resumen de fuentes y carga de revisión, recogido en `docs/informes/`. Nada del lote está en `site/`, `curated/` ni el repo privado.

## Alternativas descartadas
- **Ampliar el literal de `HITO_MUNICIPALITY_CODES`**: publica el lote por todos los sitios que lo usan para publicar o validar `curated/`, contra la decisión de no publicar en #961.
- **Tabla en un JSON de `curated/` o de `data/`**: el dominio no hace I/O y perdería las invariantes al importar. `curated/` no debe tener nada de un lote en preparación, y `data/` está fuera de git, así que no es reproducible.
- **Una lista por comando o por módulo**: es el cableado que había, multiplicado por cada tanda.
- **Una tercera fase `revision` ahora**: aún no hay revisión del lote. La añadirá la historia que lleve el lote al backoffice, y decidirá entonces qué validaciones de `curated/` la aceptan.

## Consecuencias
- Añadir municipios ya no toca código salvo la tabla. Los tests del piloto no cambian.
- Los municipios en preparación comparten los directorios de `data/derived/` con el piloto (`<dir>/<ine>.*`). Los comandos que publican iteran solo el ámbito publicado o rechazan los municipios en preparación.
- Riesgo residual: un comando nuevo mal clasificado como interno podría escribir fuera de `data/derived/`. El test de clasificación obliga a decidir, pero no comprueba qué escribe el comando.
- Ampliar la caja del IGN cambiaría la URL de procedencia de las capas publicadas: pide su propia decisión.
- Sin dependencias, sin proveedor nuevo, sin red y sin coste.
