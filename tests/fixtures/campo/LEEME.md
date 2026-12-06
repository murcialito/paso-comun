# Fixtures de las comprobaciones de campo (historia #655)

Todo es SINTÉTICO. No hay ficheros de datos: `__init__.py` construye en `tmp_path` el árbol
`<ine>/<alias>.json` (formato `campo@1`, ADR 0123) con los tramos publicados de
`tests/fixtures/backoffice_indicios` y los candidatos de `tests/fixtures/candidatos_revision`.
Las huellas salen de `indicio_fingerprint` y `candidate_fingerprint`. No hay notas, fotos ni
nombres de foto: eso no entra nunca en `curated/campo/`. No se crea `curated/campo/` con datos
reales (los registros reales los importa el fundador, #658).
