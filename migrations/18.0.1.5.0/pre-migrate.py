# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Autorise la mise à jour des modèles de courrier existants (noupdate=1 -> False avant rechargement XML)."""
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
