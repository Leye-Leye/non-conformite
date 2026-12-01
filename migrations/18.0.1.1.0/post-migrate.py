# -*- coding: utf-8 -*-
from odoo import api, SUPERUSER_ID
from odoo.tools.convert import convert_file


def migrate(cr, version):
    """Met à jour une seule fois les modèles de courrier existants puis préserve noupdate=True."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute(
        "UPDATE ir_model_data SET noupdate = false "
        "WHERE module = 'neurotech_quality' AND model = 'mail.template'"
    )
    convert_file(
        env,
        'neurotech_quality',
        'data/mail_template_data.xml',
        idref={},
        mode='init',
        noupdate=True,
    )
    cr.execute(
        "UPDATE ir_model_data SET noupdate = true "
        "WHERE module = 'neurotech_quality' AND model = 'mail.template'"
    )

