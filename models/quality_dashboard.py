# -*- coding: utf-8 -*-
from collections import Counter
from markupsafe import Markup, escape
from odoo import models, fields, api, _


class QualityDashboard(models.TransientModel):
    _name = 'quality.dashboard'
    _description = 'Tableau de Bord Pilotage Qualité DOQC'

    name = fields.Char(default="Tableau de Bord Pilotage Qualité DOQC", readonly=True)
    date_from = fields.Date(string="Du")
    date_to = fields.Date(string="Au")
    process_id = fields.Many2one('quality.process', string="Processus IQM")
    severity = fields.Selection([
        ('minor', 'Mineure'),
        ('major', 'Majeure'),
        ('critical', 'Critique'),
    ], string="Criticité")

    nc_total_count = fields.Integer(string="Total NC", compute='_compute_kpis')
    nc_open_count = fields.Integer(string="NC En cours", compute='_compute_kpis')
    nc_closed_count = fields.Integer(string="NC Clôturées", compute='_compute_kpis')
    nc_rejected_cancel_count = fields.Integer(string="NC Refusées / Annulées", compute='_compute_kpis')
    nc_duplicate_count = fields.Integer(string="Doublons Écartés", compute='_compute_kpis')
    nc_overdue_count = fields.Integer(string="NC En retard SLA", compute='_compute_kpis')
    nc_reopened_count = fields.Integer(string="NC Réouvertes", compute='_compute_kpis')

    sla_investigation_rate = fields.Float(string="Respect SLA Investigation (%)", digits=(5, 1), compute='_compute_kpis')
    sla_curative_rate = fields.Float(string="Respect SLA Curatif (%)", digits=(5, 1), compute='_compute_kpis')
    sla_corrective_rate = fields.Float(string="Respect SLA Actions Correctives (%)", digits=(5, 1), compute='_compute_kpis')
    sla_action_global_rate = fields.Float(string="Respect SLA Global Actions (%)", digits=(5, 1), compute='_compute_kpis')
    first_pass_effectiveness_rate = fields.Float(string="Efficacité 1er Contrôle (%)", digits=(5, 1), compute='_compute_kpis')

    action_total_count = fields.Integer(string="Total Actions", compute='_compute_kpis')
    action_open_count = fields.Integer(string="Actions En cours", compute='_compute_kpis')
    action_closed_count = fields.Integer(string="Actions Clôturées", compute='_compute_kpis')
    action_overdue_count = fields.Integer(string="Actions En retard", compute='_compute_kpis')

    dashboard_tables_html = fields.Html(string="Analyse Détaillée", compute='_compute_kpis', sanitize=False)

    def _build_nc_domain(self, include_duplicates=False):
        domain = []
        if not include_duplicates:
            domain.append(('is_duplicate', '=', False))
        if self.date_from:
            domain.append(('date_nc', '>=', self.date_from))
        if self.date_to:
            domain.append(('date_nc', '<=', self.date_to))
        if self.process_id:
            domain.append(('process_id', '=', self.process_id.id))
        if self.severity:
            domain.append(('severity', '=', self.severity))
        return domain

    def _build_action_domain(self):
        domain = [('nc_id.is_duplicate', '=', False)]
        if self.date_from:
            domain.append(('date_create', '>=', self.date_from))
        if self.date_to:
            domain.append(('date_create', '<=', self.date_to))
        if self.process_id:
            domain.append(('process_id', '=', self.process_id.id))
        if self.severity:
            domain.append(('nc_id.severity', '=', self.severity))
        return domain

    @staticmethod
    def _compute_rate(numerator, denominator):
        if not denominator:
            return 0.0
        return round((numerator / denominator) * 100.0, 1)

    @api.depends('date_from', 'date_to', 'process_id', 'severity')
    def _compute_kpis(self):
        NC = self.env['quality.nc']
        Action = self.env['quality.action']

        in_progress_states = ('submitted', 'additional_info', 'in_investigation', 'investigation_closed')
        open_action_states = ('waiting_approval', 'returned', 'waiting_implementation', 'waiting_confirmation')

        for rec in self:
            ncs = NC.search(rec._build_nc_domain())
            dup_count = NC.search_count(rec._build_nc_domain(include_duplicates=True) + [('is_duplicate', '=', True)])
            actions = Action.search(rec._build_action_domain())

            rec.nc_total_count = len(ncs)
            rec.nc_open_count = len(ncs.filtered(lambda n: n.state in in_progress_states))
            closed_ncs = ncs.filtered(lambda n: n.state == 'closed')
            rec.nc_closed_count = len(closed_ncs)
            rec.nc_rejected_cancel_count = len(ncs.filtered(lambda n: n.state in ('rejected', 'cancel')))
            rec.nc_duplicate_count = dup_count
            rec.nc_overdue_count = len(ncs.filtered(lambda n: n.sla_state == 'overdue'))
            rec.nc_reopened_count = len(ncs.filtered(lambda n: n.reopen_count > 0))

            inv_eval = ncs.filtered(lambda n: n.sla_state in ('respected', 'breached'))
            inv_ok = inv_eval.filtered(lambda n: n.sla_state == 'respected')
            rec.sla_investigation_rate = rec._compute_rate(len(inv_ok), len(inv_eval))

            first_pass = closed_ncs.filtered(lambda n: n.reopen_count == 0)
            rec.first_pass_effectiveness_rate = rec._compute_rate(len(first_pass), len(closed_ncs))

            rec.action_total_count = len(actions)
            rec.action_open_count = len(actions.filtered(lambda a: a.state in open_action_states))
            closed_actions = actions.filtered(lambda a: a.state == 'closed')
            rec.action_closed_count = len(closed_actions)
            rec.action_overdue_count = len(actions.filtered(lambda a: a.sla_state == 'overdue'))

            cur_eval = actions.filtered(lambda a: a.action_type == 'curative' and a.sla_state in ('respected', 'breached'))
            cur_ok = cur_eval.filtered(lambda a: a.sla_state == 'respected')
            rec.sla_curative_rate = rec._compute_rate(len(cur_ok), len(cur_eval))

            corr_eval = actions.filtered(lambda a: a.action_type == 'corrective' and a.sla_state in ('respected', 'breached'))
            corr_ok = corr_eval.filtered(lambda a: a.sla_state == 'respected')
            rec.sla_corrective_rate = rec._compute_rate(len(corr_ok), len(corr_eval))

            act_eval = actions.filtered(lambda a: a.sla_state in ('respected', 'breached'))
            act_ok = act_eval.filtered(lambda a: a.sla_state == 'respected')
            rec.sla_action_global_rate = rec._compute_rate(len(act_ok), len(act_eval))

            rec.dashboard_tables_html = rec._render_dashboard_tables(
                ncs, actions, inv_ok, inv_eval, cur_ok, cur_eval, corr_ok, corr_eval, first_pass, closed_ncs,
                dup_count=dup_count,
            )

    def _render_dashboard_tables(self, ncs, actions, inv_ok, inv_eval, cur_ok, cur_eval, corr_ok, corr_eval, first_pass, closed_ncs, dup_count=0):
        state_labels = dict(self.env['quality.nc']._fields['state'].selection)
        sev_labels = dict(self.env['quality.nc']._fields['severity'].selection)
        act_type_labels = dict(self.env['quality.action']._fields['action_type'].selection)

        def fmt_ratio(ok_set, total_set):
            if not total_set:
                return "N/A (0 / 0)"
            pct = self._compute_rate(len(ok_set), len(total_set))
            return f"{pct:.1f}% ({len(ok_set)} / {len(total_set)})"

        proc_counter = Counter(ncs.mapped('process_id'))
        top_procs = proc_counter.most_common(6)
        proc_rows = ""
        for proc, cnt in top_procs:
            p_ncs = ncs.filtered(lambda n, pid=proc.id: n.process_id.id == pid)
            p_late = len(p_ncs.filtered(lambda n: n.sla_state == 'overdue'))
            p_closed = len(p_ncs.filtered(lambda n: n.state == 'closed'))
            proc_rows += f"""
                <tr>
                    <td>{escape(proc.code or '')} - {escape(proc.name)}</td>
                    <td class="text-center fw-bold">{cnt}</td>
                    <td class="text-center text-danger fw-bold">{p_late}</td>
                    <td class="text-center text-success">{p_closed}</td>
                </tr>
            """
        if not proc_rows:
            proc_rows = '<tr><td colspan="4" class="text-center text-muted">Aucune donnée sur la période</td></tr>'

        cause_5m_labels = dict(self.env['quality.nc']._fields['cause_5m'].selection)
        uncategorized_label = _("Non catégorisée")
        cat_counter = Counter()
        for n in ncs:
            cat_counter[cause_5m_labels.get(n.cause_5m) or uncategorized_label] += 1
        top_cats = cat_counter.most_common(6)
        cat_rows = ""
        total_ncs = len(ncs) or 1
        for cat_name, cnt in top_cats:
            pct = round((cnt / total_ncs) * 100.0, 1)
            cat_rows += f"""
                <tr>
                    <td>{escape(cat_name)}</td>
                    <td class="text-center fw-bold">{cnt}</td>
                    <td class="text-center">{pct:.1f}%</td>
                </tr>
            """
        if not cat_rows:
            cat_rows = '<tr><td colspan="3" class="text-center text-muted">Aucune cause enregistrée</td></tr>'

        status_rows = ""
        for code, label in state_labels.items():
            cnt = len(ncs.filtered(lambda n, st=code: n.state == st))
            if cnt:
                status_rows += f"<tr><td>{escape(label)}</td><td class='text-center fw-bold'>{cnt}</td></tr>"
        if not status_rows:
            status_rows = '<tr><td colspan="2" class="text-center text-muted">Aucune NC</td></tr>'

        sev_rows = ""
        for code, label in sev_labels.items():
            cnt = len(ncs.filtered(lambda n, sv=code: n.severity == sv))
            sev_rows += f"<tr><td>{escape(label)}</td><td class='text-center fw-bold'>{cnt}</td></tr>"
        unqualified = len(ncs.filtered(lambda n: not n.severity))
        if unqualified:
            sev_rows += f"<tr><td>Non qualifiée</td><td class='text-center fw-bold'>{unqualified}</td></tr>"

        act_rows = ""
        for code, label in act_type_labels.items():
            a_set = actions.filtered(lambda a, tp=code: a.action_type == tp)
            a_eval = a_set.filtered(lambda a: a.sla_state in ('respected', 'breached'))
            a_ok = a_eval.filtered(lambda a: a.sla_state == 'respected')
            a_late = len(a_set.filtered(lambda a: a.sla_state == 'overdue'))
            act_rows += f"""
                <tr>
                    <td>{escape(label)}</td>
                    <td class="text-center fw-bold">{len(a_set)}</td>
                    <td class="text-center text-danger">{a_late}</td>
                    <td class="text-center text-success">{fmt_ratio(a_ok, a_eval)}</td>
                </tr>
            """

        html = f"""
        <div class="container-fluid px-0 mt-2">
            <div class="row g-3 mb-3">
                <div class="col-md-6">
                    <div class="card shadow-sm h-100">
                        <div class="card-header bg-light fw-bold">Top Processus Concernés</div>
                        <div class="card-body p-0">
                            <table class="table table-sm table-striped mb-0">
                                <thead>
                                    <tr>
                                        <th>Processus IQM</th>
                                        <th class="text-center">Total NC</th>
                                        <th class="text-center">En retard</th>
                                        <th class="text-center">Clôturées</th>
                                    </tr>
                                </thead>
                                <tbody>{proc_rows}</tbody>
                            </table>
                        </div>
                    </div>
                </div>
                <div class="col-md-6">
                    <div class="card shadow-sm h-100">
                        <div class="card-header bg-light fw-bold">Top Causes Récurrentes</div>
                        <div class="card-body p-0">
                            <table class="table table-sm table-striped mb-0">
                                <thead>
                                    <tr>
                                        <th>Catégorie 5M</th>
                                        <th class="text-center">Occurrences</th>
                                        <th class="text-center">Part (%)</th>
                                    </tr>
                                </thead>
                                <tbody>{cat_rows}</tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>
            <div class="row g-3 mb-3">
                <div class="col-md-4">
                    <div class="card shadow-sm h-100">
                        <div class="card-header bg-light fw-bold">Performance SLA &amp; Efficacité</div>
                        <div class="card-body p-0">
                            <table class="table table-sm mb-0">
                                <tbody>
                                    <tr><td>SLA Investigation</td><td class="text-end fw-bold">{fmt_ratio(inv_ok, inv_eval)}</td></tr>
                                    <tr><td>SLA Actions Curatives</td><td class="text-end fw-bold">{fmt_ratio(cur_ok, cur_eval)}</td></tr>
                                    <tr><td>SLA Actions Correctives (AC)</td><td class="text-end fw-bold">{fmt_ratio(corr_ok, corr_eval)}</td></tr>
                                    <tr><td>Efficacité 1er contrôle (sans réouverture)</td><td class="text-end fw-bold">{fmt_ratio(first_pass, closed_ncs)}</td></tr>
                                    <tr><td>Doublons écartés des KPI</td><td class="text-end fw-bold text-muted">{dup_count}</td></tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="card shadow-sm h-100">
                        <div class="card-header bg-light fw-bold">NC par Statut &amp; Criticité</div>
                        <div class="card-body p-0">
                            <table class="table table-sm table-striped mb-0">
                                <thead><tr><th>Statut</th><th class="text-center">Nb</th></tr></thead>
                                <tbody>{status_rows}</tbody>
                                <thead><tr><th>Criticité</th><th class="text-center">Nb</th></tr></thead>
                                <tbody>{sev_rows}</tbody>
                            </table>
                        </div>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="card shadow-sm h-100">
                        <div class="card-header bg-light fw-bold">Actions Qualité par Typologie</div>
                        <div class="card-body p-0">
                            <table class="table table-sm table-striped mb-0">
                                <thead>
                                    <tr>
                                        <th>Type</th>
                                        <th class="text-center">Total</th>
                                        <th class="text-center">Retard</th>
                                        <th class="text-center">SLA OK</th>
                                    </tr>
                                </thead>
                                <tbody>{act_rows}</tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        """
        return Markup(html)

    def action_open_ncs(self):
        return {
            'name': _("Fiches de Non-Conformité"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc',
            'view_mode': 'list,kanban,form,pivot,graph',
            'domain': self._build_nc_domain(),
        }

    def action_open_overdue_ncs(self):
        domain = self._build_nc_domain() + [('sla_state', '=', 'overdue')]
        return {
            'name': _("Non-Conformités en Retard SLA"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc',
            'view_mode': 'list,kanban,form',
            'domain': domain,
        }

    def action_open_duplicate_ncs(self):
        domain = self._build_nc_domain(include_duplicates=True) + [('is_duplicate', '=', True)]
        return {
            'name': _("Non-Conformités Classées en Doublon"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc',
            'view_mode': 'list,kanban,form',
            'domain': domain,
        }

    def action_open_actions(self):
        return {
            'name': _("Actions Qualité"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action',
            'view_mode': 'list,kanban,form,pivot,graph',
            'domain': self._build_action_domain(),
        }

    def action_open_overdue_actions(self):
        domain = self._build_action_domain() + [('sla_state', '=', 'overdue')]
        return {
            'name': _("Actions en Retard SLA"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action',
            'view_mode': 'list,kanban,form',
            'domain': domain,
        }

    def action_open_archive_wizard(self):
        return {
            'name': _("Export & Archivage Global DOQC"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.archive.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_date_from': self.date_from,
                'default_date_to': self.date_to,
                'default_process_id': self.process_id.id if self.process_id else False,
            },
        }

