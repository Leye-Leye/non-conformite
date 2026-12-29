# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Autorise la mise à jour des gabarits d'acceptation et d'affectation avant rechargement XML."""
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_model_data
        SET noupdate = FALSE
        WHERE module = 'neurotech_quality'
          AND model = 'mail.template'
          AND name IN ('email_template_nc_accepted', 'email_template_nc_investigation_assigned')
        """
    )
