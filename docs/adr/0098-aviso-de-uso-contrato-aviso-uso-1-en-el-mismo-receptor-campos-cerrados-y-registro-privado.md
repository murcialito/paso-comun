# ADR 0098 — Aviso de uso «aquí se pasaba»: contrato `aviso_uso@1` en el mismo receptor, campos cerrados, sin texto libre y registro privado

- Estado: propuesta
- Fecha: 2026-12-02
- Historias: #498 (feature #492, épica #7). Decisiones del fundador del 2026-12-02 en #492. Se apoya en el ADR 0058 (privacidad y moderación), el 0064 (coste) y el 0077 (proveedor y contrato `aviso@1`); no los cambia. El número 0096 y el 0097 los ocupan PR abiertas (#496, #497 y #505) cuando se escribe este ADR.

## Contexto

Quien vive cerca de un camino recuerda por dónde se pasaba, y ninguna fuente oficial lo recoge. El fundador decidió (#492) recibir ese recuerdo como un aviso nuevo, siempre como pista para buscar documentos: que la gente pasara no hace público un camino. Es la señal con más riesgo de leerse como acusación o de identificar a alguien, así que no lleva texto libre, no se publica nada en esta entrega y ningún aviso nombra a nadie ni señala fincas. El receptor de #368 solo admite `aviso@1` y rechaza cualquier clave más.

## Decisión

1. **Tipo aparte, `aviso_uso@1`, en el mismo receptor.** Mismo endpoint `/avisos`, mismo Worker, mismo bucket privado con jurisdicción UE, mismo Turnstile (acción `aviso`); el Worker despacha por el valor de `contrato`. No es `aviso@2` porque no sustituye a `aviso@1`: los dos conviven con semántica distinta (`aviso@1` confirma o desmiente un indicio en una visita y se publica con las plantillas del ADR 0058; el de uso cuenta un recuerdo y no se publica), y una versión nueva obligaría a migrar el formulario (#369) y la moderación (#427, #428). Fuente única: `infra/avisos-worker/src/contrato_uso.js` (`CONTRATO_USO`).
2. **Campos, todos cerrados.** `contrato`; el tramo como `municipio`, `capa` y `trail_public_id` (el id público solo es único dentro de un municipio y una capa); `decada_desde` y `decada_hasta` (enteros múltiplos de 10, de 1900 a la década actual, desde ≤ hasta); `modo` (1 a 5 distintos de a_pie, bici, caballo, ganado, vehiculo: se puede haber pasado de varias formas); `estado_actual` (1 a 4 distintos de valla, cancela, cartel, cultivo, nada, no_se; nada y no_se solo solos); `fotos` (un rol antes/ahora por foto, de 0 a 2 fotos); `mayor_14` (true, LOPDGDD art. 7); `consentimiento_cita` (booleano, independiente del envío); `turnstile`; y `correo` opcional como en `aviso@1`. Listas guardadas en orden canónico. Ninguna clave de texto libre, punto ni coordenadas: cualquier otra clave rechaza el envío entero.

   | Clave | Obligatoria | Valores |
   |---|---|---|
   | `contrato` | sí | `"aviso_uso@1"` |
   | `municipio` | sí | `^[0-9]{5}$` (como `aviso@1`) |
   | `capa` | sí | `"discrepancias"` \| `"candidatos"` |
   | `trail_public_id` | sí | `^[0-9a-f]{16}(-[1-9][0-9]*)?$` (como `aviso@1`) |
   | `decada_desde`, `decada_hasta` | sí | entero (`Number.isInteger`; una cadena o un booleano no valen), múltiplo de 10, `1900 ≤ d ≤ década actual`, `desde ≤ hasta`. Década actual = `floor(año UTC de (ahora + 14 h) / 10) × 10` (mismo margen de 14 h que `mes_visita`) |
   | `modo` | sí | lista de 1 a 5 valores distintos de `["a_pie", "bici", "caballo", "ganado", "vehiculo"]`; se guarda en ese orden canónico |
   | `estado_actual` | sí | lista de 1 a 4 valores distintos de `["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]`; `nada` y `no_se` solo pueden ir solos; se guarda en ese orden canónico |
   | `fotos` | sí | lista de roles `"antes"` \| `"ahora"` (pueden repetirse), con tantos elementos como partes `foto` (0, 1 o 2); el rol k es el de la k-ésima parte `foto` del cuerpo |
   | `mayor_14` | sí | `true` |
   | `consentimiento_cita` | sí | `true` \| `false` estrictos (la casilla sale desmarcada: #499 manda `false` si no se marca) |
   | `turnstile` | sí | cadena de 1 a 2.048 caracteres |
   | `correo` | no | la misma validación que `aviso@1` (ADR 0077; ADR 0058 «Contacto») |

   El cuerpo es `multipart/form-data` como el de `aviso@1`, con el mismo lector: exactamente una parte `aviso` (JSON UTF-8, ≤ 4.096 bytes) y de 0 a 2 partes `foto`. El aviso que se guarda se reconstruye con los valores ya validados; nunca se copia el JSON recibido.
3. **Fotos**: como `aviso@1` (ADR 0077 §7): JPEG con lista blanca de segmentos, ≤ 1.000.000 bytes y 1600 px; aquí son opcionales.
4. **Tramo**: se valida solo la forma del id; la existencia la comprueban el formulario (#499, que solo ofrece tramos publicados) y la moderación (#500, contra `site/datos/<capa>/<ine>.geojson`). Comprobar la lista publicada obligaría al Worker a leer `site/datos`. El receptor no recibe ni guarda `candidate_id`, `record_id` ni geometría.
5. **Límites**: los de #368 (10 por IP y 30 en total al día) se comparten con `aviso@1`, más 1 aviso de uso por origen, tramo y día (`LIMITE_USO_TRAMO_DIA`, valor inicial no validado; constante y no variable de `wrangler.toml`). La clave del contador es `limite/<día>/uso/<HMAC de día, tramo e IP>`: ni la IP ni el tramo en claro. Mismo error `limite_diario`; ningún código de error nuevo. Misma semántica no atómica y a favor de la restricción que el ADR 0077 §9.
6. **Almacenamiento privado** bajo subprefijos de los que ya tienen ciclo de vida: `pendientes/uso/<código>/` (fotos y `aviso.json`, el último) y `contacto/uso/<código>.json`. Ninguna regla de ciclo de vida, variable ni plazo nuevos. El código de aviso no puede coincidir con el de ningún aviso con foto: se descarta si ya existe `pendientes/<código>/aviso.json` o `pendientes/uso/<código>/aviso.json` (3 intentos; si no, `503 no_disponible`). `aviso.json` lleva `contrato`, `codigo`, `recibido`, `municipio`, `capa`, `trail_public_id`, `decada_desde`, `decada_hasta`, `modo`, `estado_actual`, `mayor_14`, `consentimiento_cita`, `fotos` (nombre, rol, sha256, bytes, ancho, alto) y `tiene_contacto`.
7. **Moderación**: el prefijo `pendientes/uso/` y `contrato` distinguen el aviso de uso de un aviso con foto; la moderación de `aviso@1` (#428) solo considera `pendientes/<código>/` con el código en forma `XXXX-XXXX-XXXX`, así que no lo ve, y #500 lo lista con su marca «uso». Moderación humana obligatoria.
8. **Retención**: sin moderar, 3 meses; `aviso.json` se borra al decidir; las fotos de un aviso aprobado se borran al decidir (no se publican) y las de uno rechazado a los 7 días; contacto, 30 días tras la decisión y como máximo 120 desde la recepción; contadores, 1 día; el registro de decisión no caduca y se borra entero a petición con el código o el correo.

   | Dato | Plazo |
   |---|---|
   | `aviso.json` y fotos sin moderar | 3 meses desde la recepción (ciclo de vida de `pendientes/`, 88 días) |
   | `aviso.json` tras decidir | se borra al decidir (aprobar o rechazar) |
   | Fotos de un aviso de uso aprobado | se borran al decidir: en esta entrega no se publica ninguna foto de uso ni hay copia publicada |
   | Fotos de un aviso de uso rechazado | 7 días desde la decisión (ADR 0058) |
   | Contacto (`contacto/uso/`) | 30 días tras la decisión, como máximo 120 desde la recepción (ciclo de vida de `contacto/`, 119) |
   | Contadores (`limite/`) | 1 día |
   | Registro de decisión del aviso de uso | sin caducidad automática; se borra entero a petición con el código o el correo (RGPD art. 17, un mes) |

   Que las fotos de uso acompañen un dossier (#502) exigiría enmendar este ADR con el fundador; esta entrega no lo permite.
9. **Registro para el agregado (#500)**: solo en el bucket privado (`decisiones/uso/<código>.json`, forma exacta en la enmienda de #500) y en la copia local de la moderadora en `data/avisos/` (fuera de git), nunca en `curated/`, git ni `site/`. Lleva tramo (municipio, capa, id), décadas, modo, estado actual, roles de las fotos (sin fotos ni huellas), consentimiento, día de recepción (AAAA-MM-DD), estado, motivo de la lista cerrada, fecha de decisión, moderadora y código. Nunca: IP ni su huella, correo (solo en `contacto/uso/`), agente de usuario ni identificadores del navegador, token, nombre de fichero, metadatos, hora, punto, coordenadas, `candidate_id`, `record_id`, geometría ni texto libre.
10. **Texto del formulario** (lo consume #499), propuesto para el visto bueno del fundador:
    - Aviso: «Que la gente pasara por aquí no hace público un camino: también se pasa, con permiso, por caminos privados. Lo que cuentas es una pista para buscar documentos, no una prueba. No se publica ningún aviso uno a uno ni quién lo envía.»
    - Casilla: «Puede citarse, sin mi nombre, en un expediente.»
    - Huella (sha256 de `aviso|<aviso>\nconsentimiento|<casilla>`): `55fd55205fad6e78dd411ae2ca129df081baffc6f5064e0dcd403a27f99e3878`.
    - Validación del fundador: pendiente
11. **Nada se publica** en esta entrega. Una cifra agregada con N ≥ 3 avisos independientes, más adelante y con otro ADR.

## Coste

0 €, sin proveedor nuevo ni coste recurrente (ADR 0077, ADR 0064). El contador total se comparte, así que el almacenamiento sigue acotado por la cuenta del ADR 0077 §11: 30 × (2 × 1.000.000 + 4.096) B × 89 días ≈ 5,35 GB. Operaciones por aviso de uso: como mucho 7 de clase A (2 fotos, contacto, `aviso.json` y 3 contadores) y 5 de clase B en el caso normal (2 `head` y 3 lecturas de contadores; hasta 9 si el código colisiona dos veces, algo improbable con 60 bits); con el tope de 30 al día, ≤ 6.510 de clase A y ≤ 4.650 de clase B al mes, frente a 1 millón y 10 millones gratis (ADR 0077, tabla). Peticiones de Workers: dentro del mismo tope diario. CPU: una firma HMAC más con la clave ya importada (#383) y tres lecturas pequeñas; sin fotos es más barato que `aviso@1`.

## Consecuencias

- #499 envía `aviso_uso@1` con estos campos y los dos textos, y no se enciende sin la validación.
- #500 crea el lector de dominio comparándolo con `dump_usage_constants()` y `written_usage_notices()` de `tests/infra/nodo_worker.py`, lista con la marca «uso», guarda el registro en `decisiones/uso/` y fija su forma (con `independencia` y grupo) en una enmienda de este ADR.
- #428 y #373 solo tratan `pendientes/<código>/` y `contacto/<código>.json` con código en forma `XXXX-XXXX-XXXX`; los de uso los borra quien los modere (#500) y la caducidad por lotes los cubre cuando #373 o #500 la extiendan.
- #501 y #502 leen el registro privado; usar fotos de uso en un dossier exige enmendar este ADR con el fundador.
- Volver a desplegar el Worker es manual del fundador; desplegar no abre los avisos.
- `aviso@1` no cambia: mismos códigos de error, mismas operaciones de R2 y mismos tests de #368.
