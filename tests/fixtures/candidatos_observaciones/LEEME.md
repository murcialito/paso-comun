# Fixtures de las observaciones por vuelo (historia #252)

**Todo es sintético.** La persona revisora (`revisora-sintetica`) es inventada. Parte de
`tests/fixtures/candidatos_publicar/` (candidatos y manifiesto de imágenes de #172), cuyas
imágenes comparten un mismo `sha256` ficticio; las huellas salen de `series_fingerprint`.

Se regeneran con `uv run python -m tests.fixtures.candidatos_observaciones.generar`.

| Fichero | Contenido |
|---|---|
| `curated/28043/observaciones.json` | Caso de CA6: candidato `cb30d538bb5ea601` (serie OLISTAT, 2006, 2017, 2023) con OLISTAT y 2006 «visible» y 2017 y 2023 «no visible», cada una con la huella vigente de su vuelo → intervalo 2006–2017. |
