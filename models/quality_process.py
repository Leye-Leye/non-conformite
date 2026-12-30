# -*- coding: utf-8 -*-
from odoo import models, fields, api

class QualityProcess(models.Model):
    _name = 'quality.process'
    _description = 'Référentiel des Processus IQM'
    _order = 'code, name'

    name = fields.Char(string="Nom du processus", required=True)
    code = fields.Char(string="Code processus", required=True, copy=False)
    process_type = fields.Selection([
        ('management', 'Management (M)'),
        ('realization', 'Réalisation (R)'),
        ('support', 'Support (S)'),
    ], string="Catégorie IQM", compute='_compute_process_type', store=True, readonly=False, default='realization')
    pilot_id = fields.Many2one(
        'res.users',
        string="Pilote du processus",
        required=False,
        help="Responsable principal du processus, notifié lors de la création d'une NC."
    )
    pilot_status_display = fields.Char(
        string="Pilote désigné",
        compute='_compute_pilot_status_display'
    )
    backup_pilot_id = fields.Many2one(
        'res.users',
        string="Pilote suppléant",
        help="Pilote remplaçant en cas d'absence."
    )
    department_id = fields.Many2one(
        'hr.department',
        string="Direction / Service rattaché"
    )
    description = fields.Text(string="Description et Périmètre")
    active = fields.Boolean(string="Actif", default=True)

    nc_count = fields.Integer(string="Nombre de NC", compute='_compute_counts')
    action_count = fields.Integer(string="Nombre d'Actions", compute='_compute_counts')

    _sql_constraints = [
        ('code_unique', 'unique(code)', "Le code du processus doit être unique !")
    ]

    @api.depends('code')
    def _compute_process_type(self):
        for rec in self:
            code = (rec.code or '').strip().upper()
            if code.startswith('M'):
                rec.process_type = 'management'
            elif code.startswith('S'):
                rec.process_type = 'support'
            else:
                rec.process_type = 'realization'

    @api.depends('pilot_id')
    def _compute_pilot_status_display(self):
        for rec in self:
            rec.pilot_status_display = rec.pilot_id.name if rec.pilot_id else "À compléter"

    def _compute_counts(self):
        for rec in self:
            rec.nc_count = self.env['quality.nc'].search_count([
                ('process_id', '=', rec.id),
                ('is_duplicate', '=', False),
            ])
            rec.action_count = self.env['quality.action'].search_count([('process_id', '=', rec.id)])

    @api.model
    def _init_neurotech_iqm_processes(self):
        """Crée et synchronise les 12 processus officiels IQM NEUROTECH ainsi que leurs Pilotes."""
        Users = self.env['res.users'].sudo()
        group_user = self.env.ref('base.group_user', raise_if_not_found=False)
        group_q_user = self.env.ref('neurotech_quality.group_quality_user', raise_if_not_found=False)
        group_q_pilot = self.env.ref('neurotech_quality.group_quality_pilot', raise_if_not_found=False)

        pilots_data = [
            ('abdoulaye.mbaye', 'Abdoulaye MBAYE', 'abdoulaye.mbaye@neurotech.sn'),
            ('ndeye.mbaye', 'Ndèye Marième MBAYE', 'ndeye.mbaye@neurotech.sn'),
            ('ramatoulaye.mbengue', 'Ramatoulaye MBENGUE', 'ramatoulaye.mbengue@neurotech.sn'),
            ('kambe.sarr', 'Kambé SARR', 'kambe.sarr@neurotech.sn'),
            ('fatou.diouf', 'Fatou DIOUF', 'fatou.diouf@neurotech.sn'),
            ('thierno.niane', 'Thierno Moussa NIANE', 'thierno.niane@neurotech.sn'),
            ('safietou.ndiaye', 'Safiétou NDIAYE', 'safietou.ndiaye@neurotech.sn'),
            ('aminata.diop', 'Aminata DIOP', 'aminata.diop@neurotech.sn'),
            ('mor.diop', 'Mor DIOP', 'mor.diop@neurotech.sn'),
            ('nafissatou.diop', 'Nafissatou Henriette DIOP', 'nafissatou.diop@neurotech.sn'),
        ]

        pilot_map = {}
        group_ids = [g.id for g in (group_user, group_q_user, group_q_pilot) if g]
        for login, full_name, email in pilots_data:
            user = Users._ensure_quality_system_user(login, full_name, email, group_ids)
            pilot_map[login] = user.id

        iqm_processes = [
            ('M1', 'STRATEGIE, PILOTAGE & AMELIORATION', 'management', 'abdoulaye.mbaye',
             'Pilotage stratégique, revue de direction et amélioration continue du SMQ.'),
            ('M2', 'GOUVERNANCE ESG & GRC', 'management', 'abdoulaye.mbaye',
             'Gouvernance d\'entreprise, critères ESG, Gestion des Risques et Conformité (GRC).'),
            ('R1', 'BUSINESS', 'realization', 'ndeye.mbaye',
             'Développement commercial, ingénierie d\'affaires et propositions de valeur.'),
            ('R2', 'OPERATIONS', 'realization', 'ramatoulaye.mbengue',
             'Coordination et exécution globale des opérations techniques.'),
            ('R3', 'REALISATION DES PROJETS INFRASTRUCTURES', 'realization', 'kambe.sarr',
             'Déploiement, intégration et conduite des projets d\'infrastructures réseaux, systèmes et énergies.'),
            ('R5', 'REALISATION PROJETS CONSULTING DIGITAUX', 'realization', 'fatou.diouf',
             'Réalisation des projets de transformation digitale, ERP, développement logiciel et conseil.'),
            ('R7', 'GESTION DES SERVICES RECURRENTS', 'realization', 'thierno.niane',
             'Services managés, contrat de support, maintenance préventive et curative.'),
            ('R8', 'RELATION CLIENTS', 'realization', 'safietou.ndiaye',
             'Écoute client, suivi de la satisfaction, traitement des réclamations et fidélisation.'),
            ('S1', 'CULTURE & TALENTS', 'support', 'aminata.diop',
             'Gestion du capital humain, recrutement, formation, compétences et culture d\'entreprise.'),
            ('S2', 'GESTION FINANCIERE & COMPTABLE', 'support', 'mor.diop',
             'Gestion financière, comptabilité générale et analytique, trésorerie et facturation.'),
            ('S4', 'MOYENS GENERAUX', 'support', 'nafissatou.diop',
             'Achats internes, logistique, gestion du parc automobile, locaux et moyens généraux.'),
        ]

        Process = self.sudo()
        for code, name, ptype, pilot_login, desc in iqm_processes:
            proc = Process.with_context(active_test=False).search([('code', '=', code)], limit=1)
            default_pilot_id = pilot_map.get(pilot_login, False) if pilot_login else False
            if proc:
                update_vals = {}
                if not proc.pilot_id and default_pilot_id:
                    update_vals['pilot_id'] = default_pilot_id
                if not proc.description and desc:
                    update_vals['description'] = desc
                if update_vals:
                    proc.write(update_vals)
            else:
                Process.create({
                    'name': name,
                    'code': code,
                    'process_type': ptype,
                    'pilot_id': default_pilot_id,
                    'description': desc,
                    'active': True,
                })

        old_procs = Process.search([('code', '=like', 'PR-%')])
        if old_procs:
            s4_proc = Process.search([('code', '=', 'S4')], limit=1)
            if s4_proc:
                self.env['quality.action'].sudo().search([('process_id', 'in', old_procs.ids)]).write({'process_id': s4_proc.id})
                self.env['quality.nc'].sudo().search([('process_id', 'in', old_procs.ids)]).write({'process_id': s4_proc.id})
            old_procs.write({'active': False})

    def _sync_pilot_security_group(self):
        """Rattache automatiquement tout pilote ou suppléant désigné au rôle 'Pilote de processus'."""
        pilot_group = self.env.ref('neurotech_quality.group_quality_pilot', raise_if_not_found=False)
        user_group = self.env.ref('neurotech_quality.group_quality_user', raise_if_not_found=False)
        if not pilot_group:
            return
        users_to_add = (self.mapped('pilot_id') | self.mapped('backup_pilot_id')).filtered(lambda u: u.active and not u.share)
        missing_pilots = users_to_add - pilot_group.users
        if missing_pilots:
            pilot_group.sudo().write({'users': [(4, uid) for uid in missing_pilots.ids]})
        if user_group:
            missing_users = users_to_add - user_group.users
            if missing_users:
                user_group.sudo().write({'users': [(4, uid) for uid in missing_users.ids]})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._sync_pilot_security_group()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'pilot_id' in vals or 'backup_pilot_id' in vals:
            self._sync_pilot_security_group()
        return res

    def name_get(self):
        result = []
        for rec in self:
            name = f"[{rec.code}] {rec.name}" if rec.code else rec.name
            result.append((rec.id, name))
        return result

    @api.depends('code', 'name')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f"[{rec.code}] {rec.name}" if rec.code else rec.name

    def action_view_nc(self):
        self.ensure_one()
        return {
            'name': f"Non-Conformités - {self.display_name}",
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc',
            'view_mode': 'list,form,kanban,pivot,graph',
            'domain': [('process_id', '=', self.id)],
            'context': {'default_process_id': self.id},
        }

    def action_view_actions(self):
        self.ensure_one()
        return {
            'name': f"Actions - {self.display_name}",
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action',
            'view_mode': 'list,form,kanban,pivot,graph',
            'domain': [('process_id', '=', self.id)],
            'context': {'default_process_id': self.id},
        }

