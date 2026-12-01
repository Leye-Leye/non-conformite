# -*- coding: utf-8 -*-
from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    quality_sla_critical_days = fields.Integer(
        string="SLA Critique (jours)",
        default=5,
        config_parameter='neurotech_quality.sla_critical_days',
        help="Délai réglementaire d'investigation pour les NC de criticité Critique."
    )
    quality_sla_major_days = fields.Integer(
        string="SLA Majeure (jours)",
        default=15,
        config_parameter='neurotech_quality.sla_major_days',
        help="Délai réglementaire d'investigation pour les NC de criticité Majeure."
    )
    quality_sla_minor_days = fields.Integer(
        string="SLA Mineure (jours)",
        default=30,
        config_parameter='neurotech_quality.sla_minor_days',
        help="Délai réglementaire d'investigation pour les NC de criticité Mineure."
    )
    quality_sla_warning_days = fields.Integer(
        string="Rappel avant échéance (J-X)",
        default=3,
        config_parameter='neurotech_quality.sla_warning_days',
        help="Délai en jours avant échéance pour déclencher l'alerte préventive."
    )
    quality_direction_emails = fields.Char(
        string="Destinataires Direction (DOQC, DEX, PDG)",
        config_parameter='neurotech_quality.direction_emails',
        help="Adresses emails séparées par des virgules pour la notification immédiate lors d'une NC critique."
    )

