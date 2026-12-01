# -*- coding: utf-8 -*-
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """Recalcule action_responsible_ids sur les NC et nettoie les éventuels filtres favoris sur is_confidential."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    ncs = env['quality.nc'].sudo().search([])
    if ncs:
        ncs._compute_action_responsible_ids()
    stale_filters = env['ir.filters'].sudo().search([
        ('model_id', '=', 'quality.nc'),
        ('domain', 'ilike', 'is_confidential'),
    ])
    if stale_filters:
        stale_filters.unlink()
