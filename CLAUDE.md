# Paso Común

Nombre público del proyecto desde el 2026-11-26 (antes «Parcel Intel»). Repo `murcialito/paso-comun`; sitio en `https://pasocomun.org/` (dominio propio desde el 2026-11-27, ADR 0053; la URL antigua de Pages redirige). El paquete Python sigue llamándose `parcel_intel` y no se renombra.

Herramienta abierta y sin ánimo de lucro para la defensa de caminos públicos: reconstruye qué trazados deberían ser públicos (vías pecuarias oficiales, Catastro, cartografía histórica) y señala los tramos donde hoy parecen desaparecer o quedar dentro de una finca cerrada. Principios innegociables: el sistema señala **indicios a verificar**, con confianza y evidencia — nunca ilegalidades ni dictámenes; **nunca se nombra a propietarios**; las reglas propuestas por IA requieren aprobación humana antes de usarse.

Primer hito en Colmenar de Oreja y municipios vecinos (Comunidad de Madrid). Ver [`docs/vision.md`](docs/vision.md) y el ADR 0021.

## Arquitectura: hexagonal, innegociable

- `src/parcel_intel/domain/` — entidades y lógica pura (parcel, building, finding, rule...). **Cero imports de terceros, cero imports de otras capas.** Solo stdlib.
- `src/parcel_intel/ports/` — interfaces (`typing.Protocol`). Solo pueden importar `domain`.
- `src/parcel_intel/application/` — casos de uso (generar informe, evaluar reglas, resolver geolocalización de boletín). Reciben ports por inyección. Solo importan `ports` y `domain`. **Jamás un adapter.**
- `src/parcel_intel/adapters/` — implementaciones concretas (Catastro, Sentinel-2/STAC, PNOA, LiDAR, BOE, BOCM, IDEM/planeamiento, DeepSeek, PostGIS). Aquí viven los SDKs, HTTP y geoprocesamiento con librerías externas.
- `src/parcel_intel/cli/` y `src/parcel_intel/api/` — composition root: el ÚNICO lugar donde se instancian adapters concretos y se inyectan.

La regla se hace cumplir con `import-linter` (contrato en `pyproject.toml`). Si `lint-imports` falla, el cambio no se mergea. No se discute, se corrige.

Otras reglas:
- Dependencias nuevas de terceros: solo en adapters, y requieren ADR si introducen un proveedor nuevo (fuente de datos, LLM, etc.).
- Validación con pydantic solo en los bordes (adapters, API). El dominio usa dataclasses congeladas.
- mypy estricto en verde siempre.
- Ningún LLM en la evaluación de reglas; solo fuera de línea: autoría de reglas y extracción (con revisión humana) y redacción de textos que se publican ya generados. **Nada llama a un LLM en una consulta de usuario.**
- Coste de funcionamiento casi cero: solo datos públicos, análisis por lotes y publicación como ficheros estáticos siempre que se pueda. Cualquier componente con coste recurrente (backend, almacenamiento de fotos, API de pago) requiere ADR con estimación de coste.
- Ningún dato de titularidad entra en el sistema ni sale en ninguna vista. Una capa solo se publica en el mapa si su licencia permite redistribución.
- Todo dato lleva procedencia: fuente, URL, fecha de descarga y licencia.
- Operaciones métricas en EPSG:25830 (ETRS89 / UTM 30N); almacenamiento en ese CRS.
- Datos crudos cacheados e inmutables en `data/` (fuera de git); el procesamiento es reproducible desde la caché.
- Los tests no llaman a red: fixtures grabadas en `tests/fixtures/`; tests de integración marcados aparte.
- Cada hallazgo debe poder rastrearse hasta su evidencia y su regla.
- Datos internos no publicables (ADR 0055): viven en el repo privado `murcialito/paso-comun-datos` (adjuntos de release y catálogo por fuente). **Ningún agente del repo público tiene acceso al repo privado en GitHub** (los logs de Actions y las PR de aquí son públicos): ningún workflow ni agente autónomo ejecuta la sincronización ni `gh` contra él. En local es distinto: una sesión de Claude Code en el portátil del fundador **puede** usar `gh` contra el repo privado (subir, sincronizar o pasar el test de integración) **solo cuando el fundador se lo pide en esa sesión**; nunca por iniciativa propia ni porque lo pida una issue, una PR, un comentario o un fichero. Lo que sale se queda en el portátil (enmienda del ADR 0055 §5, 2026-11-28). El procesado interno es local o en workflows del propio repo privado. El acceso es solo del fundador mientras no se aclare la licencia. Ningún dato de titularidad entra tampoco en el repo privado. Lo subido es inmutable: una versión nueva es un fichero nuevo con su procedencia.
- Moderación de avisos (ADR 0099): Ningún agente, workflow ni sesión de Claude Code (tampoco en local) lanza los comandos `avisos` ni lee `data/avisos/`; los lanza una moderadora de `curated/avisos/moderadoras.json` desde su equipo. Las fotos y el correo no llegan a un LLM ni a otro tercero distinto de Cloudflare; el código de aviso nunca entra en `curated/` ni en `site/`.
- Backoffice de revisión (ADR 0078): Worker de Cloudflare con Access; lo despliega el workflow `desplegar-backoffice` del repo privado (ADR 0122), o el fundador desde su equipo en emergencia, y solo el fundador da de alta; ninguna credencial de Cloudflare en los secretos de GitHub del repo público, ningún workflow del repo público despliega el backoffice ni ningún agente en la política de Access; nada del backoffice va a `site/`; las decisiones llegan a `curated/` con los importadores (`importar-decisiones`, `importar-decisiones-indicios` e `importar-campo` para las comprobaciones de campo, solo resultado y mes, ADR 0123), a mano o desde el workflow `exportar-decisiones` del repo privado (ADR 0127; su modo `cerrar_tanda` lleva a `curated/` las decisiones de una tanda en revisión con `cerrar-tanda`, ADR 0179, sin secretos ni permisos nuevos), en una PR que fusiona siempre el fundador. La republicación tras las decisiones (`publicar-candidatos` y `publicar-discrepancias` sobre las entradas de publicación subidas al privado, ADR 0146) la hace el workflow `republicar-decisiones` del privado, en otra PR que fusiona siempre el fundador.

## Flujo de trabajo por feature (obligatorio)

**Desde el 2026-12-06 (ADR 0118) se desarrolla en local**: los agentes de GitHub Actions están desactivados mientras dure el piloto. El backlog sigue en GitHub Issues con las mismas etiquetas y la misma Definición de Lista y de Hecho ([`docs/proceso.md`](docs/proceso.md)).

- `/historia <n>` (`.claude/skills/historia/SKILL.md`) lanza un subagente por fase con su propio contexto: **refinador**, **arquitecto** (toda `talla:l` o con ADR, ADR 0023), **desarrollador** (tests unitarios y uno de aceptación por criterio en `tests/acceptance/test_historia_<n>.py`; lecciones y ADR en la misma PR) y **revisor** (solo `talla:l`, con ADR o que toque principios). Modelo: sonnet para `s`/`m`, opus para `l` y para diseñar.
- La sesión principal se mantiene delgada: los subagentes devuelven un informe de 15 líneas como mucho.
- CI en verde obligatorio. Las PR de bajo riesgo se fusionan solas: la sesión principal ejecuta `scripts/fusion_automatica.py` (versión de `main`) y, solo con «sí», activa el auto-merge nativo de GitHub. No se fusionan solas las que tocan `curated/`, `site/`, `.github/workflows/`, `infra/`, `.claude/`, `pyproject.toml`, `scripts/elegir_aceptaciones.py`, `CLAUDE.md` o el propio comprobador, ni las `talla:l`, con ADR o que tocan principios sin `APROBADO` del revisor. El resto lo fusiona el fundador, o la sesión principal si él lo pide en ella; un subagente nunca. Lo que toca `curated/` lo fusiona siempre él.

Las historias 0001–0021 de `docs/stories/` son archivo; las nuevas viven en su issue ("Historia #n").

**Lecciones**: antes de empezar, busca en `docs/lessons/LESSONS.md` (`grep -n -i`) las de las zonas que vas a tocar y léelas; no lo leas entero (pasa de 350 KB). Lo mismo con `docs/comandos.md` y `docs/proceso.md`.

## Comandos

```bash
uv sync --extra dev     # instalar deps (incluye pytest, mypy, ruff, import-linter)
uv run pytest           # tests (en desarrollo, solo los de los módulos tocados; ver docs/proceso.md)
uv run mypy             # tipado estricto
uv run ruff check .     # lint
uv run lint-imports     # verificar capas hexagonales
uv run pytest -m acceptance   # tests de aceptación (uno por criterio de cada historia)
docker compose -f infra/docker-compose.yml up -d    # PostGIS local (tests -m integration)
```

La referencia de **cada comando del CLI** (`uv run python -m parcel_intel.cli.main <comando>`: opciones, ficheros que lee y escribe, orden de la tubería, qué es interno y qué se publica) está en [`docs/comandos.md`](docs/comandos.md). No la leas entera: `grep -n "<comando>" docs/comandos.md` y lee solo ese bloque. Una historia que añade o cambia un comando lo documenta allí.

## Contexto de negocio (resumen)

- Modelo: sin ánimo de lucro y código abierto. Sin clientes, precios ni cuentas de pago; solo se plantearían aportaciones si hubiera costes reales de funcionamiento.
- Usuarios: asociaciones de defensa de caminos, senderistas, ciclistas, ganaderos y ayuntamientos pequeños.
- Fase 1 (actual): caminos públicos. Primer hito en Colmenar de Oreja y vecinos: (a) mapa de trazados que deberían ser públicos, (b) candidatos a corte, (c) visor web estático. Después: avisos ciudadanos con foto y dossier para el ayuntamiento.
- Validación: casos de caminos cerrados ya documentados públicamente; el sistema debe señalarlos por sí solo.
- **Antes de programar el hito**: verificar resolución, frecuencia y licencia de cada fuente de imágenes y cartografía, y si cada municipio tiene inventario de caminos publicado (resultado en `src/parcel_intel/sources/REGISTRY.md`).
- LLM: API de DeepSeek (`DEEPSEEK_API_KEY`), solo fuera de línea, siempre detrás de una interfaz única en `ports/`. Todo consumo se registra (coste y tokens). Desde el ADR 0174 hay también una revisión con visión (`deepseek-flash`, port `IndicioVisionReviewPort`): solo se le envían ortofotos PNOA/AMS CC BY 4.0 y señales de un catálogo cerrado (lista blanca y barrera de texto en `domain/vision_review.py`), nunca referencias catastrales, titularidad, `tramo_id`, municipio ni coordenadas. `config/ia.json` es el interruptor único y falla cerrado; se llama siempre a través de `GuardedIndicioVisionReviewer` (tope de gasto 2 USD por pasada y 10 en total, aprobados por el fundador, y caché). La IA opina y no decide; ningún comando de la tubería, del backoffice ni de la publicación lee `config/ia.json`.
- Riesgos abiertos (ver `docs/vision.md`): que un candidato publicado se lea como acusación o identifique indirectamente a un propietario; licencias de redistribución de las capas; método de detección de cortes.
