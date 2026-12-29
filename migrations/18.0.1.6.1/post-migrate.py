# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Fusionne les éventuels détails de méthode causale existants dans Description cause (root_causes)."""
    if not version:
        return
    cr.execute(
        """
        UPDATE quality_nc
        SET root_causes = CASE
            WHEN COALESCE(NULLIF(BTRIM(root_causes), ''), '') = ''
                THEN cause_analysis_details
            WHEN POSITION(BTRIM(cause_analysis_details) IN root_causes) > 0
                THEN root_causes
            ELSE root_causes || E'\n\n' || cause_analysis_details
        END
        WHERE COALESCE(NULLIF(BTRIM(cause_analysis_details), ''), '') <> ''
        """
    )
