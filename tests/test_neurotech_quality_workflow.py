# -*- coding: utf-8 -*-
import base64
import io
import json
import zipfile
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import quote

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval, time


@tagged('post_install', '-at_install', 'neurotech_quality')
class TestNeurotechQualityWorkflow(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        Employees = cls.env['hr.employee']

        cls.group_user = cls.env.ref('neurotech_quality.group_quality_user')
        cls.group_rq = cls.env.ref('neurotech_quality.group_quality_manager')
        cls.group_dir = cls.env.ref('neurotech_quality.group_quality_direction')
        cls.group_internal = cls.env.ref('base.group_user')

        cls.user_mgr = Users.create({
            'name': 'Manager N1 Test',
            'login': 'test_n1_mgr',
            'email': 'n1.mgr@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_decl = Users.create({
            'name': 'Declarant Test',
            'login': 'test_decl',
            'email': 'declarant@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_pilot = Users.create({
            'name': 'Pilote Test',
            'login': 'test_pilot',
            'email': 'pilot@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_backup = Users.create({
            'name': 'Suppleant Test',
            'login': 'test_backup',
            'email': 'backup@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_inv = Users.create({
            'name': 'Investigateur Test',
            'login': 'test_inv',
            'email': 'inv@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_other = Users.create({
            'name': 'Autre Utilisateur Test',
            'login': 'test_other',
            'email': 'other@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id])],
        })
        cls.user_rq = Users.create({
            'name': 'RQ Test',
            'login': 'test_rq',
            'email': 'rq.test@neurotech.sn',
            'groups_id': [(6, 0, [cls.group_internal.id, cls.group_user.id, cls.group_rq.id])],
        })

        cls.emp_mgr = Employees.create({'name': 'Manager N1 Test', 'work_email': 'n1.mgr@neurotech.sn', 'user_id': cls.user_mgr.id})
        cls.emp_decl = Employees.create({'name': 'Declarant Test', 'work_email': 'declarant@neurotech.sn', 'user_id': cls.user_decl.id, 'parent_id': cls.emp_mgr.id})
        cls.emp_pilot = Employees.create({'name': 'Pilote Test', 'work_email': 'pilot@neurotech.sn', 'user_id': cls.user_pilot.id})
        cls.emp_inv = Employees.create({'name': 'Investigateur Test', 'work_email': 'inv@neurotech.sn', 'user_id': cls.user_inv.id, 'parent_id': cls.emp_mgr.id})
        cls.emp_rq = Employees.create({'name': 'RQ Test', 'work_email': 'rq.test@neurotech.sn', 'user_id': cls.user_rq.id})

        cls.process = cls.env['quality.process'].create({
            'name': 'Processus Test Qualité',
            'code': 'TST-01',
            'process_type': 'realization',
            'pilot_id': cls.user_pilot.id,
            'backup_pilot_id': cls.user_backup.id,
        })
        cls.env['ir.config_parameter'].sudo().set_param('neurotech_quality.direction_emails', 'doqc@neurotech.sn,pdg@neurotech.sn')

    def _create_sample_nc(self, user=None):
        user = user or self.user_decl
        return self.env['quality.nc'].with_user(user).create({
            'title': 'Anomalie serveur test',
            'process_id': self.process.id,
            'description': '<p>Constat objectif de test</p>',
            'date_nc': fields.Date.context_today(self.env.user),
            'x_detected_by_employee_id': self.emp_decl.id,
        })

    def test_01_nc_submission_n1_and_rq_todo(self):
        nc = self._create_sample_nc(self.user_decl)
        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        nc.action_submit()
        self.assertEqual(nc.state, 'submitted')

        rq_users = nc._get_rq_users()
        rq_todos = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
            ('user_id', '=', self.user_rq.id),
        ])
        self.assertTrue(rq_todos, "Un ToDo in-app doit être planifié pour le RQ à la soumission.")
        other_todos = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
            ('user_id', 'not in', rq_users.ids),
        ])
        self.assertFalse(other_todos, "Aucun ToDo ne doit être créé pour un tiers (N+1, pilote, etc.) à la soumission.")

        new_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(new_mails), 2, "Deux mails distincts doivent être générés : N+1 et RQ.")
        mgr_mail = new_mails.filtered(lambda m: 'n1.mgr@neurotech.sn' in (m.email_to or ''))
        rq_mail = new_mails.filtered(lambda m: 'rq.test@neurotech.sn' in (m.email_to or ''))
        self.assertTrue(mgr_mail and rq_mail)
        self.assertIn('membre de votre équipe', mgr_mail.body_html or '')
        self.assertIn('recevabilité, criticité', rq_mail.body_html or '')
        for m in new_mails:
            self.assertNotIn('pilot@neurotech.sn', (m.email_to or '') + (m.email_cc or ''))

        activity_user_notifs = self.env['mail.message'].sudo().search([
            ('model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
            ('message_type', '=', 'user_notification'),
        ])
        self.assertFalse(
            activity_user_notifs,
            "La création d'un ToDo in-app ne doit pas générer d'email générique Odoo « assigned to you ».",
        )

        self.assertTrue(self.env['quality.nc'].with_user(self.user_rq).search([('id', '=', nc.id)]))
        self.assertTrue(self.env['quality.nc'].with_user(self.user_decl).search([('id', '=', nc.id)]))
        for other_user in (self.user_mgr, self.user_pilot, self.user_backup, self.user_other):
            self.assertFalse(
                self.env['quality.nc'].with_user(other_user).search([('id', '=', nc.id)]),
                f"{other_user.name} ne doit pas voir la NC avant décision du RQ.",
            )

    def test_02_nc_rq_info_reject_accept_critical(self):
        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()

        wiz_info = self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'wizard_type': 'additional_info',
            'reason': 'Préciser le numéro de série.',
        })
        wiz_info.action_confirm()
        self.assertEqual(nc.state, 'additional_info')

        nc.with_user(self.user_decl).write({'additional_info_response': 'SN-9999'})
        nc.with_user(self.user_decl).action_submit_additional_info()
        self.assertEqual(nc.state, 'submitted')

        with self.assertRaises(UserError):
            nc.with_user(self.user_rq).action_rq_accept()

        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        nc.with_user(self.user_rq).write({'severity': 'critical'})
        nc.with_user(self.user_rq).action_rq_accept()
        self.assertEqual(nc.state, 'in_investigation')
        self.assertEqual(nc.sla_days, 5)
        self.assertEqual(nc.investigation_deadline, fields.Date.context_today(self.env.user) + timedelta(days=5))

        crit_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(crit_mails), 3, "Acceptation critique : Déclarant, Pilote et Direction (DOQC/DEX/PDG).")
        all_crit_to = ' '.join(m.email_to or '' for m in crit_mails)
        self.assertIn('declarant@neurotech.sn', all_crit_to)
        self.assertIn('pilot@neurotech.sn', all_crit_to)
        self.assertIn('doqc@neurotech.sn', all_crit_to)
        dir_mail = crit_mails.filtered(lambda m: 'doqc@neurotech.sn' in (m.email_to or ''))
        self.assertIn('ALERTE Non-conformité critique', dir_mail.mail_message_id.subject or '')

        nc2 = self._create_sample_nc(self.user_decl)
        nc2.action_submit()
        nc2.with_user(self.user_rq).write({'severity': 'critical'})
        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        wiz_rej = self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).create({
            'nc_id': nc2.id,
            'wizard_type': 'reject',
            'reason': 'Doublon confirmé.',
        })
        wiz_rej.action_confirm()
        self.assertEqual(nc2.state, 'rejected')
        rej_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before), ('model', '=', 'quality.nc'), ('res_id', '=', nc2.id)])
        self.assertEqual(len(rej_mails), 2, "Refus : Déclarant et Pilote doivent recevoir chacun leur gabarit.")
        decl_rej = rej_mails.filtered(lambda m: 'declarant@neurotech.sn' in (m.email_to or ''))
        pilot_rej = rej_mails.filtered(lambda m: 'pilot@neurotech.sn' in (m.email_to or ''))
        self.assertTrue(decl_rej and pilot_rej)
        self.assertIn('n1.mgr@neurotech.sn', decl_rej.email_cc or '')
        self.assertIn('doqc@neurotech.sn', decl_rej.email_cc or '')
        self.assertIn('aucune investigation', pilot_rej.body_html or '')

    def test_03_dynamic_sla_warning_and_anti_duplicate_cron(self):
        self.env['ir.config_parameter'].sudo().set_param('neurotech_quality.sla_warning_days', '4')
        today = fields.Date.context_today(self.env.user)

        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()
        nc.with_user(self.user_rq).write({'severity': 'major'})
        nc.with_user(self.user_rq).action_rq_accept()
        nc.with_user(self.user_pilot).write({
            'investigator_ids': [(6, 0, [self.user_inv.id])],
        })
        nc.with_user(self.user_rq).write({
            'investigation_deadline': today + timedelta(days=4),
        })
        self.assertEqual(nc.sla_state, 'warning', "Le seuil J-4 configuré doit déclencher le statut 'warning'.")

        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        self.env['quality.nc']._cron_check_sla_and_escalate()
        self.assertTrue(nc.sla_warning_sent)
        mails_1 = self.env['mail.mail'].sudo().search([('id', '>', mail_before), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(mails_1), 2)
        self.assertEqual({m.email_to for m in mails_1}, {'inv@neurotech.sn', 'pilot@neurotech.sn'})

        last_id_1 = max(mails_1.ids)
        self.env['quality.nc']._cron_check_sla_and_escalate()
        mails_2 = self.env['mail.mail'].sudo().search([('id', '>', last_id_1), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(mails_2), 0)

        nc.with_user(self.user_rq).write({'investigation_deadline': today - timedelta(days=2)})
        self.assertEqual(nc.sla_state, 'overdue')
        self.env['quality.nc']._cron_check_sla_and_escalate()
        self.assertEqual(nc.last_sla_escalation_date, today)
        mails_3 = self.env['mail.mail'].sudo().search([('id', '>', last_id_1), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(mails_3), 4)
        all_to_3 = ' '.join(m.email_to or '' for m in mails_3)
        for expected_addr in ('inv@neurotech.sn', 'pilot@neurotech.sn', 'n1.mgr@neurotech.sn', 'rq.test@neurotech.sn'):
            self.assertIn(expected_addr, all_to_3)

        last_id_3 = max(mails_3.ids)
        self.env['quality.nc']._cron_check_sla_and_escalate()
        mails_4 = self.env['mail.mail'].sudo().search([('id', '>', last_id_3), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(mails_4), 0)

        act = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action test SLA cron',
            'action_type': 'curative',
            'origin_type': 'nc',
            'nc_id': nc.id,
            'process_id': self.process.id,
            'origin_description': 'Test SLA action',
            'action_proposed': 'Corriger immédiatement.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today + timedelta(days=4),
        })
        act.action_propose()
        self.assertEqual(act.sla_state, 'warning')
        self.env['quality.action']._cron_check_action_sla_and_escalate()
        self.assertTrue(act.sla_warning_sent)
        act.with_user(self.user_rq).write({'date_deadline': today - timedelta(days=1)})
        self.assertEqual(act.sla_state, 'overdue')
        self.env['quality.action']._cron_check_action_sla_and_escalate()
        self.assertEqual(act.last_sla_escalation_date, today)

    def test_04_workflow_actions_contest_lock_and_auto_close(self):
        today = fields.Date.context_today(self.env.user)
        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()
        nc.with_user(self.user_rq).write({'severity': 'minor'})
        nc.with_user(self.user_rq).action_rq_accept()
        nc.with_user(self.user_pilot).write({
            'is_curative_action_needed': 'yes',
            'curative_action_description': 'Redémarrage service immédiat.',
            'investigator_ids': [(6, 0, [self.user_inv.id])],
        })
        nc.with_user(self.user_pilot).action_assign_investigation()

        cur_ctx = nc.with_user(self.user_pilot).action_create_curative_action()['context']
        self.assertEqual(cur_ctx['default_action_type'], 'curative')
        self.assertEqual(cur_ctx['default_nc_id'], nc.id)

        nc.with_user(self.user_inv).write({
            'investigation_line_ids': [(0, 0, {
                'description': 'Analyse 5M complète',
                'user_id': self.user_inv.id,
            })],
            'cause_analysis_method': 'ishikawa',
            'cause_identified': True,
            'root_causes': 'Absence de procédure de contrôle.',
            'is_corrective_action_needed': 'yes',
        })
        with self.assertRaises(UserError):
            nc.with_user(self.user_inv).action_complete_investigation()
        nc.with_user(self.user_inv).write({'cause_analysis_details': 'Analyse détaillée des 5M effectuée.'})
        with self.assertRaises(UserError):
            nc.with_user(self.user_inv).action_complete_investigation()
        nc.with_user(self.user_inv).write({'cause_5m': 'methode'})
        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        nc.with_user(self.user_inv).action_complete_investigation()
        self.assertEqual(nc.state, 'investigation_closed')
        self.assertEqual(nc.sla_state, 'respected')

        inv_done_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(inv_done_mails), 2)
        inv_done_to = ' '.join(m.email_to or '' for m in inv_done_mails)
        self.assertIn('rq.test@neurotech.sn', inv_done_to)
        self.assertIn('pilot@neurotech.sn', inv_done_to)

        orig_audit = self.env.ref('neurotech_quality.action_origin_internal_audit')
        act_ctx = nc.with_user(self.user_pilot).action_create_corrective_action()['context']
        self.assertEqual(act_ctx['default_action_type'], 'corrective')
        act = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Mettre en place checklist contrôle',
            'action_type': 'corrective',
            'origin_type': 'nc',
            'additional_origin_ids': [(4, orig_audit.id)],
            'nc_id': nc.id,
            'process_id': self.process.id,
            'origin_description': 'Suite à NC critique.',
            'action_proposed': 'Checklist obligatoire.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today + timedelta(days=10),
        })
        self.assertEqual(len(act.additional_origin_ids), 2, "L'action doit porter ses deux origines (NC + Audit interne).")

        wiz_inv_close = self.env['quality.nc.close.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'decision': 'yes',
            'reason': 'Analyse causale solide et validée.',
        })
        wiz_inv_close.action_confirm()
        self.assertEqual(nc.state, 'investigation_closed')
        self.assertEqual(nc.sla_state, 'respected')

        with self.assertRaises(UserError):
            nc.with_user(self.user_rq).action_close_nc()

        mail_before_prop = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        act.action_propose()
        self.assertEqual(act.state, 'waiting_approval')
        prop_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before_prop), ('model', '=', 'quality.action'), ('res_id', '=', act.id)])
        self.assertEqual(len(prop_mails), 3, "Proposition d'action : Responsable, Pilote et RQ doivent recevoir leur gabarit.")
        prop_to = ' '.join(m.email_to or '' for m in prop_mails)
        for expected_addr in ('inv@neurotech.sn', 'pilot@neurotech.sn', 'rq.test@neurotech.sn'):
            self.assertIn(expected_addr, prop_to)
        prop_subjects = ' | '.join(m.mail_message_id.subject or '' for m in prop_mails)
        self.assertIn('votre réponse est attendue', prop_subjects)
        self.assertIn('Nouvelle action proposée sur votre processus', prop_subjects)
        self.assertIn('votre avis est sollicité', prop_subjects)
        resp_prop = prop_mails.filtered(lambda m: 'inv@neurotech.sn' in (m.email_to or ''))
        self.assertIn(nc.name, resp_prop.body_html or '')
        self.assertIn('Audit interne', resp_prop.body_html or '')

        mail_before_contest = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        wiz_contest = self.env['quality.action.refusal.wizard'].with_user(self.user_inv).create({
            'action_id': act.id,
            'wizard_type': 'contest',
            'reason': 'Délai trop court, besoin de 5j supplémentaires.',
        })
        wiz_contest.action_confirm()
        self.assertEqual(act.state, 'returned')
        contest_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before_contest), ('model', '=', 'quality.action'), ('res_id', '=', act.id)])
        self.assertEqual(len(contest_mails), 2, "Contestation : gabarit Initiateur + gabarit information Pilote/RQ.")
        contest_to = ' '.join(m.email_to or '' for m in contest_mails)
        self.assertIn('pilot@neurotech.sn', contest_to)
        self.assertIn('rq.test@neurotech.sn', contest_to)

        act.write({'date_deadline': today + timedelta(days=15)})
        act.with_user(self.user_pilot).action_propose()
        act.with_user(self.user_inv).action_approve()
        self.assertEqual(act.state, 'waiting_implementation')

        with self.assertRaises(UserError):
            act.with_user(self.user_inv).action_mark_completed()

        act.with_user(self.user_inv).write({'proof_description': 'Checklist déployée et validée.'})
        act.with_user(self.user_inv).action_mark_completed()
        self.assertEqual(act.state, 'waiting_confirmation')

        mail_before_close = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        wiz_act_close = self.env['quality.action.refusal.wizard'].with_user(self.user_rq).create({
            'action_id': act.id,
            'wizard_type': 'rq_closure',
            'approval_decision': 'yes',
            'reason': 'Preuves conformes et efficaces.',
        })
        wiz_act_close.action_confirm()
        self.assertEqual(act.state, 'closed')
        self.assertEqual(act.sla_state, 'respected')
        self.assertEqual(nc.state, 'closed', "La NC en attente d'actions doit passer automatiquement à 'NC clôturée' dès que sa dernière action est soldée.")
        close_act_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before_close), ('model', '=', 'quality.action'), ('res_id', '=', act.id)])
        self.assertEqual(len(close_act_mails), 2)
        self.assertEqual({m.email_to for m in close_act_mails}, {'inv@neurotech.sn', 'pilot@neurotech.sn'})
        close_nc_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before_close), ('model', '=', 'quality.nc'), ('res_id', '=', nc.id)])
        self.assertEqual(len(close_nc_mails), 2)
        self.assertEqual({m.email_to for m in close_nc_mails}, {'declarant@neurotech.sn', 'pilot@neurotech.sn'})

        wiz_reopen = self.env['quality.nc.reopen.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'reason': 'Récurrence constatée en production.',
            'target_state': 'in_investigation',
        })
        wiz_reopen.action_confirm()
        self.assertEqual(nc.state, 'in_investigation')
        self.assertEqual(nc.reopen_count, 1)
        self.assertEqual(len(nc.cycle_ids), 1)
        self.assertEqual(nc.cycle_ids[0].cycle_number, 1)
        self.assertEqual(nc.is_first_pass_closed, 0)

    def test_05_delegation_auto_transfer_and_cron(self):
        today = fields.Date.context_today(self.env.user)
        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()

        nc._schedule_quality_todo(self.user_pilot, summary='Todo test delegation', date_deadline=today)
        self.assertEqual(self.user_pilot.get_effective_quality_user(), self.user_pilot)

        deleg = self.env['quality.delegation'].create({
            'delegator_id': self.user_pilot.id,
            'delegate_id': self.user_backup.id,
            'date_start': today - timedelta(days=1),
            'date_end': today + timedelta(days=2),
            'reason': 'Mission externe',
        })
        self.assertEqual(deleg.state, 'active')
        self.assertEqual(self.user_pilot.get_effective_quality_user(), self.user_backup)

        transferred = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
            ('summary', '=', 'Todo test delegation'),
        ])
        self.assertEqual(transferred.user_id, self.user_backup)

        deleg.write({'date_end': today - timedelta(days=1)})
        self.env['quality.delegation']._cron_process_delegations()
        self.assertEqual(deleg.state, 'expired')
        self.assertEqual(self.user_pilot.get_effective_quality_user(), self.user_pilot)

    def test_06_kpi_dashboard_reports_zip_archive_and_security(self):
        today = fields.Date.context_today(self.env.user)
        nc_conf = self._create_sample_nc(self.user_decl)
        nc_conf.action_submit()

        att = self.env['ir.attachment'].create({
            'name': 'preuve_test.txt',
            'datas': base64.b64encode(b'Contenu preuve qualite NEUROTECH'),
        })
        nc_ok = self._create_sample_nc(self.user_decl)
        nc_ok.write({'attachment_ids': [(4, att.id)]})
        nc_ok.action_submit()
        nc_ok.with_user(self.user_rq).write({'severity': 'minor'})
        nc_ok.with_user(self.user_rq).action_rq_accept()
        nc_ok.with_user(self.user_pilot).write({'investigator_ids': [(6, 0, [self.user_inv.id])]})
        nc_ok.with_user(self.user_inv).write({
            'investigation_line_ids': [(0, 0, {
                'description': 'Clôture test KPI',
                'user_id': self.user_inv.id,
                'attachment_file': base64.b64encode(b'%PDF-1.4 Rapport KPI'),
                'attachment_filename': 'rapport_kpi.pdf',
            })],
            'cause_analysis_details': 'Inspection technique complète.',
            'cause_identified': True,
            'cause_5m': 'materiel',
            'root_causes': 'Cause documentée',
            'is_corrective_action_needed': 'no',
        })
        nc_ok.with_user(self.user_inv).action_complete_investigation()
        self.env['quality.nc.close.wizard'].with_user(self.user_rq).create({
            'nc_id': nc_ok.id,
            'decision': 'yes',
            'reason': 'OK sans AC',
        }).action_confirm()
        self.assertEqual(nc_ok.state, 'closed')
        self.assertEqual(nc_ok.is_first_pass_closed, 1)

        self.assertFalse(self.env['quality.nc'].with_user(self.user_pilot).search([('id', '=', nc_conf.id)]))
        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', 'in', [nc_conf.id, nc_ok.id])]))
        nc_conf.with_user(self.user_rq).write({'severity': 'minor'})
        nc_conf.with_user(self.user_rq).action_rq_accept()

        seen_by_other = self.env['quality.nc'].with_user(self.user_other).search([('id', 'in', [nc_conf.id, nc_ok.id])])
        self.assertFalse(seen_by_other)
        seen_by_inv = self.env['quality.nc'].with_user(self.user_inv).search([('id', 'in', [nc_conf.id, nc_ok.id])])
        self.assertEqual(seen_by_inv, nc_ok)
        self.assertTrue(self.env['quality.nc'].with_user(self.user_pilot).search([('id', '=', nc_conf.id)]))
        self.assertTrue(self.env['quality.nc'].with_user(self.user_rq).search([('id', '=', nc_conf.id)]))

        visible_groups = self.env['res.groups'].search([
            ('category_id', '=', self.env.ref('neurotech_quality.module_category_quality_management').id)
        ])
        self.assertEqual(len(visible_groups), 2)

        dash = self.env['quality.dashboard'].create({'process_id': self.process.id})
        self.assertGreaterEqual(dash.nc_total_count, 2)
        self.assertEqual(dash.sla_investigation_rate, 100.0)
        self.assertEqual(dash.first_pass_effectiveness_rate, 100.0)
        self.assertIn('Processus Test Qualité', str(dash.dashboard_tables_html))
        self.assertIn('Matériel', str(dash.dashboard_tables_html))

        act_report = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action PDF test',
            'action_type': 'corrective',
            'origin_type': 'internal_audit',
            'audit_internal_ref': 'AUD-2026-01',
            'process_id': self.process.id,
            'origin_description': 'Audit interne',
            'action_proposed': 'Documenter la procédure.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today + timedelta(days=7),
        })
        report_service = self.env['ir.actions.report']
        for xmlid, docs, expected_code in [
            ('neurotech_quality.action_report_quality_nc', nc_ok, nc_ok.name),
            ('neurotech_quality.action_report_quality_nc_list', nc_ok | nc_conf, nc_ok.name),
            ('neurotech_quality.action_report_quality_action', act_report, act_report.name),
            ('neurotech_quality.action_report_quality_action_list', act_report, act_report.name),
        ]:
            html_bytes, _ext = report_service._render_qweb_html(xmlid, docs.ids)
            self.assertIn(expected_code.encode('utf-8'), html_bytes)

        arch = self.env['quality.archive.wizard'].with_user(self.user_rq).create({
            'date_from': today - timedelta(days=1),
            'date_to': today + timedelta(days=1),
            'process_id': self.process.id,
            'include_attachments': True,
            'include_audit_logs': True,
        })
        arch.action_generate_archive()
        self.assertTrue(arch.file_data)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(arch.file_data)), 'r') as zf:
            names = zf.namelist()
            self.assertIn('non_conformites.csv', names)
            self.assertIn('actions_qualite.csv', names)
            self.assertIn('cycles_reouvertures.csv', names)
            self.assertIn('rapport_investigation_lignes.csv', names)
            self.assertIn('audit_trail_chatter.csv', names)
            self.assertIn('archive_manifest.json', names)
            self.assertTrue(any(n.startswith('pieces_jointes/') for n in names))
            self.assertTrue(any(n.endswith('rapport_kpi.pdf') for n in names))
            manifest = json.loads(zf.read('archive_manifest.json').decode('utf-8'))
            self.assertGreaterEqual(manifest['counts']['non_conformites'], 2)

    def test_07_user_ownership_state_locks_and_ui_flags(self):
        today = fields.Date.context_today(self.env.user)
        group_admin = self.env.ref('neurotech_quality.group_quality_admin')
        user_admin = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Admin Systeme Test',
            'login': 'test_sys_admin',
            'email': 'sysadmin@neurotech.sn',
            'groups_id': [(6, 0, [self.group_internal.id, self.group_user.id, group_admin.id])],
        })
        user_dir = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Direction Test',
            'login': 'test_dir_user',
            'email': 'dir@neurotech.sn',
            'groups_id': [(6, 0, [self.group_internal.id, self.group_user.id, self.group_dir.id])],
        })

        nc = self._create_sample_nc(self.user_decl)
        self.assertEqual(nc.state, 'draft')

        nc_as_decl = nc.with_user(self.user_decl)
        self.assertTrue(nc_as_decl.can_edit_declaration)
        self.assertTrue(nc_as_decl.can_edit_scope)
        self.assertTrue(nc_as_decl.can_submit_nc)
        self.assertFalse(nc_as_decl.can_edit_severity)
        self.assertFalse(nc_as_decl.can_edit_investigation)
        self.assertFalse(nc_as_decl.can_rq_evaluate)

        with self.assertRaises(AccessError):
            nc_as_decl.write({'severity': 'critical'})
        with self.assertRaises(AccessError):
            nc_as_decl.write({'state': 'in_investigation'})
        with self.assertRaises(AccessError):
            nc_as_decl.write({'investigation_line_ids': [(0, 0, {'description': 'Bypass'})]})
        with self.assertRaises(AccessError):
            self.env['quality.nc'].with_user(self.user_other).create({
                'title': 'Usurpation déclarant',
                'process_id': self.process.id,
                'description': '<p>Test</p>',
                'user_id': self.user_decl.id,
                'x_detected_by_employee_id': self.emp_decl.id,
            })

        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc.id)]))
        with self.assertRaises(AccessError):
            nc.with_user(self.user_pilot).write({'title': 'Tentative pilote sur brouillon'})

        nc_as_decl.action_submit()
        self.assertFalse(nc_as_decl.can_edit_declaration)
        self.assertFalse(nc_as_decl.can_submit_nc)
        self.assertFalse(nc_as_decl.can_modify_current_phase)
        with self.assertRaises(AccessError):
            nc_as_decl.write({'title': 'Modification après soumission interdite'})
        with self.assertRaises(AccessError):
            nc_as_decl.unlink()

        for hidden_u in (self.user_other, self.user_mgr, self.user_pilot, self.user_backup, user_admin, user_dir):
            self.assertFalse(
                self.env['quality.nc'].with_user(hidden_u).search([('id', '=', nc.id)]),
                f"{hidden_u.name} ne doit pas voir la NC en attente d'évaluation RQ.",
            )

        nc_as_other = nc.with_user(self.user_other)
        nc_as_admin = nc.with_user(user_admin)
        with self.assertRaises(AccessError):
            nc_as_other.write({'title': 'Edit par tiers'})
        with self.assertRaises(AccessError):
            nc_as_other.action_rq_accept()
        with self.assertRaises(AccessError):
            nc_as_admin.write({'severity': 'major'})
        with self.assertRaises(AccessError):
            nc_as_admin.action_rq_accept()

        nc_as_rq = nc.with_user(self.user_rq)
        self.assertTrue(nc_as_rq.can_rq_evaluate)
        self.assertTrue(nc_as_rq.can_edit_severity)
        self.assertTrue(nc_as_rq.can_assign_investigators)
        self.assertFalse(nc_as_rq.can_assign_investigation_btn)
        self.assertFalse(nc_as_decl.can_assign_investigators)
        with self.assertRaises(AccessError):
            nc_as_decl.write({'investigator_ids': [(6, 0, [self.user_inv.id])]})
        self.assertFalse(nc_as_rq.can_edit_declaration)
        with self.assertRaises(AccessError):
            nc_as_rq.write({'description': '<p>Réécriture RQ interdite</p>'})
        with self.assertRaises(AccessError):
            self.env['quality.nc.rejection.wizard'].with_user(self.user_pilot).create({
                'nc_id': nc.id,
                'wizard_type': 'additional_info',
                'reason': 'Pilote tente complément',
            }).action_confirm()

        self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'wizard_type': 'additional_info',
            'reason': 'Préciser le poste.',
        }).action_confirm()
        for hidden_u in (self.user_other, self.user_mgr, self.user_pilot, user_admin, user_dir):
            self.assertFalse(self.env['quality.nc'].with_user(hidden_u).search([('id', '=', nc.id)]))
        self.assertTrue(nc_as_decl.can_reply_additional_info)
        self.assertTrue(nc_as_decl.can_edit_declaration)
        self.assertFalse(nc_as_rq.can_reply_additional_info)
        with self.assertRaises(AccessError):
            nc_as_rq.write({'additional_info_response': 'RQ ne répond pas à la place du déclarant'})
        with self.assertRaises(AccessError):
            nc.with_user(self.user_pilot).action_submit_additional_info()
        nc_as_decl.write({'additional_info_response': 'Poste B12'})
        nc_as_decl.action_submit_additional_info()

        nc_as_rq.write({'severity': 'major'})
        nc_as_rq.action_rq_accept()
        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc.id)]))
        self.assertTrue(self.env['quality.nc'].with_user(user_admin).search([('id', '=', nc.id)]))
        self.assertTrue(self.env['quality.nc'].with_user(user_dir).search([('id', '=', nc.id)]))
        with self.assertRaises(AccessError):
            _ = nc_as_other.title
        self.assertFalse(nc.with_user(user_dir).can_modify_current_phase)
        self.assertFalse(nc_as_admin.can_modify_current_phase)
        with self.assertRaises(AccessError):
            nc_as_other.write({'title': 'Edit par tiers après acceptation'})
        with self.assertRaises(AccessError):
            nc_as_admin.write({'severity': 'minor'})
        nc_as_pilot = nc.with_user(self.user_pilot)
        nc_as_inv = nc.with_user(self.user_inv)

        self.assertFalse(nc_as_decl.can_modify_current_phase)
        self.assertTrue(nc_as_pilot.can_assign_investigators)
        self.assertTrue(nc_as_pilot.can_edit_curative)
        self.assertTrue(nc_as_pilot.can_edit_investigation)
        self.assertFalse(nc_as_inv.can_edit_investigation, "L'investigateur non encore affecté ne doit pas modifier.")

        with self.assertRaises(AccessError):
            nc_as_inv.write({'investigation_line_ids': [(0, 0, {'description': 'Pas encore affecté'})]})
        with self.assertRaises(AccessError):
            self.env['quality.nc.investigation.line'].with_user(self.user_inv).create({
                'nc_id': nc.id,
                'description': 'Contournement direct avant affectation',
            })
        with self.assertRaises(AccessError):
            nc_as_decl.write({'is_curative_action_needed': 'no'})

        nc_as_pilot.write({
            'investigator_ids': [(6, 0, [self.user_inv.id])],
            'is_curative_action_needed': 'yes',
            'curative_action_description': 'Endiguement immédiat',
        })
        nc_as_pilot.action_assign_investigation()
        self.assertTrue(nc_as_inv.can_edit_investigation)
        self.assertTrue(nc_as_inv.can_manage_actions)
        self.assertFalse(nc_as_inv.can_assign_investigators)
        self.assertFalse(nc_as_inv.can_edit_curative)
        with self.assertRaises(AccessError):
            nc_as_inv.write({'investigator_ids': [(6, 0, [self.user_other.id])]})
        with self.assertRaises(AccessError):
            nc_as_inv.write({'investigation_deadline': today + timedelta(days=90)})

        with self.assertRaises(AccessError):
            nc_as_decl.write({'investigation_line_ids': [(0, 0, {'description': 'Tentative déclarant'})]})
        with self.assertRaises(AccessError):
            nc_as_inv.write({'investigation_line_ids': [(0, 0, {
                'description': 'Tentative usurpation auteur',
                'user_id': self.user_pilot.id,
            })]})
        with self.assertRaises(ValidationError):
            nc_as_inv.write({'investigation_line_ids': [(0, 0, {})]})

        nc_as_inv.write({
            'investigation_line_ids': [
                (0, 0, {
                    'description': 'Vérification terrain effectuée',
                }),
            ],
            'cause_analysis_details': 'Observation poste et entretien équipe.',
            'cause_identified': True,
            'cause_5m': 'main_doeuvre',
            'root_causes': 'Cause validée',
            'is_corrective_action_needed': 'no',
        })
        inv_line = nc.investigation_line_ids[0]
        self.assertEqual(inv_line.user_id, self.user_inv, "L'auteur doit être rempli automatiquement avec user_inv.")
        self.assertTrue(inv_line.with_user(self.user_inv).can_edit_line)
        self.assertFalse(inv_line.with_user(self.user_pilot).can_edit_line)

        with self.assertRaises(AccessError):
            inv_line.with_user(self.user_pilot).write({'description': 'Édition ligne autrui interdite'})
        with self.assertRaises(AccessError):
            inv_line.with_user(self.user_inv).write({'user_id': self.user_pilot.id})

        nc_as_pilot.write({
            'investigation_line_ids': [
                (0, 0, {
                    'description': 'Rapport PDF joint',
                    'attachment_file': base64.b64encode(b'%PDF-1.4 Rapport investigation'),
                    'attachment_filename': 'rapport_investigation.pdf',
                }),
            ],
        })
        pilot_line = nc.investigation_line_ids.filtered(lambda l: l.attachment_filename == 'rapport_investigation.pdf')
        self.assertEqual(pilot_line.user_id, self.user_pilot)
        self.assertTrue(nc.is_investigation_done)
        nc_as_inv.action_complete_investigation()
        self.assertEqual(nc.state, 'investigation_closed')

        self.assertFalse(nc_as_inv.can_edit_investigation)
        self.assertFalse(nc_as_pilot.can_edit_investigation)
        with self.assertRaises(AccessError):
            nc_as_inv.write({'root_causes': 'Modification post-clôture investigation'})
        with self.assertRaises(AccessError):
            nc_as_inv.write({'cause_5m': 'milieu'})
        with self.assertRaises(AccessError):
            nc_as_inv.write({'investigation_line_ids': [(2, nc.investigation_line_ids[0].id)]})
        with self.assertRaises(AccessError):
            nc.investigation_line_ids[0].with_user(self.user_inv).unlink()
        with self.assertRaises(AccessError):
            self.env['quality.nc.close.wizard'].with_user(self.user_pilot).create({
                'nc_id': nc.id,
                'decision': 'yes',
                'reason': 'Auto-validation interdite',
            }).action_confirm()

        self.env['quality.nc.close.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'decision': 'yes',
            'reason': 'Clôture approuvée par RQ',
        }).action_confirm()
        self.assertEqual(nc.state, 'closed')

        self.assertFalse(nc_as_rq.can_modify_current_phase)
        self.assertTrue(nc_as_rq.can_rq_reopen_nc)
        with self.assertRaises(UserError):
            nc_as_rq.write({'title': 'Édition NC clôturée interdite'})
        with self.assertRaises(AccessError):
            self.env['quality.nc.reopen.wizard'].with_user(self.user_pilot).create({
                'nc_id': nc.id,
                'reason': 'Pilote tente réouverture',
            }).action_confirm()

        proc_neutral = self.env['quality.process'].create({
            'name': 'Processus Neutre Test',
            'code': 'NEUT-01',
            'process_type': 'support',
            'pilot_id': self.user_mgr.id,
        })
        act = self.env['quality.action'].with_user(self.user_decl).create({
            'title': 'Action propriétaire test',
            'action_type': 'preventive',
            'origin_type': 'risk_analysis',
            'process_id': proc_neutral.id,
            'origin_description': 'Analyse risque',
            'action_proposed': 'Durcir configuration',
            'responsible_id': self.user_other.id,
            'date_deadline': today + timedelta(days=10),
        })
        act_init = act.with_user(self.user_decl)
        act_resp = act.with_user(self.user_other)
        act_inv = act.with_user(self.user_inv)
        act_rq = act.with_user(self.user_rq)

        self.assertFalse(self.env['quality.action'].with_user(self.user_inv).search([('id', '=', act.id)]))
        with self.assertRaises(AccessError):
            act_inv.write({'title': 'Hack action'})

        self.assertTrue(act_init.can_edit_setup)
        self.assertTrue(act_init.can_propose_action)
        self.assertFalse(act_init.can_edit_proofs)
        self.assertFalse(act_resp.can_edit_setup)
        with self.assertRaises(AccessError):
            act_init.write({'proof_description': 'Preuve prématurée'})
        with self.assertRaises(AccessError):
            act_resp.write({'title': 'Responsable modifie cadrage'})
        with self.assertRaises(AccessError):
            act_resp.action_propose()

        act_init.action_propose()
        self.assertEqual(act.state, 'waiting_approval')

        self.assertFalse(act_init.can_edit_setup)
        self.assertFalse(act_init.can_respond_action)
        self.assertTrue(act_resp.can_respond_action)
        with self.assertRaises(AccessError):
            act_init.write({'action_proposed': 'Changement silencieux'})
        with self.assertRaises(AccessError):
            act_init.action_approve()
        with self.assertRaises(AccessError):
            act_resp.write({'proof_description': 'Preuve avant approbation'})

        act_resp.action_approve()
        self.assertEqual(act.state, 'waiting_implementation')

        self.assertTrue(act_resp.can_edit_proofs)
        self.assertTrue(act_resp.can_complete_action)
        self.assertFalse(act_resp.can_edit_deadline)
        self.assertFalse(act_init.can_edit_proofs)
        with self.assertRaises(AccessError):
            act_resp.write({'date_deadline': today + timedelta(days=60)})
        with self.assertRaises(AccessError):
            act_init.write({'proof_description': 'Initiateur forge preuve'})
        with self.assertRaises(AccessError):
            act_init.action_mark_completed()

        act_resp.write({'proof_description': 'Configuration durcie et testée.'})
        act_resp.action_mark_completed()
        self.assertEqual(act.state, 'waiting_confirmation')

        self.assertFalse(act_resp.can_modify_current_phase)
        self.assertFalse(act_init.can_modify_current_phase)
        self.assertTrue(act_rq.can_rq_validate_action)
        with self.assertRaises(AccessError):
            act_resp.write({'proof_description': 'Altération post-soumission'})
        with self.assertRaises(AccessError):
            self.env['quality.action.refusal.wizard'].with_user(self.user_mgr).create({
                'action_id': act.id,
                'wizard_type': 'rq_closure',
                'approval_decision': 'yes',
                'reason': 'Pilote tente clôture RQ',
            }).action_confirm()

        self.env['quality.action.refusal.wizard'].with_user(self.user_rq).create({
            'action_id': act.id,
            'wizard_type': 'rq_closure',
            'approval_decision': 'yes',
            'reason': 'Preuves conformes.',
        }).action_confirm()
        self.assertEqual(act.state, 'closed')
        self.assertFalse(act_rq.can_modify_current_phase)
        with self.assertRaises(AccessError):
            act_rq.write({'proof_description': 'Verrou définitif post-clôture'})

    def test_08_delegation_privileges_and_form_view_rendering(self):
        today = fields.Date.context_today(self.env.user)

        with self.assertRaises(AccessError):
            self.env['quality.delegation'].with_user(self.user_other).create({
                'delegator_id': self.user_rq.id,
                'delegate_id': self.user_other.id,
                'date_start': today,
                'date_end': today + timedelta(days=2),
                'reason': 'Tentative élévation privilèges',
            })

        deleg_rq = self.env['quality.delegation'].with_user(self.user_rq).create({
            'delegator_id': self.user_rq.id,
            'delegate_id': self.user_backup.id,
            'date_start': today - timedelta(days=1),
            'date_end': today + timedelta(days=2),
            'reason': 'Congés annuels RQ',
        })
        self.assertTrue(self.user_backup.is_effective_quality_manager())

        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()
        nc_as_backup = nc.with_user(self.user_backup)
        self.assertTrue(nc_as_backup.can_rq_evaluate)
        nc_as_backup.write({'severity': 'minor'})
        nc_as_backup.action_rq_accept()
        self.assertEqual(nc.state, 'in_investigation')

        deleg_rq.with_user(self.user_rq).write({'date_end': today - timedelta(days=1)})
        self.env['quality.delegation']._cron_process_delegations()
        self.assertFalse(self.user_backup.is_effective_quality_manager())

        with Form(self.env['quality.nc'].with_user(self.user_decl)) as f_nc:
            f_nc.title = 'Test Formulaire OWL NC'
            f_nc.process_id = self.process
            f_nc.x_detected_by_employee_id = self.emp_decl
            f_nc.description = '<p>Description via Form view</p>'
        created_nc = self.env['quality.nc'].search([('title', '=', 'Test Formulaire OWL NC')], limit=1)
        self.assertTrue(created_nc)
        created_nc.with_user(self.user_decl).action_submit()
        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', created_nc.id)]))

        created_nc.with_user(self.user_rq).write({'severity': 'minor'})
        created_nc.with_user(self.user_rq).action_rq_accept()
        created_nc.with_user(self.user_pilot).write({'investigator_ids': [(6, 0, [self.user_inv.id])]})

        with Form(created_nc.with_user(self.user_inv)) as f_inv:
            with f_inv.investigation_line_ids.new() as line_form:
                line_form.description = 'Ligne ajoutée via Formulaire OWL'
                self.assertEqual(line_form.user_id, self.user_inv)
                line_form.attachment_filename = 'constat_owl.txt'
                line_form.attachment_file = base64.b64encode(b'Contenu OWL')
        self.assertEqual(len(created_nc.investigation_line_ids), 1)

        f_5m_req = Form(created_nc.with_user(self.user_inv))
        f_5m_req.cause_identified = True
        with self.assertRaises(AssertionError):
            f_5m_req.save()
        f_5m_req.cause_analysis_details = 'Contrôle entrée matière défaillant.'
        f_5m_req.cause_5m = 'matieres'
        f_5m_req.root_causes = 'Matière première non conforme.'
        f_5m_req.save()
        self.assertEqual(created_nc.cause_5m, 'matieres')
        self.assertEqual(created_nc.investigation_line_ids[0].user_id, self.user_inv)

        with Form(created_nc.with_user(self.user_pilot)) as f_pilot:
            with f_pilot.investigation_line_ids.edit(0) as existing_line_form:
                self.assertFalse(existing_line_form.can_edit_line)
            with f_pilot.investigation_line_ids.new() as pilot_line_form:
                self.assertEqual(pilot_line_form.user_id, self.user_pilot)
                self.assertTrue(pilot_line_form.can_edit_line)
                pilot_line_form.description = 'Contribution Pilote OWL'
        self.assertEqual(len(created_nc.investigation_line_ids), 2)
        self.assertEqual(created_nc.investigation_line_ids[1].user_id, self.user_pilot)

        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', created_nc.id)]))
        with Form(created_nc.with_user(self.user_decl)) as f_readonly:
            self.assertFalse(f_readonly.can_modify_current_phase)
            self.assertFalse(f_readonly.can_edit_declaration)
            self.assertFalse(f_readonly.can_rq_evaluate)

        with Form(self.env['quality.action'].with_user(self.user_pilot)) as f_act:
            f_act.title = 'Test Formulaire OWL Action'
            f_act.origin_type = 'internal_audit'
            f_act.audit_internal_ref = 'AUD-2026-UI'
            f_act.process_id = self.process
            f_act.responsible_id = self.user_inv
            f_act.date_deadline = today + timedelta(days=5)
            f_act.origin_description = 'Constat UI'
            f_act.action_proposed = 'Corriger UI'
        created_act = self.env['quality.action'].search([('title', '=', 'Test Formulaire OWL Action')], limit=1)
        self.assertTrue(created_act)

    def test_09_menus_search_filters_and_sla_exclusions(self):
        today = fields.Date.context_today(self.env.user)

        act_all = self.env.ref('neurotech_quality.action_quality_action')
        act_cur = self.env.ref('neurotech_quality.action_quality_action_curative')
        act_cor = self.env.ref('neurotech_quality.action_quality_action_corrective')
        act_my = self.env.ref('neurotech_quality.action_quality_action_my')
        act_late = self.env.ref('neurotech_quality.action_quality_action_overdue')
        nc_all = self.env.ref('neurotech_quality.action_quality_nc')

        self.assertNotIn('search_default_', act_all.context or '')
        self.assertNotIn('search_default_', nc_all.context or '')
        self.assertEqual(safe_eval(act_cur.domain or '[]'), [('action_type', '=', 'curative')])
        self.assertEqual(safe_eval(act_cor.domain or '[]'), [('action_type', '=', 'corrective')])
        self.assertEqual(safe_eval(act_cur.context or '{}').get('default_action_type'), 'curative')
        self.assertEqual(safe_eval(act_cor.context or '{}').get('default_action_type'), 'corrective')
        self.assertEqual(safe_eval(act_my.context or '{}').get('search_default_my_actions'), 1)
        self.assertTrue(safe_eval(act_my.context or '{}').get('forbid_nc_origin'))
        self.assertIs(safe_eval(act_my.context or '{}').get('create'), False)
        self.assertEqual(safe_eval(act_late.context or '{}').get('search_default_overdue'), 1)
        self.assertIs(safe_eval(act_late.context or '{}').get('create'), False)

        act_overdue_stale = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action retard avec SLA stale',
            'action_type': 'curative',
            'origin_type': 'internal_audit',
            'audit_internal_ref': 'AUD-LATE-01',
            'process_id': self.process.id,
            'origin_description': 'Test retard',
            'action_proposed': 'Corriger vite.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today - timedelta(days=3),
        })
        act_cancelled = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action annulée échéance passée',
            'action_type': 'corrective',
            'origin_type': 'internal_audit',
            'audit_internal_ref': 'AUD-CANCEL-01',
            'process_id': self.process.id,
            'origin_description': 'Test annulée',
            'action_proposed': 'Action annulée.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today - timedelta(days=5),
        })
        act_cancelled.action_cancel()
        self.assertEqual(act_cancelled.sla_state, 'ontime', "Une action annulée ne doit pas rester 'overdue'.")

        self.env.cr.execute("UPDATE quality_action SET sla_state = 'warning' WHERE id = %s", (act_overdue_stale.id,))
        act_overdue_stale.invalidate_recordset(['sla_state'])

        search_view = self.env.ref('neurotech_quality.view_quality_action_search')
        arch = etree.fromstring(search_view.arch)
        filters = {el.get('name'): el.get('domain') for el in arch.xpath('//filter[@domain]')}
        eval_ctx = {'uid': self.user_inv.id, 'context_today': lambda: today}

        overdue_domain = safe_eval(filters['overdue'], eval_ctx)
        found_overdue = self.env['quality.action'].search(overdue_domain)
        self.assertIn(act_overdue_stale, found_overdue)
        self.assertNotIn(act_cancelled, found_overdue)

        my_domain = safe_eval(filters['my_actions'], eval_ctx)
        found_my = self.env['quality.action'].search(my_domain)
        self.assertIn(act_overdue_stale, found_my)
        self.assertNotIn(act_cancelled, found_my)

        backup_proc_domain = safe_eval(filters['my_process_actions'], {'uid': self.user_backup.id, 'context_today': lambda: today})
        self.assertIn(act_overdue_stale, self.env['quality.action'].search(backup_proc_domain))

        self.env['quality.action']._cron_check_action_sla_and_escalate()
        self.assertEqual(act_overdue_stale.sla_state, 'overdue')
        self.assertEqual(act_cancelled.sla_state, 'ontime')

        nc_cancelled = self._create_sample_nc(self.user_decl)
        nc_cancelled.action_submit()
        nc_cancelled.with_user(self.user_rq).write({'severity': 'critical'})
        nc_cancelled.with_user(self.user_rq).action_rq_accept()
        nc_cancelled.with_user(self.user_rq).write({'investigation_deadline': today - timedelta(days=2)})
        self.assertEqual(nc_cancelled.sla_state, 'overdue')
        self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).create({
            'nc_id': nc_cancelled.id,
            'wizard_type': 'cancel',
            'reason': 'Doublon annulé.',
        }).action_confirm()
        self.assertEqual(nc_cancelled.state, 'cancel')
        self.assertEqual(nc_cancelled.sla_state, 'ontime')

        nc_search_view = self.env.ref('neurotech_quality.view_quality_nc_search')
        nc_arch = etree.fromstring(nc_search_view.arch)
        nc_filters = {el.get('name'): el.get('domain') for el in nc_arch.xpath('//filter[@domain]')}
        nc_overdue = self.env['quality.nc'].search(safe_eval(nc_filters['overdue'], eval_ctx))
        self.assertNotIn(nc_cancelled, nc_overdue)

        nc_open = self._create_sample_nc(self.user_decl)
        nc_open.action_submit()
        nc_open.with_user(self.user_rq).write({'severity': 'minor'})
        nc_open.with_user(self.user_rq).action_rq_accept()

        my_env = self.env['quality.action'].with_user(self.user_inv).with_context(forbid_nc_origin=True)
        with Form(my_env) as f_my:
            self.assertFalse(f_my.origin_type, "Depuis Mes Actions à Réaliser, l'origine ne doit pas démarrer sur 'nc'.")
            self.assertTrue(f_my.forbid_nc_origin_ui)
            f_my.origin_type = 'nc'
            self.assertFalse(f_my.origin_type, "Choisir 'Non-Conformité' doit être refusé/réinitialisé automatiquement.")
            f_my.title = 'Amélioration hors NC'
            f_my.origin_type = 'improvement_proposal'
            f_my.process_id = self.process
            f_my.responsible_id = self.user_inv
            f_my.date_deadline = today + timedelta(days=5)
            f_my.origin_description = 'Proposition terrain'
            f_my.action_proposed = 'Améliorer documentation'
        non_nc_act = self.env['quality.action'].search([('title', '=', 'Amélioration hors NC')], limit=1)
        self.assertTrue(non_nc_act)

        origin_nc_tag = self.env.ref('neurotech_quality.action_origin_nc')
        with self.assertRaises(UserError):
            my_env.create({
                'title': 'Tentative NC depuis Mes Actions',
                'origin_type': 'nc',
                'nc_id': nc_open.id,
                'process_id': self.process.id,
                'responsible_id': self.user_inv.id,
                'date_deadline': today + timedelta(days=5),
                'origin_description': 'NC interdite ici',
                'action_proposed': 'Bloquer',
            })
        with self.assertRaises(UserError):
            my_env.create({
                'title': 'Tentative tag NC multi-origine',
                'origin_type': 'internal_audit',
                'audit_internal_ref': 'AUD-99',
                'additional_origin_ids': [(4, origin_nc_tag.id)],
                'process_id': self.process.id,
                'responsible_id': self.user_inv.id,
                'date_deadline': today + timedelta(days=5),
                'origin_description': 'Tag NC interdit ici',
                'action_proposed': 'Bloquer tag NC',
            })
        with self.assertRaises(UserError):
            non_nc_act.with_user(self.user_inv).with_context(forbid_nc_origin=True).write({'origin_type': 'nc'})

        existing_nc_act = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action existante sur NC',
            'origin_type': 'nc',
            'nc_id': nc_open.id,
            'process_id': self.process.id,
            'responsible_id': self.user_inv.id,
            'date_deadline': today + timedelta(days=5),
            'origin_description': 'Issue de NC',
            'action_proposed': 'Exécuter depuis Mes Actions',
        })
        existing_nc_act.action_propose()
        with Form(existing_nc_act.with_user(self.user_inv).with_context(forbid_nc_origin=True)) as f_existing:
            self.assertEqual(f_existing.origin_type, 'nc')
            self.assertEqual(f_existing.nc_id, nc_open)
            self.assertFalse(f_existing.forbid_nc_origin_ui)
        existing_nc_act.with_user(self.user_inv).with_context(forbid_nc_origin=True).action_approve()
        existing_nc_act.with_user(self.user_inv).with_context(forbid_nc_origin=True).write({
            'proof_description': 'Exécution validée depuis Mes Actions',
        })
        existing_nc_act.with_user(self.user_inv).with_context(forbid_nc_origin=True).action_mark_completed()
        self.assertEqual(existing_nc_act.state, 'waiting_confirmation')

        dept_a = self.env['hr.department'].create({'name': 'Direction Qualité Test'})
        dept_b = self.env['hr.department'].create({'name': 'Direction Technique Test'})
        self.emp_decl.sudo().write({'department_id': dept_a.id})
        self.emp_pilot.sudo().write({'department_id': dept_b.id})

        with Form(self.env['quality.nc'].with_user(self.user_rq)) as f_dept:
            f_dept.user_id = self.user_decl
            self.assertEqual(f_dept.x_detected_by_employee_id, self.emp_decl)
            self.assertEqual(f_dept.department_id, dept_a)
            self.assertFalse(f_dept.can_edit_department)
            with self.assertRaises(AssertionError):
                f_dept.department_id = dept_b
            f_dept.user_id = self.user_pilot
            self.assertEqual(f_dept.x_detected_by_employee_id, self.emp_pilot)
            self.assertEqual(f_dept.department_id, dept_b)
            self.assertFalse(f_dept.can_edit_department)
            f_dept.user_id = self.user_other
            self.assertFalse(f_dept.department_id)
            self.assertTrue(f_dept.can_edit_department)
            f_dept.user_id = self.user_decl
            f_dept.title = 'Test dept auto'
            f_dept.process_id = self.process
            f_dept.description = '<p>Test service</p>'
        nc_dept = self.env['quality.nc'].search([('title', '=', 'Test dept auto')], limit=1)
        self.assertEqual(nc_dept.department_id, dept_a)
        with self.assertRaises(AccessError):
            nc_dept.with_user(self.user_decl).write({'department_id': dept_b.id})
        with self.assertRaises(AccessError):
            self.env['quality.nc'].with_user(self.user_decl).create({
                'title': 'Tentative surcharge service',
                'process_id': self.process.id,
                'description': '<p>Test</p>',
                'department_id': dept_b.id,
            })
        nc_dept.with_user(self.user_rq).action_submit()
        self.assertEqual(nc_dept.state, 'submitted')

        self.assertNotIn('is_confidential', self.env['quality.nc']._fields)
        self.assertNotIn('cause_category_id', self.env['quality.nc']._fields)
        nc_form_arch = self.env.ref('neurotech_quality.view_quality_nc_form').get_combined_arch()
        nc_search_arch = self.env.ref('neurotech_quality.view_quality_nc_search').get_combined_arch()
        self.assertNotIn('is_confidential', nc_form_arch)
        self.assertNotIn('is_confidential', nc_search_arch)
        self.assertNotIn('cause_category_id', nc_form_arch)
        self.assertNotIn('cause_category_id', nc_search_arch)
        causes_act = self.env.ref('neurotech_quality.action_quality_causes_dashboard_analysis')
        self.assertIn('search_default_group_cause_5m', causes_act.context or '')
        self.assertIn('widget="nt_binary_consult"', nc_form_arch)
        self.assertIn('filename="attachment_filename"', nc_form_arch)
        self.assertIn('name="cause_5m"', nc_form_arch)
        self.assertIn('name="cause_analysis_details"', nc_form_arch)
        self.assertIn('string="Description cause"', nc_form_arch)
        self.assertNotIn('Détails de la méthode causale', nc_form_arch)
        sel_5m = dict(self.env['quality.nc']._fields['cause_5m'].selection)
        self.assertEqual(
            sel_5m,
            {
                'matieres': 'Matières',
                'materiel': 'Matériel',
                'methode': 'Méthode',
                'milieu': 'Milieu',
                'main_doeuvre': "Main-d'œuvre",
            },
        )

        dept_a.sudo().write({'manager_id': self.emp_mgr.id})
        self.assertFalse(self.env['quality.nc'].with_user(self.user_mgr).search([('id', '=', nc_dept.id)]))
        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc_dept.id)]))

        nc_dept.with_user(self.user_rq).write({'severity': 'minor'})
        nc_dept.with_user(self.user_rq).action_rq_accept()
        self.assertTrue(self.env['quality.nc'].with_user(self.user_mgr).search([('id', '=', nc_dept.id)]))
        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc_dept.id)]))

        act_for_other = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action liée pour accès lecture NC',
            'action_type': 'corrective',
            'origin_type': 'nc',
            'nc_id': nc_dept.id,
            'process_id': self.process.id,
            'responsible_id': self.user_other.id,
            'date_deadline': today + timedelta(days=7),
            'origin_description': 'Suite NC dept',
            'action_proposed': 'Corriger process',
        })
        self.assertIn(self.user_other, nc_dept.action_responsible_ids)
        self.assertTrue(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc_dept.id)]))
        with Form(act_for_other.with_user(self.user_other)) as f_act_other:
            self.assertEqual(f_act_other.nc_id, nc_dept)
        with self.assertRaises(AccessError):
            nc_dept.with_user(self.user_other).write({'title': 'Édition interdite pour resp. action'})

    def test_10_duplicate_detection_anonymity_and_kpi_exclusion(self):
        today = fields.Date.context_today(self.env.user)
        proc_dup = self.env['quality.process'].create({
            'name': 'Processus Dédoublonnage Test',
            'code': 'DUP-01',
            'process_type': 'realization',
            'pilot_id': self.user_pilot.id,
        })
        proc_other = self.env['quality.process'].create({
            'name': 'Processus Distinct Test',
            'code': 'DUP-02',
            'process_type': 'support',
            'pilot_id': self.user_pilot.id,
        })
        emp_other = self.env['hr.employee'].create({
            'name': 'Collaborateur Doublon Test',
            'work_email': 'other@neurotech.sn',
            'user_id': self.user_other.id,
        })

        nc_master = self.env['quality.nc'].with_user(self.user_decl).create({
            'title': 'Panne climatisation salle serveurs principale',
            'process_id': proc_dup.id,
            'description': '<p>Donnée confidentielle maître alpha-99</p>',
            'date_nc': today,
            'x_detected_by_employee_id': self.emp_decl.id,
        })
        nc_master.action_submit()

        self.assertFalse(self.env['quality.nc'].with_user(self.user_other).search([('id', '=', nc_master.id)]))

        f_draft = Form(self.env['quality.nc'].with_user(self.user_other))
        f_draft.process_id = proc_dup
        f_draft.date_nc = today
        f_draft.title = 'Climatisation salle serveurs en panne'
        f_draft.x_detected_by_employee_id = emp_other
        f_draft.description = '<p>Deuxième signalement du même incident</p>'
        self.assertTrue(f_draft.potential_duplicate_warning)
        self.assertIn(nc_master.name, f_draft.potential_duplicate_warning)
        self.assertNotIn(nc_master.title, f_draft.potential_duplicate_warning)
        self.assertNotIn(self.user_decl.name, f_draft.potential_duplicate_warning)
        self.assertNotIn('alpha-99', f_draft.potential_duplicate_warning)
        nc_dup = f_draft.save()

        self.assertFalse(nc_dup.with_user(self.user_other).similar_nc_ids)
        nc_dup.with_user(self.user_other).action_submit()

        f_other_proc = Form(self.env['quality.nc'].with_user(self.user_other))
        f_other_proc.process_id = proc_other
        f_other_proc.date_nc = today
        f_other_proc.title = 'Climatisation salle serveurs en panne'
        self.assertFalse(f_other_proc.potential_duplicate_warning)

        nc_old_draft = self.env['quality.nc'].with_user(self.user_other).create({
            'title': 'Incident ancien non lié',
            'process_id': proc_dup.id,
            'description': '<p>Ancien constat</p>',
            'date_nc': today - timedelta(days=45),
            'x_detected_by_employee_id': emp_other.id,
        })
        nc_old_draft.action_submit()
        f_old_window = Form(self.env['quality.nc'].with_user(self.user_other))
        f_old_window.process_id = proc_dup
        f_old_window.date_nc = today
        f_old_window.title = 'Incident ancien non lié'
        self.assertNotIn(nc_old_draft.name, f_old_window.potential_duplicate_warning or '')

        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        ctx_action = nc_dup.with_user(self.user_rq).action_mark_duplicate()
        self.assertEqual(ctx_action['context'].get('default_duplicate_of_id'), nc_master.id)

        wiz_dup = self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).with_context(**ctx_action['context']).create({
            'duplicate_of_id': nc_master.id,
            'reason': 'Même incident déjà enregistré sous la fiche principale.',
        })
        wiz_dup.action_confirm()

        nc_dup.invalidate_recordset()
        self.assertEqual(nc_dup.state, 'cancel')
        self.assertTrue(nc_dup.is_duplicate)
        self.assertEqual(nc_dup.sudo().duplicate_of_id, nc_master)
        self.assertEqual(nc_dup.duplicate_of_ref, nc_master.name)
        self.assertEqual(nc_dup.sla_state, 'ontime')
        self.assertEqual(nc_dup.is_sla_respected, 0)
        self.assertEqual(nc_dup.is_sla_evaluable, 0)
        self.assertEqual(nc_dup.is_closed_nc, 0)
        self.assertEqual(nc_dup.is_first_pass_closed, 0)
        self.assertEqual(nc_master.duplicate_count, 1)
        self.assertIn(nc_dup, nc_master.duplicate_child_ids)

        f_decl_read = Form(nc_dup.with_user(self.user_other))
        self.assertEqual(f_decl_read.duplicate_of_ref, nc_master.name)
        self.assertTrue(f_decl_read.is_duplicate)
        f_rq_read = Form(nc_dup.with_user(self.user_rq))
        self.assertEqual(f_rq_read.duplicate_of_id, nc_master)

        dup_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before)])
        self.assertTrue(dup_mails)
        mail_bodies = ' '.join((m.body_html or '') + ' ' + (m.subject or '') for m in dup_mails)
        self.assertIn(nc_master.name, mail_bodies)
        self.assertNotIn(nc_master.title, mail_bodies)
        self.assertTrue(any('other@neurotech.sn' in (m.email_to or '') for m in dup_mails))

        with self.assertRaises(UserError):
            nc_dup.with_user(self.user_rq).write({'duplicate_of_id': nc_master.id})
        with self.assertRaises(ValidationError):
            nc_master.with_user(self.user_rq).with_context(_quality_workflow_transition=True).write({'duplicate_of_id': nc_master.id})
        nc_third = self.env['quality.nc'].with_user(self.user_other).create({
            'title': 'Troisième fiche test chaîne doublon',
            'process_id': proc_dup.id,
            'description': '<p>Test chaîne</p>',
            'date_nc': today,
            'x_detected_by_employee_id': emp_other.id,
        })
        nc_third.action_submit()
        with self.assertRaises(ValidationError):
            nc_third.with_user(self.user_rq).with_context(_quality_workflow_transition=True).write({'duplicate_of_id': nc_dup.id})

        nc_with_action = self.env['quality.nc'].with_user(self.user_other).create({
            'title': 'NC avec action active bloquante',
            'process_id': proc_dup.id,
            'description': '<p>Test action active</p>',
            'date_nc': today,
            'x_detected_by_employee_id': emp_other.id,
        })
        nc_with_action.action_submit()
        nc_with_action.with_user(self.user_rq).write({'severity': 'minor'})
        nc_with_action.with_user(self.user_rq).action_rq_accept()
        self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action curative active',
            'action_type': 'curative',
            'origin_type': 'nc',
            'nc_id': nc_with_action.id,
            'process_id': proc_dup.id,
            'responsible_id': self.user_pilot.id,
            'date_deadline': today + timedelta(days=3),
            'origin_description': 'Test',
            'action_proposed': 'Test action',
        })
        with self.assertRaises(UserError):
            nc_with_action.with_user(self.user_rq).action_mark_duplicate()

        dash = self.env['quality.dashboard'].with_user(self.user_rq).create({
            'process_id': proc_dup.id,
            'date_from': today,
            'date_to': today,
        })
        self.assertEqual(dash.nc_total_count, 3)
        self.assertEqual(dash.nc_duplicate_count, 1)
        self.assertEqual(dash.nc_rejected_cancel_count, 0)
        self.assertIn('Doublons écartés des KPI', dash.dashboard_tables_html or '')
        dup_act = dash.action_open_duplicate_ncs()
        self.assertEqual(self.env['quality.nc'].search(dup_act['domain']), nc_dup)

        proc_dup.invalidate_recordset(['nc_count'])
        self.assertEqual(proc_dup.nc_count, 4)

        rep_act = self.env.ref('neurotech_quality.action_quality_nc_dashboard_analysis')
        self.assertIn('search_default_exclude_duplicates', rep_act.context or '')
        search_excl = self.env['quality.nc'].search([('process_id', '=', proc_dup.id), ('is_duplicate', '=', False)])
        self.assertNotIn(nc_dup, search_excl)

        arch_wiz = self.env['quality.archive.wizard'].with_user(self.user_rq).create({
            'date_from': today,
            'date_to': today,
            'process_id': proc_dup.id,
        })
        arch_wiz.action_generate_archive()
        self.assertTrue(arch_wiz.file_data)
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(arch_wiz.file_data)), 'r') as zf:
            csv_text = zf.read('non_conformites.csv').decode('utf-8-sig')
            self.assertIn('Est Doublon', csv_text)
            self.assertIn('Doublon de', csv_text)
            self.assertIn('Categorie 5M', csv_text)
            self.assertIn('Description Cause', csv_text)
            self.assertIn(nc_dup.name, csv_text)
            self.assertIn(nc_master.name, csv_text)

        nc_in_inv = self.env['quality.nc'].with_user(self.user_other).create({
            'title': 'Panne climatisation en investigation sans action',
            'process_id': proc_dup.id,
            'description': '<p>Test CC pilote en investigation</p>',
            'date_nc': today,
            'x_detected_by_employee_id': emp_other.id,
        })
        nc_in_inv.action_submit()
        nc_in_inv.with_user(self.user_rq).write({'severity': 'minor'})
        nc_in_inv.with_user(self.user_rq).action_rq_accept()
        mail_before_inv = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        self.env['quality.nc.rejection.wizard'].with_user(self.user_rq).create({
            'nc_id': nc_in_inv.id,
            'wizard_type': 'duplicate',
            'duplicate_of_id': nc_master.id,
            'reason': 'Doublon détecté en cours investigation.',
        }).action_confirm()
        inv_mails = self.env['mail.mail'].sudo().search([('id', '>', mail_before_inv)])
        self.assertTrue(any(self.user_pilot.email in (m.email_cc or '') for m in inv_mails))
        self.assertTrue(nc_in_inv.is_duplicate)
        self.assertEqual(nc_master.duplicate_count, 2)

    def test_11_rq_assigns_investigators_on_accept(self):
        group_inv = self.env.ref('neurotech_quality.group_quality_investigator')
        user_fresh_inv = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Nouvel Investigateur RQ Test',
            'login': 'test_fresh_inv',
            'email': 'fresh.inv@neurotech.sn',
            'groups_id': [(6, 0, [self.group_internal.id, self.group_user.id])],
        })
        self.assertNotIn(group_inv, user_fresh_inv.groups_id)

        nc_rq = self._create_sample_nc(self.user_decl)
        nc_rq.action_submit()
        self.assertFalse(self.env['quality.nc'].with_user(user_fresh_inv).search([('id', '=', nc_rq.id)]))

        with Form(nc_rq.with_user(self.user_rq)) as f_rq:
            self.assertTrue(f_rq.can_assign_investigators)
            self.assertFalse(f_rq.can_assign_investigation_btn)
            f_rq.severity = 'major'
            f_rq.investigator_ids.add(user_fresh_inv)

        self.assertEqual(nc_rq.state, 'submitted')
        self.assertFalse(
            self.env['quality.nc'].with_user(user_fresh_inv).search([('id', '=', nc_rq.id)]),
            "L'investigateur choisi avant acceptation ne doit pas voir la NC avant décision du RQ.",
        )

        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        nc_rq.with_user(self.user_rq).action_rq_accept()
        self.assertEqual(nc_rq.state, 'in_investigation')
        user_fresh_inv.invalidate_recordset(['groups_id'])
        self.assertIn(group_inv, user_fresh_inv.groups_id)
        self.assertTrue(nc_rq.with_user(user_fresh_inv).can_edit_investigation)

        acc_mails = self.env['mail.mail'].sudo().search([
            ('id', '>', mail_before),
            ('model', '=', 'quality.nc'),
            ('res_id', '=', nc_rq.id),
        ])
        all_to = {m.email_to for m in acc_mails}
        self.assertEqual(all_to, {'declarant@neurotech.sn', 'pilot@neurotech.sn', 'fresh.inv@neurotech.sn'})

        inv_mail = acc_mails.filtered(lambda m: m.email_to == 'fresh.inv@neurotech.sn')
        self.assertIn('Investigation affectée', inv_mail.mail_message_id.subject or '')
        self.assertIn('Responsable Qualité', inv_mail.body_html or '')

        pilot_mail = acc_mails.filtered(lambda m: m.email_to == 'pilot@neurotech.sn')
        self.assertIn('Nouvel Investigateur RQ Test', pilot_mail.body_html or '')

        todos = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc_rq.id),
        ])
        inv_todos = todos.filtered(lambda t: t.user_id == user_fresh_inv)
        pilot_todos = todos.filtered(lambda t: t.user_id == self.user_pilot)
        self.assertEqual(len(inv_todos), 1)
        self.assertIn("Réaliser l'investigation", inv_todos.summary or '')
        self.assertEqual(len(pilot_todos), 1)
        self.assertIn("Piloter l'investigation", pilot_todos.summary or '')

        nc_pilot_inv = self._create_sample_nc(self.user_decl)
        nc_pilot_inv.action_submit()
        nc_pilot_inv.with_user(self.user_rq).write({
            'severity': 'minor',
            'investigator_ids': [(6, 0, [self.user_pilot.id])],
        })
        nc_pilot_inv.with_user(self.user_rq).action_rq_accept()
        pilot_only_todos = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc_pilot_inv.id),
            ('user_id', '=', self.user_pilot.id),
        ])
        self.assertEqual(len(pilot_only_todos), 1)
        self.assertIn("Réaliser l'investigation", pilot_only_todos.summary or '')

    def test_12_rq_return_to_investigation_from_closed(self):
        today = fields.Date.context_today(self.env.user)
        nc = self._create_sample_nc(self.user_decl)
        nc.action_submit()
        nc.with_user(self.user_rq).write({
            'severity': 'critical',
            'investigator_ids': [(6, 0, [self.user_inv.id])],
        })
        nc.with_user(self.user_rq).action_rq_accept()
        orig_deadline = today - timedelta(days=2)
        orig_assigned_date = nc.investigation_date_assigned
        nc.with_user(self.user_rq).write({'investigation_deadline': orig_deadline})

        nc.with_user(self.user_inv).write({
            'investigation_line_ids': [(0, 0, {
                'description': 'Première analyse incomplète.',
                'user_id': self.user_inv.id,
            })],
            'cause_analysis_method': '5why',
            'cause_analysis_details': 'Analyse initiale superficielle.',
            'cause_identified': True,
            'cause_5m': 'methode',
            'root_causes': 'Cause partielle.',
            'is_corrective_action_needed': 'yes',
        })
        nc.with_user(self.user_inv).action_complete_investigation()
        self.assertEqual(nc.state, 'investigation_closed')
        self.assertEqual(nc.sla_state, 'breached')

        act = self.env['quality.action'].with_user(self.user_pilot).create({
            'title': 'Action corrective déjà lancée',
            'action_type': 'corrective',
            'origin_type': 'nc',
            'nc_id': nc.id,
            'process_id': self.process.id,
            'origin_description': 'Action ouverte avant renvoi',
            'action_proposed': 'Corriger procédure.',
            'responsible_id': self.user_inv.id,
            'date_deadline': today + timedelta(days=7),
        })
        act.action_propose()
        act.with_user(self.user_inv).action_approve()
        self.assertEqual(act.state, 'waiting_implementation')

        self.env['quality.nc.close.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'decision': 'yes',
            'reason': 'Première approbation avant constat complémentaire.',
        }).action_confirm()
        self.assertEqual(nc.state, 'investigation_closed')
        self.assertTrue(nc.with_user(self.user_rq).can_rq_return_investigation)
        self.assertFalse(nc.with_user(self.user_rq).can_rq_close_investigation)
        self.assertFalse(nc.with_user(self.user_pilot).can_rq_return_investigation)

        with self.assertRaises(AccessError):
            nc.with_user(self.user_pilot).action_return_to_investigation()

        ret_action = nc.with_user(self.user_rq).action_return_to_investigation()
        self.assertTrue(ret_action['context'].get('default_return_only'))
        self.assertEqual(ret_action['context'].get('default_decision'), 'no')

        with self.assertRaises(UserError):
            self.env['quality.nc.close.wizard'].with_user(self.user_rq).with_context(**ret_action['context']).create({
                'reason': '   ',
            }).action_confirm()

        mail_before = self.env['mail.mail'].sudo().search([], order='id desc', limit=1).id or 0
        self.env['quality.nc.close.wizard'].with_user(self.user_rq).with_context(**ret_action['context']).create({
            'reason': 'Analyse des 5 Pourquoi à approfondir sur le terrain.',
        }).action_confirm()

        nc.invalidate_recordset()
        self.assertEqual(nc.state, 'in_investigation')
        self.assertEqual(nc.investigator_ids, self.user_inv)
        self.assertTrue(nc.with_user(self.user_inv).can_edit_investigation)
        self.assertEqual(nc.investigation_deadline, orig_deadline)
        self.assertEqual(nc.investigation_date_assigned, orig_assigned_date)
        self.assertFalse(nc.sla_end_date)
        self.assertFalse(nc.investigation_done_date)
        self.assertEqual(nc.sla_state, 'overdue')
        self.assertEqual(nc.rq_close_investigation_approval, 'no')
        self.assertEqual(act.state, 'waiting_implementation')

        ret_mails = self.env['mail.mail'].sudo().search([
            ('id', '>', mail_before),
            ('model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
        ])
        self.assertEqual(len(ret_mails), 1)
        to_addr = ret_mails.email_to or ''
        self.assertIn('inv@neurotech.sn', to_addr)
        self.assertIn('pilot@neurotech.sn', to_addr)
        self.assertNotIn('declarant@neurotech.sn', to_addr)
        self.assertIn('Analyse des 5 Pourquoi à approfondir', ret_mails.body_html or '')

        ret_todos = self.env['mail.activity'].sudo().search([
            ('res_model', '=', 'quality.nc'),
            ('res_id', '=', nc.id),
            ('summary', 'ilike', "Reprendre l'investigation"),
        ])
        self.assertEqual(ret_todos.mapped('user_id'), self.user_inv | self.user_pilot)

        nc.with_user(self.user_inv).write({
            'cause_analysis_details': 'Analyse 5 Pourquoi complétée après terrain.',
            'root_causes': 'Cause racine confirmée et détaillée.',
        })
        nc.with_user(self.user_inv).action_complete_investigation()
        self.assertEqual(nc.state, 'investigation_closed')
        self.assertFalse(nc.rq_close_investigation_approval)
        self.assertFalse(nc.with_user(self.user_rq).can_rq_close_nc)

        act.with_user(self.user_inv).write({'proof_description': 'Procédure appliquée.'})
        act.with_user(self.user_inv).action_mark_completed()
        self.env['quality.action.refusal.wizard'].with_user(self.user_rq).create({
            'action_id': act.id,
            'wizard_type': 'rq_closure',
            'approval_decision': 'yes',
            'reason': 'Action soldée avant revalidation investigation.',
        }).action_confirm()
        self.assertEqual(act.state, 'closed')
        self.assertEqual(
            nc.state,
            'investigation_closed',
            "La NC ne doit pas se clôturer tant que le RQ n'a pas revalidé la nouvelle investigation.",
        )

        self.env['quality.nc.close.wizard'].with_user(self.user_rq).create({
            'nc_id': nc.id,
            'decision': 'yes',
            'reason': 'Nouvelle investigation complète et validée.',
        }).action_confirm()
        self.assertEqual(nc.state, 'closed')

    def test_13_system_user_init_resilient_to_employee_constraints(self):
        Users = self.env['res.users'].sudo()
        archived_user = Users.with_context(no_reset_password=True).create({
            'name': 'Ancien Collaborateur',
            'login': 'test_archived_quality_user',
            'email': 'archived.quality@neurotech.sn',
            'active': False,
            'groups_id': [(6, 0, [self.group_internal.id])],
        })
        existing_rq = Users.search([('login', '=', 'moussoukhoro.sidibe')], limit=1)
        if existing_rq:
            existing_rq.write({'name': 'Nom Personnalisé ERP'})

        emp_cls = type(self.env['hr.employee'])

        def _failing_employee_create(emp_self, vals_list):
            emp_self.env.cr.execute("SELECT nonexistent_registration_num FROM hr_employee LIMIT 1")
            return emp_self.browse()

        with patch.object(emp_cls, 'create', autospec=True, side_effect=_failing_employee_create) as mock_emp_create:
            Users._init_quality_default_groups()

            res_no_emp = Users._ensure_quality_system_user(
                'pilot.sans.emp',
                'Pilote Sans Employé',
                'pilot.sans.emp@neurotech.sn',
                [self.group_internal.id, self.group_user.id],
            )
            self.assertTrue(res_no_emp.exists())
            self.assertIn(self.group_user, res_no_emp.groups_id)

            res_archived = Users._ensure_quality_system_user(
                'test_archived_quality_user',
                'Nom Ignoré Archivé',
                'archived.quality@neurotech.sn',
                [self.group_internal.id, self.group_user.id],
            )
            self.assertEqual(res_archived, archived_user)
            self.assertFalse(res_archived.active)

            admin_created = Users.with_context(from_quality_admin=True, no_reset_password=True).create({
                'name': 'Nouveau User Sans Matricule',
                'login': 'new_user_no_reg',
            })
            self.assertTrue(admin_created.exists())
            self.assertIn(self.group_user, admin_created.groups_id)

            admin_created.write({'quality_job_title': False, 'quality_department_id': False})

            with self.assertRaises(UserError):
                admin_created.write({'quality_job_title': 'Analyste Qualité'})

            self.assertGreaterEqual(mock_emp_create.call_count, 3)

        if existing_rq:
            self.assertEqual(existing_rq.name, 'Nom Personnalisé ERP')


@tagged('post_install', '-at_install', 'neurotech_quality')
class TestNeurotechQualityAssetsAndContent(HttpCase):

    def test_01_backend_assets_and_investigation_line_pdf_content(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', debug_assets=False)
        self.assertTrue(any(asset.url.endswith('/neurotech_quality/static/src/js/investigation_binary_field.js') for asset in bundle.javascripts))
        self.assertTrue(any(asset.url.endswith('/neurotech_quality/static/src/js/chatter_attachment_guard.js') for asset in bundle.javascripts))
        qweb_parts = bundle.xml()
        nt_xml_elements = [
            etree.tostring(tpl[0], encoding='unicode')
            for part in qweb_parts
            for tpl in part.get('templates', [])
            if tpl[1] == '/neurotech_quality/static/src/xml/investigation_binary_field.xml'
        ]
        self.assertTrue(nt_xml_elements)
        joined_templates = '\n'.join(nt_xml_elements)
        self.assertIn('neurotech_quality.InvestigationBinaryField', joined_templates)
        self.assertIn('onFileConsult', joined_templates)

        Users = self.env['res.users'].with_context(no_reset_password=True)
        group_user = self.env.ref('neurotech_quality.group_quality_user')
        group_internal = self.env.ref('base.group_user')
        decl = Users.create({
            'name': 'Decl HTTP Test',
            'login': 'test_http_decl',
            'password': 'test_http_password',
            'email': 'http.decl@neurotech.sn',
            'groups_id': [(6, 0, [group_internal.id, group_user.id])],
        })
        pilot = Users.create({
            'name': 'Pilot HTTP Test',
            'login': 'test_http_pilot',
            'password': 'test_http_password',
            'email': 'http.pilot@neurotech.sn',
            'groups_id': [(6, 0, [group_internal.id, group_user.id])],
        })
        other = Users.create({
            'name': 'Other HTTP Test',
            'login': 'test_http_other',
            'password': 'test_http_password',
            'email': 'http.other@neurotech.sn',
            'groups_id': [(6, 0, [group_internal.id, group_user.id])],
        })
        emp_decl = self.env['hr.employee'].create({
            'name': 'Decl HTTP Test',
            'user_id': decl.id,
        })
        process = self.env['quality.process'].create({
            'name': 'Process HTTP Test',
            'code': 'HTT-01',
            'process_type': 'realization',
            'pilot_id': pilot.id,
        })
        nc = self.env['quality.nc'].with_user(decl).create({
            'title': 'NC HTTP Test',
            'process_id': process.id,
            'description': '<p>Test HTTP</p>',
            'x_detected_by_employee_id': emp_decl.id,
        })
        nc.action_submit()
        nc.sudo().write({'severity': 'minor'})
        nc.with_context(_quality_workflow_transition=True).sudo().write({'state': 'in_investigation'})
        line = self.env['quality.nc.investigation.line'].with_user(pilot).create({
            'nc_id': nc.id,
            'description': 'Document PDF à consulter',
            'attachment_file': base64.b64encode(b'%PDF-1.4 Test PDF Consultation'),
            'attachment_filename': 'Bon_livraison_test.pdf',
        })

        self.authenticate('test_http_decl', 'test_http_password')
        resp_inline = self.url_open(
            f'/web/content?model=quality.nc.investigation.line&id={line.id}'
            f'&field=attachment_file&filename_field=attachment_filename'
        )
        self.assertEqual(resp_inline.status_code, 200)
        self.assertIn('application/pdf', resp_inline.headers.get('Content-Type', ''))
        self.assertIn('Bon_livraison_test.pdf', resp_inline.headers.get('Content-Disposition', ''))
        self.assertIn('inline', resp_inline.headers.get('Content-Disposition', ''))

        self.authenticate('test_http_other', 'test_http_password')
        resp_forbidden = self.url_open(
            f'/web/content?model=quality.nc.investigation.line&id={line.id}'
            f'&field=attachment_file&filename_field=attachment_filename'
        )
        self.assertNotEqual(resp_forbidden.status_code, 200)

        chatter_att = self.env['ir.attachment'].with_user(pilot).create({
            'name': 'Bon_livraison_chatter.pdf',
            'datas': base64.b64encode(b'%PDF-1.4 Chatter Protected File'),
            'res_model': 'quality.nc',
            'res_id': nc.id,
        })
        with self.assertRaises(AccessError):
            chatter_att.with_user(pilot).unlink()
        with self.assertRaises(AccessError):
            chatter_att.with_user(decl).unlink()
        with self.assertRaises(AccessError):
            chatter_att.with_user(pilot).write({'res_model': False, 'res_id': 0})

        self.authenticate('test_http_pilot', 'test_http_password')
        resp_delete = self.url_open(
            '/mail/attachment/delete',
            data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {'attachment_id': chatter_att.id}}),
            headers={'Content-Type': 'application/json'},
        )
        self.assertEqual(resp_delete.status_code, 200)
        payload = json.loads(resp_delete.content.decode('utf-8'))
        self.assertIn('error', payload)
        self.assertTrue(chatter_att.sudo().exists())

        action_rec = self.env['quality.action'].with_user(pilot).create({
            'title': 'Action protection PJ',
            'action_type': 'corrective',
            'origin_type': 'nc',
            'nc_id': nc.id,
            'process_id': process.id,
            'responsible_id': pilot.id,
            'date_deadline': fields.Date.context_today(self.env.user) + timedelta(days=5),
            'origin_description': 'Test protection PJ action',
            'action_proposed': 'Tester immuabilité PJ',
        })
        act_att = self.env['ir.attachment'].with_user(pilot).create({
            'name': 'Preuve_action.pdf',
            'datas': base64.b64encode(b'%PDF-1.4 Action File'),
            'res_model': 'quality.action',
            'res_id': action_rec.id,
        })
        with self.assertRaises(AccessError):
            act_att.with_user(pilot).unlink()

        pending_att = self.env['ir.attachment'].with_user(pilot).create({
            'name': 'brouillon_composer.txt',
            'datas': base64.b64encode(b'Brouillon avant envoi'),
            'res_model': 'mail.compose.message',
            'res_id': 0,
        })
        self.assertTrue(pending_att.with_user(pilot).unlink())

        report_specs = [
            ('neurotech_quality.action_report_quality_nc', nc, 'Fiche_NC_'),
            ('neurotech_quality.action_report_quality_nc_list', nc, 'Liste_NC_DOQC_'),
            ('neurotech_quality.action_report_quality_action', action_rec, 'Fiche_Action_'),
            ('neurotech_quality.action_report_quality_action_list', action_rec, 'Liste_Actions_DOQC_'),
        ]
        for xmlid, rec, expected_prefix in report_specs:
            report = self.env.ref(xmlid)
            evaluated_name = safe_eval(report.print_report_name, {'object': rec, 'time': time})
            self.assertTrue(evaluated_name.startswith(expected_prefix), f"{xmlid}: {evaluated_name}")
            payload = json.dumps([f'/report/pdf/{report.report_name}/{rec.id}', 'qweb-pdf'])
            resp_dl = self.url_open(f'/report/download?data={quote(payload)}')
            self.assertEqual(resp_dl.status_code, 200, f"Échec /report/download pour {xmlid}")
            self.assertIn('application/pdf', resp_dl.headers.get('Content-Type', ''))
            self.assertIn(expected_prefix, resp_dl.headers.get('Content-Disposition', ''))
            resp_html = self.url_open(f'/report/html/{report.report_name}/{rec.id}')
            self.assertEqual(resp_html.status_code, 200, f"Échec rendu QWeb HTML pour {xmlid}")
            self.assertIn(rec.name, resp_html.content.decode('utf-8'))

