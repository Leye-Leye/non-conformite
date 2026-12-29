# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class QualityNCCloseWizard(models.TransientModel):
    _name = 'quality.nc.close.wizard'
    _description = 'Assistant de Clôture Investigation par le RQ'

    nc_id = fields.Many2one('quality.nc', string="Non-Conformité", required=True)
    return_only = fields.Boolean(default=False)
    decision = fields.Selection([
        ('yes', 'Oui - Confirmer la clôture de l’investigation'),
        ('no', 'Non - Rejeter et renvoyer à l’investigation')
    ], string="Décision du Responsable Qualité", default='yes', required=True)
    reason = fields.Text(string="Justification obligatoire", required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise UserError(_("Veuillez saisir obligatoirement un commentaire ou une justification."))

        nc = self.nc_id
        pilot = nc._get_effective_pilot()
        escaped_reason = nc._escape_html(self.reason)

        if self.decision == 'yes' and not self.return_only:
            nc._check_can_rq_close_investigation()
            today = fields.Date.context_today(self)
            nc._mark_quality_todos_done(feedback=_("Clôture d'investigation validée par le RQ."))
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'investigation_closed',
                'rq_close_investigation_approval': 'yes',
                'sla_end_date': nc.sla_end_date or today,
            })
            nc.message_post(body=_(
                "<b>Investigation validée et clôturée par le RQ.</b><br/>"
                "Le comptage du SLA est arrêté à la date du %s.<br/>"
                "<b>Commentaire RQ :</b> %s"
            ) % (today, escaped_reason))

            nc._send_quality_mail(
                'neurotech_quality.email_template_nc_investigation_closed',
                to_users=nc.user_id,
            )
            if pilot:
                nc._send_quality_mail(
                    'neurotech_quality.email_template_nc_investigation_closed_pilot',
                    to_users=pilot,
                )
            if nc.severity == 'critical':
                dir_emails = nc._get_direction_emails()
                if dir_emails:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_investigation_closed_direction',
                        to_emails=dir_emails,
                    )

            corrective_actions = nc._get_all_linked_actions().filtered(
                lambda a: a.action_type == 'corrective' and a.state != 'cancel'
            )
            if nc.pending_action_count == 0 and (nc.is_corrective_action_needed == 'no' or bool(corrective_actions)):
                nc.action_close_nc()
            elif nc.is_corrective_action_needed == 'yes' and not corrective_actions and nc.pending_action_count == 0 and pilot:
                nc._schedule_quality_todo(
                    pilot,
                    summary=_("Créer les Actions Correctives pour %s") % nc.name,
                    note=_("L'investigation est clôturée et requiert la mise en place d'une action corrective."),
                )

        else:
            nc._check_can_rq_return_investigation()
            nc._mark_quality_todos_done(feedback=_("Investigation renvoyée en cours par le RQ."))
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'in_investigation',
                'sla_end_date': False,
                'investigation_done_date': False,
                'rq_close_investigation_approval': 'no',
                'rq_investigation_rejection_reason': self.reason,
            })
            nc.message_post(
                body=_(
                    "<b>Dossier renvoyé à l'étape « En investigation » par le RQ.</b><br/>"
                    "<b>Justification obligatoire :</b><br/>%s"
                ) % escaped_reason,
                subtype_xmlid='mail.mt_note',
            )

            targets = nc.investigator_ids
            if pilot:
                targets |= pilot
            if targets:
                nc._send_quality_mail(
                    'neurotech_quality.email_template_nc_investigation_returned',
                    to_users=targets,
                )
                nc._schedule_quality_todo(
                    targets,
                    summary=_("Reprendre l'investigation NC %s (retour RQ)") % nc.name,
                    note=self.reason,
                    date_deadline=nc.investigation_deadline,
                )

        return {'type': 'ir.actions.act_window_close'}
