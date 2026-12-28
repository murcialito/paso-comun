# ADR 0118 — Desarrollo local con subagentes; los agentes de GitHub Actions, en pausa

- Estado: aceptada
- Fecha: 2026-12-06
- Suspende, mientras dure el piloto: [ADR 0022](0022-backlog-en-github-agentes-en-actions-merge-y-despliegue-automaticos.md) (agentes en Actions) y [ADR 0024](0024-merge-por-workflow-no-por-agente.md) (merge por workflow)

## Contexto

Con los agentes en Actions cada fase arrancaba en frío y volvía a cargar el mismo contexto: `CLAUDE.md` (134 KB, unos 35 000 tokens, en cada turno de cada agente), `docs/lessons/LESSONS.md` (356 KB, lectura obligatoria entera) y `docs/proceso.md`. A eso se sumaban la cola horaria, la revisión en cada push, los reintentos por token caducado y las correcciones. Para un piloto que aún cambia de rumbo, el gasto de tokens no compensa la autonomía; cuando el proyecto sea estable sí la tendrá.

## Decisión

1. **Desactivados** (`gh workflow disable`, reversible con `gh workflow enable`): Desarrollar, Corregir, Revisar, Refinar, Diseñar, Actualizar rama, Fusionar y Claude Code (`@claude`). Siguen activos los que no usan Claude: CI, Desplegar, Desbloquear, Sincronizar tablero, Etiquetar validación y Sondear Catastro.
2. **Las historias se desarrollan en local**, en la sesión de Claude Code del fundador, con un subagente por fase y por historia (skill `.claude/skills/historia/`, `/historia <n>`): su contexto es propio y la sesión principal solo recibe un informe de 15 líneas. Modelo por talla: sonnet para `s` y `m`, opus para `l` y para diseñar. La revisión con subagente solo en `talla:l`, con ADR o si toca principios.
3. **Merge**: lo hace el fundador, o la sesión principal cuando él lo pide en esa sesión. Ningún subagente fusiona. Una PR que toca `curated/` la fusiona siempre el fundador. CI sigue siendo obligatorio en verde.
4. **Menos contexto fijo**: la referencia de comandos sale de `CLAUDE.md` a `docs/comandos.md` (`CLAUDE.md` pasa de 134 KB a 9 KB). Las lecciones, los comandos y el proceso se consultan por búsqueda (`grep -n`), no enteros.
5. Las etiquetas de estado, el tablero, la Definición de Lista y la de Hecho siguen igual; el check `revision` deja de existir mientras dure la pausa.

## Consecuencias

- Coste: solo los tokens de la sesión local; sin ejecuciones de agentes en Actions.
- El ritmo lo marca el fundador: nada avanza solo. Se pierde la cola automática.
- Volver al modo Actions: `gh workflow enable` de los ocho workflows y quitar la sección «Modo local» de las definiciones de agente; conviene mantener el `CLAUDE.md` corto y la lectura por búsqueda también allí.

## Enmienda (2026-12-28, historia #1097): fusión automática en verde

Decisión del fundador («sí a las dos», en la issue #1097). Cambia el punto 3 solo para las PR de bajo riesgo:

- La sesión principal ejecuta `scripts/fusion_automatica.py` (siempre la versión de `main`) y, con «sí», activa el auto-merge nativo de GitHub sobre el commit comprobado. `fusionar.yml` sigue desactivado. Ningún subagente ni workflow lo lanza.
- No se fusionan solas las PR que tocan `curated/`, `site/`, `.github/workflows/`, `infra/`, `.claude/`, `pyproject.toml`, `scripts/elegir_aceptaciones.py`, `CLAUDE.md` o el propio comprobador, ni las que llevan `veto` o `pendiente-local`, están en borrador o no van contra `main`.
- Las `talla:l`, con ADR o que tocan principios esperan el `APROBADO` del revisor posterior al último commit (cuenta solo un comentario del dueño del repo).
- Si no se puede leer algo, la respuesta es «no».
- Antes de añadir commits a una PR con auto-merge activado se desactiva (`gh pr merge <pr> --disable-auto`) y se vuelve a comprobar.
- `curated/` lo fusiona siempre el fundador.
