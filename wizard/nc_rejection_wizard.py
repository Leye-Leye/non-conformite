# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class QualityNCRejectionWizard(models.TransientModel):
    _name = 'quality.nc.rejection.wizard'
    _description = 'Assistant de Refus / Complément / Annulation NC'

    nc_id = fields.Many2one('quality.nc', string="Non-Conformité", required=True)
    wizard_type = fields.Selection([
        ('reject', 'Refus de la NC'),
        ('additional_info', 'Demande de complément'),
        ('cancel', 'Annulation de la NC')
    ], string="Type d'action", required=True)
    reason = fields.Text(string="Justification obligatoire", required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise UserError(_("La justification est strictement obligatoire pour poursuivre."))

        nc = self.nc_id
        escaped_reason = nc._escape_html(self.reason)

        if self.wizard_type == 'reject':
            nc._check_can_rq_evaluate()
            nc._mark_quality_todos_done(feedback=_("NC refusée par le RQ."))
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'rejected',
                'rejection_reason': self.reason,
            })
            nc.message_post(
                body=_("Fiche de non-conformité refusée par le RQ.<br/><b>Motif obligatoire :</b><br/>%s") % escaped_reason
            )
            manager = nc.user_id.get_manager_user() if nc.user_id else False
            pilot = nc._get_effective_pilot()
            cc_emails = nc._get_direction_emails() if nc.severity == 'critical' else []
            nc._send_quality_mail(
                'neurotech_quality.email_template_nc_rejected',
                to_users=nc.user_id,
                cc_users=manager,
                cc_emails=cc_emails,
            )
            if pilot:
                nc._send_quality_mail(
                    'neurotech_quality.email_template_nc_rejected_pilot',
                    to_users=pilot,
                )

        elif self.wizard_type == 'additional_info':
            nc._check_can_rq_evaluate()
            nc._mark_quality_todos_done(feedback=_("Complément d'information demandé au déclarant."))
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'additional_info',
                'additional_info_request': self.reason,
            })
            nc.message_post(body=_("Demande de complément formulée par le RQ :<br/>%s") % escaped_reason)
            nc._send_quality_mail(
                'neurotech_quality.email_template_nc_additional_info',
                to_users=nc.user_id,
            )
            nc._schedule_quality_todo(
                nc.user_id,
                summary=_("Apporter des compléments sur la NC %s") % nc.name,
                note=self.reason,
            )

        elif self.wizard_type == 'cancel':
            nc._check_can_cancel()
            nc._mark_quality_todos_done(feedback=_("NC annulée."))
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'cancel',
                'cancel_reason': self.reason,
            })
            nc.message_post(body=_("Fiche de non-conformité annulée.<br/><b>Motif :</b><br/>%s") % escaped_reason)

        return {'type': 'ir.actions.act_window_close'}
