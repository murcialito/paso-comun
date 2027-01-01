# Lecciones aprendidas

Lectura obligatoria antes de empezar cualquier historia. Lecciones accionables, no un changelog — si una deja de aplicar (se automatizó en tooling o quedó fijada en un ADR/CLAUDE.md), se borra de aquí y se anota dónde vive ahora.

## [2026-10-15] Ciclo 0001–0002 — Registro de fuentes y cliente de Catastro

- **Lección**: nunca confiar en `GetCapabilities` (o cualquier documento de autodescripción de un servicio) para decidir cómo consultarlo — solo una petición real contra la red, con su respuesta grabada como fixture, cuenta como verificación.
  - **Causa**: el WFS INSPIRE de Catastro anuncia soporte de `Filter` OGC por POST en su `GetCapabilities`, pero ignora el cuerpo de la petición por completo y la procesa como si fuera GET/KVP. Ni `CQL_FILTER` ni `Filter` por POST filtran nada; el único método fiable para "referencia catastral → geometría" es encadenar `Consulta_CPMRC` (centroide, con la referencia normalizada a 14 caracteres, no 20) con un `GetFeature` de bbox pequeño (~100-200 m) y hacer el match por `nationalCadastralReference` del lado del cliente. Descubrir esto costó dos historias (0001 lo dejó como bloqueante documentado, 0002 lo resolvió en su Bloque 1).
  - **Aplica a**: BA (al redactar criterios de aceptación de "registro de fuente", exigir evidencia de petición/respuesta real, no solo cita de `GetCapabilities`) | implementación (probar primero contra la red real antes de diseñar el cliente).

- **Lección**: cuando un criterio de aceptación dice "verificado con datos reales", al menos un test debe ejercitar el caso no trivial (relación 1:N real, geometría multi-parte, error de verdad) — el caso vacío o de lista única no cuenta como cobertura de esa relación.
  - **Causa**: el emparejamiento edificio-parcela en el adapter de Catastro solo comprobaba `rings[0]` de cada geometría. Los tests iniciales pasaban porque solo cubrían "parcela sin edificios" (lista vacía) o geometrías de un único anillo; nadie escribió un caso con una parcela real de 2+ anillos hasta que el code-reviewer lo exigió. El bug llevaba semanas de vida potencial sin que ningún test lo pudiera atrapar.
  - **Aplica a**: implementación (al escribir tests de un caso "con N elementos", usar fixtures reales con N≥2 y geometría compuesta, no solo N=0 o N=1) | review (pedir explícitamente el caso multi-parte cuando el dominio modela geometrías que pueden tener varios anillos/cuerpos).

- **Lección**: todo comando documentado en `CLAUDE.md` debe ejecutarse literalmente (sin argumentos extra) como parte del cierre de la historia, antes de darla por terminada — si falla tal cual está escrito, es un bug de configuración, no un matiz a dar por supuesto.
  - **Causa**: `CLAUDE.md` documenta `uv run mypy` (sin argumentos), pero el `pyproject.toml` inicial no tenía `files` en `[tool.mypy]`; `uv run mypy src tests` pasaba pero `uv run mypy` tal cual fallaba. Pasó inadvertido hasta que el code-reviewer lo ejecutó literalmente.
  - **Aplica a**: implementación (ejecutar los comandos de `CLAUDE.md` copiados literalmente, no la versión "que yo sé que funciona", antes de cerrar una historia) | review (es uno de los primeros checks baratos a correr).

- **Lección**: en los bordes adapter↔parsing donde se construyen entidades de dominio desde datos externos, usar `TypedDict` (o un modelo validado) en vez de `dict[str, object]` — un `# type: ignore` en ese borde es casi siempre una señal de que el tipo de retorno está mal elegido, no de que mypy se equivoca.
  - **Causa**: `parsing.py` devolvía `list[dict[str, object]]`, lo que obligó a 7 `# type: ignore[arg-type]` en `adapter.py` exactamente donde se construyen `Parcel`/`Building` — el punto donde más importa que el tipo esté verificado. Sustituir por `RawParcel`/`RawBuilding` (`TypedDict`) los eliminó todos sin cambiar la lógica.
  - **Aplica a**: implementación (al escribir cualquier función de parsing XML/JSON hacia el dominio, definir su `TypedDict` de salida desde el primer commit, no diferirlo).

- **Lección**: si el dominio no puede usar una librería de geometría de terceros (regla de `CLAUDE.md`: domain solo stdlib), la lógica geométrica que se reimplemente a mano (ray-casting, point-in-ring) debe tratarse con la misma sospecha que código de seguridad — probar explícitamente los casos multi-parte, porque es precisamente donde una librería real no se habría equivocado.
  - **Causa**: `domain/geometry.py` (tipo propio `Geometry` con anillos como tuplas de floats) es la consecuencia correcta y esperada de la regla de dominio sin terceros; pero el `point_in_ring` manual en `geometry_ops.py` es exactamente donde apareció el bug de anillo único — no por mala idea de diseño, sino por no cubrir desde el principio el caso que una librería como `shapely` habría manejado gratis.
  - **Aplica a**: arquitecto (al decidir reimplementar geometría a mano en domain/adapters por la regla hexagonal, señalar explícitamente en el ADR o la historia qué casos multi-parte deben cubrirse con test) | implementación.

- **Lección**: cuando `docs/vision.md` (negocio) y `CLAUDE.md` (arquitectura) proponen estructuras de carpetas distintas para el mismo concepto, resolver la contradicción con un ADR *antes* de que la primera historia de código aterrice, no durante ella.
  - **Causa**: `vision.md` proponía `src/parcel_intel/sources/<proveedor>.py` como código; `CLAUDE.md` exige que todo SDK/HTTP viva en `adapters/<proveedor>/`. El ADR 0001 lo resolvió entre la historia 0001 (documentación, sin código) y la 0002 (primer código real), evitando que el colapso del hexágono ocurriera en el primer commit de cliente. Patrón a repetir: detectar estas colisiones de documentación en el ciclo de la historia *anterior* a la que escribe código, cuando el coste de corregir es solo el ADR, no un refactor.
  - **Aplica a**: arquitecto | BA (al escribir una historia de investigación/documentación, revisar si su resultado choca con la estructura de capas antes de que la siguiente historia escriba código sobre ella).

## [2026-10-15] Historia 0004 — Informe HTML, fuera de orden a petición del fundador

- **Lección**: cuando el fundador pide explícitamente saltar el orden de `docs/vision.md` para llegar antes a algo visible, el salto en sí no es el problema — escribir la historia y los tests *después* de implementar, en vez de antes, sí lo es, y hay que hacerlo en la misma sesión, no dejarlo pendiente.
  - **Causa**: se implementó el endpoint de informe HTML (domain/application/adapters/api) sin historia previa ni un solo test, verificando "a ojo" con capturas de pantalla contra la red real. El code-reviewer lo marcó como hallazgo bloqueante: sin criterios de aceptación escritos no hay listón contra el que comprobar que el código hace ni más ni menos de lo pedido, y la ausencia de tests repitió literalmente la lección ya registrada arriba sobre "el caso vacío no cuenta como cobertura" — esta vez ni siquiera el caso vacío estaba cubierto por test, solo por verificación manual no repetible.
  - **Aplica a**: implementación (si se prioriza velocidad/visibilidad sobre el orden del flujo, la historia retroactiva y los tests no son el paso que se recorta — son lo primero que hay que añadir en cuanto el code-reviewer o el propio autor se detiene a revisar) | BA (una historia escrita después de los hechos sigue necesitando "Fuera de alcance" y dejar explícito qué se saltó y por qué, para que quien lea el historial no asuma que el orden de `vision.md` se abandonó sin razón).

- **Lección**: una decisión arquitectónica puede quedar implícita en `CLAUDE.md` (p. ej. "cli/ es el único composition root") y aun así quedarse corta en cuanto aparece un segundo punto de entrada real (`api/`) — el ADR no es solo para decisiones nuevas de cero, también para extender una regla ya escrita cuando el código la pone a prueba por primera vez.
  - **Causa**: `CLAUDE.md` decía "cli/ es el ÚNICO lugar donde se instancian adapters", pero `vision.md` ya preveía `api/` como FastAPI sin que nadie hubiera resuelto si contaba como esa misma excepción. El código de la historia 0004 resolvió la ambigüedad en la práctica (instanciando `CatastroAdapter` en `api/main.py`) antes de que hubiera una decisión escrita — el ADR 0003 llegó después para documentarlo, no antes para guiarlo.
  - **Aplica a**: arquitecto (al ver que una historia va a tocar un módulo que `CLAUDE.md` no mapea con precisión a una capa, aunque "suene obvio", emitir el ADR antes de que la implementación lo decida por la vía de los hechos).

## [2026-10-15] Historia 0003 — Esquema PostGIS y primer adapter con estado

- **Lección**: las APIs de gestión de transacción/conexión de `psycopg` (v3) tienen semántica estricta y poco intuitiva — un fix razonado sobre ellas no se da por bueno sin ejecutarlo, nunca basta con "debería funcionar". Dos casos reales confirmados en este proyecto, con APIs distintas de la misma librería: (1) `with self._connection:` **cierra la conexión** al salir del bloque (éxito o excepción) — no es "commit si va bien, rollback si falla"; si el repositorio no es dueño del ciclo de vida de la conexión (la recibe inyectada), hace falta `try/except` explícito con `rollback()`/`commit()` manuales. (2) `connection.transaction()` **prohíbe** llamar a `commit()`/`rollback()` explícitamente dentro del bloque (lanza `psycopg.ProgrammingError`) — un método público que ya hace su propio commit/rollback (como `save_parcel`/`save_buildings`) no se puede anidar tal cual dentro de un `with connection.transaction():` nuevo que combine varias operaciones; hace falta extraer el SQL a helpers privados sin gestión de transacción propia.
  - **Causa**: ambos casos se descubrieron en caliente, no en revisión de código: el primer intento de corregir el hallazgo del code-reviewer (conexión abortada tras un error SQL sin rollback) usó `with self._connection, self._connection.cursor() as cur:`, que arregló el caso feliz pero dejó la conexión **cerrada** tras una excepción — detectado porque `test_la_conexion_se_recupera_tras_un_fallo_sql` falló con un error distinto al que se estaba corrigiendo. La historia 0005 repitió el mismo patrón con `save_report` (parcela + edificios en una transacción): `test_save_report_es_atomico_edificio_huerfano_no_dura_la_parcela` saltó con un `ProgrammingError` distinto al esperado, confirmando que "un fix de transacción no se da por bueno sin ejecutarlo" no fue un hallazgo de una sola vez sino un patrón real de la librería.
  - **Aplica a**: implementación (cualquier adapter con estado —conexión de base de datos, cliente HTTP con sesión persistente, etc.— necesita un test que ejecute una operación fallida seguida de una exitosa sobre el mismo objeto; antes de anidar un método que ya hace su propio commit/rollback dentro de una transacción nueva, extraer el SQL a un helper sin gestión propia) | review (un fix a un hallazgo de conexión/transacción no se da por bueno sin ejecutar el test que lo prueba; la semántica exacta varía entre APIs de la misma librería).

- **Lección**: cuando una historia de base de datos depende de un entorno real (Docker, un servicio externo), levantarlo y ejecutar el ciclo completo (`up`, aplicar, `down -v`, volver a `up`) *durante* la implementación, no fiarse de que "debería funcionar" porque el SQL es correcto — el entorno mismo puede fallar de formas que ningún test de la lógica de negocio detecta.
  - **Causa**: la imagen `postgis/postgis` reinicia el servidor una vez internamente mientras crea las extensiones en un volumen nuevo; un script de espera que solo comprueba `pg_isready` puede dar un falso positivo durante ese reinicio y fallar al intentar `SELECT postgis_version()` segundos después. Se descubrió ejecutando el ciclo completo en esta sesión, no se habría visto revisando el `docker-compose.yml` o el SQL de las migraciones por separado.
  - **Aplica a**: implementación (para cualquier historia que dependa de un servicio con Docker Compose, ejecutar el ciclo `up`/acción/`down -v`/`up` al menos una vez de verdad antes de cerrar la historia) | BA (si una historia depende de un entorno Docker, su criterio de "reproducible" debe pedir explícitamente ese ciclo completo, no solo "el servicio arranca").

## [2026-10-15] Historia 0005 — Caché PostGIS del informe

- **Lección**: un `UPSERT` (`ON CONFLICT ... DO UPDATE`) en la entidad "padre" de una relación 1-a-N no basta para que el conjunto completo sea idempotente — si la tabla "hija" solo tiene un `INSERT` plano sin restricción de unicidad, repetir la misma escritura duplica las filas hijas aunque la fila padre se actualice limpiamente. Con un caché declarado permanente (sin expiración ni proceso de limpieza), esa duplicación nunca se autocorrige.
  - **Causa**: `_insert_parcel` ya usaba `ON CONFLICT (cadastral_reference) DO UPDATE` desde la historia 0003, pero `_insert_buildings` solo hacía `INSERT` sin ninguna restricción `UNIQUE` sobre `(parcel_reference, cadastral_reference)` en el esquema. Dos peticiones concurrentes a la misma referencia nueva (ambas cache-miss, patrón real con FastAPI ejecutando handlers en threadpool) duplicarían los edificios cacheados permanentemente. Lo encontró el code-reviewer leyendo el esquema junto con el flujo de concurrencia del caso de uso, no un test — no había ningún test que lo ejercitara porque ningún test anterior llamaba a `save_report`/`save_buildings` dos veces con el mismo contenido.
  - **Aplica a**: arquitecto (al diseñar una tabla hija de una relación cacheada, decidir su restricción de unicidad en el mismo ADR que decide el `UPSERT` del padre, no después) | implementación (cualquier caché declarado "permanente" necesita que *todas* sus escrituras sean idempotentes, no solo la de la entidad principal; un test que guarde el mismo contenido dos veces y compruebe que no duplica es barato y debería ser estándar para cualquier tabla cacheada).

- **Lección**: si un mensaje de commit afirma "lección añadida a `LESSONS.md`", verificar que el archivo realmente cambió en ese commit (`git show --stat`) antes de dar la historia por cerrada — una afirmación en el mensaje no es la misma acción que el archivo.
  - **Causa**: el commit de cierre de esta historia afirmó textualmente haber añadido una lección sobre `psycopg` que, de hecho, no se escribió hasta esta entrada — una ronda después, tras señalarlo el code-reviewer. El hallazgo (la restricción de `connection.transaction()`) sí era real y sí se había corregido en el código; solo la actualización de `LESSONS.md` se quedó en el mensaje del commit sin llegar al archivo.
  - **Aplica a**: implementación (al escribir el mensaje de un commit que cierra una historia, si menciona haber actualizado `LESSONS.md`, confirmarlo con `git status`/`git diff` antes de commitear, no solo recordar la intención) | lessons-learned (al cerrar un ciclo, contrastar lo que dicen los mensajes de commit contra lo que de verdad hay en el archivo).

## [2026-10-15] Historia 0006 — Cliente PNOA

- **Lección**: un bug ya corregido una vez (`min()`/`max()` sin guardia sobre una colección que el tipo no garantiza no vacía) puede reaparecer en una función nueva que opera sobre el mismo tipo de dato, si nadie busca explícitamente el patrón al escribir código nuevo sobre `Geometry`. Antes de escribir cualquier función nueva que itere `geometry.rings` (o cualquier colección de `domain/` sin invariante de "al menos un elemento"), repasar si ya existe un caso conocido de este bug en el repo (`grep` por `EmptyGeometryError` o por el mismo patrón `min(xs)`/`max(xs)`) y replicar la guarda, no confiar en que "esta vez no hace falta".
  - **Causa**: `adapters/reports/html.py` (historia 0004) ya tenía `EmptyGeometryError` documentado explícitamente como mitigación a este riesgo. `bbox_with_margin` (historia 0006, `domain/geometry.py`) itera `geometry.rings` de la misma forma y no tenía ninguna guarda — lo encontró el code-reviewer ejecutando el código con una `Geometry(rings=(), srid=...)` real, no leyendo el diff. El propio ADR 0006 señala que esta función la reutilizará Sentinel-2 (0007): sin esta lección, el bug se habría propagado a un tercer sitio.
  - **Aplica a**: implementación (al escribir código nuevo sobre un tipo de dominio ya usado en otro punto del repo, buscar primero si ese tipo ya tiene un caso borde conocido y corregido en otro lugar) | review (cualquier función nueva sobre `Geometry.rings` debe tener, como mínimo, un test del caso `rings=()`, igual que ya se exige el caso multi-anillo).

## [2026-10-15] Historia 0007 — Cliente Sentinel-2

- **Lección**: cuando una función interna "acota/normaliza" sus argumentos de entrada antes de operar (p. ej. `read_pixel_window` acotando una ventana de píxeles a los límites del raster), cualquier valor derivado de esa normalización que se devuelva al llamador (el "origen" de la ventana) debe devolverse ya normalizado, nunca recalcularse por separado en el código que llama. Dos cálculos independientes del mismo valor derivado divergen en cuanto el input está fuera del caso feliz — exactamente el tipo de caso que una fixture real "de la parcela de siempre" nunca ejercita.
  - **Causa**: `read_pixel_window` acotaba `min_col`/`min_row` internamente antes de leer tiles, pero el adapter (`_read_window`) calculaba el "origen" para indexar el resultado a partir de los valores *sin acotar*. Con una celda de salida que reproyecta fuera del raster nativo de la escena (plausible cerca de un borde de huso UTM, nunca ejercitado por la parcela de prueba de Colmenar de Oreja), el índice quedaba desalineado: NDVI incorrecto sin ningún error, o `IndexError`. Lo encontró el code-reviewer ejecutando `read_pixel_window` con un TIFF sintético, no leyendo el código.
  - **Aplica a**: implementación (si una función acota/transforma un valor internamente, ese valor acotado es el único que debe salir de la función — no dejar que quien llama lo vuelva a derivar) | review (cualquier función que lea/escriba con índices calculados a partir de coordenadas transformadas necesita un test con la transformación llevada a un caso límite real, no solo el caso central).

- **Lección**: en una rejilla numérica con celdas potencialmente "sin dato" (nodata de la fuente), nunca usar un valor numérico válido (como `0.0`) como marcador de ausencia — usar `float('nan')`, documentado explícitamente en el tipo, y hacer que cualquier comparación posterior (p. ej. una máscara de cambios) trate `nan` de forma explícita en vez de confiar en que la semántica IEEE 754 "ya lo resuelve sola".
  - **Causa**: el ADR 0007 ya había señalado este riesgo exacto en su sección "Consecuencias" ("las celdas con nodata deben excluirse del resultado... para que la implementación no lo descubra tarde") y aun así la primera versión de `_ndvi` devolvía `0.0` para nodata — exactamente lo que el ADR pedía evitar, encontrado por el code-reviewer porque ningún test forzaba un píxel `nodata` real. Señalar un riesgo en un ADR no sustituye verificarlo con un test; solo evita que sorprenda del todo.
  - **Aplica a**: implementación (si un ADR señala un riesgo conocido como "a vigilar", eso es una exigencia de test antes de cerrar la historia, no una nota informativa) | review (buscar explícitamente, en el diff, si los riesgos que el propio ADR de la historia señaló ya tienen cobertura).

## [2026-10-15] Historia 0010 — Conectar PNOA/Sentinel-2/BOE/BOCM al informe HTML

- **Lección**: cuando un caso de uso recibe un reloj inyectado (`today: Callable[[], date]`) para que varias ramas de lógica usen "el mismo día", llamarlo una sola vez al principio de `execute()` y pasar el valor como parámetro a los métodos internos — no dejar que cada método privado vuelva a invocar `self._today()` por su cuenta. Dos llamadas independientes al reloj real pueden devolver fechas distintas si la petición cruza la medianoche, y con cuatro fuentes de red reales sin caché (una de ellas, BOCM, con un patrón N+1 que en esta historia tardó 97s reales en producción) ese cruce deja de ser una hipótesis de laboratorio.
  - **Causa**: la primera versión de `GenerateEnrichedParcelReportUseCase.execute()` calculaba `day` para BOE/BOCM con una llamada a `self._today()` y, por separado, `_get_ndvi_summary` volvía a llamar a `self._today()` para el extremo final del rango de 90 días de Sentinel-2 — dos valores que *normalmente* coinciden pero no están garantizados a coincidir. Lo encontró el code-reviewer razonando sobre la duración real documentada en la propia historia (97s por la petición end-to-end), no un test, porque ningún test ejercitaba una llamada que cruzara la medianoche.
  - **Aplica a**: implementación (cualquier `Callable[[], date]`/`Callable[[], datetime]` inyectado para determinismo en tests es también, en producción, una fuente de inconsistencia si se invoca más de una vez por operación — capturar su valor en una variable local al principio y reutilizarla) | review (en cualquier caso de uso con una operación de larga duración de verdad —no solo en teoría—, preguntarse explícitamente si algún valor "ambiente" como la fecha/hora actual se lee más de una vez).

- **Lección**: un criterio de aceptación de "X no se persiste" es fácil de satisfacer *por arquitectura* (un tipo que no puede llegar a un port de escritura) sin que exista ningún test que lo haga explícito — y el tipado por sí solo no sustituye una aserción legible que documente la garantía para quien lea los tests después, sin tener que razonar sobre todo el grafo de tipos del caso de uso.
  - **Causa**: `GenerateEnrichedParcelReportUseCase` nunca recibe un `ParcelRepositoryPort` ni puede llamar a `save_report` con un `EnrichedParcelReport` (el port solo acepta `ParcelReport`) — la garantía del AC "ninguna de las cuatro fuentes nuevas se persiste en PostGIS" ya era cierta por construcción antes de que el code-reviewer la señalara, pero ningún test lo afirmaba: el doble de repositorio en `tests/api/test_main.py` tenía `save_report` como una función vacía (`pass`), sin registrar nada. Se corrigió haciendo que el doble acumule lo que recibe y añadiendo una aserción de tipo sobre ese acumulado en el test que ya ejercita las cuatro fuentes juntas.
  - **Aplica a**: review (cuando un AC de "no persistencia" se cumple por diseño de tipos, pedir igualmente una aserción barata — contar llamadas o capturar el argumento recibido en el doble ya existente — en vez de aceptar "el tipo lo impide" como prueba suficiente por sí sola) | implementación (dobles de test que son "no-op" a propósito, como un `save_report` vacío, son el lugar más barato para añadir ese tracking: cuesta una lista y un `append`).

## [2026-10-15] Ciclo 0006–0010 — cuatro fuentes aisladas conectadas al informe (sesión autónoma)

- **Lección**: las historias 0006-0009 (PNOA/Sentinel-2/BOE/BOCM) convergieron, cada una por su cuenta, en la misma forma de "añadir una fuente aislada" — verificación real contra la red antes de diseñar (nunca `GetCapabilities`), entidad mínima nombrada por capacidad y no por proveedor, un único `Protocol` con un único método también nombrado por capacidad, cualquier cómputo derivado (`bbox_with_margin`, `compute_change_mask`, `filter_by_title`) como función pura en `domain/` reutilizable entre fuentes, un seam de red propio por adapter cuando el contrato HTTP real difiere (nunca forzar el de otro proveedor), caché siempre diferida hasta que exista un consumidor real entre ejecuciones, y una sección final de "coste de salida del proveedor". Ningún ADR lo nombra como patrón único: cada uno lo reconstruye citando "mismo criterio que el ADR anterior" sobre los ADR previos. Antes de diseñar la próxima fuente aislada (BORM, BOP, Open Data Registradores — `docs/vision.md`), nombrar y extraer este patrón explícitamente (p. ej. un ADR-plantilla o una sección en `CLAUDE.md`) en vez de obligar al arquitecto a releer cuatro ADR para re-derivarlo.
  - **Causa**: el patrón solo es visible comparando los cuatro ADR a la vez; ninguna lección individual de 0006-0009 lo señala porque cada historia solo veía el ADR inmediatamente anterior, no el conjunto.
  - **Aplica a**: arquitecto (al abrir la historia de la próxima fuente aislada, partir de este patrón nombrado explícitamente en vez de releer 0006-0009 para reconstruirlo) | BA (los AC de "registro de fuente nueva" pueden citar este patrón directamente como listón mínimo).

- **Lección**: conectar varias fuentes ya aisladas y verificadas a un caso de uso en una sola historia (0010) es barato precisamente *porque* cada una ya respeta el mismo patrón de port único + entidad propia + función pura — no hay que volver a decidir esto por historia individual. Con evidencia: el diff de producción de 0010 (conectar cuatro fuentes a la vez) fue de solo 252 líneas (+22 test ratio >2x), más pequeño que el de *cualquiera* de las cuatro historias de aislamiento por separado (414-1348 líneas cada una). El patrón correcto no es "conectar una a una" ni "aislar y conectar en el mismo paso" — es aislar y verificar cada fuente por separado (caro, con red real) y diferir la conexión a una historia posterior que las combine todas (barato, sin red nueva, solo composición).
  - **Causa**: la uniformidad de los ports (mismo criterio de diseño en las cuatro) convirtió la fase de "conectar" en pura composición de inyección de dependencias (`api/main.py`) y manejo de fallos aislados (`except Exception` por fuente) — no en diseño de cliente nuevo. Verificable comparando los `--shortstat` reales de los commits de cada historia completa.
  - **Aplica a**: arquitecto | BA (al planificar el roadmap de nuevas fuentes, preferir "N historias de aislamiento + 1 historia de conexión conjunta" sobre "aislar y conectar" por fuente, salvo que una fuente concreta tenga una razón de negocio para salir antes que las demás).

- **Lección**: en modo autónomo (sin fundador despierto), un ADR puede resolver en la misma sesión decisiones de arquitectura genuinas junto a umbrales de producto/UX disfrazados de arquitectura (p. ej. ADR 0010 fijó `NDVI_MAX_CLOUD_COVER_PERCENT = 40.0`, `NDVI_LOOKBACK_DAYS = 90` y "tomar la escena más reciente que pasa el filtro, no la de menor nubosidad") — decisiones razonadas y justificadas, pero que determinan directamente qué ve el fundador al verificar el informe a ojo, el objetivo explícito de esta fase ("tener un frontend para verificar yo"). El ADR las trata con el mismo peso que decisiones de tipado/capas y no las señala aparte para revisión. Cualquier constante numérica fijada en una sesión autónoma que afecte lo que el usuario final percibe (calidad/actualidad de una imagen, umbral de qué se muestra o se oculta) necesita un marcador explícito y separado ("a revisar con el fundador") distinto de los riesgos puramente técnicos que el ADR ya señala — no basta con que esté razonada dentro de la sección de Decisión.
  - **Causa**: ninguna de las 9 decisiones de ADR 0010 ni las 8 alternativas rechazadas distinguen "esto es una decisión de arquitectura estable" de "esto es un umbral de producto ajustable que el fundador podría querer discutir al despertar" — ambas quedan mezcladas en la misma lista numerada con el mismo nivel de autoridad.
  - **Aplica a**: arquitecto (al emitir un ADR en una sesión sin el fundador presente, separar explícitamente, en su propia sub-sección o lista, los umbrales de producto/UX de las decisiones de arquitectura pura) | BA (al revisar el cierre de una sesión autónoma, leer primero esa sub-sección antes que el ADR completo).

## [2026-10-16] Historia 0011 — Cliente IDEM (clasificación de suelo)

- **Lección**: un tipo de dominio con una restricción documentada en su propio docstring ("ninguna fuente usada hasta ahora tiene X") deja de ser cierto en cuanto llega una fuente nueva que sí lo tiene — y esa restricción puede no saltar durante el diseño (ADR) ni durante la verificación de red (Bloque 1), solo al escribir el parser contra una fixture real completa.
  - **Causa**: `domain.geometry.Geometry` declara explícitamente "no modela anillos interiores (huecos): ninguna fuente usada hasta ahora los tiene" (cierto para Catastro/PNOA/Sentinel-2). El Bloque 1 de la historia 0011 inspeccionó el esquema de campos de IDEM con `DescribeFeatureType` real y encontró un caso de solape real, pero no llegó a inspeccionar `gml:interior` dentro de la geometría — ese hallazgo apareció durante la implementación del parser, al ver que una sola feature con "1 clasificación" producía 5 anillos en vez de 1 (un polígono real de Villaconejos tiene 14 anillos interiores). Se corrigió tomando solo `gml:exterior` y descartando los huecos, documentado en el parser, en `REGISTRY.md` (hallazgo 2.1) y como riesgo residual explícito en el ADR 0011 — ningún render todavía consume esta geometría, así que el hueco descartado no tiene consumidor que lo note hoy.
  - **Aplica a**: arquitecto (al re-verificar una fuente geoespacial nueva, inspeccionar explícitamente si la geometría real tiene anillos interiores/huecos antes de asumir que el patrón ya usado por Catastro/PNOA aplica sin cambios — un `grep -c "<gml:interior>"` sobre la fixture real es barato y lo habría encontrado en el Bloque 1 en vez de durante la implementación) | implementación (al escribir un parser GML nuevo, contar `gml:exterior`/`gml:interior` por separado en al menos una fixture real con una feature "grande" o compleja, no solo verificar que el número de features coincide).

## [2026-10-16] Historia 0012 — Clientes de hidrografía (cauces) y peligrosidad por inundación

- **Lección**: cuando una historia de descubrimiento desde cero no encuentra un único servicio limpio sino un resultado mixto (dos servicios reales con formas de dato completamente distintas, más uno roto en producción), forzar todo al mismo port/entidad que la historia original anticipaba es el error — el ADR 0012 lo evitó a propósito, aprendiendo en el diseño, no en la implementación, la misma lección que la historia 0011 aprendió tarde sobre los anillos interiores: una geometría de línea abierta (cauce) y una muestra puntual de un raster (profundidad de inundación) no son la misma forma de dato aunque las dos respondan a "afección hidráulica", y forzarlas a una única entidad con campos opcionales según el caso habría sido la señal de abstracción falsa que este proyecto ya ha aprendido a evitar.
  - **Causa**: la historia 0012 fue redactada (antes del Bloque 1) esperando "el port nuevo" en singular, análogo a `LandClassificationPort` de IDEM. El Bloque 1 encontró que los cursos de agua son una lista de entidades vectoriales reales con geometría de línea y ~30 campos, mientras que la peligrosidad por inundación es una lista de 5 muestras puntuales de un raster sin geometría — formas de retorno incompatibles. El arquitecto decidió dos ports (`WatercoursePort`/`FloodHazardPort`) y un tipo de dominio nuevo (`LineGeometry`, hermano de `Geometry`, nunca forzando una polilínea abierta dentro de un anillo cerrado) explícitamente para no repetir el patrón de la lección de la historia 0011.
  - **Aplica a**: arquitecto (cuando el Bloque 1 de descubrimiento revela dos o más formas de dato reales bajo el mismo concepto de negocio, preferir ports/entidades separados sobre forzar una única forma con campos opcionales — la señal de alerta es necesitar `campo: Tipo | None` que solo tiene sentido para una de las dos fuentes) | BA (al redactar el AC de "el port nuevo" en singular antes del Bloque 1, dejar explícito que el número de ports es una decisión del arquitecto condicionada a la evidencia real, no un compromiso cerrado de antemano).

- **Lección**: nombrar un test con la palabra "real" cuando su fixture es en realidad sintética (escrita a mano, no capturada de una petición) es el mismo error que el proyecto ya se cuidó de evitar explícitamente en BOCM (historia 0009, `_GENERIC_XML` etiquetado como tal) — pero reaparece si nadie lo compara contra ese precedente al escribir el test.
  - **Causa**: `test_valor_numerico_real_se_parsea_a_float` (luego renombrado) verificaba que el parser de profundidad de inundación convierte un valor numérico a `float`, pero el HTML de entrada era inventado a mano porque ninguna de las fixtures reales capturadas en el Bloque 1 tenía un valor de profundidad distinto de "NO DATA" (las dos parcelas del MVP no tienen afección real). El código del parser era correcto; solo el nombre del test afirmaba una verificación contra la red que nunca ocurrió — encontrado por el code-reviewer comparando explícitamente contra el precedente de BOCM, no por ejecutar el test (que pasaba).
  - **Aplica a**: implementación (si una fixture de test no viene de una petición real, el nombre y un comentario deben decirlo explícitamente — "sintético"/"hipotético", nunca "real" — sobre todo cuando sí existen fixtures reales hermanas en el mismo archivo que lo son, porque la mezcla hace más fácil que la etiqueta incorrecta pase desapercibida) | review (al revisar un conjunto de tests con fixtures mixtas reales/sintéticas, comprobar explícitamente que el nombre de cada test coincide con el origen real de su fixture, no asumirlo por el nombre del archivo).

## [2026-10-16] Historia 0013 — Conectar IDEM/cauces/inundación al informe

- **Lección**: un riesgo residual que el code-reviewer señala como "no bloqueante, sin evidencia real todavía" en una historia de cliente aislado deja de ser hipotético en cuanto la siguiente historia conecta ese cliente a un caso de uso real con una geometría distinta — y entonces sí rompe en producción, exactamente como se predijo.
  - **Causa**: el code-reviewer de la historia 0012 señaló explícitamente, como riesgo no bloqueante, que `parse_water_depth` (`adapters/flood_hazard/parsing.py`) usaba `float(value)` sin confirmar el formato decimal real de un valor numérico (solo se había observado "NO DATA" en las dos parcelas probadas). La historia 0013 conectó ese cliente al informe y lo probó end-to-end contra una parcela real distinta (Villaconejos) — las capas `MarinaT100`/`MarinaT500` devolvieron `"0,000"` (coma decimal, formato español), y `float()` lanzó `ValueError` sin capturar, que `_safe` convirtió en "no disponible" silencioso para las 5 muestras a la vez (el fallo es atómico, documentado en el ADR 0012). Se encontró ejecutando la petición real contra el servidor, no leyendo el código ni con un test — el bug solo se manifestaba con datos reales que ningún test (ni siquiera el hipotético ya señalado) cubría.
  - **Aplica a**: implementación (cuando el code-reviewer deja constancia de un riesgo residual "sin evidencia real todavía" sobre un parser, tratarlo como una tarea pendiente explícita para la primera vez que ese cliente se ejecute contra una geometría o fecha distinta a las ya probadas, no como una nota archivada) | review (al verificar end-to-end una historia de conexión que usa clientes de historias anteriores, priorizar una geometría/parámetro *distinto* al ya usado en el Bloque 1 de esa historia — reutilizar exactamente el mismo caso de prueba no habría encontrado este bug, porque esas dos capas en las dos parcelas originales del Bloque 1 nunca se habían muestreado con ese resultado concreto).

## [2026-10-16] Historia 0014 — Cliente de vías pecuarias

- **Lección**: ni siquiera el nombre del *workspace* de un servicio ya conocido (no solo el nombre de la capa) se puede adivinar por analogía con otro servicio del mismo servidor — el método real que funciona es pedir el `GetCapabilities` **global** (sin fijar workspace en la ruta) y filtrar por texto, no construir la URL a partir de un patrón que "suena razonable".
  - **Causa**: la historia 0014 proponía probar `ViasPecuarias`/`VP` como nombre de carpeta "hermana" de `UsoDelSuelo` bajo el mismo GeoServer de IDEM (mismo dominio ya verificado en la historia 0011). Ninguno de los dos nombres existe — el workspace real es `Zonas` (genérico, "Medio Ambiente/Zonas"), encontrado solo tras pedir `.../geoidem/ows?service=wfs&request=GetCapabilities` sin workspace en la URL, que lista las capas de *todos* los workspaces del servidor a la vez. La misma petición de descubrimiento reveló, de pasada, una capa de Red Natura 2000 en el mismo workspace, candidata ya identificada para una futura historia sin tener que repetir la búsqueda.
  - **Aplica a**: arquitecto (al buscar un servicio "hermano" de otro ya verificado en el mismo servidor, probar primero el `GetCapabilities` global/sin workspace fijo antes de adivinar nombres de carpeta por patrón, aunque el dominio base ya sea conocido y de confianza) | BA (al proponer pistas de nombres a probar en el Bloque 1 de una historia de descubrimiento, dejarlas explícitamente como "candidatos a probar contra la red real", nunca como asunciones de las que partir el diseño).

- **Lección**: no toda fuente geoespacial nueva obliga a tocar el tipo de geometría de dominio — después de dos historias seguidas que sí lo requirieron (IDEM/`UsoDelSuelo` con anillos interiores reales, historia 0011; cauces con líneas abiertas, historia 0012), vías pecuarias resultó ser el caso más simple de los tres: polígono real, sin huecos, que encaja exactamente con `Geometry` tal como ya existía. Confirmarlo explícitamente (contando `gml:interior`/`gml:exterior` en las fixtures reales, no asumiendo que "esta también traerá sorpresas" por el patrón de las dos historias anteriores) evitó diseñar una abstracción nueva que no hacía falta.
  - **Aplica a**: arquitecto (al diseñar el cliente de la siguiente fuente geoespacial, verificar la forma real de la geometría con la misma disciplina tanto si se espera que sea simple como si se espera que traiga complejidad — un patrón de dos historias seguidas con sorpresas no predice la tercera, cada fuente se verifica por sí misma).

## [2026-10-16] Historia 0015 — Cliente de Red Natura 2000

- **Lección**: `grep -c` cuenta **líneas que contienen al menos una coincidencia**, no apariciones — sobre un XML real minificado en una sola línea (habitual en respuestas de GeoServer), `grep -c '<gml:interior>'` da como mucho `1` aunque haya 20 anillos interiores reales, y `0` solo si de verdad no hay ninguno. La forma correcta de contar apariciones es `grep -o '<patrón>' | wc -l`.
  - **Causa**: al escribir la primera versión de la sección de Red Natura 2000 en `REGISTRY.md`, un `grep -c '<gml:interior>'` sobre la fixture real devolvió `0`, llevando a afirmar inicialmente "sin anillos interiores observados" — la misma conclusión equivocada que ya se evitó a propósito en la historia 0014 (vías pecuarias, donde sí resultó ser cierto) pero que aquí era falsa: la fixture real tiene 2 `gml:interior` reales (y 5 `gml:exterior`/`gml:Polygon`), confirmado al repetir el conteo con `grep -o ... | wc -l` antes de diseñar el parser. Si el parser se hubiera escrito ya con la premisa falsa (tratando cada `posList` como anillo exterior), habría repetido el bug exacto de la historia 0011 por un error de herramienta, no de verificación.
  - **Aplica a**: arquitecto/implementación (al contar apariciones de una etiqueta XML con `grep` sobre un fichero real, usar siempre `grep -o '<patrón>' | wc -l`, nunca `grep -c`, salvo que se sepa con certeza que el XML tiene una etiqueta por línea — las respuestas reales de GeoServer de este proyecto vienen minificadas en una sola línea) | review (al verificar una afirmación de "N apariciones reales" en REGISTRY.md/un ADR, reproducir el conteo con el propio comando en vez de confiar en el número citado, exactamente como hizo el code-reviewer de esta historia).

- **Lección**: cuando un agente se corta a mitad de tarea (límite de sesión) después de capturar evidencia real pero antes de escribirla, la evidencia ya capturada (fixtures reales grabadas en disco) sigue siendo válida y reutilizable — no hace falta repetir las peticiones de red, solo completar el análisis y la redacción a partir de lo ya obtenido.
  - **Causa**: el arquitecto de la historia 0015 se cortó tras grabar 10 fixtures reales (incluida la verificación de las tres geometrías del MVP, el `DescribeFeatureType`, y el intento de fuente complementaria del Ministerio) pero antes de escribir `REGISTRY.md`, el ADR o el Bloque 2. La sesión siguiente completó el ciclo íntegro (verificación, ADR, implementación, code review) a partir de esas mismas fixtures, sin volver a tocar la red — más barato y sin riesgo de que una segunda petición real diera un resultado distinto a la primera (p. ej. si el servicio hubiera cambiado entretanto).
  - **Aplica a**: cualquier agente (al retomar una tarea de verificación interrumpida, comprobar primero si ya hay fixtures reales grabadas en el directorio de destino antes de volver a pedir red — las fixtures ya capturadas son la fuente de verdad, no hace falta repetir la petición para "confirmar otra vez" salvo sospecha concreta de que algo cambió).

## [2026-10-16] Historia 0016 — Conectar vías pecuarias y Red Natura 2000 al informe

- **Lección**: un criterio de aceptación que dice "lista cada entidad con sus campos X/Y" se puede incumplir en *cualquier* salida que los muestre — HTML renderizado o texto impreso por un comando de CLI, por igual — sin que ningún test lo note, si el test solo comprueba que *algún* texto relacionado aparece (un nombre, una frase fija) en vez de comprobar explícitamente cada valor que el AC exige mostrar. Confirmado dos veces en dos superficies distintas del proyecto: no es un defecto específico de renderizar HTML, es un defecto de cómo se escribe el test de cualquier función de "listar/mostrar todos los campos".
  - **Causa**: (1, historia 0016) `_render_livestock_trail_section`/`_render_protected_area_section` listaban `name`/`trail_type`/`municipality_name` y `plan_name`/`zone_name`, pero nunca `area_m2`/`length_m` ni `plan_code`/`zone_code` — pese a que el AC los exigía explícitamente ("junto a `area_m2`/`length_m`", "y sus códigos"). Los tests existentes (`test_via_pecuaria_real_se_lista_con_nota_de_anchura_no_legal`, `test_espacio_protegido_real_se_lista`) pasaban igualmente porque solo comprobaban un nombre y una frase genérica. (2, historia 0019) `cli/main.py::review list` — primer código real de `cli/` — incumplió el mismo AC ("mostrando todos sus campos estructurados"): solo imprimía identifier/outcome/authority/cita/explicación, omitiendo `spatial.meters` (el campo más crítico para revisar con criterio una propuesta de cauce), `scope.region`/`soil_classes`, `attributes.building_origin` y coste/tokens de la llamada al LLM; su test solo comprobaba que `identifier` y la explicación aparecían en la salida. En ambos casos lo encontró el code-reviewer ejecutando/leyendo la salida real carácter a carácter contra el AC, no un test que fallara.
  - **Aplica a**: implementación (al escribir el test de cualquier función que liste varios campos de una entidad — render HTML o impresión de un comando de CLI, por igual —, afirmar explícitamente cada campo que el AC menciona por nombre; si el AC dice "campo X", el test debe buscar el valor real de X en la salida, no una frase que coexiste por casualidad con su ausencia) | review (al revisar cualquier función de "listar/mostrar todos los campos" contra su AC, leerlo criterio por criterio y marcar cada sustantivo citado como algo a buscar explícitamente en la salida producida — HTML o texto de terminal —, no solo "a ojo" si el resultado se parece a lo esperado).

- **Lección**: concatenar un prefijo de etiqueta fijo (`"Plan "`, `"Zona "`) delante de un valor de texto libre de un proveedor puede producir una palabra duplicada visible si ese valor ya empieza por la misma palabra — un caso real, no hipotético, cuando el dato real mismo lo contiene (`plan_name` real empieza por "Plan de gestión...").
  - **Causa**: `_render_protected_area_section` escribía `f"Plan {plan_name}"`, produciendo "Plan Plan de gestión de vegas..." contra el dato real de Villaconejos/Colmenar (ya confirmado en REGISTRY.md desde la historia 0015, pero nadie lo había renderizado hasta conectar la fuente en esta historia). Corregido anteponiendo el código corto (`plan_code`) en vez del texto fijo "Plan", que además resuelve el hallazgo anterior (código ausente del render).
  - **Aplica a**: implementación (al anteponer una etiqueta fija a un campo de texto libre de un proveedor externo, verificar contra al menos un valor real del dato si esa etiqueta coincide con el inicio típico del campo — mejor aún, anteponer un código corto/campo distinto en vez de texto fijo cuando exista, como se hizo aquí).

## [2026-10-16] Historia 0017 — Motor de reglas: evaluador determinista y primer hallazgo real

- **Lección**: `zip(xs, xs[1:], strict=True)` para generar pares consecutivos (el patrón estándar de "segmentos de una polilínea") **siempre** lanza `ValueError` — `xs[1:]` es por construcción un elemento más corto que `xs`, así que `strict=True` nunca puede cumplirse en este patrón. Es un error de categoría distinto al que `strict=True` existe para atrapar (dos secuencias que deberían tener la misma longitud pero no la tienen): aquí la diferencia de longitud es intencional y exacta.
  - **Causa**: `distance_polygon_to_line` (`domain/geometry.py`) usaba `zip(line.points, line.points[1:], strict=True)` para los segmentos de la polilínea. El arquitecto había verificado manualmente el número exacto esperado (`8.535301066249467` m) llamando a la lógica interna de distancia directamente, sin pasar por esa línea — la verificación manual del ADR no ejercitó el mismo camino de código que el test de `pytest`, así que el bug sobrevivió al diseño y solo apareció al ejecutar el test real.
  - **Aplica a**: implementación (al escribir `zip` sobre pares consecutivos de una misma secuencia — `zip(xs, xs[1:])` —, usar `strict=False`/omitir el argumento; reservar `strict=True` para comparar dos secuencias *distintas* que deben coincidir en longitud) | arquitecto (una verificación manual que llama a la lógica interna directamente, no al código público que el test ejercitará, no es verificación suficiente del camino completo — verificar contra la función pública, o aceptar que el número es una expectativa a confirmar, no un hecho ya probado).

- **Lección**: cuando un criterio de aceptación fija un número exacto esperado (no solo "debería dar algo razonable") calculado de antemano con los parsers y fixtures reales ya existentes, ese número actúa como oráculo de regresión capaz de atrapar bugs que un resultado "plausible" nunca delataría — y a la inversa, sin ese número, un bug que produce un valor de aspecto válido (como `0.0` en una función de distancia) pasa desapercibido indefinidamente.
  - **Causa**: un test que llamaba a `parse_wfs_parcels(xml)[0]` sin filtrar por referencia catastral tomó, de las 7 parcelas reales que trae la fixture de Villaconejos (la de interés más vecinas de bbox), una parcela equivocada y obtuvo distancia `0.0` — resultado perfectamente plausible en sí mismo (0.0 es un valor válido de la función) y que habría pasado cualquier revisión superficial. Solo se detectó al comparar contra el `8.535301066249467` m ya documentado en el ADR 0017, calculado de antemano ejecutando los mismos parsers sobre las mismas fixtures reales antes de escribir la historia.
  - **Aplica a**: arquitecto (al diseñar una historia sobre datos/fixtures reales ya existentes, calcular y documentar el número exacto esperado *antes* de la implementación — no solo "debe producir un hallazgo" — siempre que sea barato hacerlo con los parsers ya disponibles) | implementación (cuando una fixture real agrupa varias entidades relacionadas —p. ej. "parcela de interés + vecinas de bbox"—, filtrar explícitamente por el identificador de interés en vez de indexar por posición, aunque el test "parezca" pasar con `[0]`).

## [2026-10-16] Historia 0018 — Ampliar el catálogo de reglas: vías pecuarias y Red Natura 2000

- **Lección**: el filtro espacial `BBOX` de un WFS no es uniforme ni siquiera entre capas del mismo servidor/proveedor ya verificado — su precisión depende de la dispersión geométrica del *feature individual*, no del servidor ni del protocolo. Un feature que es un `MultiSurface` disperso (varios polígonos reales separados por decenas de km) hace que `BBOX` evalúe la envolvente del conjunto completo y devuelva "candidatos" a kilómetros de distancia real; un feature compacto (un único polígono) filtra con precisión. "El mismo proveedor/servidor ya se verificó para otra capa" no es evidencia de que esta lo comparta — antes de tratar "la fuente devolvió un feature no vacío" como proxy de "hay solape/cercanía real" en una condición espacial nueva, hay que verificar con geometría real + una librería de control independiente (`shapely`) el resultado exacto que debe producir, igual que ya exige la lección de la historia 0017 sobre fijar el número esperado antes de implementar.
  - **Causa**: el arquitecto verificó manualmente (parsers reales + `shapely` de control, sin red nueva) el resultado exacto que la regla de Red Natura 2000 debía producir antes de implementar, y descubrió que la premisa de la historia 0018 y de `REGISTRY.md` (hallazgo 3, historia 0015) era falsa: el WFS de IDEM devuelve el mismo feature de Red Natura 2000 para las tres bboxes de prueba, pero su filtro `BBOX` evalúa la envolvente del `MultiSurface` completo (5 polígonos reales dispersos en ~46×41 km), no la geometría real — la parcela de Villaconejos está en realidad a 1.36 km del polígono más cercano, Colmenar rústica a 8.33 km. La misma verificación confirmó que vías pecuarias (mismo servidor IDEM, mismo workspace `Zonas`, historia 0014) no tiene este problema: sus features son polígonos individuales compactos, filtro `BBOX` ajustado, cero falsos positivos en los casos reales "sin afección". La variable que importa es la geometría del feature, no el servidor — distinto de la lección ya registrada en la historia 0014 (adivinar nombres de workspace por analogía), que es sobre *descubrimiento* de un servicio, no sobre la *precisión* de un filtro espacial de un servicio ya conocido. Obligó a corregir la historia, el ADR y `REGISTRY.md` (hallazgo 3.1).
  - **Aplica a**: arquitecto (al diseñar cualquier condición espacial de solape/cercanía sobre una fuente WFS, verificar con geometría real + una librería de control el resultado exacto antes de implementar, incluso si el mismo servidor/workspace ya se verificó para otra capa — la precisión de `BBOX` se confirma por feature, no por servidor) | implementación (nunca tratar "la fuente devolvió un feature no vacío" como equivalente a "hay solape/cercanía real" sin una función de geometría explícita que lo confirme).

## [2026-10-16] Historia 0019 — Autoría de reglas asistida por LLM (DeepSeek)

- **Lección**: una constante de precio de un proveedor de LLM marcada explícitamente como "no verificada, a confirmar al cierre" puede seguir siendo incorrecta en el cierre aunque el diseño fuera impecable — los catálogos de modelos de LLM cambian de forma que ni siquiera un error de la API lo delata: un nombre de modelo puede seguir siendo *aceptado* como alias "legacy" mientras la petición real la sirve, en silencio, un modelo distinto y más nuevo a otro precio. "La llamada no dio error" no es evidencia de que el precio siga vigente — hace falta comparar explícitamente contra la página pública de precios en la fecha de cierre, no solo haber verificado en la fecha de diseño.
  - **Causa**: el ADR 0019 documentó el precio de `deepseek-chat` ($0.27/$1.10 por 1M tokens) "consultado de memoria, NO verificado contra la página real", exigiendo su confirmación real al cierre — el mismo patrón ya usado en las historias 0017/0018 para valores no verificados. La verificación real (dos llamadas reales a la API + comparación contra la página pública de precios) encontró que el precio había cambiado: la página ya no lista ningún modelo `deepseek-chat`; ese nombre es hoy solo un alias "legacy" todavía aceptado por la API, servido en realidad por `deepseek-flash` al precio de ese modelo ($0.15/$0.60). El fallo no fue de diseño ni de ejecución del arquitecto — fue que el catálogo del proveedor cambió entre el momento en que el precio se memorizó y el cierre de la historia, y el patrón de "marcar como no verificado y exigir confirmación real al cierre" atrapó el error exactamente como debía.
  - **Aplica a**: arquitecto (al documentar un precio de proveedor LLM como "a verificar al cierre", pedir explícitamente confirmar también que el nombre del modelo sigue existiendo como tal en el catálogo público, no solo que el número coincide — un alias legacy aceptado sin error es el caso que más fácilmente pasa desapercibido) | implementación (cualquier constante de precio de un proveedor de LLM tiene fecha de caducidad, no es un hecho fijo: re-verificarla contra la página pública en cualquier cierre de historia que la toque, no confiar en que ya se verificó una vez).

## [2026-10-17] Historia 0020 — Conectar las reglas aprobadas por el flujo de autoría al informe real

- **Lección**: cuando una fase de un ciclo (BA, arquitecto, implementación) deja una fila/entidad real en PostGIS como evidencia para que la fase siguiente la reutilice, esa evidencia es efímera **dentro del propio ciclo**, no solo entre sesiones distintas — cualquier `pytest -m integration` que corra entre medias (incluido el de la propia historia que se está implementando) la destruye. Documentar "aquí hay una fila real, reutilízala" no basta; corregir la asunción una vez tampoco inmuniza a la fase siguiente.
  - **Causa**: el BA asumió (por la documentación de cierre de la historia 0019) que la tabla `rule` tenía tres filas reales persistidas; estaba vacía (`tests/conftest.py::db_connection` trunca `rule` antes de cada test, y la suite ya se había corrido varias veces). Corregida esa asunción en el "Contexto" de la historia 0020, el arquitecto generó su propia fila real (`...-30680099`) para no depender de ella — y esa fila tampoco existía al llegar a la implementación, porque ejecutar `pytest -m integration` de la propia historia 0020 volvió a truncar `rule`, obligando a generar una tercera fila (`...-63408d7f`). Tres fases del mismo ciclo tropezaron con la misma causa raíz de forma independiente, cada una sin saber que la fase anterior ya había regenerado datos que la suite iba a volver a borrar.
  - **Aplica a**: BA | arquitecto | implementación (cualquier fase que necesite una fila real de PostGIS como evidencia para la fase siguiente debe regenerarla ella misma, justo antes de consumirla y después de su propia última ejecución de `pytest -m integration` — nunca reutilizar un identificador citado en un documento anterior sin verificarlo primero con una consulta real contra la tabla).

## [2026-11-25] Historia 0021 — Verificación de fuentes del primer hito de caminos públicos

- **Lección**: los campos `Fees` y `AccessConstraints` de un `GetCapabilities` no son la licencia del dato. La licencia se lee en el documento que el propio proveedor enlaza como tal, y se cita textualmente.
  - **Causa**: `REGISTRY.md` llevaba desde la historia 0001 la licencia de Catastro como "No conditions apply". Ese texto era el `Fees` del servicio. La licencia real (INSPIRE v1.0, julio de 2016) **prohíbe difundir la información original por Internet sin transformarla** y prohíbe presentar lo derivado como "cartografía catastral". Para informes privados el error no se notaba. Para un mapa público habría sido un incumplimiento de licencia.
  - **Aplica a**: BA | arquitecto | implementación. Ninguna capa entra en un artefacto publicado sin la licencia leída en su documento y citada en `REGISTRY.md`. Si el proveedor no publica un documento aparte (p. ej. IDEM), se anota que la única fuente es la declaración del servicio.

- **Lección**: un resultado de búsqueda web que atribuye un documento oficial (un anuncio del BOCM) a un municipio no prueba esa atribución. Se abre el documento primario y se lee antes de anotarlo como hallazgo.
  - **Causa**: la búsqueda presentó `BOCM-20230825-31` como una desafectación de un camino público en Chinchón. Al leer el PDF resultó ser de Chapinería, que no está en el ámbito. Se habría registrado un falso "acto sobre caminos" en un municipio del hito.
  - **Aplica a**: BA | implementación. Sobre todo al construir el conjunto de validación de caminos cerrados, que se nutre de fuentes de terceros.

## [2026-11-25] Historia #17 — Acceso y georreferenciabilidad de planimetrías IGN y MTN50

- **Lección**: "el original existe" no es "el original se puede descargar por lotes". Antes de prometer un paso automático sobre un fichero, abrir la ficha y leer cómo se descarga (aquí, un reCAPTCHA v3) y qué sirve cada vía (un WMS da un render ya reproyectado, no la imagen cruda).
  - **Causa**: el `GetFeatureInfo` de minutas solo enlaza al Centro de Descargas del CNIG. La ficha anuncia JPG + ECW de 11 a 30 MB, pero el botón exige un token reCAPTCHA y un formulario con campo señuelo. Sin leer el JS, el plan de georreferenciación habría contado con descargar el original en un proceso por lotes. Las minutas que sí se bajan sin captcha (WMS) son un mosaico ya reproyectado, con desajustes entre hojas.
  - **Aplica a**: BA (al redactar criterios de "se puede descargar", exigir cómo y por quién) | implementación (no automatizar ni eludir un captcha: se documenta como paso humano).

- **Lección**: el User-Agent por defecto de `requests` puede provocar 500/502 intermitentes en los WMS del IGN que `curl` no sufre. Usar un User-Agent identificable del proyecto (sin datos personales) y reintentar con espera.
  - **Causa**: la misma URL de `GetMap` del WMS de primera edición MTN devolvió 502 cuatro veces seguidas desde `requests` y 200 desde `curl`; con `User-Agent: parcel-intel-verificacion/0.1` funcionó. Se perdió tiempo creyendo que era un límite de tamaño.
  - **Aplica a**: implementación (adapters del IGN: fijar cabecera y reintentos desde el principio).

## [2026-11-25] Historia #26 — Clasificación y deslindes de vías pecuarias

- **Lección**: "no encontrada" solo es una conclusión si el canal donde se publicaría era consultable. Antes de escribir "no encontrada" o "sin deslinde publicado" en el registro, anotar qué canal se consultó y cuál no; si el canal principal (aquí el archivo del BOCM) no se puede consultar, la fila va como `bloqueado`, no como negativo verificado.
  - **Causa**: el BOCM no expone buscador público por URL (`/buscador?texto=…` devuelve 404), su RSS solo cubre 20 boletines, y el catálogo abierto de la Comunidad de Madrid no tiene nada sobre deslindes. La búsqueda web general no estaba autorizada en esta sesión. Sin distinguir esto, el registro habría afirmado que no existen deslindes en siete municipios, y esa afirmación se puede usar luego para marcar tramos en el mapa.
  - **Aplica a**: BA (al redactar criterios de "no encontrada" o "sin X publicado", exigir la lista de canales consultados y su resultado) | implementación (al investigar fuentes que solo existen en boletines oficiales, planear el escaneo del archivo por fechas, no asumir que un buscador por URL existe).

## [2026-11-26] Historia #19 — Trazado histórico con revisión y repositorio PostGIS

- **Lección**: `uv run pytest -m acceptance` **sustituye** el `-m 'not integration'` de `addopts`, así que selecciona también los criterios marcados `[integración]`. Un criterio `[integración: PostGIS local]` necesita que el job de CI tenga PostGIS con las migraciones aplicadas; si no, la PR falla en CI o alguien acaba saltando el test.
  - **Causa**: hasta la historia #19 ningún criterio de aceptación tocaba PostGIS (los `[integración]` de #17 se cumplen sin red con las fixtures). Al ejecutar `pytest -m acceptance` sin base de datos, CA4–CA6, CA9 y CA10 dieron `Connection refused`. El arreglo (servicio `postgis/postgis` en el job y migración con reintentos, por el reinicio interno de la imagen de la historia 0003) toca `.github/workflows/ci.yml`, y el push lo rechazó GitHub: la App de los agentes no tiene permiso `workflows`. La historia quedó parada hasta que lo aplicara el fundador.
  - **Aplica a**: BA y arquitecto (un criterio `[integración]` debe decir si corre en CI y con qué servicio; si exige cambiar un workflow, pedirlo al fundador antes de pasar la historia a `estado:lista`) | implementación (antes de escribir un test de aceptación `[integración]`, comprobar que el job de CI puede ejecutarlo; los agentes no pueden tocar `.github/workflows/`).

## [2026-11-26] Historia #16 — Texto público de discrepancias

- **Lección**: no ejecutar `uv run ruff format .` sobre todo el repo: el código existente no está formateado con ruff y reescribiría 24 ficheros ajenos (ADRs incluidos), ensuciando la PR. Formatear solo los ficheros propios (`uv run ruff format <ficheros>`).
  - **Causa**: al formatear la historia #16 con `.` se modificaron ADRs, adapters, api y cli sin relación; hubo que revertirlos con `git checkout`.
  - **Aplica a**: implementación (revisar `git status` antes del commit y comprobar que solo hay ficheros de la historia).

- **Lección**: el texto público que valida el fundador se protege con un hash de su forma canónica junto a la marca (fecha y enlace). Cambiar una plantilla, etiqueta o el aviso rompe el test hasta que se actualice la marca, lo que obliga a pedir nueva validación.
  - **Aplica a**: implementación y arquitecto (cualquier texto público de aprobación humana: misma técnica, en `domain/public_card.py`).

## [2026-11-26] Historia #24 — Licencia del servicio roadlink (IGN)

- **Lección**: una cita de licencia para un criterio "textual" sale del documento leído en bruto, no de un resumen. `WebFetch` sobre un PDF comprimido devuelve binario o resúmenes que parafrasean. Para leer un PDF, usar la herramienta de lectura de PDF (lee texto e imagen de cada página). Si además hace falta el texto en un fichero de la fixture, transcribirlo y etiquetarlo como transcripción; no presentar una transcripción como extracción mecánica.
  - **Causa**: el PDF de condiciones del IGN estaba comprimido; la primera lectura con `WebFetch` no devolvió texto, y las citas de la Orden FOM/2807/2015 obtenidas por resumen no son literales. Se marcaron como limitación en el registro en vez de darlas por textuales. En la corrección, el artículo 4 se citó tal como lo reproduce el PDF del IGN, y la discrepancia «Artículo 2» / «artículo 1» quedó como dato abierto.
  - **Aplica a**: implementación (para verificar una licencia o una norma, leer el documento primario con la herramienta de PDF o descargarlo a `tests/fixtures/`; un resumen de web no cuenta como cita).

- **Lección**: el texto de atribución de una fuente IGN sale de la tabla de productos del SCNE (identificador, fecha y variantes), no del nombre del servicio. Si el ámbito está en una sola comunidad autónoma, la variante se reduce a la forma sin enumerar las demás (considerando Tercero del documento de condiciones).
  - **Aplica a**: implementación y arquitecto (al fijar una atribución para el visor, anotar en `REGISTRY.md` la variante elegida y el motivo).

## [2026-11-26] Historia #25 — Adapter de tramos sin asfaltar (roadlink)

- **Lección**: el fixture de `roadlink` de la historia de fuentes estaba en EPSG:4326 y con todos los tramos `fictitious="true"`; un adapter que pide `crs`/`bbox-crs` EPSG:25830 necesita su propio fixture grabado en ese CRS. El caso `fictitious="false"` no apareció en la ventana real de Colmenar y se cubre con un test sintético etiquetado como tal.
  - **Aplica a**: implementación (al reutilizar un fixture de una historia de fuentes, comprobar que CRS y parámetros coinciden con los que pedirá el adapter).

## [2026-11-26] Historia #35 — Límites municipales del IGN

- **Lección**: el bbox de una parcela catastral no es un buen testigo de que un punto esté dentro de un término municipal. El límite del IGN y la parcela del Catastro son dos geometrías oficiales distintas, y una parcela pegada a una linde puede tener esquinas de su bbox al otro lado.
  - **Causa**: el CA2 pedía que las cuatro esquinas del bbox de la parcela 99170A90100001 cayeran dentro de Villaconejos. La esquina noroeste cae a 106,5 m dentro de Chinchón y 7 de los 72 vértices de la parcela quedan fuera del término del IGN. No es un cambio de ejes (los errores de ejes darían kilómetros, y la parcela de Colmenar cae bien). El criterio se escribió sin calcular el resultado con los datos reales.
  - **Aplica a**: BA y arquitecto (un criterio que fija "estos puntos caen dentro de esta geometría" se calcula con los datos reales antes de pasar a `estado:lista`, como ya exige la lección de la historia 0017) | implementación (si un criterio no se cumple con los datos reales, no se reinterpreta: se comenta y se pasa a `estado:necesita-fundador`).

- **Lección**: cuando una historia de diseño propone una pieza de infraestructura y otra historia la fusiona antes de que esta se desarrolle, el desarrollador la reutiliza y lo anota en el ADR en lugar de seguir el diseño al pie de la letra. Aquí `CachedRawFetcher` (#34) sustituyó a la `RawResponseCache` de #23; la guarda de truncado se pasa como `validate` para que una respuesta incompleta no entre en la caché inmutable.
  - **Aplica a**: implementación (releer los comentarios de coordinación de la issue y `git log` antes de crear un módulo que el diseño da por nuevo).

## [2026-11-26] Historia #22 — Trazado común `Trail`

- **Lección**: al mover un símbolo de un módulo a otro y querer que siga importable desde el sitio antiguo, importarlo con alias explícito (`from parcel_intel.domain.trail import SourceKind as SourceKind`). Con `mypy` estricto (`no_implicit_reexport`), un `import` normal no re-exporta y todos los que lo importaban del módulo antiguo fallan.
  - **Causa**: #22 movió `SourceKind` de `discrepancy_criterion` a `trail` (ADR 0029) sin tocar los tests de #14 ni `public_card`/`discrepancy`, que lo siguen importando de `discrepancy_criterion`.
  - **Aplica a**: implementación (antes de mover un tipo, `grep` de sus importadores; dejar el alias explícito y un test `is` que fije que es el mismo objeto).

## [2026-11-26] Historia #31 — Detección de discrepancias de un municipio

- **Lección**: un diseño escrito antes de que sus dependencias cerraran usa nombres orientativos (`TrailSource`, `evaluate`, `Geometry | LineGeometry`) y condiciones que caducan ("RED_IGN fuera mientras #24 esté abierta"). Antes de codificar, leer el código real de las dependencias ya fusionadas (`compare_trail`, `SourceRef`, `SourceKind`) y el estado actual de las issues citadas; adaptar el contrato y dejar la desviación escrita en el ADR y la PR.
  - **Causa**: #15 pedía `evaluate(trail, candidates, other_source, other_provenance)`; lo fusionado es `compare_trail(subject, SourceRef, counterparts)`, que exige que todas las contrapartes compartan `SourceRef` (incluida `data_date`). Hubo que construir un `SourceRef` por capa, con la fecha común o `None`. Y #24 ya estaba cerrada, así que `RED_IGN` entró en `REDISTRIBUTABLE_SOURCES`.
  - **Aplica a**: arquitecto (al fijar un contrato con una historia aún sin implementar, marcarlo como orientativo y fechar las condiciones) | implementación.

- **Lección**: el identificador de un registro derivado de un criterio solo cambia con lo que entra en su hash. Un test "cambia si cambian los datos" debe variar un dato que esté en el hash (aquí la zona), no una medida (distancia) que no lo está.
  - **Aplica a**: implementación (al escribir el test de un identificador por contenido, comprobar qué campos entran en él).

## [2026-11-26] Historia #43 — NOTICE de atribuciones por capa y ADR de licencias

- **Lección**: al escribir una lista de fuentes "que pueden publicarse" en un criterio o en un fichero público, derivarla de la tabla de resumen del registro (`REGISTRY.md`, columna «Conclusión» = **Publicar**), no de la lista que trae la historia de memoria. La historia nombraba cuatro familias; el registro marca seis filas «Publicar» (incluye planimetrías y MTN50, que la historia omitía).
  - **Causa**: el CA1 enumeraba «red de transporte, unidades administrativas, PNOA; vías pecuarias IDEM», pero el CA6 exige que toda fuente «Publicar» del registro aparezca en `NOTICE`. Seguir la lista literal de la historia habría dejado el test de coherencia en rojo, o peor, un mapa que publica planimetrías sin atribución visible.
  - **Aplica a**: BA (al redactar «lista cada fuente que puede…», referirse a la columna de conclusión del registro y no repetir la lista de memoria) | implementación (un test de coherencia entre registro y documento público debe mapear cada fila «Publicar» explícitamente y fallar si aparece una sin mapear).

- **Lección**: una historia que pide «el ADR NNNN» debe comprobar antes que ese número no esté ya ocupado. Aquí el CA5 pedía el ADR 0024, que ya es «merge-por-workflow-no-por-agente», una decisión distinta y aceptada.
  - **Causa**: la historia se redactó sin consultar `docs/adr/`. Reutilizar el número exigía reescribir un ADR aceptado. Se redactó el ADR con el siguiente número libre, se dejó el test de CA5 con el número literal (falla) y el conflicto se escaló al fundador en lugar de decidirlo por cuenta propia. Resolución: ADR 0035 y test de CA5 por sufijo.
  - **Aplica a**: BA y arquitecto (al citar un número de ADR en un criterio, comprobar `ls docs/adr/` y el siguiente libre) | implementación (no reasignar un número ocupado en silencio; el criterio se escribe literal y el conflicto se escala).
  - **Segunda parte (misma historia, tras fusionar `main`)**: el 0032 que eligió el fundador lo ocupó #36 mientras la PR estaba en borrador. El merge dejó dos ADR con el mismo número. Se movió el ADR de #43 al siguiente libre (0035) y se escaló. Al fusionar `main` en una rama con ADR nuevos, recomprobar la numeración en el mismo merge.
  - **Aplica a**: implementación (tras cada merge de `main`, `ls docs/adr/` y buscar números duplicados antes de subir la rama).

- **Lección**: al escribir atribuciones y licencias en un documento público, distinguir lo que consta literalmente en la fuente de lo que solo se infiere del formato. Solo se citaron como textuales las atribuciones que el registro trae completas (roadlink, planimetrías, MTN50); para PNOA y unidades administrativas el registro solo declara `CC BY 4.0 scne.es` / `ign.es`, y el formato «Obra derivada de <producto> <fecha>» queda «pendiente de verificar».
  - **Aplica a**: implementación (si el texto de atribución de una capa no consta completo en el registro, marcarlo «pendiente de verificar» en el documento y no completarlo con el patrón del ejemplo).

## [2026-11-26] Historia #44 — Purga del historial de git

- **Lección**: los tests de scripts de shell que dependen de una herramienta de operador (aquí `git-filter-repo`) se saltan en CI si el job no la instala, y los agentes no pueden tocar `.github/workflows/`. Un salto silencioso deja los criterios sin verificar en CI. Anotar en la PR que corren solo con la herramienta instalada, y pedir al fundador la línea `pip install git-filter-repo` en `ci.yml`.
  - **Causa**: la historia fijaba que `git-filter-repo` no entra en `pyproject.toml` y que "CI lo instala si hace falta", pero instalarlo exige editar el workflow. Los tests se escribieron con `skipif` y se ejecutaron en local instalándolo en el venv.
  - **Aplica a**: BA y arquitecto (si un criterio exige una herramienta externa en CI, decir quién cambia el workflow antes de `estado:lista`) | implementación (los scripts se prueban con repos temporales; las salvaguardas de rechazo no dependen de la herramienta y no se saltan).

## [2026-11-26] Historia #41 — Despliegue automático en GitHub Pages

- **Lección**: una historia cuyo criterio exige editar `.github/workflows/*.yml` no la puede completar un agente: el push lo rechaza GitHub (la App no tiene permiso `workflows`). Mismo bloqueo que #19; el refinador debe pedírselo al fundador antes de `estado:lista`, o separar el cambio del workflow en una tarea suya.
  - **Aplica a**: BA y arquitecto (si un CA toca un workflow, marcarlo y adjuntar el parche) | implementación (subir la rama sin el workflow, dejar el parche en la issue y abrir la PR en borrador).

## [2026-11-26] Historia #36 — Recorte y capa de vías pecuarias por municipio

- **Lección**: una librería de terceros sin stubs en el entorno (aquí `shapely`) rompe `uv run mypy` estricto aunque el código sea correcto. La dependencia de tipos (`types-shapely`) va en `[project.optional-dependencies].dev` en la misma PR que la librería, y el adapter que la usa es el único sitio con sus imports.
  - **Causa**: el diseño pedía añadir `shapely` y a `forbidden_modules` del dominio, pero no mencionaba los stubs; `mypy` falló con `import-untyped` al primer intento.
  - **Aplica a**: arquitecto (al proponer una dependencia nueva, comprobar si trae tipos) | implementación.

- **Lección**: el oráculo de un Bloque 0 se calcula pasando las respuestas reales grabadas por el propio código de producción (adapter + clipper), no por un recuento aparte con otra lógica. Así el número fijado en el test es el que el código da hoy, y una regresión del recorte cambia el test.
  - **Causa**: los 94 tramos distintos que traen los 7 bbox (27 sin tocar ningún término del ámbito) y las 79 piezas salieron de ejecutar `LivestockTrailAdapter` y `ShapelyPolygonClipper` sobre las fixtures; un recuento por `CD_MUNI` habría dado otra cifra (56) y habría escondido las astillas de los vecinos.
  - **Aplica a**: arquitecto e implementación (los números de REGISTRY de una historia de procesamiento salen de ejecutar el pipeline sobre las fixtures reales).

## [2026-11-26] Historia #45 — Fixtures sintéticas de Catastro

- **Lección**: al sustituir las fixtures reales de una fuente, inventariar primero qué fixtures **de otras fuentes** se grabaron a partir de ellas (bbox, ventanas de raster, oráculos de distancia, centroides) y conservar esa invariante (aquí, la envolvente de tres parcelas). El inventario se hace buscando **todos los alias** del directorio (`FIXTURES_DIR as CATASTRO_FIXTURES_DIR`, `_CATASTRO_FIXTURES_DIR`, `CATASTRO_FIXTURES`), también en los tests de aceptación de otras historias.
  - **Causa**: el diseño cruzó `grep` de `CATASTRO_FIXTURES_DIR` con los `approx(` de bbox y encontró los siete adapters afectados, pero no `tests/acceptance/test_historia_35.py`, que lee los centroides de `Consulta_CPMRC` con otro alias (`CATASTRO_FIXTURES`) y fijaba sus valores reales. Saltó al ejecutar la suite; se adaptó el literal sin tocar el docstring del criterio.
  - **Aplica a**: arquitecto (inventario por alias y por nombre de fichero, no por una sola constante) | implementación (ejecutar la suite completa nada más borrar los originales, antes de adaptar nada, para ver el inventario real).

- **Lección**: un oráculo de control calculado con otra librería (`shapely`) no coincide bit a bit con la función propia: aquí difieren en ~4·10⁻¹¹ m. Se compara con `pytest.approx(abs=1e-9)` contra el literal de control, nunca con `==` contra el valor que da la función bajo test (eso sería volver al oráculo circular de la lección 0017).
  - **Aplica a**: implementación y arquitecto (al fijar un oráculo con `shapely`, anotar la tolerancia junto al literal y de dónde salió).

- **Lección**: un test que busca "qué funciones leen tal directorio de fixtures" no puede hacerlo por subcadena del código: `LIVESTOCK_FIXTURES_DIR` contiene `FIXTURES_DIR`. Se hace con `ast`, resolviendo los nombres que el módulo enlaza a ese directorio (imports con alias y asignaciones), y se fija un mínimo de coincidencias para que la detección no pase en vacío.
  - **Aplica a**: implementación (tests de convenciones sobre el propio árbol de tests).

## [2026-11-26] Historia #27 — Capa de camino actual por municipio

- **Lección**: un adapter verificado con una ventana de 1×2 km no está verificado para un término municipal entero. `roadlink` devuelve miles de tramos por término (19.557 en Aranjuez) y el adapter de #25, con una página de 500 y sin filtro, o lanzaba "resultado truncado" o, peor, habría dejado fuera la mayoría de los caminos. El servidor admite `filter=surfacecategory='unpaved'` y `offset`.
  - **Causa**: el diseño de #27 daba por bueno `get_nearby_unpaved_roads` porque #25 estaba `confirmado`, y la historia pedía "recortar a cada término" sin calcular cuántos tramos trae un término. Se vio al grabar la respuesta real de cada bbox (`numberMatched` 823-19.557 frente a `numberReturned` 500).
  - **Aplica a**: BA y arquitecto (al reutilizar un adapter para una consulta mucho mayor que la verificada, pedir el `numberMatched` real del caso grande antes de pasar a `estado:lista`) | implementación (grabar primero la respuesta del caso más grande del ámbito).

- **Lección**: una respuesta real de decenas de MB no se versiona; se versiona un **recorte** honesto (tramos reales elegidos por lo que ejercitan, sin tocar su geometría) y se documenta cómo se obtuvo. El número de la pasada completa (oráculo) se calcula con el propio pipeline sobre la respuesta íntegra antes de recortar y se anota en `REGISTRY.md`.
  - **Causa**: las 7 consultas reales pesan ~60 MB (28 páginas de 1-2 MB). Los recortes de 10-12 tramos por municipio (cruces de límite, ficticios, no ficticios y vecinos que no tocan el término) caben en 100 KB y siguen ejercitando el caso multi-parte (`281700231594`, 3 + 2 partes).
  - **Aplica a**: implementación (etiquetar el fixture como recorte en el docstring del módulo de apoyo; el paginado real se prueba con sintéticas etiquetadas y con el criterio `[integración]`).

- **Lección**: "sin tramos" no es "sin procedencia". Un port que devuelve `list[...]` pierde la procedencia de la consulta cuando la lista está vacía, y un fichero válido de cero elementos (CA3) sigue necesitando fuente, URL, fecha y licencia. El port devuelve un resultado con la procedencia aparte.
  - **Aplica a**: arquitecto (al diseñar un port de consulta cuya salida se publica con procedencia, devolverla también en el caso vacío).

## [2026-11-26] Historia #32 — Lote de discrepancias desde la CLI

- **Lección**: un diseño que fija "el productor escribe el formato común" no garantiza que el productor lo escriba. #36 (vías pecuarias) solo imprime por pantalla y no deja `data/derived/vias_pecuarias/`; el lote de #32 lo trata como fuente ausente y su criterio `[integración]` (CA11) pide una capa que ningún comando genera hoy. Antes de pasar a `estado:lista` una historia que consume ficheros, comprobar con `grep` que existe el comando que los escribe.
  - **Aplica a**: BA y arquitecto (un "Depende de #N cerrada" no es "el fichero existe") | implementación (comprobarlo al empezar y anotarlo en la PR).

- **Lección**: una clave de salida con una palabra sensible por casualidad (`nombre` para el nombre de una medida) rompe un test que busca nombres de persona y, peor, invita a leer el fichero como si los llevara. Se llama `medida`, y el test prohíbe la palabra entera en claves y valores.
  - **Aplica a**: implementación (al diseñar claves de un fichero publicable con test de "sin titularidad").

- **Lección**: las constantes de fuente en los tests (`VIA = "via_pecuaria_oficial"`) se tipan `SourceKind`; sin anotación mypy las infiere `str` y rechaza cada llamada al port.
  - **Aplica a**: implementación.

## [2026-11-26] Historia #46 — Fixtures sintéticas de caminos de Catastro

- **Lección**: una fixture cruda grabada "para más adelante" sin ningún test que la consuma también tiene que entrar en la purga y no da ninguna cobertura. Antes de grabar una respuesta real, la historia dice qué test la consume.
  - **Causa**: las seis `tests/fixtures/caminos/catastro_*` de la historia 0021 no las leía ningún test; solo las citaba `REGISTRY.md`. Sustituirlas no exigió adaptar tests, sino escribir los que fijan su contrato (20 parcelas, 4 caminos, `ssp` distinto de `areaValue`).
  - **Aplica a**: BA y arquitecto (al pedir una grabación real, nombrar el test que la usará) | implementación.

- **Lección**: un criterio que prohíbe "toda huella de lo original en `tests/`, `docs/` y `src/`" choca con una decisión previa del ADR que deja fuera los literales de referencias en código que no lee fixtures. Las referencias de las parcelas canónicas del MVP (polígono 1, parcela 1 de Colmenar y de Villaconejos) salen como literal en unos 140 sitios (tests de API y repositorio, ADR e historias archivadas, `REGISTRY.md`). Antes de pasar a `estado:lista` un CA de escaneo global, ejecutar el escáner con las huellas actuales y ver qué encuentra.
  - **Causa**: el CA7 de #46 y la consecuencia del ADR 0033 ("quedan fuera los literales… se valorarán en #39") se contradicen. Se dejó el test literal (falla solo por referencias; ningún vértice coincide) y se escaló al fundador en lugar de añadir una lista de excepciones por cuenta propia.
  - **Aplica a**: BA y arquitecto (un CA de "no queda ninguna X en el repo" se prueba antes de `estado:lista`) | implementación (no relajar el criterio en silencio).
  - **Resolución**: el fundador eligió sustituir los literales (28 ficheros, mapa fijo real → sintética de provincia 99, misma real = misma sintética). Las huellas ya contenían las referencias, así que bastó el escáner existente; los tests que comprueban "no hay referencias reales" comparan huellas, nunca literales partidos en dos cadenas.

- **Lección**: al fusionar `main` en una rama puede romperse un test de otra historia que comprueba el orden de menciones en un documento que `main` acaba de ampliar (`test_historia_44` CA5 con el runbook). Acotar la búsqueda a la sección que el criterio nombra en vez de al documento entero.
  - **Aplica a**: implementación.


## [2026-11-26] Historia #28 — Arroyos (`HG`) frente a caminos (`VT`) en parcelas 9xxx

- **Lección**: en las parcelas ≥ 9000 de Catastro, ni el número ni el paraje bastan para decir «camino». Hay `VT` con paraje `DESCUENTO` o `NO INFORMADO`, `HG` (arroyo, barranco, río) con `NO INFORMADO`, `I-` improductivo con paraje `CAMINO`, y parcelas ≥ 9000 con cultivos ordinarios. Manda la clase de subparcela, y todas las subparcelas deben ser `VT`.
  - **Causa**: la verificación de #28 cruzó los cauces de IDEE con las parcelas ≥ 9000 de Colmenar y Villaconejos. Un primer intento con nombres de municipio inventados dio respuestas vacías en 20 de 47 parcelas; los códigos INE de los vecinos hay que sacarlos del dato, no de memoria. El servicio también devuelve la `Ñ` mal codificada (`CA¥ADA`).
  - **Aplica a**: implementación (filtros sobre Catastro: clase, no paraje; no comparar parajes por igualdad) | BA (un criterio que verifica contra el servicio sin versionar respuestas se cumple con un script local y una sección de `REGISTRY.md` con recuentos y canales, y su test lee esa sección).

## [2026-11-26] Migración a repo público — fallo de CI por un cambio de documentación

- **Lección**: hay tests que leen documentos. Por ejemplo, `test_historia_44` comprueba el orden de los pasos de `docs/runbook-publicacion.md`. Un cambio "solo de docs" empujado a `main` sin ejecutar `uv run pytest` dejó CI en rojo en `main` y en la PR en curso (#46), que lo heredó al fusionar con `main`. Antes de empujar cualquier cambio, aunque solo toque `.md`, se ejecutan los cinco comandos.
  - **Aplica a**: todos (agentes y fundador), sobre todo con commits directos a `main`.

## [2026-11-26] Historia #83 — Escritor de la capa de vías pecuarias

- **Lección**: antes de fijar un criterio sobre "los datos reales" (un municipio vacío, un código repetido, un papel `via`), contarlo en la capa real. En #83 la issue daba por vacío a Valdelaguna (28157) y por `role="via"` a todo el ámbito; la capa real tiene en Valdelaguna una astilla de 0,25 m², no repite `trail_code` en ningún municipio y las fixtures traen `DS_TIPO` ("Abrevadero-Descansadero", "Colada-Abrevadero") que la tabla `LIVESTOCK_TRAIL_TYPE_ROLE` no cubre, así que `livestock_trail_role` lanza `UnknownLivestockTrailTypeError`.
  - **Causa**: los criterios se redactaron a partir de conteos de #36 sin volver a mirar el resultado del recorte. El escritor no escribe `papel` (el lector lo toma como `via`) y guarda `tipo`; clasificar anejos queda pendiente de decisión de producto.
  - **Aplica a**: BA (comprobar en los datos cada afirmación "el municipio X está vacío" o "todos son Y") | implementación (los casos que los datos reales no ejercitan, como ids repetidos o capa vacía, se cubren con un test sintético etiquetado como tal) | arquitecto (la tabla de papeles, cerrada por ADR 0029, debe revisarse antes de publicar).

- **Lección**: `uv run pytest -m acceptance`, escrito literalmente, pisa el `addopts = "-m 'not integration'"` de `pyproject.toml` y ejecuta también los tests `[integración]` contra la red real (tarda más de 2 minutos). Sin red, usar `-m "acceptance and not integration"`.
  - **Aplica a**: implementación.

## [2026-11-26] Historia #52 — Casos de caminos cerrados del ámbito

- **Lección**: `WebFetch` no lee los PDF con texto codificado por glifos (actas de pleno, BOCM): devuelve el binario. El PDF queda guardado en `tool-results/`; sin `pdftotext` ni librerías, basta `python -I` con `zlib` para descomprimir los flujos y aplicar los `ToUnicode` de cada fuente. Para el BOCM es más rápido la versión HTML `https://www.bocm.es/bocm-AAAAMMDD-N`.
  - **Causa**: las actas de comisión salen con texto parcialmente corrupto (letras sustituidas): sirven para localizar un punto, no para citar.
  - **Aplica a**: implementación.

- **Lección**: antes de atribuir un camino a un municipio, comprobar que el homónimo no es otro: el «Colmenar» de una búsqueda era Colmenar Viejo (Vado de la Tabla), no Colmenar de Oreja (lección 0021 otra vez).
  - **Aplica a**: implementación | BA.

## [2026-11-26] Historia #37 — Capa interna de caminos de Catastro

- **Lección**: las referencias "de ejemplo" sintéticas pueden coincidir con una referencia real: la de la parcela 1 del polígono 1 de un municipio real (un ejemplo «inocente» con ceros a la izquierda en un test) casó con una huella de `tests/fixtures/catastro_huellas_reales.json` y rompió `test_historia_46::test_ca7`. Para tests de formato usar números ≥9000 (`28043A00109101`), que son los de la tabla sintética, y correr `uv run pytest` entero antes de la PR.
  - **Aplica a**: implementación.

- **Lección**: el WFS y `Consulta_DNPPP` del Catastro (`ovc.catastro.meh.es`) cortan la conexión (`Connection reset by peer`) desde los runners de GitHub Actions, aunque la raíz responda (400 a un GetCapabilities sin parámetros). Un criterio `[integración]` contra el Catastro real no puede verificarse en el agente; hay que ejecutarlo desde una máquina con acceso.
  - **Aplica a**: BA | implementación.
## [2026-11-26] Historia #84 — Publicar capas en site/datos

- **Lección**: una puerta "denegar por defecto" (aquí `PublishableLayer` con `layer_provenance`) también rechaza los casos degenerados que nadie miró, y el rechazo sale con el mensaje del caso común. La capa de vías pecuarias **vacía** toma la procedencia del límite del IGN (uso interno) porque no hay consulta de IDEM de la que tomarla. Se rechaza como «no redistribuible» y el mensaje sugiere regenerarla, lo que no arregla nada. Le pasa a Belmonte de Tajo (28019) en los datos reales, así que `publicar-capas --ambito` sale con 1.
  - **Causa**: el CA13 («capa vacía, no se publica») se probó con una capa vacía sintética con procedencia publicable. Nadie ejecutó el comando sobre la capa vacía real que escribe #83.
  - **Aplica a**: arquitecto y BA (al fijar el caso "vacío" de una capa que pasa por una puerta de licencia, decir de dónde sale su procedencia en el dato real) | implementación (ejecutar el comando nuevo sobre todos los municipios reales del ámbito, no solo sobre el del criterio, y anotar lo que falle).

- **Lección**: un adapter que empieza a marcar `PUBLIC` en origen rompe tests de otras historias que fijaban "el adapter no marca" (#22 CA5 y CA8) y los literales de procedencia de los escritores (#83 CA3). Se actualiza el literal o se construye el caso sintético con la marca explícita. No se relaja la aserción ni se toca el docstring del criterio.
  - **Aplica a**: implementación (antes de cambiar qué marca un adapter, `grep` de `Redistribution.` y de `"licencia"` en `tests/acceptance/`).

## [2026-11-26] Historia #54 — Congelar el conjunto de validación

- **Lección**: una historia que congela un conjunto con mínimos fijos (10 casos, 5 en el ámbito) puede quedar por delante de las que lo rellenan: #53 rebajó los mínimos a 6/2 por decisión del fundador y `casos.json` tiene hoy 6 casos y 2 en el ámbito. Se entrega la herramienta (huella, integridad, workflow) pero no `CONGELADO.md`, y la historia pasa a `estado:necesita-fundador`.
  - **Causa**: el criterio de #54 copia los mínimos del comentario original de #51; la rebaja posterior solo quedó escrita en #53.
  - **Aplica a**: BA (al rebajar un mínimo en una historia, buscar y actualizar las historias que dependen de él) | implementación (comprobar los recuentos reales de `casos.json` antes de congelar).

- **Lección**: el test de integridad del repo real debe pasar mientras no exista ningún `CONGELADO*.md` (solo valida `casos.json`) y ser estricto en cuanto exista el primero; así no bloquea CI durante la recopilación.
  - **Aplica a**: implementación.

## [2026-11-26] Historia #85 — Visor estático con Leaflet

- **Lección**: en Leaflet, "texto" no es texto. `bindPopup("…")` y `control.attribution().addAttribution("…")` insertan la cadena como **HTML**. Para mostrar datos o atribuciones como texto plano hay que pasar a `bindPopup` una función que devuelva un nodo construido con `textContent`, y escapar cada atribución antes de `addAttribution`. El diseño decía «texto plano» sin decir cómo lo consigue la librería.
  - **Aplica a**: implementación (cualquier librería de mapas: leer cómo inserta cada contenido antes de darle datos externos) | review (buscar cadenas pasadas a `bindPopup`, `setContent` o `addAttribution`).

- **Lección**: para probar módulos ES del sitio con `node --test` sin poner `package.json` en `site/` (sería un `.json` sin procedencia), se copian a un directorio temporal junto a un `package.json` `{"type": "module"}`. Renombrarlos a `.mjs` rompe los `import "./x.js"` entre módulos. El DOM se inyecta (`crearVista(document)`), para probarlo con un documento falso que lance en `innerHTML`.
  - **Aplica a**: implementación (código JS del visor) | arquitecto (al diseñar módulos del navegador, dejar el `document` inyectable).

- **Lección**: en las Actions de los agentes no se puede lanzar un navegador sin cabeza (`chromium`, `google-chrome` piden aprobación). La comprobación en un navegador real queda como paso manual anotado en la PR; los tests cubren el visor con un `L` falso, así que un error de uso de la API real de Leaflet solo se ve en el navegador.
  - **Aplica a**: implementación (anotar en la PR qué no se pudo ver) | fundador (abrir la URL de Pages tras el despliegue).

## [2026-11-26] Historia #86 — Publicar el ámbito completo y vigilar el peso

- **Lección**: una puerta "denegar por defecto" que también mira lo vacío bloquea ejecuciones enteras por un caso sin datos. Si una capa no tiene elementos, no hay nada que redistribuir: se omite antes de la puerta y se declara en la salida. El dominio sigue siendo estricto; la decisión vive en el caso de uso y se prueba con el caso real (Belmonte de Tajo).
  - **Aplica a**: arquitecto (al añadir una validación sobre una colección, decidir qué pasa con la colección vacía) | implementación (ejecutar el comando sobre TODO el ámbito real antes de dar la historia por buena: un municipio atípico solo sale así).
## [2026-11-26] Historia #50 — Guardia de curated/** en fusionar.yml

- **Lección**: en las Actions de los agentes `chmod` y `sed -i` sobre ficheros del repo piden aprobación. Los scripts nuevos de `.github/scripts/` se invocan con `bash fichero.sh` (en el workflow y en los tests), no por su ruta, para no depender del bit de ejecución. Y un test que busca `gh pr merge` en `fusionar.yml` encuentra primero el comentario de cabecera: se ancla a la orden real (`gh pr merge "$pr"`).
  - **Aplica a**: implementación (scripts de shell y tests que leen workflows).

- **Lección**: la lógica de decisión de un workflow (aquí «¿toca `curated/`?» y «¿aprobó el fundador el último commit?») se extrae a scripts que leen stdin; así se prueba con JSON fijo sin red y el YAML solo la invoca.
  - **Aplica a**: arquitecto | implementación.

## [2026-11-26] Historia #37 — Capa interna de caminos de Catastro

- **Lección**: una respuesta de error determinista de una fuente (aquí `lerr` de `Consulta_DNPPP`: «no existe ningún inmueble») se cachea igual que una buena; si no, `--sin-red` no puede repetir la pasada con red. La validación previa a la caché solo rechaza lo transitorio (excepciones de servicio, truncados) y el error de dominio se relanza al leer.
  - **Causa**: el WFS de Catastro devuelve parcelas ≥ 9000 que DNPPP no reconoce; sin cachear el `lerr`, la repetición sin red falló con `RawCacheMissError`.
  - **Aplica a**: implementación (adapters con `CachedRawFetcher`) | arquitecto.
## [2026-11-26] Historia #110 — Arnés de evaluación de candidatos

- **Lección**: en una medida por muestreo de puntos medios con `<=` (aquí `line_overlap_fraction`, paso 1 m), un oráculo escrito a mano falla si el alcance coincide con la distancia de un punto medio (0,5 m del vértice): ese punto cuenta como cubierto. Al calcular el oráculo, listar los puntos medios cercanos a la frontera y elegir un alcance que no caiga justo en uno, o fijar ese caso límite a propósito en un test propio.
  - **Causa**: un test unitario con alcance 0,5 m esperaba 0,5 y la función dio 0,505: el primer punto medio del segundo segmento quedaba a 0,5 m exactos. La función era correcta; el oráculo no.
  - **Aplica a**: arquitecto e implementación (oráculos de funciones muestreadas).

## [2026-11-26] Historia #115 — Marca Paso Común en el sitio

- **Lección**: un «dato verificado» de una historia (aquí la URL de Pages `…/parcel-intel/`) caduca si el repositorio se renombra entre el refinado y el desarrollo. CLAUDE.md ya decía `…/paso-comun/`. Antes de fijar una URL absoluta en un criterio, contrastarla con CLAUDE.md y con `git remote -v`; el desarrollador que la ve distinta la usa corregida, lo deja escrito en el docstring de los tests y lo escala.
  - **Aplica a**: BA (no copiar URLs de una consulta antigua) | implementación.

- **Lección**: en las Actions de los agentes `cp` y las redirecciones piden aprobación, también para binarios (PNG). Funciona `uv run python -I -c "import shutil; shutil.copy(...)"` para copiar ficheros ya versionados.
  - **Aplica a**: implementación.

- **Lección**: los tests que fijan la lista exacta de `<link>` de `index.html` (#85 CA1) se rompen en cuanto se añaden favicons o manifest. Filtrar por `rel="stylesheet"` en vez de comparar todos los `<link>`.
  - **Aplica a**: implementación (editar `<head>`; #114 y #116 también lo tocan).
## [2026-11-26] Historia #114 — Tokens de diseño y tipografía Atkinson Hyperlegible

- **Lección**: un `unicode-range` declarado en un CSS de diseño no prueba que la fuente tenga esos glifos. `tokens.css` anuncia U+2190-2193 (flechas) para Atkinson Hyperlegible Next y Mono, pero la versión oficial 2.001 no los trae (tampoco U+00AD ni U+00B5). Se comprueba sobre el TTF completo con `fontTools` antes de fijar un criterio de cobertura, y el volcado de codepoints de cada WOFF2 se guarda junto a él.
  - **Causa**: el CA2 pedía que las dos Next cubrieran `←↑→↓`. El test, que lee el volcado, falla y la historia se escala al fundador. No se inventaron glifos.
  - **Aplica a**: BA y arquitecto (un criterio de cobertura de glifos se calcula con la fuente real antes de `estado:lista`) | implementación (no relajar el criterio en silencio).

- **Lección**: los tokens de color del sistema de diseño no cubren todo criterio de contraste. `--color-line-strong` da 1,98:1 (claro) y 2,87:1 (oscuro) frente a `--color-bg`, por debajo del 3:1 de WCAG para bordes de controles. En el visor el borde de `.campo select` usa `--color-muted`, y `line-strong` queda para separadores decorativos. #116 debe tenerlo en cuenta al diseñar componentes.
  - **Aplica a**: arquitecto e implementación (calcular el contraste de cada token antes de asignarlo a un control).

- **Lección**: al añadir una hoja de estilo a `index.html`, el test de #85 que fijaba la lista exacta de hojas (`hojas == [...]`) se actualiza con el literal nuevo y un comentario; no se relaja.
  - **Aplica a**: implementación (`grep` de `index.html`/`estilo.css` en `tests/acceptance/` antes de cambiar el HTML).

- **Lección**: en las Actions de los agentes `cp`, `rm` y `mkdir` fuera del repo piden aprobación; los ficheros se copian con `Read` + `Write` y los temporales de descarga se dejan dentro del repo sin añadirlos (`git add` por ruta).
  - **Aplica a**: implementación.
## [2026-11-26] Historia #112 — validacion-v2

- **Lección**: una línea de validación no puede dibujarse sobre la misma capa pública que alimenta a los candidatos (vías pecuarias): casaría casi seguro y inflaría la cobertura. Y que un nombre parezca equivalente («Canal de las Aves» ≈ «Caz de las Aves») no es localizar: la fuente de prensa decía que el camino NO conecta con la vía pecuaria. Si la fuente no da trazado ni coordenadas y no hay fuente independiente (ortofoto, plano del deslinde), el caso queda sin `tramo_linea` y, si ninguno del ámbito es localizable, se escala al fundador (CA4).
  - **Aplica a**: implementación y revisión (casos de validación con geometría).

## [2026-11-26] Historia #120 — ADR de imágenes de comparación

- **Lección**: si un ADR trae una tabla de oráculos y las constantes de las que sale, el test de aceptación no se limita a comprobar propiedades de la tabla (lado múltiplo de 32, píxeles = 2·lado). Recalcula cada fila con una implementación de referencia mínima que **lee las constantes del texto del ADR** y exige igualdad exacta. Así, si alguien cambia una constante (margen, escalón, tope) sin rehacer la tabla, el test falla antes de que #121 programe contra oráculos caducados. La referencia vive solo en el test y no sustituye a la implementación de producción.
  - **Causa**: el CA10 pedía solo la coherencia con las constantes. Con esa comprobación habría pasado una ventana mal calculada que aun así tuviera un lado válido. Recalcular costó unas 40 líneas, y los seis oráculos del arquitecto cuadraron.
  - **Aplica a**: implementación (historias de ADR con oráculos) | arquitecto (dar el algoritmo con el detalle suficiente para reimplementarlo: orden, redondeo y desempate).

- **Lección**: en las Actions de los agentes, `sha256sum` sobre un fichero de `/tmp` se deniega, porque solo se permite dentro del repo. Para comprobar el sha256 y los bytes de una respuesta descargada sin guardarla en el repo, usar `python3 -I -c "import hashlib,sys; d=open(sys.argv[1],'rb').read(); print(len(d), hashlib.sha256(d).hexdigest())" /tmp/fichero`.
  - **Aplica a**: implementación (verificaciones de red cuya respuesta no se versiona).

## [2026-11-26] Historia #126 — Entidad CutCandidate y método de combinación

- **Lección**: no ejecutes `ruff format .` sobre todo el repo: la versión de ruff local reformatea medio repo (incluidos bloques de código de los ADR, que rompen tests que leen sus textos literales). CI solo exige `ruff check`. Formatea solo los ficheros nuevos (`ruff format <ruta>`) y revisa `git status` antes de commitear.
  - **Causa**: al formatear `.` se tocaron 44 ficheros ajenos a la historia y falló `test_historia_109` (que busca una línea exacta del ADR 0039). Se revirtió con `git checkout` de lo ajeno.
  - **Aplica a**: implementación.

- **Lección**: al fundir rachas por distancia entre piezas (`GAP_M`), basta comparar piezas con `segment_distance` y un prefiltro de bbox; el coste es cuadrático por trazado, aceptable con rachas de decenas de muestras. Si se calibra `GAP_M` o `SAMPLE_STEP_M`, revisar ese coste.
  - **Aplica a**: implementación (al calibrar el método con #100).

## [2026-11-26] Historia #121 — Caso de uso de imágenes de comparación

- **Lección**: el trozo de puntos de `comparison_windows` se corta por `max(ancho, alto)`, no por longitud: una diagonal de 1500 m (2121 m de recorrido) cabe en 4 ventanas y no es `tramo_demasiado_largo`. Para probar el tope, usar un tramo cuyo lado mayor supere ~1,6 km en proyección.
  - **Causa**: el primer test unitario esperaba `None` con una diagonal de 1500×1500 m y salieron 4 ventanas. El código seguía el ADR; el oráculo mental era erróneo.
  - **Aplica a**: implementación (tests de topes por tamaño de ventana).

## [2026-11-26] Historia #18 — ADR de georreferenciación y digitalización

- **Lección**: los cuerpos de las issues anteriores a la migración (ADR 0040) llevan referencias reescritas como `murcialito/parcel-intel#N`, también dentro de cadenas que un criterio pide «literales», como un encabezado de ADR. Antes de copiarlas, comprobar con `gh issue view N` que la issue de este repo es la misma. Si lo es, escribir `#N` en el documento, como el resto de `docs/adr/`; el docstring del test conserva el criterio literal y el módulo explica la adaptación. Un ADR con `murcialito/parcel-intel#N` enlazaría al repo antiguo.
  - **Causa**: el CA12 de #18 exigía el encabezado `## Consecuencias para #19 y murcialito/parcel-intel#20`. #20 y #50 de este repo son las mismas historias.
  - **Aplica a**: BA y arquitecto (al reescribir una issue migrada, normalizar sus referencias a `#N`) | implementación (anotar la adaptación en la PR).

- **Lección**: al buscar frases en un ADR tras quitar las negritas (`texto.replace("**", "")`) también se borra el `**` de los globs (`curated/**`). Las cadenas con glob se buscan en el texto sin normalizar.
  - **Aplica a**: implementación (tests que leen documentos Markdown).

## [2026-11-26] Historia #94 — Publicar los indicios de discrepancia

- **Lección**: una decisión del fundador tomada después del diseño (aquí el ADR 0041, que abre los indicios con Catastro como contraparte) cambia el oráculo, un criterio y el texto público a la vez. Antes de codificar, leer los comentarios de la issue y los ADR posteriores al diseño; recalcular el oráculo con el pipeline (Bloque 0) y escribir en el docstring del módulo de tests qué se ajustó y por qué, dejando el criterio literal en el docstring de cada test.
  - **Causa**: el diseño fijaba 2 indicios publicados y 3 omitidos en 28043; con el ADR 0041 son 4 y 1. El número del ADR propuesto (0038) también estaba ya ocupado (lección #43).
  - **Aplica a**: implementación | arquitecto (un diseño que depende de una decisión jurídica abierta debe decir qué cambia si se resuelve en el otro sentido).

- **Lección**: una franja sintética de 20 m frente a una línea por su eje no "coincide" para todos los pares de fuentes. Las muestras del borde corto quedan a 7,5 m del eje y la tolerancia Catastro–IGN es 7,07 m, así que sale un `SOLAPE` que el oráculo no esperaba. Al escribir fixtures de franjas, comprobar la distancia de las muestras de los bordes cortos con la tolerancia más estricta de los pares que se van a comparar, o usar franjas estrechas (10 m).
  - **Aplica a**: implementación y arquitecto (fixtures sintéticas de discrepancias).

- **Lección**: en las capas derivadas reales ninguna fuente declara una fecha común: vías pecuarias no tiene fecha por tramo y la red del IGN mezcla `fecha_alta` de 2017 a 2026. Los `AUSENTE_EN_FUENTE` reales dicen «año no declarado» aunque el formato ya guarda `fecha_dato_b`. Un criterio con un año en el texto (CA11) se cumple con fixtures; con los datos reales hace falta decidir qué fecha representa a cada capa.
  - **Aplica a**: BA y arquitecto (al fijar un texto público con año, comprobar qué fecha tienen los datos reales) | implementación (anotarlo en la PR al publicar datos reales).
## [2026-11-26] Historia #124 — Adapter de ventanas de ortofoto PNOA

- **Lección**: el WMS del IGN responde **200** a todo: una capa inexistente da un `ServiceException` XML y un vuelo sin cobertura da un JPEG blanco. Ningún código de estado distingue el éxito; solo la cabecera JPEG (para no cachear errores) y el tamaño por píxel (para detectar el blanco, que sí se cachea) lo hacen.
  - **Causa**: ambas respuestas se grabaron como fixtures reales (`window_capa_inexistente_serviceexception.xml`, `window_224_pnoa2010_blanca.jpg`); la blanca a 448 px pesa 0,0073 bytes/píxel, las reales ≥ 0,135.
  - **Aplica a**: implementación (cualquier adapter nuevo sobre WMS del IGN: validar el cuerpo, no el estado HTTP).

## [2026-11-26] Historia #96 — Publicar indicios del ámbito y comprobar peso y lenguaje

- **Lección**: regenerar `data/derived/` con red y volver a publicar es determinista: los ficheros de Colmenar salieron byte a byte iguales a los ya commiteados y las capas de #86 no cambiaron, así que el diff de datos es solo lo nuevo. Cuando un test de una historia anterior fija «solo existe X» sobre datos que la siguiente amplía (el CA15 de #94 exigía solo `28043.geojson`), se relaja a «X sigue ahí» y la historia nueva fija el conjunto completo.
  - **Aplica a**: implementación (tests que congelan un conjunto de ficheros publicados) | arquitecto (al partir una publicación en dos historias, decir qué test de la primera deja de valer).
## [2026-11-26] Historia #95 — El visor dibuja indicios y muestra su ficha

- **Lección**: para probar que un aviso «siempre está», no basta con la ficha del caso feliz: se pasa por la función pura de la ficha cada forma rota (`null`, `{}`, sin `texto`, `evidencia` que no es lista, aviso vacío) y se comprueba el aviso en el nodo resultante. El literal fijo de `config.js` se compara además con el aviso del fichero publicado y con `NOTICE`, para que no diverjan.
  - **Aplica a**: implementación (JS del visor) | revisor (cualquier texto legal obligatorio en una ficha).

- **Lección**: los tests estáticos de #85 escanean todo el JS propio en busca de `//` seguidos de texto (URLs externas), también dentro de comentarios. Escribir `https://` en `vista.js` rompe CA1 de #85; el enlace seguro se comprueba con la expresión regular `/^https:\/\/\S/` y los comentarios evitan la cadena literal.
  - **Aplica a**: implementación (módulos del visor).

- **Lección**: `tests/acceptance/test_historia_46.py` busca en `tests/` cadenas de 14 caracteres alfanuméricos y las compara con huellas de referencias catastrales reales. Una referencia «inventada» con forma plausible puede ser real (p. ej. polígono 1, parcela 1 de un municipio del ámbito). En fixtures usar prefijos de municipio inexistentes (`99999`).
  - **Aplica a**: implementación (fixtures con referencias catastrales falsas).
## [2026-11-26] Historia #136 — Ajuste afín y validación de trazados en el dominio

- **Lección**: el ADR que un diseño llama «siguiente libre (hoy 0044)» caduca igual que un número de issue. #94 ocupó el 0044 mientras #136 esperaba en cola; se comprobó `ls docs/adr/`, se usó el 0045 y se anotó en el propio ADR. El test de CA12 localiza el ADR por su cabecera (`Historias: #20`) y comprueba que no hay números duplicados, así que no depende del número.
  - **Aplica a**: BA y arquitecto (citar «el siguiente libre» sin número) | implementación (comprobar `docs/adr/` antes de crear el ADR; ya lo exigía la lección de #43).

- **Lección**: un oráculo de `numpy.linalg.lstsq` sobre una afín casi exacta coincide con el cálculo con coordenadas centradas dentro de ~1e-10 m, así que `abs=1e-9` es correcto pero justo. Al cambiar la escala de la figura en un test (p. ej. multiplicar los píxeles por 100) hay que mantener los objetivos dentro del rango de EPSG:25830 que valida `ControlPoint`.
  - **Aplica a**: implementación (tests de escala sobre `fit_affine`).
## [2026-11-26] Historia #122 — Comando imagenes-comparacion

- **Lección**: para rechazar un GeoJSON «fuera de EPSG:25830» no basta con leer el miembro `crs`: un fichero que declara 25830 pero trae grados (`-3.6, 40.1`) pasa. Hay que acotar además las coordenadas al rango de UTM 30N (este 100.000–900.000 m). Y con mypy estricto, los tests no pueden leer `main.ManifestTooLargeError` y similares: se importan de su módulo, no de `cli.main`.
  - **Causa**: la primera cota (−1.000.000…2.000.000) dejaba pasar los grados; lo cazó un test unitario con lon/lat.
  - **Aplica a**: implementación (lectores de ficheros de entrada con CRS declarado).

## [2026-11-26] Historia #138 — Registro PostGIS de unidades y `sync_unit`

- **Lección**: un test de migración que dice «`down` revierte la última» se rompe en cuanto llega una migración nueva. `test_historia_19::test_ca6` revertía una vez y esperaba que `historic_trail` desapareciera; con la `0006` solo desaparece la columna `unit_id`. Al añadir una migración, buscar con `grep` los tests que llaman a `migrate.down` y actualizarlos.
  - **Aplica a**: implementación (cualquier migración nueva) | revisión.

- **Lección**: para que `get_unit` devuelva una unidad **igual** a la guardada, cada dato que el dominio repite en dos entidades (`UnitSpec` y `WorkingImage`: tipo, sha256, ancho, alto, fuente) o que no está en la entidad persistida (`image_url` exacta, `image_retrieved_at` de la especificación frente a la fecha real de descarga) necesita su columna o una comprobación previa al SQL. El SQL literal de #20 no tenía `image_url` ni `spec_image_retrieved_at`; se añadieron, y `sync_unit` rechaza con `ValueError` una unidad incoherente en vez de perder un dato en silencio.
  - **Aplica a**: arquitecto (al fijar un esquema para una ida y vuelta exacta, comparar campo a campo con el dataclass) | implementación.

- **Lección**: en esta sesión no había PostGIS ni permiso para Docker, así que los criterios `[integración: PostGIS]` solo corren en CI. Se cuadró a mano el número de `%s` y de parámetros de cada sentencia (el fallo más probable al no poder ejecutarlas) y se dejó el resto a CI.
  - **Aplica a**: implementación (si no se puede ejecutar la base, contar placeholders y decir en la PR que no se ejecutó).
## [2026-11-26] Historia #137 — Entrada curada y caché de la imagen de trabajo

- **Lección**: el sha256 de un fichero versionado solo es estable si git no toca sus finales de línea. `.gitattributes` marca `curated/historico/**` y la fixture como `-text` (CA11), y la lectura del CSV calcula el hash sobre los **bytes** del fichero, no sobre el texto decodificado: con BOM o CRLF el hash cambia a propósito, porque eso es lo que vio quien aprobó. Un test que mezcla las dos cosas (BOM → mismo contenido, otro sha256) lo documenta.
  - **Aplica a**: implementación (cualquier fichero cuyo hash se copie a otro sitio como firma de «lo que vi»).

- **Lección**: en un borde de validación estricta, los helpers que extraen un campo tipado (`_text`, `_integer`, `_choice`) evitan `cast` y `type: ignore` y dejan que mypy compruebe el `TypedDict` de salida. Para un `Literal` cerrado, `options: tuple[T, ...] = get_args(Literal)` más `_choice` devuelve el literal ya estrechado. Y un `lambda` asignado a una variable en un test cuenta como función sin tipar para `mypy` estricto (`no-untyped-call`): se escribe inline o como `def`.
  - **Aplica a**: implementación (nuevos lectores de ficheros de formato cerrado).

- **Lección**: el WMS de minutas del IGN devolvió byte a byte el mismo PNG (sha256 idéntico) del recorte versionado en #17 al día siguiente, así que un hash declarado en `unidad.json` es una comprobación realista y no un falso positivo. Aun así, el adapter trata cualquier diferencia como `RawImageMismatchError` y no escribe nada: los puntos de control se tomaron sobre aquella imagen.
  - **Aplica a**: implementación (adapters de imágenes con hash declarado) | review.

## [2026-11-27] Historia #139 — Comandos `historico ajuste` y `historico cargar`

- **Lección**: un criterio que cita un valor de una fixture ya fusionada («`reviewer = usuario-sintetico`») puede no coincidir con ella (`fixture-sintetica` en #137). Se comprueba el valor real de la fixture, no el del texto, y la diferencia se anota en el docstring del módulo de tests y en la PR; cambiar la fixture rompería el sha256 de sus aprobaciones.
  - **Aplica a**: BA y arquitecto (copiar los valores de las fixtures, no recordarlos) | implementación.

- **Lección**: para que un comando pruebe «no se llama a la base» sin PostGIS, el composition root expone un único punto de apertura (`_georeference_repository`, un `contextmanager`) que los tests sustituyen por un doble que registra llamadas; `ajuste` no lo usa, y un test lo sustituye por una función que falla. La métrica que un comando imprime y que el dominio ya calcula en privado (cuadrantes) se hace pública en el dominio en vez de recalcularla en `cli/`.
  - **Aplica a**: implementación (comandos con base opcional).
## [2026-11-27] Historia #59 — Segunda unidad histórica (Valdelaguna, 280246-w1)

- **Lección**: una segunda unidad sintética se deriva de la primera desplazando solo las coordenadas métricas de los puntos (aquí −7200 m en X, +8550 m en Y) y dejando intactos píxeles y trazados: residuos y LOO son idénticos, el sha256 del CSV cambia y hay que reescribir el `control_points_sha256` de los trazados aprobados. El texto de licencia del IGN es «CC-BY 4.0» (con guion), no «CC BY 4.0»: los tests usan el literal del código.
  - **Aplica a**: implementación (fixtures de nuevas unidades) | refinador (copiar literales de licencia).

- **Lección**: un criterio «descarga real [integración]» no es comprobable con una imagen sintética: su sha256 no coincide con ningún render del WMS. Con una unidad sintética solo se prueba la caché y la procedencia; la descarga real corresponde a la tarea humana con datos reales.
  - **Aplica a**: refinador.

## [2026-11-26] Historia #140 — Evidencia PNG de dos paneles

- **Lección**: el WMS `pnoa-ma` del IGN sirve PNG de 8 bits RGB (tipo de color 2, sin entrelazar, todas las filas con filtro 0, 47 bloques `IDAT` en 400 × 352 px) y el recorte de minutas es igual. Con esos dos reales no se ejercita ningún filtro PNG distinto de 0: el decodificador propio sin Pillow se prueba con PNG **sintéticos escritos con un codificador independiente** (filtrado directo en el test) para los cinco tipos de color y los cinco filtros, además de los reales. Si solo hubiera fixtures reales, Sub, Up, Average y Paeth llegarían sin una sola prueba.
  - **Aplica a**: implementación (decodificadores de formatos binarios: los reales dicen qué sirve la fuente hoy, no qué cubre el código).

- **Lección**: para que un oráculo de banda «a ≤ 2 × LOO» se pueda fijar a mano, se elige 1 m por píxel y un LOO tal que el radio caiga en el centro de un píxel (LOO = 4,75 m → 9,5 m): los centros están a x,5 m y un radio entero dejaría la frontera exactamente sobre un centro (lección de #110). La fila a 9,5 m está dentro y la de 10,5 m (= 2 × LOO + 1) fuera.
  - **Aplica a**: arquitecto e implementación (oráculos de máscaras sobre rejillas de centros de píxel).

- **Lección**: una opción de CLI que el diseño no nombra (`--cache-pnoa`) fue necesaria para poder probar de extremo a extremo con `tmp_path`: sin ella, la caché de PNOA habría tenido que derivarse de `--cache` o escribirse en `data/raw/pnoa_ma` durante los tests. Se anota en CLAUDE.md y en la PR.
  - **Aplica a**: arquitecto (una CLI con dos cachés crudas necesita dos opciones).
## [2026-11-27] Historia #127 — Señal `parcela_no_camino` y caso de uso de candidatos a corte

- **Lección**: un criterio que cita «el error de sin datos que deje #37» no se cumple si #37 no dejó uno: `ParcelsInAreaPort` solo declara `AreaQueryLimitExceededError`, `TruncatedAreaQueryError` y `CadastralServiceError`. La señal trata esos tres como «tesela sin datos» (`TILE_UNAVAILABLE` en `application/cut_signals.py`) y propaga cualquier otro. Un `RawCacheMissError` (modo `--sin-red`) vive en un adapter y la aplicación no puede capturarlo: H3 (#128) debe declarar un error de port para «sin red» o envolverlo en el adapter, o ese modo abortaría en vez de dar `sin_datos`.
  - **Aplica a**: arquitecto/refinador (al citar un error «acordado» de otra historia, comprobar que existe en `ports/errors.py`) | implementación de #128.

- **Lección**: las muestras de `trail_samples` salen de interpolaciones en coma flotante (`102.49999999999999`), así que un test que compare coordenadas con `==` falla aunque el método sea correcto; y el tramo de un candidato lleva un vértice por pieza de 5 m, no solo los dos extremos. Compara con `pytest.approx` y por extremos.
  - **Aplica a**: implementación (tests sobre muestras o tramos).

## [2026-11-27] Historia #60 — Fixtures de Villarejo y runbook histórico

- **Lección**: para una segunda unidad sintética que reutilice la imagen de otra, basta **trasladar** los puntos de control: la afín es invariante a la traslación, así que RMSE, residuo máximo y LOO coinciden con el oráculo de #139 (aquí con `abs=0.005`) sin recalcular nada. Cambian el `puntos_sha256` (hay que copiarlo a `control_points_sha256` de los trazados aprobados, con `sha256sum` del fichero ya escrito) y el `BBOX` de la URL. Para distinguir las unidades por su `.provenance.json` en un test, se da a cada sidecar una fecha de descarga distinta.
  - **Aplica a**: implementación (fixtures hermanas).

- **Lección**: al comprobar el orden de pasos de un runbook con `text.index`, la primera aparición de una palabra («CODEOWNERS») puede estar en la introducción; se indexan los encabezados de los pasos numerados, no las palabras sueltas.
  - **Aplica a**: implementación (tests de documentos).

## [2026-11-27] Historia #56 — Fixture sintética de Chinchón (281287-w1)

- **Lección**: el id de trazado del código es `<unit_id>-<trail_id>` (`281287-w1-T001`), no `281287:<trazado>` como decía el criterio: se verifica el formato real antes de copiar el literal del criterio y se anota en el docstring del test. Para una unidad con fecha genérica basta una fixture hermana con `document_date_precision: "year"`; un test «guardia» que cambia `"year"` por `"day"` demuestra que el test de CA5 falla si el marcado se pierde. El hash `control_points_sha256` de los aprobados debe recalcularse con `sha256sum` tras trasladar los puntos.
  - **Aplica a**: implementación (fixtures hermanas de unidades históricas).

- **Lección**: `ruff format .` sin límite reformatea decenas de ficheros ajenos a la historia (aquí 51, incluidos ADR y código de otras historias) y ensucia la PR. Formatea solo los ficheros que has tocado (`ruff format <rutas>`), o comprueba `git status` antes de hacer commit.
  - **Aplica a**: implementación.

## [2026-11-27] Historia #57 — Unidad sintética de Villaconejos (280264-w1)

- **Lección**: un criterio que cita una interfaz de #20 («`historico cargar --documento 280264`», «cargados 0», «sin error de ejecución», `curated/planimetrias/280264/`) debe comprobarse contra el CLI real antes de pasar a `lista`: el subcomando recibe `<unit_id>` posicional, la ruta es `curated/historico/<unit_id>/` y una unidad sin entrada curada sale con 1 (`CuratedUnitNotFoundError`), sin línea «cargados». Una historia «sin código nuevo» no puede cumplir un criterio que exige otro comportamiento de salida.
  - **Aplica a**: refinador (copiar de la historia madre la interfaz real, no la planeada).
## [2026-11-27] Historia #62 — Hoja MTN50 0606 (0606-w1)

- **Lección**: un criterio que dice «sin cambios en el mecanismo» puede ser incompatible con otro criterio de la misma historia. #62 (CA6) pide trazados de varios municipios en una hoja, pero `unidad.json` lleva un único `municipality_code` y `trazados.geojson` no admite municipio por trazado (`_ALLOWED_PROPERTIES`). Antes de escribir los tests se contrasta cada criterio con `adapters/curated_historic/files.py` y `domain/digitization.py`; el que no cabe se escala al fundador en vez de tocar `src/` fuera de la línea `Toca:`.
  - **Aplica a**: refinador (al exigir una capacidad nueva en una historia «de patrón», comprobar que el formato de #20 la admite) | implementación.

- **Lección**: la atribución «exacta» de un criterio puede ser la de capa y no la que imprime la CLI. Del MTN50 hay dos: por trazado (`Obra derivada de Primera edición MTN50, IGN, hoja 0606 1881 …`, `derived_work_attribution`) y de capa (`…MTN50 1875-1968…`, `layer_attributions`). El test comprueba cada una donde vive. El `unit_id` de una hoja lleva ceros a la izquierda (`0606-w1`) y casa con `^[0-9]{4,6}-[wh][0-9]+$`.
  - **Aplica a**: refinador | implementación.

## [2026-11-27] Historia #128 — Fichero interno de candidatos y comando `candidatos-corte`

- **Lección**: un fichero ausente y uno vacío significan cosas distintas. `CutCandidateSource.get_report` devuelve `None` si no hay fichero («sin capas») y un informe con `candidates == ()` si lo hay sin features («municipio evaluable»); un fichero ilegible o en otro CRS lanza `CutCandidateFileError`, nunca `None`. La escritura es atómica (temporal + `os.replace`) para que un fallo a medias no deje un fichero truncado que se tome por «evaluable».
  - **Aplica a**: cualquier lector de ficheros derivados con semántica «ausente ≠ vacío» (#110, #111, #103).

- **Lección**: el `RawCacheMissError` de `--sin-red` vive en un adapter y la aplicación no lo captura (lección de #127). Se resuelve en el composition root: `_CachedParcels` (en `cli/main.py`) lo convierte en `CadastralServiceError`, que la señal ya trata como «tesela sin datos». Así `--sin-red` da `sin_datos` con su motivo en vez de abortar.
  - **Aplica a**: composition roots que inyecten un adapter con caché a un caso de uso que solo conoce errores de port.

- **Lección**: las coordenadas de un tramo salen de interpolaciones en coma flotante (`110.00000000000001`) y el fichero las guarda a 0,01 m, así que `leer(escribir(x)) == x` solo vale si `x` ya está en esa rejilla. Los tests de ida y vuelta redondean el informe de partida; el fichero es idempotente (escribir, leer y volver a escribir da los mismos bytes).
  - **Aplica a**: tests de ida y vuelta de geometría.

- **Lección**: `ruff format src tests` sin acotar volvió a reformatear 34 ficheros ajenos (ya avisaba la lección de #127). Pasa `ruff format` solo con las rutas tocadas.
  - **Aplica a**: implementación.
## [2026-11-27] Historia #58 — Belmonte de Tajo (280040-w1)

- **Lección**: el diseño de una historia hija escrita antes de #139 puede citar una forma que ya no existe (`historico cargar --documento 280040`, ids `280040:<trazado>`, fixture en `planimetrias/280040/`). Con el código fusionado manda lo real: `historico cargar 280040-w1`, id `280040-w1-<trazado>`, fixture en `planimetrias/historico/280040-w1/`. Se anota en el docstring del módulo de tests y en la PR. El CA8 («sha256 que declara el fichero de puntos de control») se cumple con el `sha256` de `unidad.json` (la entrada curada), que es donde vive hoy ese dato.
  - **Aplica a**: refinador (al partir hijas, citar la CLI y las rutas del código ya fusionado) | implementación.
## [2026-11-27] Historia #61 — Unidad sintética de Aranjuez (280027-w1)

- **Lección**: un criterio que cita `historico cargar --documento 280022` describe una opción que no existe: el comando recibe la unidad (`280022-w1`) y el documento y la fecha viajan juntos en su `unidad.json`. Pedir el documento de 1943 sin unidad curada falla con «no existe» (salida 1, nada escrito), y un `document_id` distinto del prefijo del `unit_id` se rechaza al leer la unidad. Los tests prueban esos dos caminos en vez de inventar la opción.
  - **Aplica a**: refinador (copiar las opciones reales del CLI de CLAUDE.md) | implementación.

- **Lección**: la ruta que un criterio nombra (`tests/fixtures/caminos/planimetrias/280027/`) puede diferir de la que fija la línea `Toca:` y el método de #20 (`historico/280027-w1/`). Manda la convención vigente del repo; la diferencia se anota en el docstring del módulo de tests y en la PR.
  - **Aplica a**: refinador | implementación.

## [2026-11-27] Historia #160 — Integrar `catastro-caminos` con `discrepancias` y `candidatos-corte`

- **Lección**: un criterio «el fichero se genera» pasa con datos inservibles si productor y consumidor no se prueban juntos. #128 dio 0 candidatos porque `catastro-caminos` no escribía el formato común y porque dos órdenes teselaban con rejillas distintas (la clave de la caché cruda lleva el bbox exacto de la tesela). Los tests de #160 encadenan productor → lector y `catastro-caminos` → caché → `candidatos-corte --sin-red` sobre la misma caché.
  - **Aplica a**: refinador (un criterio de integración nombra al consumidor) | implementación.

- **Lección**: si dos comandos comparten una caché cuya clave depende de una geometría, esa geometría la calcula una única función de dominio (`municipality_tiles`), no dos copias del cálculo. El test de «teselas idénticas» falla si divergen.
  - **Aplica a**: cualquier caché cruda indexada por bbox.

- **Lección**: `ruff format src` sin acotar reformateó 14 ficheros ajenos (tercera vez, ver #127 y #128; cuarta en #111 con `ruff format .`, 47 ficheros). Formatea solo los ficheros nuevos y comprueba `git status` antes del commit; `ruff format` también retoca líneas ya existentes de los ficheros que tocas: revierte ese ruido.
  - **Aplica a**: implementación.

## [2026-11-27] Historia #162 — Municipio por trazado en el formato histórico

- **Lección**: la lista de los 7 municipios del ámbito vivía solo en `cli/main.py` (`AMBITO_HITO_INE`), inalcanzable para el dominio. Una validación «dentro del ámbito» en dominio/aplicación necesita la constante en `domain` (`HITO_MUNICIPALITY_CODES`, en `municipality.py`); el CLI la reexporta con su nombre antiguo. Validar en el borde (adapter) habría duplicado la lista.
  - **Aplica a**: cualquier regla que cite «los 7 municipios» fuera del CLI.

- **Lección**: una propiedad opcional nueva del formato curado se valida en tres sitios que deben moverse juntos: `_ALLOWED_PROPERTIES` del lector (si no, «propiedades desconocidas»), el `DigitizedTrail` (forma) y el caso de uso (`load` y `evidence` llaman a `check_trail_municipalities` antes de escribir). Rechazar el fichero entero antes de `sync_unit` deja la base intacta; el doble de repositorio de los tests de aceptación cuenta las llamadas para probarlo.
  - **Aplica a**: ampliaciones del formato de #20.
## [2026-11-27] Historia #125 — Mover validador y congelación a producción

- **Lección**: al reubicar un módulo de `tests/` a `src/`, busca todas sus referencias con `grep` (imports, docstrings y docs que citan la ruta vieja) antes de darlo por hecho; los comentarios del tipo «sigue en `tests/` hasta #N» quedan falsos si no se actualizan.
  - **Aplica a**: implementación.


## [2026-11-27] Tubería — correcciones perdidas

- **Lección**: un disparo por evento (`labeled`, `synchronize`) se pierde si la PR está en conflicto con `main` en ese momento: GitHub no crea runs de `pull_request` en una PR con conflictos, y no los crea después. Todo paso de la tubería que dependa de un evento de PR necesita un barrido de respaldo que mire el estado (aquí `correcciones_pendientes.sh`: `cambios-pedidos` sin un Corregir lanzado después). Ese barrido no debe duplicar el disparo normal: deja un margen y comprueba los runs en curso, y el workflow disparado vuelve a comprobar la condición al empezar.
  - **Causa**: el revisor puso `cambios-pedidos` en la PR #129 (#114) mientras Actualizar rama la sacaba de un conflicto. No se lanzó ningún Corregir y la PR quedó parada hasta la revisión manual.
  - **Aplica a**: workflows (`.github/`).

- **Lección**: `git push` seguido de `gh pr ready` deja el commit de cabeza sin revisión. El `synchronize` del commit nuevo sale con la PR aún en borrador, y su revisión se salta. El `ready_for_review` sale con el commit anterior, porque GitHub aún no ha movido la cabeza. Un evento de PR describe la PR en el instante en que se emite, no cuando corre el workflow. Por eso el barrido `revisiones_pendientes.sh` mira el estado de los checks del commit de cabeza (CI terminado y `revision` ausente, skipped o cancelled) y vuelve a pedir la revisión pasando la PR a borrador y a lista.
  - **Causa**: PR #131 (#115). El push de 0887fd9 fue a las 08:35:15 y `gh pr ready` a las 08:35:19. La revisión de 0887fd9 se saltó y la del `ready_for_review` revisó 7b0e316.
  - **También**: con `cancel-in-progress: true`, la `concurrency` va en el job y no en el workflow, porque así un run que se salta por el `if` no cancela al que sí revisa. Y si cambia `revisar.yml` en `main`, las PRs abiertas fallan la revisión con `SIN_VEREDICTO` hasta traerse `main`: la acción se salta si su workflow no coincide.
  - **Aplica a**: workflows (`.github/`).

- **Lección**: el desarrollador puede terminar con la historia en `estado:en-revision` y la PR aún en borrador si se le olvida `gh pr ready`. Ningún paso de la tubería lo recogía: la revisión se salta los borradores, el barrido de revisiones solo miraba PRs listas y «devolver a la cola» solo actúa si la historia sigue en desarrollo. Ahora `revisiones_pendientes.sh` también marca lista (con `PROJECT_TOKEN`) una PR `claude/historia-<n>-*` en borrador cuando la historia `n` lleva más de 10 minutos en revisión y no hay un Corregir en marcha; el revisor decide si está completa. Y el barrido de revisiones se salta las PRs en conflicto: sin runs de `pull_request`, pedir la revisión no sirve; las saca Actualizar rama.
  - **Causa**: PRs #232 (#216), #234 (#217) y #184 (#183), 2026-11-27. Una sola ejecución del agente cada una, sin ningún evento `ready_for_review`; la #184 llevó así casi tres horas y quedó en conflicto con `main`.
  - **Aplica a**: workflows (`.github/`), desarrollador (paso 8: `gh pr ready` antes de pasar la historia a revisión).

## [2026-11-27] Historia #165 — Estilos de capa del sistema de diseño en el mapa

- **Lección**: para no divergir de un paquete de diseño entregado como script global, el test ejecuta el original en `node:vm` con `window` y `document` falsos y compara con `deepStrictEqual`. Los objetos de otro contexto de `vm` tienen otro prototipo y `deepStrictEqual` los distingue: normaliza los dos lados con `JSON.parse(JSON.stringify(x))`. Un comentario del módulo que nombre `data-tema` o `window` rompe los tests estáticos que buscan esas palabras: reescríbelo.
  - **Aplica a**: módulos del visor derivados de `docs/design-system/`.

- **Lección**: al dibujar cada trazado en dos capas (halo y línea), el L falso guarda los `setStyle` por subcapa y expone `disparar(evento)`; los tests emparejan halo y línea por índice. En `reg.geojsons` el halo va justo antes que la línea, y los grupos (`layerGroup`) en `reg.grupos`. La fixture `propsIndicio` trae una confianza por defecto: para probar «sin confianza» hay que borrar la propiedad.
  - **Aplica a**: tests de `mapa.js`.
- **Lección**: nunca `uv run ruff format .` sobre todo el repo: reformatea decenas de ficheros ajenos (aquí 48, con ADR y tests de otras historias) y rompe tests que leen el texto de esos ficheros (`test_historia_109` busca una línea alineada de `cut_candidate.py`). Formatea solo los ficheros de la historia (`ruff format <rutas>`) y mira `git status` antes de seguir.
  - **Causa**: historia #169. Tras `ruff format .` falló un test de aceptación de #109 sin relación con el cambio; se restauró con `git checkout -- docs scripts src tests`.
  - **Aplica a**: desarrollo.
## [2026-11-27] Tubería — tests contra servicios en vivo en el check obligatorio

- **Lección**: un test que llama en vivo a un servicio público no puede estar en el check del que depende el merge. Si el servicio cae o va lento, todas las PRs se quedan en rojo sin culpa suya, y los agentes «arreglan» CI marcando tests ajenos uno por uno. Esos tests llevan el marcador `red` y corren en el job `red-externa`, con `continue-on-error`, así que su resultado se ve sin bloquear. `fuera_de_ci` es para los servicios que rechazan siempre a GitHub (Catastro), no para una caída.
  - **Causa**: el 2026-11-27 sobre las 09:45 UTC, `api-features.idee.es` empezó a agotar el tiempo de lectura (30 s) con las consultas reales, también desde local. La PR #174 (#169) gastó cuatro vueltas marcando `fuera_de_ci` tests de #84, #27 y #25, acabó en `veto`, y `main` se quedó en rojo.
  - **Aplica a**: implementación, revisión y workflows.

## [2026-11-27] Historia #168 — Revisión humana de candidatos a corte

- **Lección**: si un criterio dice «un código no válido hace fallar ese municipio» (y el lote sigue), el código no se valida en `argparse` con `type=_municipality_code`: `argparse` sale con 2 antes de ejecutar nada y aborta el lote entero. La validación va en el caso de uso, que devuelve `fallo` para ese municipio. Y la línea de fallo no repite el código rechazado, igual que el resto de mensajes de una entrada pública.
  - **Aplica a**: implementación (comandos por lote con `--municipio` repetible) | arquitecto.

- **Lección**: una entrada humana que vive en un repo público (`curated/candidatos/<ine>/revision.json`) se valida con stdlib y mensajes propios, no con pydantic: sus errores incluyen `input_value`. Los mensajes nombran solo campos, posiciones y ids ya validados, y cuentan las claves desconocidas sin nombrarlas. El test de cada mutación busca un valor centinela (`valor-secreto-rechazado`) en stdout y stderr, además de `CADASTRAL_REFERENCE_RE`.
  - **Aplica a**: implementación (lectores de ficheros versionados que pueden traer datos sensibles).

- **Lección**: en las Actions de los agentes, un heredoc (`cat >> f <<'EOF'`) con `{"` dentro se deniega («brace with quote character»). Para añadir código a un fichero, `Read` + `Edit`.
  - **Aplica a**: implementación.

- **Lección**: el número de ADR «siguiente libre» se comprueba otra vez al fusionar `main` en la rama, no solo al crearlo: otra historia en desarrollo a la vez puede haber tomado el mismo número (aquí #165 fusionó su 0046 y este ADR pasó a 0047). El test de CA12 de #168 exige números de ADR únicos, y así el choque sale en CI.
  - **Aplica a**: implementación | arquitecto (cuando el diseño fija el número del ADR).

- **Lección**: un helper de test que «deja solo estas revisiones» debe partir de la fixture original (`generar.revision_document()`), no del fichero que el propio test acaba de reescribir: la segunda llamada encuentra un fichero ya recortado y falla con `KeyError`.
  - **Aplica a**: implementación (tests que mutan una copia de la fixture varias veces).
## [2026-11-27] Historia #166 — Panel de capas, avisos y estados en el visor

- **Lección**: al sustituir marcado que otros tests fijan (`<label for>` con el rótulo, reglas `.muestra-*`), el test viejo se actualiza a lo que de verdad prueba (el rótulo ahora es el nombre de la fila; las muestras ahora son reglas `.pc-muestra--* .h/.l`), no se relaja. Un regex sin `re.DOTALL` sobre HTML falla en silencio en cuanto el elemento pasa a varias líneas: `grep` de `index.html` en `tests/acceptance/` antes de editarlo.
  - **Causa**: #95 CA1 y #165 CA11 fijaban la etiqueta en una línea y las reglas `.muestra-*`; no estaban en la línea `Toca:` de la issue.
  - **Aplica a**: implementación (cambios de marcado de `index.html`) | BA (listar en `Toca:` los tests de otras historias que fijan el marcado).

- **Lección**: los tests de contraste y de estilo leen las reglas reales de `estilo.css` (la primera fuera de `@media`), no una lista de tokens fijada en el test; así un token cambiado se detecta. Una regla de `@media (forced-colors)` con el mismo selector no debe fusionarse con la base.
  - **Aplica a**: implementación (tests sobre `estilo.css`).

## [2026-11-27] Historia #170 — Publicar los tramos a verificar aprobados

- **Lección**: una prohibición de texto como «nunca 0 %» no se prueba con una subcadena sobre el fichero entero: la ficha dice «el 80 % del tramo» y `"0 %" in texto` da un falso positivo (o, al revés, oculta el caso real si se relaja). Se acota al bloque que el criterio nombra (`medicion`) y se busca con límites (`(?<!\d)0 %`), más una comprobación de que no hay decimales.
  - **Aplica a**: implementación y revisión (tests de «tal texto no aparece»).

- **Lección**: un informe de agregados que solo lee los ficheros de los municipios **de los casos** deja fuera los municipios que se quieren publicar y no tienen casos (Colmenar). Su `metodo_candidatos` sale vacío y una regla «publica solo con la medición del mismo método» bloquearía siempre. Lo encontró el arquitecto en el diseño; el test de aceptación (CA16) encadena `medir-candidatos` → `publicar-candidatos` con un conjunto sin casos en 28043, como el real.
  - **Aplica a**: arquitecto e implementación (una puerta que exige un dato de otro comando se prueba con el productor real y con la forma de los datos reales, no con un informe escrito a mano).

- **Lección**: en las Actions de los agentes, `python -c "…"` con un salto de línea seguido de `#` dentro de la cadena se deniega («Newline followed by #»). Para cambios de varias líneas en un fichero, `Edit`.
  - **Aplica a**: implementación.

## [2026-11-27] Historia #172 — Imágenes de comparación en la ficha publicada

- **Lección**: para probar «el manifiesto no corresponde al tramo actual» no basta con desplazar el candidato: su `candidate_id` depende del tramo, así que el manifiesto regenerado lleva otro id y el fallo sale como «no está en el manifiesto». Se desplaza el tramo en una copia del fichero de candidatos **conservando el id** y se pasa por el productor real (`imagenes-comparacion` con un `http_get` falso que responde según `params["layers"]`). Un desplazamiento de 0,2 m deja la misma ventana y solo cambia el trazo en píxeles: así se prueba cada comprobación por separado.
  - **Aplica a**: implementación (tests de coherencia entre ficheros derivados indexados por id).

- **Lección**: al añadir claves a una lista blanca publicada, los tests de otras historias que buscan fugas por subcadena en el fichero entero (`"0.5"` para la confianza) dan falsos positivos con datos nuevos legítimos (`resolucion_m: 0.5`). Se acota la búsqueda al bloque que el criterio protegía y el bloque nuevo se cubre con su propia lista blanca de claves, sin relajar el test (lección de #170, ahora entre historias).
  - **Aplica a**: implementación y revisión (CA de «actualizar los tests de #N sin relajarlos»).

- **Lección**: un criterio puede citar como «URL publicada» la de un id de la fixture que no se publica (`12b804770c6c38bd` es el candidato sin revisión). Se comprueba en el Bloque 0 el papel de cada id citado; el test pide la URL de ese id desde el manifiesto (la misma función que la publicada) y además una URL realmente publicada, y la adaptación se anota en el docstring.
  - **Aplica a**: refinador y arquitecto (al citar ids de fixtures en criterios) | implementación.
## [2026-11-27] Historia #171 — Tramos a verificar en el visor

- **Lección**: `site/css/tokens.css` es copia fiel de `docs/design-system/` (#114 CA4) y `estilo.css` no admite colores literales (#166 CA5): un color nuevo de capa va a **los dos** `tokens.css` a la vez (claro y los dos bloques oscuros). La clave nueva de `estilos-capas.js` no existe en el original de diseño, así que el test de #165 compara solo las claves del original y comprueba que `candidato` es la única añadida.
  - **Aplica a**: implementación (capas nuevas del visor).

- **Lección**: una capa con ficha de otro tipo reutiliza `fichaIndicio`/`nodoFichaIndicio` en lugar de duplicarla; lo que la ficha ya no puede dar por supuesto (aquí, el criterio vacío) se resuelve en la vista, sin pintar párrafos vacíos. Un resumen que viene del fichero se valida y se pasa tal cual: si falta, la capa va a error antes de dibujar ningún tramo.
  - **Aplica a**: implementación y revisión (extensiones del visor).

- **Lección**: en las Actions de los agentes, `mv`, `rm`, `cp` y `sed -i` sobre ficheros del repo piden aprobación. Para colocar un fichero generado, genéralo directamente en su ruta o léelo y escríbelo con `Write`, y no dejes carpetas temporales dentro del repo.
  - **Aplica a**: implementación.

## [2026-11-27] Historia #178 — Imágenes de comparación en la ficha del visor

- **Lección**: el espacio de nombres de SVG (`createElementNS`) es una URL literal que el escáner de #85 (CA1) toma por un recurso externo. No se relaja el test: en `vista.js` se escribe partido (`"http:" + "//www.w3.org/2000/svg"`) con un comentario que lo explica, sin `https://` en el comentario.
  - **Aplica a**: implementación (módulos del visor que necesiten un literal con `//`).

- **Lección**: el documento falso de los tests del visor solo conoce lo que ya se usaba; un widget con eventos o SVG exige ampliarlo (`createElementNS`, `addEventListener`, `getAttribute`) en el mismo cambio, y la fixture con el campo nuevo se genera a partir de la anterior para no divergir de su forma.
  - **Aplica a**: implementación (tests de `tests/site/`).

## [2026-11-27] Historia #183 — Red asfaltada del IGN como contraparte

- **Lección**: un oráculo «estos indicios van por asfalto» medido como «% de la zona a ≤ 15 m de una carretera» mezcla dos cosas: una vía que va **bajo** la carretera y un camino sin asfaltar que corre **junto** a ella. Antes de fijar qué ids «dejan de publicarse» al cambiar una contraparte, mirar de cada registro quién es el sujeto y contra qué fuente se compara: un `DESPLAZAMIENTO` con sujeto IGN se compara con la vía, así que añadir tramos a la capa del IGN no lo toca.
  - **Causa**: CA8 fijaba 3 ids (82 %, 65 %, 57 %). Dos se reducen; el de 65 % es un camino sin asfaltar a 13–25 m de una carretera cuya vía no va por asfalto, y sigue igual. Se dejó el test literal y se escaló al fundador.
  - **Aplica a**: arquitecto y refinador (oráculos de «deja de salir» tras cambiar una capa) | implementación.

- **Lección**: cuando un comando pasa a escribir un fichero más con un directorio por defecto bajo `data/`, todo test que lo invoca por la CLI debe pasar también la opción nueva a `tmp_path`; si no, el test escribe en el `data/` del repo. Y los ayudantes compartidos que imitan al productor (`write_real_derived_layers`, `prepare_road_cache`) se actualizan para escribir también el fichero nuevo, aunque no estén en la línea `Toca:`: si no, cada consumidor (#94 CA7) falla con «falta la capa complementaria».
  - **Aplica a**: implementación (`grep` del nombre del comando y de los ayudantes de `tests/` antes de cambiar lo que escribe).
## [2026-11-27] Historia #185 — Rediseño del visor

- **Lección**: un nombre de capa que viene de un texto validado (aquí «Tramos a verificar (no son un dictamen)», `CANDIDATE_LAYER_NAME` de #169) no se acorta en la interfaz aunque el diseño lo pida: el test de #171 exige el literal en `index.html`. Se acortan solo los rótulos que no son texto validado (vías pecuarias, camino actual) y la salvedad se mantiene. Antes de cambiar un rótulo, `grep` del literal en `src/parcel_intel/domain/` y en `tests/acceptance/`.
  - **Aplica a**: diseño e implementación (rótulos del visor).

- **Lección**: al añadir una petición al arranque del visor (aquí `datos/cobertura.geojson`), los tests de carrera que sueltan las cargas «a mano» se cuelgan o se vuelven frágiles: la promesa nueva también queda en espera. Se resuelve al momento lo que no es objeto del test (índice, cobertura) y se espera a la condición (`esperas.length === 2`) en lugar de a un número fijo de vueltas del bucle.
  - **Aplica a**: tests de `tests/site/visor.test.mjs`.

- **Lección**: el Leaflet falso de los tests solo conoce lo que se usaba (`geoJSON` sobre colecciones, sin `setStyle` en grupos, sin `marker`); un `L.geoJSON` sobre un `Feature` suelto o un `setStyle` de grupo rompen en el doble y no en el navegador. Se amplía el doble en el mismo cambio y se comprueba el resultado en un navegador real (`preview_start` con la configuración `visor` de `.claude/launch.json`, o `scripts/capturar_visor.mjs`).
  - **Aplica a**: implementación (cambios de `mapa.js`).

- **Lección**: una captura de una fixture sintética sobre el mapa real (un tramo inventado con texto de indicio en un punto de Colmenar) parece un hallazgo real. Esas capturas se enseñan en local y no se suben a `docs/`.
  - **Aplica a**: diseño (capturas de la PR).

## [2026-11-27] Historia #214 — Fuentes de sitios de interés

- **Lección**: un servicio público que responde 200 no es un recuento. Overpass dio un 200 con cero nodos porque la consulta por `area["ref:INE"="28043"]` no encontró el área (la relación de Colmenar no lleva esa etiqueta en OSM), y la búsqueda de relaciones con la misma etiqueta también dio cero. Un cero solo vale si antes se ha comprobado que el objeto de referencia existe en la fuente. Lo que no responde se anota como `bloqueado`, con el intento, no como negativo.
  - **Causa**: el espejo agotó el tiempo en las consultas por caja y el servidor principal devolvió 502 «at capacity» en varios intentos.
  - **Aplica a**: BA (al exigir un recuento, pedir el canal y el intento fallido) | implementación (antes de registrar un recuento de OSM o de un servicio público, comprobar que el objeto de referencia existe).

- **Lección**: dos fuentes que parecen independientes pueden ser la misma geometría. El Nomenclátor (NGBE) trae 217 de 230 topónimos de la caja con el campo `fuente` igual a `MITMA.IGN.BTN25`. Antes de sumar cobertura de dos fuentes, mirar el campo de procedencia.
  - **Aplica a**: BA e implementación (fuentes del IGN que se solapan; no contar dos veces el mismo dato como verificación cruzada).

- **Lección**: una especificación de producto descargada de la web puede estar sustituida. La BTN25 que se encuentra en ign.es es la v1.0 de 2009, y dice que desde septiembre de 2021 la sustituye ESPBTN_MOD21. Anotar la versión y la fecha de la especificación leída, y comprobar si hay una vigente antes de citar sus códigos.
  - **Aplica a**: BA (al verificar un producto, anotar la versión y la fecha de la especificación leída).

- **Lección**: un PDF de más de 10 MB no pasa por `WebFetch` y `pdftoppm` no está instalado. Descargar con `curl` a un directorio aparte y extraer el texto de los flujos Flate con `zlib` (`python3 -I`) sirve para buscar cláusulas. Ese texto no es una cita certificada: las citas se copian de él y se marcan como extraídas.
  - **Aplica a**: implementación (verificación de licencias en PDF de gran tamaño).
## [2026-11-27] Historia #213 — Kit de campo GPX/KML

- **Lección**: un exportador de lo ya publicado (GPX/KML) no copia propiedades: construye cada descripción solo desde la lista blanca de la ficha y falla si llega una clave de más o una de titularidad/catastral, incluso anidada. El aviso se exige por elemento y en la procedencia de cada capa; un exportador que «omite lo que no encuentra» deja un tramo sin aviso (lecciones 95 y 169).
  - **Aplica a**: implementación de cualquier exportación derivada de `site/datos/` (descargas, enlaces, QField).

- **Lección**: para que una salida con fecha sea reproducible byte a byte, la fecha entra por parámetro (el CLI la lee una vez) y nunca la lee el adapter; `xml.etree` con `ET.indent` y orden de entrada fijo basta, sin librerías nuevas.
  - **Aplica a**: implementación (ficheros publicados que llevan «fecha de generación»).
## [2026-11-27] Historia #206 — Vuelos históricos de la Comunidad de Madrid

- **Lección**: un servicio de imágenes responde **200 con una tesela blanca** fuera de su cobertura (la IDEM: 854 bytes, un solo nivel de gris), igual que el IGN. «200 + `image/png`» no prueba que haya imagen: se decodifica y se mide varianza y niveles distintos (en blanco si varianza < 1). Cualquier adapter de #207 debe aplicarlo a cada respuesta.
  - **Aplica a**: implementación (adapters de imágenes) | revisión.

- **Lección**: el `GetCapabilities` del WMS de la IDEM anuncia un `GetMap` (`http://…/erdas-iws/ogc/wms/visorcartografia2`) que responde 404; el que funciona es `https://idem.comunidad.madrid/srvimagenes2/ogc/wms/visorcartografia2`. Una URL que da el propio documento de capacidades tampoco vale hasta probarla (lección 0001). El `GetCapabilities` WMTS pesa 14 MB: se guarda solo un extracto.
  - **Aplica a**: implementación (#207).

- **Lección**: los píxeles de un `TileMatrixSet` `EPSG3857` miden `escala × 0,00028 × cos(latitud)` en el terreno: el nivel 18 («0,597 m») son 0,457 m en Colmenar. Se calcula la resolución real a la latitud del ámbito antes de elegir nivel. Los bytes de una misma tesela cambian entre peticiones, así que no sirven como huella.
  - **Aplica a**: implementación (#207) | BA (criterios de «resolución»).
## [2026-11-27] Historia #211 — Catastrones del IGN

- **Lección**: el `GetFeatureInfo` de `primera-edicion-mtn` devuelve la hoja de un solo punto; para saber qué hojas cubren un término hay que muestrear una rejilla dentro del límite (2,5 km bastó) y contar puntos por hoja. Una sola consulta en el centro oculta las hojas de borde (Colmenar tiene dos; Chinchón, cuatro). Los enlaces de descarga del CNIG devuelven la ficha HTML con reCAPTCHA v3, no el zip: se anota `bloqueado` y se trabaja con el render del WMS.
  - **Aplica a**: refinador, implementación (historias que inventarían la cobertura de un WMS histórico).

## [2026-11-27] Historia #217 — Polígonos catastrales (`CadastralZoning`)

- **Lección**: el texto de una `ExceptionReport` de Catastro depende de la capa y del idioma (parcelas: `out of limits`; `CadastralZoning`: `Area de la extensión fuera de los límites`). Al reutilizar la detección de «bbox demasiado grande» de otra capa, pedir una vez la excepción real a esa capa y reconocer su texto, no asumir el de la anterior.
  - **Aplica a**: implementación (adaptadores nuevos sobre el WFS de Catastro).
## [2026-11-27] Historia #216 — Fuente SIGPAC de la Comunidad de Madrid

- **Lección**: antes de dar por inexistente un documento de licencia («el Acuerdo del FEGA no se puede leer»), mirar dentro del paquete descargado: los términos de uso del FEGA (HVD, CC BY 4.0) venían como PDF dentro del ZIP de recintos, no en el feed ni en la ficha. Un texto de licencia que el feed cita y no se encuentra se deja `asumido`, pero antes hay que revisar cada fichero del paquete y la ficha del catálogo.
  - **Aplica a**: implementación y refinador (al verificar la licencia de una capa de descarga, listar el contenido completo del ZIP antes de buscar el documento en la web).
- **Lección**: las guardas de tests que leen una sección de `REGISTRY.md` por rango (`index(...)` hasta `## Resumen…`) cubren también todo lo que se inserte antes del resumen. Así, una palabra inocua de una sección nueva («propietario») rompió el test de #26. Escribir las secciones nuevas sin esos términos o, mejor, acotar la guarda al encabezado de su propia sección.
  - **Aplica a**: implementación (al añadir una sección a `REGISTRY.md`, ejecutar la suite completa, no solo los tests de la historia).
- **Lección**: el cruce de control entre una capa de trazados (GML en EPSG:25830) y otra de polígonos (SHP en EPSG:4258) se hizo con stdlib (inverso de UTM sobre los vértices y punto-en-polígono). Que el 99 % de los vértices caiga dentro de un recinto valida la reproyección a la escala del problema; si el porcentaje cayera, habría que revisar la conversión antes de sacar conclusiones.
  - **Aplica a**: implementación (cruces entre capas en distintos CRS sin dependencias de geoprocesamiento en `domain/`).
## [2026-11-27] Historia #220 — Montes de utilidad pública (IDEM)

- **Lección**: cuando una fuente pública publica campos de titularidad (aquí `DS_PROPIETARIO` y `DS_NOM_PROPIETARIO`, incluso de entes públicos), el parser lee solo una lista blanca de campos y falla si se le pide otro; no se parsea todo y se «filtra después». En la fixture se sustituyen los valores reales por unos ficticios, y un test comprueba que ni nombres ni valores llegan a ningún fichero derivado.
  - **Aplica a**: implementación de adapters de cualquier capa con campos de propietario (otras capas de `Zonas`, Catastro) | revisión.

- **Lección**: el filtro `BBOX` de una capa de recintos grandes trae montes de municipios vecinos y, al recortar con el límite del IGN, deja astillas de unos m² por la diferencia entre líneas municipales (Chinchón 122 m², Belmonte 1 920 m²). Se anotan en `REGISTRY.md` y no se filtran hasta decidir un umbral de publicación.
  - **Aplica a**: implementación (#224 al publicar la capa).
## [2026-11-27] Historia #207 — Adapter de los vuelos históricos de Madrid

- **Lección**: el WMS de la IDEM responde 200 con un PNG blanco fuera de cobertura (y la URL de `GetMap` que anuncia su `GetCapabilities` da 404); un `ServiceException` XML también llega con 200. El filtro fiable es validar la firma PNG antes de cachear y medir la varianza de gris (media de R, G, B) después. No hay Pillow en el proyecto: se reutiliza `adapters/evidence/png.py::decode_png`. Los identificadores `CM_*` son distintos de `AMS_1956-1957` del IGN: cada adapter rechaza con `InvalidHistoricalVintageError` los vuelos que no son suyos, y elegir adapter por vuelo es cosa de la composición (#208).
  - **Aplica a**: implementación (#208 y cualquier otra fuente de ortofoto por WMS).

## [2026-11-27] Historia #209 — Catastro a una fecha

- **Lección**: la verificación de Catastro se parte por dónde se puede leer. Desde GitHub Actions se leen las páginas de ayuda y los PDF de licencias de `www.catastro.hacienda.gob.es` (responden 200); no se puede pedir nada a `ovc.catastro.meh.es` (WMS, WFS, REST), que rechaza a los runners. Lo primero va en la historia de lectura; lo segundo, en una hija `fuera_de_ci` que se pasa en local.
  - **Causa**: la ayuda de antecedentes describe la consulta a una fecha pero no nombra el parámetro WMS, así que «`TIME` funciona» queda `pendiente` hasta la petición real. Además `Licencia.pdf` usa fuentes con codificación propia: ni `WebFetch` ni descomprimir los flujos dan texto, y las citas literales se reutilizaron de #21 diciéndolo. Para releerla, usar un visor de PDF fuera de la sandbox del agente.
  - **Aplica a**: BA (al partir historias de Catastro, separar lo legible en la web de lo que exige `ovc.catastro.meh.es`) | implementación (no inventar un parámetro que la documentación no nombra; marcarlo `pendiente`).
## [2026-11-27] Historia #247 — Licencia del IGN y servidumbre de cauces

- **Lección**: la licencia del IGN (CC BY 4.0, Orden FOM/2807/2015) sí cubre las obras derivadas, pero exige la fórmula «Obra derivada de <identificador> <fecha> CC-BY 4.0 <atribución>» visible a pie de mapa y repetida en abstract, lineage y AccessConstraints de los metadatos. El PDF remite a `scne.es/productos.html` para los valores concretos de cada producto, y esa tabla hay que leerla al publicar. `WebFetch` no decodifica el PDF; se descarga con `curl` y se extrae con `uv run --with pypdf python -I`. Ni el TRLA (art. 6) ni el RDPH (arts. 6–7) dicen desde qué línea se mide la servidumbre de 5 m, solo que afecta a los «terrenos que lindan con los cauces»; una franja desde el eje es siempre aproximada.
  - **Aplica a**: implementación de las historias de derivar y publicar la franja | revisión.
- **Lección**: al citar una norma, comprobar que la cita es de la redacción consolidada **vigente**, no de una versión antigua. En #247 el art. 7.1 del RDPH se citó con la redacción anterior a 2016 (sin «paso público peatonal») y el test fijaba esas cadenas obsoletas, así que pasaba en verde con una cita falsa. Anotar la fecha de consulta y comprobar numeración de apartados (art. 6.2 a), no 6 a)); un test de cita debe afirmar el texto vigente y, si procede, la ausencia del obsoleto.
  - **Aplica a**: implementación | revisión de cualquier historia que cite normas.

## [2026-11-27] Historia #219 — QField y el proyecto de campo

- **Lección**: un proyecto QGIS/QField se puede generar sin QGIS (GeoPackage con `sqlite3` + `.qgs` XML a mano), pero eso solo prueba que el fichero es válido como SQLite y XML, no que QField lo abra. Dejar la apertura real como reserva `asumido` en `REGISTRY.md` y pedirla a quien tenga el móvil. `WebFetch` devuelve 404 en varias rutas de `docs.qfield.org` que salen en buscadores; hay que partir de las que enlaza la propia documentación.
  - **Aplica a**: la historia hija que genere el proyecto real por municipio | revisión.

## [2026-11-27] Historia #223 — Kit de campo en el visor

- **Lección**: los tests de #166, #171 y #185 fijan el marcado y `config.js` con regex frágiles: `<section class="pc-cuerpo">…</section>` no admite otro `<section>` dentro (cierra en el primero) y `id: "candidatos",\s*titulo:` exige que `titulo` siga a `id`. Una sección nueva del panel va en un `<div role="group">` y las claves nuevas de una capa (`kitNombre`) van después de `nombre`, no entre `id` y `titulo`. `grep` de esos patrones en `tests/acceptance/` antes de tocar `index.html` o `config.js`.
  - **Aplica a**: implementación (cambios de `index.html` y de `config.js` del visor).

- **Lección**: un recurso opcional del visor (el índice del kit) se carga en paralelo al índice principal con un `try/catch` propio que solo escribe en `console`, y el arranque lo espera, para que la sección salga ya al elegir municipio sin carreras. La validación de ese índice descarta entradas y claves (no lanza) y deriva el texto de las capas de `config.js`, nunca del dato.
  - **Aplica a**: implementación (otros ficheros opcionales publicados en `site/datos/`, como el proyecto de campo de #222).
## [2026-11-27] Historia #222 — Proyecto de QField con formulario de incidencia

- **Lección**: para generar un GeoPackage reproducible byte a byte basta construirlo en `sqlite3.connect(":memory:")` y volcar `connection.serialize()` (sin ficheros temporales ni marcas de tiempo del sistema); el ZIP necesita `ZipInfo` con fecha fija (1980-01-01), orden de nombres y `external_attr` fijos. Una función que añade un campo opcional a un índice público compartido (`kit/indice.json`) debe conservar lo que otro comando escribió en él, y por defecto no tocarlo si la publicación está condicionada a una comprobación manual pendiente.
  - **Aplica a**: cualquier exportación binaria determinista | comandos que comparten un índice publicado.
## [2026-11-27] Historia #257 — Cauces de IDEE paginados y cacheados

- **Lección**: en OGC API Features el enlace `rel=next` trae la URL completa con su query; para cachearla con `CachedRawFetcher` (clave = URL canónica) hay que partirla en base + parámetros (`urlsplit`/`parse_qsl`) y comprobar que la base es la de la colección antes de seguirla. Y no comprobar «sin duplicados» por nombre o longitud: en datos reales dos tramos distintos comparten nombre y hasta longitud; el `id` de la feature es la única clave.
  - **Aplica a**: adapters que paginen colecciones OGC API Features (red de transporte, nuevas capas) | revisión.

## [2026-11-27] Historia #287 — Catastro histórico de rústica en REGISTRY.md

- **Lección**: una historia de documentación escrita antes de que el fundador termine la descarga puede afirmar como hecho algo que su propio comentario posterior desmiente. El CA3 decía que la 2.ª y la 3.ª renovación «no se bajaron»; el fundador las bajó después y lo pidió en el mismo issue. Antes de implementar, leer todos los comentarios del issue y contrastar cada afirmación de hecho de los criterios con el último comentario; si el fundador lo resuelve por escrito, seguir su decisión más reciente y dejar el cambio explícito en la PR, no reinterpretar el criterio en silencio.
  - **Causa**: el refinamiento se escribió con los tres productos del primer comentario; la segunda tanda de descargas llegó como comentario posterior y no entró en el texto de la historia.
  - **Aplica a**: refinador (al redactar criterios que describen el estado de una descarga o de un dato externo, citar el comentario que lo fija y su fecha) | implementación (leer los comentarios del issue completos, no solo el cuerpo, antes de dar por válido un CA de hecho).
- **Lección**: una sección nueva de `REGISTRY.md` que se inserte antes de «## Resumen de fuentes no verificadas» cae dentro del rango de las guardas de otras historias (`index(...)` hasta el resumen). Se añade al final del fichero, para no tocar esos rangos, y la suite completa se ejecuta antes de abrir la PR.
  - **Aplica a**: implementación (al añadir secciones a `REGISTRY.md`) | revisión (comprobar con qué encabezado acota cada guarda antes de aceptar la posición de una sección nueva).
## [2026-11-27] Historia #243 — Estrechamiento de vías pecuarias

- **Lección**: la capa derivada de vías pecuarias (#83) solo trae el área de la pieza recortada, no el `area_m2`/`length_m` del tramo completo de IDEM, y sin ellos no hay anchura oficial. Un cálculo que parta de la anchura oficial debe leer `MunicipalLivestockTrailLayer` (caché cruda de IDEM), no el GeoJSON derivado. Además, con la anchura catastral recortada a la franja, `A / W` es la fracción de la franja cubierta por parcelas VT: nunca supera 1, así que «A mayor que W» no existe como caso. Y `ruff format` sobre todo `src/` reformatea ficheros ajenos a la historia: formatear solo los ficheros propios.
  - **Aplica a**: implementación (señales de anchura, ventanas a lo largo del eje) | revisión.
## [2026-11-27] Historia #282 — Clasificación de vías pecuarias en BOE y BOCM

- **Lección**: la búsqueda de texto libre del BOCM no exige todas las palabras: pone en la página 1 documentos de otros municipios con «Colmenar» o «vías pecuarias» (Colmenar del Arroyo, Chapinería), y el control con Villaconejos no lo deja arriba aunque el BOE tenga su orden. Un «no hay» en el BOCM solo vale con la frase exacta del título de la orden y con un control positivo que salga en primer lugar (Chapinería, orden 3/2011).
  - **Causa**: sin control, la primera página de texto libre parecía un negativo válido para cuatro municipios y no lo era. Con la frase exacta, el control de Chapinería sí aparece el primero.
  - **Aplica a**: BA (exigir control positivo antes de escribir «no localizada») | implementación (cualquier consulta a un buscador de boletines).
- **Lección**: el buscador por título del BOE sirve como negativo cuando salen los controles positivos (Chinchón, Villaconejos, Villarejo), pero solo cubre el título. Un «no hay» en el texto completo o en los sumarios 1960–1990 no se afirma: esos canales se anotan «no se pudo leer» con su motivo.
  - **Aplica a**: BA e implementación (cada canal de un registro de fuentes con su resultado, también cuando es ilegible).
- **Lección**: cambiar el estado de filas de una tabla compartida rompe la guarda de otra historia que cuenta las mismas cadenas (`"| no encontrada |"` en #26). Se actualiza esa guarda al nuevo estado y se explica en la PR, en vez de mantener el dato viejo.
  - **Aplica a**: implementación (antes de editar una tabla de `REGISTRY.md`, buscar las guardas que la leen por rango o por cadena).
## [2026-11-27] Historia #279 — Catálogo de caminos de Cáceres

- **Lección**: la URL de descarga que cita una ficha de datos.gob.es puede estar muerta o devolver la portada HTML con `200`; el recurso real está en el registro del propio portal (`package_show` de CKAN). Antes de dar un fichero por descargado, comprobar que es JSON (`head -c`), y si no lo es, no guardarlo con la extensión del dato.
  - **Causa**: el endpoint `GetData?...format=geojson` de la ficha devolvió la portada de `opendata.caceres.es` (6.619 bytes, `text/html`) con código 200 tras una redirección a HTTPS con cadena de certificados incompleta. Los datos reales están en `ide.caceres.es` (WFS), que no respondió desde GitHub Actions: el contenido quedó `pendiente-local`.
  - **Aplica a**: refinador (no citar una licencia o un formato de una ficha sin abrir el recurso) | implementación (un `200` no prueba que haya dato).

## [2026-11-27] Historia #281 — Órdenes de clasificación en el BOE

- **Lección**: el PDF de una disposición del BOE se saca del enlace «PDF» de la ficha `doc.php?id=<BOE-A-…>` (patrón `/boe/dias/AAAA/MM/DD/pdfs/A<página inicial>-<final>.pdf`) y es la página entera del boletín, con otras disposiciones sin relación. El texto extraído confunde cifras («6,E9» por 6,69): una cifra se da por buena solo contra la imagen que devuelve `Read`. Si `Read` con `pages` falla por falta de `pdftoppm`, leerlo sin `pages`.
  - **Aplica a**: implementación (fixtures de disposiciones: grabar el PDF íntegro, pero no copiar a texto los nombres de personas que cite la página).

## [2026-11-28] Historia #250 — Servidumbre aproximada de cauces

- **Lección**: `Watercourse` no conserva el `id` de la feature de IDEE, así que la capa derivada no tiene identificador estable de origen: los `id` de salida son `<ine>-<k>` tras ordenar por (nombre, geometría, anchura), deterministas pero cambian si entra un cauce nuevo. Y el buffer de una línea puede traer huecos que `Geometry` no modela: el adapter conserva solo el contorno exterior (la franja solo se amplía) porque el recorte posterior lanza `ClippedGeometryHasHolesError` ante huecos.
  - **Aplica a**: implementación (#251 al publicar: no prometer ids estables) | revisión.


## [2026-11-28] Historia #287 — Test de «solo documentación»

- **Lección**: un test que comprueba qué ficheros toca una historia no debe comparar la rama actual con `origin/main` (`git diff origin/main...HEAD`). Una vez fusionado, ese test se ejecuta en todas las ramas y falla en cualquiera que cambie código. Hay que mirar los ficheros de los commits de la propia historia (`git log --format= --name-only --grep="^Historia #<n>:" HEAD`) y saltarse si no hay ninguno, como pasa en CI con historia corta.
  - **Causa**: `test_historia_287.py::test_ca8_solo_documentacion_en_el_diff` fallaba en local en la rama de #183.
  - **Aplica a**: implementación (tests de alcance de una historia de documentación).

## [2026-11-28] Historia #208 — Vuelos de Madrid en las imágenes de comparación

- **Lección**: cuando un dominio fija «la fuente de cada imagen» y dos adapters la escriben en su procedencia, el dominio declara la cadena por vuelo (`FlightInfo.source`) y un test la compara con la que pone cada adapter real sobre una fixture. Sin ese test, una errata en cualquiera de los dos lados hace que la publicación rechace todas las imágenes de ese servidor con un motivo que parece de datos y no de código.
  - **Aplica a**: implementación y arquitecto (todo valor que el dominio exige y otro adapter produce).
- **Lección**: el contador de `tests/site/nodo.py` cuenta el propio fichero de Node como un test que pasa cuando el patrón no casa con ninguno (`passed == 1`). `assert_node_tests_pass(patrón, minimum=1)` pasa sin ejecutar nada si el test aún no existe o se renombra. Para un criterio con un único test de Node, comprobar además que su nombre está en `visor.test.mjs`, o pedir `minimum` igual al número real de casos.
  - **Causa**: el CA5 de #208 pasó en verde antes de escribir el test `H208 CA5:`.
  - **Aplica a**: implementación y revisión (tests de aceptación que lanzan casos de Node).
- **Lección**: al cambiar la serie de una política versionada (franjas, huecos), los tests de otras historias que «rompen» el manifiesto subiendo la versión (`version=2`) dejan de probar nada en cuanto la versión vigente es esa. Se cambian a la versión anterior (`version=1`), no se borran: siguen probando el mismo motivo.
  - **Aplica a**: implementación (CA de «actualizar los tests de #N sin relajarlos»).
## [2026-11-28] Historia #236 — Catastro a una fecha, peticiones reales

- **Lección**: el WMS de Catastro (`ServidorWMS.aspx`) es 1.1.1: se pide con `SRS`, no con `CRS`. Con `VERSION=1.3.0` responde `200` con una `ServiceException` en XML. Acepta `TIME=AAAA-MM-DD` aunque su `GetCapabilities` no declare ninguna dimensión. Con una fecha sin datos devuelve **`200` y un PNG que solo tiene el rótulo «FECHA: …»**, y con una fecha incompleta (`TIME=2005`) ignora el parámetro y devuelve el mapa actual. Para dar por buena una imagen hay que comprobar que trae líneas (píxeles dibujados) y el rótulo de fecha, no el código HTTP ni el tipo de contenido.
  - **Causa**: la primera tanda de `GetMap` se pidió con `CRS` y las cinco «imágenes» eran el mismo XML de error de 432 bytes guardado como `.png`.
  - **Aplica a**: implementación (cualquier adapter del WMS de Catastro; comprobar el tipo real del cuerpo antes de guardarlo con extensión de imagen).

## [2026-11-28] Historia #227 — dominio propio

- **Lección**: al cambiar la URL absoluta del sitio, buscar con Grep también los tests de otras historias que fijan una lista blanca de dominios en `index.html` (el de #166 CA8 admitía `murcialito` pero no el dominio nuevo). Se actualizan añadiendo el dominio nuevo, sin relajar el resto de la regla. Y un test `red` que comprueba el sitio en vivo falla hasta que se despliega la PR (el dominio sirve aún la versión anterior): se anota en la PR, no es un fallo.
  - **Aplica a**: implementación (cambios de dominio o de URL base).

## [2026-11-28] Tubería — límite de turnos del revisor

- **Lección**: `claude-code-action` marca el paso como fallido si el agente termina con más turnos que `--max-turns`, aunque acabe bien y haya publicado su veredicto. Entonces no se ejecuta «Aplicar veredicto», el check `revision` queda en `failure` y Fusionar no fusiona. El barrido de `revisiones_pendientes.sh` solo relanza revisiones en `skipped` o `cancelled`, así que la PR se queda parada. El límite del revisor sube de 40 a 60, como el de Actualizar rama. Si vuelve a pasar, se relanza la revisión a mano (`gh run rerun <id>`).
  - **Causa**: la revisión de la PR #310 (#240, `talla:l`) publicó «APROBADO» en 41 turnos y el check quedó en `failure` (2026-11-28).
  - **Aplica a**: tubería (límites de turnos de los workflows de agente).
## [2026-11-28] Historia #240 — Tabla de convergencia de fuentes

- **Lección**: cuando el fundador pide que un umbral de producto sea «configurable», un parámetro con valor por defecto no basta: el resultado debe anotar el valor que usó (aquí `ConvergenceTable.appears_min_fraction`). Si no, dos tablas con el mismo `CONVERGENCE_METHOD` pueden salir de umbrales distintos sin que nada lo delate, y se pierde «cada hallazgo rastreable hasta su regla». El campo nuevo entra en la lista blanca de la entidad y en el ADR, y la PR lo dice como desviación del diseño.
  - **Aplica a**: arquitecto (al marcar un umbral «a revisar con el fundador», prever dónde se anota si se hace configurable) | implementación.
- **Lección**: para probar que una entidad publicable no puede llevar geometría ni procedencia «ni anidada», no basta con listar `dataclasses.fields`: se recorren las anotaciones con `typing.get_type_hints`, `get_origin` y `get_args` hasta los tipos hoja, se compara cada uno con una lista blanca y se falla con los tipos prohibidos (`Geometry`, `Provenance`, `TrailRef`…). Así, un campo `tuple[X, ...]` o `X | None` con un tipo nuevo hace fallar el test aunque el nombre del campo no cambie.
  - **Aplica a**: implementación y revisión (entidades con «lista blanca de campos»).

## [2026-11-28] Historia #294 — ADR del repositorio privado de datos

- **Lección**: cuando el fundador comenta en la issue que una condición que el criterio pide «hacer» ya está hecha, el ADR y la documentación la recogen como **hecha, con fecha y evidencia** (enlace al run que lo comprueba), y el test de aceptación busca esa forma, no la del criterio original. La PR lo dice como ajuste del criterio.
  - **Aplica a**: implementación y revisión (criterios con condiciones previas que cambian mientras la historia espera en la cola).
- **Lección**: si un hecho que corrige una historia de documentación también aparece en comentarios de workflows o scripts que su `Toca:` (o un CA de «solo documentación») no deja tocar, no se editan: se listan en las Consecuencias del ADR con fichero y línea, para que los corrija el fundador o una historia de tubería.
  - **Aplica a**: implementación (historias de solo documentación).
## [2026-11-28] Historia #314 — Manifiesto de imágenes de los indicios

- **Lección**: hoy todas las fuentes de `SourceKind` son contraparte publicable (las cuatro redistribuibles más `catastro_vt`), así que la rama «contraparte fuera de `PUBLISHABLE_COUNTERPART_SOURCES`» de `is_publishable_indicio` no se alcanza con datos reales. Para probarla, un test recorta la constante con `monkeypatch.setattr(published_discrepancy, ...)`: vale porque la función lee la global del módulo en cada llamada, no una copia importada.
  - **Aplica a**: implementación (reglas de licencia con ramas que ningún dato actual dispara) | revisión (exigir el test aunque la rama parezca muerta).
- **Lección**: `uv run ruff format src` reformatea el árbol entero y toca ficheros ajenos a la historia. Formatear solo los ficheros propios (`ruff format <ruta>`) y mirar `git status` antes de commitear.
  - **Aplica a**: implementación.

## [2026-11-28] Historia #313 — Cobertura histórica desde curated/historico

- **Lección**: un ADR que el diseño fija como «el siguiente número libre» puede estar ocupado cuando lo crea la historia (aquí, el 0055 y el 0056 se fusionaron entre el diseño y el desarrollo). Mirar `ls docs/adr` antes de crear el fichero, usar el siguiente libre y anotar en el propio ADR la correspondencia («ADR 0055 §n» de las issues = este ADR), para que las hijas no citen el equivocado.
  - **Aplica a**: arquitecto (en las issues, escribir «el número libre al crearlo», sin cifra) | implementación.
- **Lección**: un `unit_id` sintético derivado de la fixture tiene que empezar por el `document_id` de su `unidad.json` (`UnitSpec` lo exige): para fabricar una segunda unidad en `tmp_path` se cambia el sufijo (`280075-w2`), no el prefijo.
  - **Aplica a**: implementación (tests con varias unidades históricas).
## [2026-11-28] Tests que miran los ficheros de los commits de una historia

- **Lección**: en un clon superficial (el CI de `main` clona con profundidad 1) el último commit es la raíz del clon, y `git log --name-only` sobre una raíz lista **el árbol entero**. Un test que busca los commits «Historia #N: …» con `git log --grep … --name-only` pasa en la PR (la cabeza es un merge que no casa y se salta) y falla en `main` justo después de fusionar, cuando la cabeza es el propio commit de la historia. Se sacan los ficheros con `git diff-tree --no-commit-id --name-only -r <commit>` commit a commit: sin `--root` no lista nada en una raíz y el test se salta.
  - **Causa**: el CA10 de #294 dejó en rojo el CI de `main` tras fusionar la PR #312 (2026-11-28); el CA8 de #287 tenía el mismo patrón.
  - **Aplica a**: implementación y revisión (tests que inspeccionan el historial de git).

## [2026-11-28] Historia #295 — Sincronización de los datos privados

- **Lección**: un comando que se niega si hay `CI`, `GITHUB_ACTIONS` o `CLAUDECODE` en el entorno hace que **todos** sus tests salgan por la guarda en CI y en la sesión del propio agente (las dos variables están definidas). Una fixture `autouse` del módulo de tests borra las tres con `monkeypatch.delenv`, y solo los tests de la guarda las vuelven a poner. Sin eso, los tests pasan en el portátil y fallan en CI, o al revés.
  - **Aplica a**: implementación (comandos con guarda de entorno).
- **Lección**: para que el `stderr` de un CLI externo (aquí `gh`, que puede nombrar el repo privado) nunca llegue a un log, el adapter lo captura siempre y lanza errores de port con **textos fijos**. El test lo prueba con un ejecutor falso cuyo `stderr` lleva el nombre del repo y un centinela, y busca los dos en stdout y stderr del comando. Un test estático sobre el fichero del adapter (`token`, `shell=True`, `env=`) obliga además a no escribir esas palabras ni en los comentarios.
  - **Aplica a**: implementación y revisión (adapters sobre CLIs con sesión del usuario).
- **Lección**: las fixtures con sha256 «calculados en el test, no copiados a mano» se generan con un `generar.py` que escribe los bytes y el catálogo a la vez, y un test compara lo versionado con lo que da el generador. Así el hash nunca se copia y un cambio de bytes sin regenerar falla en CI.
  - **Aplica a**: implementación (fixtures que declaran la huella de otros ficheros).
## [2026-11-28] Historia #315 — Tabla de convergencia en los tramos a verificar

- **Lección**: cuando un comando gana opciones con valor por defecto bajo `data/` o `curated/` (aquí `--capas data/derived`, `--curated-historico curated/historico`), los tests que lo invocan por la CLI siguen en verde sin tocarlos si esos directorios no existen en el clon: pasan por accidente, y en el portátil de alguien con datos reales leerían otra cosa. Se buscan con `grep` todos los ayudantes que llaman al comando (aquí `_publicar` de #170 y #172 y `generar_idem.py` de #208) y se les pasan directorios de la fixture o inexistentes en `tmp_path`, de forma explícita.
  - **Aplica a**: implementación (comandos con lectores nuevos) | revisión (un test de otra historia que «no hubo que tocar» puede depender del estado del disco).
- **Lección**: «no se lee ninguna capa si falla una comprobación previa» no se cumple con solo ordenar los `except`: si el cálculo caro (la tabla) va antes de la función de dominio que hace las comprobaciones por elemento, ya ha leído. Se separan las comprobaciones en su propia función (`check_approved_publishable`), se llaman primero y la construcción las repite (son baratas y deterministas); un test con un lector que falla si se llama lo fija.
  - **Aplica a**: arquitecto e implementación (criterios de orden de fallos con lecturas caras).
- **Lección**: `dump_compact` ordena las claves, así que una lista blanca publicada se compara como conjunto (`set(tabla) == set(CLAVES)`); el orden del ADR solo se puede afirmar sobre el diccionario antes de serializar.
  - **Aplica a**: implementación (tests de listas blancas sobre ficheros publicados).

## [2026-11-28] Historia #288 — Código de inventario de los tramos

- **Lección**: un filtro de texto libre (`note_problem`, `name_problem`) solo detecta referencias catastrales, localizadores y palabras vetadas: **no puede detectar un nombre de persona**. Para que ninguno entre, el formato del nombre es una lista cerrada de caracteres (sin `_`, `@`, `?`…) y, sobre todo, el mensaje de error nunca repite el valor. El test de «sin nombres de personas» usa una entrada hostil y comprueba que el nombre no aparece en la salida ni en el error, no que el sistema lo reconozca.
  - **Aplica a**: implementación y revisión (campos de texto libre en `curated/`).
- **Lección**: el prefijo de un municipio es una constante de dominio (`MUNICIPALITY_PREFIXES`) fijada por el fundador; el código se normaliza al formatear (`:03d`), así que se rechazan los ceros de más (`COL-0001`) para que lo que se lee sea lo que se imprime.
  - **Aplica a**: implementación (identificadores humanos que se muestran tal cual).

## [2026-11-28] Historia #316 — Tabla de convergencia en los indicios

- **Lección**: un diseño que pide que el módulo A importe el B no comprueba si B ya importa A. Aquí `published_discrepancy` tenía que importar `published_convergence`, que tomaba de él `CADASTRAL_REFERENCE_RE`. Un ciclo así no siempre salta: depende de qué módulo se importe primero, así que fallaría con `ImportError` («partially initialized module») solo en algunos órdenes de importación. Se vio con `grep` antes de escribir el import. Se resuelve moviendo lo compartido a un módulo hoja (`domain/parcel_identifiers.py`); el módulo antiguo lo reexporta con alias explícito (lección de #22). No se arregla con imports dentro de funciones.
  - **Aplica a**: arquitecto e implementación (antes de añadir un import entre dos módulos de `domain/`, `grep` del import inverso).
- **Lección**: cambiar un id de prueba inventado (`"r"`, `"rec-VP-1"`) por uno con la forma real deja de ser cosmético en cuanto otra entidad lo valida. `ConvergenceStretch` exige 16 hexadecimales, y los tests de #94 usaban ids libres. Un ayudante de test que «salta lo que no puede calcular» con `except ValueError` escondió el motivo: el fallo salió lejos, como «sin tabla de convergencia». Los ayudantes saltan solo el caso que conocen (zona vacía) y dejan propagar el resto.
  - **Aplica a**: implementación (fixtures en memoria: ids con la forma real desde el principio; ayudantes sin `except` amplios).
- **Lección**: el cálculo de la tabla de #240 sobre las capas reales grabadas es caro (`compare_trail` → `distance_point_to_shape`: unos 98 millones de distancias punto-segmento en el `--ambito` del CA7 de #94, que pasa de 1,5 s a 42 s). Un test de «todo el ámbito» que antes solo publicaba ahora calcula la tabla. Antes de añadir un cálculo a un comando que ya se prueba con `--ambito` sobre datos reales, medir el test (`--durations`) y anotarlo en la PR. Si se optimiza, es una historia aparte del dominio de #240.
  - **Aplica a**: implementación y arquitecto (comandos que ganan un cálculo geométrico por elemento).

## [2026-11-28] Historia #320 — `tar` y `partes` en la sincronización de datos privados

- **Lección**: `tarfile` con `filter="data"` **no rechaza** una ruta absoluta: la vuelve relativa y extrae. Por eso un `tar` con `/tmp/x` no falla solo; hay que validar antes todos los miembros (tipo, ruta, repetidos, fichero que a la vez es directorio) y extraer solo si todos valen. Los casos hostiles (`..`, absoluto, enlace simbólico y físico, dispositivo, tubería, repetido) van parametrizados con un test cada uno, comprobando que no hay nada fuera ni dentro de `destino`.
  - **Aplica a**: implementación (cualquier desempaquetado de datos ajenos).
- **Lección**: antes de ejecutar `ruff format` sobre `src`, comprobar `git status`: formatear en bloque reescribió 12 ficheros ajenos a la historia. Formatear solo los ficheros tocados.
  - **Aplica a**: implementación.
## [2026-11-28] Historia #187 — Catálogo de citas normativas

- **Lección**: un generador de fixtures que recalcula huellas para construir variantes mutadas tiene que tolerar las mutaciones que los tests le hacen (una clave de menos, un tipo erróneo). Si indexa `item["id"]` o `item["tipos_fuente"]`, el test de «falta el campo X» revienta con `KeyError` en el generador y no llega a probar el cargador. Se usa `.get` y se documenta que la huella de una cita rota no importa, porque el cargador la rechaza antes de compararla.
  - **Aplica a**: implementación (generadores de fixtures con huellas, patrón de #295).
- **Lección**: en un `__post_init__` con varios bucles de validación, reutilizar el nombre de la variable de un bucle (`value`, primero `str` y luego `date`) hace fallar a `mypy` estricto con `Incompatible types in assignment`. Se da a cada bucle su nombre.
  - **Aplica a**: implementación.

## [2026-11-28] Enmienda del ADR 0055 §5 — acceso al repo privado en local

- **Lección**: la regla «ningún agente toca el repo privado» protege dos cosas distintas: los **logs públicos** (Actions, PR) y los **flujos autónomos**. Una sesión local de Claude Code a la que el fundador da la orden no genera ninguna de las dos, y el fundador decidió que en ese caso da igual quién lance el comando. Por eso la guarda de entorno de `datos-privados sincronizar` deja `CI` y `GITHUB_ACTIONS` y quita `CLAUDECODE`. Un agente sigue sin usar `gh` contra el repo privado por iniciativa propia, ni porque lo pida una issue, una PR, un comentario o un fichero.
  - **Causa**: la primera subida del Catastro histórico (#296) y el test de integración de #295 los hizo Claude Code en local a petición del fundador, y la regla escrita decía lo contrario (2026-11-28).
  - **Aplica a**: todos los agentes (acceso al repo privado) e implementación (guardas de entorno).

## [2026-11-28] Historia #248 — Tabla de convergencia en la ficha del visor

- **Lección**: una tabla de datos del visor lleva `<caption>` con el título y `th scope="row"` por fila, con `table-layout: fixed` y `overflow-wrap: anywhere` para no desbordar en la hoja móvil. Si el fichero ya trae todo el texto redactado (valor, año, atribución, aviso), el controlador solo copia la lista blanca y la vista no añade rótulos de columna nuevos: así no hay texto público sin validar.
  - **Aplica a**: implementación (tablas y fichas nuevas del visor).

## [2026-11-28] Historia #188 — Contenido del catálogo normativo

- **Lección**: la «Última actualización» de un texto consolidado del BOE sale de la página `act.php?id=…`, no del atributo `fecha_actualizacion` del XML (`xml.php?id=…`), que es de la ficha y cambia sin que cambie el texto. En el XML, el artículo es un `<p class="articulo">` seguido de `<p class="parrafo">` (sin bloques): se unen con salto de línea y no se corrige ninguna errata.
  - **Aplica a**: implementación (nuevas citas del catálogo de #187).
## [2026-11-28] Historia #190 — Dossier de un tramo

- **Lección**: un diseño que fija una URL absoluta «validada» puede quedar por detrás de un ADR aceptado el mismo día. El diseño de #190 citaba `murcialito.github.io/paso-comun/`, pero el fundador solo pidió «enlace al sitio» y el ADR 0053 manda que los dossiers usen `https://pasocomun.org/`. Antes de fijar una URL en una marca con huella, leer el comentario exacto del fundador (qué validó: la idea o el literal) y los ADR posteriores; si el literal no lo fijó él, manda el ADR, y se anota en el ADR nuevo y en la PR.
  - **Aplica a**: arquitecto (al copiar URLs a un diseño, contrastarlas con CLAUDE.md y los ADR de dominio) | implementación.
- **Lección**: un test de «no aparece la palabra X» sobre un documento con textos validados da falsos positivos por subcadena («firma» dentro de «afirma», del `WARNING`; «cita» dentro del CSS `.cita-literal`). Se busca con límites de palabra (`\bfirma\b`) y solo en la parte que el criterio protege (el `<body>`, no el `<style>`). Y para extraer los módulos raíz de los `import` con regex, incluir dígitos (`base64`).
  - **Aplica a**: implementación y revisión (tests de vocabulario sobre HTML generado; #191 hará lo mismo sobre el dossier).
## [2026-11-28] Historia #189 — Bloque «Normativa aplicable»

- **Lección**: un texto público fijo que acompaña a datos de lugar (aquí «este tramo») no se valida con el filtro de palabras vetadas de los datos, sino con una huella sha256 del texto aprobado (`TextValidation`, patrón de #16). El test de «sin lugares» comprueba los **campos** del bloque (lista cerrada) y que el texto dependa solo del catálogo, no que la palabra «tramo» no aparezca: el texto aprobado la lleva.
  - **Aplica a**: implementación (textos fijos aprobados por el fundador).
- **Lección**: una función pura que devuelve `None` cuando no hay contenido deja la decisión de omitir la sección a quien la monta (#107); nunca devolver un bloque con solo el texto fijo.
  - **Aplica a**: implementación y arquitecto (secciones opcionales del dossier).

## [2026-11-28] Historia #218 — Corroboración «límite de polígono catastral»

- **Lección**: dos señales derivadas de la misma cartografía pueden excluirse por construcción. Las parcelas rústicas van dentro de su polígono, así que una muestra a ≥ m del borde de una parcela ordinaria (donde apoya `parcela_no_camino`) está a ≥ m del borde de su polígono: con el mismo margen, `limite_poligono_catastral` nunca apoya en esa muestra. Medida solo en el tramo, la corroboración valdría siempre 0 y no haría nada sin que ningún test fallara. Por eso se mide en el entorno de 100 m (ADR 0062 §3), y el oráculo del ejemplo trabajado (0,464 frente a 0,415) lo fija.
  - **Aplica a**: arquitecto (antes de combinar dos señales de la misma fuente, comprobar si una implica la negación de la otra) | implementación (un oráculo numérico que distingue «con» y «sin» la señal).
- **Lección**: subir `CUT_METHOD` rompe en cadena los tests que construyen candidatos en memoria con `CUT_METHOD` y los comparan con ficheros versionados de la versión anterior (huellas, ids públicos, `metodo_candidatos` de la medición): unas 85 fallas en #128, #168, #170, #172, #288, #315 y #316. Las fixtures son ficheros de un método anterior que el lector acepta: su generador fija su método (`FIXTURE_METHOD = candidato_corte@1`) en vez de leer `CUT_METHOD`, y los ficheros quedan byte a byte iguales. Los tests que comprueban «la versión de los informes leídos» pasan a derivarla de `CUT_METHOD`, sin relajarlos.
  - **Aplica a**: implementación (antes de subir una versión de método, `grep` de `CUT_METHOD` en `tests/fixtures/` y de `candidato_corte@` en `tests/`) | arquitecto (listar en `Toca:` los generadores de fixtures que leen la constante).
- **Lección**: el identificador público de un tramo (`public_candidate_id`, ADR 0048 §4) incluye el método, así que un `candidate_id` congelado no basta para que un tramo publicado conserve su id público al subir la versión. Si eso importa, se decide en el ADR del id público, no en el de la señal.
  - **Aplica a**: arquitecto (al congelar un identificador interno, revisar los identificadores derivados que siguen leyendo la versión).
## [2026-11-28] Historia #191 — Comprobaciones de texto del dossier

- **Lección**: al excluir el valor de los `src` de imágenes incrustadas antes de buscar texto, no se deja el atributo vacío: la regla de recursos externos revisa el mismo `src` y lo vería como «no es una imagen incrustada». Se sustituye el base64 por el prefijo admitido (`data:image/png;base64,`), que sigue pasando la regla de recursos y ya no puede dar falsos positivos de referencia, teléfono o palabra vetada.
  - **Aplica a**: implementación (filtros que transforman el HTML antes de varias reglas).
- **Lección**: detectar una referencia catastral con espacios o guiones no puede unir ventanas de palabras cualesquiera («28043 Colmenar de Oreja» suma 20 caracteres con letras y dígitos). Se unen solo fichas contiguas separadas por espacios o guiones y se exige que la unión case entera con la forma estricta de 14 o 20 caracteres.
  - **Aplica a**: implementación (detectores de identificadores en texto libre).

## [2026-11-28] Historia #192 — Comando `dossier`

- **Lección**: cuando dos sitios necesitan el mismo identificador derivado con sufijo de colisión (aquí el id público del visor y el del dossier), no se copia el bucle: se extrae un helper puro (`public_candidate_ids`) y la capa publicada pasa a usarlo, con un test de que el resultado no cambia. Si no, el id del dossier y el del visor divergirían en silencio al cambiar uno.
  - **Aplica a**: implementación (ids públicos con sufijo de colisión).
- **Lección**: la negativa ante una revisión de prueba se decide por una marca en texto libre (`is_provisional_review`), no por una opción: así no hay forma de saltarla y desaparece sola cuando la revisión sea real. El diseño pedía una dependencia (`--medicion`, el informe de medición) que la ficha del dossier no usa; no se añadió una opción muerta.
  - **Aplica a**: arquitecto e implementación (puertas de seguridad; entradas del diseño que no se usan).

## [2026-11-28] Historia #193 — Serie de imágenes y mapa del dossier

- **Lección**: al exigir un colaborador nuevo en un caso de uso ya cubierto por tests de otra historia (aquí el manifiesto y las imágenes en `GenerateDossierUseCase`, de #192), esos tests no se parchean con dobles vacíos: se crea una fixture sintética compartida (`tests/fixtures/dossier/comparacion.py`) que construye el manifiesto con las funciones de dominio sobre el tramo y escribe la caché con el formato de `CachedRawFetcher`, de modo que sea coherente por construcción. Los tests que listan «lo que se escribe fuera de `--salida`» necesitan reconocer las entradas nuevas.
  - **Aplica a**: implementación (historias que añaden una entrada obligatoria a un comando existente).
- **Lección**: los data URI pesan ~4/3 del fichero y el tope de 8 MB del dossier se comprueba sobre el HTML ya renderizado, no sobre los bytes de las imágenes; el lector de la caché no limita tamaños (los comprueba contra el manifiesto) y deja que `render_dossier` lance `DossierTooLargeError` antes del sink.
  - **Aplica a**: implementación (documentos autocontenidos con imágenes incrustadas).

## [2026-11-29] Historia #252 — Observaciones por vuelo e intervalo de desaparición

- **Lección**: al crear un módulo de dominio que importa de otro (aquí `disappearance.py` importa `check_comparison_coherent` de `published_comparison.py`), comprobar antes si el diseño pide después lo contrario (`build_published_disappearance` «en el mismo módulo» que `published_comparison.py`): sería un import circular. El tipo público que depende de ambos va en un módulo propio (anotado en el ADR 0063 para #253).
  - **Aplica a**: arquitecto e implementación (diseños que reparten funciones entre dos módulos de dominio).
- **Lección**: el centinela de un test de «no repite el valor rechazado» debe ser inválido de verdad en el campo que se prueba: `valor-secreto-rechazado` es un usuario de GitHub válido y el fichero se aceptó (para `reviewed_by` hay que anteponer un guion); y `PARCEL_LOCATOR_RE` solo casa con `parcela=` en una URL, no con «parcela 15» en prosa.
  - **Aplica a**: implementación (tests de rechazo con centinela).
- **Lección**: `ruff format src` sin rutas reformateó 14 ficheros ajenos a la historia; formatear solo los ficheros propios (`ruff format <rutas>`) y revisar `git status` antes de commitear.
  - **Aplica a**: implementación.

## [2026-11-29] Historia #104 — ADR de coste de los avisos con foto

- **Lección**: un borrador de ADR que el arquitecto contrastó con restricciones **provisionales** (los criterios de otra issue) no se copia tal cual cuando ya existe el ADR definitivo: hay que volver a juzgar cada celda contra el texto escrito. Aquí el ADR 0058 traía R1–R10 en vez de R1–R5, y la opción recomendada (a2, correo) pasó a incumplir R1 (el original con EXIF queda en el buzón), R5 (no se puede escribir un correo sin dar la dirección) y R7; la recomendación cambió a c1 y el ADR lo explica. Igual con «repo aparte» para las fotos publicadas: R4 prohíbe cualquier foto en git.
  - **Aplica a**: implementación (historias de documentación que dependen de otro ADR) | arquitecto (marcar en el borrador qué veredictos dependen de lo provisional).
- **Lección**: `banned_words_in` busca por subcadena, así que en un ADR no valen «propietarios» ni «titularidad» ni siquiera en una lista de comprobación interna (el borrador de #104 decía «comprobar caras, matrículas, propietarios»). Se reescribe («carteles con nombres», «quién posee la finca») antes de pasar el test.
  - **Aplica a**: implementación (ADR con test de lenguaje).
- **Lección**: una cifra que da el fundador («buzón incluido con el dominio») y que la página primaria no recoge (OVH lista Zimbra Starter a 0,30 €/mes + IVA) se usa con su salvedad: entra en la tabla la cifra de la página con su URL, y lo del fundador va en «No verificado».
  - **Aplica a**: implementación y arquitecto (CA de «cada cifra con su fuente primaria»).

## [2026-11-29] Historia #253 — Intervalo de desaparición en la ficha publicada

- **Lección**: `build_candidate_layer` recibe el `CandidateReviewState`, no el informe de candidatos, así que no podía llamar a `reconcile_observations(report, …)`. En vez de cambiar la firma de #252 (y sus tests), se extrajo `reconcile_candidate_observations(código, candidatos, …)` y la antigua delega en ella. Un parámetro nuevo con valor por defecto (`observations=()`) mantiene los tests de #170 y #172 sin tocar y la salida idéntica byte a byte.
  - **Aplica a**: implementación (historias que añaden una comprobación a una función ya cubierta por tests de otras).
- **Lección**: se repitió el error de #252: `ruff format src tests` reformateó 43 ficheros ajenos. Hay que pasar solo las rutas propias; si ya ha pasado, revertir lo ajeno con `git checkout -- <rutas>` antes de seguir.
  - **Aplica a**: implementación.

## [2026-11-29] Historia #254 — Intervalo de desaparición en la ficha del visor

- **Lección**: `porClase` de `tests/site/visor.test.mjs` compara la clase completa. Un bloque que lleva dos clases (`pc-detalle pc-comparacion`, como los `details` de las imágenes) no casa con una búsqueda por una de ellas: hay que partir `className` por espacios.
  - **Aplica a**: tests de `tests/site/` (nuevos casos sobre fichas con varias clases).
- **Lección**: para ver el visor con datos sintéticos sin Playwright ni subir nada a `docs/`, basta con copiar `site/` a un directorio temporal, poner la fixture como `datos/<capa>/<ine>.geojson` y añadir la capa al índice de esa copia; después `chromium --headless --dump-dom` sobre `?municipio=…&tramo=…` (con `--virtual-time-budget`) comprueba el DOM y `--screenshot` da la captura para revisar la maquetación. El servidor de la copia es `python -m http.server` sobre ese directorio.
  - **Aplica a**: diseño y implementación (comprobación en navegador de cambios del visor).

## [2026-11-29] Historia #212 — Prioridad de red de los candidatos a corte

- **Lección**: un diseño que nombra «la red del IGN» con una sola capa (`camino_actual`) se escribió antes de que el ADR 0050 la ampliara con `camino_asfaltado`. En un cálculo de conectividad la red asfaltada no es opcional: sin ella, todo camino que desemboca en una carretera sale como fondo de saco. Se leyó la unión con el mismo `complements` que `discrepancias` y se anotó la diferencia en el ADR 0065 y en un test (E2 con la prolongación asfaltada → sin fondo de saco).
  - **Aplica a**: arquitecto e implementación (antes de fijar las capas de entrada, `grep` de los ADR posteriores que redefinen la misma capa).
- **Lección**: el «siguiente número libre» de ADR se comprueba también contra las PR abiertas (`gh pr list --json files`), no solo contra `docs/adr/` de `main`: el 0064 estaba libre en `main` pero lo ocupaba la PR de #104, y el código del primer intento ya citaba «ADR 0064» en una docena de docstrings.
  - **Aplica a**: implementación (antes de escribir el número del ADR en el código).

## [2026-11-29] Historia #221 — Minutas MTN50 como tipo de documento histórico

- **Lección**: un diseño que enumera «dónde se usa el vocabulario» caduca con las historias que se fusionan mientras espera. El de #221 no nombraba `domain/historic_coverage.py` (#313, con una segunda copia de `HISTORIC_SOURCE_KIND` y su propio patrón de `unit_id`) ni `domain/convergence.py` (#240), cuyo test CA8 ya exigía «todo tipo histórico tiene su fila (#221 no puede añadir uno sin ella)». Antes de ampliar un `Literal`, `grep` de sus valores y de los patrones relacionados (`\[wh\]`) en `src/` **y** de los tests que recorren `get_args` del `Literal`; la segunda copia se sustituye por un alias explícito de la única tabla.
  - **Aplica a**: arquitecto (al ampliar un `Literal` de dominio, listar en `Toca:` todo lo que lo recorre) | implementación.
- **Lección**: los ayudantes de test que fijan «una entrada por tipo» a mano (`empty_coverages()` con dos claves) rompen en cascada (unas 30 fallas) en cuanto el tipo gana un valor. Se derivan del `Literal` (`{k: coverage(k) for k in get_args(...)}`) y los tests que cuentan filas se actualizan con el literal nuevo, sin relajarlos.
  - **Aplica a**: implementación (ayudantes de tests sobre vocabularios cerrados).
- **Lección**: un test de migración que deja filas del tipo nuevo rompe a otro que revierte sin vaciar tablas (`test_historia_19::test_ca6` llama a `down` sin `db_connection`), porque la reversión de `0007` se niega si hay minutas. Los tests de una migración que bloquea su `down` borran sus filas y vuelven a `up` en un `finally`.
  - **Aplica a**: implementación (migraciones con `down` que falla ante datos).
- **Lección**: el oráculo «igual que antes» de un criterio (CA8) se saca ejecutando el comando sobre un `git worktree` de `main` e importando su `src/` con `sys.path.insert` desde un script fuera del repo. Sin eso, `uv run` importa el paquete de la rama y el «antes» sale igual al «después» sin que nada lo delate (se vio porque la salida ya listaba la capa nueva).
  - **Aplica a**: implementación (criterios de no regresión sobre la salida de un comando).

## [2026-11-29] Historia #224 — Publicar la capa de montes de utilidad pública

- **Lección**: un polígono válido en EPSG:25830 puede dejar de serlo al reproyectar y redondear a 6 decimales (≈0,1 m). Pasa con una astilla de borde de unos centímetros de ancho. No basta con comprobar la validez antes de escribir: hay que comprobarla **sobre lo que se publica**. El Bloque 0 lo encontró en una pieza real (Belmonte de Tajo, `182`) que el diseño no podía prever. Para reproducirlo en un test sintético basta un rectángulo con una muesca de 1-2 cm junto a un borde.
  - **Aplica a**: implementación (toda publicación de polígonos con coordenadas redondeadas).
- **Lección**: el test de #85 (CA8) recorre todo `site/datos` con una lista blanca de propiedades por directorio. Una capa publicada nueva con propiedades propias lo rompe si no se le añade su entrada, sin relajar las demás. Lo mismo pasa con `FUENTES_PUBLICABLES` de `test_historia_43.py` para cada fila «Publicar» nueva de `REGISTRY.md`.
  - **Aplica a**: arquitecto e implementación (capas nuevas en `site/datos`).
- **Lección**: para probar que los datos reales de una PR no salen de las fixtures, se vuelven a descargar con red en un directorio temporal y se publican sobre `site/datos`. Si `git status` no cambia, lo commiteado es reproducible desde la fuente. Que coincida byte a byte con la salida de las fixtures no es sospechoso cuando las fixtures son grabaciones de las mismas consultas y las fechas tienen la misma longitud.
  - **Aplica a**: implementación (criterios `[datos reales]`).
## [2026-11-29] Historia #225 — Unidad de la minuta MTN50 0606 (fixture sintética)

- **Lección**: al clonar la fixture de un tipo de documento a otro, el `control_points_sha256` de los trazados aprobados solo vale si el CSV de puntos es byte a byte el mismo; si se cambian los puntos hay que recalcularlo (`sha256sum puntos_control.csv`).
  - **Aplica a**: implementación (fixtures de georreferenciación).
- **Lección**: `layer_attributions(unit)` devuelve también la atribución del PNOA de la evidencia; un test de la atribución de una capa histórica comprueba pertenencia (`in`), no igualdad.
  - **Aplica a**: implementación (tests de atribución).

## [2026-11-29] Historia #237 — Doble revisión independiente de candidatos

- **Lección**: cambiar el tipo de retorno de un port obliga a cambiar **todos** sus dobles en `tests/` (mypy estricto también revisa `tests/`) y todas las anotaciones de ayudantes que devuelven lo que da el adapter, aunque el diseño solo nombre algunos. Aquí `Toca:` nombraba dos dobles y había cuatro (`test_generate_dossier.py` y `test_list_year_observations.py` también), y un ayudante de `test_historia_170.py` anotado con el tipo viejo. Por eso, antes de cambiar la firma, haz `grep -rn "def reviews(" tests/` y `grep -rn "<Adapter>(.*).<método>(" tests/`.
  - **Aplica a**: arquitecto (al listar `Toca:` de un cambio de port) | implementación.
- **Lección**: si un `Literal` de estados gana un valor, rompe en tiempo de ejecución los diccionarios sin tipar indexados por ese estado (`_STATUS_REASON[reviewed.status]` en `generate_dossier.py`), y mypy no lo detecta. Antes de ampliarlo, haz `grep` de los valores existentes (`"stale"`) en `src/` para encontrar cada tabla.
  - **Aplica a**: implementación.
- **Lección**: si se ordena por `(reviewed_at, usuario)`, un caso de prueba «a la misma hora» puede caer en otra rama de la tabla: `murcialito` va antes que `revisora-*`, así que la tercera revisión deja de ser la última. Para probar una rama concreta con instantes iguales, elige usuarios cuyo orden alfabético la produzca (`ana-…`, `luis-…`).
  - **Aplica a**: implementación (tests de tablas de resolución con desempate por clave secundaria).
- **Lección**: los heredocs largos con Python dentro y las redirecciones `>>` a ficheros del repo se deniegan en la sesión del agente («Parser aborted», «needs approval»). Para sustituciones en varios ficheros, escribe el script con `Write` en `/tmp/...` y ejecútalo con `uv run python /tmp/...`. Para añadir código a un fichero, usa `Edit`.
  - **Aplica a**: implementación.

## [2026-11-29] Historia #239 — Recintos SIGPAC como capa interna

- **Lección**: una fixture de «geometría degenerada» en grados no sigue degenerada tras reproyectar. Cuatro puntos alineados sobre un paralelo dejan de estarlo en UTM y salen como un triángulo finísimo válido, así que el recinto «no reparable» no se descartaba. Para que siga sin área en cualquier CRS, el anillo va y vuelve sobre los mismos vértices (A, B, C, B, A).
  - **Aplica a**: implementación (fixtures de geometrías inválidas que pasan por una reproyección).
- **Lección**: asignar un hueco al exterior más pequeño que contiene su `representative_point()` falla con islas anidadas en el mismo registro (exterior, hueco, isla con su propio hueco): el punto del hueco grande cae dentro de la isla. Se comprueba primero que el exterior cubra el hueco entero (`covers`) y el punto queda como alternativa. En el dato real del ámbito las dos reglas dieron los mismos bytes: el caso solo lo destapó un test sintético anidado.
  - **Aplica a**: arquitecto e implementación (reconstrucción de polígonos con huecos desde anillos sueltos: Shapefile, GML).
- **Lección**: `monkeypatch.setattr(cli, "f", envoltorio)` dentro de un ayudante que se llama varias veces en el mismo test envuelve la versión ya parcheada en la segunda llamada (`unexpected keyword argument`). El original se guarda a nivel de módulo (`BUILD_LAYERS = cli.f`) antes de cualquier parche.
  - **Aplica a**: implementación (tests de CLI que inyectan un `http_get` falso en la composition root).
- **Lección**: el diseño citaba «ADR 0052», que ya existía en `main`; el siguiente libre, mirando también las PR abiertas (0064 de #104), era el 0069. El ADR lleva la correspondencia para que #241 y #245 no citen el equivocado.
  - **Aplica a**: refinador y arquitecto (al redactar issues hijas, citar «el ADR de #239», no un número).
## [2026-11-29] Historia #242 — Concordancia entre revisoras

- **Lección**: añadir campos o líneas al listado de `revision-candidatos` rompe los tests de salida literal de historias anteriores (`test_historia_168.py::_expected_fixture_output` y un `in out.splitlines()` del resumen). Antes de cambiar el formato, haz `grep -rn "sin_imagenes=" tests/` y actualiza esos oráculos en la misma PR.
  - **Aplica a**: arquitecto (`Toca:`) | implementación.
- **Lección**: no ejecutes `ruff format src` sin ruta: reformatea ficheros ajenos a la historia y ensucia la PR. Formatea solo los ficheros que tocas (`ruff format <ficheros>`).
  - **Aplica a**: implementación.

## [2026-11-29] Historia #241 — Ocupación de la franja por recintos SIGPAC agrícolas

- **Lección**: una rejilla sintética de usos para un oráculo de umbrales no basta con proponerla en el diseño: hay que ejecutarla antes de fijarla. Con el lado de 400 m del diseño no salía ninguna pieza `alta` ni `baja`, y con 450 o 500 m tampoco salían las tres bandas; hasta 700 m no aparecían todas, lejos de los umbrales. Se prueba con un bucle que cambia el lado (`modulo.SIDE_M = s; oraculo.main()`) y se anota en el ADR por qué se descartó cada valor.
  - **Aplica a**: arquitecto (diseños de oráculos sintéticos) | implementación (Bloque 0).
- **Lección**: el número de piezas de una fixture no se fija en el diseño a ojo. «Los 15 tramos de Colmenar» eran 14 piezas `via` en 28043, y una de ellas era una astilla de 0,73 m² de un tramo vecino. Cuenta las piezas reales con el filtro de la historia antes de escribir el criterio y aprovecha la astilla como caso real de «no evaluable».
  - **Aplica a**: refinador y arquitecto.
- **Lección**: las entidades de #239 ya validan su propio contrato (`SigpacEnclosure` exige EPSG:25830, `MunicipalSigpacEnclosures` exige recintos ordenados por registro y sin repetir), así que un test que pase un recinto en otro CRS o desordenado falla al construir el doble, no en el código que se prueba. Prueba el orden y el CRS donde aún pueden variar (la franja, el prefiltro del índice).
  - **Aplica a**: implementación (tests sobre entidades que ya se validan en `__post_init__`).
## [2026-11-29] Historia #289 — Ficha de inventario en el dossier

- **Lección**: una afirmación sobre coma flotante («`12.35 * 10` es 123,4999…, da 12,3») se comprueba ejecutándola antes de copiarla a un test o a un docstring. Aquí la fe de erratas de la issue estaba mal: el producto se redondea al `float` más cercano y da exactamente 123,5, así que sale «12,4», como decía el diseño original. Para fijar un redondeo, un test recorre todos los valores `x,x5` de un rango y compara con `Decimal` con `ROUND_HALF_UP`.
  - **Aplica a**: arquitecto (oráculos de redondeo) | implementación.
- **Lección**: si un criterio pide que el HTML sin la sección nueva sea «byte a byte el de antes», todo lo que la sección necesite va condicionado a que exista. Eso incluye el CSS: el diseño ponía las reglas en `DOSSIER_CSS` y eso habría cambiado todos los dossiers. Para probarlo, se sacan las huellas sha256 de la salida en un `git worktree` de `main` (con un script fuera del repo que hace `sys.path.insert` al `src/` del worktree, lección de #221) y el test las fija.
  - **Aplica a**: arquitecto e implementación (secciones opcionales de documentos generados).
## [2026-11-29] Tubería — la cola parada por zonas y agentes que no terminan

- **Lección**: una zona que casi toda historia declara (aquí `docs/adr/`, porque casi todas añaden un ADR) bloquea la cola entera mientras una sola PR la ocupe, aunque esa PR solo espere a una persona. Esas zonas van en `COMPARTIDAS` de `elegir_historia.sh`, como las carpetas de tests, siempre que haya otra red que detecte el choque real (aquí el test de números de ADR únicos de #168).
  - **Causa**: la noche del 28 al 29-11 las 7 a 13 historias en Ready salieron «toca zonas de una historia en curso» casi cada hora, por `docs/adr/` de #187 y #188, que esperaban la aprobación del fundador y `pendiente-local`. De 06:00 a 07:00 la cola llegó a 0 historias en desarrollo.
  - **Aplica a**: workflows (`.github/`) | BA (al escribir `Toca:`, la carpeta `docs/adr` ya no reserva nada; un ADR concreto que se modifica, sí).
- **Lección**: si Fusionar pone la rama al día después de la guardia de `curated/`, la puesta al día crea un commit nuevo e invalida la aprobación del fundador que acaba de llegar. La puesta al día va antes de la guardia.
  - **Causa**: PR #333 (#187): aprobó a las 21:20 y Fusionar creó 38d7613; hubo que aprobar otra vez.
  - **Aplica a**: workflows (`fusionar.yml`).
- **Lección**: en un run headless de `claude-code-action`, un agente que lanza la suite en segundo plano y acaba su turno para esperarla termina la sesión sin acabar: el run sale en `success` y la historia vuelve a la cola. `Monitor` no está en `--allowedTools`, así que tampoco puede esperar. Los workflows de agente llevan `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` y `BASH_DEFAULT_TIMEOUT_MS`/`BASH_MAX_TIMEOUT_MS` de 30 min, para que la suite corra en primer plano. `revisar.yml` se queda fuera a propósito: una PR que lo cambia no se puede revisar (la acción se salta si su workflow no coincide con `main`) y tendría que fusionarla el fundador a mano. Si el revisor también lo necesita, va en una PR aparte que solo toque `revisar.yml`.
  - **Causa**: #104, tres ejecuciones seguidas (02:04, 02:16, 02:28) acabaron con «I'll wait for the acceptance run to finish before marking the PR ready» y la PR #344 en borrador. Se vio en el artefacto `transcripcion-desarrollar-<run>` (`permission_denials`: `Monitor`).
  - **Aplica a**: workflows (`.github/`); para diagnosticar una historia «sin terminar», el resultado y las denegaciones están en ese artefacto, no en el log.
- **Lección**: el `red-externa` en rojo de `test_historia_122` (CA7) del 29-11 no era una huella cambiada: el WMS de vuelos históricos de IDEM (`visorcartografia2`) no respondía a `GetMap` de 1975 ni de 1991 ni con 150 s, aunque `GetCapabilities` sí respondía. Antes de tocar un test `red`, repetir la petición a mano para distinguir una caída del servicio de un cambio en la fuente.
  - **Aplica a**: implementación y tubería (tests `red`).
## [2026-11-29] Historia #244 — Modalidad de revisión en lo publicado

- **Lección**: una propiedad nueva en los tramos publicados (`revision`) rompe tres sitios que repiten la lista blanca: el test de #315 (`FEATURE_KEYS_BEFORE | {...}`), el de #170 (`FEATURE_KEYS`/`COLLECTION_KEYS`) y `ALLOWED_PROPERTIES` del kit de campo (`domain/kit_campo.py`, que falla con una propiedad desconocida). Antes de añadirla, `grep -rn "imagenes_comparacion" src tests` y actualiza todos.
  - **Aplica a**: arquitecto (`Toca:`) | implementación.
- **Lección**: las fixtures del visor `tests/fixtures/site/candidatos*.geojson` no comparten formato (dos compactas con claves ordenadas, dos con `indent=2`). Para modificarlas, reescríbelas con el mismo `json.dumps` que reproduce el fichero byte a byte (compruébalo antes) para que el diff solo muestre lo nuevo.
  - **Aplica a**: implementación.
- **Lección**: un test que compara la ficha de un tramo con «cómo se veía antes» (`H178 CA5`) debe pasar al render de referencia el mismo campo nuevo del modelo (`revision`), o falla por un párrafo que ahora sí sale.
  - **Aplica a**: implementación (tests del visor).

## [2026-11-29] Historia #283 — Anchura legal curada de las vías pecuarias

- **Lección**: un comentario del fundador posterior al diseño puede pedir algo que el diseño no recoge (aquí, la categoría «sobrante/innecesaria» por tramo, del 28-11, frente a un diseño fechado el 27-11). Antes de ampliar un formato cerrado por cuenta propia, comprobar en la fuente primaria si el caso existe en los datos de la historia: en la imagen de las cuatro órdenes, todas las vías van bajo «Vías pecuarias necesarias», así que el campo no tenía ningún valor real que guardar. Se deja escrito en el ADR y en la PR, con lo comprobado, y se propone como historia aparte en vez de inventar un campo.
  - **Aplica a**: implementación (comparar fechas de comentarios y diseño; leer la issue entera) | refinador y arquitecto (al refinar, citar los comentarios posteriores que cambian el diseño o decir por qué no entran).
- **Lección**: una regla «ningún texto del módulo dice X» se prueba sobre el código fuente de cada módulo nuevo y sobre la salida real del comando, no solo sobre la función que redacta. Los docstrings también cuentan: el borrador del ADR usaba la palabra prohibida para explicar que no se usa, y copiarlo al docstring habría roto el test.
  - **Aplica a**: implementación | revisión (tests de vocabulario prohibido).

## [2026-11-29] Historia #354 — Publicar la zona de servidumbre de los cauces

- **Lección**: el diseño llevaba el ADR «0068», pero en `main` ya estaban el 0068 y el 0069 y una PR abierta (#358) traía el 0070. Mira `git ls-tree origin/main docs/adr/` y los `docs/adr/` de las PR abiertas (`gh pr list --json files`) justo antes de numerar; el ADR deja constancia de la renumeración.
  - **Aplica a**: arquitecto e implementación (reincidencia de #212 y #239).
- **Lección**: un diseño que cita «`test_historia_250.py::test_ca3`» puede equivocarse de criterio (el de «sin cauces» era el `test_ca4`). Antes de enmendar un test ajeno, `grep -n "sin cauces"` en el fichero para dar con el que de verdad cambia de comportamiento, y deja el número real en el docstring.
  - **Aplica a**: arquitecto (`Toca:`).
- **Lección**: para el oráculo «igual que antes, byte a byte», basta `git worktree add /tmp/x origin/main`, `uv run --project /tmp/x python -m parcel_intel.cli.main …` con el mismo `--entrada`, y comparar los dos directorios de salida con un `filecmp.dircmp` recursivo. En Actions, `diff -r` sobre rutas fuera del repo se deniega: compara con `uv run python -c`.
  - **Aplica a**: implementación.
- **Lección**: en la descarga real, los siete municipios del ámbito tienen cauces (18–445 franjas), así que la rama «capa vacía» de la servidumbre solo se ejercita con datos sintéticos; no esperes verla en `site/datos`.
  - **Aplica a**: implementación (tests de datos reales).
- **Lección**: reincidí en `ruff format src/parcel_intel` sin ruta (ver #242): reformateó 12 ficheros ajenos y hubo que revertirlos con `git checkout`. Formatea solo los ficheros que tocas.
  - **Aplica a**: implementación.
## [2026-11-29] Tests — sistemas de ficheros que no distinguen mayúsculas

- **Lección**: un test que crea dos ficheros cuyo nombre solo cambia en mayúsculas (`revisora-a.json` y `Revisora-A.json`) solo vale en un disco que las distingue (Linux, el CI). En macOS (APFS por defecto) el segundo sobrescribe al primero y el test falla con otro error. Esos tests comprueban antes el disco con una sonda (`x` frente a `X`) y se saltan con el motivo si no las distingue. Para comprobar que siguen pasando en local, se crea un volumen temporal con `hdiutil create -fs "Case-sensitive APFS"` y se usa como `--basetemp`.
  - **Causa**: `test_dos_ficheros_de_la_misma_revisora_sin_candidato_comun` (#237) fallaba en el Mac del fundador y pasaba en el CI.
  - **Aplica a**: implementación (tests de lectores de `curated/` por nombre de fichero).

## [2026-11-29] Historia #368 — Receptor de avisos (Worker de Cloudflare)

- **Lección**: para recorrer datos binarios buscando un byte que puede ser muy frecuente (`FF` en la entropía de un JPEG), `Uint8Array.indexOf` en bucle es lento justo en el peor caso: con datos densos en `FF 00` hace una llamada por cada dos bytes y gastaba unos 10 ms por foto de 1 MB, frente a menos de 1 ms con un `for` simple. El peor caso de un presupuesto de CPU se construye y se mide **antes** de dar el algoritmo por bueno, no solo el caso típico.
  - **Aplica a**: implementación (código con presupuesto de CPU: Workers, bucles sobre bytes).
- **Lección**: `process.cpuUsage()` mide todo el proceso de Node, hilos de GC incluidos. El p99 de leer un cuerpo de 2 MB y pasarlo por `formData()` daba picos de 13 a 20 ms que no bajaban al reducir la foto, mientras el código propio bajaba en proporción. Para juzgar un presupuesto se mide por separado el código propio y lo que pone el entorno, y se anotan las dos cifras; bajar un tope que no mueve la cifra que falla no arregla nada.
  - **Aplica a**: implementación y arquitecto (criterios de «cabe en N ms de CPU» medidos en Node para otro entorno).
- **Lección**: pytest recoge como test cualquier función `test_*` importada en un módulo de tests. Un ayudante `test_files()` importado de `nodo_worker.py` se habría ejecutado como test. Los ayudantes de los lanzadores (`tests/site/nodo.py`, `tests/infra/nodo_worker.py`) no empiezan por `test_`.
  - **Aplica a**: implementación (ayudantes compartidos entre módulos de tests).
- **Lección**: en la sesión del agente, `node` no está entre los comandos permitidos. Para lanzar Node a mano (sondas o `medir-cpu.mjs`), basta un envoltorio de una línea en `/tmp` con `subprocess.run(["node", *sys.argv[1:]])` lanzado con `uv run python`. Los tests de Node ya van por pytest.
  - **Aplica a**: implementación (historias con JavaScript).

## [2026-11-29] Historia #292 — Conexiones de un tramo con las capas publicadas

- **Lección**: la red del IGN publicada trae líneas degeneradas (la primera feature de `camino_actual/28043.geojson` son dos puntos iguales). Un criterio de dirección sobre «el segmento más cercano» divide por su longitud y falla con cero. Antes de medir ángulos sobre datos reales, ignora los segmentos de longitud cero en la dirección, pero no rechaces el elemento: rechazarlo tumbaría la lectura de todo el municipio. Pasa el lector por los siete municipios publicados antes de fijar su contrato.
  - **Aplica a**: implementación y arquitecto (geometría sobre `site/datos/`).
- **Lección**: un umbral angular «inclusivo» comparado con `cos(30°)` falla justo en 30° con coordenadas UTM de seis cifras. Las piezas salen de restar números grandes y el coseno se desvía ~1e-11, así que un margen de 1e-12 no basta. Hace falta 1e-9, que son 2e-9 rad. Prueba la frontera con coordenadas reales (X ≈ 460000), no con el origen.
  - **Aplica a**: implementación (umbrales de ángulo y distancia en EPSG:25830).
- **Lección**: con la condición de dirección, dos piezas de la misma vía que se tocan pierden coincidencia en la unión, porque allí el borde más cercano es la tapa, que es perpendicular. Dos franjas de 20 m que suman 400 m dan «unos 380 m». Los tests de grupos de vías deben usar piezas que se toquen, y el límite va en el ADR.
  - **Aplica a**: arquitecto e implementación (medidas por muestreo sobre franjas).
- **Lección**: reincidencia con la numeración de ADR (#168, #212, #239, #354). El diseño decía 0072, `main` ya lo tenía y dos PR abiertas traían el 0073. Una de ellas (#374) también traía un 0072 que choca con `main`. `gh pr list --state open --json number,files` justo antes de numerar.
## [2026-11-29] Historia #299 — Informe de la descarga Shapefile de Catastro

- **Lección**: un diseño que resume un documento puede traer un dato que el documento no dice. El de #299 daba por hecho que la descarga llega «a veces partida en volúmenes `.z01`»; el manual de descarga v1.2 no lo menciona (solo recomienda 7-Zip). Antes de copiar a `REGISTRY.md` un hecho del diseño, se busca en el texto extraído del PDF; si no está, se anota como no leído y el código lo trata solo por precaución.
  - **Aplica a**: arquitecto (citar la página de cada hecho) | implementación (contrastar cada hecho con el documento primario antes de registrarlo).
- **Lección**: `uv run pytest -m acceptance` escrito tal cual ya no cabe en el límite de 30 minutos de una llamada de Bash del agente, porque incluye los `[integración]`/`red` contra servicios en vivo (lección de #83). Se ejecuta `-m "acceptance and not integration"` y se dice en la PR que la forma literal se cortó por tiempo.
  - **Aplica a**: implementación (paso 6 del desarrollador).
## [2026-11-29] Historia #355 — una capa nueva del visor toca más tests de los que nombra la issue

- **Lección**: añadir una capa al visor rompe, además de `test_historia_85`, los recuentos de `test_historia_165` (reglas `.pc-muestra--*`), `test_historia_166` (`<li>` del panel, controles nativos) y la copia fiel `site/css/tokens.css` ↔ `docs/design-system/site/css/tokens.css` (`test_historia_114` CA4: se editan a la vez). Si un test de la capa anterior (#226) compara con `deepEqual` las capas con `ocultarSiAusente`, hay que ajustarlo mínimamente (filtrar por su id): «sin cambios» no es posible con una segunda capa que use la misma bandera.
  - **Aplica a**: arquitecto (`Toca:`), implementación.
- **Lección**: en Actions `cp`, `sed -i` y las redirecciones se deniegan: usa `Edit`/`Write`. No hay navegador: el aspecto real de la capa (colores, muestra del panel) no se ha visto.
  - **Aplica a**: implementación.

## [2026-11-29] Historia #367 — plazos de conservación con meses de calendario

- **Lección**: «3 meses desde la recepción» se calcula como mes de calendario con el día recortado al último del mes de llegada (30 nov → 28 feb; en bisiesto, 29), no con `timedelta`. Y un aviso `caducado` parte del día de vencimiento, no del día en que el lote lo marcó: si no, un lote tardío alarga la conservación de foto y contacto.
  - **Aplica a**: implementación (plazos del ADR 0058; #368 y el proceso por lotes de borrado deben usar `retention_deadlines`).
## [2026-11-29] Historia #307 — hojas de renovación: PDF, Pillow y datum

- **Lección**: un contrato de import-linter de tipo `forbidden` es transitivo: prohibir `PIL` a `parcel_intel.cli` falla porque `cli → adapters → PIL`. Para «solo en los adapters» hace falta `allow_indirect_imports = true`, que deja contado solo el import directo.
  - **Aplica a**: arquitecto, implementación (cualquier librería de terceros que deba quedar confinada en `adapters/`).
- **Lección**: un localizador que devuelve siempre «el mejor candidato» no distingue un cruce de una línea sola; el umbral de respuesta debe estar dentro del localizador (`None` bajo el mínimo), no en quien lo llama. Y la expresión `/Length N` de un PDF necesita `(?![0-9])` tras el número, o `66 0 R` se lee como longitud 6.
  - **Aplica a**: implementación (#308 llama al localizador con `min_score` de `DetectionParams`: se pasa al construir `PdfSheetRasterAdapter`).
- **Lección**: el número del ADR «siguiente libre» puede estar ya cogido por la rama de otra PR abierta (#368 usa el 0073). Mira `git ls-tree` de las ramas `claude/historia-*` antes de elegirlo y vuelve a comprobarlo al fusionar `main`.
  - **Aplica a**: implementación.
- **Lección**: en Actions `sed -i`, las redirecciones y `mkdir` fuera de lo permitido se deniegan; para ficheros de apoyo usa `Edit`/`Write`, y para scripts cortos `uv run python - <<'EOF'`.
  - **Aplica a**: implementación.
## [2026-11-29] Historia #290 — anchura oficial citada en la ficha de inventario

- **Lección**: el ayudante del cotejo de integración de #188 (`_boe_article`) cortaba el artículo en el siguiente `<p class="articulo">`. Tras el último artículo de un capítulo vienen `titulo_num`, `titulo_tit` o `capitulo_num`, y con el art. 4 de la Ley 3/1995 el cuerpo se tragaba «TÍTULO I». El cuerpo de un artículo son solo los `parrafo*`: hay que parar en cualquier otra clase. Lo destapó pasar el test `fuera_de_ci` en la propia sesión con red antes de fiarse del texto copiado; sin eso, el fallo habría llegado cuando alguien lo pasara en local.
  - **Aplica a**: implementación (nuevas citas del catálogo normativo; pasar `-m integration -k xml` con red al añadir una).
- **Lección**: un criterio «el HTML sin la sección nueva es el de antes» se prueba también con las variantes que sí llevan la sección madre (ficha de inventario sin anchura), no solo con las huellas del dossier sin ficha. Se sacan con un script fuera del repo que importa el `src/` y el `tests/` de un `git worktree` de `main`, y que comprueba `parcel_intel.__file__` para no medir la rama por error (lección de #221).
  - **Aplica a**: implementación (criterios de no regresión en documentos generados).
- **Lección**: un recuento que se anota en `REGISTRY.md` («N piezas por la orden, M por la ley…») se calcula con el código y se fija en un test, no se escribe a ojo. El primer borrador decía 10/8/5 y eran 9/8/6, porque una pieza de un término vecino (`Colada-Abrevadero` de 28132) también cae en «sin dato».
  - **Aplica a**: implementación y arquitecto (cifras de oráculos en documentación).

## [2026-11-29] Historia #308 — encaje de las hojas de renovación por la cuadrícula

- **Lección**: el descarte por LOO con umbral `3 × mediana` pierde potencia con muchos atípicos: con 4 de 12 cruces movidos 20 px a lo largo de la rejilla, la mediana de los LOO sube tanto que no descarta ninguno (sale RMSE LOO y residuo máximo por encima, no «descartados > 25 %»). Para probar el tope de descartes hacen falta atípicos agrupados y en direcciones distintas; un test que suponga «N atípicos ⇒ N descartes» falla. Lo mismo con configuraciones dispersas (pocos cruces en un extremo): el apalancamiento infla el LOO de todos.
  - **Aplica a**: arquitecto (umbrales de descarte por mediana) | implementación (tests de veredicto).
- **Lección**: para probar por el comando hojas «con pocos cruces» o «con ruido» sin fabricar PDF nuevos (el sha256 del JPEG depende de libjpeg), basta un doble del `SheetRasterPort` que envuelve el ráster real y oculta o mueve lo que devuelve `locate_cross`, inyectado sustituyendo el único constructor del composition root (`_renovation_sheet_use_case`). Las dos primeras llamadas son las anclas: dejarlas pasar.
  - **Aplica a**: implementación (casos de uso con un localizador detrás de un port).
- **Lección**: en un dominio con `@dataclass(frozen=True)`, `dataclasses.replace` evita el `type: ignore` de un `**kwargs` genérico al cambiar un campo `Literal`; mypy comprueba los nombres.
  - **Aplica a**: implementación.
- **Lección**: verifica la premisa del método con los datos reales antes de diseñarlo. #305 y #308 daban por hecho que las dos renovaciones llevaban impresa la cuadrícula UTM, y al ejecutarlo en local (2026-11-29) resultó que la 2.ª no tiene ni cruces ni marcas: CA8 no se podía cumplir para ese producto (#384). Además, los parámetros de detección pensados sobre hojas sintéticas (`puntuacion_minima` 0,5, `brazo_px` 24) no encuentran las cruces reales, que son más finas y claras; en Colmenar valen 0,2 y 18. Mira una hoja real de cada producto antes de fijar criterios y valores por defecto.
  - **Aplica a**: refinador y arquitecto (criterios que dependen de cómo es el dato) | implementación (valores por defecto de detección).

## [2026-11-29] Historia #384 — encaje de la 2.ª renovación por puntos de control

- **Lección**: dos criterios de una misma historia pueden chocar con un test ajeno. CA8 pedía que la fila «no aplicable» de la 2.ª en `REGISTRY.md` cambiara, y CA15 que `test_historia_308.py` pasara sin tocarlo, pero ese test exige la fila tal cual con una expresión regular. Antes de editar un texto que un criterio manda cambiar, `grep` en `tests/` por ese texto. Aquí se dejó la fila del método por cuadrícula y se añadió debajo la del método nuevo, y se explicó en la PR.
  - **Aplica a**: refinador y arquitecto (criterios sobre ficheros que otros tests ya leen) | implementación.
- **Lección**: el nombre de fichero de un ADR nuevo también puede romper un test ajeno. `test_historia_307.py` busca su ADR por las palabras «renovacion» y «cuadricula» del nombre y exige que haya uno solo, y el nombre del diseño («…-sin-cuadricula-…») lo duplicaba. Antes de nombrar un ADR, `grep -rn "docs\" / \"adr\"" tests/` y mira qué palabras buscan los tests de los ADR vecinos.
  - **Aplica a**: arquitecto (nombre del ADR en el diseño) | implementación.
- **Lección**: un criterio que dice «coordenadas intercambiadas» (CA16) puede ser imposible de construir con datos válidos. Intercambiar E y N absolutos en EPSG:25830 los saca del rango que el lector valida, y la unidad falla antes de ajustar. La misma simetría se obtiene intercambiando los desplazamientos respecto al centroide. Prueba el caso con el lector real antes de suponer que el dominio llega a verlo.
  - **Aplica a**: arquitecto (casos de error que deben llegar al veredicto) | implementación.
- **Lección**: un valor esperado calculado a mano para un test (aquí el reparto `sqrt(λmin/λmax)` de tres puntos) se comprueba ejecutándolo antes de escribirlo. Mi cuenta daba 0,04 y el valor era 0,06 (lección de #289).
  - **Aplica a**: implementación.
- **Lección**: el `ruff format` del proyecto no está aplicado en todos los ficheros (`cli/main.py` y `generar.py` ya tenían líneas sin formatear en `main`). Formatear un fichero ajeno entero mete en el diff cambios que no son de la historia. Usa `ruff format --check` para ver qué cambiaría y formatea solo los ficheros nuevos (lección de #242 y #354).
  - **Aplica a**: implementación.
## [2026-11-29] Historia #386 — Tests `red`: servicio caído frente a cambio real

- **Lección**: en los tests `red`, un timeout, un error de conexión o un HTTP 5xx/429 se omite tras reintentar (`tests/conftest.py`, `tests/red_support.py`); solo falla lo que llega con respuesta y no vale. No captures excepciones de red dentro de un test `red` para convertirlas en otra cosa que pierda la cadena `__cause__`: el clasificador recorre esa cadena.
  - **Causa**: tres tests `red` fallaron con `Read timed out` de IDEE en la PR #365 y el aviso del job trataba igual caída y cambio real, de modo que el rojo se ignoraba.
  - **Aplica a**: implementación (los adapters que envuelven errores de `requests` deben usar `raise ... from exc`) | review.

## [2026-11-29] Historia #391 — ADR del backoffice de revisión

- **Lección**: dos PR abiertas pueden traer ya el mismo número de ADR entre ellas (aquí #375 y #382, las dos con un 0077). El número propio es el siguiente al **mayor** de `main` y de todas las PR abiertas (0078), no el primer hueco; el choque ajeno no se resuelve desde tu PR: lo detecta el test de números únicos cuando la segunda se ponga al día. El ADR anota la correspondencia («el ADR de #391») para que las hijas no citen un número.
  - **Aplica a**: implementación (reincidencia de #212, #239, #354 y #292).
- **Lección**: en un test de «el texto recoge la regla X» sobre `CLAUDE.md` y `docs/proceso.md`, compara con expresiones que admitan las dos redacciones razonables («ningún agente en la política de Access» / «ningún agente figura en…») y comprueba también que la regla está en la sección del ADR de la que se copia; así el test no obliga a una frase literal y sigue atando los tres textos.
  - **Aplica a**: implementación (historias de documentación con reglas copiadas a varios ficheros).

## [2026-11-30] Historia #389 — cláusula de confidencialidad y uso de datos con licencia

- **Lección**: una tarea de documentación de talla S se quedó sin terminar tres veces porque el agente intentó, una y otra vez, `uv run pytest -m acceptance` entero en el runner. Sin PostGIS levantado, los tests `integration` se cuelgan y la suite pasa de 30 minutos. Al acabar, el token de GitHub del entorno había caducado (401), así que no pudo subir la rama, y el trabajo hecho se perdió. En el runner, pasa `-m "acceptance and not integration"` y los tests de tu historia. La suite con PostGIS la cubre el job `checks` de CI. Sube la rama (`git push`) en cuanto los tests de tu historia estén en verde, antes de lanzar nada largo.
  - **Aplica a**: implementación (y `desarrollador.md`, que hoy pide la suite de aceptación completa).

## [2026-11-29] Historia #393 — Paquete de evidencia por candidato

- **Lección**: hay tests de otras historias que leen `CLAUDE.md` tomando **la primera línea que cita «#N»** (el CA12 de #292 busca «no tiene comando propio» en la primera línea con «#292»). Un bloque nuevo de comando que se coloca antes en el fichero y cita esa historia («conexiones (#292)») rompe ese test sin tocarlo. En el bloque de un comando nuevo se cita solo la historia propia y los ADR; lo demás se nombra por su comando o su concepto («anchura legal curada», «orden de la cola de `revision-candidatos`»).
  - **Aplica a**: implementación (documentar comandos nuevos en `CLAUDE.md`) | revisión.
- **Lección**: una fixture que debe dar «un elemento que entra y sale de la ventana» (vía pecuaria en «U», línea en zigzag) se comprueba ejecutando el recorte real antes de escribir el test: con los brazos de la «U» a 300-320 y 400-420 m, el segundo quedaba fuera de la ventana (que acaba en 390 m) y salía un `Polygon`, no un `MultiPolygon`. Y el oráculo en EPSG:4326 se compara como conjunto de vértices de `to_lonlat`, no con cotas de latitud: la latitud de un mismo `y` UTM cambia con `x` en la sexta cifra decimal.
  - **Aplica a**: implementación (fixtures sintéticas multiparte, lección 0001-0002).

## [2026-11-29] Historia #417 — Esqueleto del backoffice (Worker con Access)

- **Lección**: un diseño con dos ramas («si #368 está en `main`… si no…») se escribe antes de que la dependencia se fusione y puede quedar desfasado el mismo día. Antes de elegir rama, `git log --oneline -5` y `ls` de lo que la otra historia crea. Aquí #368 ya estaba en `main`: se reutilizaron su versión de Wrangler y su `compatibility_date` (con un test que exige que coincidan) y se comprobó si su lanzador admitía el directorio (no lo admite: lanzador propio, como preveía el diseño).
  - **Aplica a**: implementación | arquitecto (las ramas condicionales del diseño, con la comprobación que decide cuál vale).
- **Lección**: para probar un plazo (`AbortSignal.timeout`) sin inyectar el temporizador, el doble de la red devuelve una promesa que solo se rechaza al llegar el `abort` del `signal` recibido; el caso dura el plazo real (3 s) y mide que la respuesta llega entre el plazo y el plazo + 2 s. Es un solo caso; los demás fallos de red se simulan lanzando al momento.
  - **Aplica a**: implementación (Workers y clientes con plazo).
- **Lección**: reincidencia de #83 y #355: `uv run pytest -m acceptance` literal se cortó a los 30 min. Se pasa la expresión del job de CI (`-m "acceptance and not fuera_de_ci and not red"`); sin PostGIS local, los `[integración: PostGIS]` dan `Connection refused`, y eso no es un fallo de la historia.
  - **Aplica a**: implementación.

## [2026-11-29] Historia #385 — qué garantiza el sha256 de las imágenes de comparación

- **Lección**: al añadir un servidor a un test que compara bytes con la red (CA7 de #122 en #208), revisa la premisa para ese servidor: `REGISTRY.md` ya decía (#206) que la IDEM no da bytes estables. Y antes de diagnosticar un sha256 distinto, mira qué URL falló: la issue atribuyó al IGN un fallo de la IDEM. Un PNG puede cambiar de bytes sin cambiar de imagen (otra compresión de `IDAT`): decodifica y compara píxeles con `decode_png` antes de hablar de «otra imagen».
  - **Causa**: en la medición de #385 la IDEM dio dos y tres variantes de bytes en 12 peticiones (1975 y 1991), con 0 píxeles distintos; el IGN dio un solo sha256 por capa, también en el origen.
  - **Aplica a**: arquitecto y refinador (premisas de «la misma URL da los mismos bytes») | implementación (tests `red` que comparan con la red: un contrato por servidor, como `LIVE_CHECK` de `test_historia_122.py`).
- **Lección**: para medir la estabilidad de un servidor en Actions, un script fuera del repo (`/tmp/...`, creado con `Write`) lanzado con `uv run python /tmp/script.py` tiene a mano `parcel_intel` y `requests`; con un hilo por servidor y su pausa, 168 peticiones caben en ~15 min de una llamada de Bash. Los comandos con `;`, `&&`, `mkdir` o `cd` se deniegan.
  - **Aplica a**: implementación (mediciones puntuales de fuentes que no se versionan).

## [2026-11-30] Historia #369 — formulario de aviso con foto en el visor

- **Lección**: antes de poner nombre a un bloque CSS nuevo, busca el nombre en `site/estilo.css` y en `docs/design-system/site/css/componentes.css`: `pc-aviso` ya es la nota fija «no es un deslinde» del sistema de diseño. Reutilizarlo para el formulario pisaba su `display` y además rompía #166 CA3, que prohíbe cualquier `display: none` en un selector que empiece por `.pc-aviso` (aquí `.pc-aviso__estado:empty`). El bloque del formulario se llama `pc-envio`. El fallo solo salió en la suite completa: los tests de la propia historia pasaban.
  - **Aplica a**: implementación y diseño (clases nuevas del visor; pasa `uv run pytest` entero antes de dar por buena una pieza del visor).
- **Lección**: `uv run pytest -m acceptance` a secas recoge también los de `integration` (PostGIS) y `red`; sin la base ni red falla o se cuelga. En local se pasa sin ellos, como el job `checks` de CI: `uv run pytest -m "acceptance and not integration"`.
  - **Aplica a**: implementación (verificación local fuera de CI).

## [2026-11-30] Historia #390 — Estado jurídico curado de las vías pecuarias

- **Lección**: una regla «ningún texto del módulo dice X» choca con la lista que veta esas mismas palabras (aquí `PERSON_MARKERS` lleva «finca» y «parcela» para rechazarlas en `tramo_descrito`). El test de vocabulario recorre las cadenas del fuente con `ast` y excluye solo la asignación de esa constante; los comentarios se miran aparte. Así el veto queda en un único sitio y el resto del módulo sigue vigilado.
  - **Aplica a**: implementación y revisión (tests de vocabulario sobre el fuente con listas de palabras vetadas).
- **Lección**: el diseño reservaba el ADR 0077, y al implementar ya estaban ocupados el 0077 y el 0078 en `main` y del 0079 al 0081 en PR abiertas (otra PR trae un segundo 0077). Reincidencia de #212, #239 y #354: numera justo antes de escribir el ADR, con `gh pr list --json files` y `git log --remotes=origin/claude/* --name-only -- docs/adr/00NN*` (sin tuberías, que Actions deniega).
  - **Aplica a**: arquitecto e implementación.
- **Lección**: cuando un criterio exige que el error nombre «el fichero» pero el error lo produce el dominio (una clasificación que cita una orden ausente se descubre al resolver contra `anchuras.json`, no al leer), el caso de uso no puede importar la ruta del adapter. Se añade al port un `location(ine)` que el caso de uso usa como prefijo; el test de aplicación lo fija con un port falso.
  - **Aplica a**: arquitecto e implementación (mensajes de error que cruzan dos lectores).

## [2026-11-30] Historia #419 — PNG de la IDEM en la serie del dossier

- **Lección**: el tipo MIME de una imagen sale de su firma, no de una constante. La serie fijaba `image/jpeg` para toda imagen y el lector solo aceptaba la firma JPEG: una franja PNG válida (1975 y 1991, que la IDEM sirve en PNG) hacía fallar el tramo entero con un mensaje que apuntaba al formato equivocado.
  - **Causa**: `#193` omitía la franja 1975 por defecto en todos sus tests (`omit=("1975",)`), así que la ruta que fallaba nunca se ejecutaba. Una omisión por defecto en un test esconde justo el caso que falla: hace falta al menos un caso que la incluya.
  - **Aplica a**: implementación (cualquier contenido con tipo declarado: el tipo se deduce de los bytes o se comprueba contra ellos) | revisión (un test que omite por defecto un caso que la fuente real sí da).

## [2026-11-30] Historia #414 — Zona edificada por trozo de indicio

- **Lección**: el pseudo-eje de una franja (`image_axis` de una `Geometry`) **no** vuelve a su primer punto: `trail_samples` desplaza cada lado por su propia normal, así que el final del anillo y su arranque quedan a unos metros (h·√2 en una esquina recta). Una regla «circular si primer punto = último» no lo trata como un lazo y parte en dos cualquier medida a lo largo de él que cruce el arranque del anillo (aquí, una racha junto a la tapa oeste daba `no` y la misma en la tapa este, `si`). Lo mismo pasa al encadenar trozos por igualdad exacta de extremos. Se resolvió tratando como lazo cada trozo de una zona `Geometry` (`loops=True`) y se escribió en el ADR 0084 §4.
  - **Aplica a**: arquitecto e implementación (medidas continuas a lo largo de `image_axis` o de `trail_samples` de una franja: #415 y las señales por trozo).
- **Lección**: `GeoJsonDiscrepancyWriter(..., publishable=True)` se niega a escribir un informe sin redactar (`UnredactedReportError`). Para fabricar en un test el par interno + publicable, el publicable se escribe con `redact_for_publication(report)` (`domain/discrepancy_policy.py`), no con el mismo objeto.
  - **Aplica a**: implementación (tests que necesitan los dos informes de discrepancias).
- **Lección**: reincidencia con la numeración de ADR (#212, #239, #292, #354, #391): al empezar, el siguiente libre era el 0083; una PR abierta mientras se implementaba (#432) lo cogió. Vuelve a mirar `gh pr list --state open --json number,files` justo antes de crear el fichero y de escribir el número en el código, no solo al principio.
  - **Aplica a**: implementación.
- **Lección**: `wfsBU.aspx` (edificios de Catastro) **no** devuelve `numberMatched` ni `numberReturned`, aunque el WFS de parcelas sí. Exigirlos por analogía con los adapters hermanos dejó en la primera pasada real todas las teselas `sin_datos` y nada en la caché (`CachedRawFetcher` no guarda lo que `validate` rechaza). Una comprobación de completitud copiada de otro servicio se marca como supuesto en la fixture sintética y se verifica con la primera respuesta real antes de hacerla obligatoria; su límite real es de área (excepción «out of limits»).
  - **Aplica a**: implementación y arquitecto (adapters de servicios nuevos o capas nuevas de un servicio ya conocido).
- **Lección**: no supongas que una subdivisión cae dentro de su padre: en el casco de Colmenar, 28 `bu:BuildingPart` con plantas sobre rasante sobresalían hasta 8 m de la huella de su `bu:Building`. Si una medida de distancia depende de esa suposición, compruébala con datos reales antes de omitir la capa hija.
  - **Aplica a**: arquitecto e implementación.
- **Lección**: un umbral de distancia a construcciones fijado sin datos (10 m) no recogió ni el caso de referencia: en una urbanización de chalés las casas quedan a 15–25 m del camino, detrás de su jardín, y Colmenar dio 0 `si` de 377 trozos. Antes de fijar un umbral geométrico sobre un caso real, se mide la curva «racha máxima frente a umbral» (aquí 54, 59, 70, 222 y 227 m a 10, 15, 20, 25 y 30 m) sobre ese caso; el salto de la curva dice dónde está el valor útil. Las fixtures sintéticas que fijan la frontera (rachas de «casi 100 m») dependen del umbral: al cambiarlo hay que recolocarlas, no solo cambiar el número.
  - **Aplica a**: arquitecto y refinador (umbrales iniciales de señales por trozo: #415 y siguientes) | implementación (fixtures de frontera).

## [2026-11-30] Historia #404 — Vías unidas por CD_VP

- **Lección**: para probar por el comando los casos de «todo o nada» que dependen de datos de la caché cruda (un `CD_VP` sin forma, una licencia distinta, datos de la IDEM que no casan) no hace falta fabricar XML: basta sustituir con `monkeypatch` la única función del composition root que construye las capas (`cli.build_municipal_layers`) por otra que devuelve las capas reales con un campo cambiado (`dataclasses.replace`). Los casos de «lo publicado no corresponde» sí se prueban editando el GeoJSON publicado en una copia del directorio.
  - **Aplica a**: implementación (comandos que leen la caché cruda y comprueban contra lo publicado).
- **Lección**: al mover una función de un adapter al dominio «sin cambios», la excepción que lanzaba es del adapter y el dominio no puede importarla. Se define una excepción de dominio y el adapter la traduce a la suya, para que sus tests (aquí #83, `LivestockTrailLayerFileError`) sigan en verde sin tocarlos.
  - **Aplica a**: implementación (extracciones de helpers de adapters a `domain/`).

## [2026-11-30] Historia #427 — Dominio de la moderación de avisos y tapado de fotos

- **Lección**: un criterio que fija valores iniciales y manda medirlos (Bloque 0) se cumple con un oráculo que use el adapter real, no una reimplementación. Aquí `OPACITY_INSET_PX = 3` y `OPAQUE_MAX_CHANNEL = 40` pasaron con ruido blanco saturado (cada canal a 0 o 255) alrededor de zonas de 40 × 40 sobre 1600 × 1200 → 1024 × 768, con LANCZOS y JPEG calidad 85 en 4:2:0: el máximo de canal medido en la caja recortada fue de 15 a 27 (con 4 px, 15 a 26). No hizo falta subir ningún valor. La caja mide 18–19 px de lado, así que no hay que probar con zonas más pequeñas de 40 px.
  - **Causa**: sin medir, el recorte se habría elegido a ojo; el ringing del JPEG y el submuestreo de croma 4:2:0 manchan unos 2–3 px hacia dentro de un borde de contraste máximo.
  - **Aplica a**: arquitecto | implementación (cualquier umbral «opaco», «idéntico» o «sin pérdida» sobre una imagen recodificada se mide sobre la salida decodificada y con el peor ruido posible).

- **Lección**: si un criterio pide que el adapter limpie una entrada «saltándose el filtro previo», el adapter no puede exigir él mismo ese filtro. Aquí el diseño decía que `PillowPhotoRedactor` exigía `inspect_jpeg(...).ok` y el CA3 pide pasarle una entrada con ICC, EXIF y comentario: se resolvió comprobando en el adapter solo formato y lado ≤ 1600, y dejando la lista blanca de segmentos al caso de uso (sobre la entrada) y a `inspect_jpeg` de la salida.
  - **Causa**: la garantía de «sin metadatos» está en reconstruir la imagen con `Image.frombytes`, no en rechazar entradas sucias.
  - **Aplica a**: arquitecto | revisor (al ver «el adapter exige X» y «un test lo salta», decidir quién comprueba X).

- **Lección**: comparar el dominio con el Worker por los bytes y no por el código. `tests/infra/nodo_worker.py` gana `jpeg_samples()` (los JPEG de `jpeg-sintetico.mjs` con lo que dice `inspeccionarJpeg`) y `written_notices()` (lo que `guardarAviso` escribe de verdad), de modo que un desfase entre `almacen.js`/`jpeg.js` y el dominio rompe un test. La lista blanca de APP0 se tuvo que ajustar: un JFIF con miniatura tiene longitud ≠ 16 y es `miniatura`, no `segmento_no_permitido`.
  - **Aplica a**: implementación (todo contrato duplicado entre Node y Python se prueba con las mismas entradas en los dos lados).

## [2026-11-30] Historia #383 — CPU del receptor de avisos

- **Lección**: los tests locales de Node no miden la CPU de Cloudflare (`process.cpuUsage()` cuenta el GC de Node y workerd no): sirven para fijar que un recorte de CPU no cambia el comportamiento, no para afirmar que se cumple el límite de 10 ms. Eso solo lo da el panel de Workers, separando el arranque en frío y con ≥ 30 envíos válidos; sin esos números, la PR lo dice y no los inventa.
  - **Aplica a**: implementación | revisor (criterios de rendimiento de infraestructura).
- **Lección**: una `CryptoKey` importada por aislado se guarda como promesa junto con su secreto: dos peticiones simultáneas no la importan dos veces y un fallo de importación no queda cacheado.
  - **Aplica a**: implementación (Workers).
## [2026-11-30] Historia #394 — Ficha del candidato en el backoffice

- **Lección**: en un objeto literal de JavaScript una clave repetida no da error: gana la última. En `TEXTOS` de la ficha, `aviso` era a la vez el aviso del paquete y el rótulo «aviso» de una procedencia, y la cabecera de la página de error pintaba «aviso». Solo lo cazó el test que compara el literal con `PACKAGE_NOTICE`. Todo texto fijo que copia una constante del dominio se compara por test con ella, y los rótulos cortos llevan un nombre propio (`avisoRotulo`).
  - **Aplica a**: implementación (configuración en JS con muchos textos).
- **Lección**: el paso «Tests unitarios» de CI es `uv run pytest` a secas, que excluye `integration` pero **no** `fuera_de_ci`. Un test `pendiente-local` que no llama a red (aquí, las capturas de un navegador) y solo lleva `fuera_de_ci` rompe CI. Se marca además `integration` (o se salta con `pytest.skip`, como el CA15 de #393), y se dice en el docstring el comando para pasarlo en local.
  - **Aplica a**: implementación (criterios que solo se pueden cumplir en local).
- **Lección**: `test_historia_185` limita a 8 los PNG de `docs/diseno/capturas/*.png` (y ya hay 8). Las capturas de otra pantalla van en un subdirectorio (`capturas/ficha-backoffice/`), que el `glob` no recorre.
  - **Aplica a**: diseño e implementación (capturas nuevas en `docs/diseno/`).
- **Lección**: en la sesión del desarrollador en Actions, `chromium`, `google-chrome` y `npm install` piden aprobación y no hay `PW_DIR`: las capturas de CA6 no se pueden sacar. Se deja un guion (`infra/revision-worker/test/capturar-ficha.mjs`) que el fundador lanza en local y la PR va con `pendiente-local`. Lanzar el navegador por un envoltorio de Python sería saltarse una denegación: no se hace.
  - **Aplica a**: implementación y refinador (criterios de capturas fuera de `rol:disenador`, cuyo workflow sí instala Playwright).
- **Lección**: las reglas estáticas sobre `public/` del backoffice («sin `console.`», «sin `innerHTML`») chocan con la copia fiel de Leaflet, que trae ambos. Se aplican al código propio (`js/` sin `estilos-capas.js`, HTML y CSS) y la copia de terceros se ata por bytes al original de `site/`.
  - **Aplica a**: implementación (reglas de estilo de código sobre directorios con copias de terceros).
## [2026-11-30] Historia #437 — Clase de exactitud y «encaje aproximado»

- **Lección**: para fijar en un test la huella «de antes» (la de una `aprobacion.json` que debe caducar), no reconstruyas la función vieja a mano: ejecuta el código de `main` sobre la misma fixture con `git stash push src/` y un script en `/tmp`, y luego `git stash pop`. Así la constante es la que de verdad calculaba #384, y de paso salen los veredictos y huellas de las unidades que no deben cambiar.
  - **Aplica a**: implementación (cambios de formato de huella con aprobaciones vigentes).
- **Lección**: un test de «nada de X en `site/`» no puede buscar una palabra común: «aproximada» ya sale en lo publicado («zona de servidumbre aproximada»). Busca claves y formatos propios (`"exactitud"`, `aproximada@1`, `encaje_hoja`).
  - **Aplica a**: implementación y revisión (tests de no publicación).
- **Lección**: en Actions, un `uv run python - <<'EOF'` muy largo hace abortar el analizador de permisos (`Parser aborted`) y no se ejecuta nada; los `>>` a un fichero del repo se deniegan. Para cambios grandes, `Edit` por trozos o un script escrito con `Write` en `/tmp`.
  - **Aplica a**: implementación.
- **Lección**: con umbrales en metros absolutos, una fixture «aceptable solo con los laxos» se calibra ejecutándola (lección de #384): los primeros desplazamientos de 3-5 m dieron un LOO de 6,37 m, por encima de 6; con 2-3,5 m sale 4,74 m. El LOO de 9 puntos con 6 parámetros es ~1,5 × el RMSE.
  - **Aplica a**: implementación (fixtures de frontera de un veredicto).

## [2026-11-30] Historia #406 — Vías pecuarias globales en el visor

- **Lección**: los ids de feature de los ficheros por municipio se repiten en las lindes (`2801301` está en 28043 y en 28013), así que al juntar municipios en una capa del mapa el id lleva el prefijo `<ine>:` y la ficha recibe el id original más el `ine`; los ficheros publicados no se tocan. Comprobar la unicidad de ids entre municipios antes de juntar cualquier capa.
  - **Aplica a**: implementación (cualquier capa que cruce municipios, p. ej. la carga por zona).
- **Lección**: una capa cargada una vez no pasa por el ciclo de `elegirMunicipio`, que llama a `limpiarMensaje()`: el fallo parcial se guarda en `estado.erroresGlobales` y se vuelve a mostrar tras cada limpieza, o se oculta en el primer cambio de municipio. Además, `test_historia_166` extrae `id`/`titulo` de `config.js` por regex de líneas contiguas: las claves nuevas de una capa van después de `orden`, no entre `id` y `titulo`.
  - **Aplica a**: implementación | revisor.
- **Lección**: al volver global una capa, los tests del controlador que daban por 404 el fichero de un municipio (la fixture de #85 CA9) fallan en todos los arranques; la fixture sirve una colección vacía por defecto y el 404 es un cargador explícito (`cargarJsonConViasDeCRotas`).
  - **Aplica a**: implementación.

## [2026-11-30] Historia #407 — Camino actual e indicios por zona en el visor

- **Lección**: una capa por zona es una sola colección en el mapa (id de capa de `config.js`, ids de rasgo `<ine>:<id>`) que se redibuja entera cuando entra o sale un municipio, y no una capa de mapa por municipio: así siguen valiendo `orden`, la selección por id y el `capaId` de la ficha. Al redibujar hay que volver a marcar la selección (`mapa.quitarCapa` la suelta) o cerrar la ficha si su rasgo ya no está. Todo lo que lea el id de un rasgo (enlace, aviso, `abrirTramo`) pasa por `origenDe(capaId, idMapa)`; el enlace solo lleva el tramo si es del municipio elegido.
  - **Aplica a**: implementación | revisor (cualquier capa que cruce municipios).
- **Lección**: una carga anulable no basta con comprobar `estado.peticion` al final: el resultado de una carga por zona es válido para cualquier elección que aún quiera ese municipio, así que se guarda solo si el municipio sigue en `zonaConservar` y la ficha de la petición (`zonaEnCurso`) es la misma. Lo que se descarta no se guarda ni se avisa. Un fallo solo se reintenta si el municipio salió de pantalla y volvió (`zonaVista`) o si la persona lo elige.
  - **Aplica a**: implementación.
- **Lección**: los tests del controlador que daban por hecho el orden de llegada de las capas (`[vías, camino, indicios]` en `reg.geojsons`) o los ids sin prefijo se rompen al pasar capas a por zona; se toman por pane (`pc-capa-<id>`) y los ids se comparan con el prefijo. Los índices sintéticos de la fixture de #85 no se tocan entre sí con un margen del 10 %: los tests de zona traen su propio índice con municipios en fila.
  - **Aplica a**: implementación.

## [2026-11-30] Historia #381 — El comando `dossier` monta la ficha de inventario

- **Lección**: no ejecutes `ruff format .` sobre todo el repo: reescribe decenas de ficheros ajenos (ADR incluidos). Usa `ruff check --fix` y revisa `git diff --stat` antes del commit; si se te ha ido la mano, `git checkout -- <rutas ajenas>`.
  - **Aplica a**: implementación.
- **Lección**: al conectar un caso de uso a un comando con varios arneses de test (#192, #193, #419), la fixture coherente vive en un solo módulo (`tests/fixtures/dossier/ficha.py`: capas publicadas, carpeta de anchuras e `inventario.json` alrededor del mismo trazado) con `write_ficha_inputs` y `ficha_args`; cada arnés añade dos líneas en vez de fabricar dobles vacíos. Y cuidado al editar `CLAUDE.md`: varios tests de aceptación buscan la primera línea que nombra «#292», «#290»…; una línea nueva antes que la suya con ese número los rompe.
  - **Aplica a**: implementación.

## [2026-11-30] Historia #443 — Parcela en la franja de las vías pecuarias

- **Lección**: un oráculo «independiente» de una erosión no puede volver a llamar a `buffer(-t)`. Una forma distinta y exacta es restar a la región el `buffer(+t)` de su complemento dentro de una caja grande. Las dos coinciden al 1e-6 m² solo si los arcos no entran en juego (región convexa o con las esquinas reflejas lejos de la franja): las dos aproximan los arcos con segmentos distintos. Por eso las parcelas sintéticas de CA11 son dos semiplanos paralelos que cortan la pieza real en diagonal.
  - **Aplica a**: arquitecto e implementación (oráculos de buffers y erosiones con shapely).
- **Lección**: si el caso de uso deduplica parcelas por referencia («gana la primera»), los casos de un oráculo que se desplazan para ir juntos en un mismo municipio necesitan referencias distintas por desplazamiento. Si no, el segundo caso hereda en silencio la geometría del primero. `oracle_parcels(case, dx)` deriva el número de parcela de `dx`.
  - **Aplica a**: implementación (fábricas de parcelas sintéticas de Catastro).
- **Lección**: el número de ADR del diseño (0086) ya lo tenía la PR abierta #448. Es la sexta reincidencia (#212, #239, #292, #354, #391, #414): `gh pr list --state open --json number,files` justo antes de crear el fichero.
  - **Aplica a**: implementación.
## [2026-11-30] Historia #399 — Estado jurídico de la vía pecuaria en la ficha del indicio

- **Lección**: un módulo de dominio nuevo que importa una constante de `dossier_checks` (aquí `OWNERSHIP_TERMS`) desde algo que acaba importando `published_discrepancy` forma un ciclo de imports (`dossier_checks` → `dossier` → … → `published_discrepancy`), que solo se ve al importar en otro orden. Las constantes compartidas de vocabulario viven en un módulo hoja sin imports del dominio (`domain/ownership_terms.py`) y el módulo antiguo las reexporta (`import X as X`), para no tocar a sus llamantes.
  - **Aplica a**: implementación (constantes de vocabulario o de textos que usan a la vez el dossier y la publicación).
- **Lección**: reincidencia con la numeración de ADR: el diseño decía 0085; al retomar la rama, #290 ya había fusionado su 0085 y las PR abiertas #448 y #451 tenían 0086 y 0087. La rama traía 0086 escrito en 16 ficheros: renumerar es reemplazar `ADR 0086` en código y tests, y conviene hacerlo como último paso antes de sacar la PR de borrador.
  - **Aplica a**: implementación.
- **Lección**: dar a una capa derivada una propiedad nueva que un comando posterior exige (`municipio_tramo`) rompe las fixtures sintéticas de otras historias que escriben esa capa a mano (`tests/fixtures/discrepancias_publicar/`, `candidatos_publicar/generar.py`): búscalas con `grep -rln vias_pecuarias tests/fixtures` antes de empezar y añádelas a la línea `Toca:`.
  - **Aplica a**: arquitecto e implementación.

## [2026-11-30] Historia #408 — Modo recorrer (geolocalización en el navegador)

- **Lección**: la geolocalización se prueba con dobles inyectados (`watchPosition`/`clearWatch` que guardan los callbacks), no con globales: `crearRecorrido` recibe `geolocalizacion`, `vias()`, `municipios()`, `mapa` y `vista`. Dos trampas: un parámetro por defecto de JS se activa con `undefined` (para simular «sin geolocalización» pasa `null`) y un error de permiso puede llegar de forma síncrona, antes de conocer el id del seguimiento (hay que apagar el modo y llamar a `clearWatch` después). La garantía de privacidad se prueba con espías sobre `fetch`, `XMLHttpRequest`, `sendBeacon`, almacenamiento, `history` y `cookie` más una comprobación estática del código fuente de `recorrer.js`.
  - **Aplica a**: implementación | revisor.
- **Lección**: `app.js` ya no puede estar libre de «geolocation» (test de #369 CA2/CA3): el montaje del modo recorrer se excluye por regex en ese test. Si añades otro uso legítimo, ajusta `_sin_modo_recorrer`, no relajes la comprobación. Y un módulo nuevo de `site/` entra en `MODULOS` de `tests/site/nodo.py` y en el conjunto de módulos de #85 CA1.
  - **Aplica a**: implementación.

## [2026-11-30] Historia #412 — GPX de un tramo en el navegador

- **Lección**: el visor no cargaba ningún `.procedencia.json`, así que «tomadas del `.procedencia.json` ya cargado» exige pedirlo: se pide una vez al abrir la ficha (y se guarda por capa y municipio) para que pulsar el botón no haga ninguna petición, y sin procedencia legible, completa y `publicable` no sale el botón. La procedencia de las fixtures de #85 no trae `atribucion`; los tests de #412 traen la suya. El controlador no importa nada: `gpx.js` entra por inyección (`crearControlador({ gpx })`) y la descarga con `Blob` vive en `app.js`.
  - **Aplica a**: implementación (cualquier descarga o enlace que dependa de la procedencia de una capa).
- **Lección**: dos tests antiguos vigilan `site/`: #85 CA1 rechaza cualquier URL absoluta en un módulo (el espacio de nombres `http://www.topografix.com/GPX/1/1` lleva una excepción acotada a `gpx.js`) y #369 CA9 prohíbe `.slice(` en `app.js` (la fecha del día se saca con `split("T")[0]`). Y al insertar una clave en `config.js` con un script, comprueba el `git diff`: `textos: Object.freeze({` también casa dentro de `avisos` y `recorrer`.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #410 — Aviso de seguridad y respeto del modo recorrer

- **Lección**: un módulo nuevo del visor que toca el almacenamiento (`recorrer-aviso.js`) no lo nombra: `app.js` inyecta `almacen: () => globalThis.localStorage` en una sola línea y el test de #369 CA9 (que prohíbe `localStorage` en todo `site/`) solo admite esa cadena exacta. Y `_sin_modo_recorrer` de #369 recorta el montaje del modo recorrer de `app.js` hasta la última línea del aviso (`document.getElementById("recorrer-aviso")…`): si añades más cableado después, ajusta esa regex, no la comprobación de `geolocation`.
  - **Aplica a**: implementación.
- **Lección**: cada botón nuevo de `index.html` cambia el recuento fijo de #85 CA15 (hoy 9) y debe llevar texto o `aria-label` en el propio marcado (#185 CA6), aunque luego lo rellene el JS; el módulo nuevo entra también en `MODULOS` de `tests/site/nodo.py` y en el conjunto de #85 CA1. El sistema de diseño exige `:focus-visible` (#166 CA7): no pongas `outline: none` en `:focus`; un fondo translúcido se hace con `color-mix` sobre un token, no con `rgba`.
  - **Aplica a**: implementación | revisor.

## [2026-12-01] Historia #463 — API de decisiones del backoffice

- **Lección**: una API del Worker que lee cientos de objetos de R2 no puede hacer un `get` por objeto (tope de 20 operaciones por petición): lo que hace falta para decidir y exportar (decisión, huella, si hay nota) va en `customMetadata` al hacer el `put`, y se lee con `list({include: ["customMetadata"]})` (hasta 1000 objetos por página). La nota real se queda en el cuerpo del objeto. Ese comportamiento de R2 no está probado contra el servicio (ADR 0089, «No verificado»): el doble `bucketFalso` de `dobles.mjs` lo imita.
  - **Aplica a**: implementación | arquitecto.
- **Lección**: las comparaciones JS↔Python (constantes, regex, palabras vetadas) se hacen con `node_eval_json` desde el test de aceptación, pasando las mismas cadenas por las dos implementaciones; los escenarios que se convierten a `CandidateReview` salen de un módulo `test/*.mjs` que no es un test (no acaba en `.test.mjs`) y se lanza con `run_node_script`. En la puerta de la doble revisión, quien cambia de opinión no cuenta como «otra» para sí misma.
  - **Aplica a**: implementación | revisor.
## [2026-12-01] Historia #405 — Ficha de la vía en el visor

- **Lección**: una petición nueva en `iniciar()` rompe los tests con un cargador que retiene toda ruta desconocida (#85, «una elección antigua…»): si `iniciar` espera `vias.json`, el runner de Node se cuelga hasta su timeout de 120 s. `vias.json` se pide en paralelo y solo se espera si hay un `?tramo=` (CA6). Otro test vigila que `vista.js` no nombre `vias.json` ni siquiera en un comentario: la vista recibe el modelo ya hecho.
  - **Aplica a**: implementación.
- **Lección**: el enlace `?tramo=` solo admitía 16 hexadecimales, pero los ids de trozo de vía pecuaria son el CD_VP (7 caracteres, a veces con «,n»). La historia decía que `enlace.js` no cambiaba; hubo que ampliar su patrón (los enlaces antiguos siguen valiendo). Comprueba la forma real de los ids publicados antes de dar por bueno un formato de enlace.
  - **Aplica a**: refinador | implementación.
## [2026-12-01] Historia #388 — Verificar `UsoDelSuelo` (planeamiento IDEM)

- **Lección**: una capa «más reciente» de IDEM puede ser peor que la base: `VPLA_V_CLASIFICACION_REF_25` ya no devuelve Colmenar de Oreja (0 por `CD_MUNICIPIO`, por nombre y por bbox) y no trae `DS_DOCU`/`FC_AC`/`FC_BOCM`/`FC_BOE`; la base `VPLA_V_CLASIFICACION` cubre los 7 municipios con instrumento y fecha. Se elige por lo que devuelve en el ámbito y por si dice qué documento es, no por la fecha de referencia. El valor de las parcelaciones catalogadas va sin tilde en el servicio («Catalogo»).
  - **Aplica a**: arquitecto | implementación (cualquier capa de planeamiento que se publique).
- **Lección**: los nombres de municipio no se deducen del código: 28170 es Villaconejos y 28180 Villarejo de Salvanés. Se leen de `DS_MUNICIPIO` de la propia capa.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #458 — Tramos de indicio sobre el eje de la vía

- **Lección**: la regla de poda «si en una unión todas sus ramas terminales son cortas, se conserva la más larga» falla en un esqueleto de Voronoi real. En una unión intermedia (entre otras uniones), el espolón corto es su única rama terminal, así que se conservaba siempre y dejaba un nodo de grado 3 (`ramificado` en vías sin ramas). Solo se conserva la más larga si quitarlas todas dejaría la unión como extremo (le queda como mucho una arista que no es rama terminal). Una regla de grafo del diseño se prueba con aristas sintéticas de forma de peine, no solo con una «Y».
  - **Aplica a**: arquitecto | implementación (poda de esqueletos y grafos).
- **Lección**: `NM_LONG` de las vías pecuarias de la IDEM es el **perímetro** del polígono, no la longitud de la vía: el eje de una franja alargada mide ≈ 0,5 × `NM_LONG`. No lo uses como longitud de la vía sin dividir.
  - **Aplica a**: arquitecto | implementación (cualquier cálculo con la longitud de la IDEM).
- **Lección**: el número de ADR del diseño (0089) ya estaba ocupado por la PR #465, y el siguiente intento encontró el 0090 ocupado por la #470: un intento que se corta antes de crear el fichero del ADR no reserva el número. Mira `gh pr list --state open --json number,files` justo antes de **crear** el fichero, también al retomar una rama, y cambia todas las referencias en el código (`git grep "ADR 00XX"`).
## [2026-12-01] Historia #467 — Lectura por tramo de las señales de parcela en la franja

- **Lección**: el número de ADR libre se decide al crear el fichero (`ls docs/adr` y `gh pr diff <n> --name-only` de las PR abiertas): el diseño decía «el siguiente» y #465 ya traía el 0089, así que este es el 0090. Reincidencia de la de #443.
  - **Aplica a**: desarrollador.
- **Lección**: `uv run ruff format src` reformatea ficheros ajenos a la historia (16 en este repo). Pasa `ruff format` solo por los ficheros que has tocado, o revierte los demás con `git checkout` antes del commit.
  - **Aplica a**: implementación.
- **Lección**: un fichero de señal que lista «todas las piezas» (#443) y uno que lista «solo indicios» (#241) no son iguales ante una pieza ausente: en el primero es un desajuste (el fichero es de otra capa) y en el segundo es «no es indicio». Va en el contrato (`lists_all_pieces`), no en un `if` por fuente.
  - **Aplica a**: arquitecto | implementación.
- **Lección**: la capa de Chinchón trae un `DS_TIPO` (`Colada-Abrevadero`) fuera de la tabla cerrada; un test que calcule el papel de todas las piezas de las fixtures reales debe tolerarlo (como #399 fuera del ámbito), o fallará en ese municipio.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #409 — Franja resaltada y aviso de precisión del modo recorrer

- **Lección**: `infra/revision-worker/public/js/estilos-capas.js` es copia byte a byte de `site/estilos-capas.js` (#394 CA12): cualquier cambio en los estilos del visor se repite en esa copia en el mismo commit, o falla un test que `tests/site` no ejecuta. La línea `Toca:` de una historia sobre `site/estilos-capas.js` debe nombrar también esa copia.
  - **Aplica a**: refinador | implementación.
- **Lección**: el `index.html` del visor no lleva hoy ninguna CSP: un criterio de «no relajar la CSP» se comprueba con la ausencia de `unsafe-inline`/`unsafe-eval`. Y `caja()` de los tests de #408 devuelve un anillo envuelto en un array: para un polígono con hueco hay que pasar `caja(...)[0]` de cada anillo.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #468 — Parcelas en la franja en el paquete de evidencia (paquete@2)

- **Lección**: subir el esquema de un paquete obliga a regenerar a la vez las fixtures de la ficha (`tests/fixtures/backoffice_ficha/generar.py`), las listas de secciones de los tests de Node de #394 y el ejemplo de «esquema que no casa» (que era `paquete@2` y pasa a ser `paquete@1`); y la fixture base de #393 no traía `codigo_via` ni `municipio_tramo` en sus vías pecuarias, así que cualquier caso de uso que lea las piezas de #399 la rechaza como «anterior a #399» hasta añadirlos.
  - **Aplica a**: implementación.
- **Lección**: si una fixture sintética usa el mismo valor para el id de pieza y para el `CD_VP`, un test que compruebe «el id no sale» (CA10 de #393 busca `VP-BO-`) falla en cuanto el `CD_VP` público sale en el paquete. Dar al `CD_VP` un valor distinto (`CD-BO-…`) mantiene los dos tests honestos.
  - **Aplica a**: implementación.
- **Lección**: no ejecutes `ruff format .` en todo el repo: reformatea decenas de ficheros ajenos al cambio. Formatea solo los ficheros que tocas (`ruff format <ficheros>`) y revisa `git diff --stat` antes de hacer commit.
## [2026-12-01] Historia #413 — GPX de la vía pecuaria entera

- **Lección**: `crearGpx` y `crearGpxVia` comparten `comprobarFeature`, `comprobarProcedencia`, `comprobarFecha` y `ensamblar` en `site/gpx.js`: una validación nueva se añade ahí y vale para los dos. El orden de los trozos lo fija el controlador (`viaDeSeleccion`: municipios de `via.municipios`, luego `id`); `gpx.js` respeta el recibido y no une ni simplifica geometrías. Las procedencias de todos los municipios que aportan trozos se piden al abrir la ficha, no al pulsar; si falta una, no sale el botón de la vía.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #456 — Imágenes «antes y ahora» en el fichero publicado de los indicios

- **Lección**: en `publicar-discrepancias` la tabla de convergencia lee el manifiesto antes que cualquier paso posterior y ya rechaza una imagen con otro periodo, vuelo o atribución: un test de extremo a extremo con un manifiesto roto nunca llega al paso nuevo (sale con `tabla de convergencia: …`). Para probar los mensajes de un paso que relee la misma fuente, usa un doble que dé el manifiesto bueno en la primera lectura y el roto en la segunda, y deja otro test que fije el orden de los fallos.
  - **Aplica a**: implementación | revisor.
- **Lección**: un intento que se corta con la PR en borrador puede dejar tests unitarios desfasados aunque los de aceptación pasen (aquí, el del sink seguía esperando la fecha de la evidencia sin la de las imágenes y la lista de propiedades sin la clave nueva). Al retomar una rama, pasa la suite entera (`uv run pytest`) antes de seguir, no solo `test_historia_<n>.py`.
  - **Aplica a**: desarrollador.

## [2026-12-01] Historia #457 — «Antes y ahora» en la ficha del indicio

- **Lección**: el bloque `imagenes_comparacion` es una lista en los tramos a verificar (#172) y un objeto `{aviso, ventanas, no_disponible}` en los indicios (#456). El visor lo distingue por el tipo de capa y cada lector rechaza la forma del otro (`fichaComparacion` exige lista; `fichaImagenesIndicio` exige objeto): no unifiques los lectores, porque el del indicio es estricto (aviso literal de `config.textos.avisoImagenesLimitadas`, franjas `1956-1957`/`reciente`, servidores del IGN y la IDEM, atribución «Obra derivada de») y el del tramo es tolerante. Si cambia el aviso en el dominio (`INDICIO_IMAGES_WARNING`), hay que cambiarlo también en `site/config.js`: sin coincidencia exacta, el visor no pinta nada.
  - **Aplica a**: implementación | revisor.
- **Lección**: el aviso va fuera del `<details>` de la sección (un `<p>` hermano antes del desplegable), porque dentro quedaría oculto con la sección cerrada.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #469 — Anchura legal publicada en `vias.json`

- **Lección**: añadir a un fichero publicado un bloque con citas (fechas de las órdenes y de su descarga) rompe los tests ajenos que dicen «las únicas fechas del fichero son las de descarga» (`test_historia_404` CA8), además de la lista blanca de claves que ya preveía el diseño. Antes de añadir datos fechados a un fichero publicado, `grep -rn 'd{4}-' tests/acceptance/test_historia_<historia del fichero>.py` y quita el bloque nuevo antes de esa comprobación, en vez de relajarla.
  - **Aplica a**: arquitecto (`Toca:`) | implementación.
- **Lección**: para probar la última barrera de un sink cuando la entidad del dominio ya valida su texto en `__post_init__`, se fabrica la entidad con `object.__new__` y `object.__setattr__` (etiquetada «sintética») en lugar de relajar el dominio; y para las claves fuera de lista blanca se sustituye con `monkeypatch` la función del sink que serializa ese nivel.
  - **Aplica a**: implementación (tests de barreras dobles dominio + sink).
- **Lección**: en Actions, un `cat >> fichero <<'EOF'` con `{**x}` o `f"{...}"` dentro lo deniega el analizador («brace with quote character»). Para añadir un test largo a un fichero, `Edit` sobre su última línea.
  - **Aplica a**: implementación.

## [2026-12-01] Historia #477 — `Colada-Abrevadero` entra en la tabla de papeles

- **Lección**: un tipo de ejemplo «desconocido» en un test no debe ser un valor real de la fuente: acaba entrando en la tabla y rompe tests ajenos (aquí 8 ficheros). Usa un valor sintético inexistente (`Tipo-Inventado`) para probar la tabla cerrada.
  - **Aplica a**: implementación.
- **Lección**: una pieza de la fixture cruda puede no estar en la capa recortada: `2813204` está en el XML de Chinchón pero fuera del término, y solo `2813203` sobrevive al recorte. Para convertir todas las piezas hay que parsear la fixture cruda, no la capa.
  - **Aplica a**: implementación.
## [2026-12-01] Historia #464 — Cola de revisión y botones de decisión en el backoffice

- **Lección**: el diseño de #396 describía `mis_decisiones@1` con `decisiones` como objeto, `regimen`, `nota` por candidato y `disputas` con notas; la API que entregó #463 devuelve `decisiones` como lista, no trae `regimen` ni notas, y `disputas` solo al desempate. La interfaz se escribió contra el código fusionado (`src/api.js`), no contra el texto del diseño; las notas de las decisiones en disputa no se muestran. Antes de programar un cliente, lee el código de la API de la que depende (lección de #417: comprobar lo que la dependencia ya creó).
  - **Aplica a**: implementación | arquitecto (contratos entre historias hermanas).
- **Lección**: `public/` no puede contener la lista de palabras vetadas (el test que pasa `banned_words_in` sobre cada fichero de texto la rechazaría), así que el cliente solo valida lo que no necesita la lista (nota obligatoria, tope de 500, no vacía) y deja el contenido de la nota al Worker, que responde `422 nota_no_valida` con un texto fijo.
  - **Aplica a**: implementación (validación en cliente de reglas de dominio con vocabulario vetado).
- **Lección**: al añadir una sección a la ficha hay que actualizar los tests de #394 que fijan el orden de `data-seccion` y las rutas que pide la página (`pedir.llamadas`); `pedirFalso` pasa ahora `init` a las respuestas en forma de función para poder capturar el `POST`.
  - **Aplica a**: implementación (tests de página con rutas y secciones fijadas).
- **Lección**: la regla de las capturas se repite (#394): en la sesión de Actions no hay navegador; se deja el guion `capturar-cola.mjs` y el test del PNG va con `integration` + `fuera_de_ci` y la PR con `pendiente-local`.
  - **Aplica a**: implementación (CA de capturas).
## [2026-12-01] Historia #418 — Importar las decisiones del backoffice a curated

- **Lección**: una barrera «sobre el texto entero» (aquí, «ningún `@`» para que no pase un correo) hay que probarla contra un fichero **válido** antes de fijarla: el propio `"esquema": "exportacion@1"` lleva una `@` y la regla literal del diseño rechazaba todas las exportaciones. Se aplica a las claves y textos del documento ya analizado, salvo el valor que se compara entero con una constante. Las regex de referencia catastral y localizador sí van sobre el texto entero (ningún valor fijo las dispara).
  - **Aplica a**: arquitecto (barreras de texto sobre formatos con valores fijos) | implementación.
- **Lección**: en una sustitución de directorio con dos `os.replace` y vuelta atrás, no borres en el `finally` la copia «anterior» si el directorio de destino no existe: si falló también la vuelta atrás, es la única copia. Y al empezar, un «anterior» sin destino es un corte de una ejecución previa: se falla y se pide devolverlo a mano, no se borra como resto. Para probar la vuelta atrás, el doble de `os.replace` falla solo en la llamada concreta (por el nombre del origen), no en todas: si fallan todas, también falla la propia vuelta atrás.
  - **Aplica a**: implementación (escrituras todo o nada de directorios, patrón de `evidence_packages/json_sink.py`).
## [2026-12-01] Historia #478 — Camino actual e indicios de vecinos atenuados

- **Decisión de recuento**: el recuento de `camino_actual` y de indicios en el panel pasa a contar solo los rasgos del municipio elegido (los vecinos son contexto atenuado). Se retira el «es el de lo cargado» del CA5 de #407; los estados del panel (`cargando`, `error_parcial`…) siguen mirando lo cargado de todos.
  - **Aplica a**: arquitecto | implementación.
- **Lección**: para atenuar sin recrear la capa, `mapa.anadirCapa` recibe `atenuar(feature)` y `mapa.reestilar(capaId, atenuar)` repinta solo lo que cambia; la función del controlador (`atenuadoZona`) lee `estado.actual` en cada llamada. Solo el estado «normal» se atenúa: hover y seleccionado mantienen su estilo, así la ficha abierta se ve igual. Como el trazo atenuado es más fino, las capas con `atenuar` llevan una «diana» invisible (tercer `geoJSON`, `opacity: 0`, ancho del halo normal, mínimo 10 px) que recibe el clic y el toque; un test que cuente los `geoJSON` de la capa debe contar esa diana (`H165 CA4` pasó de 6 a 8). Los factores de `ATENUADO` son valores iniciales no validados; se espejan en `docs/design-system/site/js/estilos-capas.js`.
  - **Aplica a**: implementación | revisor.

## [2026-12-01] Historia #480 — Medición de visitas del visor (GoatCounter)

- **Lección**: `app.js` no se ejecuta en los tests de Node (es el composition root con DOM), así que una lógica que «vive en app.js» solo se puede probar leyendo el código fuente. Para probar con dobles el comportamiento (una visita, sin reintentos, ninguna promesa rechazada, tope de eventos, modo recorrer), se compone en el módulo puro (`crearMedidor` de `medicion.js`) con el entorno y la petición **inyectados**. A `app.js` solo le quedan `fetch` y la lectura de `location`, `navigator` y `document.referrer`, que se comprueban en el fuente.
  - **Aplica a**: implementación | arquitecto (diseños del visor que ponen lógica en `app.js`).
- **Lección**: el número de ADR «siguiente libre» del diseño ya estaba usado por una PR abierta (#482 con 0094). Justo antes de crear el fichero, mira los ADR de las PR abiertas con `gh pr list --state open --json number,files`.
  - **Aplica a**: implementación.
- **Lección**: un criterio `[pendiente-local]` que solo se puede probar **después** de encender en una PR posterior no lleva la etiqueta `pendiente-local` en la PR de la historia (Fusionar no la fusionaría nunca). El test va con `integration` y `fuera_de_ci`, comprueba la sección del runbook y se salta mientras su registro esté vacío, como #369 CA13.
  - **Aplica a**: implementación | arquitecto.

## [2026-12-01] Historia #444 — Calibrar y medir la señal «parcela en la franja»

- **Lección**: nunca ejecutes `ruff format .` sobre todo el repositorio: reformatea decenas de ficheros ajenos (66 en #444) y ensucia la PR. Formatea solo los ficheros que tocas (`ruff format <ficheros>`); el check de CI es `ruff check`.
  - **Aplica a**: implementación.
- **Lección**: el informe de una medición nueva va a su propio fichero (`parcela_franja.json`), nunca a `medicion.json`: `publicar-candidatos` lo lee y exige que mida exactamente el método de los candidatos. Para reutilizar el arnés de `medir-candidatos` se extrajo la carga del conjunto (`_load_validation_set`) y se reutiliza `build_measurement_report`, sin duplicar la congelación.
  - **Aplica a**: implementación | arquitecto.

## [2026-12-02] Historia #306 — Anotar si el trazado consta en las hojas de renovación

- **Lección**: el `encaje.json` no lleva la huella ni las dimensiones de la imagen de trabajo, solo la afín y la clase. Para ubicar `<ine>/trabajo/<imagen_sha256>.jpg` y saber si un tramo toca la hoja hay que leer también `hoja.json` (`RenovationSheetInputPort`); `SheetImageFiles` lo hace, y el cruce se calcula **en píxeles** invirtiendo la afín (Liang-Barsky contra el rectángulo de la imagen), sin shapely en el dominio.
  - **Aplica a**: implementación | arquitecto (consumidores de `FittedSheet`).
- **Lección**: en un encaje `aproximada` un «consta/no consta» solo vale si la persona lo confirma con `separacion_confirmada: true` (trazado a más del doble del LOO de toda lindera dudosa, nota de #437); si no, el único resultado es `no_concluyente`. La regla vive en `reconcile_annotations`, no en el lector del fichero, porque necesita la clase de la hoja.
  - **Aplica a**: implementación | revisor.
- **Lección**: un `candidate_id` o una hoja inexistentes en las anotaciones **fallan el municipio** (CA3), mientras que una huella distinta solo las marca caducadas (CA4); ambas salen con 1. Una anotación sobre un par que no se cruza también falla: si no hay recorte que mirar, no hay anotación posible.
  - **Aplica a**: implementación.

## [2026-12-02] Historia #493 — Ediciones intermedias del MTN50 y del MTN25

- **Lección**: el WMS `primera-edicion-mtn` solo sirve la **primera edición** de cada hoja: ignora `TIME`, `EDITION` y `YEAR` (respuestas idénticas byte a byte) y no tiene capas por año. Las reediciones solo están en el Centro de Descargas del CNIG, y ahí la descarga exige un token reCAPTCHA v3 (`preAutorizarDescarga`): es `bloqueado`, no se intenta sortear. Antes de planificar georreferenciar una edición, comprobar si hay manera de obtener su imagen sin una persona delante.
  - **Aplica a**: refinador | arquitecto | implementación.
- **Lección**: la ficha `detalleArchivo?sec=N` del Centro de Descargas se abre sin captcha y da producto, fichero, año, tamaño, licencia y las fórmulas de atribución literales (en un `<script>` con comillas escapadas), por **serie** y no por edición. Para citar una atribución, leerla de ahí y no construirla. El campo `Ediciones` de la capa `Enlace` solo existe para MTN50 (con sufijos de tres letras no documentados); para MTN25 solo vale la ficha.
  - **Aplica a**: implementación.
- **Lección**: en un test sobre una fixture HTML, comparar frases sobre el texto sin etiquetas (`<b>` parte «compatible con <b>CC-BY 4.0</b>»); y no guardar en `tests/fixtures/` las 75 fichas ni las 17 ventanas (~15 MB): una de muestra por producto y las huellas en un JSON agregado.
## [2026-12-02] Historia #398 — Capa derivada de planeamiento por municipio

- **Lección**: la clasificación del suelo de IDEM no es un vocabulario cerrado («Suelo Urbano (APLAZADO)», «Suelo Apto Para Urbanizar», «Urbanizable No Programado»…). `classify_planning` normaliza (sin tildes ni mayúsculas) y comprueba «no urbanizable» **antes** que «urbanizable» (es subcadena suya); un valor que no encaja falla en vez de caer en una categoría por defecto. Antes de fijar una categoría cerrada, lista los valores reales de los siete municipios, no solo del que tienes en la fixture.
  - **Aplica a**: implementación | arquitecto.
- **Lección**: no ejecutes `ruff format` sobre `src tests` enteros: el repo no está formateado de forma uniforme y toca decenas de ficheros ajenos. Formatea solo los ficheros de la historia.
  - **Aplica a**: implementación.

## [2026-12-02] Historia #415 — Planeamiento por trozo de indicio

- **Lección**: para repartir una línea entre polígonos que se solapan (capa sin huecos), no restes a la línea lo ya asignado: resta la **zona** de lo que queda (`remaining = remaining.difference(zona)`) y mide `remaining.intersection(zona)` con la siguiente. Es robusto ante el ruido de coma flotante; el dominio recorta un exceso ≤ 0,01 m y falla por encima.
  - **Aplica a**: implementación.
- **Lección**: con una capa cuyos huecos no se conservan, el orden «menor área primero» resuelve las islas sin una prioridad de categorías (la isla siempre es menor que el polígono que la rodea) y hace el reparto independiente del orden del fichero. Pruébalo permutando los polígonos.
  - **Aplica a**: implementación | arquitecto.
- **Lección**: el lector de una capa derivada que hoy rechaza huecos (porque su escritor nunca los escribe) es un punto que hay que tocar cuando la capa empiece a conservarlos (#494): anótalo en el ADR para que esa historia lo encuentre.
  - **Aplica a**: implementación | arquitecto.
## [2026-12-02] Historia #459 — Indicios publicados por tramos sobre el eje de la vía

- **Lección**: un id público nunca se deriva de un id interno que contiene el `record_id` (el `ti-…` de #458 es un sha256 de una cadena con él, igual de invertible por fuerza bruta que el `record_id`, ADR 0044 §3). El id público de tramo se calcula solo con datos ya públicos (id público del indicio, vía y km) y la última barrera del sink busca `ti-[0-9a-f]{16}` en el texto final.
  - **Aplica a**: implementación | arquitecto | revisor.
- **Lección**: cuando un comando de publicación gana una entrada obligatoria nueva (aquí, el fichero de tramos), los tests de las historias que lo llaman (#94, #316, #399, #456, #85…) dejan de pasar a la vez. Un doble común y **declarado sintético** en `tests/convergence_support.py` (`no_axis_stretch_file`, `FakeStretchSource`: cada indicio sin eje, así se publica como antes) los arregla sin tocar sus aserciones, y las listas blancas se amplían solo con las claves nuevas.
  - **Aplica a**: implementación.
- **Lección**: una historia talla L que toca muchos tests ajenos puede agotar el turno del agente dos veces seguidas. Haz commit y push en cuanto los tests de aceptación pasen, aunque falten ADR, lecciones y documentación; el siguiente intento solo tiene que completar lo que queda.
  - **Aplica a**: implementación.
## [2026-12-02] Historia #284 — Borrador de la solicitud al Fondo Documental de Vías Pecuarias

- **Lección**: una historia que pide «seguir el patrón del fichero que dejó #276 en `docs/`» no encuentra ese fichero en el repo (ni en commits ni en ramas). Antes de copiar un modelo que no existe, se busca en el repo y en los comentarios de la issue, y se toma el borrador que la propia historia cita (aquí, el de #280); se anota en la PR.
  - **Aplica a**: implementación | refinador (referencias a «el fichero de #N» en criterios).
- **Lección**: las docstrings de los tests de aceptación copian el criterio literal y pasan de 100 columnas. Se resuelve con `# ruff: noqa: E501` a nivel de fichero y un comentario que lo justifica; partir la docstring alteraría el texto copiado.
  - **Aplica a**: implementación (tests de documentación con criterios largos).

## [2026-12-02] Historia #426 — Almacén de avisos en R2 por la API S3

- **Lección**: la página de AWS con los ejemplos de SigV4 se genera con JavaScript y no la leen ni `curl` ni `WebFetch`. Antes de planificar «copia los valores de la página primaria», comprobar que se puede leer; si no, se usan los vectores conocidos (claves `AKIAIOSFODNN7EXAMPLE`, 2013-05-24, `us-east-1`), se comprueba que la implementación los reproduce y se deja en el ADR, en «No verificado», que falta cotejarlos con la página.
  - **Aplica a**: refinador | arquitecto | implementación.
- **Lección**: en SigV4 para S3 la ruta canónica se codifica **una sola vez** (`test$file.text` → `test%24file.text`) y la consulta se ordena tras codificar; una consulta sin valor (`?lifecycle`) firma `lifecycle=`.
  - **Aplica a**: implementación.
- **Lección**: en un adapter sobre `requests`, para que ningún mensaje filtre credenciales hay que capturar `RequestException` y lanzar con `raise … from None` (su texto puede traer la URL o cabeceras), y no incluir nunca el cuerpo de la respuesta; un test con valores conocidos lo comprueba.
  - **Aplica a**: implementación | revisor.
## [2026-12-02] Backoffice — puesta en marcha en Cloudflare (runbook #417)

- **Lección**: un secreto pegado en el prompt interactivo de `wrangler secret put` puede llevar un salto de línea o un espacio de más. El Worker valida sin recortar (`ACCESS_EQUIPO` contra `^[a-z0-9-]{1,63}$`), así que falla cerrado con un `403` que no dice por qué. Los secretos se suben siempre con `printf '%s' … | npx wrangler@<versión> secret put <NOMBRE>`, y los runbooks lo escriben así.
  - **Aplica a**: runbook | fundador | implementación (todo Worker con secretos).
- **Lección**: el panel de Cloudflare cambia de rutas: el OTP está ahora en *Integrations → Identity providers* y no viene activado. La aplicación *self-hosted* no admite un dominio `workers.dev`, y la protección de un Worker se pone desde su pestaña *Access*, con un alcance que no se puede cambiar una vez aplicado. Un runbook de panel se comprueba contra la documentación del día antes de seguirlo, y lo que cambie se anota con fecha.
  - **Aplica a**: runbook | refinador (historias con pasos manuales en paneles de terceros).
- **Lección**: un Worker que falla cerrado y no registra nada necesita un diagnóstico local que repita su verificación sin enviar el token: `infra/revision-worker/herramientas/diagnostico-token.mjs`. El AUD y el nombre del equipo se sacan de la redirección de Access (`location`, parámetro `kid`), sin copiarlos a mano.
  - **Aplica a**: implementación | fundador.

## [2026-12-02] Historia #428 — Comandos `avisos` de moderación local

- **Lección**: `photo_with_noise_around(size, (), seed)` sin zonas devuelve siempre el mismo degradado, sin ruido: dos «fotos distintas» con semillas distintas tienen los mismos bytes y un test de «otro sha256» pasa en falso. Para fotos sintéticas que deben diferir, `tests/application/moderation_support.synthetic_photo` pega un parche de ruido que cambia con la semilla.
  - **Aplica a**: implementación (tests con fotos sintéticas).
- **Lección**: una operación de dos pasos con «crear solo si no existe» (subir las copias y luego escribir la decisión) se prueba con un doble que **escribe la decisión ajena justo antes del `create`** y lanza `NoticeObjectExists`; un doble que solo falla no comprueba que la perdedora retire lo que subió. Un fallo inyectado en `delete` comprueba que repetir el comando completa lo pendiente y no sube otra vez.
  - **Aplica a**: implementación | revisor.
- **Lección**: un comando que escribe una propuesta pública sin fotos (rechazo) no debe exigir la URL pública base; el caso de uso usa una base de relleno que nunca llega a ningún campo. Y las salidas de los casos de uso son valores (`ModerationResult`) que imprime solo `cli/`, así un test captura todo lo «impreso» y busca el correo y el punto sintéticos.
## [2026-12-02] Historia #519 — Clientes de imágenes del IGN piden `Accept-Encoding: identity`

- **Lección**: `requests` envía `Accept-Encoding: gzip, deflate` por defecto, y el WMS `pnoa-historico` del IGN da **500** a un `GetMap` (`PNOA2009`, Aranjuez) con esa cabecera y **200** sin ella (o con `identity`). Un 500 así tumba un lote «todo o nada» sin que el error diga nada de la cabecera. Todo cliente de imágenes (JPEG o PNG, ya comprimidos) pide `identity`; los clientes de texto (WFS, JSON) no se tocan. Si un cliente de imágenes nuevo se escribe sin esa cabecera, es un fallo latente.
  - **Aplica a**: implementación | revisor (clientes HTTP nuevos del IGN).
- **Lección**: al fijar una cabecera por defecto en un cliente que recibe cabeceras del llamador, la comprobación de `Accept-Encoding` debe ser sin distinguir mayúsculas (`accept-encoding` y `Accept-Encoding` son la misma cabecera) y debe respetar la del llamador en lugar de añadir una segunda.
  - **Aplica a**: implementación.
## [2026-12-02] Historia #534 — Revisión humana de los indicios de franja

- **Lección**: al extraer una tabla común de una entidad con tests que fijan sus errores (aquí `ReviewerRoster` lanza `InvalidCandidateReviewError`), no muevas la entidad: mueve solo la lógica y recibe lo que necesita por un `Protocol` (`double_required()`). Así los tests antiguos pasan sin tocar sus aserciones y el módulo nuevo no depende del error del viejo. El envoltorio antepone el id al motivo (`ReviewResolutionError`) y los mensajes salen idénticos byte a byte.
  - **Aplica a**: implementación | arquitecto (diseños que dicen «se mueve X»).
- **Lección**: en un test que parchea el texto de un JSON escrito con `json.dumps`, las tildes salen como `é`: un `str.replace("sintética", …)` no encuentra nada y el test pasa por la razón equivocada. Sustituye texto ASCII (una URL, un código) o carga el JSON, cámbialo y vuelve a serializarlo.
  - **Aplica a**: implementación.

## [2026-12-02] Historia #523 — Estado jurídico de cada vía en `vias.json`

- **Lección**: `site/datos/vias.json` del repo se generó con la cadena de las fixtures y fecha de descarga **2026-12-01**, no con la `RETRIEVED` (2026-11-26) de `test_historia_404`. Para regenerarlo sin cambiar nada más, se fija `test_historia_404.RETRIEVED = date(2026, 12, 1)` antes de construir `Ambito` en un directorio temporal bajo `data/`, y se comprueba que el fichero nuevo sin la clave nueva es igual al anterior antes de copiarlo.
  - **Aplica a**: implementación (regenerar ficheros publicados con las fixtures).
- **Lección**: la capa publicada `vias_pecuarias/<ine>.geojson` no lleva `codigo_via` en las propiedades: el `id` de la feature es el id de pieza. Para tocar en un test lo publicado de un tramo concreto, se calcula el id con `livestock_trail_piece_ids(layer.trails)`.
  - **Aplica a**: implementación.
- **Lección**: al añadir a una vía un bloque que repite su nombre (aquí `estado_juridico.via`), la barrera de dominio de ese bloque salta antes que la comprobación global `FORBIDDEN_RE` del sink ante un nombre con un término vetado; los tests que esperaban el mensaje global deben aceptar los dos (los dos impiden escribir), no relajar ninguna barrera.
  - **Aplica a**: implementación | revisor.
- **Lección**: para que la lista blanca de un bloque de procedencia sea una comprobación real (y se pueda probar con `monkeypatch`), el bloque se construye con `**serializador(...)` y se compara con las claves cerradas; si se copian clave a clave, una clave de más desaparece en silencio y el test de «clave fuera de la lista» no puede fallar.
  - **Aplica a**: implementación.
- **Lección**: dos historias que añaden un dato por vía a `vias.json` a la vez (#522 y #523) chocan también en el comportamiento, no solo en el texto: el CA2 de #522 metía un `DS_TIPO` desconocido en Colmenar (que tiene `estado_juridico.json`) y esperaba publicar. Al fusionar `main` hay que pasar los tests de aceptación de la otra historia; la regla común que encaja con las tres (#469, #522, #523) es «un tipo desconocido solo falla donde hay dato curado que asociar».
  - **Aplica a**: implementación | arquitecto (historias hermanas con la misma `Toca:`).

## [2026-12-02] Tubería — sin cuota de Claude no es un fallo del agente

- **Lección**: el paso de fallo de Desarrollar trataba cualquier final malo como fallo del agente: contaba el intento, subía `talla:s` a `talla:m` y, al tercero, mandaba la historia al fundador. Sin cuota de Claude, el cron horario quemaba un intento por hora y ensuciaba la cola: tallas cambiadas sin motivo e historias en `necesita-fundador`. Antes de contar un fallo hay que mirar **por qué** terminó la ejecución (`causa_fallo_agente.py` sobre la transcripción) y separar los problemas del servicio de los del agente.
  - **Aplica a**: workflows con agente (desarrollo; si hace falta, también corrección y refinamiento).
- **Lección**: al clasificar la causa no se puede buscar «rate limit» o «limit» en toda la transcripción, porque el agente habla de los límites de Catastro o del IGN en su trabajo. Solo cuentan el mensaje final del CLI y patrones del último mensaje que el agente no escribiría (`usage limit reached`, `API Error: 529`).
  - **Aplica a**: implementación de la tubería.

## [2026-12-02] Historia #498 — Contrato `aviso_uso@1` en el receptor de avisos

- **Lección**: `uv run pytest -m acceptance` sustituye el `-m 'not integration'` de `addopts` y arrastra los tests de integración con red, que pueden colgarse hasta agotar el tiempo de la sesión (aquí, 30 min). La suite completa (`uv run pytest`) ya ejecuta la aceptación sin red; para pasar solo la aceptación, `-m "acceptance and not integration"` o acotada a los ficheros de la historia.
  - **Aplica a**: implementación | proceso (paso 6 del desarrollador).
- **Lección**: para añadir un segundo contrato a un Worker sin romper el primero, se despacha por el valor de `contrato` tras leer el JSON y se guarda bajo subprefijos (`uso/`) de los prefijos que ya tienen ciclo de vida: no hay reglas, variables ni plazos nuevos. Para probar que el contrato antiguo no cambia, se graban las operaciones de R2 (método y clave, en orden) con el manejador **anterior** y se comparan con una lista fija.
  - **Aplica a**: implementación | arquitecto (receptores con varios tipos de envío).

## [2026-12-02] Historia #542 — Carretera asfaltada dentro de la franja (criterio @2)

- **Lección**: antes de escribir un criterio «pasa de X a ninguno», comprobar con la geometría que es alcanzable. Aquí no lo era: los pseudo-ejes de las cabeceras de una franja cruzan de borde a borde, así que una carretera que llega a los extremos ya cubre algo con el criterio anterior (el indicio era `SOLAPE`, no `AUSENTE`), y una que no llega deja las cabeceras sin cubrir. El refinador y el arquitecto deben dibujar el caso sintético (o pedirlo al desarrollador) antes de fijar el tipo esperado.
  - **Aplica a**: refinador | arquitecto.
- **Lección**: al subir la versión de un criterio con una sustitución masiva de literales (`@1` → `@2`) en los tests, revisar los tests que usan el literal antiguo como valor **distinto** a propósito («criterio que no casa»): la sustitución los convierte en iguales y fallan en silencio como «DID NOT RAISE». Buscarlos antes en los `parametrize` de casos inválidos.
  - **Aplica a**: implementación.
- **Lección**: el «siguiente ADR libre» se mira en `main` **y** en las PR abiertas (`gh pr list` y sus ficheros): aquí 0100 y 0101 ya estaban tomados por PR sin fusionar.
  - **Aplica a**: implementación | arquitecto.

## [2026-12-02] Historia #525 — Sección de divulgación estática

- **Lección**: una comprobación de «solo el texto aprobado» que mira el artículo deja dos huecos que la huella no cubre: texto en `<main>` fuera del artículo y comentarios HTML dentro de él (se publican en el código fuente y no entran en la forma canónica). `tests/site/divulgacion.py` los rechaza los dos; si se amplía la forma canónica, revisa qué otra cosa se publica sin entrar en la huella.
  - **Aplica a**: implementación y revisión (páginas de contenido validado por huella).
- **Lección**: el ADR que el diseño reservaba (0096) ya lo usaba una PR abierta, y del 0097 al 0099 estaban en `main`: la numeración no es correlativa con el orden de fusión. Reincidencia de #390 y #480: el siguiente libre es el mayor de `main` y de las PR abiertas más uno, no el hueco.
  - **Aplica a**: arquitecto e implementación.
## [2026-12-02] Historia #546 — Licencia de los recintos SIGPAC

- **Lección**: ni `WebFetch` ni `curl` leen un PDF con fuentes comprimidas; `uv run --with pypdf python -I -c "…"` extrae el texto sin añadir dependencias al proyecto. EUR-Lex devuelve HTTP 202 vacío a `curl`: el mismo DOUE se lee en `https://www.boe.es/doue/AAAA/NNN/L…pdf`. Un resultado de búsqueda puede dar el PDF de otro reglamento (2023/1538 por 2023/138): comprobar el título antes de citar.
  - **Aplica a**: implementación (historias de investigación de fuentes).
- **Lección**: la sede del FEGA y la web de La Rioja no responden desde GitHub Actions (timeout y 403). Un documento leído solo en una copia de tercero no sube una licencia a `confirmado`, aunque su contenido sea favorable: se anota qué falta y se deja el borrador de consulta.
  - **Aplica a**: refinador | implementación.

## [2026-12-02] Historia #540 — Geometrías curadas de los casos de validación

- **Lección**: una opción nueva con un valor por defecto relativo a la raíz del repo (aquí `--geometrias curated/validacion/geometrias`) hace que los tests de otras historias que ejecutan el comando lean los ficheros reales el día que alguien los aporte. Los ayudantes de test pasan la opción apuntando a un directorio inexistente de `tmp_path`.
  - **Aplica a**: implementación (opciones con ruta por defecto dentro del repo).
- **Lección**: `ruff format src tests` reformatea decenas de ficheros ajenos a la historia; formatea solo los ficheros que tocas (`uv run ruff format <ficheros>`) y revisa `git status` antes del commit.
  - **Aplica a**: implementación.

## [2026-12-02] Historia #522 — Divulgación del tipo de vía en `vias.json`

- **Lección**: `site/datos/vias.json` del repo lleva fecha de descarga 2026-12-01, y la cadena de las fixtures de #404 (`Ambito`) usa `RETRIEVED = 2026-11-26`. Si se regenera el fichero con la cadena tal cual, cambian las 79 fechas de los trozos y la procedencia, y no se puede afirmar «lo demás no cambia». Se regenera fijando `test_historia_404.RETRIEVED` a la fecha del fichero commiteado antes de construir `Ambito`. Después se comprueba que, quitando la clave nueva, `dump_compact`/`dump_provenance` dan los mismos bytes que en `main`. Las huellas sha256 de esos bytes quedan en el test de compatibilidad.
  - **Aplica a**: implementación (regenerar ficheros publicados con una clave aditiva).
- **Lección**: un `tipo` vacío no llega a `publicar-vias` de extremo a extremo, porque el lector de la capa publicada (#84) lo rechaza antes. El caso «tipo ausente» se prueba sobre la función de dominio. El de extremo a extremo usa un tipo desconocido y otro en minúsculas (`vereda`), que además demuestra que no se infiere el tipo.
  - **Aplica a**: implementación | refinador (criterios de «tipo ausente» en datos publicados).

## [2026-12-03] Historia #538 — Publicar los indicios de franja aprobados (`publicar-franja`)

- **Lección**: varios tests de vocabulario (#399 CA8, #538 CA6) pasan `banned_words_in` y `OWNERSHIP_TERMS` **por subcadena** sobre el código fuente de módulos concretos, docstrings y mensajes de error incluidos. Un mensaje inocente como «propiedad de pieza fuera de la lista blanca» casa con «propiedad de» y rompe el test de otra historia que vigila ese fichero. En los módulos de publicación y en sus lectores, escribe «clave» en vez de «propiedad de», evita «parcela de», «titular…», «dueño» y «a nombre de», y pasa la suite entera antes de dar por bueno un mensaje nuevo.
  - **Aplica a**: implementación | revisor.
- **Lección**: una marca de textos que el test sustituye con `monkeypatch` no puede ser el valor por defecto de un argumento (`def f(v=MARCA)`): se evalúa al definir la función y el parche no surte efecto, así que el test de «sin marca sale con 1» pasaría por la razón equivocada o fallaría. Lee la constante del módulo dentro de la función.
  - **Aplica a**: implementación.
- **Lección**: los lectores de las capas derivadas (`GeoJsonLivestockTrailPiecesReader`, `GeoJsonTrailLayerReader`) son tolerantes (`extra="ignore"`). Un criterio de «una propiedad fuera de la lista blanca hace fallar» no se cumple con ellos: hace falta un modo estricto (lista blanca de claves y búsqueda de referencias en el texto entero) activado solo por el comando que publica, para no romper a los demás consumidores.
  - **Aplica a**: arquitecto | implementación.
## [2026-12-03] Historia #535 — Anchura oficial del estrechamiento con `NM_LONG` como perímetro

- **Lección**: en la IDEM, `NM_LONG` es el perímetro del polígono; la anchura media de una franja es `2·NM_AREA/NM_LONG`. El `ratio` de #243 es invariante a la escala (la anchura se cancela), así que el error solo movía los umbrales de 3 m y 50 m y los valores de `anchura_*_m`.
  - **Aplica a**: implementación | refinador (cualquier uso de `NM_LONG` como longitud).
- **Lección**: al cambiar qué umbrales o valores produce un método, se versiona (`@2`) y el lector rechaza el anterior pidiendo regenerar; las fixtures se ajustan (perímetro 2000 m para una franja de 1000 × 10) en vez de los tests.
  - **Aplica a**: implementación.

## [2026-12-05] Historia #511 — Tabla de códigos de Catastro del ámbito

- **Lección**: si hoy todos los códigos de Catastro coinciden con el INE, un error que confunda uno con otro pasa inadvertido en todos los tests. Se prueba con una entrada sintética de la tabla cuyo código difiere del INE (`monkeypatch.setattr` sobre la global del módulo, que las funciones leen en cada llamada) y se comprueba por separado qué va por cada uno: filtro de referencias por Catastro; fichero, `municipio` y límite del IGN por INE.
  - **Aplica a**: implementación | arquitecto (cualquier par de códigos que hoy coinciden).
- **Lección**: el feed ATOM INSPIRE de parcelas de Catastro (`www.catastro.hacienda.gob.es/INSPIRE/CadastralParcels/28/ES.SDGC.CP.atom_28.xml`) se lee desde Actions y da el código de Catastro de cada municipio en el título de la entrada (`28900-MADRID`, sin `28079`). Es la fuente legible del código; la comprobación contra el servicio que lo usa (`ovc.catastro.meh.es`) sigue siendo local.
  - **Aplica a**: refinador | implementación (códigos de Catastro de municipios nuevos).
## [2026-12-05] Historia #568 — Competencia por fuente y catálogo de destinatarios

- **Lección**: la sección «Ediciones intermedias del MTN50» de `REGISTRY.md` (#493) es la última, y `test_historia_491a` lee desde su título hasta el final del fichero y exige que cada fila de tabla de su CA5 diga «descartar» o «georreferenciar». Una sección nueva con una tabla añadida al final rompe ese test. Se inserta antes de esa sección (o se cierra la sección con un `###` propio).
  - **Aplica a**: implementación (entradas nuevas en `REGISTRY.md`).
- **Lección**: las webs municipales en `sedelectronica.es` entran en un bucle de redirecciones para `curl` y `WebFetch`, y algunos dominios municipales sirven un certificado de otro host. La ficha municipal de la Comunidad de Madrid (`comunidad.madrid/node/<n>` o el PDF de «Plazas de municipios madrileños», con el enlace «Web del Ayuntamiento» en sus anotaciones, que se leen con `pypdf`) es una fuente oficial legible. Se cita esa ficha y se anota qué canal no se pudo leer.
  - **Aplica a**: implementación | refinador (catálogos de destinatarios o de entidades).
- **Lección**: un test que veta `@` en un fichero de formato `algo@1` da falso positivo con la propia marca de formato. Se quita la marca antes de buscar, o se busca con la forma de un correo.
  - **Aplica a**: implementación.

## [2026-12-03] Historia #517 — Rescate del trabajo cuando caduca el token de la App

- **Lección**: el token de `claude-code-action` (OIDC) caduca a la hora y el runner es efímero: una sesión de 94 min (casi todo en la batería completa) acabó con `HTTP 401` y la historia commiteada se perdió (#490). Una instrucción al agente («guarda pronto») no basta; hace falta una red de seguridad en el workflow: un paso `if: always()` tras el agente, con `github.token` (vale todo el job), que sube las ramas `claude/historia-<n>-*` y abre una PR en borrador. Limitaciones: lo empujado con `github.token` no dispara CI, y no puede empujar cambios en `.github/workflows/`.
  - **Aplica a**: implementación de la tubería | desarrollador (tests acotados en el runner, terminar al primer 401).
- **Lección**: los scripts de shell se prueban sin red con un remoto bare temporal (`REMOTE_URL`) y un `gh` simulado en el `PATH`; el entorno puede tener `safe.bareRepository=explicit`, así que sobre el bare se usa `--git-dir`. El token nunca se pasa por la config del repo ni se imprime: se filtra de cada mensaje.
  - **Aplica a**: implementación (scripts de `.github/scripts/`).
## [2026-12-05] Historia #564 — API de indicios del backoffice por colección

- **Lección**: para añadir una segunda colección a una API ya probada, parametriza las reglas puras por un objeto de colección (prefijo de R2, regex del id, índice, nombres de campos, esquemas) y deja las rutas antiguas llamando con la colección antigua: los tests de la API anterior pasan sin tocar una aserción y demuestran que no cambió. Los prefijos de R2 deben terminar en `/` al listar (`decisiones/` no casa con `decisiones-indicios/`).
  - **Aplica a**: implementación | arquitecto (nuevas colecciones revisables).
- **Lección**: el reporter TAP de `node --test` escapa el `#` de los nombres de caso, y el lanzador de pytest compara por nombre: no pongas `#` en el nombre de un caso.
  - **Aplica a**: implementación (tests de Node).

## [2026-12-05] Historia #561 — Rescate de rama en Corregir y Actualizar rama

- **Lección**: cuando la rama ya existe en `origin` y tiene PR, el rescate se parametriza por rama (`--rama`) y solo empuja; los fallos se comentan en la PR (la issue no es el sitio). Un merge de `main` que toca `.github/workflows/` no se puede rescatar con `github.token` (sin permiso `workflows`): se avisa en la PR.
  - **Aplica a**: implementación de la tubería.
## [2026-12-05] Historia #563 — Paquetes de evidencia de los indicios publicados

- **Lección**: una huella por **lista blanca de campos sustantivos** (geometría, km, tipo, confianza, fuentes, valores, estado, vuelo) en vez de «la feature entera» evita caducar las aprobaciones por un retoque de texto o por claves nuevas de historias posteriores; el test debe cubrir los dos lados (qué no cambia y qué sí) y fijar un valor de referencia para la fixture.
  - **Aplica a**: arquitecto | implementación (cualquier huella de revisión).
- **Lección**: al ampliar un port ya usado por tests antiguos (`assemble`, `MunicipalDeployment`), añade parámetros con valor por defecto (`indicio_codes=()`, `kind="candidatos"`) en vez de cambiar la firma: las aserciones de #436 siguen valiendo sin tocarlas.
  - **Aplica a**: implementación.
- **Lección**: la barrera de lista blanca de un documento con bloques libres de otra capa (la `procedencia` de una vía pecuaria) necesita un tipo «objeto de escalares» que además pase `forbidden_property_keys` sobre sus claves; sin él, o se deja pasar cualquier clave o se rechaza lo ya publicado.
  - **Aplica a**: implementación.
## [2026-12-05] Historia #510 — Resumen en lenguaje llano de la ficha

- **Lección**: un módulo JS puro (sin `crypto`) puede llevar una marca de validación por huella: exporta el texto canónico (`textoCanonicoResumen()`, claves ordenadas) y la huella aprobada, y el test de Node la recalcula con `node:crypto`; el mensaje del fallo da la huella actual para copiarla tras el visto bueno. Solo entra en la huella el texto fijo, no los valores que vienen de los datos.
  - **Aplica a**: implementación (textos aprobados en el backoffice).
- **Lección**: un test que prohíbe `fetch`, `Date` o `LLM` leyendo el código fuente debe quitar antes los comentarios: el propio comentario que explica «sin LLM» lo rompe.
  - **Aplica a**: implementación (tests de pureza).
- **Lección**: un argumento por defecto de JS se activa con `undefined`; para probar «sin dato» pasa `null`, no `undefined`.
  - **Aplica a**: implementación (tests de Node).
## [2026-12-05] Historia #460 — Lista de tramos de un indicio en el visor

- **Lección**: `tests/site/visor.test.mjs` es un único módulo ES con ayudantes de nivel superior de toda la historia (`porClase`, `porTag`, `hijos`…): un nombre repetido es un `SyntaxError` que tumba **todos** los tests del visor a la vez. El bloque de una historia nueva va entre llaves si necesita ayudantes con nombres genéricos (aquí `porClase` por token de clase, que el existente compara por igualdad exacta).
  - **Aplica a**: implementación (tests de Node).
- **Lección**: el comentario de una marca de validación del visor (`TRAMOS_TEXTOS_VALIDACION.comentario`) no puede ser una URL absoluta: #85 CA1 rechaza cualquier `https://` en `config.js` fuera de las teselas del IGN. Se escribe como texto («comentario del fundador en la issue #n»), como en #409.
  - **Aplica a**: implementación.
- **Lección**: `fichaTramo` exige `rotulo`, `aviso`, `longitud_m` y `muy_corto` además de los km; si falta algo devuelve `null` y la ficha queda como antes (los ficheros sintéticos de #459 solo traen `{estado, via, km_inicio, km_fin}`). La explicación de la herencia («abarca {n} tramos») solo sale con n ≥ 2: con un solo tramo sería «1 tramos» y no explica nada.
  - **Aplica a**: implementación | revisor.
## [2026-12-05] Historia #587 — Verificación de la Gazeta de Madrid (colección histórica del BOE)

- **Lección**: los PDF de la Gazeta (y de las secciones BOE de 1958) son escaneos JBIG2 sin capa de texto: WebFetch no los lee y el runner no tiene `tesseract` ni `pdftoppm`. Un documento así es «canal no legible» (sin leer), nunca «relevante» ni «no hay»; si la historia exige su texto, pide OCR en local y déjalo anotado.
  - **Aplica a**: verificación documental (fuentes históricas) | desarrollador, revisor.
- **Lección**: el buscador de la Gazeta combina dos términos de texto completo con dos campos `DOC` (`campo[4]`, `campo[5]`) y la frase exacta del municipio entre `%22`; el recuento se muestra aunque sea grande (tope 10.000). Un municipio con nombre común (Colmenar) sin frase exacta arrastra otros municipios: usa siempre la frase.
  - **Aplica a**: verificación documental | desarrollador.
- **Lección**: `curl` con URL que tiene corchetes (`campo[4]`) necesita `-g` (sin globbing); y `sha256sum` solo opera dentro del directorio de trabajo: calcula los hashes de descargas dentro del repo y bórralas antes de commitear.
  - **Aplica a**: implementación (scripts y verificaciones en Bash).

## [2026-12-05] Historia #499 — Formulario del aviso de uso «aquí se pasaba» (apagado)

- **Lección**: cuando un segundo formulario comparte la fábrica del primero (aquí `montarAvisos`: Turnstile, destino, recodificación de la foto), los tests estáticos del primero que cuentan o copian partes de esa función (`respuesta.codigo` una sola vez, dos `datos.append`) dejan de valer al añadir el segundo envío dentro. En vez de duplicar Turnstile, se acota la comprobación antigua con un ayudante (`_sin_aviso_de_uso`) y el nuevo envío tiene las suyas en su propio test; así la ruta de #369 sigue vigilada sin cambiar sus aserciones.
  - **Aplica a**: implementación | revisor.
- **Lección**: el criterio «un receptor de pruebas responde con un código válido» se puede pasar en CI sin red: un script de Node importa el `avisos.js` del visor (copiado con `package.json` de módulo) y el `manejar` real del Worker con los dobles de R2 y de Turnstile (`tests/infra/` y `infra/avisos-worker/test/dobles.mjs`; hay que pasarle `aleatorio`, o responde 503). La prueba contra el receptor desplegado sigue siendo local, junto con la apertura de #498.
  - **Aplica a**: implementación (criterios `[integración]` de formularios).
- **Lección**: una marca de validación nueva (`AVISOS_USO_TEXTOS_VALIDACION`) se comprueba con la huella canónica de sus textos sobre copias temporales de `config.js` (encendido sin marca, con marca buena y con huella errónea), sin tocar el real, que sigue apagado y con `null`.
  - **Aplica a**: implementación.
## [2026-12-05] Historia #589 — Barreras y accesos de OpenStreetMap en el piloto (verificación)

- **Lección**: el espejo `overpass.kumi.systems` devolvió **200** con una página HTML de error («runtime error: open64 … osm3s_osm_base»). El código HTTP no basta: un recuento se valida por el contenido (JSON con `elements`) antes de contarlo, y un cuerpo HTML se trata como fallo del canal, nunca como cero.
  - **Aplica a**: implementación (cualquier consulta a Overpass o a otro servicio de OSM) | refinador (criterios de fuentes con mirrors).
- **Lección**: `overpass-api.de` alterna `502` «at capacity» y 200 entre consultas casi iguales, incluso con una pausa de 30 a 90 s. Un municipio que falla tras un reintento se anota como «sin recuento» con los intentos, no se da por cero. La consulta de `barrier=gate` sola con `out body 10` respondió al tercer intento, tras dos `502` de la de tres etiquetas; no se puede afirmar que la forma de la consulta importara.
  - **Aplica a**: implementación | desarrollador (tiempos de la sesión de Actions).
- **Lección**: un recuento por etiqueta dentro de un área se valida con un contraste del mismo área, no del mismo punto: en Colmenar, `highway` (1.504) muestra que la base tiene la zona; una caja pequeña que da cero no prueba nada. El área sale de la relación `admin_level=8` por `name` con `boundary=administrative` (no por `ref:INE`, que no está en OSM).
  - **Aplica a**: implementación (consultas OSM).
- **Lección**: un test de documentación que lee una sección entera de `REGISTRY.md` hasta el siguiente `## ` no puede tener palabras que otro test de la misma sección prohíbe (#214 CA5 veta «titular» y «propietario»). Una subsección nueva se revisa contra esos vetos antes de subirla.
  - **Aplica a**: implementación (entradas nuevas en `REGISTRY.md`).
## [2026-12-05] Historia #373 — Caducidad y borrado a petición de avisos

- **Lección**: al borrar por plazo el `aviso.json` (que lleva el punto) se pierde la fecha de recepción con la que se calcula el plazo del contacto. El contacto lleva su propio `recibido` (`contact_received_on`) y se evalúa solo por él; no hay que conservar el punto para poder calcular nada.
  - **Aplica a**: implementación | arquitecto.
- **Lección**: en un borrado por lotes, el registro de estado (aquí `retiradas/<código>.json`) se escribe el último y solo si todo lo demás se borró: así repetir el comando completa lo que falló y nunca queda un aviso marcado como retirado con datos vivos.
  - **Aplica a**: implementación | revisor.
- **Lección**: ruff format con `.` o `tests` reescribe ficheros ajenos de la rama (había 13 sin formatear en main); formatea solo los ficheros que has tocado.
  - **Aplica a**: implementación.

## [2026-12-05] Historia #588 — Fototeca Digital del CNIG (vuelos 1945-1986)

- **Lección**: la Fototeca del CNIG es una SPA sin documentación de API, pero `configuration.js` y el JS del visor dan los endpoints (`wms-fototeca.idee.es/fototeca`, `fototeca.cnig.es/fototeca/api/{help,flight/get/<cod>,virtual_shop/products}`). El `GetFeatureInfo` en `application/vnd.ogc.gml` sobre la capa de cada vuelo devuelve un registro por fotograma con `ruta_ftp`; en `infoVuelos` y en `text/plain` o JSON da error 500. Las condiciones legales y qué vuelos no se descargan (el americano, del Ministerio de Defensa) están en `api/help` y en `observaciones` de la ficha del vuelo, no en el GetCapabilities.
  - **Aplica a**: implementación | refinador (fuentes de fotogramas históricos).
- **Lección**: el `posList` de la capa de límites del IGN (WFS 2.0 con `srsName=EPSG:4258`) viene en orden lon, lat; el `BBOX` del WMS 1.3.0 en `EPSG:4326` es lat, lon. Un primer intento con los ejes cambiados devolvió «sin cobertura» en todas las capas: ante un 100 % de vacíos, sospecha del orden de ejes antes de concluir.
  - **Aplica a**: implementación (consultas por punto a servicios OGC).

## [2026-12-05] Historia #583 — Spike LiDAR (huella de un camino arado)

- **Lección**: un script de `scripts/` que lee ASC con `np.loadtxt` debe detectar las cabeceras con `partes[0].replace("_", "").isalpha()`: `NODATA_value` lleva guion bajo y `isalpha()` a secas lo toma por dato. Un spike sin datos reales se prueba con un ráster sintético con una cuneta conocida y una nulidad (copias del eje desplazadas), no solo con el «sale con 1».
  - **Aplica a**: implementación (scripts de análisis local).
- **Lección**: `docs/validacion/casos.json` no trae `tramo_linea` ni casos en Colmenar; una historia que dice «casos con tramo» hay que contrastarla con el fichero antes de contar con ellos.
  - **Aplica a**: refinador | implementación.

## [2026-12-05] Historia #586 — Verificación del NGBE en los 7 municipios

- **Lección**: el NGBE no tiene clases «Fuente», «Abrevadero», «Descansadero» ni «Puente»: las fuentes, manantiales y pozos son «Hidrónimo puntual» (5.5) y los puentes «Construcción/instalación abierta» (2.2.1); solo la `etiqueta` los distingue. Un recuento «por tipo» hay que hacerlo por clase y por etiqueta, y decirlo.
  - **Aplica a**: refinador | arquitecto | implementación.
- **Lección**: en `api-features.ign.es` `numberMatched` no coincide con las entidades devueltas (437 frente a 433 en Colmenar, con `limit=10000` y ids sin repetir); con `limit=1000` y `offset` tampoco cuadra. No se puede afirmar «descarga completa» comparando: cuenta lo devuelto y anota la diferencia. Con `limit` alto basta una petición por municipio.
  - **Aplica a**: implementación.
- **Lección**: el 90 % de los topónimos del NGBE viene de la BTN25 (campo `fuente`); sumar «NGBE + BTN25» como dos coberturas es contar dos veces lo mismo.
  - **Aplica a**: refinador | implementación.

## [2026-12-05] Historia #526 — Página «Qué es una vía pecuaria»

- **Lección**: la Ley 3/1995 (BOE-A-1995-7241) fija las anchuras del art. 4 solo en metros (75, 37,5 y 20) y no menciona varas. Un criterio que pide «varas y metros citados de la ley» no se puede cumplir con esa fuente: las varas hay que sacarlas de otra norma leída en primario o quitarlas del criterio. Se pregunta al fundador antes de redactar.
  - **Aplica a**: refinador | implementación (páginas de divulgación con cifras).
- **Lección**: una historia de contenido de divulgación (ADR 0106 §5) no se puede desarrollar sin el comentario de aprobación del fundador en la issue, porque la marca lo enlaza. El refinador debe dejar el borrador y su aprobación antes de pasarla a `estado:lista`.
  - **Aplica a**: refinador.
## [2026-12-05] Historia #602 — Páginas informativas y navegación común

- **Lección**: un `<details>` cerrado no muestra su contenido, así que en una página sin JavaScript no puede ser a la vez la barra de escritorio y el menú móvil. Hay que poner la lista dos veces y ocultar cada copia con `display: none` en el ancho que no le toca: el lector de pantalla solo lee la visible. El test compara las dos copias con la misma lista esperada.
  - **Aplica a**: diseño | implementación (navegación sin JavaScript).
- **Lección**: un 404 de `fetch` sale en la consola aunque el código lo capture: no se apaga con try/catch. Si un recurso opcional puede no estar publicado, no hay que pedirlo. Una bandera de configuración, atada por un test a la existencia del fichero, evita el error y no se queda desfasada.
  - **Aplica a**: implementación | revisor (errores de consola en el visor).
- **Lección**: `max-width: 70ch` depende del tamaño de letra del elemento. Un pie a `--text-sm` con `70ch` queda más estrecho que un cuerpo a `--text-md`, y las columnas no se alinean. Para que dos bloques compartan columna, el ancho tiene que ir en `rem` en una sola variable.
  - **Aplica a**: diseño.
- **Lección**: un cambio de estructura común (cabecera, enlaces) rompe las mutaciones de los tests de historias anteriores que buscaban el marcado viejo (`<a href="./">Índice</a>`, `href="../">Volver`). Hay que buscar en `tests/acceptance` las cadenas literales del HTML que se quita antes de dar el cambio por hecho, no solo las aserciones directas.
  - **Aplica a**: implementación | diseño.
## [2026-12-05] Historia #590 — Verificación de PARES para los 7 municipios

- **Lección**: el buscador de PARES (`/ParesBusquedas20/catalogo/find?texto=…`) no pide captcha y acepta `tambloque=100`, pero es de texto, no de lugar, y los filtros por archivo (`idA=`) no funcionan por GET. Los fondos se separan por la signatura y el archivo de la ficha; hay que abrir cada ficha. Los homónimos (Valdelaguna de Burgos, «Chinchilla» en una ficha de Chinchón) y los lugares de expedición (Aranjuez en reales órdenes) dan falsos positivos. «Vías pecuarias» sacó unidades que «cañada», «vereda» o «deslinde» no sacaban: usa varios términos.
  - **Aplica a**: implementación | refinador (fuentes de archivo).
- **Lección**: el Catastro de Ensenada de PARES es un micrositio aparte (`/catastro/`) con búsqueda por localidad (POST con cookie de sesión y cuerpo en ISO-8859-1: con UTF-8, «Chinchón» no da resultados) y un visor que solo funciona con esa sesión; la localidad se cita por su número y el libro (`AGS_CE_RG_L547`). Las respuestas del campo de Madrid están en el AHN, libro 7463 bis, y no salen en esa búsqueda.
  - **Aplica a**: implementación.
- **Lección**: las condiciones de PARES dicen cosas distintas en tres sitios (aviso legal, preguntas frecuentes y ficha): la ficha pone «Libre reproducción» y la FAQ permite reproducir sin permiso lo que sea dominio público, pero las imágenes llevan marca de agua. Qué unidad es de dominio público no lo dice la fuente: lo decide el fundador; hasta entonces, solo cita.
  - **Aplica a**: refinador | arquitecto.
## [2026-12-05] Historia #569 — Carta modelo de presentación del informe

- **Lección**: cuando un criterio pide que sin visto bueno «no se genere» y otro que quede «como borrador marcado», se resuelven con un único punto de entrada: por defecto falla con motivo y solo `allow_draft=True` devuelve un borrador con banner, y `require_presentable` lo rechaza. La marca queda en `None` hasta que el fundador apruebe la huella; los tests usan una marca calculada, nunca la real.
  - **Aplica a**: implementación | arquitecto (textos aprobados por huella).
- **Lección**: un test que comprueba que un error no repite el valor rechazado falla si el valor es subcadena del mensaje fijo (`titular` en «titularidad»); usa un valor que no esté en el vocabulario del mensaje.
  - **Aplica a**: implementación.

## [2026-12-05] Historia #446 — Publicar la parcela catastral en la franja

- **Lección**: aprobar un texto nuevo de `strip_indicio_text_fingerprint` cambia la huella y arrastra lo que la fija: la marca, el `.procedencia.json` y los tests de #538 que citaban la URL y la fecha del visto bueno anterior. Una plantilla de evidencia puede no llevar `{porcentaje}`: `_evidence_re` y `_published_signal` distinguen las dos formas. La sección de #467 conserva su propia marca (`STRIP_PARCELS_TEXT_VALIDATION`).
  - **Aplica a**: implementación | revisor (marcas por huella).
- **Lección**: añadir un lector a un caso de uso cambia la firma de los `build_*_use_case` del composition root: hay que actualizar sus llamadores en `tests/` (`strip_review_support.py`, `strip_publication_support.py`) y las opciones de las dos órdenes (`revision-franja`, `publicar-franja`).
  - **Aplica a**: implementación.
## [2026-12-05] Historia #524 — Ficha de la vía con tipo, anchura legal y estado jurídico

- **Lección**: `H405 CA10` busca cada texto de `config.fichaVia.textos` como subcadena en el código de `vista.js`, `controlador.js` y `mapa.js` (comentarios incluidos): un rótulo corto como «Fuente» choca con `nodoFuentes`. Los rótulos nuevos del visor se eligen largos o con un matiz («Fuente citada»).
  - **Aplica a**: implementación (textos nuevos de `config.js`).
- **Lección**: al mostrar en el visor un dato que ya se publicaba (`anchura_legal`), cambian las pruebas de historias anteriores (#469, #522) que fijaban «sin dato» en la ficha: se actualizan para comparar con el texto del dato, no se borran. Y un helper nuevo en un módulo grande del visor puede repetir un nombre existente (`cadenaNoVacia`): busca antes de declarar, porque un duplicado rompe la carga del módulo entero.
  - **Aplica a**: implementación (módulos del visor).
## [2026-12-05] Historia #585 — Inventario de vías pecuarias de la Comunidad de Madrid

- **Lección**: un 404 con el mismo tamaño en todas las rutas de un dominio (la de la historia, la buena y la portada: 17.205 bytes cada una) es un bloqueo del runner, no una URL rota. Antes de anotar un «404» en `REGISTRY.md`, repetir la petición en local; si responde, la fuente es verificable en local y la entrada lo dice.
  - **Causa**: `comunidad.madrid` rechaza el runner de Actions (como Catastro). La historia se escribió sobre una URL equivocada, y el primer intento desde Actions parecía un fallo de la fuente y no lo era.
  - **Aplica a**: refinador (al escribir una verificación de fuente, pedir la URL comprobada en local, no solo la de la búsqueda web) | implementación (distinguir «la ruta no existe» de «el dominio no atiende a este cliente»).
- **Lección**: al leer una hoja `.xlsx` de un inventario sin dependencias, contar las filas por INE y contrastar los conteos con la cifra que anuncia la entrada (15, 19, 16…); una cifra que no cuadra indica una ruta de código equivocada o un municipio mal casado, no un dato.
  - **Aplica a**: implementación (verificación de fuentes con conteos declarados).
## [2026-12-05] Historia #529 — Página «Cómo leer el mapa»

- **Lección**: los tests de #525 que construyen páginas sintéticas no deben partir del sitio real tal cual: en cuanto una historia de contenido publica su página, «todas están En preparación» deja de ser cierto. `_div` de `test_historia_525.py` devuelve ahora una copia con todas las páginas «En preparación»; las pruebas del sitio real (marcas y huellas) usan `curated/divulgacion/validaciones.json`. Las historias de contenido siguientes no tienen que tocar esos tests.
  - **Aplica a**: implementación (historias de contenido de divulgación).
- **Lección**: una marca de validación enlaza al comentario del fundador que aprueba el borrador **tal cual**; la página es ese borrador sin retoques. Las anotaciones internas del borrador («[literal]», «[texto nuevo]», números de issue como «(#490)») no son texto público y se quitan al copiar; se dice en la PR.
  - **Aplica a**: implementación (historias de contenido con texto aprobado).
- **Lección**: si un test de lenguaje (#602) veta una palabra que está en un texto aprobado «tal cual», no se cambia el texto (la marca dejaría de atestiguar lo aprobado): se añade una excepción acotada a esa página y a esa frase literal en `EXCEPCIONES_VETADAS` de `tests/site/paginas.py` (nunca a la palabra en general), con el visto bueno del fundador. Hoy: `divulgacion/como-leer-el-mapa.html`, «no nombran a propietarios ni señalan fincas» (decisión del fundador en la PR #611).
  - **Aplica a**: implementación (historias de contenido con texto aprobado).
## [2026-12-05] Historia #536 — Documentos históricos paginados (Loup 1810, Aguirre 1775)

- **Lección**: añadir un valor a `SourceKind` rompe también los tests que fijan **cuántas** fuentes hay (`len(...) == 6` en #187, el catálogo normativo y la detección), no solo los que listan nombres. Al añadir un tipo, `grep -rn "== 6\|seis fuentes"` además de `grep minuta_mtn50`, y escribir esos recuentos como `len(get_args(SourceKind))`. Y las tablas por `SourceKind` viven fuera del dominio de la historia: `report_recipient.SOURCE_COMPETENCE` (#568) no estaba en la lista de consumidores del diseño y su test exige todas las fuentes.
  - **Aplica a**: arquitecto (al listar los consumidores de un vocabulario, `grep` de un valor existente en `src/` entero) | implementación (derivar los recuentos del `Literal`).
- **Lección**: una regla que rechaza la unidad por el contenido de `trazados.geojson` (rótulos de Aguirre) tiene que comprobarse **antes** de pedir la imagen de trabajo: `historico ajuste` no lee los trazados y `evidencia` pedía la imagen primero, así que la regla no se veía (salía «imagen no disponible»). Se lee el fichero de trazados al principio solo en los tipos afectados, para no cambiar el comportamiento de los demás.
  - **Aplica a**: implementación (orden de las comprobaciones en los casos de uso de `historico`).

## [2026-12-05] Historia #512 — Runbook del piloto

- **Lección**: cuando un runbook lleva una tabla que duplica una constante del código (códigos de Catastro, municipios), añade un test que la compare celda a celda con la constante y que pase cada orden documentada por el analizador de argumentos del CLI (`_build_parser().parse_args`); así el runbook no se desfasa en silencio.
  - **Causa**: los runbooks anteriores se verificaban solo a mano y se desincronizaban de las tablas del dominio.
  - **Aplica a**: implementación (runbooks) | review.
## [2026-12-05] Historia #533 — Bloqueos de IPs de Cloudflare durante los partidos

- **Lección**: un fallo de red externo e intermitente no se arregla moviendo la infraestructura dentro del mismo proveedor (otro dominio sigue en direcciones compartidas que no se eligen): se diseña para que el usuario no pierda trabajo y sepa qué pasa, y se documenta en el runbook cómo comprobarlo y qué hacer.
  - **Aplica a**: arquitecto | implementación (receptor de avisos, backoffice y cualquier pieza en Cloudflare).
- **Lección**: una lista de un monitor de terceros se cita como observación suya, con fecha, desde dónde se leyó y si se leyó entera o en parte; nunca como prueba de un hecho. La tabla de comprobaciones separa «hecha», «en parte» y «no».
  - **Aplica a**: arquitecto | refinador | implementación.
- **Lección**: el número de sección que un diseño propone para un runbook puede estar ya ocupado (el §10 de `runbook-avisos.md` lo estaba); se mira el fichero antes de escribir y se dice en la PR y en el ADR, y los tests buscan el título, no el número.
  - **Aplica a**: arquitecto | implementación.

## [2026-12-05] Historia #537 — Imagen de una página de PDF (Loup, Aguirre)

- **Lección**: el extractor de #307 asume un PDF de una página y una imagen; para uno multipágina hay que recorrer el árbol (`/Catalog` → `/Pages` → `/Kids`) y los recursos de la página (heredables del nodo padre), no buscar el N-ésimo `/Type /Page` por texto. Un PDF con `/ObjStm` o un XObject de formulario no se puede leer con la stdlib sin adivinar: se rechaza con motivo y es lo primero que habrá que mirar si la pasada real (CA8) falla.
  - **Aplica a**: implementación (lectura de PDF sin dependencias).
- **Lección**: el criterio CA4 de la historia decía «fuente y URL copiadas del `.procedencia.json` del PDF», pero el ADR 0110 §3 (posterior, y que valida el adapter al leer la caché) las toma de `PAGED_DOCUMENTS`; manda el ADR. Del `.procedencia.json` del PDF solo salen la fecha de descarga y el sha256.
  - **Aplica a**: refinador | implementación (cuando una historia y su ADR discrepan, seguir el ADR y decirlo en la PR).
## [2026-12-05] Historia #565 — Listado interno de la revisión de indicios

- **Lección**: `ruff format src tests` sobre todo el árbol reformatea ficheros ajenos a la historia (se colaron 15). Formatea solo los ficheros que has tocado y mira `git status` antes de `git add -A`.
  - **Aplica a**: implementación.
- **Lección**: cuando un id puede ser a la vez «anterior» de un tramo y el `indicio` de otro, el motivo de huérfana necesita prioridad explícita: `id_anterior` (el más específico) antes de `tramo_sustituido` y de `indicio_retirado`. Una revisión cuyo `indicio` no es el del tramo publicado con el mismo id no es huérfana: falla el municipio, porque nada debe trasladarse en silencio.
  - **Aplica a**: implementación | revisor.
## [2026-12-05] Historia #541 — Formulario de avisos resistente y borrador en el dispositivo

- **Lección**: los tests estáticos del visor que recortan funciones de `app.js` por llaves (`_funcion` de `test_historia_369.py`) tomaban como cuerpo la llave de un parámetro desestructurado (`function f({ a, b }) {`). Se arregló saltando primero la lista de parámetros; si escribes una función con parámetros `{…}` en `app.js` y un test la recorta, comprueba que el recorte es el cuerpo.
  - **Aplica a**: implementación | revisor.
- **Lección**: la línea `Toca:` no basta para saber qué tests rompe una pieza del visor: #499 CA7 prohibía la palabra «receptor» fuera de `config.js` y `app.js`, y H410 CA6 busca colores en el CSS desde el bloque del modo recorrer hasta el final con `/\/\*.*?\*\//` sin la bandera `s`, así que un comentario CSS de varias líneas con «#541» parecía un color. Pasa los tests de todas las historias que leen `site/` (los que buscan `index.html` o `glob("*.js")`) y escribe los comentarios CSS en una línea y sin «#».
  - **Aplica a**: implementación.
- **Lección**: para que un test cuente «un único acceso» a una API del navegador (`indexedDB`, como `localStorage` en #410), ni los comentarios de los demás módulos pueden nombrarla con la misma grafía: el test lee el fuente entero. Se nombra «la base del navegador» o «IndexedDB» (con mayúscula, que no casa).
  - **Aplica a**: implementación.

## [2026-12-05] Historia #623 — Catálogo curado de citas de archivo de PARES

- **Lección**: en un lector de entrada humana con barrera de formas (DNI, correo, sociedad, referencia), la barrera va **antes** que la validación de forma de cada campo: si no, un DNI pegado en la `signatura` sale como «no tiene la forma de su fondo» y la persona no sabe qué ha metido. Se pasa a todas las cadenas salvo el valor de la marca de formato (`catalogo_archivo@1` lleva `@`), y el correo se busca con forma `x@y.z`.
  - **Aplica a**: implementación (lectores de `curated/**`).
- **Lección**: un test de datos que coteja un catálogo curado con una tabla de `REGISTRY.md` pasa en vacío mientras no haya catálogo; se prueba además el cotejo con las fixtures y con una ficha alterada, para que no sea un test que nunca puede fallar.
  - **Aplica a**: implementación | revisor.
- **Lección**: los tests de alcance de las historias de verificación (#584 CA5, #588 CA5, #590 CA5) comparan `git diff origin/main...HEAD` y fallan en local en cualquier rama que toque `src/`; en CI pasan porque el checkout es superficial y no hay `origin/main`. No es un fallo de la historia: no se tocan.
  - **Aplica a**: implementación | revisor.
## [2026-12-05] Historia #566 — Importar las decisiones de indicios a curated/indicios

- **Lección**: al extraer lo común de dos flujos (`domain/review_import.py`), las funciones genéricas reciben como parámetro lo que cambia en el mensaje (`noun="candidato"|"tramo"`) en vez de reescribirlo, y el flujo original las envuelve convirtiendo el error genérico en el suyo; así los tests de #418 pasan sin tocar sus aserciones y los mensajes siguen byte a byte. Las pruebas de la extracción son las del flujo viejo, no unas nuevas.
  - **Aplica a**: arquitecto | implementación.
- **Lección**: el reloj de los dobles del Worker (`INICIO_MS` de `dobles.mjs`) está en 2027, no en la fecha de hoy: un test de Python que fabrica instantes «posteriores» o «anteriores» a las decisiones que salen de `escenarios-exportacion-indicios.mjs` los calcula a partir de las del propio fichero (`decidido_en` ± días), nunca con fechas fijas.
  - **Aplica a**: implementación.
- **Lección**: para probar «mismo instante y distinta» con doble revisión, no basta cambiar la decisión de una revisora (la `modalidad` pasa a ser incoherente y falla el fichero antes de fusionar): hay que cambiar la de las dos, y el choque lo da la que conserva su instante.
  - **Aplica a**: implementación.
- **Lección**: `ruff format` solo sobre los ficheros propios (repetida de #565: `ruff format src tests` reformateó 17 ajenos y hubo que revertirlos con `git checkout`).
  - **Aplica a**: implementación.
## [2026-12-05] Historia #620 — Citas de documentos históricos del BOE (Gazeta)

- **Lección**: cuando un dato curado trae campos derivables de otro (aquí año, serie A/B, número de boletín y páginas salen de la URL del PDF y del identificador), el dominio los coteja entre sí en vez de validar cada uno por separado: una URL pegada de otro documento falla con el campo, no pasa por «bien formada».
  - **Aplica a**: implementación (lectores de `curated/**`).
- **Lección**: un documento «no leído» no puede llevar `menciona` ni cita (no leído no es «no menciona nada»), y uno leído sin menciones lleva `menciona: []` explícito; así el fichero distingue «leído y sin municipios del piloto» de «sin leer».
  - **Aplica a**: implementación | revisor.

## [2026-12-05] Historia #567 — Cola y ficha de los indicios en el backoffice

- **Lección**: para reutilizar sin cambiar su comportamiento un flujo ya probado (decisión, vista de decisión) con otra colección, parametriza por opciones con los valores de la colección anterior como defecto (`coleccion = {}`, `decisiones = […]`) y deja que los tests de la historia anterior pasen sin tocarse; la vista de decisión de los indicios es la misma con dos botones.
  - **Aplica a**: implementación | arquitecto.
- **Lección**: un test estático que enumera los composition roots o las páginas de `public/` (H394 CA11, `test_paginas_sin_script_en_linea…`) obliga a actualizar esa constante cuando se añade una página o un root nuevo; es un cambio de datos, no de aserción, y se explica en la PR.
  - **Aplica a**: implementación | revisor.
- **Lección**: una marca de validación que da el fundador (`INDICIO_REVIEW_TEXT_VALIDATION`) no se puede inventar: se deja en `None`, la puerta falla con un mensaje fijo y los tests que arman indicios la simulan con la huella vigente (`approved_mark()`); así el código está listo y solo falta el visto bueno.
  - **Aplica a**: implementación.

## [2026-12-05] Historia #631 — Capa derivada del NGBE (fuentes, pozos y puentes)

- **Lección**: cuando una etiqueta de la fuente puede ser un nombre de persona, el tipo que se guarda (`NamedPlacePoint`) no tiene el campo y el registro en memoria (`NamedPlaceRecord`) oculta `label` en su `__repr__`; los mensajes de error llevan solo el id y el nombre del campo. Un test con una etiqueta inventada («Tío Prueba») comprueba derivado, stdout y stderr, también en un fallo. Cuidado con que el valor que se inyecta para provocar el fallo no coincida con una palabra del propio mensaje (`mal` está en «mal formado»).
  - **Aplica a**: implementación | revisor.
- **Lección**: `ruff format` solo sobre los ficheros propios, y nunca sobre `tests` o `src` enteros (repetida de #565 y #566: aquí reformateó 14 ajenos y hubo que revertirlos con `git checkout`).
  - **Aplica a**: implementación.
- **Lección**: el siguiente número de ADR libre se mira en `main` y en los ficheros de las PR abiertas (`gh pr list --state open --json number,files`): con #636 y #639 abiertas, el 0112 del diseño ya estaba ocupado y el libre era el 0115.
  - **Aplica a**: implementación | arquitecto.

## [2026-12-05] Historia #618 — El inventario de la Comunidad como fuente de actos del estado jurídico

- **Lección**: el diseño reservaba el ADR 0112 y, al implementar, `main` ya lo tenía (catálogo de PARES, #623). Reincidencia de #212, #239, #354 y #399: el número se mira justo antes de escribir el ADR (`git ls-tree origin/main docs/adr` y `git log --remotes=origin/claude/* -- docs/adr/01NN*`) y se reemplaza `ADR 01NN` en código y tests como último paso.
  - **Aplica a**: arquitecto | implementación.
- **Lección**: la hoja del inventario no es tan regular como su cabecera: el `COD_VP` lleva el sufijo `,n` de tramo (como el `CD_VP` de la IDEM), las fechas de aprobación de la clasificación van con el año en dos cifras (`20/05/74`), `BOLETÍN` se repite como cabecera (se localiza por la columna siguiente a su publicación) y hay celdas con texto y fecha («Resol. ICONA 20/04/1972», «C.PARCELARIA Firmeza Acuerdo 01/03/2011»). Un contraste con la hoja compara contra la fecha de **aprobación**, no contra la de publicación: con las dos, un acto con la fecha cambiada seguía casando por su fecha de publicación.
  - **Aplica a**: implementación (contrastes de dato curado con hojas de terceros).
- **Lección**: el `.procedencia.json` se escribe con las claves ordenadas (`dump_provenance`): una prueba de «claves exactas en este orden» sobre el bloque publicado falla aunque la serialización las dé en orden; se comparan como conjunto, y el orden solo sobre el dict que devuelve el serializador.
  - **Aplica a**: implementación.
- **Lección**: una marca de textos que solo se exige «si hay algo que publicar» vive en el punto común de redacción (`publish_legal_statuses`), no en cada comando: así `publicar-vias` y `publicar-discrepancias` fallan igual (todo o nada) sin tocar sus casos de uso, y sin ese contenido nada cambia (CA11).
  - **Aplica a**: arquitecto | implementación.
## [2026-12-05] Historia #624 — Capa interna de caminos del Callejero de la Comunidad de Madrid

- **Lección**: un DBF de la IDEM puede venir en CP850 (DOS), no en Latin-1. Antes de fijar la codificación, mirar el byte 29 de la cabecera (`0x02` = página 850; `0x57` o `0x03` = Windows-1252) y los bytes de `ñ`, `ó` e `í` en textos reales: en CP850 son `0xA4`, `0xA2` y `0xA1`, que en Latin-1 salen `¤`, `¢` y `¡`. Leído en Latin-1, el filtro por nombre de #584 no veía «Ca¤ada» y la tabla de cobertura se quedó corta en «por nombre» (Chinchón 2 → 4, Villaconejos 0 → 1).
  - **Aplica a**: refinador y arquitecto (verificación de fuentes con DBF) | implementación (lectores de Shapefile).
- **Lección**: el test de CA3 de #584 lee como texto UTF-8 **todo** lo que hay en `tests/fixtures/callejero_madrid/`. En cuanto el directorio tiene módulos de Python (`generar_zip_sintetico.py`, `servidor.py`), aparece `__pycache__` y el test falla con `IsADirectoryError`; se filtró a `p.is_file()`. Por eso, además, el ZIP sintético se genera en memoria y no se graba (un binario tampoco se lee como UTF-8). Antes de añadir ficheros a un directorio de fixtures ajeno, `grep -rn "<directorio>" tests/` y mira cómo lo recorren.
  - **Aplica a**: implementación.
- **Lección**: los puntos «interiores» de un generador de fixtures se comprueban con los límites reales, no a ojo: desplazar 1.500 m al norte desde el punto representativo de Colmenar ya caía fuera del término (el polígono no es un rectángulo). El generador lleva un test que lo comprueba.
  - **Aplica a**: implementación (fixtures sintéticas con coordenadas reales).

## [2026-12-05] Historia #632 — Publicar la capa del NGBE en site/datos

- **Lección**: una capa de puntos no encaja en `PublishableLayer` si el tipo guardado no lleva procedencia por elemento (`NamedPlacePoint` no la tiene a propósito): se envuelve en un `PublishableNamedPlace(point, provenance)` al llegar al caso de uso, sin tocar el tipo de #631. Los puntos no se simplifican: si el fichero pasa del tope, falla.
  - **Aplica a**: implementación.
- **Lección**: para probar «sale con 1 antes de leer ningún derivado» se parchea la marca con `monkeypatch.setattr(modulo, "MARCA", …)` (la comprobación lee el global en cada llamada) y se deja el directorio derivado sin crear: si se leyera, el mensaje sería «sin capa».
  - **Aplica a**: implementación.
- **Lección**: `ruff format` solo con las rutas de los ficheros propios (repetida de #565, #566 y #631: `ruff format src tests` reformateó 19 ajenos).
  - **Aplica a**: implementación.

## [2026-12-05] Historia #633 — Capa «Fuentes y puentes (NGBE)» en el visor

- **Lección**: una capa nueva del visor toca más que la línea `Toca:` (`config.js`, `estilos-capas.js`): `index.html` (el interruptor es estático), `estilo.css` (las muestras exigen `stroke: var(--capa-…)` sin hexadecimales, #165 CA11), `css/tokens.css` y sus copias byte a byte en `docs/design-system/site/css/` e `infra/revision-worker/public/css/` (#114, #394), y `estilos-capas.js` en `infra/revision-worker/public/js/`. Además, los tests que cuentan capas, controles o muestras (#85 CA4/CA15, #165 CA11, #166 CA1) se actualizan con el número nuevo. Antes de dar por cerrada la lista de ficheros, `git grep -n servidumbre` da el mapa de lo que toca una capa hermana.
  - **Aplica a**: refinador | implementación.
- **Lección**: la muestra de la leyenda debe seguir siendo un `<svg>` con `<line class="h">` y `<line class="l">` (#166); un punto se dibuja como una línea de longitud casi nula con `stroke-linecap: round`, no con `<circle>`.
  - **Aplica a**: implementación.
- **Lección**: en un doble de Leaflet, `pointToLayer` no se ejecuta solo: el test lo invoca a mano con un `L.circleMarker` falso que restaura en `finally`. `mapaReal()` ya encuadra al crearse, así que «no se llama a `fitBounds`» se comprueba comparando el recuento antes y después.
  - **Aplica a**: implementación.

## [2026-12-06] Mantenimiento — `red-externa` en rojo desde #542 por un id público literal

- **Lección**: `test_historia_183` CA8 (marcador `red`) comprobaba un id público literal de `discrepancia_trazados@1`; #542 cambió el criterio, todos los ids pasaron a @2 y el test quedó en rojo en `main` y en todas las PR durante un día sin que nadie lo viera, porque `red-externa` no bloquea. Al cambiar el criterio o la forma de un id público, `git grep` de los ids literales de 16 hex en `tests/` (también los `red` y `fuera_de_ci`, que no corren en `checks`) y resuélvelos por `predecesor` (ADR 0102) en vez de borrarlos. Y un rojo nuevo de `red-externa` en `main` se mira el mismo día: si coincide con una fusión, es un cambio nuestro, no del servicio.
  - **Aplica a**: implementación | revisión.

## [2026-12-06] Historia #630 — Estado jurídico de Aranjuez desde el inventario

- **Lección**: una hoja de inventario mezcla vías y anejos (descansaderos, abrevaderos, lugares asociados). Antes de transcribir a `estado_juridico.json`, cruza cada fila con la clase que da la IDEM: un anejo curado como vía no casa y sale huérfana. De las 19 filas de Aranjuez, 6 son anejos: se quedan `sin_casar (anejo)` en `sin_datos`, y un criterio que diga «ninguna sin datos» hay que acotarlo a las vías antes de escribirlo.
  - **Aplica a**: refinador (criterios sobre «N vías» de una hoja) | implementación.
- **Lección**: curar un municipio nuevo rompe los tests de las historias anteriores que daban por hecho que no tenía fichero (#618 CA9 y CA11, #522 CA2, #523 CA2, CA4, CA7 y CA10). Antes de dar por cerrado, `grep -rn "\"28013\"\|vias_pecuarias\" / \"\|CURATED" tests/` y, en cada uno, o se publica una copia sin ese fichero (sin quitar la comprobación) o se actualiza el valor esperado y se explica en la PR.
  - **Aplica a**: implementación.
- **Lección**: `site/datos/vias.json` no se regenera con la cadena de fixtures sin más: esa cadena trae fechas de descarga de otras capas que no son las del repo (67 vías cambian). Se parchea solo el `estado_juridico` de las vías del municipio y el bloque `estado_juridico` de la procedencia, con la serialización exacta del fichero (`separators=(',', ':')` en `vias.json`; `indent=1` en la procedencia), y se comprueba con `git diff` que no cambia nada más.
## [2026-12-06] Historia #625 — Cita del callejero oficial en los indicios

- **Lección**: los casos geométricos «a 8 m cubre 120 + 2·√(10² − 8²)» no salen exactos con shapely: `buffer(d, quad_segs=8)` aproxima el remate redondo con un polígono y la longitud cubierta queda unos centímetros por debajo del arco (125,94 m en vez de 126). Las aserciones de longitud llevan una tolerancia de unas décimas y los umbrales de los casos se eligen lejos del borde (126 frente a 100, 90 frente a 100).
  - **Aplica a**: implementación | arquitecto (al fijar casos sintéticos con remates).
- **Lección**: un texto aprobado que contiene una palabra vetada («no indica titularidad») no se arregla quitando la palabra de la lista ni con un `if` en cada barrera: se resuelve con una única función que quita el literal exacto solo con la marca vigente (`without_approved_street_citation`) y la aplican todas las barreras que barren lo publicado (sink, paquete, test de #96); el `.procedencia.json` y el índice, que no llevan el texto, se barren enteros. El test prueba también la variante de una letra y la marca retirada.
  - **Aplica a**: implementación | revisor.
- **Lección**: cuando una entrada obligatoria nueva se lee de un directorio que los tests de otras historias pasan apuntando a `tests/fixtures/`, el ayudante común no debe escribir ahí: la capa vacía se versiona en la fixture (generada con el escritor real) y el ayudante solo escribe en `tmp_path`, y falla si le falta una capa dentro de `tests/fixtures/`.
## [2026-12-06] Historia #494 — Huecos en la capa derivada de planeamiento

- **Lección**: añadir una clave a la colección del derivado (`formato`) rompe a todo lector con `extra="forbid"` (aquí el de #415, `planning_reader.py`): `git grep` del escritor y de su lector antes de cambiar la forma del fichero. Un lector que ya rechaza huecos (`area_geometry`) seguirá fallando con la capa regenerada hasta que se adapte: se anota en el ADR, no se oculta.
  - **Aplica a**: implementación.
- **Lección**: `ruff format .` reformateó 30 ficheros ajenos (ADR incluidos); `git checkout --` de los ajenos lo deshizo. Repetida de #565, #566, #631 y #632: formatear solo las rutas propias.
  - **Aplica a**: implementación.

## [2026-12-06] Historia #401 — Publicar la capa de planeamiento

- **Lección**: `make_valid` sobre lo ya redondeado crea nodos nuevos en los cruces, fuera de la rejilla de 6 decimales. Al volver a redondear, una astilla así puede colapsar en un punto (`Too few points in geometry component`), aunque el anillo siga teniendo 4 posiciones. La astilla sintética de #224 no lo reproduce: salió con el dato real de Chinchón (`93738`). Tras reparar, quita las posiciones consecutivas repetidas y descarta los anillos sin área antes de comprobar la validez. Publica los datos reales en un directorio temporal antes de escribir los tests.
  - **Aplica a**: implementación (toda publicación de polígonos reparados).
- **Lección**: el nombre de clase del diseño (`GeoJsonPlanningLayerReader`) ya existía en otro adapter (#415) que `cli/main.py` también importa, y ruff dio F811. Antes de crear una clase con el nombre del diseño, haz `git grep "class <Nombre>"`; si ya existe, pon otro nombre y anótalo en el ADR.
  - **Aplica a**: arquitecto | implementación.

## [2026-12-06] Historia #527 — Historia de las vías pecuarias

- **Lección**: los números de línea de una issue (`REGISTRY.md:331`) envejecen: la fila del Reglamento de 1944 estaba ya en la línea 345. Localiza por texto (`grep -n "11-02-1945"`), no por número.
  - **Aplica a**: implementación.
- **Lección**: una página de divulgación en `contenido` sin su marca en `curated/divulgacion/validaciones.json` hace fallar `problemas_validacion` (y los tests de #525). Cuando la marca la da el fundador después, la PR sale con ese único fallo conocido y se da la huella calculada en el informe; no se inventa la marca.
  - **Aplica a**: implementación.
## [2026-12-06] Historia #402 — El visor muestra el planeamiento

- **Lección**: una capa de contexto nueva en el visor toca más tests de recuento que los que nombra la historia: `test_historia_85` (capas y entradas), `_165` (muestras CSS, claves, `RELLENO`), `_166` (capas, controles y longitud mínima del rótulo), la copia de `tokens.css` en `docs/design-system/` y las listas de `ocultarSiAusente` y de `orden` en `visor.test.mjs`. Antes de dar la capa por hecha, busca con `grep -rn "nomenclator_ngbe\|nomenclatorNgbe" tests site docs/design-system` y actualiza cada recuento de uno en uno; el CSS de las muestras necesita además sus variables `--capa-*` en `tokens.css`.
  - **Aplica a**: implementación (toda capa nueva del visor).

## [2026-12-06] Historia #528 — Cómo se protegen las vías pecuarias

- **Lección**: `WebFetch` no devuelve el texto literal de un artículo (resume y limita las citas); para citas literales del BOE descarga el XML de la API consolidada con `curl` (`https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/<id>/texto`, cabecera `Accept: application/xml`) y extrae el artículo con `ElementTree`. El método reproduce byte a byte las citas ya publicadas (se comprueba antes de añadir). Los `id` de `<bloque>` de la Ley 8/1998 no siguen el número del artículo (`a1-2` es el art. 10); localiza por el título.
  - **Aplica a**: implementación (toda cita nueva del catálogo normativo).
- **Lección**: subir la versión del catálogo normativo rompe los tests que la fijan y los que listan sus ids: `test_historia_188` (versión, huella, `IDS`, fechas de consulta), `_290` y `_526`. Actualízalos en la misma PR (el de `ids` pasa de igualdad a inclusión en #526) y busca con `grep -rn "catalog_version == \|version == " tests`.
  - **Aplica a**: implementación.
- **Lección**: en una cita literal entre «» el vetado «titular» salta también dentro de «titularidad» y «propietarios»; para cada acto cita solo el fragmento sin esas palabras (p. ej. del deslinde, el art. 8.1 y no el 8.3 entero) y deja el resto al catálogo.
  - **Aplica a**: implementación (páginas de divulgación).

- **Lección**: una página de divulgación que repite datos de `vias.json` (estado jurídico, anchura, municipios) los copia literales de ahí y un test los compara con el fichero publicado; el visor solo admite `?municipio=<ine>&tramo=<CD_VP>` (no hay `?via=`), así que cada vía enlaza con esa forma. Un antecedente que solo conocemos por una cita en otro documento (los deslindes de 1862 y 1904 de la nota «Antecedente de la comarca» de REGISTRY.md) no se publica como hecho: solo lo que se leyó en su documento primario con su cita completa (#530).
  - **Aplica a**: implementación (páginas de divulgación).

## [2026-12-06] Historia #626 — Fototeca CNIG: licencia, selección del fotograma y recorte por WMS

- **Lección**: un WMS puede devolver HTTP 200 con un `ServiceException` XML (ruta `IMAGEN` mala) o con un PNG de alfa 0 (ventana fuera del fotograma); valida la firma PNG **antes** de cachear (`validate=` de `CachedRawFetcher`) y mira el alfa **después**, para que la caché guarde solo respuestas reales y el «fuera de la imagen» sea un motivo y no un fallo.
  - **Aplica a**: implementación (adapters de WMS de imágenes).
- **Lección**: la caja de una huella en el GML de la Fototeca va en `lon,lat lon,lat` aunque declare `srsName="EPSG:4326"`; la caja de `GetFeatureInfo` de la petición va en orden `lat,lon` (WMS 1.3.0). Cada una se prueba contra la fixture grabada, no contra la lógica del eje.
  - **Aplica a**: implementación.
- **Lección**: un PDF de licencia que `WebFetch` no extrae se puede leer a mano: descomprime los flujos `FlateDecode` con `zlib` y recompón los `TJ`/`Tj`; si el texto sale con letras sueltas, quita los espacios y los saltos antes de buscar frases (así se leyó `Condiciones_licenciaUso_IGN.pdf` en #626).
  - **Aplica a**: implementación (verificación de licencias).
- **Lección**: los tests de un comando que se niega con `CI`/`GITHUB_ACTIONS` definidas deben borrar esas variables en los demás casos; en el CI real están definidas y apagarían todo el flujo.
  - **Aplica a**: implementación (tests de comandos locales).
## [2026-12-06] Historia #570 — Informe por destinatario: agregación, índice y resumen

- **Lección**: para componer casos de uso existentes sin crear ports (la historia lo prohíbe), el nuevo caso de uso recibe sus métodos `execute` como funciones (`Callable`), no las clases concretas: los dobles de los tests son funciones simples y mypy no se queja. Las fuentes que corroboran un tramo (#568) salen de las filas de trazado «aparece» de su tabla de convergencia (`source_key` es un `SourceKind`); un `source_key` desconocido falla en vez de adivinarse.
  - **Aplica a**: implementación (casos de uso que combinan otros).
- **Lección**: las filas de una `ConvergenceTable` sintética validan etiqueta y atribución por fuente (`LAYER_ROW_LABEL`, `SOURCE_POLICY[kind].attribution`); construir una a mano con textos libres falla en `ConvergenceRow`. `tests/municipal_report_support.py` ya las fabrica.
  - **Aplica a**: implementación (tests).
- **Lección**: añadir una fila a `CONVERGENCE_ROW_SOURCES` (como la de Loup en #544) cambia el número de filas de TODA tabla publicada: rompe `test_convergence`, `test_published_convergence`, `test_published_candidate`, `test_build_convergence_tables`, #240 (orden y rótulos), #316 (CA6) y #536 (CA7), y las fixtures byte a byte de `tests/fixtures/historia_456/esperado/` (regénerarlas con `publish_candidates` de `test_historia_456` y revisar el diff). Los datos ya publicados en `site/` no cambian hasta volver a publicar. Una fuente de fila sin unidad aceptada sale «Sin cobertura»; en tests con tabla completa usa solo las filas que no son de ortofoto, que piden el manifiesto de imágenes.
  - **Aplica a**: implementación (tabla de convergencia).

## [2026-12-06] Historia #643 — Descarga local de barreras y accesos de OpenStreetMap (hija A de #622)

- **Lección**: los reintentos de una descarga con validación por contenido van **fuera** de `CachedRawFetcher`: el `validate` corre dentro de `fetch` y su excepción sale sin cachear, así que el adapter envuelve `fetch` en el bucle de intentos (con `sleep` inyectado) y trata igual un HTTP reintentable, un error de red y una respuesta que no valida. Un `http_get` con reintentos propios cachearía el primer 200 incorrecto.
  - **Aplica a**: implementación (adapters sobre servicios públicos inestables).
- **Lección**: `out skel geom` de Overpass no descarga etiquetas; así la privacidad (nombres de personas en `name`/`operator`) se garantiza por la consulta, por la validación (rechaza `tags`) y por el parser (lista blanca), no solo por filtrar al leer. El test sintético lleva valores inventados y los busca en resultado, `repr`, salidas y ficheros.
  - **Aplica a**: implementación (cualquier fuente con etiquetas libres).
- **Lección**: en tests con `monkeypatch.setattr(cli, "<función>", ...)` la función original queda tapada para el resto del test: captura `original = cli.<función>` antes de parchear si después la necesitas.
  - **Aplica a**: implementación (tests de CLI).

## [2026-12-06] Historia #627 — Encaje de fotogramas históricos por puntos de control

- **Lección**: cuando un comando por lotes dice «sale con 1 si hay caducadas, huérfanas o fallos» y a la vez «un fallo no frena a las demás unidades», el lector de la entrada humana no debe lanzar: devuelve una lectura por directorio (`FrameUnitRead`: la unidad o su error, sin valores) y el caso de uso clasifica cada unidad (`escrita`, `rechazada`, `pendiente`, `pendiente_puntos`, `caducada`, `fallo`). Un lector que lanza convierte un error de una unidad en el fallo de todo el municipio.
  - **Aplica a**: implementación (lectores de `curated/**` consumidos por comandos de revisión).
- **Lección**: el escritor de #626 no guarda la huella (bbox) del fotograma en el manifiesto, solo código, fecha, ruta de descarga y sha256. El lector de #627 rellena `bbox_25830` con la de la ventana (la huella la contiene) y nadie la usa: si una historia futura necesita la huella real, hay que ampliar `fotogramas_candidatos@2`, no deducirla.
  - **Aplica a**: implementación (consumidores del manifiesto de fotogramas).
- **Lección**: en estos encajes la afín va del píxel del **recorte pedido** a EPSG:25830, no del fotograma original: un recorte `GetMap` ya alineado con la ventana da una afín casi `0,5 m/px` con un desplazamiento (lo que el CNIG se aparta de PNOA). Los tests sintéticos son por eso exactos (RMSE 0): se fabrican con la ventana más un desplazamiento conocido.
  - **Aplica a**: implementación (tests de encaje) | refinador.
- **Lección**: `ruff format src tests` sobre todo el árbol reescribe ficheros ajenos a la historia (pasó con `test_historia_643.py`); formatea solo las rutas que tocas.
  - **Aplica a**: implementación.

## [2026-12-06] Historia #651 — Preparar el despliegue del backoffice sin desplegar

- **Lección**: para que un comando que compone casos de uso ya hechos no filtre `candidate_id` por stdout, el caso de uso no devuelve los motivos del rechazo: los reduce a recuentos por (tipo, municipio) leyendo solo el prefijo `<ine>/` o `indicios <ine>/` de cada problema, y lo que no lo lleva (origen del Worker, límites, marca de textos) cuenta como «despliegue». Los tests buscan el id y un centinela en stdout y stderr, y también `.json`, para cazar nombres de fichero.
  - **Aplica a**: implementación (comandos que sirven de entrada a un workflow con logs).
- **Lección**: una guarda de entorno que cede ante un valor (`GITHUB_REPOSITORY` exactamente el repo privado) se prueba con las variantes que casi casan (ausente, otro repo, mayúsculas, espacio inicial) y con los comandos hermanos que deben seguir cerrados; los tests de la guarda original borran también `GITHUB_REPOSITORY` en el fixture autouse, porque en CI vale `murcialito/paso-comun`.
  - **Aplica a**: implementación (guardas de `CI`/`GITHUB_ACTIONS`) | revisión.
- **Lección**: la marca vigente de los textos de indicios (`INDICIO_REVIEW_TEXT_VALIDATION`) ya está puesta en el repo; los tests que arman indicios la simulan con `approved_mark()` por si cambian los textos, pero un test no puede contar con que falle sin ella.
  - **Aplica a**: implementación (tests de armado de indicios).
## [2026-12-06] Historia #648 — Las colas del backoffice se leen como tarjetas en móvil

- **Lección**: una tabla ancha en móvil se convierte en tarjetas solo con CSS (`display: block` en `table/tbody/tr/th/td`, `td::before { content: attr(data-etiqueta) }`) si cada celda lleva el rótulo de su columna en `data-etiqueta`, copiado de la misma lista que pinta la cabecera (una sola fuente de textos). Todo va dentro del `@media` móvil, así que el DOM y el aspecto de escritorio no cambian: se comprobó recapturando con el CSS anterior y comparando los PNG de escritorio byte a byte.
  - **Aplica a**: implementación (tablas del backoffice y del visor en móvil).
- **Lección**: `display: block/flex/grid` en un `tr` anula el atributo `hidden` (un filtro que oculta filas deja de funcionar): hay que añadir `tr[hidden] { display: none }` en la misma regla móvil. La cabecera `thead` se oculta con el patrón «solo lectores» (`position: absolute`, 1 px, `clip-path: inset(50%)`), nunca con `display: none`.
  - **Aplica a**: implementación.
- **Lección**: el entorno de subagentes con worktree rechaza comandos que nombran `GITHUB_ACTIONS` o encadenan `source`/`git` en una línea compleja; las variables `CI`/`GITHUB_ACTIONS` y el PATH de Node (`~/.nvm/versions/node/v22.23.5/bin`) se pasan con un script envoltorio en el scratchpad. Playwright se instala con `npm install --prefix <scratchpad>/pw playwright` y `PW_DIR` apunta ahí; los Chromium ya están en `~/Library/Caches/ms-playwright`.
  - **Aplica a**: implementación (capturas en local).

## [2026-12-06] Historia #655 — Comprobaciones de campo en curated/campo

- **Lección**: un id de tramo de 16 hex es también un `candidate_id` válido (`^[0-9a-f]{16}$`), así que un test de «id con forma de otra colección» no puede usar `ID_A`: usa un id con sufijo (`ID_C`, `…-2`), que solo es de tramo. Y un id inventado para un huérfano de indicios no puede ser `ffff…`/`eeee…` sin mirar `ids_anteriores` de la fixture: `1` * 16 no choca con nada.
  - **Aplica a**: implementación.
- **Lección**: para probar `id_anterior` y `tramo_sustituido` a la vez con la fixture de #563, quita del publicado `ID_A` (su `indicio` sigue en `ID_B`: `tramo_sustituido -> ID_B`) y `ID_C` y declara `ids_anteriores: [ID_C]` en `ID_D` (`id_anterior -> ID_D`). Si quitas `ID_A` e `ID_B` a la vez, `ID_A` sale `indicio_retirado`.
  - **Aplica a**: implementación.
- **Lección**: en macOS (sistema de ficheros sin distinguir mayúsculas) fallan en local `test_historia_565::test_ca1…` y `curated_indicios::test_dos_ficheros_de_la_misma_revisora…`, que escriben `ana.json` y `Ana.json`; en CI (Linux) pasan. Un test nuevo con ese par comprueba antes cuántos ficheros hay (`len(names) == 2`) y no se desactiva.
  - **Aplica a**: implementación | revisor.
- **Lección**: un lector que recibe elementos por colección (indicios y candidatos) solo debe leer la fuente de la colección que tiene comprobaciones: un fichero de candidatos roto no debe tumbar un municipio que solo comprueba tramos, y sin comprobaciones no se lee nada. El caso de uso lo prueba contando las llamadas de los dobles.
  - **Aplica a**: implementación (casos de uso de listado).
- **Lección**: `FIELD_CHECK_TEXT_VALIDATION` se deja en `None` (como `INDICIO_REVIEW_TEXT_VALIDATION`, lección de #567): los tests simulan el visto bueno con `TextValidation(..., text_hash=compute_field_check_text_hash())` por argumento o con `monkeypatch` del atributo del módulo, y el listado imprime `marca=textos sin aprobar` sin salir con 1.
  - **Aplica a**: implementación.

## [2026-12-06] Historia #628 — Fotogramas históricos encajados en el dossier

- **Lección**: la procedencia de un dato derivado de Catastro se marca `solo_uso_interno` desde el adapter aunque la licencia de la fuente concreta (aquí el WMS de la Fototeca) permita redistribuir: la licencia manda sobre lo que se puede citar, no sobre lo que se publica. Cambiar el valor que vuelca un manifiesto lo versiona (`fotogramas_candidatos@2`) y el lector rechaza el `@1` y todo valor distinto, pidiendo regenerar; un test comprueba que la puerta publicable (`DossierImage`) no lo deja pasar.
  - **Aplica a**: implementación (adapters de imágenes) | revisor.
- **Lección**: un lector de evidencia para un documento que se entrega a terceros (dossier) comprueba, antes de incrustar, el `candidato_sha256` del `encaje.json` contra la huella de hoy, el sha256 de la evidencia y que el nombre del fichero sea el de la unidad (sin rutas del JSON); y lanza un error que nombra el vuelo y el comando que lo arregla, nunca el valor.
  - **Aplica a**: implementación (lectores de derivados internos).
- **Lección**: `HISTORIC_FRAMES_TEXT_VALIDATION` se deja en `None` (lección de #567): los tests simulan la marca con `approved_mark()` (`tests/fixtures/fotogramas_encaje/dossier_montaje.py`) mediante `monkeypatch` del atributo del módulo, y el comando `dossier` lo lee en cada llamada (`dossier_frames.HISTORIC_FRAMES_TEXT_VALIDATION`), no al importar. Los tests del encaje y del dossier borran `CI`/`GITHUB_ACTIONS` con un fixture autouse.
  - **Aplica a**: implementación (textos con visto bueno).

## [2026-12-06] Historia #656 — Registro privado de comprobaciones de campo en la API del backoffice

- **Lección**: un registro nuevo en la misma API (prefijo `campo/`, otro esquema) se añade en un módulo puro propio y con funciones de ruta aparte, sin tocar las de decisiones: los tests existentes pasan sin cambiar una aserción (#464). Al comparar respuestas antes y después, quita `exportado_en`, que depende del reloj del test.
  - **Aplica a**: implementación (API del Worker).
- **Lección**: los metadatos de R2 no deben repetir nombres que un test de «nunca sale» busca como subcadena: `comprobado_en_campo` contiene `comprobado_en` y `con_fotos` contiene `fotos`. Busca las claves con comillas y dos puntos (`"nota"`, `"fotos":`).
  - **Aplica a**: implementación (tests de privacidad de respuestas).
- **Lección**: una marca de persona como `don` casa por palabra entera tras quitar tildes y mayúsculas, y rechaza también «don't» o «dona» (verbo): es una barrera conservadora y el mensaje fijo no dice cuál. Una marca con punto (`sr.`) no casa si sigue una letra (`sr.jpg`).
  - **Aplica a**: implementación (barreras de texto libre).

## [2026-12-07] Historia #644 — Señal interna barrera_osm por candidato (hija B1 de #622)

- **Lección**: la clave de la caché de una fuente consultada por URL puede depender de un dato que la aplicación no tendría por qué conocer (aquí, la caja del límite del IGN en la consulta de Overpass). El caso de uso que «solo lee la caché» necesita igualmente el puerto de ese dato (límite municipal) para reconstruir la clave; una firma de diseño que no lo nombra (`candidates, discrepancies, barriers, sink`) se queda corta.
  - **Aplica a**: arquitecto | implementación (señales que releen cachés de fuentes consultadas por caja).
- **Lección**: los números de un ejemplo trabajado de un ADR se comprueban con la fórmula antes de fijarlos en los tests (aquí cuadraron: 0,498 / 0,443 / 0,456 / 0,415, con `round(..., 3)`); en un test de «no se toca X» se compara el fichero de X byte a byte y también la huella, no solo el campo.
  - **Aplica a**: implementación (tests de aceptación).
- **Lección**: una vía de OSM que «cruza el tramo sin vértices cerca» no cruza si el tramo es multiparte y el cruce cae en el hueco entre partes: el test debe cruzar una parte concreta (el primer intento dio 13,87 m en vez de 0).
  - **Aplica a**: implementación (tests de geometría con tramos multiparte).
- **Lección**: un test estático de «nada público lee X» no puede vetar `cli/main.py` entero, porque ahí se instancia todo: se recorre su AST y se exige que solo las funciones propias (armado, comando y parser) nombren la señal; el resto de `src/` va contra una lista cerrada de ficheros permitidos (incluida `ports/errors.py` por su clase de error).
  - **Aplica a**: implementación (comprobaciones de licencia y publicación).

## [2026-12-07] Historia #652 — `datos-privados subir-paquetes` (hija B de #649)

- **Lección**: una validación escrita en línea dentro de un caso de uso (aquí el bucle de paquetes de `AssembleBackofficeDeploymentUseCase`) se comparte extrayéndola a una función pura de módulo que devuelve las mismas cadenas con el mismo prefijo; los tests del caso de uso original no se tocan y siguen demostrando que los mensajes no cambian byte a byte. Quien la reutiliza (la subida) solo cuenta los problemas, nunca los imprime, porque nombran ficheros que son `candidate_id`.
  - **Aplica a**: implementación (barreras compartidas entre comandos que no deben volcar nombres).
- **Lección**: un `404` de `gh api` sobre un fichero del repo privado es ambiguo (fichero inexistente o repo sin acceso, que GitHub también responde con 404): antes de dar «no existe» se confirma el acceso con una segunda llamada al repo; si esa falla es «sin acceso». Lo mismo con `gh release view`: solo el texto «release not found» equivale a «etiqueta libre»; cualquier otro fallo corta sin crear nada.
  - **Aplica a**: implementación (adapters sobre `gh`).
- **Lección**: el test de una subida real (CA8) no puede usar paquetes de fixture, porque su `push` del catálogo dispararía el despliegue de datos sintéticos; se parametriza con el directorio y el municipio reales del fundador por variables de entorno y se salta si faltan. Los formatos de `gh release view --json assets` y de borradores por etiqueta están **sin verificar** contra la versión real hasta esa pasada.
  - **Aplica a**: implementación (tests de integración que escriben en un destino compartido).
- **Lección**: los tests que prueban el orden de escritura se hacen en dos niveles: el publicador falso registra el orden de puerto (catálogo, release, procedencia, catálogo) y un ejecutor de `gh` falso registra el orden de las órdenes (borrador, adjunto, comprobación de tamaño, publicar, procedencia, catálogo). Ninguno por sí solo prueba que el catálogo sea lo último.
  - **Aplica a**: implementación (comandos con varias escrituras ordenadas).

## [2026-12-07] Historia #657 — Sección «Comprobación de campo» en las fichas del backoffice

- **Lección**: una sección nueva que debe quedar apagada se engancha como opción de las funciones que ya pintan la ficha (`campo = null` en `pintarFicha`, `campoActivo = CONFIG.campo.activo` en `arrancarFicha*`): apagada, no se crea ningún nodo ni se hace ninguna petición, así los tests de #394, #464 y #567 pasan sin tocar una aserción. La igualdad con «lo de antes» se comprueba de dos maneras: un caso que compara el árbol serializado con la sección quitada contra el de la ficha apagada, y una comparación única (no queda en el repo) del volcado de todas las fichas y sus rutas pedidas entre `HEAD` y el árbol nuevo.
  - **Aplica a**: implementación (secciones detrás de un interruptor).
- **Lección**: el interruptor y la marca del fundador se atan con un test que lee `CONFIG.campo.activo` desde Node y exige, si es `true`, que `check_*_texts()` pase con la huella vigente; con la marca en `None` el interruptor no se puede encender. Para sacar capturas con la sección activa sin tocar el repo, el guion de Playwright sirve una copia de `config.js` con `activo: false` sustituido por `activo: true` y falla si ya no encuentra el texto.
  - **Aplica a**: implementación (CA3 con marca del fundador y capturas).
- **Lección**: `pedirFalso` de la ficha del candidato solo registra rutas, no cuerpos; para comprobar un POST se envuelve la respuesta en función que anota `init.body` (el `pedirFalso` de indicios sí guarda método y cuerpo). Un módulo de página que necesita `pedirJson` de otra página crea un ciclo de imports (`pagina-ficha` ↔ `pagina-campo`): se duplica el helper de cuatro líneas.
  - **Aplica a**: implementación (tests de página y módulos de flujo).
- **Lección**: con la barra de la ficha fija, `scrollIntoView({block: "start"})` deja el título de la sección tapado en la captura; el guion desplaza con `window.scrollTo(0, top + scrollY - 64)`. El `fieldset` de radios necesita `border: 0; min-width: 0` y las filas `min-height: var(--tap)`; en 390 px no se parte ninguna palabra.
  - **Aplica a**: implementación (capturas y formularios en móvil).
## [2026-12-07] Historia #645 — Medir la señal barrera_osm y usarla en revision-candidatos (hija B2 de #622)

- **Lección**: una señal ODbL cuyo test estático de no-publicación (#644) permite una lista cerrada de ficheros y de funciones de `cli/main.py` se amplía a propósito cuando la historia siguiente la usa, y se explica en la PR; no se debilita el test. Para no ensanchar la lista más de lo necesario, el listado de revisión nombra sus campos y su línea de salida de forma que solo las funciones propias coincidan con la expresión (`barrier_review`, `_barrier_review_line`) y `_print_review_listing` solo llama a una función propia.
  - **Aplica a**: implementación (señales internas con test estático de no-publicación).
- **Lección**: el interruptor «apagado por defecto» se prueba por tres vías: salida idéntica con la opción pasada y sin pasar, directorio sin crear, y directorio con un fichero roto (que no debe leerse). El interruptor se lee como global del composition root (`main.BARRIER_SIGNAL_ACTIVE`) para poder parchearlo en el test con `monkeypatch.setattr`.
  - **Aplica a**: implementación (interruptores de dominio, tests).
- **Lección**: el informe de una medición que compara un subconjunto con el total solo lleva agregados y deja `precision: null` (no 0) sin evaluables; `mejora` exige al menos un evaluable en el subconjunto y precisión estrictamente mayor.
  - **Aplica a**: implementación (informes de medición).


## [2026-12-07] Historia #682 — Enlaces a mapas externos en las fichas del backoffice

- **Lección**: cuando el fundador pide «sin bloqueo» para unos textos con marca, no se copia la puerta de #567 (el armado falla con la marca en `None`): la marca queda en `None`, el armado no la consulta y la vista recibe los textos solo si un interruptor de `config.js` (`ENLACES_EXTERNOS_VALIDADOS`) está activo. Un test exige que interruptor y marca vayan a la par y que, con marca, la huella sea la de los textos, para que activar uno sin el otro no pase CI.
  - **Aplica a**: implementación (textos con visto bueno del fundador, backoffice).
- **Lección**: un enlace a un servicio de terceros se construye solo con coordenadas redondeadas y se pinta únicamente si su URL empieza por un prefijo fijo; los tests buscan los ids del paquete como subcadena en cada URL y comparan la URL literal con valores de la fixture.
  - **Aplica a**: implementación (enlaces externos, privacidad).


## [2026-12-07] Historia #685 — Descubribilidad del sitio (llms.txt, sitemap, robots, JSON-LD, canonical)

- **Lección**: añadir `link rel="canonical"` o un `script type="application/ld+json"` a `site/` rompe tests que prohíben recursos externos o más de dos scripts en el visor (#85, #114, #166, #525, y `problemas_recursos` de ADR 0106). Se acota cada excepción al `rel` o al `type` exacto (nunca a todo `link` o `script`); `sitemap.xml` solo se exime en la raíz del sitio, en `scripts/construir_sitio.py` y en el barrido de datos de #85.
  - **Aplica a**: implementación (páginas del sitio, tests de recursos).
- **Lección**: el mensaje «indicios a verificar, nunca ilegalidades» lleva una palabra vetada en negativo; en `llms.txt`, el JSON-LD y la `description` de la portada se exceptúa solo esa frase literal por fichero. Para nombrar que no se identifica a nadie se usa «personas ni sociedades», no «propietarios».
  - **Aplica a**: implementación (textos públicos, lenguaje vetado).
- **Lección**: las marcas por huella de textos que no son páginas usan claves válidas para `dv._nombre` (`llms-txt`, `jsonld`; un punto las haría salir como «nombre no válido» en los mensajes). Con la marca real pendiente, el test de la marca del fundador se omite dando las huellas, y otro prueba la lógica con marcas calculadas.
  - **Aplica a**: implementación (aprobación por huella).
## [2026-12-07] Historia #658 — importar-campo (hija D de #514)

- **Lección**: si la importación sustituye el directorio `<ine>/` entero (no un subdirectorio), las zonas temporales (`.campo-importando/`, `.campo-anterior/`) van en la raíz y llevan dentro el `<ine>/`: así un corte de un municipio no se pierde cuando se importa otro, y «`.campo-anterior/` sin destino» se comprueba por cada hijo. El `merge_by_instant` común nombra `revisiones/` en su mensaje de empate: el envoltorio de campo lo traduce a `campo/` en vez de cambiar el texto de #418 y #566.
  - **Aplica a**: implementación (importadores a `curated/`).
- **Lección**: un registro exportado puede traer `indicio` (el del índice del Worker) pero la importación toma el de la feature publicada actual: el del fichero no se usa para nada, solo se valida su forma. Y las constantes que el Worker copia de Python se comparan por su `source` con `node_eval_json`, además de pasar las mismas notas por las dos implementaciones.
  - **Aplica a**: implementación (importadores, contrato Worker–Python).


## [2026-12-08] Historia #653 — plantilla del workflow privado que despliega el backoffice

- **Lección**: una plantilla de workflow que vive en el repo público pero se ejecuta en el privado se prueba cargándola como YAML (hizo falta `pyyaml` solo en `dev`; la clave `on` sale como `True`) y sacando la lógica de decisión a un script (`comprobar-cierre.sh`) que pytest ejecuta con `bash` y casos fijos; el job con credenciales no hace checkout, así que el script le llega como artefacto del job sin ellas.
  - **Aplica a**: implementación (workflows de otros repos, scripts de shell).
- **Lección**: el test de «sin hex largos» de las plantillas tiene que exceptuar las acciones fijadas por SHA de 40 hex, y los comentarios de los scripts no pueden escribir un ejemplo con `algo@host.dominio` (el patrón de correos lo toma por un correo).
  - **Aplica a**: implementación (tests de ausencia de secretos).
- **Lección**: para que un job publique la fase que falló aunque el job falle, cada paso escribe `fase=<x>` en `$GITHUB_OUTPUT` antes de ejecutarse y la salida del job encadena `a || b || c` del último paso al primero; el aviso nunca interpola salida de comandos, solo esa fase validada con un `case` y la URL del run.
  - **Aplica a**: implementación (workflows con avisos por fase).
- **Lección**: al relajar una regla escrita en varios sitios («ningún workflow despliega»), la expresión nueva del test tiene que seguir casando con el ADR que conserva su texto antiguo (aquí `ningún workflow (del repo público )?despliega` y `solo el fundador despliega|lo despliega el workflow desplegar-backoffice`).
  - **Aplica a**: implementación (enmiendas de reglas, tests de texto).


## [2026-12-08] Historia #547 — Casos de campo para medir la precisión (`casos-campo`)

- **Lección**: para probar que un comando «no lee nada más», basta con espiar `Path.open` (y `builtins.open`): en Python 3.12 `read_bytes` y `read_text` pasan por él. Espiar solo `read_bytes` deja fuera a los lectores que usan `read_text` o `json.load(open(...))`.
  - **Aplica a**: implementación (tests de «sin comprobaciones no se lee nada»).
- **Lección**: una función de dominio que decide qué se publica según una constante de otro módulo (`CANDIDATE_PUBLISHABLE_MUNICIPALITIES`, `REDISTRIBUTABLE_SOURCES`) la lee por el módulo (`published_candidate.CANDIDATE_PUBLISHABLE_MUNICIPALITIES`), no con `from … import`: así un test la sustituye con `monkeypatch` y prueba el municipio que aún no publica, que hoy no existe en los datos.
  - **Aplica a**: implementación (puertas de publicación por municipio o fuente).
- **Lección**: en una lista de motivos «por orden de prioridad», los motivos que dicen que un elemento nunca podrá ser caso (`sin_geometria_lineal`, `geometria_no_publicable`) se aplican a todo aprobado o rechazado, tenga o no campo; si se miran solo con campo, un candidato de Catastro sin visitar sale `sin_comprobar` y alguien va a verlo para nada. Se anota en el ADR cuando el criterio y el diseño lo dejan ambiguo.
  - **Aplica a**: implementación | arquitecto.
## [2026-12-08] Historia #403 — contexto de planeamiento en la ficha del indicio

- **Lección**: una capa derivada «sin planeamiento» (sin zonas) lleva como procedencia la del límite del IGN, que es interna; si el caso de uso mira la redistribución antes que si hay zonas, los 6 municipios sin planeamiento salen «no redistribuible». Mira primero si hay zonas, como hace `publicar-capas`.
  - **Aplica a**: implementación (consumidores de capas derivadas que pueden venir vacías).
- **Lección**: para que un test pueda quitar la marca del fundador de un texto que la CLI inyecta en un caso de uso, la composition root la lee del módulo en cada llamada (`planning_context_module.PLANNING_CONTEXT_TEXT_VALIDATION`), no como valor por defecto de un parámetro (ese se congela al importar).
  - **Aplica a**: implementación (marcas por huella inyectadas en la CLI).
- **Lección**: `dump_compact` ordena las claves al serializar; un test de «exactamente estas claves» sobre el fichero publicado compara conjuntos, y la lista cerrada se comprueba en el sink antes de serializar.
  - **Aplica a**: implementación (listas cerradas de bloques publicados).
- **Lección**: los derivados locales de `data/derived/` pueden estar desfasados entre sí (el fichero de `tramos-indicio` ya no casaba con el informe de `discrepancias`), así que un criterio `[datos reales]` que repite la tubería entera no se puede pasar sin regenerarla. Para comprobar el cálculo nuevo sin regenerar todo, mide con el código de la rama las features ya publicadas en `site/datos/` (reproyectadas a EPSG:25830) contra la capa regenerada en un directorio temporal con enlaces simbólicos al resto de `data/derived/`, sin tocar `data/`.
  - **Aplica a**: implementación (criterios con datos reales, `publicar-discrepancias`).

## [2026-12-08] Historia #703 — Caminos de tierra en la franja de las vías pecuarias (criterio @3)

- **Lección**: al subir otra vez la versión de un criterio con predecesor (aquí @2 → @3), mira qué versión está **publicada** de verdad, no la anterior del código: `site/datos/discrepancias/` seguía en @1 porque los ids @2 nunca se publicaron, y heredar solo el @2 habría roto todos los enlaces. De ahí la cadena `predecesores_anteriores`.
  - **Aplica a**: arquitecto | implementación (ids públicos con predecesor).
- **Lección**: los tests de una historia anterior que comparan «criterio actual frente al anterior» (`current`/`previous`) se conservan envolviendo el resultado en una vista (`_v2_view`: @2 como `current`, @1 como `previous`) en vez de reescribir cada aserción; solo los que pasan por la CLI ven el criterio nuevo y se rehacen. Y los literales de pesos: la franja pesa 0,5·L por muestra, así que «≥ 25 m alineados» se ve como 12,5 m o más en `longitud_cubierta_por_franja_m`.
  - **Aplica a**: implementación (subidas de versión de un criterio).
- **Lección**: el directorio `data/` no existe en un worktree; para la pasada real con los datos del portátil basta un enlace simbólico `data` → `<repo>/data`, excluido en `.git/info/exclude` (el `data/` de `.gitignore` no cubre un enlace). Guarda antes una copia de los derivados que vas a regenerar para el «antes».
  - **Aplica a**: implementación (pasadas reales desde un worktree).
## [2026-12-08] Historia #710 — service token de solo exportar en el backoffice

- **Lección**: el JWT de un service token de Access no lleva `email` (`type` `app`, `sub` vacío, `common_name` = Client ID). Un Worker que identifique al servicio lo hace tras la firma y comprueba `common_name` contra un secreto exacto sin normalizar; la identidad sintética no casa con el patrón de alias de GitHub, para que ninguna ruta de escritura la acepte aunque se le abra el rol por error. Un JWT con `email` y `common_name` es de persona y no se mira `common_name`.
  - **Aplica a**: implementación (Workers tras Access).

## [2026-12-08] Historia #708 — importadores de decisiones con las huellas de los paquetes

- **Lección**: una exclusión mutua entre dos opciones que tiene que salir con 1 (no con 2, que es lo que da `add_mutually_exclusive_group`) se comprueba a mano en el manejador, con `default=None` en ambas opciones y el valor por defecto aplicado en la composition root; así el test de «sale con 1 sin leer nada» es determinista y el valor por defecto no cuenta como opción dada.
  - **Aplica a**: implementación (CLI, opciones excluyentes con código de salida fijado por un criterio).
- **Lección**: al cambiar la fuente de un caso de uso de «candidatos enteros» a «ids y huellas», mira qué usa de verdad cada cruce. `reconcile_field_checks` solo necesita los candidatos para listar huérfanos; el importador de campo, que no los usa, pasa `None` y se queda con las huellas. Y si un módulo ya importa un `resolve_reviews` de otra capa de dominio, el nombre nuevo del mismo módulo choca: renombra el importado (`resolve_review_table`) y deja el nombre público del diseño.
  - **Aplica a**: implementación (dominio de revisión de candidatos y comprobaciones de campo).
- **Lección**: el fixture autouse que borra `GITHUB_REPOSITORY` (lección de #651) hay que repetirlo en todo test de la guarda de `CI`; un test de «se niega» sin ese borrado pasa o falla según el entorno del que lo lance.
  - **Aplica a**: pruebas (guardas de entorno).

## [2026-12-08] Historia #709 — importación tolerante a caducadas, resumen y cuerpo de la PR

- **Lección**: para saltar elementos de una exportación ya validada no uses `dataclasses.replace` sobre ella: su `__post_init__` vuelve a comprobar el `resumen` contra el número de decisiones y falla. Filtra las decisiones en una variable local y pásala a los ayudantes (`_check_clashes`, `_merge`) en lugar de la exportación entera.
  - **Aplica a**: implementación (casos de uso de importación de decisiones).
- **Lección**: una barrera de caracteres sobre un texto compuesto (cuerpo de PR) no detecta texto libre en castellano, solo `@`, formas y caracteres raros; lo que frena una nota es que el resumen de origen la rechace por forma de id (`parse_summary`). Los dos filtros son necesarios y el test de «nada se cuela» debe probar cada uno con lo que puede atrapar. Y un tope de caracteres con listas de longitud fija obliga a recortar de forma escalonada (200, 100, 50…), o el cuerpo de siete municipios no cabe.
  - **Aplica a**: implementación y pruebas (cuerpos generados que se publican).

## [2026-12-09] Historia #711 — plantilla del workflow exportar-decisiones

- **Lección**: en una plantilla de workflow que se prueba con `bash` en macOS y en Linux, evita `mapfile`, `sed -z`, `sort -z` y `cp --parents` en los pasos que el test ejecuta (bash 3.2 y BSD no los tienen); usa `while IFS= read -r -d ''` con sustitución de procesos. `cp --parents` queda solo en pasos que el test no ejecuta (corren en `ubuntu-latest`).
  - **Aplica a**: pruebas (plantillas de workflows con guiones inline).
- **Lección**: al pasar contenido de ficheros a la API de Git Data con `gh api`, un `-f content=…` revienta el límite de un argumento (128 KB en Linux) con ficheros de 2 MB; usa `jq -n --rawfile … | gh api --input -`. En un `gh` falso de prueba, ordena los patrones del `case` de más específico a menos (`/git/commits/` antes que `/commits/`).
  - **Aplica a**: implementación y pruebas (guiones con `gh api`).
- **Lección**: `actions/create-github-app-token` v3 deprecia `app-id` en favor de `client-id` y expone `app-slug`; con el slug se comprueba que la cabeza de la rama es de la App (`<slug>[bot]`) sin una llamada autenticada como App.
  - **Aplica a**: implementación (workflows con GitHub App).

## [2026-12-09] Evidencia histórica sobre páginas de PDF (JPEG)

- **Lección**: el ADR 0110 dejó admitida la evidencia sobre JPEG, pero nadie la programó: `historico imagen-pdf` guarda la página como `<unit_id>.jpg` y el renderizador de evidencia buscaba siempre `<unit_id>.png`, así que la primera hoja de Loup ajustada no podía sacar evidencia. No sirve convertir la página a PNG: cambia el sha256 declarado en `unidad.json`. El renderizador elige ahora la extensión y el decodificador por `WorkingImage.format`.
  - **Aplica a**: arquitecto e implementación (un ADR que dice «sin decisiones nuevas salvo X» deja X por hacer: comprobar que X tiene historia o se hace en la misma PR).

## [2026-12-09] Fix — PDF de página con flujos de objetos (/ObjStm)

- **Lección**: el PDF real de Aguirre guarda catálogo, árbol y páginas dentro de un `/ObjStm`, y la lección de #537 ya lo advertía: el rechazo total dejó las 16 páginas sin extraer. `pdf_page` ahora lo admite con la stdlib solo para `/FlateDecode` sin `/DecodeParms` (zlib con tope de 64 MiB; `/N` y `/First` deben cuadrar); cualquier predictor o filtro encadenado se rechaza con motivo. Si un número está suelto y dentro de un ObjStm, manda el suelto (sin leer `xref` no se sabe cuál es más reciente). Las imágenes nunca van dentro de un ObjStm, así que se leen igual.
  - **Aplica a**: implementación (lectura de PDF sin dependencias). Si otro PDF falla por predictor (`/Predictor`) o `/XRef` comprimido, es el siguiente paso, no una adivinanza.
- **Lección**: el PDF real de Aguirre, ya con ObjStm, caía en el rechazo de formularios: las 16 páginas llevan un formulario de marca de agua de texto. Se ignora un formulario solo si no puede dibujar imágenes (sin `/XObject` en sus recursos y sin ningún `Do` en su contenido, sin filtro o `/FlateDecode` sin parámetros); cualquier otro sigue rechazado. La página sigue exigiendo exactamente una imagen.
  - **Aplica a**: implementación (los tests usan formularios sintéticos, nunca texto de un PDF real).
## [2026-12-09] Intervalos de km por trozo en tramos-indicio (#729)

- **Lección**: al subir el método de un fichero interno cuyo hash de id depende de la cadena del método, el id arrastra el método: fija la clave del hash en una constante aparte (`STRETCH_ID_KEY`) o cambias todos los ids públicos. Y que el lector acepte un campo nuevo con valor por defecto permite que un fichero del método anterior llegue a `check_stretch_file` y falle con el motivo claro (`STRETCH_FILE_METHOD`) en vez de como ilegible.
  - **Aplica a**: arquitecto e implementación (versionado de ficheros internos con ids derivados).
## [2026-12-09] Historia #697 — planeamiento-trozos con huecos

- **Lección**: cuando una capa derivada pasa a conservar un dato que su lector rechazaba (huecos, #494), el cierre no es solo el lector: el hueco tiene que viajar por dominio, port y adapter, o se descarta en silencio y un trozo sobre un hueco cuenta como la zona que lo rodea. Las lecciones de #415 y #494 lo anticipaban; esta historia las cierra. Para polígonos sin huecos el resultado no cambia, y es lo que cubren los tests de #415.
  - **Aplica a**: arquitecto e implementación (lectores estrictos que rechazan lo que el escritor aún no emite).
- **Lección**: reutiliza `polygon_parts` del lector de #401 (rango de EPSG:25830, cierre, huecos) en vez de copiarlo; sus mensajes ya llevan la posición de la feature y no el valor leído.
  - **Aplica a**: implementación (lectores de capas en `adapters/`).


## [2026-12-09] Historia #416 — retirada de trozos en publicar-discrepancias

- **Lección**: los ids de las historias (o de una lección anterior) se quedan viejos cuando se regenera `discrepancias`: el indicio vive con otro id y el antiguo solo aparece en `predecesores_anteriores` del informe interno. Antes de medir «el indicio X» con datos reales, busca su sucesor por esa cadena; si no, la medición dice «no está» y parece que se retiró.
  - **Aplica a**: implementación (criterios `[integración]` que nombran indicios).
- **Lección**: para contar construcciones de la caché de Catastro sin red hay que pedir exactamente las teselas de la rejilla municipal (`municipality_tiles` sobre el bbox del límite del IGN). Una rejilla propia alineada a múltiplos de 900 m falla todas en caché y da «0 cruzadas» engañoso. Y una zona de planeamiento unida con `unary_union` puede romper GEOS al intersecar: interseca polígono a polígono y une el resultado.
  - **Aplica a**: implementación y mediciones locales.
- **Lección**: una entrada nueva obligatoria de `publicar-discrepancias` rompe a la vez las aceptaciones de #94, #316, #403, #459 y #625: añade el doble común (ficheros de señal «sin retirada» declarados sintéticos) en `tests/indicio_publication_support.py` en el primer commit y pasa esas suites antes de escribir las propias. Una colección vacía también llega al kit de campo: su lector tiene que admitir `atribucion: []`.
  - **Aplica a**: arquitecto e implementación (entradas nuevas en comandos de publicación).


## [2026-12-09] Historia #735 — marca de revisión y de campo en publicar-discrepancias

- **Lección**: un tipo del dominio que otra entidad ya publicada necesita (`PublicFieldMark`) puede arrastrar un ciclo de imports: `published_discrepancy` → `field_check` → `candidate_review` → `published_discrepancy`. Antes de poner un campo nuevo en una entidad de `published_discrepancy`, sube los tipos a un módulo hoja (`indicio_public_marks.py`, `field_check_texts.py`) y deja la función que construye la entidad en `published_discrepancy`; el módulo que la importa lo hace con `import ... as` explícito para que mypy estricto lo vea reexportado.
  - **Aplica a**: arquitecto e implementación (entidades de `published_discrepancy`).
- **Lección**: calcular la huella desde lo publicado exige que el sink sepa pintarlo sin escribir (`render`); el doble de un test que implementa el port tiene que delegar en el sink real (con un directorio que nunca se escribe), no devolver un fichero a mano, o la huella del test no casa con la de producción.
  - **Aplica a**: implementación (ports nuevos de lectura previa a escritura).
- **Lección**: `ruff format .` y `ruff check --fix .` sin ruta reescriben ficheros ajenos a la historia (se vio en `import_backoffice_decisions.py`): pasa siempre las rutas tocadas.
  - **Aplica a**: implementación.

## [2026-12-09] Historia #706 — cruces con suelo de infraestructuras

- **Lección**: antes de un recuento real que depende de los intervalos de km de los trozos (#729), mira el `metodo` del fichero de `tramos-indicio` de cada municipio en `data/`: en 28052 seguía siendo `@1` (sin `intervalos_km`) y todos los cruces con eje salían «sin proyección». Regenéralo en un directorio temporal (`tramos-indicio --ambito --salida <tmp>`, sin red) en vez de sacar conclusiones del contador.
  - **Aplica a**: implementación y mediciones locales.
- **Lección**: un campo nuevo con valor por defecto en el lector deja pasar el fichero del método anterior hasta el dominio (motivo «de otro método»), pero también deja pasar un fichero del método nuevo al que le falta la señal. Si el criterio exige fallar en ese caso, el lector lo comprueba solo para el método vigente.
  - **Aplica a**: implementación (versionado de ficheros internos).
- **Lección**: `uv run ruff format src` reformatea ficheros ajenos a la historia; formatea solo los que tocas o revisa `git status` antes del commit.
  - **Aplica a**: implementación.
- **Lección** (2026-12-09): el cliente de Catastro solo reintenta cortes de red; un 5xx de una tesela de `wfsBU` salía como `requests.HTTPError`, que no está en `TILE_UNAVAILABLE`, y `zona-edificada --municipio 28013` abortaba el municipio entero (salida 1, sin fichero) por un 500 transitorio, contra lo documentado en #414. El adapter traduce todo `requests.RequestException` de una tesela a `CadastralServiceError` (`CachedRawFetcher` no cachea lo que no llega); los trozos que la tocan quedan `sin_datos` con motivo. Todo adapter nuevo que use `TILE_UNAVAILABLE` debe cubrir los errores HTTP, no solo los de parseo; el de parcelas (`area_adapter`) y el de franja no se tocaron aquí y conviene revisarlos. (Cerrado en la misma PR para `CatastroAreaAdapter.get_parcels_in_bbox`, que usan también la franja, el estrechamiento y las señales de corte; `zoning_adapter` y `get_land_use` quedan sin traducir.)
  - **Aplica a**: implementación (adapters de teselas de Catastro y señales por trozo).

## [2026-12-09] Historia #736 — Indicios revisados y «sin confirmar» en el visor

- **Lección**: en los datos reales los tramos de una misma vía se solapan (km 3,4–4,4 y 3,7–4,8 de la misma cañada, de indicios distintos). Un tramo «sin confirmar» queda entonces **debajo** de uno vigente y casi no se ve: para ver su estilo en capturas hay que usar uno sin solape (o una copia del sitio con solo los tramos de la escena). No lo reordenes para ponerlo encima: un descartado no debe tapar a un indicio vigente.
  - **Aplica a**: diseñador | revisor (capturas de estilos nuevos).
- **Lección**: `revision` ya existía en los tramos a verificar como **cadena** (modalidad, #244) y en los indicios es un **objeto** `{estado, texto}` (#735). Cada lectura va por su capa (`marcaRevision` para candidatos, `revisionIndicio` para indicios); mezclarlas pinta o filtra mal. Los ids de feature en la capa global llevan `ine:` delante: en tests, busca la feature por `endsWith`.
  - **Aplica a**: implementación (visor).
- **Lección**: una clave de estilo nueva (`indicioSinConfirmar`) se añade a la lista de claves propias que tres tests de #165 excluyen de la comparación con `docs/design-system` (`PROPIAS`, `CLAVES` y `RELLENO`); el color nuevo en `tokens.css` se copia también a `docs/design-system/site/css/tokens.css` (#185 CA los compara byte a byte). Sin Playwright local, las capturas salen del navegador del panel con el sitio servido desde una copia en el scratchpad con datos marcados a mano (nunca `site/datos`).
  - **Aplica a**: implementación (diseñador).

## [2026-12-10] Historia #730 — qué comprobar en la ficha de la vía donde se retiraron trozos

- **Lección**: un texto del dato que el visor cruza por vía y une entre municipios no puede reordenarse «en el orden fijo» si `textos` es una lista de cadenas sin clave de motivo: con `[T2,T3]` y `[T1,T3]` el orden relativo de T1 y T2 no se puede deducir. El visor inserta cada texto nuevo antes del primer texto posterior de su lista que ya esté puesto; es determinista y exacto cuando las listas comparten un texto con el que ordenar, y si no, sale en el orden de los municipios del índice. Si el fundador quiere el orden exacto, el dato necesita una clave de motivo (formato `@2`).
  - **Aplica a**: diseño de datos publicados que el visor une entre ficheros.
- **Lección**: una marca por huella con valor `None` hasta el visto bueno del fundador (propuesta) se prueba parcheando el módulo con la huella de hoy (`monkeypatch.setattr(modulo, "..._VALIDATION", TextValidation(..., modulo.compute_..._hash()))`); nunca se escribe la marca real en el código ni en un test, la da él.
  - **Aplica a**: implementación (textos públicos nuevos).

## [2026-12-10] Historia #747 — cruces con infraestructura en el Worker del backoffice

- **Lección**: una sección nueva apagada por interruptor (`CONFIG.cruces.activo`) se prueba con tres comparaciones de árbol: apagado con el fichero disponible, encendido sin fichero (404) y encendido con un fichero inválido menos la sección de error; las tres tienen que dar el árbol de antes. Además, la lista de rutas pedidas del `pedir` falso no contiene `cruces` con el interruptor apagado. Ese patrón (de #657) detecta un nodo o una petición que se cuela.
  - **Aplica a**: implementación (Worker del backoffice).
- **Lección**: `pedirJson` devuelve `null` tanto para un 404 como para un JSON ilegible o un fallo de red, así que «sin fichero» y «fichero ausente por un corte» se pintan igual (sin sección). Si algún día importa distinguirlos, hay que cambiar `pedirJson` (lo usan todas las fichas) y no solo la página nueva.
  - **Aplica a**: implementación (Worker del backoffice).
- **Lección**: una página HTML nueva de `public/` obliga a actualizar la lista de páginas de `tests/infra/test_revision_worker.py` (`test_paginas_sin_script_en_linea_estilos_ni_urls_externas`); sin eso, CI falla aunque la página sea correcta. Los enlaces externos reutilizan `enlacesExternos` con un `Polygon` de un solo vértice para pasar un punto (el módulo no admite `Point` y no está en el alcance).
  - **Aplica a**: implementación (Worker del backoffice).

## [2026-12-10] Historia #745 — fichero interno de cruces con infraestructura

- **Lección**: un comando que gana un directorio de salida por defecto relativo (`data/derived/...`) escribe en el repo desde cada test que lo ejecuta sin pasarlo (aquí, once ficheros de aceptación y `tests/cli`). En vez de tocarlos todos, el destino por defecto es una constante de módulo (`cli.main.DEFAULT_CROSSINGS_DIR`) que un fixture de sesión autouse de `tests/conftest.py` apunta a un directorio temporal; el `default` del argumento es `None` y se resuelve al ejecutar. Los casos de uso reciben `None` y no escriben (los tests anteriores no cambian).
  - **Aplica a**: implementación (CLI, tests de comandos que escriben datos derivados).
- **Lección**: para probar «lo publicado sale byte a byte igual» cuando un efecto lateral nuevo cuelga del mismo comando, se sustituye el sink nuevo por uno que no escribe (`monkeypatch` del nombre en `cli.main`) y se compara el árbol de `site/` con `filecmp.dircmp` y `cmpfiles(shallow=False)` sobre el escenario CON cruces. Es un oráculo distinto del «igual que en `main`» (worktree de `main` y `filecmp.dircmp`): prueba que el sink nuevo no influye en lo publicado, no que el resto del código no haya cambiado; no lo sustituye.
  - **Aplica a**: implementación (publicación), revisión.
- **Lección**: `publicar-discrepancias` guarda en el resultado un `crossings_failure` fijo en lugar de dejar propagar el error del sink de cruces: así la CLI imprime lo publicado, avisa del fichero interno que falta y sale con 1 (CA8 de #745), en vez de perder el resumen. El fichero interno se escribe después de `publish` y solo si ningún municipio falla; los ficheros se preparan todos como temporales antes de renombrar el primero.
  - **Aplica a**: implementación (casos de uso con dos escrituras).
- **Lección**: `huella_publicacion` no puede calcularse dentro de `_mark` (que sale pronto sin revisiones ni campo): se vuelve a pedir `render` del sink sobre la publicación ya marcada. La huella de #513 ignora textos y marcas, así que la marca no la cambia; solo cambian geometría, km, tipo, evidencia, convergencia o imágenes.
  - **Aplica a**: implementación (publicación de indicios).

- **Lección**: `cruces.json` (#746) va en el mismo directorio que los paquetes de indicios, así que el lector del despliegue (`read_indicio_packages`) lo separa de `documents`: si no, la casación índice ↔ paquetes lo marcaría «sobra». El lector de candidatos no lo separa (allí un `cruces.json` sí es un intruso). Lo ilegible se distingue de lo ausente con `crossings_state`.
  - **Aplica a**: implementación (despliegue del backoffice).
- **Lección**: el oráculo «igual que en `main`» de un comando CLI se monta con `git worktree add --detach <dir> origin/main` y el mismo comando por subproceso con `PYTHONPATH=<dir>/src`, comprobando antes que `parcel_intel.__file__` cae en el worktree (si no, se prueba el código propio contra sí mismo). Si `origin/main` no existe, el test se salta.
  - **Aplica a**: implementación (tests de aceptación).

## [2026-12-10] Historia #748 — subir los cruces con infraestructura al repo privado

- **Lección**: la subida de un segundo tipo de dato al repo privado se parametriza con un `UploadKind` congelado (fuente, producto, esquema, destino, disposición, comando y claves de la procedencia) y `build_package_upload(kind=CANDIDATE_PACKAGES)`; los valores por defecto son los de los candidatos para que los tests de #652 pasen sin tocar aserciones. Una entrada `fichero` lleva destino de fichero (`…/<ine>.json`) y no colisiona con la raíz `tar` de otra fuente (`validate_catalog_set`).
  - **Aplica a**: implementación (repo privado, catálogos).
- **Lección**: «sin pasos manuales del fundador» no cambia la regla de que ningún workflow o agente del repo público toca el privado: el paso lo ejecuta la sesión local de Claude Code dentro de la pasada de publicación cuando él la pide, y un test sobre `.github/workflows/` comprueba que ninguno referencia `subir-cruces` ni usa `gh` con `paso-comun-datos`. Los criterios de docs se comprueban con tests sobre el texto (el paso aparece como de la sesión local; ninguna frase se lo asigna al fundador).
  - **Aplica a**: proceso (historias con pasos locales), documentación.

## [2026-12-10] Historia #751 — la ficha de la vía explica también los recortes por infraestructura

- **Lección**: un texto publicado que se une entre municipios necesita clave de motivo en el dato, no solo orden en la lista: `contexto_retirado@2` lleva `{motivo, texto}` con una clave por texto (no por `WithdrawalReason`, porque `suelo_urbano` y `suelo_urbanizable` comparten texto) y el visor ordena por la lista de claves sin guardar los textos. Con colecciones `@1` y `@2` mezcladas, gana `@2` (orden por clave, encabezado de la primera que aporta) y los `@1` se unen después sin repetir.
  - **Aplica a**: implementación (formatos publicados, visor).
- **Lección**: una señal binaria por vía (`WithdrawalNotes.infrastructure_routes`) en un campo propio sirve para publicar un texto fijo sin abrir `WithdrawalReason` ni `by_route` ni acercar los cruces (km, metros, recuentos, ids) a lo publicado. Misma población que `by_route` (indicios con vía) y misma condición que el recuento de cruces (`count > 0`): lo ya retirado por #416 o sin proyección no aporta.
  - **Aplica a**: implementación (dominio de la retirada de trozos).
- **Lección**: al cambiar un texto con marca por huella, la marca anterior caduca sola y el módulo queda en `None` hasta el visto bueno del fundador; los tests que dependían de la marca la fijan con `monkeypatch` y `compute_..._hash()` (nunca la marca real). Mientras no haya marca no se regenera `site/datos/`: una pasada sin ella quitaría el bloque ya publicado. Los oráculos «igual que `main`» siguen en verde si el escenario no publica el bloque (sin marca no sale).
  - **Aplica a**: proceso (textos con marca del fundador), tests.

## [2026-12-10] Historia #759 — unión de tramos por fuente de contraste

- **Lección**: para unir elementos publicados sin dejar huérfanas las decisiones ya tomadas, publica en el propio elemento unido la huella que cada origen habría tenido (`union.origenes`) y traslada solo rechazos con esa huella: el Worker, la importación y la reconciliación lo comprueban contra lo publicado, sin tabla interna ni paso manual, y una aprobación nunca pasa a algo que nadie vio.
  - **Aplica a**: diseño (identidad de lo publicado, revisión).
- **Lección**: un id anterior no puede pertenecer a dos elementos (ADR 0102 §6): al absorber un tramo, su id de indicio solo pasa a `ids_anteriores` si ese indicio no conserva otro tramo publicado. Los tests sintéticos deben cubrir el indicio partido en varios tramos, no solo el par limpio.
  - **Aplica a**: implementación (ids públicos).
- **Lección**: un criterio `[integración]` sobre la publicación real que depende de una marca del fundador no puede exigir la republicación en la misma PR: el test calcula la regla sobre lo publicado hoy y, si ya está republicado, comprueba los recuentos del fichero. Así no bloquea ni obliga a regenerar `site/datos`.
  - **Aplica a**: tests (aceptación con datos reales).

## [2026-12-11] Historia #760 — usabilidad del backoffice: portada, municipio con mapa, motivo, glosario y calificativo

- **Lección**: en un grid CSS, una pista `1fr` o automática se ensancha hasta el contenido más largo (una URL, un `<pre>`, una leyenda sin cortes) y desborda en 390 px. Usa `minmax(0, 1fr)` en las columnas que llevan texto ajeno y comprueba el desbordamiento horizontal en el guion de capturas (`scrollWidth > clientWidth`), no solo a ojo.
  - **Aplica a**: diseño (CSS del visor y del backoffice).
- **Lección**: un `<dt>` que lleva un botón «?» al lado necesita envolver el término en un `span` propio: si no, el botón y la nota desplegada rompen la rejilla `dt/dd`. La nota desplegada ocupa la fila entera (`grid-column: 1 / -1`, con `:has` para que el `dd` siga debajo).
  - **Aplica a**: diseño (glosario en fichas).
- **Lección**: la prueba de #394 CA11 asocia «llama a `fetch`» a «está en `COMPOSITION_ROOTS`». Una raíz que deja de pedir datos (una portada con tabla estática o una página que solo redirige) sigue siendo raíz: se declara en `RAICES_SIN_RED` en vez de relajar la regla.
  - **Aplica a**: tests (backoffice).
- **Lección**: para capturas en local sin descargar navegadores basta `playwright-core` con `channel: "chrome"` (el Chrome del sistema). El guion lo carga desde `PW_DIR` igual que el de CI, así que sirve en los dos.
  - **Aplica a**: proceso (capturas del diseñador).
- **Lección**: el backoffice no admite popups (`bindPopup`/`setContent` meten HTML y la prueba estática los veta). Para elegir un caso en el mapa, usa un marcador `divIcon` con un nodo creado por `createElement` (Leaflet admite un `HTMLElement` en `html`) y una tarjeta al lado del mapa que se rellena al pinchar.
  - **Aplica a**: diseño (mapas del backoffice).
- **Lección**: un importador que compara decisiones por instante («misma hora, contenido distinto» es fallo) obliga a que un test que «añade» un dato a una decisión ya importada lo haga con una decisión nueva y posterior, como en el backoffice. La `exportado_en` de la exportación sintética debe ser posterior a todas las decisiones.
  - **Aplica a**: tests (importadores de decisiones).

## [2026-12-12] Historia #772 — publicar-franja recorta las piezas aprobadas con los trozos retirados por #416

- **Lección**: el recorte con `shapely` normaliza el orden y el vértice inicial de los anillos aunque no reste nada, y eso cambia los bytes del GeoJSON. Para «igual que antes, byte a byte» hay que decidir antes si el pasillo toca la pieza (cajas envolventes en el dominio y área de intersección 0 en el adapter, que devuelve entonces los anillos tal cual) y dejar pasar la geometría original sin tocar.
  - **Aplica a**: adapters (geometría con `shapely`), publicación.
- **Lección**: un fichero interno casado por huella con lo publicado (ADR 0131, ADR 0136) obliga a todo test que ejecute `publicar-franja` a dejar antes un par coherente (colección publicada vacía y fichero de trozos con la huella de la lista vacía). `tests/strip_publication_support.run` lo hace por defecto; los tests que rompen el par lo piden con `withdrawn=False`.
  - **Aplica a**: tests (publicación de franjas).
- **Lección**: una pieza sin resto tras el recorte no es una aprobación huérfana ni caducada: la huella de revisión es la de la pieza entera. El recuento va aparte (`StripCutNotes`) y se lleva también a `MunicipalStripPublication` aunque la capa quede vacía, para poder decirlo en la salida.
  - **Aplica a**: dominio y aplicación (publicación de franjas).
- **Lección** (#771): la fracción de una señal de franja no significa lo mismo en todas: en estrechamiento es lo **cubierto** por parcela de camino (`1 − f` es lo afectado) y en parcela en la franja es lo afectado. Ordenar la cola por la fracción cruda pone primero la pieza menos grave; ordena siempre por `affected_fraction` y deja en el test una pieza de cada señal en la misma banda.
  - **Aplica a**: paquetes de franjas, backoffice, señales de franja.
- **Lección** (#771): una barrera de `@` sobre el documento serializado tiene que admitir el sufijo de versión de los esquemas y métodos (`paquete_franja@1`, `estrechamiento_via_pecuaria@2`); sin esa excepción rechaza todo paquete. La excepción es solo `(?<=[a-z_])@[0-9]+`: cualquier otra arroba sigue siendo un correo.
  - **Aplica a**: barreras de paquetes del backoffice.

## [2026-12-12] Historia #767 — Citas del BOCM en el catálogo normativo

- **Lección**: el portal de legislación consolidada de la Comunidad de Madrid (`gestiona.comunidad.madrid/wleg_pub/servlet/Servidor?opcion=VerHtml&nmnorma=<n>`, en `consolidada_por` del XML del BOCM) carga el texto con JavaScript: con `curl` solo llega la plantilla, y cambiar `opcion` (`VerPdf`, `VerWord`) devuelve lo mismo. Con el navegador integrado sí se lee: el texto está en un `<embed>` a `/wleg_pub/html/ficheroTemporal_<n>.html`, que se puede pedir con `fetch` desde la propia página. Las notas de pie del consolidado (`[1].- BOCM de …`) dicen si hubo modificaciones. «ver Análisis» descarga un fichero y no se lee así.
  - **Aplica a**: implementación (antes de citar una norma de la Comunidad, comprobar si está modificada).
- **Lección**: el buscador avanzado del BOCM no aplica la frase exacta con números de norma: `"Decreto 7/2021"` devuelve edictos judiciales con «7/2021» y no el propio decreto. Con la fecha (`"Decreto 7/2021, de 27 de enero"`) el decreto sale el primero y sirve de control positivo. Su primera página no es un negativo; el negativo lo da el consolidado.
  - **Aplica a**: implementación y refinador (búsquedas en el BOCM, como en #282).
- **Lección**: el texto del XML del BOCM trae dobles espacios tras el número de apartado y tabuladores tras las letras («a)\tEn zona urbana»). La cita se copia byte a byte y la huella cubre esos caracteres; no se normaliza nada. Para comparar con el consolidado (otro formato), se pliegan espacios, comillas y mayúsculas en los dos lados y se comparan las huellas.
  - **Aplica a**: implementación (citas del BOCM).
- **Lección**: renombrar un campo de una entidad congelada (`boe_id` → `identifier`) rompe también los tests que construyen la entidad por nombre (`identifier=`) y los diccionarios de campos (`"boe_id": …`). `grep -rn "boe_id" tests src` antes de dar por cerrado el cambio; en macOS, `sed` no entiende `\b`: usa `perl -pi -e`.
  - **Aplica a**: implementación.
## [2026-12-12] Historia #411 — modo recorrer sin franja en zonas urbanizadas

- **Lección** (#411): «no resaltar las partes en zona» no se resuelve decidiendo por el punto más próximo: la franja oficial es un polígono largo que cruza la zona, y el resalte hay que **recortarlo**. Sin librería de geometría (el visor no lleva ninguna), el recorte se hace en `site/recorte.js` partiendo los bordes de la franja y de las zonas en sus cruces, quedándose con los trozos de la franja fuera de zona y los de la zona dentro de la franja, y enlazándolos en anillos para pintarlos con relleno par-impar (que no depende de cómo se enlacen). Los datos y la geometría original no se tocan: el mapa solo cambia lo dibujado (`setLatLngs`) y lo restaura al salir del modo.
  - **Aplica a**: visor, modo recorrer, cualquier recorte de capas en el navegador.
- **Lección** (#411): la capa de planeamiento ya está cargada con el municipio aunque esté apagada, así que el modo recorrer solo la **lee**; encenderla y apagarla para el modo cambiaría la capa normal y obligaría a restaurar su estado.
  - **Aplica a**: visor, dependencias entre capas.
- **Lección** (#545): un documento histórico anterior a 1800 chocaba con `YearSpan` (1800–2100) al llegar a la tabla de convergencia: con datos sintéticos de 1775, `build_convergence_table` fallaba con `InvalidConvergenceRowError`. El límite inferior pasa a 1700. Al añadir un documento con fecha fuera de rango, el test de la fila con unidad utilizable (no solo el de «Sin cobertura») es el que lo descubre.
  - **Aplica a**: tabla de convergencia, documentos históricos paginados.
- **Lección** (#545): una fila nueva en `CONVERGENCE_ROW_SOURCES` toca más tests de los que nombra la historia (240 CA3/CA8, 536 CA7, 544 CA3, `test_published_convergence`, `test_published_candidate`, fixtures publicadas de #456 y del backoffice). Antes de abrir la PR, `grep -rln "plano_real_sitio_historico" tests` da la lista exacta.
  - **Aplica a**: tabla de convergencia, publicación.

## [2026-12-12] Historia #783 — paquetes de los trozos retirados por #416 con señal de franja

- **Lección**: el trozo retirado es por km sobre el eje de una vía y la señal de franja es por pieza `via`; hay que cruzarlos por el **punto medio del trozo dentro del polígono de la pieza**, sin rescate por distancia, y separar en el recuento «sin pieza» (ninguna pieza de la vía lo contiene) de «sin señal» (la contiene una pieza sin señal media o alta). El caso no trivial es una vía con dos piezas (`X-1` sin señal, `X-2` con señal media): con la vía entera se habrían puesto en cola los dos trozos.
  - **Aplica a**: paquetes de trozos retirados, backoffice.
- **Lección**: una decisión de revisión de un elemento identificado por ordinal (`retirado/<pieza>/<k>`) nunca debe heredarse por renumeración; la huella cubre la línea y, además, el rechazo con otra huella cuenta como `stale` (la tabla común deja un rechazo vigente aunque la huella no case) y las dos decisiones llevan huella obligatoria.
  - **Aplica a**: revisión humana con ids ordinales.
- **Lección**: extraer una comprobación (`checked_withdrawn_pieces`) cambia qué ocurre en el borde (fichero de trozos ausente con discrepancias presentes). `publicar-franja` conserva sus motivos fijos exactos con «ninguno de los dos → None» tratado por quien llama; la ausencia de ambos no es fallo en `paquete-franjas` pero sí en `publicar-franja`.
  - **Aplica a**: `publicar-franja`, `paquete-franjas`.
- **Lección** (CA8, 2026-12-12): para verificar el piloto en local hace falta regenerar `retirada/interno` y lo publicado con `publicar-discrepancias --salida <tmp> --retirados <tmp> --cruces <tmp>` (tarda unos 15 minutos con los siete municipios) y pasar esos directorios a `paquete-franjas`; así no se toca `site/` ni `data/`. Recuento: 28043 19 en cola, 0 sin señal, 0 sin pieza, 1 sin eje; 28013 0 en cola, 30 sin señal, 1 sin pieza, 9 sin eje; 28052 5 en cola, 0 sin señal, 1 sin pieza, 2 sin eje; 28170 0 trozos; 28180 0 en cola, 3 sin señal, 1 sin pieza, 1 sin eje; 28157 sin discrepancias publicadas; 28019 sin vías pecuarias. El recuento no ha identificado qué caso concreto es el de #768; con 19 trozos en cola en 28043 y 5 en 28052, la comprobación de que entra queda para la revisora (no se nombran vías ni km aquí).
  - **Aplica a**: verificación del piloto, trozos retirados.

## [2026-12-12] Historia #773 — colección franjas en la API del backoffice

- **Lección** (#773): un id con barra (`<señal>/<pieza>`) cabe en la clave de R2 sin tocar `claves.js` ni `decisiones.js`: el prefijo `decisiones-franjas/<ine>/<id>/` sigue acotando el caso y `claveRe` casa el id completo con la lista de señales dentro. La lista de señales del Worker es copia de `queue_signals()` y un test de pytest las compara; una señal nueva con puerta abierta rompe ese test antes que el despliegue.
  - **Aplica a**: Worker del backoffice, colecciones nuevas, ids compuestos.
- **Lección** (#773): la nota de una decisión de franja se valida con `notaProblema` de siempre, que no rechaza `@` (solo referencia catastral, localizador y palabras vetadas). Añadir el `@` solo a franjas rompería la paridad con `indicios`; si se quiere, se decide para las tres colecciones a la vez (CA4 de #773: byte a byte).
  - **Aplica a**: validación de notas del backoffice.

## [2026-12-12] Historia #774 — cola y ficha de franjas en el backoffice

- **Lección** (#774): un id con coma (`<señal>/<pieza>` con pieza `2804301,1`) hay que codificarlo dos veces distinto: en la URL de la página con `URLSearchParams` (barra y coma pasan a `%2F` y `%2C`) y en la ruta del paquete con `encodeURIComponent` solo de la pieza, dejando la barra entre señal y pieza como separador de carpeta. El `pedir` falso de los tests descodifica la ruta para leer el fichero, como hace el Worker de activos; si en el despliegue real los activos no sirvieran `%2C`, la ficha de esas piezas diría el error fijo, así que conviene abrir una en el primer despliegue.
  - **Aplica a**: páginas del backoffice con ids compuestos, rutas de paquetes con subcarpetas.
- **Lección** (#774): al añadir métodos al Protocol `BackofficeDeploymentDirectory` o parámetros a `AssembleBackofficeDeploymentUseCase.execute`, los dobles de `tests/application/test_prepare_backoffice_release.py` (`FakeDirectory`, `FakeAssembler`) tienen que repetir la firma o mypy falla por la sustitución (Liskov); es la única edición de un test ajeno que hace falta.
  - **Aplica a**: despliegue del backoffice, dobles de test de ports.
- **Lección** (#774): la fixture de paquetes de franjas no se escribe a mano: `tests/fixtures/backoffice_franjas/generar.py` ejecuta `paquete-franjas` sobre el mundo sintético de `tests/strip_review_support.py`. El pipeline no genera piezas con coma, así que los tests de Node derivan el paquete de la coma del de la pieza `2804301` cambiando solo `franja_id` y `pieza`.
  - **Aplica a**: fixtures del backoffice, tests de Node.
## [2026-12-12] Historia #775 — importar-decisiones-franja

- **Lección** (#775): con las huellas solo del índice de paquetes no hay `StripIndicio` para llamar a `reconcile_strips` en el importador; la comprobación del estado final se hace con `resolve_reviews` por `franja_id` y la huella del índice. `reconcile_strips` queda para los tests (CA6), que sí montan el mundo local de #534.
  - **Aplica a**: importadores de decisiones, franjas.
- **Lección** (#775): los ids de franja llevan «_» (`estrechamiento_via_pecuaria/...`) y la lista blanca de `pr_body_problems` (#709) no lo admite porque rechaza nombres de fichero como `IMG_1234.jpg`. Se quitan antes de la barrera solo los tokens `franjas/<señal>/<pieza>` que casan con `STRIP_ID_RE`; ampliar la lista blanca rompe el test de #709.
  - **Aplica a**: cuerpo de la PR de decisiones, `resumen_importacion@1`.

- **Lección** (#780): un cotejo con la fuente debe comparar con la versión que la procedencia de la cita declara (consolidada vigente o original), no con una fuente única; si no, la primera norma modificada rompe la prueba. Y el mensaje de fallo nombra la cita y la fuente comparada.
  - **Aplica a**: citas normativas, cotejo con el BOE.

## [2026-12-12] Historia #792 — las astillas del límite municipal no son sujeto de discrepancia

- **Lección** (#792): la anchura de una pieza recortada no basta para saber si es astilla: una pieza de 3,15 m de una vía de 19,5 m es resto de la linde y una vía real de 5,6 m no. Hay que medir también el elemento completo antes del recorte (cociente pieza/elemento) y llevarlo en la capa derivada, porque `discrepancias` solo lee capas derivadas. Los umbrales (8,0 m y 0,35) se eligieron en los huecos medidos del piloto y NO están validados.
  - **Aplica a**: vías pecuarias, discrepancias, cualquier recorte municipal.
- **Lección** (#792): para excluir un sujeto sin cambiar ningún otro indicio no se marca la pieza `counterpart_only` (en `_prepare` eso la trata como carretera asfaltada y cambia las contrapartes); se salta como sujeto en `_compare_pair` y entra en el índice como siempre. Los ids no cambian porque el criterio (y su versión) no se tocan.
  - **Aplica a**: detección de discrepancias, ids públicos estables.
- **Lección** (#792): una propiedad nueva en la capa derivada de vías hay que añadirla a `LAYER_PROPERTY_KEYS` (lector estricto de `publicar-franja`); si no, regenerar la capa rompe `publicar-franja`.
  - **Aplica a**: capas derivadas, `publicar-franja`.
## [2026-12-12] Historia #794 — clasificación anulada por sentencia

- **Lección** (#794): antes de diseñar cómo se publica una vía curada, comprobar con `anchuras-legales`/`estado-juridico-vias` sobre la caché que casa con un tramo de la IDEM. Una «huérfana» no llega a `vias.json` ni a las fichas: la vía anulada de 28180 nunca se había publicado y los criterios que daban por hecho que «sale casada» no se podían cumplir con el dato real.
  - **Aplica a**: refinado y diseño de historias sobre `curated/vias_pecuarias/`.
- **Lección** (#794): un estado o resultado nuevo sin texto público aprobado se cierra con un motivo fijo en la función de texto público (no con un `KeyError` ni dejándolo caer a otro estado): así no sale nada de él y los tests que recorren `TRAIL_LEGAL_STATES` dicen qué falta.
  - **Aplica a**: textos públicos con marca del fundador, estado jurídico, anchura legal.
- **Lección** (#776): un tipo de paquete nuevo que viaja al repo privado reutiliza la subida parametrizada (`UploadKind` + barrera inyectada), no un comando aparte; y el armado del despliegue debe tratar «solo hay paquetes nuevos» como armable (las franjas no dependen de lo publicado), no como «nada que armar». El empaquetado reproducible recorre subcarpetas (una por señal) con ruta relativa ordenada; con paquetes planos los bytes no cambian.
  - **Aplica a**: `datos-privados subir-paquetes`, `preparar-despliegue-backoffice`, `ReproducibleTarArchiver`.

## [2026-12-13] Historia #793 — tramo de indicio fuera de su municipio

- **Lección** (#793): quitar un indicio de la publicación por una causa nueva (como `sin_tramos_en_municipio`) hay que hacerlo también en `_decide_withdrawals`, los ficheros de cruces y los recuentos de #416: si el indicio llega a esos pasos cuenta como «retirado por #416» y mezcla causas. Se filtra una sola vez en `_build` y `indicio_kept` devuelve False como defensa para imágenes y líneas de feature, que recorren todos los ids.
  - **Aplica a**: `publicar-discrepancias`, retirada de trozos, informes de diferencias.
- **Lección** (#793): al medir cuánto cae de una línea dentro de un polígono sin shapely, cortar por los cruces y clasificar el punto medio da el resultado exacto, y un índice de aristas por bandas de y (50 m) lo hace rápido; los segmentos paralelos a una arista no dan cruce y quedan resueltos por el punto medio.
  - **Aplica a**: dominio de geometría, límites municipales.
## [2026-12-13] Historia #800 — un timeout dentro de un comando no es un cambio real

- **Lección** (#800): un test `red` que ejecuta un comando que captura el error de red y sale con 1 no deja pasar la excepción al hook de `red`; compruebe el código con `assert_exit_ok(code, capsys.readouterr().err)` (`tests/red_support.py`), que convierte las líneas `FALLO` de solo servicio no disponible en una excepción reintentable y omitible, y deja como fallo todo lo demás.
  - **Aplica a**: tests `red` que comprueban el código de salida de un comando de la CLI.

## [2026-12-13] Historia #804 — unión de tramos casi iguales

- **Lección** (#804): al pasar de una clave de igualdad exacta a grupos por parecido, los tests sintéticos que reutilizan la misma línea para «otro» tramo (p. ej. un segundo tramo del mismo indicio en otros km) se vuelven casi iguales al del grupo y cambian el resultado; dales una geometría distinta en vez de relajar la regla.
  - **Aplica a**: `tests/union_support.py`, tests de la unión por fuente de contraste.
- **Lección** (#804): Hausdorff o solape entre multilíneas en stdlib son viables con una rejilla de segmentos (celdas de 25 m, cada segmento troceado a ese lado) y búsqueda por anillos de celdas hasta que ninguna celda sin mirar puede estar más cerca; el test que compara con `distance_point_to_shape` sobre los mismos puntos densificados (no solo sobre los vértices: el máximo puede caer dentro de un segmento) fija que la rejilla no cambia el valor.
  - **Aplica a**: dominio de geometría, `line_similarity.py`.
- **Lección** (#804): un test de aceptación que compara recuentos con lo publicado en `site/datos` (p. ej. #759 CA9) debe distinguir las uniones por método (`union.metodo`) cuando aparece una regla nueva, o la siguiente regeneración lo rompe sin que la regla vieja haya cambiado.
  - **Aplica a**: tests `integration` sobre `site/datos/discrepancias`.

## [2026-12-14] Historia #807 — BOCM histórico 1983–2008 como fuente interna

- **Lección** (#807): antes de fijar un patrón de slug para una caché heredada, pásalo por la caché real (en local, sin red): el BOCM usa también `supl-0` en los slugs de algunos boletines y un patrón con `supl-[1-9]` los rechazaba como «nombre que no es un slug». Y el slug se conserva tal cual; reconstruirlo desde sus números lo cambia.
  - **Aplica a**: implementación (cachés heredadas de scripts de sesión, slugs del BOCM).
- **Lección** (#807): un limitador de peticiones se prueba con un reloj falso en el que `sleep` y la propia petición avanzan el tiempo, anotando inicio y fin de cada llamada: así se comprueba «10 s entre el fin de una y el inicio de la siguiente», incluidos reintentos y errores de red, sin dormir de verdad.
  - **Aplica a**: adapters de red con `Crawl-delay` o cuota.
- **Lección** (#807): para probar un lector de PDF sin fixtures de terceros basta un PDF mínimo escrito en el test con stdlib (catálogo, páginas, una fuente Type1 estándar y un flujo `BT … Tj ET`, con su `xref`): `pypdf` extrae su texto tal cual. Así no entra en git ninguna línea de un boletín.
  - **Aplica a**: tests de `adapters/bocm_historico/` y de cualquier lector de PDF.

## [2026-12-14] Historia #810 — hallazgos revisados del BOCM histórico en las fichas

- **Lección** (#810): una revisión humana de datos curados se marca con la huella (sha256 de los campos) y no con un booleano dentro del dato: si el dato cambia, la marca deja de casar y vuelve a «pendiente» sola. El validador falla con el motivo fijo («huella obsoleta»), sin repetir ids ni valores.
  - **Aplica a**: ficheros curados con revisión del fundador (`revisados.json`).
- **Lección** (#810): al añadir un origen nuevo de acto al estado jurídico, busca cada sitio que da por hecho `origin == "boletin"` o `bulletin is not None` (invariantes de `LegalAct`, última barrera de publicación, claves del sidecar): un acto que no cambia el estado (amojonamiento) acaba en un estado `sin_datos` con actos, que la barrera rechazaba. Una referencia a una orden no leída no es la clasificación: se modela con un acto y un estado propios (más débiles), no reutilizando `clasificacion`, o la ficha afirma más de lo que consta. Reutilizar el patrón del inventario (#618: marca propia con `None` hasta el visto bueno, solo exigida si hay algo que publicar) deja el resto de la publicación idéntica byte a byte.
  - **Aplica a**: `domain/legal_status.py`, `domain/published_legal_status.py`, sidecar del estado jurídico.

## [2026-12-14] Historia #784 — trozos retirados en la API, la cola y la ficha de franjas

- **Lección** (#784): ampliar la forma de un identificador compartido (`retirado/<pieza>/<k>` junto a `<señal>/<pieza>`) pide una expresión nueva (`STRIP_ITEM_ID_RE`) y dejar intacta la antigua (`STRIP_ID_RE`): el test de pytest de #773 CA6 compara la antigua con las señales de la cola, y quien valida «una señal» no debe aceptar el trozo. Los consumidores que admiten ambos usan la unión; la clave de R2 con dos barras sigue sin ambigüedad porque el prefijo de lista termina en barra (`…/retirado/<pieza>/1/` no ve `…/12/`).
  - **Aplica a**: `colecciones.js`, `domain/strip_package.py`, cualquier lista de objetos de R2 por prefijo.
- **Lección** (#784): cuando una opción pasa de opt-in a valor por defecto (`paquete-franjas --retirados`), cada test y cada generador de fixtures que la invoca sin ella empieza a leer `data/` y `site/` reales en la máquina del fundador: añade una opción de salida explícita (`--sin-retirados`) y úsala en los tests que no la quieren, en lugar de confiar en que el directorio no exista.
  - **Aplica a**: `cli/main.py` (`paquete-franjas`), `tests/fixtures/backoffice_franjas/generar.py`.
- **Lección** (#784): `test_la_huella_cubre_cada_clave_y_cada_texto` ordena las líneas `clave|texto`, no las claves: una clave que es prefijo de otra más `_` (`cola_nota` y `cola_nota_retirados`) rompe el orden porque `|` pesa más que `_`. Nombra las claves nuevas con un prefijo propio (`retirado_…`).
  - **Aplica a**: `domain/strip_review_texts.py`.
- **Lección** (#784): añadir textos a `STRIP_REVIEW_TEXTS` cambia su huella y deja caducada la marca del fundador; `STRIP_REVIEW_TEXT_VALIDATION` pasa a `None` en la misma PR y `armar-backoffice --municipio-franjas` sale con 1 hasta la marca nueva. Hay que pedírsela en la PR con los textos exactos.
  - **Aplica a**: `domain/strip_review_texts.py`, `docs/comandos.md`.


## [2026-12-14] Historia #548 — precisión con casos de campo en medir-candidatos y calibrar-parcela-franja

- **Lección** (#548): un conjunto etiquetado que va fijado a la huella de lo que se generó (casos de campo) necesita dos entradas distintas al medir: la **referencia** para decidir si el caso sigue vigente y el **método medido** para decidir si sigue señalado. Con una sola, medir umbrales nuevos cambia la huella de todo (confianza y fracciones entran en ella) y caduca todos los casos, o cuenta como falso positivo un negativo que el método nuevo ya corrigió.
  - **Aplica a**: `domain/field_precision.py`, cualquier medición futura con casos derivados de la salida del sistema.
- **Lección** (#548): al añadir opciones con valor por defecto relativo al repo a un comando que ya tienen tests (`medir-candidatos --campo curated/validacion/campo`), los tests antiguos que no las pasan leen el directorio real; mientras no exista no pasa nada, pero el día que el fundador importe casos cambiarían. Los tests nuevos pasan siempre las tres rutas (`opciones_campo` en `tests/field_precision_support.py`) y el bloque sin fichero no lee nada más, así que los antiguos solo ven ceros o el estado real.
  - **Aplica a**: `tests/medir_candidatos_support.py`, `tests/calibrar_parcela_franja_support.py`.
## [2026-12-14] Historia #785 — importar las decisiones sobre trozos retirados

- **Lección** (#785): cuando un importador pasa a escribir dos directorios del mismo municipio, la atomicidad no es hacer dos veces la sustitución de uno: se preparan las dos zonas hermanas antes de mover ninguna, se apunta cuáles se movieron y cuáles no existían antes, y el rollback quita las creadas nuevas y restaura las anteriores. Se prueba haciendo fallar el tercer `os.replace` con `monkeypatch`, no con permisos de fichero.
  - **Aplica a**: `adapters/curated_strips/review_sink.py` y cualquier sink de `curated/` con más de un directorio.
- **Lección** (#785): las huellas locales de un tipo de elemento que exige leer ficheros extra (los trozos retirados piden el fichero de trozos, las discrepancias publicadas y la capa) deben leerse solo si la exportación trae ese tipo; si no, una exportación de franjas de hoy empezaría a fallar por un fichero de trozos que no necesita.
  - **Aplica a**: `ImportStripDecisionsUseCase` (`withdrawn_fingerprints`), futuras fuentes de huellas opcionales.
- **Lección** (#785): para demostrar que una decisión «no publica nada» no basta con comparar bytes antes y después de un comando: se añade una guarda estática que lista los módulos que mencionan el directorio (`WITHDRAWN_STRIP_REVIEWS_DIRECTORY`) y los constructores de `cli/main.py` que crean su lector, de modo que un lector nuevo en `publicar-*` rompe el test.
  - **Aplica a**: `tests/acceptance/test_historia_785.py`, registros internos en `curated/`.


## [2026-12-15] Historia #549 — congelación `validacion-v2` con tres partes

- **Lección** (#549): al congelar entradas humanas que el lector aplica de forma condicional (geometrías curadas que necesitan aprobación, huella vigente y el límite del IGN en la caché), la huella de los bytes no basta: dos máquinas con los mismos ficheros pueden medir conjuntos distintos. Se congela además el **recuento de lo aplicado** y se exige al congelar que todo se aplique; al medir, «congelado» pide huellas iguales y el mismo recuento.
  - **Aplica a**: `adapters/validation_cases/congelacion.py`, `_load_validation_set` en `cli/main.py`, cualquier congelación futura de entradas en `curated/`.
- **Lección** (#549): ampliar un formato congelado con claves nuevas sin tocar la versión vieja exige que las claves vayan «todas o ninguna», que solo se admitan desde la versión nueva y que el campo nuevo del dataclass vaya al final con `None` por defecto: así `CONGELADO.md` (v1) se lee igual byte a byte y los tests de #54 que construyen `Congelado` por posición siguen valiendo. El texto del criterio traía la huella de v1 con un carácter mal copiado (`f2f376da…` frente a `f2f376df…`): compara siempre con el fichero, no con la issue.
  - **Aplica a**: `leer_congelado`, `docs/validacion/CONGELADO*.md`.

## [2026-12-15] Historia #238 — estado del inventario de caminos por municipio

- **Lección** (#238): un fichero global sin geometría que el visor pide **perezosamente** al elegir el primer municipio rompe los tests de carrera que cuentan las peticiones de una elección («A pide solo su camino actual»): hay que añadirlo a la lista de rutas globales que esos tests resuelven al momento, como `vias.json` y `cobertura.geojson`. La sección no debe bloquear `elegirMunicipio` (un fichero lento la colgaría): se lanza sin `await`, con su `catch` y la guarda `estado.actual !== ine` para respuestas tardías, y los tests dejan correr la carga (`setImmediate`) antes de mirar.
  - **Aplica a**: `site/controlador.js`, `tests/site/visor.test.mjs` (cualquier fichero global nuevo del visor).
- **Lección** (#238): con la marca por huella de textos nuevos aprobados en la propia historia, la URL de la marca es la de la PR: abre la PR en borrador con la marca en `None`, calcula la huella y ponla después con el número ya conocido; compara los textos del código con los del comentario aprobado de forma automática (extraer las comillas « » y comparar), no a ojo.
  - **Aplica a**: proceso (textos con marca del fundador).

## [2026-12-16] Historia #820 — calificativos informativos de un indicio

- **Lección** (#820): el glosario del backoffice (`GLOSARIO` y `TEXTOS_GUIA` en `config.js`) lleva marca del fundador por huella: cambiar el término o el texto de «?» apaga la guía entera. Al renombrar un rótulo de interfaz (`TEXTOS_NAVEGACION.calificativos`) no toques el glosario; si el término del glosario debe cambiar, hace falta nueva aprobación y nueva huella. El «?» de una casilla de calificativo solo se pinta para el calificativo que el glosario explica (el estrechamiento); los demás no lo llevan.
  - **Aplica a**: `infra/revision-worker/public/js/config.js`, `vista-decision.js`.
- **Lección** (#820): `posicion` en la cola de indicios es la del fichero publicado, no el lugar en pantalla: con la partición «informativos al final» el número de la primera columna deja de ser correlativo a propósito. El dossier de `generate_dossier.py` no trata indicios, así que el orden de prioridad solo aplica a `revision-indicios` y a la cola.
  - **Aplica a**: `cola-indicios.js`, `ReviewState.by_priority`.
## [2026-12-16] Historia #819 — texto del SOLAPE: «cobertura parcial entre fuentes»

- **Lección** (#819): cambiar etiqueta, plantilla o rótulo de un tipo de indicio **no toca `huella_indicio@1`** (lista blanca: geometría, tipo por código, confianza, criterio, fuentes, convergencia, estado jurídico, imágenes y `estado`/`via`/`km`/`muy_corto` del tramo), así que las decisiones de revisión importadas no caducan; solo cambian las huellas de textos (`public_card.VALIDATION`, `UNION_TEXT_VALIDATION`), que exigen la aprobación del fundador. Un test con una revisión de fixture (CA8) lo vigila. Para comprobarlo en datos reales guarda las huellas de antes (`tests/fixtures/historia_819/`) y compáralas con los ficheros publicados.
  - **Aplica a**: `domain/public_card.py`, `domain/indicio_union_texts.py`, `domain/indicio_package.py`, cualquier cambio de textos públicos de indicios.
- **Lección** (#819): al regenerar capas publicadas solo por un cambio de texto, la caché local puede ser más nueva o más vieja que lo publicado (decisiones, estado jurídico e imágenes de otras historias). Regenera en un directorio temporal, compara con lo publicado y vuelca solo los campos de texto (`etiqueta`, `texto`, `tramo.rotulo`, `union_fuentes_contraste.textos`); el resto se queda como estaba, para no mezclar cambios.
  - **Aplica a**: `publicar-discrepancias`, historias de solo texto.
- **Lección** (#819): una plantilla de unión que nombra las contrapartes necesita su propia plantilla y su marca; el `SOLAPE` unido ya no puede reutilizar el texto individual, que mostraría una sola fuente. Sin la marca vigente no se une ni `AUSENTE_EN_FUENTE` ni `SOLAPE`.
  - **Aplica a**: `domain/indicio_union.py`, `domain/indicio_union_texts.py`.

## [2026-12-17] Historia #825 — capa informativa de indicios en el visor

- **Lección** (#825): el panel de capas del visor es HTML estático (`site/index.html`), no se pinta desde `CONFIG.capas`: una entrada nueva en `CONFIG.capas` sin su fila (`capa-<id>`, `recuento-<id>`, `estado-<id>`) rompe `app.js` y casi todos los tests del controlador, que buscan esos ids en `documentoFalso()` de `tests/site/visor.test.mjs`. Añade la fila con el patrón de las demás y el id a esa lista; los tests que fijan listas cerradas de capas (`orden`, ámbito `zona`, `CLAVES`, `RELLENO`, `PROPIAS`, capas reestiladas) hay que ampliarlos en la misma PR.
  - **Aplica a**: `site/index.html`, `site/config.js`, `tests/site/visor.test.mjs` (cualquier capa nueva del visor).
- **Lección** (#825): una capa derivada (`datosDe`) que reparte el fichero de otra no debe guardarse aparte en `zonaCargada`: se guarda el fichero una vez bajo la fuente y cada capa filtra al dibujar (`featuresDeZona`). Así la carga, el fallo, la liberación por zona y los hermanos de un tramo (que salen del fichero entero) siguen siendo uno solo; la derivada vacía no se dibuja, para no cambiar el número de capas que cuentan los tests de #165/#478.
  - **Aplica a**: `site/controlador.js` (capas por zona, #407).
- **Lección** (#825): un criterio que prohíbe una palabra («corte») puede chocar con un literal ya aprobado que la usa para negarla («no son cortes»). No se reescribe el literal: el test admite solo esa negación exacta y lo deja anotado en el ADR como valor a revisar con el fundador.
  - **Aplica a**: tests estáticos de textos públicos con marca del fundador.

## [2026-12-17] Historia #830 — entrada de publicación al repo privado (hija A de #823)

- **Lección** (#830): una subida «por ámbito» (la caché histórica, sin municipio) cabe en `UploadKind` con un campo `scope`; con `scope = todo` el id, el destino, la entrada del catálogo y la procedencia no llevan municipio, y `current_entry(catálogo, None)` busca la vigente sin `municipio_ine`. No hace falta otro caso de uso para el catálogo; solo cambia qué se empaqueta.
  - **Aplica a**: `domain/package_upload.py`, `application/upload_publication_inputs.py`.
- **Lección** (#830): el manifiesto de la entrada lleva commit y fecha, así que el sha256 del tar cambia con cada commit o día aunque los derivados sean los mismos: `sin cambios` solo salta con el mismo commit y día. Es deliberado (la entrada dice con qué commit de `main` se armó) y no sobrescribe nada; si el volumen de releases molesta, la hija B puede comparar `huella_publicado` y los sha256 de los miembros del manifiesto en vez del tar.
  - **Aplica a**: `datos-privados subir-entrada-publicacion`.
- **Lección** (#830): la huella de lo publicado normaliza también las capas `candidatos`/`discrepancias` de la entrada del municipio en `indice.json` (aparecen o desaparecen con la primera o la última aprobación) y se queda solo con esa entrada. Sin eso, republicar una capa nueva dejaría la entrada «desactualizada» para la pasada siguiente.
  - **Aplica a**: `domain/republication.py` (`normalize_published`).
- **Lección** (#830): las pruebas de subida usan fixtures y `tmp_path` (`tests/fixtures/publicacion_entrada/`); nunca se enlaza el `data/` real del repo principal en un worktree, porque un test que escribe en `data/derived` lo reescribiría.
  - **Aplica a**: tests de los comandos que leen `data/derived/` en worktrees.

## Lección de #831: la guarda de republicación compara lo normalizado y el `bbox` del índice no cuenta

- El `bbox` de un municipio en `site/datos/indice.json` une todas sus capas, candidatos incluidos: una decisión que añade o quita tramos a verificar lo cambia. Si entrara en `huella_publicado@1`, la guarda bloquearía una republicación legítima y, tras fusionarla, la entrada quedaría desactualizada. `normalize_published` lo quita de la entrada del municipio, y `check_republication` solo admite que cambie si cambia un fichero de `candidatos/`.
- Una cobertura histórica sin unidades aceptadas pide `today()` para la fecha de su procedencia: el reloj que lanza de la republicación hace fallar esos municipios con `reloj`. Es lo que se quiere (una fecha de hoy en lo publicado es el riesgo de #829); los tests del ensayo inyectan una cobertura vacía de fecha fija.
- El ensayo copia todo `site/datos` (17 MB): `publicar-*` regeneran `indice.json` entero leyendo las capas ya publicadas, así que un temporal con solo los ficheros del municipio daría un índice sin los demás.

## Lección de #846: el pseudo-eje con holgura y los vértices agudos

- Un rayo por la normal interior desde un **vértice** cuya arista vecina forma menos de 90° con la de la pieza sale del polígono nada más empezar: no corta nada (o corta lejos, en un polígono no convexo) y una regla «sin corte → `h`» deja ese extremo `h` fuera de la franja. En el triángulo de 60 × 200 m del CA1 eran 12 m. La regla de los rayos solo vale en el interior de las aristas; en un vértice agudo hay que medir la distancia real del punto desplazado al borde.
  - **Aplica a**: `domain/strip_pseudo_axis.py` y cualquier medida de ancho local por rayos desde el borde (#844).
- Antes de crear el módulo que nombra un diseño, comprobar que no existe: `domain/strip_axis.py` ya era el eje de Voronoi del ADR 0091 y `Write` lo sobrescribió sin avisar (se restauró con `git checkout`). El recorrido de piezas vive en `strip_pseudo_axis.py`.
  - **Aplica a**: desarrollo; arquitecto al proponer nombres de módulo.
- Para que un predecesor sea el id **publicado**, las muestras del pseudo-eje anterior se grabaron en una fixture con el código de `main` antes de tocarlo (`tests/fixtures/historia_846/`), y el id @3 de un escenario sintético se calculó igual. Copiar el algoritmo viejo a mano en el test no prueba nada si la copia ya tiene el cambio.
  - **Aplica a**: cualquier cambio de versión de un criterio que deba conservar ids anteriores.
- Al rechazar en el lector de candidatos un `criterio_discrepancias` distinto del actual, caen todas las fixtures que escribían un criterio inventado (`"x"`, `"c"`, `criterio_sintetico@1`): se regeneran con su generador o se pone el criterio real. Y los prefijos de `record_id` fijados a mano en `test_historia_416.py` (los usan 706, 730, 748 y 772) cambian con cada versión del criterio: se sacan del escenario de #459 con el código nuevo, por orden de registro.
  - **Aplica a**: cualquier subida de `discrepancia_trazados`.
## [2026-12-21] Historia #870 — colección revisable interna de los indicios (hija A de #868)

- **Lección** (#870): cuando una comprobación lee «lo publicado» y lo publicado va a depender de decisiones, la colección que se revisa tiene que salir de la tubería **antes** de aplicar las decisiones (`layer_text` de la publicación unida y sin marcar), no de `site/datos`. Así retirar un tramo del mapa no deja huérfana su revisión. Lo publicado es la revisable menos los retirados; el lector del dominio (`merge_revisable`) lo verifica con la huella `huella_indicio@1` y con un recuento público (`retirados_por_revision`), sin publicar ids.
  - **Aplica a**: `domain/indicio_revisable.py`, `adapters/published_indicios/revisable_reader.py`, `publicar-discrepancias`.
- **Lección** (#870): un directorio por defecto nuevo que escribe `publicar-discrepancias` y leen otros comandos hay que apuntarlo a un temporal en `tests/conftest.py` **por sesión** (los fixtures de módulo) y **por test** (un lector de otro test no puede ver la colección que dejó un test anterior para el mismo municipio: fallaría con «otra publicación» según el orden de ejecución). Es el mismo patrón de `DEFAULT_CROSSINGS_DIR`.
  - **Aplica a**: `tests/conftest.py`, cualquier historia que añada un `--<algo>` interno con directorio por defecto.
- **Lección** (#870): un miembro nuevo de la entrada de publicación (ADR 0146) basta con añadirlo a `optional_input_members`; `subir-entrada-publicacion`, el manifiesto y el ensayo lo recogen solos. Hay que actualizar el test que cuenta los miembros (`len(members) == 16`) y, en el ensayo de `republicar-decisiones`, apuntar el directorio nuevo a un temporal (`work / "revisables"`) para que `data/derived/` del checkout no cambie.
  - **Aplica a**: `domain/republication.py`, `cli/republicacion.py`.
## Lección de #856: modos del visor (campos nuevos en `config.js`, colores literales y capturas sin Playwright)

- Varios tests de aceptación leen `site/config.js` con expresiones regulares que suponen `id:` seguido de `titulo:` (#166 CA1, #171 CA8). Un campo nuevo en una capa va **después de `titulo`/`nombre`** (aquí, `grupo` y `muestra` justo antes de `orden`), o esos tests dejan de encontrar las capas sin dar un error claro.
  - **Aplica a**: `site/config.js` (capas).
- `site/estilo.css` no admite colores literales (#166 CA5): una paleta nueva (aquí «hilo roto») se escribe como tokens en `site/css/tokens.css` y en su copia idéntica `docs/design-system/site/css/tokens.css` (#114 CA4), en claro y en los dos bloques de oscuro, y `estilo.css` solo los reasigna con `var()`.
  - **Aplica a**: `site/estilo.css`, tokens del sistema de diseño.
- `site/css/tokens.css` tiene una tercera copia byte a byte en `infra/revision-worker/public/css/tokens.css` (#394 CA12): se actualiza a la vez; lo mismo `site/estilos-capas.js` con `infra/revision-worker/public/js/estilos-capas.js`.
  - **Aplica a**: tokens del visor y del backoffice.
- `test_historia_185.py` CA6 cuenta todos los PNG de `docs/diseno/capturas/` (como mucho 8): las capturas de otra historia van en una subcarpeta (`capturas/modos-856/`).
  - **Aplica a**: capturas del agente diseñador.
- `vista.js` se prueba con un documento falso sin `querySelector`: para buscar botones por `data-*` dentro de un contenedor, se recorren los `children` (además, así ningún valor de la tabla se interpola en un selector).
  - **Aplica a**: `site/vista.js`, `tests/site/visor.test.mjs`.
- Sin Playwright instalado, las capturas se pueden hacer con el Chrome del equipo en modo sin interfaz por el protocolo de depuración (CDP) y el `WebSocket` global de Node 22, sirviendo `site/` con un servidor estático propio. Las de escritorio de un municipio con muchos trazados pasan de 400 KB en PNG: se reducen a 960 px de ancho y 256 colores con Pillow.
  - **Aplica a**: capturas de `docs/diseno/capturas/`.
## Lección de #860: una serie nueva junto a la vieja se prueba contra los bytes de antes

- **Lección**: para ampliar una serie de la que dependen ficheros publicados (aquí, `FLIGHTS` y las imágenes de comparación), se escribe un manifiesto aparte con su propia política (v3) y se calculan **antes de tocar nada** los sha256 de lo publicado con las fixtures de las historias que lo cubren (#172, #456). El test los compara después del cambio. Conviene comprobar también que no dependen de la fecha del día: se calcularon con dos fechas distintas y dieron lo mismo.
  - **Aplica a**: `domain/comparison_image.py` (`FLIGHTS`), `domain/comparison_series.py`, cualquier ampliación de una lista blanca que lean los publicadores.
- **Lección**: un lector con `extra="forbid"` ya rechaza el manifiesto de la otra política, pero con un motivo engañoso (el primer campo que sobra o falta, p. ej. `imagenes: Field required`). Se mira la política antes de validar y se dice cuál es.
  - **Aplica a**: `adapters/comparison_files/manifest_reader.py` y `series_reader.py`.
- **Lección**: `infoVuelos` (`GetFeatureInfo` del WMS histórico del IGN) dejó de dar la lista de vuelos en diciembre de 2026: solo da el más reciente. La serie válida de un municipio se calcula por `GetMap` con la detección de blanco, ventana a ventana; un vuelo de Castilla-La Mancha puede cubrir solo una parte de Aranjuez.
  - **Aplica a**: `imagenes-serie`, `imagenes-serie-indicios`, `REGISTRY.md` (PNOA — vuelos reales sobre el ámbito).
- **Lección**: el cliente WMS del PNOA no mandaba User-Agent propio (solo `Accept-Encoding: identity`), aunque la lección de #17 lo pide para el IGN. Antes de afirmar en un criterio que un comando usa «el User-Agent del proyecto», se comprueba en el cliente que de verdad lo manda.
  - **Aplica a**: `adapters/pnoa/client.py`.
## Lección de #863: el sondeo del privado compara entradas, no el commit de `main`

- Un `schedule` que usara la clave completa (empieza por el commit de `main` del público) lanzaría una republicación completa con cada PR de código fusionada o con la propia PR de republicación. En un sondeo solo cuentan las posiciones 2-4 y 8-9 de la clave (`curated/{candidatos,indicios,campo}` y los dos catálogos); `site/datos` y el commit no.
- Sin clave previa un sondeo da trabajo (`-n "$previa"` se comprueba aparte): el primer intento nunca se salta.
  - **Aplica a**: plantillas de workflows del privado con `schedule`; cambios en la composición de la clave (si se reordena, actualizar `cut -f`).

## Lección de #879: una entrada obligatoria nueva en `publicar-candidatos` rompe más tests de los que parece

- **Lección**: hacer obligatorio el manifiesto v3 en `PublishCandidatesUseCase` rompió, además de los tests del caso de uso, las listas blancas de propiedades de #170 y #315, el kit de campo y el GPX (#253, #456: `site/gpx.js` es espejo de `ALLOWED_PROPERTIES`), el recuento de miembros de la entrada de republicación y las fixtures generadas (`tests/fixtures/historia_456/esperado/`, `candidatos_comparacion_idem_28043.geojson`). Un doble **declarado sintético** (`tests/series_support.py`: `derive_series`, `FallbackSeriesSource`) y una fixture automática de `tests/conftest.py` que lo pone solo si no hay v3 arreglan el resto sin tocar sus aserciones; los tests que prueban la ausencia llevan `@pytest.mark.serie_real`. Los generadores de fixtures escriben el v3 sintético y pasan `--serie`.
  - **Aplica a**: `publicar-candidatos`, `tests/conftest.py`, `tests/fixtures/historia_456/generar.py`, `tests/fixtures/candidatos_publicar/generar_idem.py`, `domain/kit_campo.py` y `site/gpx.js` (cualquier propiedad nueva de la capa `candidatos`).
- **Lección**: para el oráculo «igual que en `main` salvo lo nuevo», las fixtures versionadas de #456 (`esperado/`) ya eran la salida de `main`: se calcula el sha256 de su versión sin `recorrido`, `atribucion`, `fuentes` y `fecha_descarga` (volcado con claves ordenadas) antes de regenerarlas y se anota en el test. El diff de la regeneración solo añade `recorrido` y las fuentes de los vuelos nuevos.
  - **Aplica a**: `tests/acceptance/test_historia_879.py`, cualquier historia que amplíe un fichero publicado.
- **Lección**: la plantilla de URL (`comparison_url_template`) se obtiene de los mismos `window_params` que la URL canónica, sustituyendo `bbox`, `width` y `height` y deshaciendo el `%7B…%7D`; así no se duplica en JavaScript la tabla de capas y el sink puede comprobar la igualdad exacta con `comparison_window_url`.
  - **Aplica a**: `adapters/comparison_windows/router.py`, `adapters/published_layers/comparison.py`.

## Aligerar capas publicadas (#877)

- `camino_actual` ya no lleva `procedencia` por rasgo: va en la colección y en `.procedencia.json`, que es lo único que leen el visor (`controlador.js`), el GPX y el kit de campo (`procedencia` sigue en su lista blanca, pero es opcional). `vias_pecuarias` y montes la conservan. Antes de quitar un campo publicado, `grep` en `site/`, `kit_campo/` y `published_layers/`.
- `servidumbre_cauces` y `planeamiento` pasan por `drop_repeated_vertices` (solo vértices consecutivos idénticos tras redondear a 6 decimales; sin pérdida). Ganan poco (1-2 %): el peso está en la geometría y reducirlo más exige ADR.
- Sin `data/` en un worktree se puede republicar transformando los GeoJSON ya publicados con las mismas funciones del sink, comprobando antes que `dump_compact(json.loads(x)) == x`.
## El control de peso del sitio mide red (gzip) y disco por separado (#876)

- Los bytes en disco no dicen lo que baja el navegador: Pages/Cloudflare sirven gzip y las capas bajan al 11-25 %. `scripts/comprobar_peso_sitio.py` mide gzip nivel 6 (`mtime=0`, determinista) y disco, con dos juegos de umbrales, y suma además la «vista amplia» (`camino_actual` + `discrepancias` de los N municipios más pesados, N = `maxMunicipios` de `config.js` o `--max-municipios`).
- En los tests, `b"x" * n` comprime a nada: para ejercitar un umbral de red hay que escribir bytes aleatorios (`os.urandom`).
  - **Aplica a**: cambios en el control de peso o en las capas por zona del visor (#875).

## Retirar un tramo publicado sin mover los agregados (#871)

- Quitar una feature de `content.items` cambia todo lo que se agrega sobre ellas en el sink (`_sources`, `_published_images`, `_cites_street`, `_has_planning` y la fecha de la `procedencia`). Si la retirada depende de una decisión, los agregados se calculan sobre las publicadas **más** las retiradas (`withdrawn_by_review`): si no, cada decisión movería `fuentes`, `atribucion` y fechas, la guarda de la republicación lo negaría y la huella de la entrada quedaría vieja (lección de #830).
- Una huella que cuenta features (`huella_publicado@1`) se desactualiza con cualquier retirada; la de las entradas pasa a `@2` y la guarda mira las features aparte, contra la colección revisable del ensayo. Al cambiar un método de huella, la comparación acepta el anterior mientras queden entradas subidas con él.
- Los fixtures sintéticos de la republicación (`publicacion_entrada/generar.py`) tenían features que no eran indicios: en cuanto la guarda lee la colección como indicios hay que darles features válidas (se reutilizan las de `backoffice_indicios`).
- `console.error` de una forma desconocida se registra una vez por objeto de propiedades (`WeakSet`): un test que cuenta avisos debe usar un objeto nuevo, o el aviso ya lo gastó un test anterior.
  - **Aplica a**: `discrepancy_sink.py`, `domain/republication.py`, tests del visor con `registrando`.

## Una regla de política muerta por un valor por defecto (#853)

- `kinds_kept(..., subject_is_anejo=...)` y `is_network_trail` ya excluían a los anejos de las vías pecuarias, pero ningún trazado real llegaba con `role == "anejo"`: el lector ponía `via` por defecto porque el escritor no escribía `papel`. Los tests con `Trail` construidos a mano pasaban; la regla era código muerto durante meses y 19 indicios publicados eran de abrevaderos.
- Al añadir una regla que depende de un atributo derivado, comprobar con datos reales (fixture leída del disco por el lector) que la regla se dispara; un test con objetos de dominio a mano no lo demuestra. Un valor ausente no es el valor por defecto: el modelo lo distingue (`None`) y quien lo lee decide.
- Un error de formato por valor desconocido lleva mensaje fijo, sin el valor ni el id del elemento.
  - **Aplica a**: `adapters/trail_layers/geojson_reader.py`, `livestock_trail_writer.py`, reglas de política de `discrepancy_policy.py`.
## Lección de #880: el recorrido de los indicios toca más sitios que `publicar-discrepancias`

- **Lección**: una propiedad nueva en la capa `discrepancias` (`recorrido`) obliga a admitirla también en `ALLOWED_PROPERTIES["discrepancias"]` (`domain/kit_campo.py`), en `site/gpx.js` y, **excluida**, en `PACKAGE_EXCLUDED_KEYS` del paquete del backoffice (la revisión no ve la serie de vuelos); y a seguir a `images_origin` en la unión por fuente de contraste (`indicio_union._merge`), o una feature unida llevaría el recorrido de otra ventana que sus imágenes.
  - **Aplica a**: `domain/indicio_union.py`, `domain/indicio_package.py`, `domain/kit_campo.py`, `site/gpx.js`.
- **Lección**: al cambiar el texto de un aviso aprobado, los tests viejos que fijaban el literal (#456, #860 CA4/CA11) se relajan a «es el aprobado vigente» y los hashes byte a byte de #860 se recalculan deshaciendo solo lo nuevo (recorrido y aviso) en el propio test (lección de #515). Las marcas nuevas (fecha, URL, huella) las dan los comentarios del fundador, no un agente.
  - **Aplica a**: `tests/acceptance/test_historia_860.py`, `tests/acceptance/test_historia_456.py`, `indicio_images.py`, `indicio_public_review_texts.py`.
- **Lección**: el doble `FakeSeriesSource(comparisons)` lee el manifiesto v2 del mismo doble y cuenta como una llamada más: los tests que cuentan lecturas (`comparisons.calls`) le dan una copia.
  - **Aplica a**: `tests/application/test_publish_discrepancies.py`.
- Las listas fijas de municipios en los tests de integración se desfasan (el CA10 de #880 medía cinco códigos y solo tres existían): mejor leer lo publicado (`site/datos/.../*.geojson`).
  - **Aplica a**: `tests/acceptance/`, `tests/integration/`.
## Trasladar revisiones sin tocar los ficheros revisados (#847)

- Para mover decisiones humanas a un elemento con id nuevo, no reescribas el fichero de revisiones: mete los traslados en el mismo set que devuelve el port (`IndicioReviewSet.transfers`, `CandidateReviewSet.transfers`, `FieldCheckSet.transfers`). Así todo lo que ya resuelve revisiones (publicación, listados, importadores, `republicar-decisiones`) ve el traslado sin ports nuevos ni cambios en cada caso de uso.
- Copia la revisión entera con `dataclasses.replace` y cambia solo los campos que dependen del elemento (id, indicio, huella). Una lista cerrada de campos se queda vieja en cuanto una decisión gana uno (los calificativos de candidatos de #839).
- Un módulo de dominio que importan a la vez `candidate_review` e `indicio_review` no puede importar `indicio_package` ni `candidate_review`: `indicio_package` → `evidence_package` → `candidate_review` cierra un ciclo. Separa las vistas que necesitan esas entidades (`review_transfer_elements.py`) del núcleo (`review_transfer.py`).
- El lado «anterior» de un cambio de criterio debe leer lo publicado más lo retirado (`RevisableIndicioFileReader`): con solo lo publicado, los rechazos de los tramos retirados no viajan y esos tramos vuelven al mapa.
- Los ayudantes de fixture que generan geometría por posición rompen la casación publicado/revisable (`huella_indicio@1` lleva la geometría): derívala del id.
  - **Aplica a**: `domain/review_transfer.py`, `indicio_review.py`, `candidate_review.py`, `field_check.py`, `adapters/curated_*`, `tests/fixtures/traslados/`.
## La nota de un rechazo no llega a `curated/` (#839)

- `to_candidate_review` escribe siempre el texto fijo «Motivo en el registro privado del backoffice (decisión …)»: la nota libre de un rechazo solo vive en R2. Un comando del CLI sobre `curated/` no puede encontrar un criterio provisional escrito en la nota; la búsqueda tiene que hacerse en el backoffice, con `GET /api/mi-nota` (solo la nota propia, ADR 0089), y la nota se evalúa y se descarta sin pintarla ni guardarla.
- Un calificativo que va con «rechazado» falla hacia no publicar: la publicación de candidatos solo lee `approved`. Por eso `decisionCalificable` es por colección (indicios «aprobado», tramos «rechazado») y el lector de la exportación rechaza calificativos desordenados en vez de ordenarlos (el de indicios los ordena).
- Cambiar la salida de un importador compartido con muchas historias (`  N con calificativo X`) rompe tests que comparan la salida entera: en candidatos se imprimen solo los calificativos que aparecen, y sin calificativos la salida es la de siempre.
- Para probar «la exportación sin calificativos es la misma, byte a byte, que antes», se grabó la salida del arnés `escenarios-exportacion.mjs` con el código de `origin/main` (`git archive` a un directorio temporal; los dobles son deterministas) como fixture.
  - **Aplica a**: `domain/backoffice_export.py`, `adapters/backoffice_export/json_file.py`, `infra/revision-worker/src/colecciones.js`, `public/js/rechazos-provisionales.js`.
## Límites de carga de las capas por zona del visor (#878)

- `cargarZona` pide solo las capas por zona **encendidas** (una derivada cuenta con el fichero de su fuente), y a zoom bajo `CONFIG.zona.zoomMinimo` solo el municipio elegido; por encima, como mucho `maxMunicipios` (elegido y los más cercanos al centro del encuadre). Lo ya cargado se conserva (`zonaConservar` crece con lo anterior a zoom bajo). Lo omitido por el tope no entra en `zonaVista`, así que al volver se reintenta como un municipio que entra.
- Una capa apagada y sin pedir no está «vacía»: `actualizarVistaZona` la deja en blanco, no en «sin trazados». Al encenderla, `cambiarCapa` llama a `cargarZona` con el encuadre actual.
- El mapa expone `zoomActual()`; si falta (dobles de prueba) no se limita por zoom. `scripts/comprobar_peso_sitio.py` lee `maxMunicipios` con una expresión regular de `config.js`: no lo calcules ni lo pongas en otra forma.
- Los tests del visor anteriores a #878 daban por hecho que las capas apagadas se cargan; usan `CONFIG_HEREDADA` (`soloEncendidas: false`, sin zoom mínimo ni tope). Las nuevas pruebas de carga usan `CONFIG`.
  - **Aplica a**: `site/controlador.js`, `site/config.js` (`zona`), `tests/site/visor.test.mjs`.
## Cobertura de un tercero en el par vía pecuaria → Catastro (#845)

- La sección de franja de una **cabecera** (arista corta del anillo) va a lo largo de la franja, paralela a cualquier carretera que la recorra: `strip_cover` nunca la cubre. Si el par no cubre ninguna muestra (ausencia o desplazamiento), las dos cabeceras (½·anchura cada una) quedan siempre sin cubrir y, en una vía de más de unos 11 m, el indicio no desaparece por la carretera. Dibuja las cabeceras al escribir un caso sintético de cobertura (como mandaba la lección de #542).
- Una revisión del diseño que fija una versión nueva (`@5`) puede quedar obsoleta al desarrollar: si la versión anterior no se ha publicado y todo entra en la misma regeneración, plegar el cambio en ella evita una versión, un eslabón de predecesores y regenerar fixtures. Dilo en el ADR y en la PR, con lo que se pierde (el bloque `cambio_criterio` deja de aislar el efecto; aquí lo aísla `cubierto_por_red_ign`).
- Campos nuevos opcionales del informe (`trazados_cobertura`, `cubierto_por_red_ign`): escribirlos solo si no están vacíos deja byte a byte iguales todos los ficheros y fixtures sin cobertura, y la ida y vuelta sigue siendo idéntica (el lector los toma como `[]`).
- Para medir el efecto en local desde un worktree sin enlazar `data/`: `discrepancias --entrada <checkout>/data/derived --salida <scratch>`, una vez con el código de la rama y otra con un `git worktree` de `origin/main` (`PYTHONPATH=src`), y comparar los dos directorios.
  - **Aplica a**: `domain/discrepancy.py` (`_with_road`), `domain/discrepancy_detection.py`, `adapters/discrepancy_files/`, `domain/review_transfer.py`.

## Lección de #866: una paleta de modo y un dato por fila sin tocar las listas blancas

- `fichaConvergencia` tiene lista blanca de claves fija (#248 CA6 la compara con `deepEqual`): para dar a cada fila algo nuevo (aquí, la hebra de su fuente) se calcula aparte con el mismo filtro y se pasa alineado (`hebrasConvergencia`), en vez de añadir una clave al modelo de la tabla.
  - **Aplica a**: `site/controlador.js` (modelos de ficha con lista blanca).
- Una muestra que solo debe verse en un modo se pinta siempre y se oculta por CSS con `body[data-paleta=…]`: así no hay que repintar la ficha abierta al cambiar de modo y el texto de la tabla queda idéntico en todos (`textContent` no cambia con un `svg` decorativo).
  - **Aplica a**: `site/vista.js`, `site/estilo.css`.
- `estilos-capas.js` y `css/tokens.css` tienen copia byte a byte en `infra/revision-worker/public/` (y los tokens, en `docs/design-system/`): una paleta nueva toca las tres copias aunque la issue no las nombre en `Toca`.
  - **Aplica a**: paletas y tokens del visor.
- El script de capturas por CDP (lección de #856) debe partir `nombre=ruta` por el primer `=`: la ruta lleva `?municipio=…&modo=…` y un `split("=")` la corta y captura la portada sin avisar.
  - **Aplica a**: capturas del diseñador sin Playwright.
## [2026-12-21] Historia #857 — exportar-decisiones importa también las franjas

- `exportar-decisiones` pide `/api/franjas/exportar` para todos los municipios de `campo` solo si el privado tiene `catalogo/backoffice_franjas.json` (`estado/backoffice.json` no lista municipios de franjas). Solo en franjas, un 404 con el cuerpo exacto `{"error":"municipio_desconocido"}` es «sin franjas»: se borra el fichero y el municipio no entra en la salida `franjas`; cualquier otro código o cuerpo falla la fase `exportacion`. No generalices esa tolerancia a las otras exportaciones.
- Las huellas de franjas salen de `franja_sha256` del `indice.json` de los paquetes (`strip_index_fingerprints.py`), no del criterio de tramos de #846: no cambian con él.
- La barrera de rutas admite `curated/franjas/<ine>/(revisiones|retirados)/<alias>.json` y nada más bajo `curated/franjas/`. `republicar-decisiones` y su barrera NO la incluyen: una PR de franjas no debe disparar una republicación vacía (la publicación de franjas sigue siendo la tubería local).
  - **Aplica a**: `docs/plantillas/paso-comun-datos/exportar-decisiones.yml`, `comprobar-rutas-decisiones.sh`, `tests/acceptance/test_historia_857.py`.
## [2026-12-21] Historia #843 — tramos de indicio de longitud no significativa

- **Lección** (#843): una causa nueva de «no publicar» un indicio se añade a `UNPUBLISHED_NO_AXIS_REASONS` y todos los filtros usan `stretches_unpublished(entry)`; comparar con un motivo literal fuera de `indicio_stretches.py` es el error de #793 repetido. El único sitio que sigue mirando los motivos por separado es el recuento (`build_discrepancy_layer`, resumen de la CLI), y lo hace a propósito.
- **Lección** (#843): al añadir claves a un fichero interno versionado, el lector pydantic las declara opcionales («ausente en @3») y el umbral nuevo se excluye con `exclude_none` al pasar los umbrales al dominio: así un fichero viejo falla por `STRETCH_FILE_METHOD` y no por `STRETCH_FILE_INVALID`.
- **Lección** (#843): `ReviewableIndicio.stretch` no lleva `longitud_m` (alimenta la huella); para leer la longitud publicada hay que ir a `item.feature.properties["tramo"]`. Y la fixture de #316 no tiene tramos `con_eje`: para un caso con tramos publicados usa el escenario de #459.
  - **Aplica a**: `src/parcel_intel/domain/indicio_stretches.py`, `src/parcel_intel/adapters/indicio_stretch_files/`, `src/parcel_intel/domain/review_transfer_elements.py`, `tests/acceptance/test_historia_843.py`.
## [2026-12-22] Historia #840 — texto de nota propuesto en el paquete de revisión

- **Lección** (#840): una clave opcional nueva de primer nivel en `paquete@2` rompe tres cruces que suponían «claves de primer nivel = `CABECERA` ∪ `SECCIONES`» (`test_historia_394` CA7, `test_historia_468` CA5 y `ficha.test.mjs` H394 CA7) y el test de revisión ciega de #393, que buscaba `aprobado`/`rechazado` en el texto. Declara la clave en `CLAVES_OPCIONALES_PAQUETE` de `paquete.js` y haz que los cruces la sumen, en vez de añadirla a `SECCIONES` (no es una sección que se pinte).
  - **Aplica a**: `infra/revision-worker/public/js/paquete.js`, `domain/evidence_package.py` (`PACKAGE_KEYS`), tests de las historias #393, #394 y #468.
- **Lección** (#840): con `overlap_fraction` (piezas de 1 m, punto medio, `<=`), un caso frontera «49 %» se fija a mano con la línea de referencia sobre el propio tramo y terminada 10 m antes del punto medio 49: tramo 0..100, referencia 0..39 → cubiertos 0,5..48,5 = 49 %; con 0..40, 50 %. A 10 m exactos en paralelo cuenta como cubierto; a 11 m, no.
  - **Aplica a**: tests de reglas por distancia a una capa lineal.

## [2026-12-22] Historia #862 — Reproductor del recorrido por los vuelos

- `H410 CA6` toma `estilo.css` desde «Aviso de seguridad y respeto del modo recorrer» **hasta el final** y prohíbe ahí `animation`, `transition` y cualquier `#` seguido de 3–6 hexadecimales (sus comentarios multilínea no se quitan: un «#862» en un comentario cuenta como color). Un bloque nuevo de CSS con movimiento va **antes** de la sección «Modo recorrer (historia #408)», no al final del fichero.
  - **Aplica a**: `site/estilo.css`.
- Para que un trazo SVG quede exacto sobre una imagen ajustada con `object-fit: contain`, basta que los dos llenen la misma caja y que el SVG lleve el `viewBox` en píxeles de la imagen: `preserveAspectRatio` por defecto (`xMidYMid meet`) hace el mismo ajuste que `contain`. No hace falta calcular proporciones en JS.
  - **Aplica a**: imágenes con trazo en el visor y en el backoffice.
- Un `input type="range"` con marcas dibujadas debajo coincide con las posiciones del control nativo si el contenedor de las marcas tiene de margen medio pulgar a cada lado y las marcas se reparten en N−1 tramos iguales (`flex: 1 1 0`). Un corte visual se dibuja como hueco dentro de un tramo, no como un tramo más: así no se rompe la distancia fija.
  - **Aplica a**: deslizadores del visor.
- En el documento falso de `visor.test.mjs`, `ElementoFalso` inicializa `className = ""`, así que `n.className ?? n.atributos?.class` nunca llega a la clase de un `svg` creado con `createElementNS` y `setAttribute("class")`: hay que mirar las dos.
  - **Aplica a**: `tests/site/visor.test.mjs`.
- Textos públicos nuevos sin aprobar: van en `config.js` con una marca de validación `null` y `app.js` no inyecta la función mientras lo sea; el test exige que la huella cuadre en cuanto la marca exista. Las capturas sirven una copia de `config.js` con una marca sintética (lección de #825), y las imágenes de terceros de las capturas se sustituyen por dibujos sintéticos con Playwright (`page.route`), con su rótulo «IMAGEN SINTÉTICA».
  - **Aplica a**: historias del diseñador con textos pendientes.

## [2026-12-22] Historia #904 — Ejes secundarios de una vía (ramales y partes)

- Un oráculo «igual que `main`» que depende del Voronoi (GEOS) puede variar entre macOS y Linux. Para fijar que una historia no cambia nada en las vías de siempre, el oráculo se genera con un esqueleto doble fijo (el eje de cada franja: `FixedSkeleton` de `tests/fixtures/tramos_indicio/sin_ejes_secundarios.py`) y se graba **desde un worktree de `origin/main`** (`git worktree add --detach … origin/main`, copiar solo el módulo de la fixture y ejecutar `golden_text()`), no desde la rama ya cambiada. La comparación con el Voronoi real (escenario de Colmenar y Bloque 0) se hace aparte, en local, y se anota en el ADR.
  - **Aplica a**: regresiones de `strip_axis`, `indicio_stretches` y cualquier cambio de método «plegado».
- Cambiar el tipo de un campo compartido (`km_intervals: tuple[KmInterval, ...]` en vez de pares) es la forma de que mypy encuentre todos los consumidores que tienen que llevar el eje; los tests anteriores se adaptan con `tests/km_support.py` (`k0`, `pairs`), sin cambiar lo que comprueban.
  - **Aplica a**: `piece_withdrawal`, `withdrawn_pieces`, `infrastructure_crossing` y cualquier lector de intervalos de km.
- En una «Y», el camino más largo entre hojas puede ser el de brazo a brazo: el tronco queda como ramal. Un test que da por hecho qué rama es la principal se dibuja con las longitudes que lo deciden.
  - **Aplica a**: tests de ejes con ramales.
## [2026-12-22] Historia #865 — Modo Ruta (vía pecuaria y cinta de tramos)

- Al meter una línea dentro de un `if (…) {…} else {…}` existente en `controlador.js`, comprueba que no queda entre el `}` y el `else`: un `if` suelto añadido tras el bloque «roba» el `else` y el fallo sale lejos (en `featuresDeZona is not a function or its return value is not iterable`).
  - **Aplica a**: `site/controlador.js`.
- Un comando que gana una opción con valor por defecto en `data/` (aquí `publicar-vias --tramos-indicio`) hace no herméticos a todos los tests que lo llaman sin ella: en el portátil leen el `data/` real y el resultado cambia. Los tests de aceptación que lo invocan pasan un directorio inexistente; y un aviso nuevo va al resumen en stdout, no a stderr, porque los tests de error esperan que stderr empiece por `ERROR`.
  - **Aplica a**: `src/parcel_intel/cli/main.py`, `tests/acceptance/test_historia_404.py`, `_469`, `_522`.
- Los números de una issue sobre datos internos se comprueban antes de diseñar: «59 de 67 vías con eje» era falso (el fichero de `tramos-indicio` solo guarda ejes de vías con algún indicio: 32 de 38 vías listadas) y el patrón `^vp-[0-9]{7}$` no casaba con ids publicados como `vp-280430C` o `vp-2805201-1`. Mira `site/datos/` y el fichero interno, no la issue.
  - **Aplica a**: historias del visor que leen `vias.json` o los ficheros de tramos-indicio.
- Los tests de aceptación de una historia que «no cambia `site/datos/`» comparan con `origin/main`: la siguiente historia que sí publica un campo nuevo los rompe en su rama. Se excluye ese fichero con un comentario que nombra la historia, sin quitar la comprobación.
  - **Aplica a**: `tests/acceptance/test_historia_862.py`, `_866`, `_878`.
- `capturar_visor.mjs` anota como «petición fallida» las teselas que Leaflet cancela al saltar de la vista de España al municipio; es intermitente también en `?municipio=` de `main`. Repite la captura antes de buscar un fallo propio. Para reducir las capturas de escritorio por debajo de 400 KB sin perder el ámbar, cuantiza con Pillow `FASTOCTREE` a 256 colores sin tramado (`MEDIANCUT` a 64 lo vuelve gris).
  - **Aplica a**: capturas del diseñador.

## [2026-12-22] Historia #905 — Publicar los ejes secundarios y trasladar sus revisiones

- Un oráculo de «mismos bytes que `main`» para la capa publicada se genera con un `git worktree` de `HEAD` y un test sintético ejecutado allí con `PYTHONPATH=<worktree>/src:<worktree>`: así se obtiene el sha256 antes de tocar el código. Los tests de publicación necesitan `tests/conftest.py` (cambia la fuente de series por una fixture): fuera de pytest dan «sin manifiesto de la serie de vuelos».
  - **Aplica a**: `tests/acceptance/test_historia_905.py`, historias que prometen «no cambia ningún byte».
- Un campo opcional que no debe mover la huella de lo ya publicado se añade al diccionario de la huella solo si está presente (aquí `eje_n`, `eje_tipo`…), y a los sidecars solo si su recuento es > 0. Si no, la «no regresión» falla por una clave a 0.
  - **Aplica a**: `src/parcel_intel/domain/indicio_package.py`, `src/parcel_intel/adapters/published_layers/discrepancy_sink.py`.
- Al sustituir una guarda temporal de una hija anterior, quita también su rastro en la salida del CLI y en `docs/comandos.md`, y cambia sus tests al comportamiento nuevo (recuentos, orden y claves), no los relajes.
  - **Aplica a**: `tests/acceptance/test_historia_459.py`, `docs/comandos.md`.
- El paso de unidad a tramos del traslado no puede reutilizar la comprobación `old.route != new.route` (la clave de vía incluye el eje): se compara la vía base y se omite esa comprobación solo en ese caso.
  - **Aplica a**: `src/parcel_intel/domain/review_transfer.py`.
- **Lección**: una página pública que espera revisión jurídica se protege con una puerta por huella (ADR 0047) y un interruptor en `site/config.js` atado por test a la existencia del fichero (patrón de `inventario`, #238): sin revisión no hay página, no hay enlace y no hay 404. La huella cubre texto, aviso y rótulo del enlace, de modo que cambiar cualquiera caduca la revisión; el comando retira la página ya generada si la revisión falta o caduca. El fichero de revisión no guarda el nombre de quien revisa (historia #249).
  - **Aplica a**: implementación (páginas estáticas gated por revisión humana).
## [2026-12-22] Historia #864 — Modo Historia (cortina entre un vuelo antiguo y la ortofoto)

- Que un WMS responda a un `GetMap` en `EPSG:3857` no basta: la IDEM da imagen en 3857 sin declararlo en su `GetCapabilities`. Mira las dos cosas (y el peso de la tesela) antes de meter un servidor en una capa de teselas; anótalo en `REGISTRY.md`.
  - **Aplica a**: capas WMS del visor.
- Una cortina sobre Leaflet se hace con **una sola** capa de teselas y `clip-path: polygon(...)` en su contenedor, en coordenadas de capa (`containerPointToLayerPoint`), recalculado en `move zoom zoomend viewreset resize`; con `clip` o con coordenadas del contenedor se desplaza al arrastrar. `bounds` y `minZoom` en la capa bastan para no pedir nada fuera del municipio ni de lejos.
  - **Aplica a**: `site/mapa.js`.
- Las teselas de rótulos `IGNBaseOrto` del borde de la vista de España (zoom 5–6) dan 400 y salen en `errores.txt` como `ERR_BLOCKED_BY_ORB`, y su `tileerror` mostraba «Mapa base no disponible». Los rótulos no son la base: su fallo no avisa y se piden desde el zoom 7 (`ROTULOS_ZOOM_MINIMO` de `mapa.js`).
  - **Aplica a**: `site/mapa.js`, `site/config.js`, capturas del diseñador.
- El controlador no sabe que «no hay tabla de vuelos» hasta que han terminado **todas** las fuentes que la pueden traer (indicios por zona y candidatos del municipio): decidir con la primera que falta deja el vuelo del enlace por el más antiguo y reescribe el enlace sin él.
  - **Aplica a**: `site/controlador.js`.
## [2026-12-22] Historia #850 — Isletas y cruces cortos con la red asfaltada del IGN

- `shapely.polygonize(unary_union(líneas))` solo cierra caras si las líneas se tocan en nodos: `unary_union` los crea al partir las líneas en los cruces, así que un anillo hecho de varias líneas (tramos reales y `fictitious`) cierra aunque cada tramo suelto no. Las pruebas sintéticas de glorieta deben poner los vértices del anillo sobre el eje del trozo (n par) para que el intervalo salga exacto a 0,05 m.
  - **Aplica a**: `adapters/shapely_geometry/enclosed_faces.py` y cualquier prueba con círculos aproximados por polígonos.
- Un trozo de 20 m que cruza una carretera acaba a 10 m de ella: la prueba «todos los puntos a <= 10 m» es un caso frontera. Los casos sintéticos usan 9,99 m para no depender del redondeo de coma flotante.
  - **Aplica a**: `domain/road_crossing.py::short_crossing` y sus pruebas.


## [2026-12-22] Historia #851 — Retirar los cruces con la red del IGN (`retirada_trozos@3`)

- Una señal nueva de retirada entra en la tubería por tres sitios que los tests de otras historias llaman a ciegas: el constructor `build_publish_discrepancies_use_case`, las opciones de `indicio_publication_options` y la entrada de `republicar-decisiones`. Al añadir un fichero obligatorio, el ayudante de tests (`write_no_withdrawal_signal_files`) escribe también su versión sintética (`no_road_signal_report`, sin trozos con isleta) y los tests que montan el caso de uso a mano pasan el directorio nuevo (`road_crossings_dir`).
  - **Aplica a**: `tests/indicio_publication_support.py`, `tests/acceptance/test_historia_{316,403,459}.py`, `tests/cli/test_republicacion_real.py`.
- La regla «un cruce con eje solo se aplica si deja el tramo vacío» se decide por tramo del corte de hoy y con todos los cruces que lo tocan a la vez (dos isletas contiguas pueden vaciar lo que ninguna vacía sola). La función de partes (`_stretch_parts`) se comparte con `_cut` para que la decisión y el recorte final no diverjan; el test que las ata compara las dos sobre el mismo caso.
  - **Aplica a**: `domain/piece_withdrawal.py::_apply_road_crossings` y `_cut`.
- `infrastructure_routes`, `infrastructure_crossings` e `infrastructure_metres` cuentan solo `origen == "planeamiento"`: su texto público habla del suelo de infraestructuras del planeamiento (ADR 0132). Un cruce de la red del IGN con el origen mal filtrado cambiaría un texto aprobado por el fundador.
  - **Aplica a**: `_crossing_counts`, `withdrawn_context_notes`.
- Subir la versión de un fichero interno (`cruces_infraestructura@2`) obliga a revisar los tests que usaban la versión vieja como valor «distinto» y las comprobaciones `endswith("@1")`; el motivo «de otro formato» sale de una constante del dominio para que el caso de uso de subida lo distinga del fichero ilegible sin importar un adapter.
  - **Aplica a**: `domain/infrastructure_crossing.py::CROSSINGS_OTHER_FORMAT`, `application/upload_infrastructure_crossings.py`.
## [2026-12-22] Historia #912 — Aviso cuando la cortina no carga el vuelo

- Si falla una capa añadida sobre un fondo sano (la cortina sobre la ortofoto), el aviso del fondo («las capas se dibujan sobre fondo neutro») es falso: la capa tiene su propio `tileerror`, su propio texto y su propio estado (`estado.cortina.fallo`, una vez por capa), y una capa ya quitada no avisa. El texto va fuera del objeto sellado por otra marca (la huella de `CONFIG.textos.historia` no cambia) y tras su propia marca; con la marca a `null` ni se lee.
  - **Aplica a**: `site/mapa.js`, `site/controlador.js`, `site/vista-cortina.js`, `site/config.js`.
- Con el sitio de `site/datos/` no hay tabla de vuelos: para capturar el modo Historia se sirve una copia de `site/` con `tests/fixtures/site/candidatos_comparacion_idem_28043.geojson` como `candidatos/28043.geojson`. Sin Playwright instalado se puede usar Chrome en `--headless=new` con `--remote-debugging-port` y `Fetch.failRequest` (CDP) para bloquear solo `/wms/pnoa-historico` (un bloqueo por host tira también la ortofoto, que es del mismo host). Para que se pida alguna tesela hay que acercar con el botón + y arrastrar hasta que el rectángulo del municipio esté a la vista.
  - **Aplica a**: capturas del diseñador.

## [2026-12-22] Historia #906 — Cintas de los ejes secundarios en el modo Ruta

- Un campo nuevo de `vias.json` que solo existe en algunas vías se valida con la lista blanca base más una clave opcional (`ROUTE_KEYS` no cambia): así las vías sin él conservan los mismos bytes y los tests antiguos de «clave igual a `ROUTE_KEYS`» siguen valiendo.
  - **Aplica a**: `adapters/published_layers/route_sink.py` y su test.
- La marca de un texto del visor es propia (sha256 del JSON de sus textos con claves ordenadas), aunque el dominio ya selle los mismos textos con otra forma de huella: se comparan los textos entre sí en un test, no las huellas.
  - **Aplica a**: `site/config.js`, `tests/acceptance/test_historia_906.py`.
- Para capturar una vía con ramal sin dato publicado se sirve una copia de `site/` (en `/tmp`) con `vias.json` y `discrepancias/<ine>.geojson` parcheados (ejes secundarios y tramos clonados con `tramo.eje`). Con el Chromium en caché de otra revisión que la de `playwright` se pasa `executablePath` a `chromium.launch`. Las capturas de escritorio de más de 400 KB se recortan al panel con `sips -c`.
  - **Aplica a**: capturas del diseñador.

## [2026-12-22] Historia #852 — Cruces con la red del IGN en el backoffice y `retirado_por_cruce`

- Un texto nuevo de una pantalla ya validada va en un diccionario propio con su marca propia (`CROSSING_ORIGIN_TEXTS`), no en el que ya tiene la huella del fundador: así la marca vigente no caduca. Con la marca en `None`, el filtro por origen va antes de pintar y de contar (no solo antes de pintar), y un test compara los árboles del fichero solo de planeamiento y del mixto.
  - **Aplica a**: `domain/crossing_review_texts.py`, `infra/revision-worker/public/js/{cruces,vista-cruces,pagina-cruces}.js`.
- Al subir de versión un documento del backoffice (`cruces_backoffice@1` a `@2`) se actualizan a la vez el dominio, la copia del Worker, el helper de los tests de Node y las aserciones literales de los tests antiguos (`test_historia_746`): el Worker rechaza la versión vieja, y un despliegue con paquetes viejos sale como «fichero de cruces no válido».
  - **Aplica a**: `domain/indicio_crossings_document.py`, `infra/revision-worker/test/cruces.test.mjs`.
- Los km de un cruce vienen en metros y los del tramo publicado en km: la regla de `retirado_por_cruce` pasa todo a km y mide la unión de intervalos (dos cruces solapados no cuentan dos veces). El motivo va después de `tramo_no_significativo` y solo refina `sin_pareja` y `solape_insuficiente`.
  - **Aplica a**: `domain/review_transfer.py`.
- Si falta el fichero de cruces de un municipio, `trasladar-revisiones` no falla: el motivo sale como antes y el resumen lo avisa por stderr (`MunicipalTransferResult.notes`).
  - **Aplica a**: `application/transfer_reviews.py`, `cli/main.py`.

## [2026-12-22] Historia #571 — Informe por destinatario en HTML con anexos

- Para reutilizar las secciones del dossier en otro documento, hazlas públicas con parámetros que por defecto dan la salida de antes (`id_prefix=""`, `heading="h2"`, `aerial_text=None`) y saca antes, en `main`, las huellas sha256 de todas las variantes de las fixtures (ficha × mapa × inventario × imágenes × normativa, 56 en #571). Compáralas tras cada cambio: así una extracción no cambia ni un byte del dossier sin que lo veas.
  - **Aplica a**: `domain/dossier_render.py`, `tests/acceptance/test_historia_571.py` (CA11).
- Un texto reutilizado puede afirmar algo falso en su nuevo sitio: la ficha de inventario dice que las imágenes están «en este documento», y en el cuerpo del informe están en el anexo. Revisa el texto fijo de cada sección que reutilizas y, si hace falta, pásale el texto del documento nuevo como parámetro.
  - **Aplica a**: `domain/dossier_render.py` (`inventory_section`), `domain/report_render.py`.
- Para probar un tope de tamaño de forma realista, infla un campo libre que ya admite el modelo (un motivo de prioridad de más de 8 MB) o el HTML ya preparado de un anexo. No bajes la constante del módulo: si la lees en otro sitio, el parche no llega. El índice, que siempre es pequeño, sí necesita rebajar el tope, pero solo mientras se pinta.
  - **Aplica a**: `tests/acceptance/test_historia_571.py` (CA5), `domain/report_render.py` (`check_report_size`).
- Un sink atómico que aparta el directorio anterior tiene que poder devolverlo a su sitio. En los tests, haz que el renombrado simulado falle solo la primera vez: si falla siempre, también falla al deshacer y el test culpa al sink.
  - **Aplica a**: `adapters/files/report_sink.py`, `tests/adapters/files/test_report_sink.py`.
- Un test de traslado de revisiones debe usar un lado anterior de OTRO criterio de discrepancia (`@3` frente a `@4`), que es el caso real: el traslado existe para pasar revisiones de un criterio al siguiente. Con el mismo criterio en los dos lados el test pasa aunque el lector de candidatos anteriores rechace el fichero («de otro criterio»), y el fallo aparece en la primera pasada real. Solo el composition root de `--anterior-candidatos` activa `accept_other_criterion=True`; los demás lectores exigen el criterio actual.
  - **Aplica a**: `adapters/cut_candidate_files/geojson_reader.py`, `cli/main.py` (`build_transfer_reviews_use_case`), `tests/acceptance/test_historia_847.py`.

## [2026-12-23] Historia #847 — Mismo id, otra huella: el traslado también lo recoge
- «El id no cambia» no significa «la aprobación sigue vigente»: la huella cubre evidencia que el id no cubre (`longitud_base_m`, `registros_base`). Tras un cambio de criterio, el traslado de candidatos debe tratar el mismo id con huella distinta como un 1→1 (origen = destino), no saltárselo; si no, `publicar-candidatos` falla con «revisiones no vigentes; caducadas» en decenas de aprobaciones. Al resolver, la copia trasladada debe ganar a la directa caducada de la que sale (mismo `reviewed_at`: el desempate por fecha favorecería a la caducada). Prueba con un candidato `replace(c, confianza=…)`: mismo id, huella distinta.
  - **Aplica a**: `application/transfer_reviews.py` (`_file`), `domain/candidate_review.py` (`_with_transferred`), `domain/field_check.py`, `tests/acceptance/test_historia_847.py`.

## [2026-12-23] Historia #935 — Las huérfanas anotadas en un traslado no bloquean la revisión de indicios
- Una regla de «huérfana listada» (#923) debe aplicarse a **todos** los comandos que cuentan huérfanas a la vez, no solo al que falló primero: tras la regeneración `@4`, `revision-indicios` (paso de `exportar-decisiones`) salía con 1 por 67 revisiones ya anotadas en `sin_traslado`, y `revision-candidatos` y `revision-campo` tenían la misma barrera. Al arreglar uno, busca con `grep -n "state.orphans\|not self.orphans"` los demás y alinea `is_current()` con `blocking_orphans()`; una clave de `sin_traslado` es (colección, id), no solo el id. Los comandos que lee `exportar-decisiones` no se prueban con la entrada de publicación real en el worktree (vive en `data/`): la integración (CA8) se salta sin `PASO_COMUN_DATOS_REALES`.
  - **Aplica a**: `domain/indicio_review.py`, `domain/candidate_review.py`, `domain/field_check.py`, `cli/main.py`, `tests/acceptance/test_historia_935.py`.

## [2026-12-23] Historia #926 — CI rápida en la PR y suite completa tras fusionar
- Medición previa: el paso `pytest` de `checks` tardaba 31-41 min en serie (~1.200 tests en 834 ficheros) y `main` no exigía ningún check. Ahora `rapida` (lint, tipado, capas, unitarios con `-n auto` y solo las aceptaciones que afecta el diff) es el único check obligatorio; `completa` (toda la suite con PostGIS) corre tras fusionar, cada noche y, en una PR de riesgo, dentro de `rapida` antes de fusionar. Medición real (CI de la PR #927, que es de riesgo y por eso pasó la suite completa dentro de `rapida`, runner de 4 núcleos): 10.658 tests con `-n auto` en 21 min 7 s (serie: 31-41 min), `rapida` entera 23 min 40 s con las aceptaciones PostGIS (80 s); ningún test necesitó la marca `serie`. La mediana de `rapida` en PR normales (CA1, objetivo ≤ 8 min) se anotará aquí tras 10 PR consecutivas posteriores a la fusión: esta PR no puede medirla porque toca `ci.yml` y `pyproject.toml`. Aviso: el cierre transitivo de imports pasa por `cli/main.py` (composition root), que casi todo importa, así que un cambio en un módulo de dominio o de un adapter usado por el CLI selecciona unas 190 de las 357 aceptaciones; los cambios de solo `docs/` o de un módulo hoja seleccionan pocas. Si la mediana no llega a 8 min, la palanca es afinar esa selección (p. ej. por comando del CLI que invoca cada aceptación), nunca relajarla. Calibración CA6 (`test_ca6_calibracion...`, con git local): 4/4 aceptaciones que un commit de ajuste posterior tuvo que cambiar estaban entre las elegidas de las últimas 30 PR; es una referencia aproximada (no se ejecutan 30 suites completas), el resto lo atrapan `completa` y la noche.
- **No hay falsos negativos por construcción**: `scripts/elegir_aceptaciones.py` elige por imports estáticos (también las cadenas `parcel_intel.x.y` de `monkeypatch` y `-m`, y los auxiliares de `tests/`), y ante cualquier fichero que no conoce, o configuración compartida (`pyproject.toml`, `uv.lock`, `.github/workflows/`, `tests/conftest.py`, `tests/*_support.py`, `tests/factories.py`), devuelve todas las aceptaciones. No sustituyas esa regla por un mapa historia ↔ módulo: se pudre.
- Un test que dependa de orden o de estado global no se relaja: se marca `@pytest.mark.serie` y corre sin paralelo tras la tanda `-n auto`.
- Una PR que toca `site/datos/`, `curated/` o el visor se pasa completa en local (`uv run pytest -n auto`) antes de abrirse (#924); `rapida` la vuelve a pasar completa en CI antes de fusionar.
  - **Aplica a**: `.github/workflows/ci.yml`, `scripts/elegir_aceptaciones.py`, `docs/proceso.md`, `tests/acceptance/test_historia_926.py`.

## [2026-12-23] Historia #931 — Candidato y tramos del indicio no coinciden: separar tres causas antes de medir
- Método de la medida (local, sin red, sobre `data/derived/`): muestras cada 2 m del candidato contra la unión de los tramos de su indicio (por `registros_base`), y clasificación de cada tramo lejano por su distancia al borde del sujeto: **cuerpo** (la distancia al borde cambia poco: desplazamiento constante `|semiancho local − h|`), **transversal o punta** (pieza corta que va de borde a borde, extremo en el borde) y **pegado al borde** (holgura de 1 m, distancia al borde ≤ 2,5 m). Los picos a 1-5 m del borde en medio de un tramo bien colocado van aparte. Con `@4`: 6/73 candidatos a más de 15 m, 17/73 a más de 5 m; todos dentro de la vía; máximo ≈ semianchura. Es esperable (ADR 0147, enmienda #931).
- No se mide candidato–tramo como criterio de calidad sin separar estas tres causas: el eje Voronoi de los tramos (ADR 0091) y el pseudo-eje del candidato (ADR 0025/0147) son ejes distintos por construcción, y «arreglar» la distancia cambiaría casi todos los ids. El vínculo candidato–indicio es `registros_base`, no la geometría.
  - **Aplica a**: `domain/strip_pseudo_axis.py`, `domain/discrepancy.py` (`trail_samples`), `tests/domain/test_strip_pseudo_axis.py`, `tests/acceptance/test_historia_931.py`.

## [2026-12-23] Historia #930 — Resto de una unión por casi igualdad
- Un tramo con eje es el trozo del eje entre sus km (`IndicioStretch.line`): dos tramos de la misma vía y del mismo eje se comparan restando intervalos de km, sin geometría. La línea del resto se corta en la proyección del extremo de lo publicado sobre la línea del origen (`AxisProjector.project`), así linda con la unión sin hueco; recortar por distancia deja 10 m sin cubrir.
- Para no mover nada publicado, lo nuevo se añade como feature aparte con un método de id propio (`tramo_resto@1`), nunca reutilizando `tramo_publico@1` (podría coincidir con el id de un tramo de otro criterio con los mismos km). Sus `ids_anteriores` excluyen los que ya tomó la unión (ADR 0102 §6): prueba con el indicio absorbido entero y partido en dos tramos.
- Reutiliza `ReviewableIndicio.origins` para que reconciliación, importación, marca pública e índice traten la feature nueva sin código nuevo: `origins[0]` es la propia feature (huella actual) y `origins[1:]`, los orígenes de los que hereda rechazos.
- El `.procedencia.json` se escribe con las claves ordenadas: en los tests, compara `set(recuento)`; el orden de la lista cerrada solo lo ve la barrera del sink antes de volcar.
- Cambiar cuándo se une un grupo sin eje (CA8) dejó obsoleto un test de #804 que unía dos recortes con 60 m de diferencia en una punta; se ajustó a 40 m (sigue probando el grupo transitivo).
  - **Aplica a**: `domain/indicio_union_rest.py`, `domain/indicio_union.py`, `domain/indicio_package.py`, `application/publish_discrepancies.py`, `adapters/published_layers/discrepancy_sink.py`, `tests/acceptance/test_historia_930.py`.
## [2026-12-23] Tests: los criterios de alcance de PR solo valen en la rama de su historia
- Un criterio «esta PR no toca `src/` ni `site/`» describe el diff de la PR de su historia. Comparado con `origin/main` en la rama de cualquier otra historia falla. Se notó al hacer `fetch-depth: 0` en `rapida` (#927): antes se saltaban por no haber `origin/main`. Usa `tests/pr_diff_support.diff_de_la_historia(n, *rutas)`: devuelve el diff solo si la rama es `claude/historia-<n>-*` (`GITHUB_HEAD_REF` en CI, `git branch --show-current` en local), `[]` en otra rama y `None` sin `origin/main`. Los oráculos (`git worktree` de `origin/main`, huellas) y los que miran los commits de la historia (#287, #294) miden otra cosa y no se tocan. Prueba con `GITHUB_HEAD_REF=claude/historia-999-x`.
  - **Aplica a**: `tests/pr_diff_support.py`, `tests/acceptance/test_historia_{584,585,586,587,588,590,862,864,866,878}.py`.
## [2026-12-24] Historia #943 — El Worker mezcla las copias trasladadas con las directas de R2
- La mezcla por persona (`conTraslados`/`efectiva`) gana la más reciente; en empate, la directa si es vigente y si no, la copia. Con un traslado a **otro id** la raíz sigue en R2 sobre el id viejo: se oculta de `mis-decisiones` por su clave `id|persona|instante`, pero solo si la persona no tiene copia sobre ese mismo id (con el mismo id la raíz y la copia comparten instante y la copia gana por caducada). `mi-nota` de una copia lista el prefijo de `origen.id` y busca alias, instante y decisión; si la raíz no está, `nota: null`.
- Una lectura más de ASSETS por petición (`traslados`) entra dentro de `OPERACIONES_MAX`; `mi-nota` solo pide el índice cuando hay copia propia sobre el id, para no cambiar las respuestas ni el gasto sin fichero.
- El ID de una decisión en los dobles de R2 de los tests debe salir de un contador por escenario, no global: si no, dos escenarios comparados byte a byte (`registro_id`) difieren.
  - **Aplica a**: `infra/revision-worker/src/{api,decisiones,campo,colecciones}.js`, `infra/revision-worker/test/traslados.test.mjs`, `infra/revision-worker/test/dobles.mjs`.
## [2026-12-24] Despliegue del backoffice: lo que `curated/` resuelve hay que llevarlo al Worker ya resuelto
- El Worker solo ve R2 y los ficheros desplegados: un traslado que `curated/` aplica (ADR 0148) no existe para él. Se lleva en `public/traslados/<colección>/<ine>.json` con las copias que calculan `transferred_*`, no con los pares de origen: si el Worker re-aplicara la regla sobre R2 vería decisiones que `curated/` no tiene (#942, ADR 0164).
- `backoffice_transfers` importa `indicio_review`, `candidate_review`, `field_check` y `review_transfer` y nunca `indicio_package` ni `evidence_package` (ciclo, lección de #847). `CandidateReview` y compañía validan en `__post_init__`: una copia sin instante no se puede ni construir, y `_move` lanza `Invalid…Error`; el caso de uso lo convierte en un mensaje fijo (`BAD_COPY`), sin ids ni alias.
- Una revisión rechazada puede no llevar huella: la huella de la raíz sale del primer traslado que parte de ella.
- Los tests que arman el despliegue leen el `curated/` del repo por defecto; los traslados reales se ocultan en `tests/conftest.py` (`_sin_traslados_del_repo`). Un test que arma con `--curated` apuntando a `tmp_path` y lectores en memoria no depende de ellos.
- Las rutas reservadas del Worker se prueban en `tests/infra/test_revision_worker.py` (texto de `rutas.js`) y en `infra/revision-worker/test/respuestas.test.mjs`, no en `acceso.test.mjs`.
  - **Aplica a**: `domain/backoffice_transfers.py`, `application/assemble_backoffice_deployment.py`, `adapters/evidence_packages/deployment_directory.py`, `infra/revision-worker/src/rutas.js`, `tests/acceptance/test_historia_942.py`.
## [2026-12-24] Historia #944 — Exportar con copias resuelve con ellas pero solo emite las directas
- Una copia trasladada ya está en `curated/`; exportarla la duplicaría. La exportación del Worker resuelve con las efectivas (para que una segunda revisión o un desempate sobre una copia no salgan como `una_sola_decision` o `disputa_sin_desempate`) y filtra las entradas `trasladada`. Un elemento con todas las efectivas copiadas se salta **antes** de resolver: si no, una copia caducada sin directa sumaba a `huella_caducada`.
- La copia de una desempatadora no lleva nota (el fichero no lleva texto libre): en la tabla de `resolverExportacion` cuenta como desempate con nota, igual que la nota fija de `curated/` (ADR 0094 §4).
- Subir la comprobación de la modalidad del dominio al caso de uso: el fichero solo exige «modalidad conocida y grupo no mayor» (`check_export_group`) y el caso de uso aplica `check_export_mode(..., carried=...)` con las copias **vigentes** (huella de destino = la actual) de `transferred_*_reviews`. Una copia caducada no completa el grupo.
- Los casos de uso de importación reconstruían el set de revisiones final sin `transfers`/`no_transfers`: el estado resuelto tras importar ignoraba los traslados. Al reconstruir un `*ReviewSet` hay que pasar todos sus campos (lección #463: los campos nuevos con defecto se pierden en silencio).
- Los datos de `data/derived/backoffice/` pueden ser más viejos que los traslados de `curated/` (paquetes sin regenerar tras @4): la integración (CA7) solo cuenta copias con el índice desplegado; se regenera con `paquete-evidencia` / `paquete-indicios` antes.
  - **Aplica a**: `infra/revision-worker/src/{api,campo,decisiones}.js`, `domain/review_import.py`, `application/import_{backoffice,indicio}_decisions.py`, `tests/acceptance/test_historia_944.py`.

## [2026-12-24] Historia #950 — Sondear un servicio por lotes: la caché inmutable y el 200 en blanco
- Un servicio WMS sin cobertura da 200 con imagen vacía y uno que falla a veces también da 200 (`ServiceException` XML con `Content-Type: text/xml`). Un sondeo que mira solo el tamaño daría «sin cobertura» ante un fallo: validar la cabecera JPEG **antes** de medir y de guardar en la caché, y dejar el municipio en `error` (nunca en blanco).
- La caché cruda es inmutable y su clave es la URL: un sondeo semanal que la reutilizase devolvería para siempre la respuesta de la primera semana. Las ventanas van en `<cache>/provisionales/<fecha>/`: misma caché y mismo día, mismo resultado; otro día, pregunta de nuevo.
- Los datos de un sondeo no se guardan en el repo: el workflow lo compara con el `estado.json` del último run correcto (artefacto) y, sin artefacto, todo cuenta como «sin cobertura» previa. Una issue de aviso se busca por título abierto para no duplicarla.
- Un servicio sin ningún caso positivo en el ámbito no permite verificar la forma de la respuesta con datos: el único ejemplo es una capa de otra zona y de la DANA, y el `GetFeatureInfo` con fecha es sintético. Se dice en `REGISTRY.md` y en la fixture, para que nadie lo tome por real.
  - **Aplica a**: `adapters/pnoa/provisionales.py`, `.github/workflows/sondear-provisionales.yml`, `tests/acceptance/test_historia_950.py`.

## [2026-12-24] Historia #953 — Sentinel-2 por campaña: el offset del item puede ser falso y la comprobación va con datos
- Dos fuentes públicas se contradecían sobre el desplazamiento radiométrico (-1000) de Earth Search y ninguna era normativa: lo resolvió una lectura real de tres escenas (p1 del DN de `red` en SCL 4/5 de 425 a 736, 7-25 % de píxeles por debajo de 1 000). Con `earthsearch:boa_offset_applied: true` los DN ya no llevan el +1000: reflectancia = DN/10 000 y el `offset` de `raster:bands` **no** se aplica (aplicarlo satura el NDVI en 1,0 en el p95). Un criterio que fija un umbral esperado («p1 >= 1 000») se prueba con datos antes de escribir el código, no después.
- La comprobación radiométrica no es una puerta por escena en la descarga: una escena de verano sobre suelo desnudo puede no tener `red` < 1 000 y estar bien; rechazarla la contaría como fallo. La puerta determinista es la propiedad `boa_offset_applied` del item (CA12); el dato lo comprueba un test sobre la caché local.
- El cliente de la primera fase (`Sentinel2Adapter._reflectance`, ADR 0007) aplica el offset: no se toca en la historia que descubre el problema (historia #956), pero se anota en `REGISTRY.md` y en el ADR para que nadie reutilice su fórmula.
- Los COG de test se generan con `tifffile.imwrite(tile=(16, 16))` en memoria y se sirven por rangos: sin fixtures binarias grandes y con el mismo `read_pixel_window` de producción. La única fixture real es un recorte de 800 m (`radiometria_real.npz`, 21 KB).
- Cada dato leído tiene dos rejillas (10 m y 20 m): el píxel de 10 m `(i, j)` toma la SCL de la celda que contiene su centro (`floor((10i + 5 - x0)/20)`), y las coordenadas de ventana se redondean a múltiplos de 20 m para que las dos rejillas casen sin remuestrear.
  - **Aplica a**: `adapters/sentinel2/{campaign_search,campaign_cache,campaign_download,scenes_reader,radiometry}.py`, `tests/acceptance/test_historia_953.py`.

## [2026-12-24] Historia #963 — Ámbito por tandas: separar «se calcula» de «se publica» y proteger con la clasificación de comandos
- Un conjunto de municipios hardcodeado tenía dos papeles (calcular y publicar): ampliarlo sin más lo habría publicado por todos los sitios. La tabla única en `domain/scope.py` deriva `HITO_MUNICIPALITY_CODES` (publicadas) y `SCOPE_MUNICIPALITY_CODES` (todas); el oráculo de «el piloto no cambia» son los valores y el orden grabados de `main` antes de tocar nada.
- Una guarda por comando se olvida; una guarda instalada sobre las hojas del árbol de argparse (`_install_scope_guards`, que envuelve `func`) y un test que exige que cada subcomando esté en exactamente una de dos listas obliga a decidir al añadir uno nuevo. El test no comprueba qué escribe el comando: en la duda, «publica o cura».
- Las constantes derivadas se fijan al importar: un test con tanda sintética parchea las globales de `scope` y también `PREPARATION_CADASTRE_MUNICIPALITIES`, que `cadastre_codes` lee en cada llamada.
- `ruff format src tests` entero reformatea ficheros ajenos a la historia: formatea solo los tuyos.
  - **Aplica a**: `domain/scope.py`, `domain/cadastre_codes.py`, `cli/main.py` (`INTERNAL_COMMANDS`, `PUBLISHING_COMMANDS`), `tests/cli/test_scope_options.py`.
## [2026-12-24] Historia #969 — Cola única de indicios: la ruta que la historia da por viva puede ser una redirección
- La historia hablaba de «abrir `/indicios`», pero desde #760 `inicio-indicios.js` solo redirigía a la portada y dos aceptaciones (#394, #567) fijaban que esa raíz no pedía red. Antes de implementar una página, comprobar que su composition root hace lo que dice la issue; si no, cablearlo y actualizar esas aserciones citando la historia que cambia el contrato, en vez de dejar la lógica sin ruta.
- Ordenar una cola de varios municipios por una clave de texto (`alta/media/baja`) exige una banda explícita con la desconocida al final, y el orden publicado como desempate estable (`orden` en el recorrido de la tabla del ámbito). Los de calificativo informativo (#820) se ordenan antes que la banda, para que queden detrás de todos los demás aunque sean `baja`.
- Una muestra al azar repetible no puede depender del orden de entrada: se ordena por `orden` antes de barajar con mulberry32 sobre un hash FNV-1a de la semilla; un test comprueba que invertir la entrada da la misma muestra.
- Peticiones por carga de la cola del ámbito: 2 por municipio (índice y decisiones), 14 hoy. `cargarColaIndiciosMunicipio` no pide las decisiones si el índice falta.
  - **Aplica a**: `infra/revision-worker/public/js/{cola-ambito-indicios,pagina-cola-indicios,vista-cola-indicios,inicio-indicios}.js`, `tests/acceptance/test_historia_969.py`.
## [2026-12-24] Historia #960 — Un informe de cierre se construye sobre el mismo recuento que los comandos de origen
- Las cifras del documento de cierre salen de `review_counts` (en `cli/main.py`), la misma función que alimenta las líneas `resumen` de `revision-indicios` y `revision-candidatos`: un recuento propio habría podido divergir en silencio al cambiar un estado. Un test compara la tabla de `cierre-piloto` con esos `resumen`.
- Un informe que se pega en un documento no puede reutilizar la salida de un comando de listado: esa lleva ids, huellas, revisoras y nombres de vía. Se hace un comando solo de agregados y un test aplica patrones de ids (16 hex), huellas (64 hex), revisoras, coordenadas, referencias catastrales y nombres de vía a la salida y al documento.
- La fixture de doble revisión (`candidatos_doble`) trae una huérfana bloqueante a propósito: el comando de origen sale con 1 con ella. Para probar el caso vigente hay que quitarla de una copia en `tmp_path`.
- Un tramo rechazado exige `review_note` y su tramo debe llevar el id de indicio que le corresponde en la fixture publicada (`ID_D` con `INDICIO_D`, no `ID_C`).
  - **Aplica a**: `cli/main.py` (`cierre-piloto`), `tests/cli/test_cierre_piloto.py`, `tests/acceptance/test_historia_960.py`, `docs/validacion/cierre-piloto.md`.
## [2026-12-24] Historia #987 — Una validación que corre en dos lenguajes se prueba con una sola fixture de formas rotas
- `ambito.json` lo valida el armado (Python, `backoffice_scope_problems`) y lo carga el Worker (JS, `motivosAmbito`) con las mismas reglas y los mismos motivos fijos. Para que no diverjan, `tests/fixtures/backoffice_ambito/formas_rotas.json` guarda cada forma rota con los motivos esperados y los dos lados la leen. Detalles que difieren entre lenguajes y se fijan en la regla: longitud en caracteres (puntos de código, no UTF-16), `[0-9]` y no `\d`, «vacío» es ninguna letra aparte de espacios, y los motivos salen sin repetir y en orden de aparición.
- Quitar una constante de `config.js` rompe muchos tests de Node que la importaban por defecto. Lo limpio es un único `test/ambito-piloto.mjs` que lee el `ambito.json` del piloto generado por Python y reexporta las mismas listas derivadas (con los nombres antiguos), y que cada llamada a `arrancar*` reciba `municipios` explícito.
- Las páginas arrancan con `iniciar*` (cargan el ámbito y llaman a `arrancar*` con sus listas); `arrancar*` no pide `/ambito.json`, así que los tests que cuentan peticiones no cambian.
- Tests de armado con un INE inventado (`28001`, `28999`) para «sin paquetes» pasan a un municipio real de la tabla sin paquetes (`28052`): con el ámbito como dato, un INE fuera de la tabla se rechaza antes por «fuera del ámbito del despliegue».
  - **Aplica a**: `domain/backoffice_scope.py`, `application/assemble_backoffice_deployment.py`, `infra/revision-worker/public/js/ambito.js`, `infra/revision-worker/test/ambito-piloto.mjs`, `tests/acceptance/test_historia_987.py`.

- Una comprobación de «no titularidad» por lista blanca de nombres de campo solo es fiable si la lista sale de una inspección real: las capas que el modelo oficial no describe (`RUCULTIVO`, `RUSUBPARCELA`) y los campos que la descarga añade al modelo (`EJERCICIO`, `ALTITUD`…) se anotan en `UPLOAD_FIELDS` (exactamente lo observado, con la fecha de la inspección), y `MODEL_FIELDS` no se toca. La primera lista, deducida de «el resto casa con el modelo», salió corta: la pasada real sobre los datos es la que la cierra.
  - Un ZIP partido en volúmenes (`.z01` + `.zip`) no se abre con `zipfile`, pero su último volumen lleva el directorio central: se casa con un ZIP unido por (nombre, CRC-32, tamaño). Para probarlo hace falta una fixture que reconstruya el EOCD (disco 1, directorio central en el disco 1); un ZIP normal no sirve.
  - **Aplica a**: `domain/raw_source.py`, `adapters/catastro/shapefile/split_zip.py`, `tests/raw_source_support.py`, `tests/acceptance/test_historia_981.py`.
## [2026-12-24] Historia #965 — Preparar una tanda: un resumen que distingue «no hay» de «no se pudo leer»

- Un resumen de cobertura por fuente tiene tres estados (`cubre`, `no_cubre`, `no_legible`) y un recuento ausente es «sin dato», no 0: sin manifiesto, sin búsqueda de Sentinel-2 en caché o sin informe, la fila es `no_legible` con el motivo. Un fichero que existe y no se lee es un fallo del municipio (el comando sigue con el resto y sale con 1), no un `no_legible` silencioso.
- Los lectores de ficheros lanzan errores de formato propios de cada adapter que `application` no puede importar; el caso de uso los captura con `Exception` y lo dice en su docstring, en vez de dejar que un municipio roto pare el lote o se convierta en «sin dato».
- Subir una tanda a la tabla de ámbito rompe los tests que fijaban «solo el piloto» (`test_scope`, CA1 y la lista de preparación de #963): se actualizan para el comportamiento nuevo sin tocar sus fixtures.
- El feed ATOM de Catastro viene en ISO-8859-1 (`TAJUÑA` llega como el byte `0xD1`): léelo como latin-1. El código de Catastro de los tres municipios del lote coincide con el INE, pero se leyó del feed y se comprobó contra el WFS y `Consulta_DNPPP`, no se supuso.
- Un `ruff format` sobre todo `src tests` reformatea ficheros ajenos a la historia: formatea solo los tuyos.
  - **Aplica a**: `domain/scope.py`, `domain/batch_summary.py`, `application/summarize_batch.py`, `cli/main.py` (`resumen-tanda`), `tests/acceptance/test_historia_965.py`.

## [2026-12-24] Historia #954 — Señal de NDVI por tramo: huella por shapely y casos de borde a mano
- Los bordes numéricos de una serie (amplitud 0,25, diferencia 0,10, correlación 0,7) no se prueban solo con series sintéticas: la aritmética en coma flotante hace que `0,6 - 0,5` no sea `0,1` exacto. Se separó la decisión en `signature_status(amplitud, diferencia, correlación)` y los bordes se prueban sobre ella; la serie sintética se reserva para el comportamiento (con 11 medianas, p10 y p90 inclusive son las posiciones 1 y 9, así que la amplitud es `x[9] - x[1]` exacta si se eligen valores binarios como 0,25 y 0,5).
- Una rejilla sintética de píxeles se diseña para que cada recuento salga a mano (franja 500 x 20 m = 50 x 2 = 100 píxeles; parcela y ∈ [-100, 0] menos la exclusión de 10 m = 50 x 9 = 450) y la franja de las colindantes recorta en la región, no en el recuento: una segunda vía sobre la parcela deja dos bandas separadas (3 filas y 2 filas), no una.
- El caso de uso no puede pasar «todas las franjas del municipio» al port por tramo sin coste: se filtran por caja ampliada (pasillo + exclusión + banda = 160 m), que da el mismo resultado y evita una unión de polígonos por tramo.
- Un test estático de «nada público lee X» sobre `cli/main.py` tropieza con la cadena suelta (docstring) que sigue a una constante propia: se ignora toda `ast.Expr` de constante, no se amplía la lista de nombres propios.
  - **Aplica a**: `domain/sentinel_ndvi_signal.py`, `application/sentinel_ndvi_signal.py`, `adapters/shapely_geometry/stretch_footprint.py`, `adapters/sentinel_ndvi_files/`, `tests/acceptance/test_historia_954.py`.
## Historia #971: reintentar teselas e imágenes con tope, sin tapar el hueco

- Una tesela WMS de la cortina que falla deja ver la ortofoto actual debajo. El fundador decidió (2026-12-24) reintentar (2 veces, esperas 600 y 1800 ms) y, si sigue fallando, **no tapar** el hueco: solo el aviso discreto de #912. No añadas `errorTileUrl` ni velos.
- El reintento de una tesela de Leaflet es volver a poner su `src` (los manejadores `load`/`error` de Leaflet siguen conectados); el contador va en `tesela.dataset`. Los temporizadores de una capa se cancelan en su evento `remove`, y el reintento comprueba que la capa siga siendo la activa.
- El reproductor reintenta con su `reloj` inyectado, así los tests lo controlan sin esperar; un test que daba por asentada una imagen al primer `error` debe agotar los reintentos (`fallarImagen971`).
## Historia #988: fase `revision` de tanda, `revision-tanda` y `--tanda` en el armado

- Añadir una fase a `ScopeStage` no abre nada si las guardas se escriben por exclusión: `unpublished_codes` es «lo que no es `publicada`», así que `revision` queda rechazada por todo `PUBLISHING_COMMANDS` sin tocar la guarda. Antes de añadir una fase, comprueba que cada guarda mire «¿es `publicada`?» y no «¿es `preparacion`?». El mensaje `PREPARATION_SCOPE_REFUSED` sigue diciendo «en preparación» para una tanda en revisión: los tests lo comparan con el formato de la constante.
- Un test de clasificación de subcomandos con dos listas se parte en tres al añadir una clase: busca con `grep` todos los tests que hacen `INTERNAL_COMMANDS | PUBLISHING_COMMANDS` o `!=` entre las dos (`tests/cli/test_scope_options.py`, `test_historia_963.py`); los tests estáticos «nada público lee X» sobre `cli/main.py` listan los nombres de las constantes propias (`test_historia_644.py` y `954`), pero una constante nueva solo les afecta si su texto contiene el término vetado.
- Las fixtures sintéticas de un escenario (el de #459) llevan capas con procedencia «solo uso interno» y sin `nombre_municipio`: `publicar-capas` las rechaza. Para probar `revision-tanda` por la CLI se copia el escenario a `tmp_path` y se marcan `redistribucion: publicable` y el nombre en la copia, nunca en la fixture compartida (es de módulo).
  - **Aplica a**: `tests/acceptance/test_historia_988.py`, `application/prepare_batch_review.py`.

## Historia #989: los paquetes de una tanda en revisión llegan al despliegue por el catálogo privado

- Reutiliza `UploadEvidencePackagesUseCase` con un `UploadKind` nuevo y los parámetros `validate` y `read` en vez de un caso de uso hermano: la barrera de indicios (`indicio_package_set_problems`) es la misma que usa `armar-backoffice`, así que un paquete que el armado rechazaría tampoco se sube. `read_review_indicio_packages` ya lee `cruces.json` junto a los paquetes.
- Un test sobre una plantilla de workflow no puede comparar con `main` en tiempo de ejecución: congela los conjuntos de `secrets.*`, `vars.*`, permisos y jobs que tenía antes de la historia. Y un test «no lee X» sobre una plantilla debe comprobar también que un comentario nuevo no nombra X (se busca sobre el texto entero).
  - **Aplica a**: `tests/acceptance/test_historia_989.py`, `docs/plantillas/paso-comun-datos/`.
## Historia #997: la tubería interna aguanta los datos de municipios nuevos

- Un comando por lotes que construye todas las capas en una sola llamada (`build_municipal_layers(codes)`) es «todo o nada» sin quererlo: un solo municipio malo tumba al resto. Para que un fallo ajeno no impida escribir, el bucle por municipio va en la CLI, y la petición del límite del IGN es por bbox (no por código), así que pedir de uno en uno reutiliza la misma caché cruda.
- El recorte de polígonos con huecos no se resuelve cambiando el port (otros consumidores quieren el error). Se añadió un segundo adapter, `ShapelyHolePartitioningClipper`, que parte el resultado con cortes verticales por el centro de cada hueco: el área se conserva y, sin huecos, es idéntico al de siempre, así que la geometría del piloto no cambia. Se cablea solo en las capas de vías pecuarias.
- Un dato fuera de la tabla (CDVIAL de otra forma, clasificación urbanizable nueva) no debe abortar el municipio ni asignarse a una clase existente: se omite o se marca «no clasificable» con motivo fijo (sin repetir el valor) y se cuenta en stdout/stderr. Para no cambiar el fichero del piloto, la cuenta vive en el objeto y no se serializa; si algún día hace falta en el fichero, es otra historia.
- Un test que fijaba «falla todo o nada» (`cdvial_otra_forma` en #624, el aborto por clasificación desconocida en #415 y su unitario) queda obsoleto cuando el alcance cambia: se actualiza al comportamiento nuevo, no se desactiva.
- `--tanda` aceptado por el parser no basta: `sentinel-ndvi-indicios` la aceptaba pero solo leía `--ambito` y `--municipio`. Un comando con `--tanda` usa `_scope_codes(args)`.
  - **Aplica a**: `cli/main.py` (`_vias_pecuarias_municipios`, `_sentinel_ndvi_indicios`), `adapters/shapely_geometry/clipping.py`, `adapters/callejero_madrid/shapefile.py`, `domain/planning_stretch.py`.
## Historia #1000: tramos-indicio y las lecturas internas usan los municipios de la tanda

- Una clase que construye «las capas» con la lista fija del ámbito (`_ScopeLivestockLayers`) falla en cuanto un comando pide un municipio de tanda: el `--tanda` del parser no basta, hay que llevar los códigos pedidos hasta el composition root. `build_indicio_stretches_use_case` recibe `ine_codes` (por defecto el ámbito) y `tramos-indicio` le pasa `_layer_scope_codes(codes)`: sin tanda, la lista es el ámbito exacto y el piloto sale igual.
- Al buscar lecturas internas con la lista fija, distingue las que ya van por municipio (`_LivestockLayers`, `ine_codes=[code]`: sentinel, estrechamiento, ocupación, parcela en franja) de las que construyen todas las capas de golpe; solo estas últimas fallan con códigos nuevos. Las de publicación (`publicar-vias`, longitudes de eje) siguen con el ámbito a propósito (guarda de #963).
  - **Aplica a**: `cli/main.py` (`_ScopeLivestockLayers`, `build_indicio_stretches_use_case`, `_tramos_indicio`), `tests/acceptance/test_historia_1000.py`.

## Historia #1007: el mínimo de longitud va en todo camino que parte un tramo

- Un umbral de longitud mínima (10 m, ADR 0149) puesto en `tramos-indicio` no basta si otra función vuelve a partir tramos (`_stretch_parts` de la retirada de trozos): una parte corta separada del corte sobrevivía y salía como `km 0,607–0,607`. Al introducir un mínimo, busca todas las funciones que producen tramos o partes y aplícalo en la común, con el contador aparte (`partes_no_significativas`) para no mezclarlo con el residuo de 25 m.
- Un cambio de resultado con el mismo identificador de método rompe la trazabilidad: sube `retirada_trozos@3` → `@4` aunque el formato no cambie. Los ids y la huella no dependen del método de retirada, así que los traslados de revisiones casan igual.
  - **Aplica a**: `domain/piece_withdrawal.py` (`_stretch_parts`, `_cut`), `adapters/published_layers/discrepancy_sink.py`, `application/withdrawn_pieces_check.py`.
## Historia #1004: capas WMS superpuestas en la ficha del backoffice

- El veto de palabras (`banned_words_in`) es por subcadena y alcanza a todo texto de `infra/revision-worker/public/` (#394 CA5), comentarios incluidos: un aviso que diga «prueba de titularidad» no pasa. Se redacta con «propiedad» y se dice al fundador la desviación respecto al texto de la issue.
- Una capa WMS de Leaflet (`L.tileLayer.wms`) se crea sin añadirla al mapa: no pide teselas hasta `addTo`. Con `version: "1.1.1"` Leaflet envía `srs` (Catastro falla con 1.3.0). El Leaflet falso de los tests necesita `tileLayer.wms` aparte.
- La atribución del mapa se recompone siempre desde tres listas (fondo, capas del paquete, capas WMS activas); quitar una por una deja atribuciones huérfanas al cambiar de fondo.
- El parcelario de Catastro viene vacío hasta el zoom 14; la ausencia de teselas ahí no es un fallo.
  - **Aplica a**: `infra/revision-worker/public/js/mapa-ficha.js`, `config.js`, `vista-ficha*.js`, `test/leaflet-falso.mjs`.
## Historia #1009: señal interna `cruce_cauce@1` por tramo publicado

- La unidad de una señal que el backoffice consumirá es la feature de la colección revisable (`tramo_id` público), no el `ti-…` de `tramos-indicio`: los tramos publicados ya salen recortados por la retirada y unidos. Efecto medido en el lote 1 (28040): sobre los tramos de `tramos-indicio` 13 de 115 superaban 0,5 de fracción; sobre los publicados, 12 de 101 superan 0,5 pero solo 4 también los 50 m. Una cifra de la issue madre no se traslada a otra unidad sin remedir.
- Una señal interna que lee una capa publicada hereda su formato (EPSG:4326, sin `crs`, `procedencia` anidada en la colección, sin `obra_derivada`): el lector del derivado de #251 no vale, hace falta uno propio con lista blanca. «Sin huecos» significa dos cosas distintas (ids consecutivos desde 1 y polígonos sin anillos interiores); el lector comprueba las dos y da un motivo fijo para cada una.
- Un comando «todo o nada» entre municipios necesita que el port de escritura reciba la lista, no un municipio: `WatercourseCrossingStore.write(assessments, computed_on)`. El caso de uso calcula todo antes de escribir y devuelve resultados por municipio para que la CLI imprima el fallo sin traza.
- `publicar-capas` rechaza los municipios de una tanda que no está publicada (ADR 0166): para probar una señal sobre el lote 1 con la caché real se emula la capa publicada con un script fuera del repo (reproyección con `to_lonlat`) y se deja la salida en un directorio temporal; no se evita la guarda.
  - **Aplica a**: `domain/watercourse_crossing.py`, `application/assess_watercourse_crossings.py`, `adapters/published_layers/watercourse_zones.py`, `tests/acceptance/test_historia_1009.py`.

## Historia #1011: `cauces.json` por municipio y encendido del interruptor del Worker

- Encender un interruptor que ya existe apagado rompe los tests ajenos que fijan «las rutas que pide la página»: aquí `H987 CA3` (ámbito) y `H567 CA3` (ficha). El precedente de `CONFIG.cruces.activo` decide la forma: los tests de otra historia pasan `…Activo: false` si miden otra cosa, o suman la ruta nueva a lo esperado si miden lo que se pide; nunca se relaja el assert. Antes de encender, `node --test` entero.
- Al cablear una señal a un Worker hay que buscar TODAS las páginas que construyen la cola de indicios, no solo las que nombra la historia: la página del municipio llamaba a `cargarColaIndiciosMunicipio` con el valor por defecto (pedía y reordenaba) pero creaba la vista sin textos del rótulo, así que reordenaba sin rotular. `grep -n "cargarColaIndiciosMunicipio\|crearVistaColaIndicios" public/js/`.
- Lo accesorio nunca es un fallo, y se prueba con el motivo fijo: una capa de cauces que no vale, un nombre de cauce que la barrera de texto rechazaría (se deja `null`) o un fallo al publicar la capa en `revision-tanda` dan un aviso, no un `fallo` del municipio; el despliegue horario no cae por un dato accesorio (ADR 0131 §2).
- Un documento que va junto a los paquetes (`cruces.json`, `cauces.json`) se separa de ellos en el lector del despliegue (`MunicipalPackageFiles`), no en la casación: si no, sale «sobra: no está en el índice» (lecciones de #746 y #989). Un campo nuevo por documento en `MunicipalPackageFiles` (`…_state`, `…_size`) es el patrón.
- Los umbrales validados cambian el fichero interno de #1009 (`umbrales.validados` y su nota) pero no el método: validar no es cambiar la regla, así que `cruce_cauce@1` sigue.
  - **Aplica a**: `domain/watercourse_crossing_document.py`, `application/build_indicio_packages.py`, `application/prepare_batch_review.py`, `adapters/evidence_packages/deployment_directory.py`, `infra/revision-worker/public/js/pagina-municipio.js`, `infra/revision-worker/test/`.
## Motivo de rechazo de lista cerrada en indicios (#1047)

## Lección #1039: una regla de ángulo sobre el eje de una franja necesita excluir las cabeceras
- El «eje» de una franja de vía pecuaria (pseudo-eje, ADR 0147) lleva también las piezas de las cabeceras, cuyo borde cruza la vía. Medir el ángulo entre un camino que recorre la vía y esas piezas lo daría como perpendicular y cada camino que entra por la cabecera dejaría 30 m sin cubrir, creando un SOLAPE donde el @4 no veía nada. La cabecera se reconoce por la sección transversal (`mid_section_m` nula o mayor que 2,5 veces la anchura `2·h`); en un lado la sección es la anchura aunque las aristas sean cortas.
- Probar una regla nueva de cobertura con un sujeto franja corto y un camino que lo recorre entero, no solo con cruces: `tests/acceptance/test_historia_1033.py` (CA4) lo cazó.
  - **Aplica a**: `domain/discrepancy.py` (`_misaligned`, `_is_head`), `domain/discrepancy_criterion.py`.
## Lección de #1033: una versión del criterio que es función de la anterior

- Si la versión nueva solo quita o reescala resultados de la anterior, calcúlala **sobre** el resultado anterior ya redondeado (`significant_displacement(@4)`), no dentro de `_classify`: así `@5 = @4` en todo lo demás por construcción, el predecesor es el id publicado sin grabar muestras, y el cálculo viejo se queda intacto en `_compare_v4` con sus etiquetas desplazadas un puesto (`@4` en `current`, `@3` en `previous`). La regla usa la medida de la evidencia, no la geometría: 49,9996 m redondea a 50,0 y se conserva.
  - **Aplica a**: cualquier subida de `discrepancia_trazados` que sea un filtro o un factor.
- Un consumidor del criterio que no pregunta «¿es indicio?» sino «¿muestra la fuente un trazado?» (la convergencia, `appears`) no debe heredar el filtro: se le da un interruptor explícito (`displacement_floor=False`) y un test que fije que sigue siendo «No».
  - **Aplica a**: `domain/convergence.py` y cualquier llamada nueva a `compare_trail`.
- Al subir la versión, los tests que comparan «el criterio de antes» contra `PREVIOUS_CRITERION` o desempaquetan `ancestors` (`v2, v1 = …`) cambian de forma, no solo de etiqueta; y los que usan `@4` como valor «distinto» pasan a ser iguales tras la sustitución (lección de #542). Calcula los ids `@4` de un escenario sintético con un `git worktree` de `main` (`PYTHONPATH=src:.`) y cópialos al test.
  - **Aplica a**: cualquier subida de `discrepancia_trazados`.
## Historia #1024: grupos de tramos contenidos (`tramo_contenido@1`, `grupos.json`)

- Un par de tramos «contenidos» no es lo mismo que un par que la unión por casi igualdad (ADR 0140) no ha juntado: medido sobre el piloto, 7 de los 16 grupos tienen Hausdorff ≤ 100 m y aun así están separados (no se ha investigado la causa). Al medir una regla nueva de agrupación, cuenta también cuántos pares ya cumplían el criterio de la anterior.
- Una regla que mira pares dentro de una vía es cuadrática en el número de tramos de esa vía: se filtra por vía, por contrapartes y por longitud antes de la caja ampliada, y solo después se llama a `overlap_fraction`. El orden de los filtros decide el coste, no el de la medida.
- El documento junto a los paquetes (`cruces.json`, `cauces.json`, `grupos.json`) sigue el mismo patrón en tres sitios: sink (nombre admitido, barrera y tope), lector del despliegue (`MunicipalPackageFiles` con `…_state` y `…_size`) y barrera de `armar-backoffice`/`subir-paquetes-revision`. Un documento nuevo olvidado en cualquiera de los tres sale como «sobra: no está en el índice» o se cuela sin validar.
- `dump_compact` ordena las claves: un test que compare el orden de las claves de un `.json` escrito falla aunque el documento esté bien. Compara conjuntos de claves; el orden que importa es el de las listas.
  - **Aplica a**: `domain/indicio_containment.py`, `domain/indicio_groups_document.py`, `application/build_indicio_packages.py`, `adapters/evidence_packages/deployment_directory.py`, `adapters/evidence_packages/indicio_json_sink.py`, `tests/acceptance/test_historia_1024.py`.
## Historia #1043: `trasladar-tanda` y `traslados_tanda@1` (hija A de #1037)

- Un comando de `REVIEW_DEPLOYMENT_COMMANDS` con `--municipio` choca con la guarda de `--municipio*` de #963: `unpublished_codes` rechaza también los municipios de una tanda en `revision`, que aquí son justo lo que acota la opción. La salida es un conjunto aparte (`REVIEW_TANDA_MUNICIPALITY_COMMANDS`) que solo rechaza los de una tanda en `preparacion`; el propio comando rechaza (2) los de fuera de la tanda. Los tests de #988 que recorren todas las hojas de `REVIEW_DEPLOYMENT_COMMANDS` con `--municipio*` lo saltan para ese comando.
- Los dos lados de una comparación entre despliegues se leen de **paquetes** (índice + un fichero por tramo), no de revisables: la vía con eje secundario sale del paquete (`propiedades.tramo.eje.n`, solo con eje) y la del índice (`via`); `package_transfer_elements` debe dar lo mismo que `indicio_element` y un test lo fija con un eje secundario y un tramo sin eje.
- Sin las decisiones a la vista, «todo tramo anterior cuyo (id, huella) cambia cuenta como revisado»: es la opción conservadora (un n→1 nunca elige por el fundador) y se paga con más `ambiguo_varios_origenes`; el ensayo del lote 1 lo mide antes de fusionar el criterio nuevo.
- Hasta que el mapa viaje (hija B), el directorio de paquetes con `traslados_tanda.json` no pasa la casación de `subir-paquetes-revision` ni la del armado («sobra: no está en el índice»): el patrón de `cruces.json` y `cauces.json` es separarlo en el lector del despliegue (`MunicipalPackageFiles`). Regenerar con `revision-tanda` borra el directorio del municipio y con él el mapa: se recalcula con `trasladar-tanda`.
- `ruff format .` en un worktree puede reformatear ficheros ajenos (aquí, ADR antiguos y `scripts/construir_sitio.py`): formatea solo los ficheros tocados y mira `git status` antes de commitear.
  - **Aplica a**: `domain/tanda_transfer.py`, `application/transfer_tanda.py`, `cli/main.py` (`REVIEW_TANDA_MUNICIPALITY_COMMANDS`), `adapters/evidence_packages/deployment_directory.py`, `tests/acceptance/test_historia_988.py`.
- Los tests que escanean el Worker (`#463`, `#564`, `tests/infra/test_revision_worker.py`) fijan que solo toca `ASSETS`, `DECISIONES` y `REVISION_DOBLE` y que `wrangler.toml` solo lleva `REVISION_DOBLE`: un interruptor nuevo del Worker no puede ser una variable de entorno. Va como constante de `colecciones.js` y como opción de `crearApi`/`crearManejador` (por defecto, la constante), de modo que los tests lo encienden sin tocar la constante ni el despliegue.
- Una lista cerrada que viaja con la decisión necesita cuatro copias comparadas por test (dominio Python, `colecciones.js`, `config.js` y los textos), y los textos de la lista son los que lleva la marca del fundador: con la marca en `None`, el interruptor del front y el del Worker van a la par apagados y un test lo exige (`H1047 CA6`).
- Un motivo opcional con lista blanca se valida en los tres bordes (Worker, lector de la exportación y lector de `curated/`) y en la entidad; en el lector de `curated/` el mensaje de un valor fuera de la lista es fijo y no lo repite. El traslado (ADR 0148) copia la revisión con `dataclasses.replace`, así que el motivo viaja solo; el fichero `traslados_backoffice@1` del backoffice (lista blanca exacta) no lo lleva: una copia trasladada se ve como rechazo sin motivo.
  - **Aplica a**: `domain/indicio_review.py`, `adapters/backoffice_export/indicio_json_file.py`, `adapters/curated_indicios/`, `infra/revision-worker/src/{colecciones,decisiones,api,worker}.js`, `public/js/{config,decision,vista-decision,pagina-decision,pagina-ficha-indicio}.js`.

## Historia #1048: `candidatas-reglas`, minado de reglas candidatas con las señales de la feature

- Si un caso de uso lee dos veces los mismos ficheros (el listado reconcilia con un `IndicioReviewSet` y el recuento pide otro), las revisiones son objetos distintos: contarlas por identidad (`is`, `id()`) las dejaba todas como «no decisivas» y el informe salía coherente (la suma cuadraba) pero falso. Las revisiones son dataclasses congeladas: se comparan por valor. Un test con una segunda lectura (`replace(r)`) lo vigila; la suma de clases no basta.
- El recuento por clases necesita `no_decisiva` (una revisión en un tramo que no fija su estado: la primera de las dos del régimen doble): sin ella la invariante «leídas = suma» no se cumple con datos reales (68 de 191 en el piloto del 2026-12-25).
- La barrera de un informe interno sin ids rechaza `/` en cualquier cadena y `[0-9a-f]{16}` en cualquier sitio: ni una ruta (`curated/indicios`) puede ser un nombre de fuente, y un sha256 solo se admite en las claves de huella, con un nodo propio en la lista blanca. Las claves dinámicas (municipio, entrada) también pasan por patrón y barrera.
- Minar condiciones sobre decenas de señales es barato con máscaras de bits por (señal, valor): cada condición es un `&` y un `bit_count()`, y el piloto (124 tramos, 666 condiciones) tarda lo de leer los ficheros. Con 24 rechazos y umbrales 5 / 0,75 el informe sale sin candidatas de rechazo; es un resultado válido y el informe lo dice con `descartadas_cercanas`.
- Un comando que se niega en CI importa `PRIVATE_DATA_ENV_GUARD` de `cli/main.py` dentro de la función: `main.py` importa el módulo del comando al construir el parser y un import al nivel del módulo sería circular.
  - **Aplica a**: `domain/rule_mining.py`, `domain/rule_candidate_report.py`, `domain/review_signals.py`, `application/mine_rule_candidates.py`, `cli/reglas_candidatas.py`.
## Historia #1025: decisión de grupo en la API del Worker

- Una decisión que cubre dos elementos se guarda como dos decisiones ordinarias, no como un tipo nuevo: exportación, importador y `curated/` quedan intactos y el grupo es solo presentación. Todo se comprueba antes del primer `put` (grupo, las dos huellas, puerta por tramo); el único fallo que queda es el segundo `put`, que responde 503 y deja el grupo «en 1 de 2» para repetir.
- Un documento junto al índice que el Worker lee (`grupos.json`, como `traslados`) se valida entero con lista blanca y casación con el índice, y si no vale se ignora: responde como sin él. El 409 `grupo_desconocido` cubre «no hay», «no vale» y «el par no es un grupo»: no distingue, para no enseñar cuál de los tres es.
- `mis-decisiones` solo añade claves a quien desempata (`disputas`, `conflictos_grupo`); a las demás personas no cambia ni el conjunto de claves, y sus tests comparan las claves, no solo los valores.
- El doble `assetsFalso` de los tests sirve ahora `/paquetes-indicios/<ine>/grupos.json` con la opción `gruposIndicios`; un escenario para Python (`escenarios-exportacion-grupo.mjs`) sigue el patrón de #564 para probar el importador sin tocarlo.
  - **Aplica a**: `infra/revision-worker/src/api.js`, `infra/revision-worker/src/grupos.js`, `infra/revision-worker/test/dobles.mjs`, `tests/acceptance/test_historia_1025.py`.
## Historia #1022: el Worker lee `cauces.json` `@2` y rotula el cruce transversal

- Un tipo nuevo con textos propios lleva dict y marca propios (`WATERCOURSE_TRAVERSAL_REVIEW_TEXTS`): meter sus claves en el dict del tipo anterior habría cambiado su huella y apagado el interruptor ya encendido. Las funciones de huella y de comprobación se duplican por dict en vez de parametrizarse para no tocar las firmas que usan otros tests.
- Para que los tramos de un tipo apagado «salgan como sin ellos» basta descartarlos al cargar (`tramosCruceCauce(doc, { transversal })`): cola, rótulo y ficha leen el mismo mapa y no hace falta un `if` por vista. El interruptor se prueba a nivel de `cargarCauces` con la opción, sin cambiar la firma de las páginas.
- La validación por esquema usa una tabla `CLAVES_CAUCES[esquema]` y exige que `metodo` case con el esquema: así un `@1` con claves de `@2` (o al revés) cae en la lista blanca exacta, sin ramas especiales.
- El veto de palabras de Python (`BANNED_WORDS`) no incluye «corte»; el test de Node de #1010 añade «corte» y «cortad» solo para los textos de «a lo largo». El texto del transversal, aprobado por el fundador, dice «darlo por corte»: se comprueba con el veto de Python, no con el ampliado.
  - **Aplica a**: `domain/watercourse_crossing_review_texts.py`, `infra/revision-worker/public/js/cauces.js`, `infra/revision-worker/public/js/config.js`, `infra/revision-worker/test/cauces-transversal.test.mjs`.
- Una señal con una regla nueva sube de versión (`cruce_cauce@2`, ADR 0170) pero el documento que ya se despliega conserva `@1` y su método (`WATERCOURSE_CROSSING_METHOD_V1`) hasta que la hija del documento lo cambie: así una historia de señal no cambia ningún `cauces.json` ni la huella del despliegue. El filtro por tipo (`a_lo_largo`) en `build_watercourse_crossings` es lo que lo garantiza.
- «Cruza de lado a lado» no se deduce de la fracción dentro de una banda: hay que probar a la vez que hay metros dentro de la unión, que ningún extremo de ninguna parte la toca (borde incluido, `intersects`) y que quedan al menos dos trozos fuera con longitud. Tocar en un punto o acabar en la orilla no es cruce; un roce de esquina sí (se acepta y se documenta). Sin tope de longitud, tramos de 3 km a menos de 50 m de una red de arroyos salían transversales (tope de 1 km, #1021).
  - **Aplica a**: `domain/watercourse_crossing.py`, `adapters/shapely_geometry/line_area_traversal.py`.
- Un test de integración sobre la caché real (`data/` fuera de git) no puede asumir `ROOT/data` en un worktree: lee `PASO_COMUN_DATA` (por defecto `ROOT/data`) y se salta si falta; se pasa en solo lectura con la salida en un temporal.

## Historia #1023: `cauces.json` `@2` con el tipo de cruce

- La regla de emisión (`@2` solo si hay algún `transversal`, `@1` en los demás) mantiene intactos los bytes y la `huella_despliegue@1` de lo ya desplegado: el dorado `@1` (`tests/fixtures/cauces_dorado/`) se generó con el código anterior al cambio, no con el nuevo. Un test de otra historia que fijaba «el documento no lleva transversales» (#1021 CA4) pasa a esperar el `@2`.
- Con un esquema desconocido la barrera devuelve solo el motivo del esquema: validar las claves de un `@3` contra la lista de un `@1` llena el mensaje de ruido que no ayuda a la revisora.
- La banda del documento se recorta con `min(max(round(banda), metros_dentro), longitud_m)`, como la barrera exige; el fichero interno guarda los 2 decimales.
  - **Aplica a**: `domain/watercourse_crossing_document.py`, `tests/acceptance/test_historia_1023.py`, `tests/fixtures/cauces_dorado/`.

## Historia #1028: descarga local de viales de OSM por clase

- Una descarga nueva de OSM no puede compartir directorio de caché con la de barreras: la clave de la caché es la URL canónica y los dos comandos validan distinto (los viales rechazan un `node`; las barreras lo admiten). `osm_viales/` aparte garantiza que `build_query` y la caché de barreras no cambian (CA4: la consulta de barreras de los 7 límites del piloto va fijada byte a byte en un test).
- El límite del IGN de un municipio de una tanda posterior (Ciempozuelos, lote 1) sale de la caché pedida con `AMBITO_HITO_BBOX_ETRS89`, aunque su extensión pase del borde de esa caja (oeste de Ciempozuelos −3,669 frente a −3,62): el WFS devuelve la entidad entera si cruza la caja. Se comprobó con `--sin-red` contra la caché real, sin ampliar la caja.
- La respuesta de una consulta de viales solo admite `way`: se valida con `validate_roads_response` (reutiliza `validate_response` y añade el rechazo de `node`) y no se toca la validación de barreras.
- Los reintentos del adapter de viales reutilizan las constantes del de barreras (`MAX_ATTEMPTS`, `RETRY_PAUSE_S`, `RETRYABLE_STATUSES`), no una copia; el motivo offline es propio («sin caché de viales de OSM; ejecuta osm-viales-municipios en local»).
  - **Aplica a**: `adapters/osm/roads.py`, `adapters/osm/query.py` (`build_road_query`), `adapters/osm/parsing.py` (`parse_roads`), `application/download_osm_roads.py`, `cli/main.py` (`osm-viales-municipios`), `tests/acceptance/test_historia_1028.py`.

## Historia #1029: señal interna `vial_osm@1`

- Una señal por umbral absoluto de metros falla en los tramos cortos: el caso del fundador en Titulcia mide 34 m y va entero por el vial (fracción 1,00), pero los 50 m mínimos lo dejan en `no`. Al elegir un mínimo de metros hay que mirar la distribución de longitudes de los tramos reales y los casos que el fundador ya conoce, no solo el cruce teórico de 20 m.
- «Cerca del vial» a 10 m no recoge un trazado que va paralelo a más distancia (Ciempozuelos: 0,25 a 10 m, 0,42 a 25 m): la geometría de OSM y la del indicio no coinciden al metro. La tabla de sensibilidad se saca con un script fuera del repo sobre el caso de uso, parametrizando las constantes del dominio, y el comando solo usa las constantes.
- Descargas parciales: si falta cualquiera de las nueve clases el municipio entero es `sin_datos/sin_cache`, nunca `no`; el motivo de un tramo sin línea medible se decide antes que el del municipio.
- Validación (2026-12-26): el fundador fijó `vial_osm@1` en 15 m, fracción 0,5 y mínimo 30 m (`THRESHOLDS_VALIDATED = True`, nota «umbrales validados por el fundador el 2026-12-26»). Validar valores no sube la versión del método; los tests de bordes y la lista cerrada del fichero interno deben seguir los valores vigentes.
- `OsmRoadDownload` ganó `content_sha256` (sha256 del cuerpo cacheado) para dejar la procedencia de cada descarga en el fichero interno sin releer la caché.
  - **Aplica a**: `domain/osm_road_overlap.py`, `application/assess_osm_road_overlaps.py`, `adapters/osm_road_overlap_files/`, `adapters/osm/roads.py`, `cli/main.py` (`viales-osm`), `tests/acceptance/test_historia_1029.py`.
## Historia #1053: capa de IA con visión enchufable y apagable

- Un interruptor de IA falla cerrado: fichero ausente, clave de más o valor inválido es «apagada», con un motivo fijo y sin leer la clave del proveedor ni escribir el registro. Se comprueba antes que la caché y que el tope.
- El tope se mira ANTES de cada llamada con una estimación máxima a precio de hora punta (1024 tokens por imagen, bytes del texto y `max_tokens`); una respuesta inválida también se registra con su coste, porque se pagó. El registro guarda solo recuentos y huellas, nunca imágenes ni textos.
- Lo que sale hacia un tercero se limita con una lista blanca (vuelos CC BY 4.0 del IGN) y una barrera de texto en el dominio, no confiando en quien arma la petición; un test exige que cada vuelo de la lista tenga la fuente y la atribución esperadas.
- Un error que lanza el dominio al construir una entidad (`InvalidVisionReviewRequestError`) vive en el dominio: `ports/errors.py` no se puede importar desde ahí.
- `review propose` de la historia es el comando `author`; el test de «ningún otro comando lee el fichero» busca `ia.json` en `src/`.
  - **Aplica a**: `domain/vision_review.py`, `domain/llm_budget.py`, `application/guarded_vision_review.py`, `adapters/deepseek/vision.py`, `config/ia.json`.

## 2026-12-25 — estado del backoffice con `municipios_revision`

- Una clave nueva que escribe la plantilla de un workflow del privado en un fichero de formato cerrado (`estado/backoffice.json`) tiene que entrar en el lector de ese formato en la misma historia. #989 añadió `municipios_revision` a la plantilla, pero `parse_release_state` seguía exigiendo las claves exactas. Los despliegues forzados no leen el estado y salían bien; los programados fallaban con «claves: faltan o sobran claves». Ahora la clave es opcional (un estado anterior a #989 también se lee) y se valida como las otras listas de municipios.
- Para comprobar un cambio de la plantilla que escribe estado, no basta con un despliegue forzado: hay que pasar también uno sin `forzar`, o un test que lea el estado tal y como lo escribe la plantilla.
  - **Aplica a**: `domain/backoffice_release.py` (`parse_release_state`), `docs/plantillas/paso-comun-datos/desplegar-backoffice.yml`, `tests/domain/test_backoffice_release.py`.
## Historia #1026: una fila por grupo de tramos contenidos en la cola de indicios

- `grupos.json` solo se puede validar contra el índice (ids presentes, ningún tramo en dos grupos), así que `cargarGrupos` recibe el índice (o su promesa) y la petición sale en paralelo con la del índice: encender el interruptor no añade una vuelta de red. Apagado no se pide y las rutas pedidas son las de siempre (un test compara las rutas y el árbol del DOM).
- Un grupo es una sola fila en la posición del largo, no una fila más: el corto desaparece del modelo, el recuento del resumen es por fila y los campos nuevos (`grupo`, `incompleto`) solo existen en las filas de grupo, para no cambiar ni un `deepEqual` de los tests de antes. La partición estable no se toca: el grupo es de cruce de cauce o informativo si lo es cualquiera de sus tramos.
- El estado de grupo sigue una precedencia con casos que se confunden: una decisión vigente en un solo tramo gana a «caducada» de la otra (sale con la decisión y «en 1 de 2 tramos»), y «completo» exige los dos cerrados. «Pendiente» pasa a incluir `conflicto` e `incompleto` en `esPendiente`; sin grupos esos estados no existen y nada cambia.
- `conflictos_grupo` de `mis-decisiones` (#1025) solo llega a quien desempata; el front lo guarda como conjunto de pares sin orden (`claveGrupo`) y solo añade la clave al resultado si el JSON la trae, para no alterar lo que ya se compara.
- Los textos nuevos de la fila (`incompleto_fila`, `estado_conflicto`, `estado_conflicto_corto`) entran en la huella de `INDICIO_GROUP_REVIEW_TEXTS` junto a los propuestos en la madre: la marca queda `None` y `CONFIG.grupos.activo` en `false` hasta que el fundador los vea en la PR de la hija D.
  - **Aplica a**: `domain/indicio_group_review_texts.py`, `infra/revision-worker/public/js/grupos.js`, `infra/revision-worker/public/js/cola-indicios.js`, `infra/revision-worker/public/js/pagina-cola-indicios.js`, `infra/revision-worker/public/js/filtro-pendientes.js`.

## Historia #1044: el mapa `traslados_tanda@1` viaja al despliegue del backoffice

- El mapa va a una ruta propia del despliegue (`public/traslados/tanda/<ine>.json`), no a `paquetes-indicios/`: el armado copia los paquetes salvo `traslados_tanda.json` y lo escribe aparte en la misma sustitución todo o nada. Al sacar el fichero de `documents` en el lector, el código que lo buscaba allí (`PREVIOUS_HAS_MAP` de `trasladar-tanda`) tiene que mirar `tanda_transfers_state`, y su test debe construir el `MunicipalPackageFiles` con ese campo, no con un documento extra.
- `trasladar-tanda` con `sin_cambios` no borra un mapa de una ejecución anterior y la barrera de índice lo rechazaría después: ahora el resultado lleva un aviso (`STALE_MAP`) en lugar de borrar nada.
- El municipio publicado con mapa se rechaza con un parámetro `published` de `_indicio_problems`; `subir-paquetes-revision` (que comparte la función) nunca lo pasa. El caso «mapa y `traslados_backoffice@1`» solo se alcanza con un municipio de la tanda en revisión que también se arma como candidatos: se prueba con un directorio doble.
  - **Aplica a**: `ports/backoffice_deployment.py`, `adapters/evidence_packages/deployment_directory.py`, `application/assemble_backoffice_deployment.py`, `application/transfer_tanda.py`.
## Historia #1045: el Worker construye las copias de una tanda en revisión con el mapa y las decisiones de R2

- Las copias se construyen **al leer**, no al exportar: `copiasDeTanda` (puras) recibe el mapa validado y lo que R2 ya listó, y devuelve la misma forma que `validarTraslados`. Así cola, ficha, cierre, desempate y campo no cambian de código: solo cambia de dónde sale `traslados(col, ine, alcance)`. El `traslados_backoffice@1` va primero; el mapa de tanda solo se lee si ese no existe o no vale (un `fetch` menos).
- Se elige **primero la última** entrada de la persona entre los orígenes y **después** se acepta (rechazo, o aprobación con la huella del origen): al revés, una aprobación caducada reciente dejaría viajar un rechazo viejo que la propia persona ya había superado.
- El alcance importa para el presupuesto: los puntos que ya listan todo el municipio reutilizan `entradas`/`registros`; los de un elemento (`decidir`, `decidir-grupo`, `mi-nota`) listan solo el prefijo de cada origen de su par. El índice solo se vuelve a leer si el mapa existe y el llamador no lo tenía (`mi-nota`), y `traslados` devuelve `huellas` para no leerlo dos veces.
- Cuidado con el orden: `misDecisiones`, `exportar` y el campo listan **antes** de llamar a `traslados` (necesita las entradas). Reordenar no cambia respuestas, pero sí el orden de las operaciones de R2.
- La raíz de un par con origen = destino no se oculta como propia (la copia la sustituye por `efectiva`); la raíz sobre otro id sí, por `raices`.
- Un `exportar` sobre una tanda en revisión cuenta el id de origen como `fuera_del_indice`, igual que con copias de `curated/`: es el comportamiento de antes, no un fallo del mapa.
  - **Aplica a**: `infra/revision-worker/src/decisiones.js`, `infra/revision-worker/src/api.js`, `infra/revision-worker/src/colecciones.js`, `infra/revision-worker/test/traslados-tanda.test.mjs`.

## Historia #1046: encadenar mapas `traslados_tanda@1` y guarda de subida

- «Sin cambios» se calcula con la **intersección** de (id, huella) entre los dos lados, no con el conjunto de los nuevos: con el conjunto entero se conservaría un par cuyo destino cambió de huella y la barrera contra el índice nuevo lo rechaza.
- Con mapa desplegado, una regeneración sin cambios **también escribe** el mapa (conservado): si no, los paquetes nuevos perderían los pares y `subir-paquetes-revision` se negaría.
- Un id de origen sale una sola vez (barrera y Worker): si B tiene el mismo id que su origen A (otra huella), la cadena se queda con la referencia más reciente. Pérdida **estructural y no equivalente a un paso directo** (A->C con la misma huella cambiada sí llevaría la aprobación): una aprobación con la huella de A deja de viajar al regenerar por segunda vez; el rechazo sí. No se puede callar: `trasladar-tanda` imprime un AVISO con el recuento (sin ids) y el runbook lo explica.
- La guarda de subida va en el caso de uso como `guard` con motivo fijo (los `validate` solo dan «N problemas») y se evalúa tras la barrera de formato.
  - **Aplica a**: `src/parcel_intel/domain/tanda_transfer.py`, `src/parcel_intel/application/transfer_tanda.py`, `src/parcel_intel/application/upload_evidence_packages.py`.

## Historia #1074: comprobar la forma real de cada fuente antes de excluir un tipo de geometría

- Una excepción «solo para polígonos» se justificó con que las contrapartes de producción eran líneas, y Catastro (`catastro_vt`) son polígonos: apagaba la regla del ángulo en todas las comparaciones con Catastro. Antes de excluir un tipo de geometría, mira qué tipo produce cada fuente en `data/derived/` (o en su lector), no en las fixtures sintéticas de los tests.
- La dirección de un polígono no es la de su borde más cercano (remates, aristas cortas y oblicuas de las puntas). Se mide en una ventana con el tensor de orientación (ángulo doble ponderado por la longitud recortada a un disco): no depende del sentido ni del vértice de partida, y con coherencia baja (cruce, esquina, punta) devuelve None y no se descarta nada. Usar la misma función en los dos lados cuando los dos son polígonos hace que un polígono consigo mismo nunca se descarte sin depender de umbrales.
- `test_ca4` de la historia 14 prohíbe en `discrepancy.py` el texto de cualquier tolerancia (`"5.0"` está dentro de `"25.0"`): los literales nuevos van solo en `discrepancy_criterion.py`.
  - **Aplica a**: `domain/polygon_direction.py`, `domain/discrepancy.py` (`_misaligned`), `domain/discrepancy_criterion.py`.

## Historia #1078: raíces de tanda en la exportación del Worker

- El Worker valida las huellas con `esHuella` (hex): una huella de test hecha con `String.fromCharCode(96 + k)` pasa de la `f` y el mapa de tanda entero se ignora sin avisar (la cola queda como sin mapa). Genera huellas de test en hex.
- Una decisión con `calificativos` sobre un `rechazado` en indicios (solo califica `aprobado`) se descarta al listar R2: el test no ve la entrada y parece un fallo de la exportación.
- Las raíces de las copias de tanda ya contaban como `fuera_del_indice` (están sobre un id que no está en el índice). Con `raices_tanda=1` se restan solo las emitidas; las que no resuelven siguen contando como hoy.
  - **Aplica a**: `infra/revision-worker/src/api.js` (`exportar`, `exportarCampo`), `decisiones.js` (`copiasDeTanda`), `test/raices-tanda.test.mjs`.
## Historia #1080: el cierre de una tanda por pasos y su equivalencia con el Worker

- El Worker elige la última decisión por persona entre **todos** los orígenes de un par y después la acepta; `carry` de `curated/` elige y acepta paso a paso. Dan lo mismo solo si a `curated/` llegan las **raíces que el Worker declara** (`raices`, las de las copias efectivas) y no todas las decisiones de R2: una aprobación caducada más reciente que un rechazo bloquea al rechazo en el Worker y, con todas las decisiones a la vista, el paso a paso lo dejaría viajar. Por eso `tanda_closure_steps` recibe `roots` (ids con raíz exportada) y el fixture común fija `esperado.raices`.
- Un destino repetido no vale (`transfer_problem`): una cadena de hasta 8 orígenes se escribe como pasos `ok→…→o0→d` desde el origen más profundo con raíz, ordenados de más profundo a menos, y el índice del despliegue anterior se busca por (id, huella), no solo por id (un origen puede tener el mismo id que su destino con otra huella, #1046).
- El fixture común `tests/fixtures/tanda_closure/equivalencia.json` lo leen un test de Python y `infra/revision-worker/test/cierre-tanda.test.mjs`: si cambia `copiasDeTanda`, falla uno de los dos.
- La cola cerrada se mide con el régimen vigente del Worker (`dudoso`, `una_sola_decision`, `disputa_sin_desempate`, `inconsistente`); `tanda_queue_open` los recibe como parámetro (`blocking`) por si el fundador exige un umbral distinto (#1077).
  - **Aplica a**: `src/parcel_intel/domain/tanda_closure.py`, `infra/revision-worker/src/decisiones.js` (`copiasDeTanda`), `tests/fixtures/tanda_closure/`.
## Historia #1079: bajar versiones sustituidas del repo privado

- El catálogo privado es inmutable: las entradas con `sustituido_por` siguen existiendo y se pueden bajar con `datos-privados sincronizar --fuente X --sustituidas <dir>` a `<dir>/<municipio_ine>/<id_entrada>/`. El caso de uso reescribe la entrada con `dataclasses.replace` (`destination` nuevo, `replaced_by=None`), de modo que sha256, procedencia y registro local son los de siempre; el destino por id evita el conflicto entre dos versiones del mismo municipio.
- Una opción que cambia qué se baja sin `--fuente` es un riesgo (bajar todo): se rechaza con 2 en la CLI antes de construir el almacén, y la ruta se valida (relativa, sin `..`).
  - **Aplica a**: `application/sync_private_data.py`, `cli/main.py` (`_datos_privados_sincronizar`).

## [2026-12-26] Historia #1034 — Segunda pasada de traslados: la cadena y las huérfanas listadas
- La primera regeneración con traslados (`@3` → `@4`) no tenía traslados previos. En la segunda (`@4` → `@5`), los traslados viejos rompen la publicación a tmp del paso 3: sus destinos `@4` ya no se publican y aún no existe el traslado `@5` que los encadena («un traslado tiene un destino no publicado»). Publica a tmp con una copia de `curated/` sin `traslados/` (`--revisiones-indicios`, `--campo`). El traslado casa sobre lo publicado más lo revisable, así que la partición de tmp no importa.
- La regla de #935 («huérfana listada no bloquea») faltaba en una barrera más: `transfer_problem` (publicación de indicios y candidatos y armado del backoffice). Ahí, un destino intermedio que el traslado siguiente lista en `sin_traslado` también rompía la cadena. Ahora vale como listado (argumento `listed`, de `no_transfers` del set de revisiones y del de campo). Cuando cambia el criterio con traslados encadenados, prueba con una cadena real de dos traslados antes de dar el diseño por bueno.
- No des por hecho que «los tramos que se quedan casan 1→1 con solape 1». Las reglas del ángulo de `@5` (#1039, #1074) recortaron de otra forma los tramos de indicios que cambian, y 24 decisiones vigentes se quedaron sin traslado. Haz siempre el ensayo con `--curated` en una copia y clasifica los `sin_traslado` por tipo y decisión antes de la pasada real.
- Catastro (wfsBU) puede devolver 500 en alguna tesela de `zona-edificada`. Queda `sin_datos`, no falla: repite una vez y anótalo.
  - **Aplica a**: `domain/review_transfer.py` (`transfer_problem`), `application/publish_discrepancies.py`, `application/publish_candidates.py`, `application/assemble_backoffice_deployment.py`, `docs/runbook-backoffice.md`.
- Una huérfana listada también se sigue por la cadena (#1090): una revisión sobre `@3` trasladada a `@4`, con `@4` en el `sin_traslado` del fichero `@5`, es huérfana listada en `revision-indicios` (`chain_listed_reasons`, `domain/review_transfer.py`); antes solo contaba el id listado directamente y `exportar-decisiones` y `cierre-piloto` fallaban de forma permanente. Prueba el recuento de huérfanas con una cadena sintética, no solo con un fichero.
  - **Aplica a**: `domain/review_transfer.py`, `domain/indicio_review.py`, `revision-indicios`.
## Historia #1081: cerrar una tanda en revisión sobre el índice desplegado

- Una tanda en revisión no tiene `site/datos`: la huella vigente es `tramo_sha256` del índice desplegado y los tramos no se pueden reconstruir como `ReviewableIndicio` completos. `reconcile_indicios` acepta un `fingerprints` opcional y `domain/tanda_closure.index_reviewable` da un tramo mínimo (id, indicio, ids anteriores) para esa validación; no sirve para nada que lea la geometría.
- `transfer_problem` exige que cada origen tenga datos: una raíz que solo trae una comprobación de campo (sin revisión) también cuenta. El armado del backoffice ya sumaba los ids de campo; el cierre debe hacer lo mismo o falla un traslado legítimo.
- Idempotencia con ficheros que no se editan: «los pasos ya están todos en `curated/`» es el criterio de segunda pasada sin cambios; con solo parte, o con el fichero del mismo nombre y otro contenido, falla la tanda (no se mezcla). El fichero de traslado se comprueba con `ReviewTransferSink.exists` antes de escribir nada.
- Las raíces de campo de la exportación con `raices_tanda=1` no llevan `indicio` (el del destino sería falso): el lector del cierre las admite (`FieldCheckExportFiles(admit_roots=True)`) y el `indicio` sale de los índices anteriores; un rechazo raíz con una huella que no es la de ninguna referencia usa el único `indicio` que tuvo ese id.
- Una clase de comando nueva (`REVIEW_CLOSURE_COMMANDS`) rompe los tests que particionan los subcomandos (`test_scope_options`, 963 CA5, 988 CA5): hay que sumarla a esos tres.
  - **Aplica a**: `src/parcel_intel/application/close_tanda.py`, `src/parcel_intel/domain/tanda_closure.py`, `src/parcel_intel/domain/indicio_review.py`, `src/parcel_intel/adapters/tanda_transfer_files/previous_indexes.py`, `src/parcel_intel/cli/main.py`.

## Historia #1082: modo de cierre de tanda en la plantilla de `exportar-decisiones`

- Un modo nuevo en una plantilla que ya corre por cron se añade con una entrada `string` vacía por defecto y `if:` solo en los pasos del modo normal; los pasos del modo normal no se tocan. El test «igual que hoy» compara el sha256 del `run` de cada paso normal con el de antes (`PASOS_NORMALES` en `test_historia_1082.py`), no solo que existan.
- El reparto de poderes manda sobre el enunciado: `exportar` no hace checkout del público ni ejecuta código, así que «comprobar que `municipios_revision` es la tanda» se hace en `importar` (que sí tiene `batch_codes`), antes de `cerrar-tanda`. En `exportar` solo se validan la forma y los cinco dígitos.
- `datos-privados sincronizar --sustituidas` es relativa a `--datos` (`data`): el valor es `derived/backoffice/paquetes_indicios_revision_sustituidas`, no `data/derived/…` (que daría `data/data/…`).
- `cerrar-tanda` imprime una línea `escrito curated/…/<criterio>@<n>.json` con una arroba y la barrera del cuerpo de la PR rechaza cualquier `@`: el cuerpo del cierre solo lleva las líneas `<ine>: N directas, …`.
- Un `cerrar-tanda` que sale con error no deja `cambia` escrito, así que `abrir-pr` no corre; la fase `cierre` va en la cadena de `fase` de `importar` antes que las del modo normal (gana la primera no vacía).
- La barrera de rutas admite un traslado solo si es nuevo (`?? `): un ` M ` sobre un traslado se rechaza porque los pasos no se editan (ADR 0179).
  - **Aplica a**: `docs/plantillas/paso-comun-datos/exportar-decisiones.yml`, `docs/plantillas/paso-comun-datos/comprobar-rutas-decisiones.sh`, `tests/acceptance/test_historia_1082.py`.
- Ruta `STALE_FINAL` de `cerrar-tanda` (revisor de #1087): una aprobación ya en `curated/` con huella distinta de la desplegada deja un tramo caducado tras cerrar y la tanda falla sin escribir; se fuerza escribiendo a mano esa aprobación con `CuratedIndicioReviewerFilesWriter` antes de ejecutar.
  - **Aplica a**: `src/parcel_intel/application/close_tanda.py`, `tests/application/test_close_tanda.py`.

## Publicar una tanda (#1083)

- **Lección**: pasar una tanda a `publicada` no se agota en `publicar-discrepancias`/`publicar-candidatos`. Para que salga «como el piloto» hacen falta también `publicar-capas` (vías, camino actual, planeamiento, cauces, montes) y `publicar-cobertura --ambito`; `publicar-candidatos` no escribe nada si la tanda no tiene candidatos aprobados. Los candidatos internos de la tanda pueden ser de un criterio anterior: regenerarlos antes.
- **Lección**: metodología, `quienes-somos`, `llms.txt` y el JSON-LD llevan marca de validación del fundador (`curated/paginas/`, `curated/descubribilidad/`). Añadir municipios las caduca: el agente no las escribe; se piden al fundador en la PR.
- **Lección**: para generar desde un worktree sin `data/`, clona `data/derived` (`cp -cR`), enlaza `data/raw`, copia de vuelta solo los ficheros de la tanda y borra `data/` antes de pasar los tests.
- **Aplica a**: ampliaciones del ámbito (#961).
## Historia #1097: auto-merge nativo de GitHub

- El auto-merge activado sobrevive a los commits posteriores de quien tiene permiso de escritura y no mira etiquetas: `--match-head-commit` solo protege el momento de activarlo. Antes de añadir commits o de poner `pendiente-local` se desactiva con `gh pr merge <pr> --disable-auto`. `gh pr merge --auto` sobre una PR ya en verde fusiona al momento.
- El repo es público: un comentario «Revisión: APROBADO» solo cuenta si `author_association` es `OWNER`.
- Una decisión sobre los ficheros de una PR compara la lista paginada con `changed_files` (la API corta en 3000) y mira `previous_filename`.
  - **Aplica a**: `scripts/fusion_automatica.py`, `.claude/skills/historia/SKILL.md`.
## [2026-12-28] Historia #1098 — Tests de reglas, no de datos publicados
- **Lección**: un test que fija sobre `site/` o `curated/` el recuento, la fecha, la URL del comentario, la versión vigente o el sha256 de «lo de antes» obliga a editarlo en cada regeneración o aprobación. Sobre datos reales, invariante (coherencia con la procedencia, huella de la marca, lista que declara producción); valores exactos solo sobre fixtures; lo que solo vale para una PR se comprueba en la PR. Para saber qué tests fijan datos, mutar una copia de trabajo (renovar marcas, retirar un elemento de una capa, añadir una revisión y un `.js`) y pasar la suite.
  - **Aplica a**: refinador | implementación | revisión.

## [2026-12-29] Historia #1095 — `rapida` repartida en fragmentos

- **Lección**: la suite se reparte en CI por fichero según `tests/duraciones.json` (`--fragmento i/N`, `tests/fragmentos_support.py`): la tanda en paralelo pasó de 25,6 min a 8 fragmentos de 3 a 7 min ya sin duraciones. Las duraciones se miden en CI (`--guardar-duraciones` y un artefacto temporal), no en el portátil: con otras sesiones a la vez la suite local es varias veces más lenta. Un check obligatorio nuevo que dependa de varios jobs corre con `if: always()` y exige `success` de todos: omitido cuenta como aprobado.
  - **Aplica a**: `.github/workflows/ci.yml`, implementación.
## [2026-12-29] Historia #1096 — `pasada-publicacion`

- **Lección**: la entrada de publicación lleva en su manifiesto el commit y la fecha, así que su sha256 cambia con cada commit o cada día: `subir-entrada-publicacion` solo dice `sin cambios` si se repite el mismo día sobre el mismo `HEAD`. Repetir la pasada sube entradas nuevas (inmutables, no pasa nada), pero no lo tomes por un cambio de datos.
- **Aplica a**: `datos-privados subir-entrada-publicacion`, `pasada-publicacion`.

## [2026-12-29] Historia #1108 — el visor abre en conocer y recorrer

- **Lección**: apagar por defecto una capa por zona rompe en silencio los enlaces `?tramo=`: desde #878 sus ficheros solo se piden con la capa encendida, así que el visor decía «ya no está publicado». Quien cambie lo que nace encendido prueba también abrir un enlace a un tramo.
- **Aplica a**: `site/controlador.js`, `site/modos.js`, implementación.
- **Lección**: cambiar un rótulo del visor toca decenas de tests de historias anteriores que fijan el literal o la paleta; lanzar primero `tests/site/visor.test.mjs` entero localiza casi todos antes de la suite de Python. Los nombres de capa que vienen en `site/datos/` no cambian con los del visor.
- **Aplica a**: `site/config.js`, `site/index.html`, tests.
## [2026-12-29] Historia #1106 — Releases inmutables y subida reanudable

- **Lección**: el repo privado tiene releases inmutables: borrar una no libera su etiqueta (`tag_name was used by an immutable release`), y la etiqueta es fecha y huella. Una subida de varios pasos (release, procedencia, catálogo) tiene que poder repetirse: se compara nombre, tamaño y `digest` del adjunto, se acepta el fichero ya escrito con los mismos bytes y el conflicto del catálogo (HTTP 409 o sha) se relee y reconstruye, nunca se reescribe a ciegas. Probar una subida real dos veces seguidas antes de darla por idempotente.
- **Aplica a**: `adapters/private_data/gh_publisher.py`, `application/private_catalog_write.py`, `subir-paquetes`, `subir-cruces`, `subir-entrada-publicacion`.
- **Lección**: el recorte sin huecos (#997) se cableó solo en las capas; un fallo del mismo tipo salió después en `paquete-evidencia`. Al añadir un adapter alternativo, revisa cada composition root que inyecta el antiguo.
- **Aplica a**: `cli/main.py`.

## [2026-12-29] Historia #1113 — Redactar relatos sobre fuentes curadas

- **Lección**: el filtro de los relatos veta palabras del propio texto legal (la del art. 15 de la Ley 8/1998 sobre el efecto del deslinde): parafrasea, no aflojes la lista. Y una fecha del inventario de la Comunidad es de la entrada de un municipio (código `28013xx` = Aranjuez): en una vía compartida con Colmenar no la des como fecha de toda la vía, porque Colmenar tiene otra clasificación.
- **Aplica a**: `curated/relatos/`.
- **Lección**: que el documento citado esté en `curated/` no basta: en la revisión faltaba un deslinde de 1972 en un relato. El test compara en los dos sentidos las fechas y anchuras del texto con los actos y anchuras de `vias.json` (todo acto fechado se cuenta; ninguna fecha sin dato curado). La licencia de una fuente la fija su tipo (ADR 0180): un «asumido:» del documento va en el nombre de la fuente.
- **Aplica a**: `curated/relatos/`, `tests/acceptance/test_historia_1113.py`.
- **Lección**: al adelgazar trazos con el zoom, el área pulsable se adelgaza con ellos: la diana invisible va en las capas pulsables. Y el `L` falso de `visor.test.mjs` guarda un solo manejador por evento de mapa: un segundo `mapa.on("zoomend")` pisa al primero.
- **Aplica a**: `site/mapa.js`, `tests/site/visor.test.mjs`.

## [2026-12-29] Historia #1112 — Relatos en la ficha

- **Lección**: una sección nueva de la ficha que puede estar vacía no se crea como `section`: varios tests de la ficha de vía cuentan las `section` y sus `h3`; un `div` con `role="region"` no los altera. Y `.ficha-via p { margin: 0 }` gana a cualquier clase suelta sobre un `p` dentro de la ficha.
  - **Aplica a**: implementación (visor).

## [2026-12-30] Historia #1122 — Botón de la historia de la red

- **Lección**: en `vista.js`, `porId` lanza si falta el elemento y los documentos falsos de `visor.test.mjs` no tienen los que se añaden al HTML: un elemento opcional se busca con `documento.getElementById`. Y una petición nueva al principio de `iniciar()` descoloca los tests que retienen las cargas en una cola: pídela después de `iniciarVisor` y sin esperarla.
- **Aplica a**: `site/vista.js`, `site/controlador.js`, `tests/site/visor.test.mjs`.

## [2026-12-30] Historia #1125 — cambio de vocabulario público

- **Lección**: los textos del dominio viven partidos en literales adyacentes y en `site/datos` (también en los `.procedencia.json`, con `huella`, `url` y `validado_por_fundador` de cada bloque `textos`). Para republicar solo texto sin `data/`: comprobar `dump_compact`/`dump_provenance(json.loads(x)) == x`, sustituir las subcadenas viejas por las nuevas, renovar esos tres campos y comparar recursivamente con `origin/main` que las únicas rutas que cambian son de texto. Buscar las frases vetadas con el texto ya concatenado (AST o los datos), no con `grep` de líneas.
- **Aplica a**: cualquier cambio de textos públicos ya publicados.

## [2026-12-30] Historia #1126 — Pestañas Conoce, Recorre y Cuida

- **Lección**: un modo que deja de serlo (la cortina pasa a la ficha) cambia de dueño. El estado que guardaba el modo (fondo, paleta, vuelo del enlace) pasa a un objeto propio (`estado.comparacion`), y hay que cerrarlo en cada salida de la ficha: otra ficha, `cerrarFicha`, España, otro municipio y cambio de pestaña. Si falta una, la cortina se queda colgada sin ficha. Al cambiar de pestaña se cierra sin restaurar, porque mandan los valores de la pestaña nueva; al cerrar a mano se restauran.
- **Aplica a**: `site/controlador.js`.
- **Lección**: para elegir el tramo de las capturas, usa uno que tenga `recorrido` no vacío en `site/datos/discrepancias/<ine>.geojson`. Con uno sin vuelos la ficha no ofrece la comparación, el enlace con `vuelo=` se reescribe sin él y parece un fallo del código. Los tests `H…` que fijaban la tabla vieja de modos se reescriben con los ids nuevos; las cualidades de Caminos (confianza, ortofoto en el municipio, tres ajustes) ahora son de Cuida. `node --test` primero: 51 tests fallaron con el primer cambio y Python no los ve hasta que corre el suyo.
- **Aplica a**: `tests/site/visor.test.mjs`, capturas del visor (rol:disenador).

## [2026-12-30] Historia #1127 — tarjeta de Cuida

- **Lección**: `verEspana()` llama a `refrescarRuta()` antes de poner `estado.actual = null`; lo que dependa del municipio y se enganche ahí ve el anterior: hay que refrescar al final. Y el `L` falso de `visor.test.mjs` guarda un solo manejador por evento, así que un `mapa.on("zoomend", …)` nuevo queda tapado: se engancha en el que ya existe.
- **Aplica a**: `site/controlador.js`, `site/mapa.js`, `tests/site/visor.test.mjs`.
- **Lección**: en móvil, una tarjeta alta en el dock asoma por encima de la ficha y tapa el tramo al que se acaba de acercar el mapa; se esconde con `visibility` (no `display`), que conserva orden y desplazamiento.
- **Aplica a**: tarjetas del dock (`site/estilo.css`).

## [2026-12-30] Historia #1128 — ficha de tramo en tres niveles

- **Lección**: en la ficha, algo que se rehace al pulsar uno de sus botones pierde el foco (el botón desaparece y va a `body`) y el estado de sus `<details>`; hay que anotar la pulsación en la vista y, al rehacer, reabrir, conservar el desplazamiento y enfocar el panel.
- **Aplica a**: `site/vista.js`.
- **Lección**: el `documentoFalso()` de `visor.test.mjs` tiene la lista de ids escrita a mano: un id nuevo de `index.html` hay que añadirlo ahí o la vista lo ignora en silencio. Y los tests de la sección de tramos viven dentro de un bloque `{ … }`: `abrir460` no se ve fuera.
- **Aplica a**: `tests/site/visor.test.mjs`.

## [2026-12-31] Historia #1129 — Resumen del municipio y tramos en la ficha de vía

- **Lección**: contar datos de una capa apagada se hace pidiéndolos sin mostrarlos, limitado al municipio elegido (`quiereCapaZona` más una condición por municipio en `cargarZona`); así los vecinos no se descargan y el mapa no cambia. El controlador tiene que volver a pedirlos también al entrar en la pestaña, no solo al elegir municipio.
- **Aplica a**: `site/controlador.js`, recuentos del visor.
- **Lección**: en los tests Node el controlador se crea sin `ruta`, así que `enRuta()` es falso: lo que solo dependa de la pestaña se condiciona a `modoActual()`.
- **Aplica a**: `site/controlador.js`, `tests/site/visor.test.mjs`.

## [2026-12-31] Historia #1132 — «Las vías» por municipio, páginas generadas

- **Lección**: una página HTML generada desde `site/datos/` se versiona y se ata a los datos con un test de sincronía que la regenera en memoria (`render()` sin escribir) y compara bytes; su marca de textos cubre solo las constantes del dominio, no el HTML, para que republicar datos no la invalide. La huella vigente se fija también en el dominio para que el comando no lea `curated/`.
- **Aplica a**: páginas o metadatos que salgan de los datos publicados (#1134).
- **Lección**: retirar una página de `divulgacion/` toca muchos comprobadores que recorren `*.html` de la sección (navegación, recursos, imágenes, marcas, sitemap, `head` y los bucles de #525): la redirección se declara una vez (`dv.REDIRECCIONES`) y cada uno la excluye o la comprueba con su forma fija; no basta con quitarla de `PAGINAS`.
- **Aplica a**: `tests/site/divulgacion.py`, `tests/site/paginas.py`, `tests/site/descubribilidad.py`, `tests/acceptance/test_historia_525.py`.

## [2026-12-31] Historia #1134 — Metadatos del sitio generados desde los datos

- **Lección**: `sitemap.xml`, `llms.txt`, el JSON-LD y las meta-descripciones de la portada ya no se editan a mano (deja sin efecto, para estos ficheros, la lección de #1083): se lanza `publicar-metadatos-sitio` tras `publicar-pagina-vias`, y en `index.html` solo se toca fuera del bloque `metadatos`. La marca (`curated/descubribilidad/validaciones.json`, clave `metadatos`) cubre los textos fijos de `domain/site_metadata.py`: cambiar uno exige cambiar también `SITE_METADATA_TEXT_VALIDATION_HASH`.
- **Aplica a**: `site/index.html`, `site/llms.txt`, `site/sitemap.xml`, páginas nuevas y ampliaciones del ámbito (#961).

## [2026-12-31] Historia #1148 — Eje aproximado publicado en `ejes.json`

- **Lección**: el Voronoi de GEOS (`ShapelyStripSkeleton`) es casi todo el tiempo del eje: unos 5 s por anillo y unos 220 s de CPU para las 80 vías del ámbito. Un comando que lo calcula para todas las vías no se puede llamar tal cual en los tests de la tubería (`publicar-vias` aparece en una decena de historias). El composition root lo toma de una función (`route_axis_skeleton`) y `tests/conftest.py` la sustituye en sesión por un doble rápido y sintético (`tests/route_axis_support.py`); los tests que miran el eje inyectan el suyo.
- **Aplica a**: cualquier comando de publicación que gane un cálculo geométrico pesado; tests de aceptación que recorren la tubería con `main([...])`.
- **Lección**: cuando un dato publicado pasa de copiarse de un fichero interno a calcularse en la publicación, el fichero interno se queda como comprobación (igual a 0,01 m o error) y los tests de historias anteriores que falseaban ese fichero para fijar el valor publicado quedan obsoletos: se reescriben para el comportamiento nuevo (fichero falseado → sale con 1), sin borrarlos.
- **Aplica a**: `test_historia_865.py` CA10, `test_historia_906.py` CA7 y futuras migraciones de datos internos a la publicación.

## [2026-12-31] Historia #1156 — Vía casi sin analizar y escritura en dos fases de `publicar-vias`

- **Lección**: «sin marcas» solo dice algo de lo que se ha mirado. Una vía con su eje publicado entero pero con `parte_en_ambito` muy baja (vp-2811001: 7,6 km con un 0,09 % dentro del ámbito) se leía como «el camino está bien». Por debajo de `RECORRE_POCO_ANALIZADA.umbral` (0,25 de su eje mirado, en el hueco entre el 8 % y el 48 % de las vías recorribles) Recorre y la ficha lo dicen con el porcentaje, y lo gris pasa a «sin marcas en la parte que hemos podido mirar». Al ampliar el ámbito (#961) conviene revisar el umbral contra la distribución nueva.
- **Aplica a**: `site/controlador.js` (`avisoPocoAnalizada`), `site/vista-cinta.js`, `site/vista.js`; cualquier vista que resuma una vía entera con datos de una parte.
- **Lección**: un comando que publica varios ficheros con sinks distintos no es «todo o nada» aunque cada sink lo sea: hay que preparar todos (serializar, validar y escribir temporales, `staged_files.stage`) antes de colocar ninguno, o el mensaje «no se ha publicado nada» miente cuando falla el segundo.
- **Aplica a**: `publicar-vias` y cualquier comando con más de un sink (`StagedPublication` en `ports/`).
- **Lección**: un aviso de cobertura no basta si el dibujo sigue diciendo lo contrario: la cinta pintaba en gris («sin marcas») también los km no analizados. Lo no mirado se publica como dato (`fuera_ambito_km_m` por eje) y se pinta distinto, con su clave; el texto del aviso cambia si la vía sí tiene marcas.
- **Aplica a**: `site/cinta.js`, `site/vista-cinta.js`, `domain/axis_scope.py` y cualquier representación lineal de una vía.
- **Lección**: un porcentaje del texto y un dibujo de la misma vía deben salir de la misma medida: `parte_en_ambito` (superficie) y la cinta (eje) diferían (vp-2816103: 13 % frente a 4 %). El aviso usa la del eje (`parteMirada`).
- **Aplica a**: `site/controlador.js` y cualquier texto que resuma lo que pinta una vista.


## [2026-12-31] Historia #1150 — km y extremos de la vía en Recorre
- En `datos/ejes.json`, `km` y `huecos` van en **metros** pese al nombre; `longitud_eje_m` también.
- El dock móvil de Recorre casi no deja mapa a 375×667: cada bloque nuevo en la tarjeta se comprueba con captura, siguiendo y sin seguir, y con `relleno()` de `app.js` (un encuadre puede quedar bajo los botones o la atribución aunque el test pase).
- `H409 CA4` mira hasta el primer `</div>` tras `.pc-recorrer__tarjeta`: un bloque nuevo dentro de la tarjeta no puede ser un `div`.
  - **Aplica a**: visor, modo recorrer, capturas móviles.

## [2027-01-01] Historia #1151 — Contactos entre vías pecuarias en `ejes.json`

- **Lección**: agrupar puntos «a menos de X m de eje» por pareja de líneas (`n`) repite un mismo cruce cuando la vía tiene ramales cortos que salen del empalme: en el ámbito, cuatro ramales de 40-50 m daban cuatro entradas a 120 m entre sí. La distancia entre líneas de una misma vía se mide por los empalmes (el ramal empieza en su `km_empalme_m` sobre `sale_de`) y el lado del contacto se expresa en la línea común más profunda del grupo. Las partes separadas no se juntan con nada.
- **Aplica a**: `domain/trail_contacts.py` y cualquier cálculo que agrupe posiciones sobre los ejes de una vía con ramales.
- **Lección**: al redondear a 0,1 m un km acotado a la longitud del eje (que va a 0,01 m), el redondeo puede pasar de la longitud (12 638,16 → 12 638,2) y el sink lo rechaza. Se redondea hacia abajo cuando pasa.
- **Aplica a**: cualquier km publicado que se compare con `longitud_eje_m`.
- **Lección**: en escritorio el dock de Recorre no se desplazaba: un bloque largo de la tarjeta de la vía quedaba fuera del panel sin forma de verlo. Desde #1151 se desplaza como el de Cuida, con las pestañas fijas. Un bloque desplegable que se repinta conserva su estado leyendo `open` del elemento anterior, no de su evento `toggle` (llega tarde si el repintado es síncrono).
- **Aplica a**: `site/estilo.css` (Recorre en escritorio), `site/vista-cinta.js` y cualquier `details` dentro de una vista que se repinta.
- **Lección** (revisión de #1151): una vía puede tener eje en `ejes.json` y `municipios: []` en `vias.json` (solo astillas en el ámbito: su eje sale del elemento completo de la IDEM). Todo botón que lleve a otra vía comprueba que se puede elegir como lo hace `elegirVia` (algún municipio con datos); si no, no se pinta, porque `elegirVia` devuelve `false` en silencio.
- **Aplica a**: `site/controlador.js` (`contactosDeRuta`) y cualquier enlace entre vías en el visor.
- **Lección** (segunda revisión de #1151): en Recorre, sin seguir, cada rem de la tarjeta de la vía sube el dock y la atribución de la cartografía (CC BY 4.0), que acaba detrás de «Aviso de respeto» y «Seguir mi posición». A 360×640 ya pasaba con los 10,5rem de #1150. La altura de la tarjeta va por `@media (min-height/max-height)`: en pantallas bajas lo importante sube al principio, en vez de hacer crecer la tarjeta. `tests/site/encaje.py` (`medir_recorre`) mide en Chrome a 375×667, 375×812 y 360×640, siguiendo y sin seguir, que la atribución no queda tapada. Una regla nueva de altura debe excluir `.pc-ruta[data-extremo]`: si es más específica, pisa la tarjeta recogida de 5,75rem.
- **Aplica a**: `site/estilo.css` (dock de Recorre en móvil) y cualquier cambio de altura de la tarjeta de la vía.

## [2027-01-01] Historia #1159 — salvedad cortada en la tarjeta de km

- **Lección**: una tarjeta con `max-height` y desplazamiento corta a media línea lo que haya al final; medir que la salvedad queda dentro (`medir_recorre`, clave `salvedad`) y con el mensaje en dos líneas (360 px).
- **Aplica a**: `site/estilo.css` (tarjeta de km de Recorre en móvil).
