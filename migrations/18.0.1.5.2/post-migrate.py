# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Restaure noupdate=True, synchronise fr_FR/en_US des templates et passe les comptes internes en fr_FR."""
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_model_data
        SET noupdate = TRUE
        WHERE module = 'neurotech_quality'
          AND model = 'mail.template'
        """
    )
    cr.execute(
        """
        UPDATE mail_template AS mt
        SET
            name = jsonb_build_object(
                'en_US', COALESCE(mt.name->>'en_US', mt.name->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.name->>'en_US', mt.name->>'fr_FR', '')
            ),
            subject = jsonb_build_object(
                'en_US', COALESCE(mt.subject->>'en_US', mt.subject->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.subject->>'en_US', mt.subject->>'fr_FR', '')
            ),
            description = CASE
                WHEN mt.description IS NULL THEN NULL
                ELSE jsonb_build_object(
                    'en_US', COALESCE(mt.description->>'en_US', mt.description->>'fr_FR', ''),
                    'fr_FR', COALESCE(mt.description->>'en_US', mt.description->>'fr_FR', '')
                )
            END,
            body_html = jsonb_build_object(
                'en_US', COALESCE(mt.body_html->>'en_US', mt.body_html->>'fr_FR', ''),
                'fr_FR', COALESCE(mt.body_html->>'en_US', mt.body_html->>'fr_FR', '')
            )
        FROM ir_model_data AS md
        WHERE md.res_id = mt.id
          AND md.module = 'neurotech_quality'
          AND md.model = 'mail.template'
        """
    )
    cr.execute(
        """
        SELECT 1 FROM res_lang
        WHERE code = 'fr_FR' AND active = TRUE
        LIMIT 1
        """
    )
    if cr.fetchone():
        cr.execute(
            """
            UPDATE res_partner AS p
            SET lang = 'fr_FR'
            FROM res_users AS u
            WHERE u.partner_id = p.id
              AND u.active = TRUE
              AND u.share = FALSE
              AND (p.lang IS NULL OR p.lang = 'en_US')
            """
        )
