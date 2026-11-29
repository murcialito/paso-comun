-- Historia #221, ADR 0066: minutas MTN50 (catastrones) como tipo de documento propio.
-- Los nombres `<tabla>_<columna>_check` son los que PostgreSQL dio a los CHECK de
-- columna sin nombre de las migraciones 0005 y 0006.
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_document_kind_check;
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50', 'minuta_mtn50'));
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_unit_prefix_check
    CHECK (unit_id IS NULL OR ((document_kind = 'minuta_mtn50') = (unit_id LIKE 'c%')));
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_document_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50', 'minuta_mtn50'));
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_unit_id_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_unit_id_check
    CHECK (unit_id ~ '^c?[0-9]{4,6}-[wh][0-9]+$');
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_unit_prefix_check
    CHECK ((document_kind = 'minuta_mtn50') = (unit_id LIKE 'c%'));
