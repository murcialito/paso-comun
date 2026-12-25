# ADR 0174 — IA revisora con visión, fuera de línea y apagable: port `IndicioVisionReviewPort`, DeepSeek `deepseek-flash`, interruptor único `config/ia.json`, tope de gasto y examen con las decisiones del piloto

- Estado: propuesta (la acepta el fundador al aprobar la PR de la hija A, #1053; los topes ya los aprobó él el 2026-12-25)
- Fecha: 2026-12-25
- Historia: #1042 (madre; épica #1040). Hijas: #1053 (capa enchufable), #1054 (examen), #1055 (más entradas).
- Amplía el ADR 0019 (DeepSeek, port por capacidad, reintentos, coste por llamada). No cambia los ADR 0078, 0133 ni 0148.

## Contexto
Al revisar el piloto, cada duda del fundador ha acabado en una regla determinista (#1006, #1017–#1020, #1039). La épica #1040 propone una IA que haga una revisión parecida y le deje preguntas concretas. Antes de integrar nada hay que medir si acierta, con las decisiones del piloto como examen (en `curated/indicios`, 124 tramos resueltos: 100 aprobados y 24 rechazados, más 67 huérfanas de la publicación anterior). Es un uso nuevo de un LLM, más cerca de la evaluación que la autoría de reglas del ADR 0019, y con imagen.

Decisiones del fundador (2026-12-25):
- proveedor DeepSeek con `deepseek-flash`, el único modelo con visión según `api-docs.deepseek.com/guides/vision`;
- umbral: ≥ 90 % de rechazos detectados y ≤ 2 % de aprobados marcados, con ajuste y medida en mitades distintas, intervalo al 95 % y ~10 casos por tipo;
- IA enchufable: interruptor único, tope de gasto con parada automática, proveedor intercambiable y ningún resultado imprescindible.

## Decisión
1. **Port por capacidad** `IndicioVisionReviewPort` (`identity`, `estimate`, `review`) con entidades en `domain/vision_review.py`. No se amplía `RuleAuthoringPort` ni se crea un `complete()` genérico (ADR 0019). Todo lo del proveedor vive en `adapters/deepseek/`: cambiar de proveedor es escribir otro adapter del mismo port.
2. **Interruptor único** `config/ia.json` (`ajustes_ia@1`): `activa`, `proveedor`, `modelo` y los topes. Falla cerrado (ausente o inválido = apagada). Apaga todo uso de un LLM, también `review propose`. Ningún comando de la tubería, el backoffice ni la publicación lo lee: sin IA, todo funciona igual.
3. **Tope de gasto** por pasada y total, comprobado **antes** de cada llamada con una estimación máxima: 1024 tokens por imagen (documentado por DeepSeek), los bytes del texto y `max_tokens`, todo a precio de hora punta. Al alcanzarlo, la pasada se detiene y queda registrado. El envoltorio `GuardedIndicioVisionReviewer` es la única forma de llamar al proveedor.
4. **Registro y caché.** `data/derived/ia/consumo.jsonl` guarda cada evento (llamada, caché, tope, respuesta inválida) con tokens y coste, sin imágenes, prompts ni respuestas. `data/derived/ia/respuestas/<sha>.json` sirve para reproducir sin pagar. El coste registrado es una cota superior (precio de punta).
5. **Qué se envía y qué nunca.** Se envían recortes JPEG de la ortofoto PNOA reciente y del vuelo AMS 1956-1957 (CC BY 4.0, scne.es y ejercito.defensa.gob.es; obra derivada con el trazo dibujado), sin metadatos, y pares señal/valor de un catálogo cerrado. Nunca se envían referencias catastrales, titularidad, nombres, `tramo_id`, municipio, coordenadas, textos de la feature, notas de revisión ni imágenes de la IDEM, Street View, Bing o Google. Se hace cumplir con una lista blanca de vuelos y una barrera de texto en el dominio.
6. **Preguntas cerradas** (`preguntas_revision_ia@1`, 8 preguntas, cada una con su justificación de ≤ 300 caracteres) y una sugerencia `parece_rechazable`, `parece_aprobable` o `no_concluyente`. El prompt está versionado (`prompt_revision_ia@1`, huella fijada por test).
7. **Examen** (`examen_ia@1`): un caso por tramo resuelto. Mitades fijas por hash dentro de cada estrato (tipo y decisión). Métricas con intervalo de Wilson al 95 %, globales, por tipo y sobre los rechazos que no caza ninguna regla activa. El veredicto (`cumple`, `no_cumple` o `no_concluyente`) se da solo sobre la mitad de medida, y sale `no_concluyente` si esa mitad se vio con más de una versión de prompt. El informe es local (`data/derived/ia_revisora/`).
8. **La IA opina, no decide.** Nada de esto cambia la cola, el backoffice, `site/` ni `curated/`. Integrar la sugerencia exige otra historia, otro ADR y la decisión del fundador con el informe delante.

## Datos enviados a DeepSeek: cláusulas leídas el 2026-12-25
- Política de privacidad (actualizada el 10-02-2026). Recoge las entradas (prompts, ficheros y fotos) y entre sus fines lista mejorar y desarrollar los servicios, incluido **entrenar modelos**, también por entidades del grupo. Hay un derecho a oponerse al entrenamiento por correo a privacy@deepseek.com, sin opción en la consola. **No fija plazos de retención**: guarda los datos mientras existe la cuenta y para otros fines. Trata y almacena **en la República Popular China**. Comparte con proveedores de servicios, entidades del grupo y autoridades cuando la ley lo exige. Dice que no extrae datos faciales de las fotos.
- Condiciones de la Open Platform (en vigor desde el 29-04-2026). Las entradas son del usuario, y DeepSeek le cede sus derechos sobre las salidas. El usuario responde de tener derechos sobre lo que envía y, si trata datos personales, de su base legal. No hay cláusula de confidencialidad ni de retención (remiten a la política). Rigen la ley china y los tribunales de Hangzhou.
- Consecuencia: todo lo que se envía hay que darlo por público y reutilizable por DeepSeek. Por eso solo sale lo que ya es público con una licencia que lo permite (CC BY 4.0, con su atribución en el informe) y señales sin datos personales. Si el fundador quiere, puede pedir la oposición al entrenamiento por correo, pero el diseño no depende de ello.

## Alternativas consideradas
- Anthropic (Opus o Sonnet), Gemini u OpenAI: mejores condiciones de retención, pero el fundador eligió DeepSeek (ya aprobado en el proyecto, más barato y con crédito). El port permite cambiar.
- Variante solo de texto, sin imagen: descartada porque `deepseek-flash` sí tiene visión. Las señales estructuradas ya las mide #1041 sin LLM.
- Enviar las imágenes de la IDEM (1975 y 1991): también CC BY 4.0, pero llevan un aviso obligatorio y no hacen falta para las preguntas. Fuera, por minimizar.
- Tope solo total, o solo al final de la pasada: no evita pasarse en una pasada larga. Se comprueba antes de cada llamada.
- Variable de entorno como interruptor: no la verían las integraciones futuras al empaquetar. Un fichero versionado es el único sitio.

## Consecuencias
- Coste: unos 0,002 USD típicos por indicio y ~0,005 como máximo a precio de punta. Una pasada de 124 casos cuesta ≤ 0,6 USD. Topes aprobados por el fundador (2026-12-25): 2 USD por pasada y 10 en total. Sin coste recurrente.
- `docs/vision.md` y `CLAUDE.md` ganan un uso más del LLM fuera de línea: la prueba de revisión, que opina y no decide.
- Riesgos aceptados: el contrato de JSON con imagen y el precio se verifican en el cierre de #1053 con una llamada real en local (lección de la historia 0019). Con 24 rechazos de hoy, el veredicto saldrá casi seguro `no_concluyente` hasta que la hija C añada las huérfanas.
- **Auditorías a ciegas, si se integra (propuesta para otra historia)**: en cada tanda, una muestra fija por hash del 10 % de los indicios (y al menos 10) se revisa sin ver la sugerencia. Se mide la concordancia con las mismas métricas y el mismo umbral. Si baja del umbral en dos tandas seguidas, la sugerencia se apaga con `config/ia.json` hasta una nueva medición. La revisora no ve qué indicios son de la muestra.

## Valores
Aprobados por el fundador el 2026-12-25: `tope_usd_pasada = 2.0` y `tope_usd_total = 10.0`. Iniciales, a revisar con el informe: `max_tokens = 1200`, como mucho 4 ventanas y 2 vuelos por ventana, y `temperature = 0`.

## Notas de la implementación de #1053
- `InvalidVisionReviewRequestError` vive en `domain/vision_review.py` (el dominio lo lanza al construir la petición y no puede importar `ports/`); los otros tres errores nuevos están en `ports/errors.py`.
- `review propose` del ADR 0019 es el comando `author`: lee `config/ia.json` antes de abrir la base de datos o leer la clave, y sale con 1 si la IA está apagada.
- `TokenEstimate` lleva el `TokenPrice` de punta con el que se cobra, para que el envoltorio calcule el máximo sin conocer al proveedor.
- El precio y el contrato del modo JSON con imagen se comprueban con el CA8 (local, con clave), no en CI.

