-- Historia #221, ADR 0066. Nunca borra datos: si hay minutas, falla y no revierte nada.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM historic_trail WHERE document_kind = 'minuta_mtn50')
       OR EXISTS (SELECT 1 FROM historic_georeference WHERE document_kind = 'minuta_mtn50') THEN
        RAISE EXCEPTION 'hay trazados o unidades minuta_mtn50: retíralos antes de revertir 0007';
    END IF;
END $$;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_unit_prefix_check;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_unit_id_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_unit_id_check
    CHECK (unit_id ~ '^[0-9]{4,6}-[wh][0-9]+$');
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_document_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50'));
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_unit_prefix_check;
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_document_kind_check;
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50'));
