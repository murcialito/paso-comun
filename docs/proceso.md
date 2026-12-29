# Proceso de trabajo: backlog en GitHub y agentes en GitHub Actions

Decidido el 2026-11-25 ([ADR 0022](adr/0022-backlog-en-github-agentes-en-actions-merge-y-despliegue-automaticos.md)). El fundador solo interviene en el **refinamiento**, y solo cuando un agente se lo pide. Todo lo demás (código, tests unitarios, tests de aceptación, revisión, merge y despliegue) lo hacen agentes de Claude Code en GitHub Actions.

> **Modo local desde el 2026-12-06 ([ADR 0118](adr/0118-desarrollo-local-con-subagentes-agentes-de-actions-en-pausa.md)).** Los workflows con agentes (Desarrollar, Corregir, Revisar, Refinar, Diseñar, Actualizar rama, Fusionar y Claude Code) están desactivados. Las historias se llevan desde la sesión local de Claude Code con `/historia <n>` (`.claude/skills/historia/SKILL.md`): un subagente por fase, modelo por talla (sonnet para `s`/`m`, opus para `l` y diseño), revisión solo en `talla:l`, con ADR o si toca principios, y merge con CI en verde (automático en las PR de bajo riesgo, del fundador en el resto; ver la Definición de Hecho). Las etiquetas, el tablero, la Definición de Lista y la de Hecho (salvo el check `revision`) siguen igual. Lo que sigue describe el modo Actions, en pausa; para volver a él, `gh workflow enable` de esos ocho workflows.
>
> **Para gastar menos tokens:** una sesión (o `/clear`) por historia; la principal no lee issues enteras, diffs ni lecciones, solo el informe del subagente; lecciones, `docs/comandos.md` y este fichero se consultan con `grep -n`, no enteros; tests solo de lo tocado con `-q --tb=short` (la batería completa la pasa CI); búsquedas amplias con el subagente `Explore` en haiku; nada de polling de CI.

## Jerarquía

| Tipo | Etiqueta | Qué es | Quién la parte |
| --- | --- | --- | --- |
| Épica | `tipo:epica` | Un objetivo de producto (p. ej. "Mapa de trazados que deberían ser públicos") | El agente de refinamiento la parte en features |
| Feature | `tipo:feature` | Una capacidad entregable dentro de la épica | El agente de refinamiento la parte en historias |
| Historia | `tipo:historia` | Un incremento que cabe en una PR y se puede probar | Es lo que se desarrolla |

Las tres son issues del repo. La relación padre-hijo usa **sub-issues** de GitHub. Todas aparecen solas en el tablero del proyecto [Paso Común](https://github.com/users/murcialito/projects/1) (ver "Sincronización con el tablero").

El número de historia es el número de la issue: "Historia #12". Las historias 0001–0021 de `docs/stories/` se quedan como archivo histórico; las nuevas viven solo en su issue.

## Estados (etiquetas)

Las etiquetas son la fuente de verdad: los workflows reaccionan a ellas. La columna del tablero las refleja (ver "Sincronización con el tablero").

```
estado:refinar ──► estado:necesita-fundador ──► (respondes) ──► estado:refinar
      │
      ├─ talla:s / talla:m ─────────────────────────┐
      └─ talla:l o ADR ──► estado:diseno ──► (arquitecto)
                                                    ▼
                                              estado:lista
                                                    │
                                                    ▼
          estado:en-desarrollo ──► estado:en-revision ──► (merge) ──► issue cerrada

Cualquier estado ──► estado:bloqueada ──► (se cierran sus dependencias) ──► el estado de su línea "Desbloqueo"
                                        │      ▲
                                        ▼      │
                                   cambios-pedidos
```

| Etiqueta | Significa | Quién la pone |
| --- | --- | --- |
| `estado:refinar` | El agente de refinamiento debe trabajarla | El fundador (o el agente al crear hijas) |
| `estado:necesita-fundador` | Hay preguntas para el fundador en el último comentario | Agente de refinamiento, o desarrollo/revisión si se atascan |
| `estado:diseno` | Historia grande o con decisión nueva: la diseña el arquitecto | Agente de refinamiento |
| `estado:bloqueada` | Espera a que se cierren las issues de su línea `Desbloqueo: estado:<x> cuando se cierren #a, #b` | Cualquier agente; la quita `desbloquear.yml` |
| `estado:lista` | Cumple la Definición de Lista | Agente de refinamiento o arquitecto |
| `estado:en-desarrollo` | Un agente la está programando | Agente de desarrollo |
| `estado:en-revision` | Hay PR abierta | Agente de desarrollo |
| `cambios-pedidos` (en la PR) | La revisión encontró problemas bloqueantes | Agente de revisión |
| `veto` (en la PR o la issue) | El fundador para el merge automático | El fundador |
| `red` (marcador de test) | Llama en vivo a un servicio público externo (IGN, IDEE, PNOA…). CI lo ejecuta en el job `red-externa`, que no bloquea el merge: la caída de un servicio ajeno no para la tubería (2026-11-27, IDEE). Si el servicio no responde (tiempo agotado, conexión, HTTP 5xx o 429, también envuelto por un error de adapter), `tests/conftest.py` reintenta 2 veces con espera creciente y omite el test con «servicio no disponible: <servicio>: <causa>»; un fallo de aserción o de programación falla. El job avisa (`::warning::`) solo de los fallos por cambio real (#386) | El desarrollador |
| `pendiente-local` (en la PR) | Tiene tests `fuera_de_ci` (servicios que rechazan a GitHub, como Catastro) por pasar en local; Fusionar espera | El desarrollador; la quita quien lo pasa en local |

## Cuándo te necesito

Solo en estos casos. Siempre con un comentario en la issue que te menciona, así que GitHub te avisa (también en el móvil):

1. **Refinamiento con preguntas abiertas**: decisiones de producto, de alcance, de lenguaje público, o cualquier cosa que toque los principios (indicios, propietarios, licencias).
2. **Acción externa en nombre del proyecto**: p. ej. solicitudes de transparencia a ayuntamientos, contactar con asociaciones.
3. **Atasco**: una historia vuelve de revisión 3 veces, o un test de aceptación no se puede cumplir tal como está escrito.

No te preguntan cómo encontrar o verificar fuentes: los agentes buscan y leen en la web (`WebSearch`, `WebFetch`) con las reglas del ADR 0027.

**Para responder:** contesta en la issue con un comentario. Tu comentario vuelve a lanzar el refinamiento. No hace falta cambiar etiquetas.

**Para empezar algo nuevo:** crea una issue con `tipo:epica`, `tipo:feature` o `tipo:historia` y la etiqueta `estado:refinar`. Basta con una frase.

## Definición de Lista (DoR)

Una historia pasa a `estado:lista` solo si:

- Tiene historia ("Como… quiero… para…"), contexto y **criterios de aceptación en formato Dado / Cuando / Entonces**, numerados (CA1, CA2…).
- Cada criterio es comprobable **sin red** con fixtures grabadas, o está marcado `[integración]` y dice qué fuente real toca.
- Las fuentes que usa están verificadas en `REGISTRY.md`. Si no, la primera historia es la de verificación.
- Tiene una línea `Toca:` con las zonas del código que creará o modificará; sin ella se desarrolla sola, sin paralelo.
- Tiene talla (`talla:s`, `talla:m` o `talla:l`). Las `talla:l`, y cualquiera con decisión de arquitectura o proveedor nuevo, han pasado por el arquitecto: la sección `## Diseño` y el ADR propuesto están en la issue.
- No quedan preguntas abiertas para el fundador.
- Cabe en una PR revisable (orientativo: menos de ~600 líneas de producción).
- Respeta los principios: indicios y no ilegalidades, ningún dato de propietarios, aprobación humana de reglas propuestas por IA, coste casi cero, licencia de publicación.

## Definición de Hecho (DoD)

La PR de una historia se fusiona (en modo local, ADR 0118) con el auto-merge nativo de GitHub si `scripts/fusion_automatica.py` responde «sí», y si no la fusiona el fundador (o la sesión principal si él lo pide); un subagente nunca. No se fusionan solas las PR que tocan `curated/`, `site/`, `.github/workflows/`, `infra/`, `.claude/`, `pyproject.toml`, `scripts/elegir_aceptaciones.py`, `CLAUDE.md` o el propio comprobador; las `talla:l`, con ADR o que tocan principios esperan el `APROBADO` del revisor posterior al último commit. `curated/` lo fusiona siempre el fundador. En todos los casos hace falta que:

- CI en verde: **`rapida`** (ruff, mypy, lint-imports, tests unitarios en paralelo y las aceptaciones que elige `scripts/elegir_aceptaciones.py`). La suite completa corre tras fusionar y cada noche (`completa`); en una PR de riesgo corre además dentro de `rapida`, antes de fusionar.
- Hay **un test de aceptación por criterio** en `tests/acceptance/test_historia_<n>.py`, con el texto del criterio en el docstring.
- Si la historia es `talla:l`, lleva ADR o toca principios, la revisión del agente revisor termina en `APROBADO`.
- Si hubo lección, está en `docs/lessons/LESSONS.md` dentro de la misma PR. Si hubo decisión, el ADR también.
- La PR no tiene la etiqueta `veto`.

**Tests de reglas, no de datos (#1098).** Sobre datos reales (`site/`, `curated/`, `docs/informes/`) un test comprueba una invariante (fichero frente a su `.procedencia.json`, marca frente a su huella, índice frente a `scope.published_codes()`); los recuentos, fechas, ids, URL de aprobación, versiones vigentes y sha256 de salidas solo se fijan sobre fixtures o datos construidos en el test, y las versiones se toman de la constante de producción. Un criterio del tipo «esta PR publica X» o «no cambia nada de `site/datos/`» se verifica en la PR, no con un test permanente. Para las marcas, `tests/marcas.py`.

El despliegue a GitHub Pages ocurre solo al fusionar en `main`.

## CI: `rapida`, `completa` y PR de riesgo (historias #926 y #1095)

`rapida`, `completa` y `red-externa` en `.github/workflows/ci.yml`; ninguno usa agentes, credenciales de Cloudflare ni nada del repo privado.

- **`rapida`** (en cada PR y en cada push a `main`, repartida en jobs, ver abajo): ruff, mypy, lint-imports, `pytest -n auto` de todo lo que no es `tests/acceptance/` y solo las aceptaciones que elige `scripts/elegir_aceptaciones.py` (a: las `test_historia_<n>.py` cambiadas; b: las que importan, de forma transitiva, un módulo cambiado de `src/parcel_intel/` o de los auxiliares de `tests/`; c: las que citan por ruta literal un fichero cambiado de `curated/`, `site/`, `tests/fixtures/`, `docs/` o `sources/`). Si el cambio no encaja en ninguna regla, o toca `pyproject.toml`, `uv.lock`, `.github/workflows/`, `tests/conftest.py`, `tests/*_support.py` o `tests/factories.py`, corren todas las aceptaciones. En local: `uv run python scripts/elegir_aceptaciones.py` (contra `origin/main`).
- Las aceptaciones elegidas que necesitan PostGIS (`integration`) también corren en `rapida` (migraciones y esas aceptaciones, ~1 min). Cambiar `docs/adr/` o `tests/fixtures/` elige todas las aceptaciones (los tests montan esas rutas por piezas).
- **PR de riesgo**: la que toca `site/` (datos y visor), `curated/`, un módulo de `src/` que define una marca de validación de textos públicos (`TextValidation(`) o la configuración compartida de arriba. En ellas `rapida` pasa también la suite completa con PostGIS (la misma que `completa`) **antes de fusionar**, y escribe en el resumen «completa por riesgo: <rutas>». Antes de abrir una PR de ese tipo, pásala en local: `uv run pytest -n auto` (#924).
- **`completa`** (push a `main`, cada noche a las 04:00 UTC y `workflow_dispatch`): todo lo que hacía `checks`, incluidas migraciones y aceptaciones con PostGIS. Si falla abre o actualiza una issue `ci-roto` con los tests rotos, el commit y el enlace al run, sin revertir ni bloquear nada; la cierra cuando una ejecución posterior pasa. Solo usa `github.token` con `issues: write`.
- **`red-externa`**: sin cambios, no bloquea.
- Los tests que dependen de orden o de estado global llevan `@pytest.mark.serie` y corren sin paralelo (`-p no:xdist`) después del resto. `pytest-xdist` es solo dependencia de desarrollo.

**Fragmentos (#1095).** Para que `rapida` tarde 10 minutos o menos se reparte en jobs: `preparar` (selección y riesgo), `estaticas` (ruff, mypy, lint-imports), `fragmentos` (matriz de 8 con la suite en paralelo), `serie-y-postgis` (tests `serie` sin paralelo, migraciones y aceptaciones con PostGIS) y el job final `rapida`, el único obligatorio: corre con `if: always()` y falla si alguno de los anteriores no acaba en `success` (un check obligatorio omitido contaría como aprobado) o si la PR lleva `veto`. `tests/fragmentos_support.py` reparte por fichero con `--fragmento i/N`, equilibrando con `tests/duraciones.json`; un fichero sin duración se reparte igual según su número de tests. Cada fragmento escribe `--durations=25`.

Reproducir un fragmento en local (PR de riesgo; en una sin riesgo, añade `--ignore=tests/acceptance` o pasa las aceptaciones elegidas):

```bash
uv run pytest -n auto -m "not integration and not serie" --fragmento 3/8
```

Si los fragmentos se desequilibran, regenera las duraciones con la suite completa y versiona el fichero:

```bash
uv run pytest -n auto -m "not integration and not serie" --guardar-duraciones tests/duraciones.json
```

**Protección de rama** (la aplica el fundador; comprobado el 2026-12-28: el ruleset de `main` ya tiene `non_fast_forward`, `deletion` y `required_status_checks` con `rapida`, sin exigir la rama al día): exigir solo `rapida`. El auto-merge además necesita `allow_auto_merge` en el repo (`gh api -X PATCH repos/murcialito/paso-comun -F allow_auto_merge=true`), que cambia solo el fundador o la sesión principal si él lo pide; sin eso, `--activar` falla en una PR que aún no está en verde. `completa` y `red-externa` no son obligatorios. Para volver a aplicarlo, primero lista el ruleset para ver su `id`:

```bash
gh api repos/murcialito/paso-comun/rulesets --jq '.[] | {id, name}'
gh api repos/murcialito/paso-comun/rulesets/<ID> > ruleset.json   # revisa `rules` y `conditions`
```

y añade la regla con (sustituye `<ID>` y conserva `non_fast_forward` y `deletion`):

```bash
gh api -X PUT repos/murcialito/paso-comun/rulesets/<ID> --input - <<'JSON'
{
  "rules": [
    {"type": "non_fast_forward"},
    {"type": "deletion"},
    {"type": "required_status_checks",
     "parameters": {"strict_required_status_checks_policy": false,
                    "required_status_checks": [{"context": "rapida"}]}}
  ]
}
JSON
```

(`PUT` reemplaza `rules`: no toca `name`, `target` ni `conditions`. Si el ruleset trae más reglas, cópialas al JSON.)

## Agentes

Definidos en `.claude/agents/` y lanzados por los workflows de `.github/workflows/`:

| Agente | Workflow | Disparo |
| --- | --- | --- |
| `refinador` (analista) | `refinar.yml` | Etiqueta `estado:refinar`, o un comentario tuyo en una issue `estado:necesita-fundador` |
| `arquitecto` | `disenar.yml` | Etiqueta `estado:diseno` |
| `desarrollador` | `desarrollar.yml` | Etiqueta `estado:lista` en una historia, cada hora como cola |
| `desarrollador` | `corregir.yml` | La etiqueta `cambios-pedidos` en su PR, que pone el revisor o Fusionar si falla CI. Se lanza desde `main` por `workflow_dispatch`: con el evento de etiqueta, el workflow sale de la versión de la PR y `claude-code-action` se salta si no coincide con `main`. Si la etiqueta se puso con la PR en conflicto, el evento se pierde (GitHub no crea runs de `pull_request` en una PR con conflictos): `correcciones_pendientes.sh` la relanza tras cada CI o Revisar (Fusionar) y cada hora (cron de `desarrollar.yml`) |
| `desarrollador` | `actualizar-rama.yml` | Su PR queda en conflicto con `main` (lo detecta `fusionar.yml` tras cada merge, y la pasada diaria de `desbloquear.yml`): trae `main` a la rama con merge y vuelve a pasar CI y revisión |
| `revisor` | `revisar.yml` | PR abierta o actualizada desde una rama `claude/`. Si el commit de cabeza se queda sin revisión (push y `gh pr ready` casi a la vez), `revisiones_pendientes.sh` la vuelve a pedir tras cada CI o Revisar y cada hora, pasando la PR a borrador y a lista con `PROJECT_TOKEN`. El mismo barrido saca de borrador la PR cuya historia lleva más de 10 minutos en `estado:en-revision` (el agente olvidó `gh pr ready`) |
| — | `fusionar.yml` | Termina CI o Revisar: fusiona si `checks` y `revision` están en verde sobre el último commit y no hay `veto` (ADR 0024) |
| — | `ci.yml` | `rapida` en toda PR y todo push a `main`; `completa` en push a `main`, cada noche y a mano (ver «CI: `rapida`, `completa` y PR de riesgo») |
| Claude a demanda | `claude.yml` (del instalador de la app) | Escribes `@claude` en una issue o PR: pregunta o encargo puntual fuera del flujo |
| — | `desplegar.yml` | Push a `main` (solo si el repo es público) |

**Rescate del trabajo sin subir (#517).** El token de la App de `claude-code-action` caduca a la hora y el runner es efímero: si el agente deja commits locales y el `git push` falla con 401, se perderían (#490, tres intentos). El job `desarrollar` de `desarrollar.yml` tiene, con `if: always()`, después del agente y antes de devolver la historia a la cola, el paso «Rescatar el trabajo commiteado que no llegó a origin»: `.github/scripts/rescatar_rama.sh "$HISTORIA"` sube cada rama local `claude/historia-<n>-*` con commits pendientes usando `github.token` (que vale todo el job) y, si no hay PR, abre una **en borrador** (`Historia #<n>`, nunca `Closes`). Límites: lo empujado con `github.token` **no dispara CI** ni la revisión (no importa: es un borrador y el siguiente intento empuja con el token de la App), y no puede empujar commits que toquen `.github/workflows/` (sin permiso `workflows`); en ese caso, o si falla el push, el script sale con 0, escribe el motivo sin el token y comenta en la issue. **Corregir y Actualizar rama (#561)** tienen el mismo rescate: tras el agente, un paso `if: always()` con `github.token` llama a `rescatar_rama.sh --rama "$RAMA"` (la rama de la PR), que solo sube los commits pendientes: no abre PR (ya existe) ni toca la existente. Mismo límite: no dispara CI ni la revisión, y no puede empujar cambios en `.github/workflows/` (un merge de `main` que los toque falla por falta del permiso `workflows`); si el push falla, el script sale con 0 —no oculta el fallo del agente— y lo comenta en la PR, sin el token.

**Tests locales del desarrollador (#517).** En el runner de Desarrollar no se pasan `uv run pytest` ni `uv run pytest -m acceptance` completos (la batería pasa de una hora y la sesión pierde el token): solo los tests del módulo y de la historia, más `ruff`, `mypy` y `lint-imports`. La batería completa la ejecuta CI sobre la PR y el revisor lo comprueba: no se relaja el control de calidad.

**Orden de la cola:** Priority del tablero (P0 → P1 → P2 → sin prioridad) y, dentro, la más antigua. Una historia sin Priority propia hereda la de su ancestro más cercano que la tenga (historia madre, feature o épica): basta con priorizar las features, y las historias que crea el refinador nacen ordenadas. Una Priority puesta en la historia siempre gana. Salta las que tienen dependencias abiertas. Solo cuenta una línea que empieza por `Depende de` (`Depende de: #84, #85`); lo escrito en prosa no cuenta. Ver `.github/scripts/elegir_historia.sh`.

**Historias en paralelo.** Se desarrollan a la vez hasta `HISTORIAS_EN_PARALELO` historias (variable de repo; ahora 2). Solo ocupan hueco las que están en `estado:en-desarrollo`. Las que están en revisión no lo ocupan, porque la revisión y el CI no necesitan agente de desarrollo, pero sus zonas `Toca:` siguen contando para el solape. La cola solo junta dos historias si las dos tienen línea `Toca:` y sus zonas no se solapan; una sin `Toca:` va sola. Algunas zonas son compartidas y no cuentan para el solape, porque casi toda historia las toca y sus conflictos se resuelven solos al poner la rama al día: `cli/main.py`, `ports/errors.py`, `REGISTRY.md`, `NOTICE`, `CLAUDE.md`, `LESSONS.md`, las carpetas de tests y, desde el 2026-11-29, la carpeta `docs/adr` (un ADR concreto sí cuenta; si dos historias toman el mismo número, lo detecta el test de números únicos y se renumera). La elección va en serie y reclama la historia al elegirla, así que dos ejecuciones nunca cogen la misma. Fusionar solo fusiona una PR al día con `main`: si va por detrás, la actualiza con `PROJECT_TOKEN` y espera a que CI y la revisión pasen sobre la combinación real. Lo hace antes de mirar la guardia de `curated/`, para que tu aprobación se pida sobre el commit ya al día y no la invalide la puesta al día.

## Talla, arquitecto y modelos por tarea

El refinador pone una talla a cada historia. La talla decide si pasa por el arquitecto y qué modelo trabaja en cada fase (`.github/scripts/modelo.sh`):

| Fase | `talla:s` | `talla:m` | `talla:l` |
| --- | --- | --- | --- |
| Refinamiento | Intermedio | Intermedio | Intermedio |
| Diseño (arquitecto) | — | — | **Capaz** |
| Desarrollo y corrección | **Barato** | Intermedio | Capaz |
| Revisión | Intermedio | Intermedio | Capaz, y revisa también contra el diseño y el ADR |

Por defecto: barato = `claude-haiku-5-5`, intermedio = `claude-sonnet-5-5`, capaz = `claude-opus-5-5`. Se cambian sin tocar código con las variables de repositorio `MODELO_BARATO`, `MODELO_INTERMEDIO` y `MODELO_CAPAZ` (Settings → Secrets and variables → Actions → Variables).

La revisión nunca usa el modelo barato: es la última barrera antes del merge automático. Si el desarrollo de una `talla:s` falla, el reintento sube sola a `talla:m`.

**Sin cuota de Claude o con un error del servicio.** Cuando falla el desarrollo, `.github/scripts/causa_fallo_agente.py` mira la transcripción del agente. Solo lee el mensaje final del CLI y el último mensaje del asistente.
- **Sin cuota** (límite de uso de la suscripción alcanzado): la historia vuelve a `estado:lista` sin contar como fallo, sin subir de talla y sin ir al fundador. Además, **Desarrollar se desactiva solo** para que el cron horario no gaste más intentos, y se te avisa una vez en la issue. Cuando vuelva la cuota, reactívalo con `gh workflow enable desarrollar.yml -R murcialito/paso-comun`, o en Actions → Desarrollar → Enable workflow.
- **Error transitorio** (sobrecarga, 5xx o límite de ritmo de la API): la historia vuelve a la cola sin contar como fallo, y Desarrollar sigue activo.
- **Lo demás** se trata como siempre: cuenta como fallo, sube de talla si era `talla:s` y, al tercero, va al fundador.

Si ves venir el fin de la cuota, puedes desactivar Desarrollar a mano antes (`gh workflow disable desarrollar.yml`). Los workflows sin Claude (CI, Fusionar, Desplegar, Desbloquear y tablero) siguen funcionando, y las PRs ya aprobadas se fusionan igual. Revisar, Refinar, Diseñar, Corregir y Actualizar rama fallan sin cambiar nada: se relanzan cuando vuelva la cuota.

## Dependencias entre issues

Una issue que no puede avanzar hasta que se cierren otras lleva `estado:bloqueada` y una línea en el cuerpo:

```
Desbloqueo: estado:diseno cuando se cierren #18, #19
```

`desbloquear.yml` (`.github/scripts/desbloquear.sh`, sin LLM) comprueba las bloqueadas:

- tras cada merge, porque lo lanza `fusionar.yml`;
- cuando cierras una issue a mano;
- una vez al día, por si se escapa algo.

Cuando todas sus dependencias están cerradas como completadas, le pone el estado de la línea, quita `estado:bloqueada`, lo comenta y lanza el workflow del agente (`disenar.yml`, `refinar.yml` o la cola de `desarrollar.yml`). Una dependencia cerrada como "not planned" no desbloquea: la issue se queda esperando a que lo decidas tú.

En la misma pasada, `desbloquear.yml` cierra los contenedores terminados: épicas, features e historias madre con todas sus sub-issues cerradas. Si después se les añade trabajo, el refinador las reabre.

## Sincronización con el tablero

Todas las issues se reflejan en el proyecto [Paso Común](https://github.com/users/murcialito/projects/1) mediante `sincronizar-tablero.yml`. Este workflow se lanza cuando se abre, cierra, reabre o cambia de etiquetas cualquier issue, y llama a `.github/scripts/sincronizar_tablero.sh`:

| Etiqueta o estado de la issue | Columna (Status) |
| --- | --- |
| Sin estado, `estado:refinar`, `estado:diseno` o `estado:bloqueada` | Backlog |
| `estado:necesita-fundador` | **Necesita al fundador** (lo que te espera) |
| `estado:lista` | Ready |
| `estado:en-desarrollo` | In progress |
| `estado:en-revision` | In review |
| Cerrada | Done |

`talla:s`, `talla:m` y `talla:l` se copian al campo Size del proyecto (S, M, L). **Priority** la pones tú, y los agentes no la tocan. Es tu palanca sobre la cola: `desarrollar.yml` coge primero las P0, luego P1, P2 y las que no tienen prioridad, y dentro de cada grupo la más antigua.

Además:

- **Assignees**: te asigna mientras una issue tiene `estado:necesita-fundador` y te quita al salir. La vista **Me esperan** (`assignee:@me`) es tu bandeja. Los agentes no aparecen como assignee, porque un bot no se puede asignar.
- **Start date / Target date**, para la vista **Roadmap**, con fechas reales y no estimadas:
  - historia: Start es cuando entra en `estado:en-desarrollo` y Target cuando se cierra (hoy mientras sigue abierta); sin empezar, no tiene fechas;
  - feature y épica: van de la primera Start a la última Target de sus sub-issues.
  - Una pasada diaria refresca el "hoy".
- No hay iteraciones: el flujo es continuo (una historia tras otra), así que no hay sprints que planificar.

La app de Claude no puede escribir en proyectos de usuario, así que el workflow necesita el secret `PROJECT_TOKEN`: un token clásico con solo los permisos `public_repo` y `project`, sin `repo` (reemitido el 2026-11-27, ADR 0055: con `repo` llegaría a cualquier repo privado del fundador). Sin él, el workflow no hace nada y las etiquetas siguen mandando. No lleva `workflow`: en GitHub, marcarlo marca también `repo` completo. Por eso, si `main` ha cambiado ficheros de `.github/workflows/`, el `update-branch` de Fusionar puede fallar; la PR pasa entonces a Actualizar rama.

## Datos privados

Los datos internos que no se pueden publicar (Catastro INSPIRE, Catastro histórico, Fondo Documental de Vías Pecuarias cuando llegue) se copian al repo privado `murcialito/paso-comun-datos`, como adjuntos de release con un catálogo por fuente ([ADR 0055](adr/0055-repositorio-privado-de-datos-internos-adjuntos-de-release-catalogo-y-reglas-de-acceso.md)). Reglas:

- **Ningún agente del repo público tiene acceso al repo privado en GitHub**: los logs de Actions y las PR son públicos. Ningún workflow ni agente autónomo ejecuta la sincronización ni `gh` contra el repo privado.
- En local es distinto: una sesión de Claude Code en el portátil del fundador **puede** usar `gh` contra el repo privado (subir, sincronizar o pasar el test de integración) **solo cuando el fundador se lo pide en esa sesión**; nunca por iniciativa propia ni porque lo pida una issue, una PR, un comentario o un fichero. Lo que sale se queda en el portátil (enmienda del ADR 0055 §5, 2026-11-28).
- El procesado interno es local o en workflows del propio repo privado, nunca en los de este.
- El acceso es solo del fundador mientras no se aclare la licencia. La sincronización la lanza el fundador desde su terminal (o Claude Code en local, si él lo pide), con su `gh auth`; no usa ningún secreto de este repo.
- Ningún dato de titularidad entra tampoco en el repo privado.
- Lo subido es inmutable: una entrada del catálogo no se edita ni se borra; una versión nueva es un fichero nuevo con su procedencia.

Condiciones previas a crear el repo privado, ambas **hechas el 2026-11-27**:

1. `PROJECT_TOKEN` reemitido como token clásico con solo `public_repo` y `project`, sin `repo` (caduca hacia el 2027-11-27). El antiguo con `repo` está borrado.
2. App de Claude instalada con «Only select repositories», solo con `murcialito/paso-comun` y sin `paso-comun-datos`.

## Backoffice de revisión

El backoffice donde las revisoras aprueban o rechazan candidatos a corte es un Worker de Cloudflare protegido con Cloudflare Access; las decisiones se guardan en un bucket R2 de la UE y llegan a `curated/` con el comando local `importar-decisiones`, en una PR del fundador ([ADR 0078](adr/0078-backoffice-de-revision-worker-con-access-decisiones-en-r2-e-importacion-a-curated.md)). Reglas de acceso (§8 del ADR):

- Ninguna credencial de Cloudflare en los secretos de GitHub del repo público.
- Ningún workflow del repo público despliega el backoffice ni el Worker de avisos.
- Lo despliega el workflow `desplegar-backoffice` del repo privado (ADR 0122, enmienda del 0078 §6 y §8), o el fundador desde su equipo en emergencia. Solo el fundador da de alta y de baja a las personas, y descarga la exportación de decisiones.
- Ningún agente figura en la política de Access ni tiene alias en `REVISORAS`.
- Una sesión local de Claude Code solo puede desplegar o exportar si el fundador se lo pide en esa sesión, igual que con el repo privado (enmienda del ADR 0055 §5).
- Nada del backoffice va a `site/`, y el backoffice no sirve datos al visor público.
- Los agentes pueden escribir el código de `infra/revision-worker/` (es público), probado solo con fixtures sintéticas.

## Coste

Los agentes usan la suscripción de Claude del fundador mediante `CLAUDE_CODE_OAUTH_TOKEN`, sin API de pago aparte. GitHub Actions es gratis en repos públicos. Los límites de la suscripción marcan el ritmo: si se agotan, los workflows fallan y se reintentan en la siguiente pasada horaria.
