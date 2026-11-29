# Fixtures de la doble revisión de candidatos a corte (historia #237)

**Todo es sintético.** Las revisoras `revisora-sintetica-a` y `revisora-sintetica-b` son
inventadas. El desempate lo firma `murcialito`, el único desempatador de
`CANDIDATE_TIEBREAKERS` y un usuario que ya es público en `curated/`. Los candidatos son
los de `tests/fixtures/candidatos_revision/` (#168). Este directorio no copia su GeoJSON:
los tests lo leen de allí.

Se regeneran con:

```bash
uv run python -m tests.fixtures.candidatos_doble.generar
```

Un test (`tests/adapters/curated_candidates/test_fixture.py`) comprueba que los ficheros
versionados son los que genera el módulo.

| Fichero | Contenido |
|---|---|
| `curated/revisoras.json` | Las dos revisoras activas, `vigente_desde` `2026-12-01`: la doble revisión es obligatoria. |
| `curated/28043/revisiones/revisora-sintetica-a.json` | Aprueba `aprobado`, `propuesto`, `sin_revision` y la huérfana. Aprueba `caducado` con la huella de `stale_variant`. Rechaza `rechazado`. |
| `curated/28043/revisiones/revisora-sintetica-b.json` | Aprueba `aprobado` (11:00) y rechaza `rechazado`, `caducado` y `sin_revision`. |
| `curated/28043/revisiones/murcialito.json` | Desempata `sin_revision` a las 12:00 con una aprobación vigente y una nota. |

Oráculo (`generar.EXPECTED`):

| Candidato | Estado | Modo |
|---|---|---|
| `aprobado` | `approved` | `doble` |
| `rechazado` | `rejected` | `doble` |
| `propuesto` | `proposed` (pendiente de la segunda revisión) | — |
| `caducado` | `en_disputa` (no caduca) | — |
| `sin_revision` | `approved` | `desempate` |
| huérfana | huérfana | — |
