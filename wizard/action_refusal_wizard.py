# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class QualityActionRefusalWizard(models.TransientModel):
    _name = 'quality.action.refusal.wizard'
    _description = 'Assistant Contestation et Clôture Action'

    action_id = fields.Many2one('quality.action', string="Action Qualité", required=True)
    wizard_type = fields.Selection([
        ('contest', 'Contestation / Refus par le responsable'),
        ('rq_closure', 'Validation / Refus Clôture par le RQ')
    ], string="Type", required=True)

    approval_decision = fields.Selection([
        ('yes', 'Oui - Valider et Clôturer l’action'),
        ('no', 'Non - Rejeter avec motif obligatoire')
    ], string="Décision du Responsable Qualité", default='yes')

    reason = fields.Text(string="Justification / Motif", required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise UserError(_("Veuillez saisir obligatoirement une justification."))

        act = self.action_id
        escaped_reason = act._escape_html(self.reason)

        if self.wizard_type == 'contest':
            act._check_can_respond()
            act.with_context(_quality_workflow_transition=True).write({
                'state': 'returned',
                'refusal_reason': self.reason,
            })
            act.message_post(
                body=_("Action contestée / refusée par le responsable.<br/><b>Motif :</b><br/>%s") % escaped_reason
            )
            act._notify_action_contested()

        elif self.wizard_type == 'rq_closure':
            act._check_can_rq_validate_closure()
            if self.approval_decision == 'yes':
                act.with_context(_quality_workflow_transition=True).write({
                    'state': 'closed',
                    'rq_confirmation': 'yes',
                    'date_closed': fields.Date.context_today(self),
                })
                act.message_post(
                    body=_("Clôture de l'action validée avec succès par le RQ.<br/><b>Commentaire :</b><br/>%s") % escaped_reason
                )
                act._notify_action_closed()
                # Vérifier clôture automatique des NC associées si investigation clôturée (CdC p.5***)
                act._check_auto_close_linked_ncs()
            else:
                act._mark_quality_todos_done(feedback=_("Clôture d'action refusée par le RQ."))
                act.with_context(_quality_workflow_transition=True).write({
                    'state': 'waiting_implementation',
                    'rq_confirmation': 'no',
                    'rq_rejection_notes': self.reason,
                })
                act.message_post(
                    body=_("Clôture refusée par le RQ. Retour à l'étape d'implémentation.<br/><b>Motif obligatoire :</b><br/>%s") % escaped_reason
                )
                resp = act._get_effective_responsible()
                if resp:
                    act._schedule_quality_todo(
                        resp,
                        summary=_("Reprendre l'action %s (rejet RQ)") % act.name,
                        note=self.reason,
                        date_deadline=act.date_deadline,
                    )

        return {'type': 'ir.actions.act_window_close'}
