---
name: historia
description: Desarrolla en local una historia de Paso Común (issue de GitHub) con un subagente propio, elige modelo por talla y deja la PR abierta. Úsala cuando el fundador diga "/historia <n>", "desarrolla la #n", "refina la #n" o "diseña la #n".
---

# /historia <n> [refinar|disenar|desarrollar|revisar]

Modo local del ADR 0118: la sesión principal orquesta y cada fase corre en un subagente con su propia ventana de contexto. **La sesión principal se mantiene delgada**: no lee la issue entera, ni el diff, ni LESSONS.md; solo lo que devuelve el subagente.

## 1. Mirar la issue (barato)

```bash
gh issue view <n> --json title,labels,state --jq '{t:.title,s:.state,l:[.labels[].name]}'
```

De las etiquetas sale la fase (si no la dieron) y la talla:

| Estado | Fase |
| --- | --- |
| `estado:refinar`, `estado:necesita-fundador` con respuesta nueva | refinar (`refinador`) |
| `estado:diseno` | diseñar (`arquitecto`) y, si queda `estado:lista`, desarrollar |
| `estado:lista`, `estado:en-desarrollo` | desarrollar (`desarrollador`; `disenador` si lleva `rol:disenador`) |
| `estado:en-revision` | revisar o corregir, según lo que pida el fundador |
| `estado:bloqueada` | decir qué bloquea y parar |

## 2. Modelo por talla

| Fase | `talla:s` | `talla:m` | `talla:l` |
| --- | --- | --- | --- |
| Refinar | sonnet | sonnet | sonnet |
| Diseñar | — | — | opus |
| Desarrollar / corregir | sonnet | sonnet | opus |
| Revisar | no | no (salvo principios) | sonnet |

Sin talla: sonnet. Búsquedas amplias en el código: subagente `Explore` con `model: haiku`.

## 3. Lanzar el subagente

`Agent` con `subagent_type` de la fase, el `model` de la tabla e `isolation: "worktree"` para desarrollar (así se pueden llevar dos historias a la vez sin pisarse). Prompt corto; el agente ya trae sus instrucciones:

> Modo local (ADR 0118). Historia #<n>, fase <fase>. Repo murcialito/paso-comun. Sigue tu definición y su sección «Modo local». Respuesta final: como mucho 15 líneas.

Añade solo lo que el fundador haya dicho en esta conversación sobre la historia.

Revisión (solo `talla:l`, con ADR o que toca principios: titularidad, textos públicos, licencias, `curated/`): cuando el desarrollador devuelva la PR, lanza `revisor` con sonnet. Si pide cambios, relanza `desarrollador` con «corrige la PR #<pr> según el comentario Revisión: CAMBIOS», una vuelta; a la segunda, al fundador.

## 4. Cerrar

- Mira CI de la PR una vez cuando acabe (`gh pr checks <pr>`); no hagas polling.
- El check obligatorio es `rapida` (la suite completa corre tras fusionar y cada noche; ver `docs/proceso.md`). Si la PR toca `site/datos/` o `curated/`, el desarrollador la pasa antes en local con `uv run pytest -n auto` (#924) y CI la pasa completa antes de fusionar.
- Cuenta al fundador en 3–5 líneas: PR, qué hace, CI, qué decide él.
- **No fusiones** salvo que el fundador lo pida en esta sesión: entonces `gh pr merge <pr> --squash --delete-branch`. Una PR que toca `curated/` la fusiona siempre él (aprobación humana).
- Para la siguiente historia, mejor una sesión nueva o `/clear`: el contexto acumulado se paga en cada turno.
