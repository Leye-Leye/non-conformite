import logging

from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = 'res.users'

    quality_delegation_ids = fields.One2many(
        'quality.delegation',
        'delegator_id',
        string="Délégations Qualité accordées"
    )
    piloted_process_ids = fields.One2many(
        'quality.process',
        'pilot_id',
        string="Processus IQM pilotés"
    )

    quality_department_id = fields.Many2one(
        'hr.department',
        string="Direction / Service",
        compute='_compute_quality_hr_info',
        inverse='_inverse_quality_hr_info',
        store=False,
        help="Direction ou service de rattachement du collaborateur."
    )
    quality_manager_user_id = fields.Many2one(
        'res.users',
        string="Supérieur Hiérarchique (N+1)",
        compute='_compute_quality_hr_info',
        inverse='_inverse_quality_hr_info',
        store=False,
        domain="[('share', '=', False)]",
        help="Responsable N+1 mis en copie automatiquement lors d'un dépassement de délai SLA ou d'un refus de NC."
    )
    quality_job_title = fields.Char(
        string="Fonction / Poste",
        compute='_compute_quality_hr_info',
        inverse='_inverse_quality_hr_info',
        store=False
    )

    role_declarant = fields.Boolean(
        string="Déclarant",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Tout collaborateur qui détecte et enregistre une non-conformité."
    )
    role_rq = fields.Boolean(
        string="Responsable Qualité (RQ)",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Évalue la recevabilité de chaque NC ainsi que sa criticité, pilote le processus global, valide la clôture et l'efficacité des actions."
    )
    role_pilot = fields.Boolean(
        string="Pilote de processus",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Reçoit les NC relatives à son processus, qualifie le besoin d'action curative, pilote l'investigation et l'action corrective."
    )
    role_investigator = fields.Boolean(
        string="Membre d'équipe / Investigateur",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Réalise tout ou une partie de l'investigation sur affectation du pilote de processus."
    )
    role_action_resp = fields.Boolean(
        string="Responsable d'action",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Personne désignée pour réaliser une action curative ou corrective ; doit approuver ou refuser avec motif l'action proposée."
    )
    role_sysadmin = fields.Boolean(
        string="Administrateur système",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Paramètre les référentiels (processus, délais, modèles de courrier), gère les droits d'accès."
    )
    role_direction = fields.Boolean(
        string="Direction (DOQC / DEX / PDG)",
        compute='_compute_quality_roles',
        inverse='_inverse_quality_roles',
        help="Reçoit les alertes immédiates de NC critiques et accède aux tableaux de bord de pilotage."
    )

    def _try_ensure_quality_employee(self, full_name=None, raise_on_error=False):
        """Récupère ou tente de créer la fiche hr.employee sans bloquer un ERP tiers."""
        self.ensure_one()
        Employees = self.env['hr.employee'].sudo()
        emp = Employees.search([('user_id', '=', self.id)], limit=1)
        if emp:
            return emp
        archived_emp = Employees.with_context(active_test=False).search([('user_id', '=', self.id)], limit=1)
        if archived_emp:
            if raise_on_error:
                raise UserError(_(
                    "La fiche employé liée à %s est archivée dans le module Employés."
                ) % (self.name or self.login))
            return self.env['hr.employee']
        if not self.id or not self.active or self.share:
            return self.env['hr.employee']
        try:
            with self.env.cr.savepoint():
                return Employees.create({
                    'name': full_name or self.name or self.login,
                    'work_email': self.email or self.login,
                    'user_id': self.id,
                })
        except Exception as err:
            _logger.warning(
                "Création automatique de la fiche employé ignorée pour %s (ID %s) : %s",
                self.login,
                self.id,
                err,
            )
            if raise_on_error:
                raise UserError(_(
                    "Impossible de créer automatiquement la fiche employé pour %s (%s). "
                    "Veuillez d'abord créer ou compléter sa fiche dans le module Employés."
                ) % (self.name or self.login, err)) from err
            return self.env['hr.employee']

    def _get_or_create_quality_employee(self):
        """Récupère ou crée la fiche hr.employee associée à l'utilisateur."""
        self.ensure_one()
        return self._try_ensure_quality_employee(raise_on_error=True)

    def _compute_quality_hr_info(self):
        Employees = self.env['hr.employee'].sudo()
        for user in self:
            emp = Employees.search([('user_id', '=', user.id)], limit=1) if user.id else False
            user.quality_department_id = emp.department_id if emp else False
            user.quality_manager_user_id = (
                emp.parent_id.user_id
                if (emp and emp.parent_id and emp.parent_id.user_id)
                else False
            )
            user.quality_job_title = emp.job_title if emp else False

    def _inverse_quality_hr_info(self):
        Employees = self.env['hr.employee'].sudo()
        for user in self:
            if not user.id:
                continue
            emp = Employees.search([('user_id', '=', user.id)], limit=1)
            has_hr_values = bool(
                user.quality_department_id
                or user.quality_job_title
                or (user.quality_manager_user_id and user.quality_manager_user_id.id != user.id)
            )
            if not emp and not has_hr_values:
                continue
            if not emp:
                emp = user._try_ensure_quality_employee(raise_on_error=True)
            vals = {
                'department_id': user.quality_department_id.id if user.quality_department_id else False,
                'job_title': user.quality_job_title or False,
            }
            if user.quality_manager_user_id and user.quality_manager_user_id.id != user.id:
                mgr_emp = user.quality_manager_user_id._try_ensure_quality_employee(raise_on_error=True)
                vals['parent_id'] = mgr_emp.id
            else:
                vals['parent_id'] = False
            emp.sudo().write(vals)

    def _get_quality_role_group_map(self):
        return {
            'role_declarant': self.env.ref('neurotech_quality.group_quality_user', raise_if_not_found=False),
            'role_rq': self.env.ref('neurotech_quality.group_quality_manager', raise_if_not_found=False),
            'role_pilot': self.env.ref('neurotech_quality.group_quality_pilot', raise_if_not_found=False),
            'role_investigator': self.env.ref('neurotech_quality.group_quality_investigator', raise_if_not_found=False),
            'role_action_resp': self.env.ref('neurotech_quality.group_quality_action_responsible', raise_if_not_found=False),
            'role_sysadmin': self.env.ref('neurotech_quality.group_quality_admin', raise_if_not_found=False),
            'role_direction': self.env.ref('neurotech_quality.group_quality_direction', raise_if_not_found=False),
        }

    @api.depends('groups_id')
    def _compute_quality_roles(self):
        role_map = self._get_quality_role_group_map()
        for user in self:
            user_group_ids = set(user.sudo().groups_id.ids)
            for field_name, group in role_map.items():
                user[field_name] = bool(group and group.id in user_group_ids)

    def _inverse_quality_roles(self):
        role_map = self._get_quality_role_group_map()
        for user in self:
            commands = []
            current_group_ids = set(user.sudo().groups_id.ids)
            for field_name, group in role_map.items():
                if not group:
                    continue
                desired = bool(user[field_name])
                has_group = group.id in current_group_ids
                if desired and not has_group:
                    commands.append((4, group.id))
                elif not desired and has_group:
                    commands.append((3, group.id))
            if commands:
                user.sudo().write({'groups_id': commands})

    @api.model
    def _get_quality_french_lang(self):
        """Retourne 'fr_FR' si le français est installé et actif dans la base."""
        has_fr = self.env['res.lang'].sudo().search_count([
            ('code', '=', 'fr_FR'),
            ('active', '=', True),
        ])
        return 'fr_FR' if has_fr else False

    @api.model
    def _ensure_quality_system_user(self, login, full_name, default_email, group_ids):
        """Crée ou synchronise un utilisateur DOQC sans écraser une adresse email déjà configurée."""
        Users = self.env['res.users'].sudo().with_context(
            active_test=False,
            no_reset_password=True,
            mail_create_nosubscribe=True,
        )
        fr_lang = self._get_quality_french_lang()
        user = Users.search([('login', '=', login)], limit=1)
        if not user:
            vals = {
                'name': full_name,
                'login': login,
                'email': default_email,
                'password': 'neurotech',
                'groups_id': [(6, 0, group_ids)],
            }
            if fr_lang:
                vals['lang'] = fr_lang
            user = Users.create(vals)
        else:
            if not user.active or user.share:
                return user
            update_vals = {}
            if not user.name:
                update_vals['name'] = full_name
            existing_gids = set(user.groups_id.ids)
            missing_gids = [gid for gid in group_ids if gid not in existing_gids]
            if missing_gids:
                update_vals['groups_id'] = [(4, gid) for gid in missing_gids]
            if not user.email:
                update_vals['email'] = default_email
            if fr_lang and user.lang in (False, 'en_US'):
                update_vals['lang'] = fr_lang
            if update_vals:
                user.write(update_vals)
        user._try_ensure_quality_employee(full_name=full_name, raise_on_error=False)
        return user

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get('from_quality_admin'):
            fr_lang = self._get_quality_french_lang()
            for vals in vals_list:
                if not vals.get('password'):
                    vals['password'] = 'neurotech'
                if not vals.get('email') and vals.get('login'):
                    vals['email'] = vals['login'] if '@' in vals['login'] else f"{vals['login']}@neurotech.sn"
                if fr_lang and not vals.get('lang'):
                    vals['lang'] = fr_lang
        users = super().create(vals_list)
        if self.env.context.get('from_quality_admin'):
            group_user = self.env.ref('neurotech_quality.group_quality_user', raise_if_not_found=False)
            for u in users:
                if group_user and group_user.id not in u.groups_id.ids:
                    u.sudo().write({'groups_id': [(4, group_user.id)]})
                u._try_ensure_quality_employee(raise_on_error=False)
        return users

    def get_manager_user(self):
        """Récupère l'utilisateur N+1 du collaborateur (via hr.employee)."""
        self.ensure_one()
        employee = self.employee_id if hasattr(self, 'employee_id') and self.employee_id else False
        if not employee:
            employee = self.env['hr.employee'].sudo().search([('user_id', '=', self.id)], limit=1)
        if employee and employee.parent_id and employee.parent_id.user_id:
            return employee.parent_id.user_id
        return False

    def get_effective_quality_user(self):
        """Si l'utilisateur est actuellement délégué, retourne le délégué actif, sinon lui-même."""
        self.ensure_one()
        today = fields.Date.context_today(self)
        delegation = self.env['quality.delegation'].sudo().search([
            ('delegator_id', '=', self.id),
            ('active', '=', True),
            ('date_start', '<=', today),
            ('date_end', '>=', today),
        ], limit=1)
        if delegation and delegation.delegate_id:
            return delegation.delegate_id
        return self

    def get_active_delegator_ids(self):
        """Retourne les IDs [self.id + titulaires] pour lesquels l'utilisateur agit aujourd'hui par délégation active."""
        self.ensure_one()
        if not self.id:
            return []
        today = fields.Date.context_today(self)
        delegations = self.env['quality.delegation'].sudo().search([
            ('delegate_id', '=', self.id),
            ('active', '=', True),
            ('date_start', '<=', today),
            ('date_end', '>=', today),
        ])
        return list({self.id, *delegations.mapped('delegator_id').ids})

    def is_effective_quality_manager(self):
        """Retourne True si l'utilisateur est Responsable Qualité (RQ) ou délégué actif d'un RQ."""
        self.ensure_one()
        group_rq = self.env.ref('neurotech_quality.group_quality_manager', raise_if_not_found=False)
        if not group_rq:
            return False
        if group_rq.id in set(self.sudo().groups_id.ids):
            return True
        rq_user_ids = set(group_rq.sudo().users.filtered(lambda u: u.active).ids)
        return bool(set(self.get_active_delegator_ids()) & rq_user_ids)

    @api.model
    def _init_quality_default_groups(self):
        """Attribue automatiquement le profil Déclarant à tous les utilisateurs internes."""
        group_user = self.env.ref('neurotech_quality.group_quality_user', raise_if_not_found=False)
        base_internal = self.env.ref('base.group_user', raise_if_not_found=False)
        if group_user and base_internal:
            missing_users = base_internal.users.filtered(lambda u: u.active and not u.share) - group_user.users
            if missing_users:
                group_user.sudo().write({'users': [(4, uid) for uid in missing_users.ids]})
        group_manager = self.env.ref('neurotech_quality.group_quality_manager', raise_if_not_found=False)
        group_admin = self.env.ref('neurotech_quality.group_quality_admin', raise_if_not_found=False)
        base_system = self.env.ref('base.group_system', raise_if_not_found=False)

        if base_system and group_manager and group_manager in base_system.implied_ids:
            base_system.sudo().write({'implied_ids': [(3, group_manager.id)]})

        fr_lang = self._get_quality_french_lang()
        if fr_lang and base_internal:
            en_users = base_internal.users.filtered(lambda u: u.active and not u.share and u.lang in (False, 'en_US'))
            if en_users:
                en_users.sudo().write({'lang': fr_lang})

        if group_manager:
            rq_grp_ids = [g.id for g in (base_internal, group_user, group_manager) if g]
            self._ensure_quality_system_user(
                'moussoukhoro.sidibe',
                'Moussoukhoro Massoun Sidibe',
                'moussoukhoro.sidibe@neurotech.sn',
                rq_grp_ids,
            )

        if group_admin:
            hr_mgr = self.env.ref('hr.group_hr_manager', raise_if_not_found=False)
            grp_ids = [g.id for g in (base_internal, base_system, hr_mgr, group_user, group_admin) if g]
            self._ensure_quality_system_user(
                'serigne.niang',
                'Serigne Ahmadou Niang',
                'serigne.niang@neurotech.sn',
                grp_ids,
            )
