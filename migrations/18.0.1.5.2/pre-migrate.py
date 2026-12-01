# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Force la mise à jour des 35 gabarits mail existants avant rechargement XML."""
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_model_data
        SET noupdate = FALSE
        WHERE module = 'neurotech_quality'
          AND model = 'mail.template'
        """
    )
