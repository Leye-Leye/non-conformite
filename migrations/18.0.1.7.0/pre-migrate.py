# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Autorise la mise à jour du nouveau gabarit de renvoi en investigation avant rechargement XML."""
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_model_data
        SET noupdate = FALSE
        WHERE module = 'neurotech_quality'
          AND model = 'mail.template'
          AND name = 'email_template_nc_investigation_returned'
        """
    )
