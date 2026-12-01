# -*- coding: utf-8 -*-
from odoo import api, SUPERUSER_ID
from odoo.tools import html2plaintext


def migrate(cr, version):
    """Migre les anciens champs rapport d'investigation vers quality.nc.investigation.line."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    NC = env['quality.nc'].with_context(_quality_workflow_transition=True)
    Line = env['quality.nc.investigation.line'].with_context(_quality_workflow_transition=True)

    ncs = NC.search([
        ('investigation_line_ids', '=', False),
        '|', ('investigation_text', '!=', False), ('investigation_attachment_ids', '!=', False),
    ])
    for nc in ncs:
        text_desc = html2plaintext(nc.investigation_text or '').strip()
        author = nc.investigator_ids[:1] or nc.pilot_id or nc.user_id or env.user
        atts = nc.investigation_attachment_ids
        if atts:
            for idx, att in enumerate(atts):
                Line.create({
                    'nc_id': nc.id,
                    'sequence': (idx + 1) * 10,
                    'description': text_desc if idx == 0 else False,
                    'user_id': author.id,
                    'attachment_file': att.datas,
                    'attachment_filename': att.name,
                })
        elif text_desc:
            Line.create({
                'nc_id': nc.id,
                'sequence': 10,
                'description': text_desc,
                'user_id': author.id,
            })
        nc._compute_is_investigation_done()
