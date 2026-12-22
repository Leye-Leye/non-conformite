# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class QualityNCRejectionWizard(models.TransientModel):
    _name = 'quality.nc.rejection.wizard'
    _description = 'Assistant de Refus / Complément / Annulation / Doublon NC'

    nc_id = fields.Many2one('quality.nc', string="Non-Conformité", required=True)
    wizard_type = fields.Selection([
        ('reject', 'Refus de la NC'),
        ('additional_info', 'Demande de complément'),
        ('cancel', 'Annulation de la NC'),
        ('duplicate', 'Doublon confirmé')
    ], string="Type d'action", required=True)
    duplicate_of_id = fields.Many2one(
        'quality.nc',
        string="NC principale (référence)",
        domain="[('id', '!=', nc_id), ('state', 'not in', ('draft', 'rejected', 'cancel')), ('is_duplicate', '=', False)]",
    )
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

        elif self.wizard_type == 'duplicate':
            nc._check_can_mark_duplicate()
            master = self.duplicate_of_id
            if not master:
                raise UserError(_("Veuillez sélectionner la non-conformité principale correspondante."))
            was_in_investigation = (nc.state == 'in_investigation')
            nc._mark_quality_todos_done(feedback=_("NC classée comme doublon de %s.") % master.name)
            nc.with_context(_quality_workflow_transition=True).write({
                'state': 'cancel',
                'duplicate_of_id': master.id,
                'cancel_reason': self.reason,
            })
            nc.message_post(
                body=_(
                    "Fiche classée comme doublon de la NC <b>%s</b> et exclue des statistiques.<br/>"
                    "<b>Justification :</b><br/>%s"
                ) % (nc._escape_html(master.name), escaped_reason),
                subtype_xmlid='mail.mt_note',
            )
            master.sudo().message_post(
                body=_(
                    "La fiche <b>%s</b> a été rattachée à cette non-conformité en tant que doublon."
                ) % nc._escape_html(nc.name),
                subtype_xmlid='mail.mt_note',
            )
            cc_users = self.env['res.users']
            if was_in_investigation:
                pilot = nc._get_effective_pilot()
                if pilot:
                    cc_users |= pilot
                if nc.investigator_ids:
                    cc_users |= nc.investigator_ids
            nc._send_quality_mail(
                'neurotech_quality.email_template_nc_duplicate',
                to_users=nc.user_id,
                cc_users=cc_users if cc_users else None,
            )

        return {'type': 'ir.actions.act_window_close'}
