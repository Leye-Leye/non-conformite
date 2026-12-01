# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Restaure noupdate=True sur les modèles de courrier après rechargement des gabarits."""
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
