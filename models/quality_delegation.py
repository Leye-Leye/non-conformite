# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, ValidationError


class QualityDelegation(models.Model):
    _name = 'quality.delegation'
    _description = 'Délégation de Rôle Qualité'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(string="Référence", compute='_compute_name', store=True)
    delegator_id = fields.Many2one(
        'res.users',
        string="Titulaire (Délégant)",
        required=True,
        default=lambda self: self.env.user,
        tracking=True
    )
    delegate_id = fields.Many2one(
        'res.users',
        string="Remplaçant (Délégué)",
        required=True,
        tracking=True,
        help="Personne qui assurera la prise en charge des tâches et validations qualité durant la période."
    )
    date_start = fields.Date(
        string="Date de début",
        required=True,
        default=fields.Date.context_today,
        tracking=True
    )
    date_end = fields.Date(
        string="Date de fin",
        required=True,
        tracking=True
    )
    reason = fields.Text(string="Motif de la délégation (Congé, Mission, Absence)", required=True)
    state = fields.Selection([
        ('draft', 'Brouillon'),
        ('active', 'Active'),
        ('expired', 'Expirée'),
        ('cancelled', 'Annulée')
    ], string="État", compute='_compute_state', store=True, tracking=True)
    active = fields.Boolean(string="Actif", default=True)
    activation_notified = fields.Boolean(string="Notification d'activation envoyée", default=False, copy=False)
    expiration_notified = fields.Boolean(string="Notification d'expiration envoyée", default=False, copy=False)

    can_edit_delegation = fields.Boolean(compute='_compute_delegation_permissions', store=False)
    can_change_delegator = fields.Boolean(compute='_compute_delegation_permissions', store=False)

    _sql_constraints = [
        ('check_distinct_users', 'CHECK(delegator_id != delegate_id)', "Vous ne pouvez pas vous déléguer à vous-même !")
    ]

    def _is_delegation_admin(self):
        u = self.env.user
        return (
            self.env.su
            or u.has_group('neurotech_quality.group_quality_admin')
            or u.has_group('base.group_system')
            or u.is_effective_quality_manager()
        )

    @api.depends('delegator_id', 'state')
    @api.depends_context('uid')
    def _compute_delegation_permissions(self):
        is_admin = self._is_delegation_admin()
        uid = self.env.user.id
        for rec in self:
            is_owner = (not rec.delegator_id) or (rec.delegator_id.id == uid)
            rec.can_change_delegator = is_admin
            rec.can_edit_delegation = is_admin or is_owner

    @api.depends('delegator_id', 'delegate_id', 'date_start', 'date_end')
    def _compute_name(self):
        for rec in self:
            rec.name = f"Délégation: {rec.delegator_id.name or ''} -> {rec.delegate_id.name or ''}"

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for rec in self:
            if rec.date_start and rec.date_end and rec.date_start > rec.date_end:
                raise ValidationError(_("La date de début ne peut pas être postérieure à la date de fin."))

    @api.depends('date_start', 'date_end', 'active')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.active:
                rec.state = 'cancelled'
            elif rec.date_end and rec.date_end < today:
                rec.state = 'expired'
            elif rec.date_start and rec.date_start <= today <= rec.date_end:
                rec.state = 'active'
            else:
                rec.state = 'draft'

    @api.model_create_multi
    def create(self, vals_list):
        is_admin = self._is_delegation_admin()
        uid = self.env.user.id
        for vals in vals_list:
            if not is_admin:
                if vals.get('delegator_id') and vals['delegator_id'] != uid:
                    raise AccessError(_("Vous ne pouvez créer une délégation que pour votre propre compte."))
                vals['delegator_id'] = uid
        records = super().create(vals_list)
        self.env.registry.clear_cache()
        records._auto_activate_and_transfer()
        return records

    def write(self, vals):
        if not self.env.su and not self._is_delegation_admin():
            uid = self.env.user.id
            if 'delegator_id' in vals and vals['delegator_id'] != uid:
                raise AccessError(_("Vous ne pouvez pas transférer une délégation au nom d'un autre collaborateur."))
            for rec in self:
                if rec.delegator_id.id != uid:
                    raise AccessError(_("Seul le titulaire (ou le RQ / Administrateur) peut modifier cette délégation."))
        res = super().write(vals)
        self.env.registry.clear_cache()
        if any(k in vals for k in ('delegator_id', 'delegate_id', 'date_start', 'date_end', 'active')):
            if 'date_end' in vals or 'date_start' in vals:
                super().write({'expiration_notified': False})
            self._auto_activate_and_transfer()
        return res

    def unlink(self):
        if not self.env.su and not self._is_delegation_admin():
            uid = self.env.user.id
            for rec in self:
                if rec.delegator_id.id != uid:
                    raise AccessError(_("Vous ne pouvez supprimer que vos propres délégations."))
        res = super().unlink()
        self.env.registry.clear_cache()
        return res

    def _auto_activate_and_transfer(self):
        """Active automatiquement le transfert des ToDo Qualité pour les délégations en cours."""
        for rec in self:
            rec._compute_state()
            if rec.state == 'active':
                rec.action_transfer_todo(silent_if_empty=True)
                if not rec.activation_notified:
                    rec.message_post(
                        body=_("Délégation activée : %s assure l'intérim qualité de %s du %s au %s.")
                        % (rec.delegate_id.name, rec.delegator_id.name, rec.date_start, rec.date_end)
                    )
                    rec.sudo().write({'activation_notified': True})

    def action_transfer_todo(self, silent_if_empty=False):
        """Transfère les activités qualité en attente du délégant vers le délégué."""
        for rec in self:
            activities = self.env['mail.activity'].sudo().search([
                ('user_id', '=', rec.delegator_id.id),
                ('res_model', 'in', ('quality.nc', 'quality.action'))
            ])
            if activities:
                # Évite l'envoi de notifications génériques Odoo (« assigned to you ») lors du transfert ToDo
                activities.with_context(mail_activity_quick_update=True).write({'user_id': rec.delegate_id.id})
                rec.message_post(
                    body=_("%s activité(s) / ToDo qualité transférée(s) automatiquement à %s.")
                    % (len(activities), rec.delegate_id.name)
                )
            elif not silent_if_empty:
                rec.message_post(body=_("Aucune activité qualité en attente à transférer."))

    @api.model
    def _cron_process_delegations(self):
        """Met à jour chaque jour l'état des délégations, transfère les ToDo actives et clôture les expirées."""
        all_delegations = self.with_context(active_test=False).search([('active', '=', True)])
        all_delegations._compute_state()
        self.env.registry.clear_cache()

        for rec in all_delegations:
            if rec.state == 'active':
                rec._auto_activate_and_transfer()
            elif rec.state == 'expired' and not rec.expiration_notified:
                rec.message_post(
                    body=_("Délégation expirée au %s : les futures tâches qualité reviennent à %s.")
                    % (rec.date_end, rec.delegator_id.name)
                )
                rec.sudo().write({'expiration_notified': True})
