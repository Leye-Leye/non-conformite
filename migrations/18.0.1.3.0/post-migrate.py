# -*- coding: utf-8 -*-
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Recalcule les statuts SLA stockés des Actions et NC (exclusion des fiches annulées/refusées)."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    actions = env['quality.action'].sudo().search([])
    if actions:
        actions._compute_sla_state()
    ncs = env['quality.nc'].sudo().search([])
    if ncs:
        ncs._compute_sla_state()
