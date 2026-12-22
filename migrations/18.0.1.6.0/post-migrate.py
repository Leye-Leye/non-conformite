# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Initialise is_duplicate et synchronise les langues du gabarit doublon."""
    if not version:
        return
    cr.execute(
        """
        UPDATE quality_nc
        SET is_duplicate = FALSE
        WHERE is_duplicate IS NULL
        """
    )
    cr.execute(
        """
        UPDATE ir_model_data
        SET noupdate = TRUE
        WHERE module = 'neurotech_quality'
          AND model = 'mail.template'
          AND name = 'email_template_nc_duplicate'
        """
    )
    cr.execute(
        """
        UPDATE mail_template AS mt
        SET
            name = jsonb_build_object(
                'en_US', COALESCE(mt.name->>'en_US', mt.name->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.name->>'fr_FR', mt.name->>'en_US', '')
            ),
            subject = jsonb_build_object(
                'en_US', COALESCE(mt.subject->>'en_US', mt.subject->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.subject->>'fr_FR', mt.subject->>'en_US', '')
            ),
            description = CASE
                WHEN mt.description IS NULL THEN NULL
                ELSE jsonb_build_object(
                    'en_US', COALESCE(mt.description->>'en_US', mt.description->>'fr_FR', ''),
                    'fr_FR', COALESCE(mt.description->>'fr_FR', mt.description->>'en_US', '')
                )
            END,
            body_html = jsonb_build_object(
                'en_US', COALESCE(mt.body_html->>'en_US', mt.body_html->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.body_html->>'fr_FR', mt.body_html->>'en_US', '')
            )
        FROM ir_model_data AS md
        WHERE md.res_id = mt.id
          AND md.module = 'neurotech_quality'
          AND md.model = 'mail.template'
          AND md.name = 'email_template_nc_duplicate'
        """
    )
