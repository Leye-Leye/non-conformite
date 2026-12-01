# -*- coding: utf-8 -*-
from markupsafe import escape
from odoo import models, fields, api, modules, _


class QualityNotificationMixin(models.AbstractModel):
    _name = 'quality.notification.mixin'
    _description = 'Helpers partagés pour notifications, ToDo et SLA DOQC'

    def _get_sla_warning_days(self):
        """Retourne le délai d'alerte préventive J-X configuré (défaut : 3 jours)."""
        icp = self.env['ir.config_parameter'].sudo()
        raw_val = icp.get_param('neurotech_quality.sla_warning_days', 3)
        try:
            days = int(raw_val)
        except (TypeError, ValueError):
            days = 3
        return max(days, 1)

    def _get_rq_users(self):
        """Retourne les Responsables Qualité actifs (avec substitution par délégué actif si applicable)."""
        group_rq = self.env.ref('neurotech_quality.group_quality_manager', raise_if_not_found=False)
        if not group_rq:
            return self.env['res.users']
        users = group_rq.sudo().users.filtered(lambda u: u.active and not u.share)
        return self._resolve_effective_users(users)

    def _get_direction_users(self):
        """Retourne les utilisateurs membres du groupe interne Direction."""
        group_dir = self.env.ref('neurotech_quality.group_quality_direction', raise_if_not_found=False)
        if not group_dir:
            return self.env['res.users']
        return group_dir.sudo().users.filtered(lambda u: u.active and not u.share)

    def _get_direction_emails(self):
        """Retourne la liste des emails Direction (paramètre système + groupe Direction)."""
        icp = self.env['ir.config_parameter'].sudo()
        raw_emails = icp.get_param('neurotech_quality.direction_emails', '') or ''
        emails = [e.strip() for e in raw_emails.split(',') if e and e.strip()]
        for u in self._get_direction_users():
            if u.email and u.email.strip():
                emails.append(u.email.strip())
        return self._deduplicate_emails(emails)

    def _resolve_effective_users(self, users):
        """Résout chaque utilisateur via son éventuelle délégation active du jour."""
        result = self.env['res.users']
        if not users:
            return result
        for user in users.filtered(lambda u: u and u.active):
            effective = user.sudo().get_effective_quality_user()
            if effective and effective.active:
                result |= effective
        return result

    @staticmethod
    def _deduplicate_emails(emails):
        """Déduplique une liste d'adresses email tout en conservant l'ordre."""
        seen = set()
        cleaned = []
        for email in emails:
            if not email:
                continue
            for part in str(email).split(','):
                addr = part.strip()
                key = addr.lower()
                if addr and key not in seen:
                    seen.add(key)
                    cleaned.append(addr)
        return cleaned

    def _users_to_emails(self, users):
        """Extrait les emails uniques des utilisateurs (après résolution des délégations)."""
        effective_users = self._resolve_effective_users(users)
        return self._deduplicate_emails([u.email for u in effective_users if u.email])

    def _schedule_quality_todo(self, users, summary, note='', date_deadline=False):
        """Planifie une activité ToDo in-app Odoo pour chaque destinataire effectif sans doublon."""
        effective_users = self._resolve_effective_users(users)
        if not effective_users:
            return self.env['mail.activity']

        todo_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        res_model_id = self.env['ir.model'].sudo()._get_id(self._name)
        deadline = date_deadline or fields.Date.context_today(self)
        created = self.env['mail.activity']

        for rec in self:
            for user in effective_users:
                existing = self.env['mail.activity'].sudo().search([
                    ('res_model', '=', rec._name),
                    ('res_id', '=', rec.id),
                    ('user_id', '=', user.id),
                    ('summary', '=', summary),
                ], limit=1)
                if existing:
                    if date_deadline and existing.date_deadline != date_deadline:
                        existing.date_deadline = date_deadline
                    continue
                vals = {
                    'res_model_id': res_model_id,
                    'res_id': rec.id,
                    'user_id': user.id,
                    'summary': summary,
                    'note': note or '',
                    'date_deadline': deadline,
                }
                if todo_type:
                    vals['activity_type_id'] = todo_type.id
                # Évite l'envoi de l'email standard Odoo (« assigned to you ») en double des gabarits DOQC
                created |= self.env['mail.activity'].with_context(mail_activity_quick_update=True).sudo().create(vals)
        return created

    def _mark_quality_todos_done(self, feedback=None):
        """Clôture les activités ToDo ouvertes liées au dossier lors d'une transition d'étape."""
        activities = self.env['mail.activity'].sudo().search([
            ('res_model', '=', self._name),
            ('res_id', 'in', self.ids),
        ])
        if activities:
            msg = feedback or _("Étape traitée dans le workflow Qualité.")
            activities.action_feedback(feedback=msg)

    def _send_quality_mail(self, template_xmlid, to_users=None, to_emails=None, cc_users=None, cc_emails=None):
        """Envoie un mail depuis un template avec destinataires To/CC dédupliqués et délégués résolus."""
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            return False

        to_list = []
        if to_users:
            to_list.extend(self._users_to_emails(to_users))
        if to_emails:
            to_list.extend(to_emails)
        to_list = self._deduplicate_emails(to_list)

        cc_list = []
        if cc_users:
            cc_list.extend(self._users_to_emails(cc_users))
        if cc_emails:
            cc_list.extend(cc_emails)
        cc_list = [e for e in self._deduplicate_emails(cc_list) if e.lower() not in {x.lower() for x in to_list}]

        if not to_list and cc_list:
            to_list = cc_list
            cc_list = []

        if not to_list:
            return False

        email_values = {'email_to': ', '.join(to_list)}
        if cc_list:
            email_values['email_cc'] = ', '.join(cc_list)
        else:
            email_values['email_cc'] = False

        force_send = not modules.module.current_test
        for rec in self:
            template.sudo().send_mail(
                rec.id,
                force_send=force_send,
                raise_exception=False,
                email_values=email_values,
            )
        return True

    def _bind_orphan_attachments(self, field_name):
        """Rattache les pièces jointes M2M au dossier courant afin d'autoriser leur lecture par les acteurs Qualité."""
        for rec in self:
            orphan_atts = rec.sudo()[field_name].filtered(lambda a: not a.res_model or not a.res_id)
            if orphan_atts:
                orphan_atts.sudo().write({'res_model': rec._name, 'res_id': rec.id})

    @staticmethod
    def _escape_html(text):
        """Échappe un texte brut pour insertion sûre dans du HTML."""
        return str(escape(text or ''))

    @staticmethod
    def _format_date_fr(date_val):
        """Formate une date au format JJ/MM/AAAA pour les courriels."""
        return date_val.strftime('%d/%m/%Y') if date_val else ''

    def _get_record_url(self):
        """Retourne l'URL complète d'accès à la fiche courante dans Odoo."""
        self.ensure_one()
        base_url = (self.get_base_url() or '').rstrip('/')
        return f"{base_url}/web#id={self.id}&model={self._name}&view_type=form"
