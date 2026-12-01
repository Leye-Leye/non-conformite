# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError


class QualityActionOrigin(models.Model):
    _name = 'quality.action.origin'
    _description = "Source d'Origine d'Action Qualité"
    _order = 'sequence, name'

    name = fields.Char(string="Source d'origine", required=True)
    code = fields.Char(string="Code technique", required=True, copy=False)
    sequence = fields.Integer(string="Séquence", default=10)
    active = fields.Boolean(string="Actif", default=True)

    _sql_constraints = [
        ('code_unique', 'unique(code)', "Le code d'origine doit être unique !")
    ]


class QualityAction(models.Model):
    _name = 'quality.action'
    _description = 'Action Qualité (Curative, Corrective, Préventive, Amélioration)'
    _inherit = ['quality.notification.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string="ID Action",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('Nouveau'),
        tracking=True
    )
    title = fields.Char(string="Intitulé de l'action", required=True, tracking=True)

    # Typologie & Origine
    action_type = fields.Selection([
        ('curative', 'Curative (Immédiate)'),
        ('corrective', 'Corrective (Causes racines)'),
        ('preventive', 'Préventive'),
        ('improvement', 'Amélioration continue'),
    ], string="Typologie d'action", required=True, tracking=True, default='corrective')

    origin_type = fields.Selection([
        ('nc', 'Non-Conformité'),
        ('internal_audit', 'Audit interne'),
        ('external_audit', 'Audit externe'),
        ('management_review', 'Revue de Direction'),
        ('risk_analysis', 'Analyse des Risques et Opportunités'),
        ('improvement_proposal', 'Proposition d’amélioration continue'),
    ], string="Origine principale", required=True, tracking=True, default='nc')

    additional_origin_ids = fields.Many2many(
        'quality.action.origin',
        'quality_action_origin_rel',
        'action_id',
        'origin_id',
        string="Sources d'origine multiples",
        tracking=True,
        help="Permet d'associer une action à plusieurs sources d'origine simultanément (CdC IV.1)."
    )

    # Mentions spécifiques d'origine
    nc_id = fields.Many2one(
        'quality.nc',
        string="Référence NC principale",
        domain="[('state', 'not in', ('closed', 'rejected', 'cancel'))]",
        tracking=True,
        ondelete='cascade'
    )
    additional_nc_ids = fields.Many2many(
        'quality.nc',
        'quality_action_additional_nc_rel',
        'action_id',
        'nc_id',
        string="Autres NC liées",
        domain="[('state', 'not in', ('closed', 'rejected', 'cancel'))]",
        tracking=True,
        help="Permet de lier une action transverse à plusieurs Non-Conformités disponibles."
    )
    audit_internal_ref = fields.Char(string="Référence audit interne", tracking=True)
    audit_external_org = fields.Char(string="Organisme d'audit externe", tracking=True)
    audit_external_year = fields.Char(string="Année de l'audit externe", tracking=True)
    management_review_year = fields.Char(string="Année de la revue de direction", tracking=True)

    origin_description = fields.Text(
        string="Description du problème / Contexte / Réf. d'origine",
        required=True,
        help="Texte libre détaillé sur le contexte ou référence système d'origine."
    )
    action_proposed = fields.Text(
        string="Action proposée",
        required=True,
        tracking=True,
        help="Description claire et opérationnelle de l'action à mener."
    )

    # Acteurs et Responsabilités
    initiator_id = fields.Many2one(
        'res.users',
        string="Initiateur de l'action",
        default=lambda self: self.env.user,
        required=True,
        readonly=True
    )
    responsible_id = fields.Many2one(
        'res.users',
        string="Pilote / Responsable de l'action",
        required=True,
        tracking=True,
        help="Personne désignée pour réaliser l'action."
    )
    process_id = fields.Many2one(
        'quality.process',
        string="Processus impacté",
        compute='_compute_process_id',
        store=True,
        readonly=False,
        tracking=True,
        help="Processus lié au responsable de l'action ou sélectionné."
    )

    # Dates et Échéances
    date_create = fields.Date(
        string="Date de création",
        required=True,
        default=fields.Date.context_today,
        readonly=True
    )
    date_deadline = fields.Date(
        string="Date d'échéance initiale",
        required=True,
        tracking=True,
        help="Date limite de réalisation engagée."
    )
    date_completion = fields.Date(string="Date de réalisation effective", copy=False, tracking=True)
    date_closed = fields.Date(string="Date de clôture RQ", copy=False, tracking=True)

    # Statuts de l'action
    state = fields.Selection([
        ('draft', 'Brouillon'),
        ('waiting_approval', 'En attente d’approbation'),
        ('returned', 'Retournée à l’initiateur'),
        ('waiting_implementation', 'En attente d’implémentation'),
        ('waiting_confirmation', 'En attente de confirmation'),
        ('closed', 'Action clôturée'),
        ('cancel', 'Annulée')
    ], string="Statut de l'action", default='draft', required=True, tracking=True, copy=False)

    refusal_reason = fields.Text(
        string="Motif de contestation / refus",
        tracking=True,
        copy=False,
        help="Motif exprimé par le responsable en cas de contestation de l'échéance ou du contenu."
    )

    # Preuves de réalisation
    proof_attachment_ids = fields.Many2many(
        'ir.attachment',
        'quality_action_attachment_rel',
        'action_id',
        'attachment_id',
        string="Preuves de réalisation",
        help="Documents, PV de test, livrables attestant de la réalisation."
    )
    proof_description = fields.Text(string="Compte-rendu de réalisation")

    # Clôture par le RQ
    rq_confirmation = fields.Selection([
        ('yes', 'Oui - Clôture validée'),
        ('no', 'Non - Rejeté avec motif')
    ], string="Validation Clôture RQ", copy=False, tracking=True)
    rq_rejection_notes = fields.Text(string="Motif de refus clôture RQ", copy=False, tracking=True)

    # Indicateurs SLA
    sla_state = fields.Selection([
        ('ontime', 'Dans les temps'),
        ('warning', 'Échéance proche (J-X)'),
        ('overdue', 'En retard'),
        ('respected', 'Respecté'),
        ('breached', 'Non respecté')
    ], string="Statut SLA Action", compute='_compute_sla_state', store=True, tracking=True)
    sla_warning_sent = fields.Boolean(string="Alerte préventive J-X envoyée", default=False, copy=False)
    last_sla_escalation_date = fields.Date(string="Dernière escalade SLA", copy=False)

    # KPI stockés pour reporting
    is_sla_respected = fields.Integer(string="SLA Action Respecté", compute='_compute_kpi_flags', store=True)
    is_sla_evaluable = fields.Integer(string="SLA Action Évaluable", compute='_compute_kpi_flags', store=True)
    is_closed_action = fields.Integer(string="Action Clôturée", compute='_compute_kpi_flags', store=True)

    # Droits d'édition et d'action UI par rôle et par statut
    can_edit_setup = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_deadline = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_proofs = fields.Boolean(compute='_compute_user_permissions', store=False)

    can_propose_action = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_respond_action = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_complete_action = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_validate_action = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_cancel_action = fields.Boolean(compute='_compute_user_permissions', store=False)

    can_modify_current_phase = fields.Boolean(compute='_compute_user_permissions', store=False)
    forbid_nc_origin_ui = fields.Boolean(compute='_compute_user_permissions', store=False)
    current_actor_hint = fields.Char(compute='_compute_user_permissions', store=False)

    _ACTION_SETUP_FIELDS = frozenset({
        'title', 'action_type', 'origin_type', 'additional_origin_ids',
        'nc_id', 'additional_nc_ids', 'audit_internal_ref', 'audit_external_org',
        'audit_external_year', 'management_review_year', 'origin_description',
        'action_proposed', 'responsible_id', 'process_id',
    })
    _ACTION_DEADLINE_FIELDS = frozenset({'date_deadline'})
    _ACTION_PROOF_FIELDS = frozenset({
        'proof_attachment_ids', 'proof_description', 'message_main_attachment_id',
    })
    _ACTION_SYSTEM_PROTECTED_FIELDS = frozenset({
        'name', 'initiator_id', 'date_create', 'date_completion', 'date_closed',
        'state', 'refusal_reason', 'rq_confirmation', 'rq_rejection_notes',
        'sla_warning_sent', 'last_sla_escalation_date',
    })

    _sql_constraints = [
        ('name_unique', 'unique(name)', "L'identifiant de l'action doit être unique !")
    ]

    @api.depends('nc_id', 'responsible_id')
    def _compute_process_id(self):
        for rec in self:
            if rec.nc_id and rec.nc_id.process_id:
                rec.process_id = rec.nc_id.process_id
            elif not rec.process_id and rec.responsible_id:
                proc = self.env['quality.process'].search([('pilot_id', '=', rec.responsible_id.id)], limit=1)
                if proc:
                    rec.process_id = proc

    @api.depends('date_deadline', 'state', 'date_completion', 'date_closed')
    def _compute_sla_state(self):
        today = fields.Date.context_today(self)
        warning_days = self._get_sla_warning_days()
        for rec in self:
            if not rec.date_deadline or rec.state == 'cancel':
                rec.sla_state = 'ontime'
                continue

            if rec.state == 'closed':
                effective_date = rec.date_closed or rec.date_completion or today
                rec.sla_state = 'respected' if effective_date <= rec.date_deadline else 'breached'
            else:
                delta = (rec.date_deadline - today).days
                if delta < 0:
                    rec.sla_state = 'overdue'
                elif delta <= warning_days:
                    rec.sla_state = 'warning'
                else:
                    rec.sla_state = 'ontime'

    @api.depends('sla_state', 'state')
    def _compute_kpi_flags(self):
        for rec in self:
            rec.is_sla_respected = 1 if rec.sla_state == 'respected' else 0
            rec.is_sla_evaluable = 1 if rec.sla_state in ('respected', 'breached') else 0
            rec.is_closed_action = 1 if rec.state == 'closed' else 0

    def _get_effective_responsible(self):
        self.ensure_one()
        if not self.responsible_id:
            return self.env['res.users']
        return self.responsible_id.sudo().get_effective_quality_user()

    def _get_effective_process_pilot(self):
        self.ensure_one()
        pilot = self.process_id.pilot_id or self.process_id.backup_pilot_id
        if not pilot:
            return self.env['res.users']
        return pilot.sudo().get_effective_quality_user()

    def _get_all_linked_ncs(self):
        self.ensure_one()
        return self.nc_id | self.additional_nc_ids

    def _sync_default_origins(self):
        """Synchronise l'origine principale vers la liste multi-origines si celle-ci est vide."""
        Origin = self.env['quality.action.origin'].sudo()
        for rec in self:
            if rec.origin_type:
                origin_rec = Origin.search([('code', '=', rec.origin_type)], limit=1)
                if origin_rec and origin_rec not in rec.additional_origin_ids:
                    rec.with_context(_quality_workflow_transition=True).write({
                        'additional_origin_ids': [(4, origin_rec.id)],
                    })

    @staticmethod
    def _extract_m2m_linked_ids(commands):
        ids = []
        for cmd in commands or []:
            if isinstance(cmd, (list, tuple)) and cmd:
                op = cmd[0]
                if op == 4 and len(cmd) > 1 and cmd[1]:
                    ids.append(cmd[1])
                elif op == 6 and len(cmd) > 2 and cmd[2]:
                    ids.extend(cmd[2])
        return ids

    def _get_actor_flags(self, delegator_ids=None, is_rq=None):
        self.ensure_one()
        if delegator_ids is None:
            delegator_ids = self.env.user.get_active_delegator_ids()
        if is_rq is None:
            is_rq = self.env.user.is_effective_quality_manager()
        delegator_set = set(delegator_ids)
        is_initiator = bool(
            not self.id
            or (self.initiator_id and self.initiator_id.id in delegator_set)
        )
        is_responsible = bool(self.responsible_id and self.responsible_id.id in delegator_set)
        nc_inv_ids = set()
        if self.nc_id:
            nc_inv_ids.update(self.nc_id.investigator_ids.ids)
        if self.additional_nc_ids:
            nc_inv_ids.update(self.additional_nc_ids.mapped('investigator_ids').ids)
        is_pilot = bool(
            (self.process_id.pilot_id and self.process_id.pilot_id.id in delegator_set)
            or (self.process_id.backup_pilot_id and self.process_id.backup_pilot_id.id in delegator_set)
            or (nc_inv_ids & delegator_set)
        )
        return {
            'is_initiator': is_initiator,
            'is_responsible': is_responsible,
            'is_pilot': is_pilot,
            'is_rq': bool(is_rq),
        }

    @api.depends(
        'state', 'initiator_id', 'responsible_id', 'process_id',
        'process_id.pilot_id', 'process_id.backup_pilot_id',
        'nc_id', 'nc_id.investigator_ids',
        'additional_nc_ids', 'additional_nc_ids.investigator_ids',
        'origin_type',
    )
    @api.depends_context('uid', 'forbid_nc_origin')
    def _compute_user_permissions(self):
        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()
        forbid_nc_ctx = bool(self.env.context.get('forbid_nc_origin'))
        for rec in self:
            st = rec.state or 'draft'
            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            is_init = actors['is_initiator']
            is_resp = actors['is_responsible']
            is_pilot = actors['is_pilot']
            user_is_rq = actors['is_rq']

            can_setup = st in ('draft', 'returned') and (is_init or is_pilot or user_is_rq)
            can_deadline = can_setup or (st in ('waiting_approval', 'waiting_implementation') and user_is_rq)
            can_proofs = st == 'waiting_implementation' and (is_resp or user_is_rq)

            rec.can_edit_setup = can_setup
            rec.can_edit_deadline = can_deadline
            rec.can_edit_proofs = can_proofs

            rec.can_propose_action = can_setup
            rec.can_respond_action = st == 'waiting_approval' and (is_resp or user_is_rq)
            rec.can_complete_action = can_proofs
            rec.can_rq_validate_action = st == 'waiting_confirmation' and user_is_rq
            rec.can_cancel_action = st not in ('closed', 'cancel') and (is_init or is_pilot or user_is_rq)

            rec.can_modify_current_phase = any((
                can_setup, can_deadline, can_proofs,
                rec.can_respond_action, rec.can_rq_validate_action,
            ))
            is_existing_nc_action = bool(rec._origin.id and rec._origin.origin_type == 'nc')
            rec.forbid_nc_origin_ui = bool(forbid_nc_ctx and not is_existing_nc_action)

            if st in ('closed', 'cancel'):
                rec.current_actor_hint = _("Action archivée : toutes les zones sont verrouillées en lecture seule.")
            elif st in ('draft', 'returned'):
                rec.current_actor_hint = _("Initiateur / Pilote de processus / RQ (paramétrage et soumission).")
            elif st == 'waiting_approval':
                rec.current_actor_hint = _("Responsable de l'action (approbation ou contestation motivée).")
            elif st == 'waiting_implementation':
                rec.current_actor_hint = _("Responsable de l'action (dépôt des preuves ; RQ pour ajuster l'échéance).")
            elif st == 'waiting_confirmation':
                rec.current_actor_hint = _("Responsable Qualité (validation formelle de clôture).")
            else:
                rec.current_actor_hint = ""

    def _check_action_field_write_access(self, vals):
        if self.env.su or self.env.context.get('_quality_workflow_transition'):
            return
        written_fields = set(vals.keys())
        protected = written_fields & self._ACTION_SYSTEM_PROTECTED_FIELDS
        if protected:
            raise AccessError(_(
                "Modification directe interdite sur les champs système ou de workflow (%s). "
                "Veuillez utiliser les boutons d'action prévus."
            ) % ', '.join(sorted(protected)))

        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()

        for rec in self:
            if rec.state in ('closed', 'cancel'):
                raise AccessError(_(
                    "L'action '%s' est au statut '%s' et est strictement verrouillée en lecture seule."
                ) % (rec.name, rec.state))

            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            st = rec.state
            can_setup = st in ('draft', 'returned') and (actors['is_initiator'] or actors['is_pilot'] or actors['is_rq'])
            can_deadline = can_setup or (st in ('waiting_approval', 'waiting_implementation') and actors['is_rq'])
            can_proofs = st == 'waiting_implementation' and (actors['is_responsible'] or actors['is_rq'])

            for fname in written_fields:
                if fname in self._ACTION_SETUP_FIELDS:
                    if not can_setup:
                        raise AccessError(_(
                            "Vous n'êtes pas autorisé à modifier les informations de cadrage de l'action '%s' au statut '%s'."
                        ) % (rec.name, st))
                elif fname in self._ACTION_DEADLINE_FIELDS:
                    if not can_deadline:
                        raise AccessError(_(
                            "Vous n'êtes pas autorisé à modifier l'échéance de l'action '%s' au statut '%s'."
                        ) % (rec.name, st))
                elif fname in self._ACTION_PROOF_FIELDS:
                    if not can_proofs:
                        raise AccessError(_(
                            "Seul le Responsable désigné de l'action (ou le RQ) peut déposer les preuves au statut 'En attente d'implémentation'."
                        ))
                elif fname in ('message_follower_ids', 'activity_ids', 'message_ids'):
                    continue
                elif not (can_setup or can_deadline or can_proofs):
                    raise AccessError(_(
                        "Modification non autorisée sur l'action '%s' au statut '%s'."
                    ) % (rec.name, st))

        if 'nc_id' in vals and vals['nc_id']:
            self.env['quality.nc'].browse(vals['nc_id'])._check_can_manage_actions()
        if 'additional_nc_ids' in vals and vals['additional_nc_ids']:
            linked_ids = self._extract_m2m_linked_ids(vals['additional_nc_ids'])
            if linked_ids:
                self.env['quality.nc'].browse(linked_ids)._check_can_manage_actions()

    def _check_can_propose(self):
        if self.env.su:
            return
        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            if rec.state not in ('draft', 'returned') or not (actors['is_initiator'] or actors['is_pilot'] or actors['is_rq']):
                raise AccessError(_(
                    "Seul l'initiateur, le pilote de processus ou le RQ peut soumettre l'action '%s' (statuts Brouillon / Retournée)."
                ) % rec.name)

    def _check_can_respond(self):
        if self.env.su:
            return
        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            if rec.state != 'waiting_approval' or not (actors['is_responsible'] or actors['is_rq']):
                raise AccessError(_(
                    "Seul le Responsable désigné de l'action (ou le RQ) peut approuver ou contester l'action '%s'."
                ) % rec.name)

    def _check_can_complete(self):
        if self.env.su:
            return
        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            if rec.state != 'waiting_implementation' or not (actors['is_responsible'] or actors['is_rq']):
                raise AccessError(_(
                    "Seul le Responsable désigné de l'action (ou le RQ) peut déclarer l'action '%s' réalisée."
                ) % rec.name)

    def _check_can_rq_validate_closure(self):
        if self.env.su:
            return
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            if rec.state != 'waiting_confirmation' or not is_rq:
                raise AccessError(_(
                    "Seul le Responsable Qualité peut valider ou refuser la clôture de l'action '%s'."
                ) % rec.name)

    def _check_can_cancel(self):
        if self.env.su:
            return
        delegator_ids = self.env.user.get_active_delegator_ids()
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            actors = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            if rec.state in ('closed', 'cancel') or not (actors['is_initiator'] or actors['is_pilot'] or actors['is_rq']):
                raise AccessError(_(
                    "Seul l'initiateur, le pilote de processus ou le RQ peut annuler l'action '%s' (si non clôturée)."
                ) % rec.name)

    # ---------------------------------------------------------
    # WORKFLOW ACTIONS
    # ---------------------------------------------------------
    def _check_forbidden_nc_origin(self, vals):
        """Interdit de créer/lier une action sur une NC lorsque ouverte depuis « Mes Actions à Réaliser »."""
        if self.env.su or self.env.context.get('_quality_workflow_transition') or not self.env.context.get('forbid_nc_origin'):
            return
        add_origin_ids = self._extract_m2m_linked_ids(vals.get('additional_origin_ids'))
        has_nc_tag = bool(
            add_origin_ids
            and self.env['quality.action.origin'].sudo().browse(add_origin_ids).filtered(lambda o: o.code == 'nc')
        )
        if (
            vals.get('origin_type') == 'nc'
            or vals.get('nc_id')
            or self._extract_m2m_linked_ids(vals.get('additional_nc_ids'))
            or has_nc_tag
        ):
            raise UserError(_(
                "Depuis « Mes Actions à Réaliser », la création d'une action sur une Non-Conformité n'est pas autorisée. "
                "Veuillez sélectionner une autre origine ou créer l'action directement depuis la fiche NC."
            ))

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('forbid_nc_origin') and res.get('origin_type') == 'nc':
            res['origin_type'] = False
        return res

    @api.onchange('origin_type', 'nc_id', 'additional_nc_ids', 'additional_origin_ids')
    def _onchange_forbid_nc_origin(self):
        if not self.env.context.get('forbid_nc_origin'):
            return
        if self._origin.id and self._origin.origin_type == 'nc':
            return
        nc_tags = self.additional_origin_ids.filtered(lambda o: o.code == 'nc')
        if self.origin_type == 'nc' or self.nc_id or self.additional_nc_ids or nc_tags:
            if self.origin_type == 'nc':
                self.origin_type = False
            self.nc_id = False
            self.additional_nc_ids = [(5, 0, 0)]
            if nc_tags:
                self.additional_origin_ids -= nc_tags
            return {
                'warning': {
                    'title': _("Origine Non-Conformité non autorisée ici"),
                    'message': _(
                        "Depuis « Mes Actions à Réaliser », vous ne pouvez pas créer d'action liée à une Non-Conformité. "
                        "Veuillez choisir une autre origine ou créer l'action depuis la fiche NC."
                    ),
                }
            }

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.context.get('_quality_workflow_transition'):
            delegators = set(self.env.user.get_active_delegator_ids())
            is_rq = self.env.user.is_effective_quality_manager()
            forbidden_create_fields = (
                self._ACTION_PROOF_FIELDS
                | (self._ACTION_SYSTEM_PROTECTED_FIELDS - {'name', 'state', 'initiator_id', 'date_create'})
            )
            for vals in vals_list:
                self._check_forbidden_nc_origin(vals)
                if vals.get('state') and vals.get('state') != 'draft':
                    raise AccessError(_("Une action qualité doit obligatoirement être créée au statut Brouillon."))
                if vals.get('initiator_id') and vals.get('initiator_id') not in delegators and not is_rq:
                    raise AccessError(_("Vous ne pouvez pas créer une action qualité au nom d'un autre initiateur."))
                bad_fields = set(vals.keys()) & forbidden_create_fields
                if bad_fields:
                    raise AccessError(_(
                        "Vous ne pouvez pas renseigner les champs de preuve ou de clôture dès la création (%s)."
                    ) % ', '.join(sorted(bad_fields)))
                if vals.get('nc_id'):
                    self.env['quality.nc'].browse(vals['nc_id'])._check_can_manage_actions()
                if vals.get('additional_nc_ids'):
                    linked_ids = self._extract_m2m_linked_ids(vals['additional_nc_ids'])
                    if linked_ids:
                        self.env['quality.nc'].browse(linked_ids)._check_can_manage_actions()

        for vals in vals_list:
            if vals.get('name', _('Nouveau')) == _('Nouveau'):
                vals['name'] = self.env['ir.sequence'].next_by_code('quality.action.sequence') or _('Nouveau')
            if not vals.get('process_id') and vals.get('nc_id'):
                nc = self.env['quality.nc'].browse(vals['nc_id'])
                if nc.process_id:
                    vals['process_id'] = nc.process_id.id
            if not vals.get('process_id') and vals.get('responsible_id'):
                proc = self.env['quality.process'].search([('pilot_id', '=', vals['responsible_id'])], limit=1)
                if proc:
                    vals['process_id'] = proc.id
            if not vals.get('process_id'):
                first_proc = self.env['quality.process'].search([], limit=1)
                if first_proc:
                    vals['process_id'] = first_proc.id
        records = super(QualityAction, self).create(vals_list)
        records._sync_default_origins()
        records._bind_orphan_attachments('proof_attachment_ids')
        return records

    def write(self, vals):
        self._check_forbidden_nc_origin(vals)
        self._check_action_field_write_access(vals)
        res = super(QualityAction, self).write(vals)
        if 'origin_type' in vals:
            self._sync_default_origins()
        if 'proof_attachment_ids' in vals:
            self._bind_orphan_attachments('proof_attachment_ids')
        if 'date_deadline' in vals and 'sla_warning_sent' not in vals:
            today = fields.Date.context_today(self)
            warning_days = self._get_sla_warning_days()
            to_reset = self.filtered(
                lambda r: r.date_deadline and (r.date_deadline - today).days > warning_days
            )
            if to_reset:
                super(QualityAction, to_reset).write({'sla_warning_sent': False, 'last_sla_escalation_date': False})
        return res

    def unlink(self):
        if not self.env.su:
            is_admin = self.env.user.has_group('neurotech_quality.group_quality_admin')
            is_rq = self.env.user.is_effective_quality_manager()
            if not (is_admin or is_rq):
                raise AccessError(_(
                    "La suppression d'une action qualité est réservée au Responsable Qualité ou à l'Administrateur système."
                ))
        return super(QualityAction, self).unlink()

    def action_propose(self):
        """Soumission de l'action -> passe à 'waiting_approval'."""
        self._check_can_propose()
        resp_group = self.env.ref('neurotech_quality.group_quality_action_responsible', raise_if_not_found=False)
        for rec in self:
            if not rec.title or not rec.action_proposed or not rec.responsible_id or not rec.date_deadline or not rec.process_id:
                raise UserError(_("Veuillez renseigner le titre, l'action proposée, le responsable, le processus et la date d'échéance."))
            if resp_group and rec.responsible_id:
                resp_group.sudo().write({'users': [(4, rec.responsible_id.id)]})
            rec._mark_quality_todos_done(feedback=_("Action proposée au responsable."))
            rec.with_context(_quality_workflow_transition=True).write({
                'state': 'waiting_approval',
                'sla_warning_sent': False,
                'last_sla_escalation_date': False,
            })
            rec.message_post(
                body=_("Action proposée. En attente d'approbation par le responsable désigné : %s") % rec.responsible_id.name
            )
            rec._notify_action_proposed()

    def action_approve(self):
        """Le responsable accepte l'action et s'engage sur l'échéance -> passe à 'waiting_implementation'."""
        self._check_can_respond()
        for rec in self:
            rec._mark_quality_todos_done(feedback=_("Action approuvée par le responsable."))
            rec.with_context(_quality_workflow_transition=True).write({'state': 'waiting_implementation'})
            rec.message_post(
                body=_("Action approuvée et prise en charge par le responsable : %s. Statut : En attente d'implémentation.")
                % self.env.user.name
            )
            rec._notify_action_approved()

    def action_contest(self):
        """Le responsable conteste l'action ou l'échéance -> ouvre le wizard avec motif obligatoire."""
        self.ensure_one()
        self._check_can_respond()
        return {
            'name': _("Contestation de l'action / échéance"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action.refusal.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_id': self.id,
                'default_wizard_type': 'contest'
            }
        }

    def action_mark_completed(self):
        """Le responsable indique avoir réalisé l'action -> saisie des preuves requise -> passe à 'waiting_confirmation'."""
        self._check_can_complete()
        for rec in self:
            if not rec.proof_attachment_ids and not rec.proof_description:
                raise UserError(_("Veuillez fournir des preuves de réalisation (pièces jointes ou compte-rendu textuel détaillé)."))
            rec._mark_quality_todos_done(feedback=_("Action réalisée par le responsable."))
            rec.with_context(_quality_workflow_transition=True).write({
                'state': 'waiting_confirmation',
                'date_completion': fields.Date.context_today(rec),
            })
            rec.message_post(
                body=_("Action marquée comme réalisée par le responsable. En attente de validation/clôture par le Responsable Qualité.")
            )
            rec._notify_action_completed()

    def action_rq_validate_closure(self):
        """Ouvre le wizard pour validation formelle par le RQ (Oui/Non avec motif)."""
        self.ensure_one()
        self._check_can_rq_validate_closure()
        return {
            'name': _("Validation Clôture Action (RQ)"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action.refusal.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_action_id': self.id,
                'default_wizard_type': 'rq_closure'
            }
        }

    def action_cancel(self):
        self._check_can_cancel()
        for rec in self:
            rec._mark_quality_todos_done(feedback=_("Action annulée."))
            rec.with_context(_quality_workflow_transition=True).write({'state': 'cancel'})
            rec.message_post(body=_("Action annulée."))

    def _check_auto_close_linked_ncs(self):
        """Clôture automatiquement les NC en statut 'investigation_closed' si toutes leurs actions sont clôturées (CdC p.5***)."""
        for rec in self:
            for nc in rec._get_all_linked_ncs():
                if nc.state == 'investigation_closed' and nc.action_count > 0 and nc.pending_action_count == 0:
                    nc.action_close_nc()

    # ---------------------------------------------------------
    # HELPERS NOTIFICATIONS & AFFICHAGE GABARITS
    # ---------------------------------------------------------
    def _get_action_type_label(self):
        self.ensure_one()
        return dict(self._fields['action_type'].selection).get(self.action_type, '') or ''

    def _get_origin_summary(self):
        self.ensure_one()
        origin_label = dict(self._fields['origin_type'].selection).get(self.origin_type, '') or ''
        details = []
        if self.origin_type == 'nc':
            ncs = self._get_all_linked_ncs()
            if ncs:
                details.append(', '.join(ncs.mapped('name')))
        elif self.origin_type == 'internal_audit' and self.audit_internal_ref:
            details.append(self.audit_internal_ref)
        elif self.origin_type == 'external_audit':
            ext_parts = [p for p in (self.audit_external_org, self.audit_external_year) if p]
            if ext_parts:
                details.append(' - '.join(ext_parts))
        elif self.origin_type == 'management_review' and self.management_review_year:
            details.append(self.management_review_year)
        summary = origin_label
        if details:
            summary = f"{origin_label} ({', '.join(details)})"
        extra_labels = [
            o.name for o in self.additional_origin_ids
            if o.code and o.code != self.origin_type
        ]
        if extra_labels:
            summary = f"{summary} + {', '.join(extra_labels)}"
        return summary

    # ---------------------------------------------------------
    # NOTIFICATIONS AUTOMATIQUES & TODO IN-APP
    # ---------------------------------------------------------
    def _notify_action_proposed(self):
        rq_users = self._get_rq_users()
        for rec in self:
            resp = rec._get_effective_responsible()
            pilot = rec._get_effective_process_pilot()
            if resp:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_proposed',
                    to_users=resp,
                )
                rec._schedule_quality_todo(
                    resp,
                    summary=_("Approuver ou contester l'action %s") % rec.name,
                    note=_("Action proposée : %s (échéance : %s).") % (rec.title, rec.date_deadline),
                    date_deadline=rec.date_deadline,
                )
            if pilot:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_proposed_pilot',
                    to_users=pilot,
                )
            if rq_users:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_proposed_rq',
                    to_users=rq_users,
                )

    def _notify_action_approved(self):
        rq_users = self._get_rq_users()
        for rec in self:
            pilot = rec._get_effective_process_pilot()
            initiator = rec.initiator_id.sudo().get_effective_quality_user() if rec.initiator_id else self.env['res.users']
            resp = rec._get_effective_responsible()
            targets = initiator | rq_users | pilot
            if targets:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_approved',
                    to_users=targets,
                )
            if resp:
                rec._schedule_quality_todo(
                    resp,
                    summary=_("Exécuter l'action %s") % rec.name,
                    note=_("Fournir les preuves de réalisation avant le %s.") % rec.date_deadline,
                    date_deadline=rec.date_deadline,
                )

    def _notify_action_contested(self):
        rq_users = self._get_rq_users()
        for rec in self:
            pilot = rec._get_effective_process_pilot()
            initiator = rec.initiator_id.sudo().get_effective_quality_user() if rec.initiator_id else self.env['res.users']
            rec._mark_quality_todos_done(feedback=_("Action contestée par le responsable."))
            init_target = initiator or pilot
            if init_target:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_contested',
                    to_users=init_target,
                )
            info_targets = pilot | rq_users
            if info_targets:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_contested_pilot_rq',
                    to_users=info_targets,
                )
            if initiator:
                rec._schedule_quality_todo(
                    initiator,
                    summary=_("Rectifier l'action contestée %s") % rec.name,
                    note=_("Motif de contestation : %s") % (rec.refusal_reason or ''),
                )

    def _notify_action_completed(self):
        rq_users = self._get_rq_users()
        for rec in self:
            pilot = rec._get_effective_process_pilot()
            targets = rq_users or pilot
            if targets:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_completed',
                    to_users=targets,
                )
            if rq_users:
                rec._schedule_quality_todo(
                    rq_users,
                    summary=_("Valider la clôture de l'action %s") % rec.name,
                    note=_("Preuves déposées par %s.") % rec.responsible_id.name,
                )

    def _notify_action_closed(self):
        for rec in self:
            pilot = rec._get_effective_process_pilot()
            resp = rec._get_effective_responsible()
            rec._mark_quality_todos_done(feedback=_("Action clôturée et validée par le RQ."))
            if resp:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_closed',
                    to_users=resp,
                )
            if pilot:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_action_closed_pilot',
                    to_users=pilot,
                )

    # ---------------------------------------------------------
    # CRON SLA & ESCALADE
    # ---------------------------------------------------------
    @api.model
    def _cron_check_action_sla_and_escalate(self):
        """Contrôle quotidien des échéances Actions : recalcul SLA, alerte J-X unique et escalade anti-doublon."""
        self.search([('state', 'not in', ('closed', 'cancel')), ('date_deadline', '!=', False)])._compute_sla_state()
        today = fields.Date.context_today(self)
        warning_days = self._get_sla_warning_days()
        rq_users = self._get_rq_users()
        pending_actions = self.search([('state', 'in', ('waiting_approval', 'waiting_implementation', 'waiting_confirmation'))])

        for act in pending_actions:
            if not act.date_deadline:
                continue
            delta = (act.date_deadline - today).days
            resp = act._get_effective_responsible()
            pilot = act._get_effective_process_pilot()

            # Alerte J-X unique
            if 0 <= delta <= warning_days and not act.sla_warning_sent:
                act.message_post(
                    body=_("RAPPEL ÉCHÉANCE ACTION (J-%s) : L'échéance limite arrive à expiration dans %s jour(s) (%s).")
                    % (warning_days, delta, act.date_deadline)
                )
                if resp:
                    act._send_quality_mail(
                        'neurotech_quality.email_template_action_sla_warning_j3',
                        to_users=resp,
                    )
                if pilot:
                    act._send_quality_mail(
                        'neurotech_quality.email_template_action_sla_warning_j3_pilot',
                        to_users=pilot,
                    )
                act.sudo().write({'sla_warning_sent': True})

            # Dépassement d'échéance et escalade (1er jour + relance hebdomadaire anti-spam)
            elif delta < 0:
                if act.last_sla_escalation_date and (today - act.last_sla_escalation_date).days < 7:
                    continue

                manager = resp.get_manager_user() if resp else False
                msg = _("DÉPASSEMENT D'ÉCHÉANCE ACTION : L'action est en retard de %s jour(s) (échéance : %s).") % (
                    abs(delta), act.date_deadline
                )
                if manager:
                    msg += _(" Escalade transmise au supérieur hiérarchique %s et au RQ.") % manager.name
                act.message_post(body=msg)

                if resp:
                    act._send_quality_mail(
                        'neurotech_quality.email_template_action_sla_overdue',
                        to_users=resp,
                    )
                pilot_rq = pilot | rq_users
                if pilot_rq:
                    act._send_quality_mail(
                        'neurotech_quality.email_template_action_sla_overdue_pilot_rq',
                        to_users=pilot_rq,
                    )
                if manager:
                    act._send_quality_mail(
                        'neurotech_quality.email_template_action_sla_overdue_manager',
                        to_users=manager,
                    )
                act.sudo().write({'last_sla_escalation_date': today})
