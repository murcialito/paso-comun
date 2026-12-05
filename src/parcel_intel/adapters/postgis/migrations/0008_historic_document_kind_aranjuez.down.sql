-- Historia #536, ADR 0110. Nunca borra datos: si hay trazados o unidades de los tipos
-- paginados (o una escala nula), falla y no revierte nada. Si no, deja las restricciones
-- exactamente como las dejó la 0007.
DO $$
BEGIN
    IF EXISTS (
           SELECT 1 FROM historic_trail
           WHERE document_kind IN ('plano_real_sitio', 'topografia_grabada')
       )
       OR EXISTS (
           SELECT 1 FROM historic_georeference
           WHERE document_kind IN ('plano_real_sitio', 'topografia_grabada')
              OR scale_denominator IS NULL
       ) THEN
        RAISE EXCEPTION 'hay trazados o unidades plano_real_sitio o topografia_grabada: retíralos antes de revertir 0008';
    END IF;
END $$;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_scale_null_check;
ALTER TABLE historic_georeference ALTER COLUMN scale_denominator SET NOT NULL;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_paged_image_check;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_image_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_image_kind_check
    CHECK (image_kind IN ('wms_render', 'original_cnig'));
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_paged_prefix_check;
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_unit_id_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_unit_id_check
    CHECK (unit_id ~ '^c?[0-9]{4,6}-[wh][0-9]+$');
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_document_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50', 'minuta_mtn50'));
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_paged_prefix_check;
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_document_kind_check;
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_document_kind_check
    CHECK (document_kind IN ('planimetria', 'mtn50', 'minuta_mtn50'));
