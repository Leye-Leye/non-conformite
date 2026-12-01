# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Force la mise à jour des gabarits mail existants vers les modèles officiels DOQC."""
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
