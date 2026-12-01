# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class QualityNCReopenWizard(models.TransientModel):
    _name = 'quality.nc.reopen.wizard'
    _description = 'Assistant de Réouverture de NC'

    nc_id = fields.Many2one('quality.nc', string="Non-Conformité", required=True)
    reason = fields.Text(string="Motif obligatoire de réouverture", required=True)
    target_state = fields.Selection([
        ('in_investigation', 'En investigation'),
        ('submitted', 'Attente évaluation RQ')
    ], string="Reprendre à l'étape", default='in_investigation', required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise UserError(_("Le motif de réouverture est strictement obligatoire."))

        nc = self.nc_id
        nc._check_can_reopen()
        prev_count = nc.reopen_count
        new_cycle_no = prev_count + 1
        sla_labels = dict(nc._fields['sla_state'].selection)
        state_labels = dict(nc._fields['state'].selection)

        # Archivage structuré du cycle précédent dans quality.nc.cycle
        self.env['quality.nc.cycle'].sudo().create({
            'nc_id': nc.id,
            'cycle_number': new_cycle_no,
            'reopened_by_id': self.env.user.id,
            'target_state': state_labels.get(self.target_state, self.target_state),
            'reason': self.reason,
            'previous_closing_date': nc.closing_date,
            'previous_sla_state': sla_labels.get(nc.sla_state, nc.sla_state),
            'previous_investigation_summary': nc.root_causes,
        })

        update_vals = {
            'state': self.target_state,
            'reopen_count': new_cycle_no,
            'reopen_reason': self.reason,
            'closing_date': False,
            'rq_close_investigation_approval': False,
            'sla_warning_sent': False,
            'last_sla_escalation_date': False,
        }
        if self.target_state == 'in_investigation':
            update_vals['sla_end_date'] = False
            update_vals['investigation_date_assigned'] = fields.Date.context_today(self)

        nc.with_context(_quality_workflow_transition=True).write(update_vals)
        if self.target_state == 'in_investigation':
            nc.with_context(_quality_workflow_transition=True)._compute_investigation_deadline()

        escaped_reason = nc._escape_html(self.reason)
        nc.message_post(body=_(
            "<b>RÉOUVERTURE DE LA FICHE NC (Cycle n°%s)</b><br/>"
            "<b>Motif renseigné :</b><br/>%s<br/>"
            "<b>Statut réaffecté :</b> %s"
        ) % (new_cycle_no, escaped_reason, state_labels.get(self.target_state)))

        if self.target_state == 'in_investigation':
            targets = nc.investigator_ids or nc._get_effective_pilot()
            if targets:
                nc._schedule_quality_todo(
                    targets,
                    summary=_("NC réouverte (Cycle n°%s) : %s") % (new_cycle_no, nc.name),
                    note=self.reason,
                    date_deadline=nc.investigation_deadline,
                )
        else:
            rq_users = nc._get_rq_users()
            if rq_users:
                nc._schedule_quality_todo(
                    rq_users,
                    summary=_("Réévaluer la NC réouverte %s") % nc.name,
                    note=self.reason,
                )

        return {'type': 'ir.actions.act_window_close'}
