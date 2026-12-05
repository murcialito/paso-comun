-- Historia #536, ADR 0110: documentos históricos paginados del Real Sitio de Aranjuez
-- (`plano_real_sitio`, Loup 1810; `topografia_grabada`, Aguirre 1775), imagen `pagina_pdf`
-- y escala nula solo en `plano_real_sitio` (escala indeterminada). Mismos nombres de
-- restricción que la 0007; la coherencia `c%` ↔ minuta de la 0007 sigue tal cual.
ALTER TABLE historic_trail DROP CONSTRAINT historic_trail_document_kind_check;
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_document_kind_check
    CHECK (document_kind IN (
        'planimetria', 'mtn50', 'minuta_mtn50', 'plano_real_sitio', 'topografia_grabada'
    ));
ALTER TABLE historic_trail ADD CONSTRAINT historic_trail_paged_prefix_check
    CHECK (unit_id IS NULL OR (
        ((document_kind = 'plano_real_sitio') = (unit_id LIKE 'loup1810-%'))
        AND ((document_kind = 'topografia_grabada') = (unit_id LIKE 'aguirre1775-%'))
    ));
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_document_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_document_kind_check
    CHECK (document_kind IN (
        'planimetria', 'mtn50', 'minuta_mtn50', 'plano_real_sitio', 'topografia_grabada'
    ));
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_unit_id_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_unit_id_check
    CHECK (unit_id ~ '^(c?[0-9]{4,6}-[wh]|(loup1810|aguirre1775)-p[0-9]{2}-h)[0-9]+$');
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_paged_prefix_check
    CHECK (
        ((document_kind = 'plano_real_sitio') = (unit_id LIKE 'loup1810-%'))
        AND ((document_kind = 'topografia_grabada') = (unit_id LIKE 'aguirre1775-%'))
    );
ALTER TABLE historic_georeference DROP CONSTRAINT historic_georeference_image_kind_check;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_image_kind_check
    CHECK (image_kind IN ('wms_render', 'original_cnig', 'pagina_pdf'));
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_paged_image_check
    CHECK ((image_kind = 'pagina_pdf') = (document_kind IN ('plano_real_sitio', 'topografia_grabada')));
ALTER TABLE historic_georeference ALTER COLUMN scale_denominator DROP NOT NULL;
ALTER TABLE historic_georeference ADD CONSTRAINT historic_georeference_scale_null_check
    CHECK (scale_denominator IS NOT NULL OR document_kind = 'plano_real_sitio');
