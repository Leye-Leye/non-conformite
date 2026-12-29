# -*- coding: utf-8 -*-
import re
import unicodedata
from datetime import timedelta
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError, ValidationError


class QualityCauseCategory(models.Model):
    _name = 'quality.cause.category'
    _description = 'Catégorie de Cause Récurrente'
    _order = 'sequence, name'

    name = fields.Char(string="Catégorie de cause", required=True)
    code = fields.Char(string="Code", copy=False)
    sequence = fields.Integer(string="Séquence", default=10)
    description = fields.Text(string="Description")
    active = fields.Boolean(string="Actif", default=True)

    _sql_constraints = [
        ('name_unique', 'unique(name)', "La catégorie de cause doit être unique !")
    ]


class QualityNCCycle(models.Model):
    _name = 'quality.nc.cycle'
    _description = 'Historique des Cycles de Réouverture NC'
    _order = 'cycle_number desc, id desc'

    nc_id = fields.Many2one('quality.nc', string="Non-Conformité", required=True, ondelete='cascade')
    cycle_number = fields.Integer(string="Cycle n°", required=True, readonly=True)
    reopened_date = fields.Datetime(string="Date de réouverture", default=fields.Datetime.now, readonly=True)
    reopened_by_id = fields.Many2one('res.users', string="Réouvert par", readonly=True)
    target_state = fields.Char(string="Étape de reprise", readonly=True)
    reason = fields.Text(string="Motif de réouverture", required=True, readonly=True)
    previous_closing_date = fields.Date(string="Clôture précédente", readonly=True)
    previous_sla_state = fields.Char(string="Statut SLA du cycle", readonly=True)
    previous_investigation_summary = fields.Text(string="Causes racines du cycle précédent", readonly=True)


class QualityNCInvestigationLine(models.Model):
    _name = 'quality.nc.investigation.line'
    _description = "Ligne du Rapport d'Investigation"
    _order = 'sequence, id'

    nc_id = fields.Many2one(
        'quality.nc',
        string="Non-Conformité",
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(string="Séquence", default=10)
    description = fields.Text(
        string="Description",
        help="Constat, analyse ou élément du rapport d'investigation.",
    )
    user_id = fields.Many2one(
        'res.users',
        string="Nom et Prénom",
        required=True,
        readonly=True,
        default=lambda self: self.env.user,
        domain="[('share', '=', False)]",
        help="Nom et prénom de l'auteur renseignés automatiquement selon l'utilisateur connecté.",
    )
    attachment_file = fields.Binary(
        string="Pièce jointe",
        attachment=True,
        help="Pièce justificative ou fichier joint pour cette ligne (facultatif).",
    )
    attachment_filename = fields.Char(string="Nom du fichier")
    can_edit_line = fields.Boolean(compute='_compute_can_edit_line', store=False)

    @api.depends(
        'user_id', 'nc_id.state', 'nc_id.pilot_id',
        'nc_id.process_id.backup_pilot_id', 'nc_id.investigator_ids',
    )
    @api.depends_context('uid')
    def _compute_can_edit_line(self):
        delegator_ids = set(self.env.user.get_active_delegator_ids())
        is_rq = self.env.user.is_effective_quality_manager()
        for line in self:
            if not line._origin.id:
                line.can_edit_line = True
                continue
            nc = line.nc_id
            if not nc or nc.state != 'in_investigation':
                line.can_edit_line = False
                continue
            roles = nc._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            line.can_edit_line = bool(roles['is_inv_actor'] and line.user_id and line.user_id.id in delegator_ids)

    @api.constrains('description', 'attachment_file', 'user_id', 'nc_id')
    def _check_description_or_attachment(self):
        for line in self:
            has_desc = bool(line.description and line.description.strip())
            if not has_desc and not line.attachment_file:
                raise ValidationError(_(
                    "Chaque ligne du rapport d'investigation doit contenir au moins une description ou une pièce jointe."
                ))

    def _check_investigation_line_access(self, ncs, mode='create'):
        if self.env.su or self.env.context.get('_quality_workflow_transition'):
            return
        delegator_ids = set(self.env.user.get_active_delegator_ids())
        is_rq = self.env.user.is_effective_quality_manager()
        for nc in ncs:
            if not nc:
                continue
            roles = nc._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            if nc.state != 'in_investigation' or not roles['is_inv_actor']:
                raise AccessError(_(
                    "Les lignes du rapport d'investigation de %s ne peuvent être modifiées que par le Pilote, "
                    "les Investigateurs désignés ou le RQ uniquement au statut « En investigation »."
                ) % nc.name)
        if mode in ('write', 'unlink'):
            for line in self:
                if line.user_id.id in delegator_ids:
                    continue
                if mode == 'unlink' and is_rq:
                    continue
                raise AccessError(_(
                    "Chaque contributeur ne peut modifier ou supprimer que ses propres lignes du rapport d'investigation."
                ))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.context.get('_quality_workflow_transition'):
            for vals in vals_list:
                if vals.get('user_id') and vals['user_id'] != self.env.user.id:
                    raise AccessError(_(
                        "Le nom et prénom de l'investigateur est renseigné automatiquement selon votre session et ne peut pas être attribué à un autre utilisateur."
                    ))
                vals['user_id'] = self.env.user.id
        nc_ids = [vals.get('nc_id') for vals in vals_list if vals.get('nc_id')]
        if nc_ids:
            self._check_investigation_line_access(self.env['quality.nc'].browse(nc_ids), mode='create')
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and not self.env.context.get('_quality_workflow_transition'):
            if 'user_id' in vals and any(vals['user_id'] != line.user_id.id for line in self):
                raise AccessError(_(
                    "Le nom et prénom de l'auteur d'une ligne d'investigation ne peut pas être modifié."
                ))
        ncs = self.mapped('nc_id')
        if vals.get('nc_id'):
            ncs |= self.env['quality.nc'].browse(vals['nc_id'])
        self._check_investigation_line_access(ncs, mode='write')
        return super().write(vals)

    def unlink(self):
        self._check_investigation_line_access(self.mapped('nc_id'), mode='unlink')
        return super().unlink()


class QualityNC(models.Model):
    _name = 'quality.nc'
    _description = 'Fiche de Non-Conformité'
    _inherit = ['quality.notification.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string="Référence NC",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('Nouveau'),
        tracking=True
    )
    title = fields.Char(
        string="Titre synthétique",
        required=True,
        tracking=True,
        help="Intitulé synthétique de la non-conformité."
    )
    process_id = fields.Many2one(
        'quality.process',
        string="Processus concerné",
        required=True,
        tracking=True,
        help="Référentiel des processus de l'IQM transmise par la DOQC."
    )
    pilot_id = fields.Many2one(
        'res.users',
        string="Pilote du processus",
        related='process_id.pilot_id',
        store=True,
        readonly=True
    )
    description = fields.Html(
        string="Description complète",
        required=True,
        help="Faits observés, contexte, éléments objectifs."
    )
    date_nc = fields.Date(
        string="Date de la non-conformité",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
        help="Date de survenance de l'anomalie (antérieure ou égale à aujourd'hui)."
    )
    user_id = fields.Many2one(
        'res.users',
        string="Déclarant",
        required=True,
        default=lambda self: self.env.user,
        tracking=True,
        help="Collaborateur qui saisit et déclare la non-conformité dans le système."
    )
    x_detected_by_employee_id = fields.Many2one(
        'hr.employee',
        string="Personne ayant détecté la NC",
        required=False,
        ondelete='restrict',
        compute='_compute_detected_by_employee_id',
        store=True,
        readonly=False,
        tracking=True,
        help="Employé ayant constaté ou détecté la non-conformité (peut être différent du déclarant)."
    )
    department_id = fields.Many2one(
        'hr.department',
        string="Service ou Direction",
        compute='_compute_department_id',
        store=True,
        readonly=False,
        help="Rattachement automatique au service du déclarant."
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'quality_nc_attachment_rel',
        'nc_id',
        'attachment_id',
        string="Pièces jointes et preuves",
        help="Photos, documents probants, comptes-rendus."
    )

    state = fields.Selection([
        ('draft', 'Brouillon'),
        ('submitted', 'Attente évaluation RQ'),
        ('additional_info', 'Complément demandé'),
        ('rejected', 'Refusée'),
        ('in_investigation', 'En investigation'),
        ('investigation_closed', 'Investigation clôturée'),
        ('closed', 'NC clôturée'),
        ('cancel', 'Annulée'),
    ], string="Statut", default='draft', required=True, tracking=True, copy=False)

    severity = fields.Selection([
        ('minor', 'Mineure (SLA: 30 jours)'),
        ('major', 'Majeure (SLA: 15 jours)'),
        ('critical', 'Critique (SLA: 5 jours)'),
    ], string="Criticité / Gravité", tracking=True, copy=False)

    rejection_reason = fields.Text(string="Motif de refus", tracking=True, copy=False)
    additional_info_request = fields.Text(string="Demande de complément (RQ)", tracking=True, copy=False)
    additional_info_response = fields.Text(string="Réponse du déclarant", tracking=True, copy=False)

    is_curative_action_needed = fields.Selection([
        ('yes', 'Oui'),
        ('no', 'Non')
    ], string="Action curative immédiate nécessaire ?", tracking=True, copy=False)
    curative_action_description = fields.Text(
        string="Description de la réaction curative",
        help="Endiguement à chaud réalisé ou préconisé immédiatement par le pilote."
    )

    investigator_ids = fields.Many2many(
        'res.users',
        'quality_nc_investigators_rel',
        'nc_id',
        'user_id',
        string="Membres d'équipe / Investigateurs",
        tracking=True,
        help="Personnes affectées par le pilote (ou par le RQ dès l'évaluation) pour réaliser l'investigation."
    )
    investigation_date_assigned = fields.Date(string="Date d'affectation investigation", copy=False)
    investigation_deadline = fields.Date(
        string="Échéance investigation (SLA)",
        compute='_compute_investigation_deadline',
        store=True,
        readonly=False,
        tracking=True,
        help="Date cible calculée selon la criticité dès affectation."
    )
    sla_days = fields.Integer(string="Délai SLA (jours)", compute='_compute_sla_days', store=True)
    sla_state = fields.Selection([
        ('ontime', 'Dans les temps'),
        ('warning', 'Échéance proche (J-X)'),
        ('overdue', 'En retard (SLA dépassé)'),
        ('respected', 'SLA Respecté'),
        ('breached', 'SLA Non Respecté')
    ], string="Statut SLA", compute='_compute_sla_state', store=True, tracking=True)
    sla_end_date = fields.Date(string="Date de fin de comptage SLA", copy=False)
    sla_warning_sent = fields.Boolean(string="Alerte préventive J-X envoyée", default=False, copy=False)
    last_sla_escalation_date = fields.Date(string="Dernière escalade SLA", copy=False)

    investigation_line_ids = fields.One2many(
        'quality.nc.investigation.line',
        'nc_id',
        string="Rapport d'Investigation",
        copy=True,
    )
    investigation_text = fields.Html(
        string="Rapport d'Investigation (historique)",
        help="Champ historique conservé pour compatibilité ; utilisez le tableau Rapport d'Investigation."
    )
    investigation_attachment_ids = fields.Many2many(
        'ir.attachment',
        'quality_nc_investigation_attachment_rel',
        'nc_id',
        'attachment_id',
        string="Pièce(s) jointe(s) du rapport d'investigation (historique)",
        help="Champ historique conservé pour compatibilité."
    )
    cause_analysis_method = fields.Selection([
        ('5why', '5 Pourquoi'),
        ('ishikawa', 'Ishikawa (5M)'),
        ('other', 'Autre méthode'),
    ], string="Méthode d'analyse causale", tracking=True)
    cause_analysis_details = fields.Text(string="Description cause")

    cause_identified = fields.Boolean(string="Cause identifiée", tracking=True)
    cause_5m = fields.Selection([
        ('matieres', 'Matières'),
        ('materiel', 'Matériel'),
        ('methode', 'Méthode'),
        ('milieu', 'Milieu'),
        ('main_doeuvre', "Main-d'œuvre"),
    ], string="Catégorie 5M", tracking=True, help="Classification selon la méthode des 5M (Matières, Matériel, Méthode, Milieu, Main-d'œuvre).")
    root_causes = fields.Text(
        string="Description des causes racines",
        tracking=True,
        help="Description précise des causes racines établies lors de l'analyse."
    )
    is_corrective_action_needed = fields.Selection([
        ('yes', 'Oui'),
        ('no', 'Non')
    ], string="Action corrective (AC) nécessaire ?", tracking=True, copy=False)

    is_investigation_done = fields.Boolean(
        string="Investigation réalisée + Cause identifiée",
        compute='_compute_is_investigation_done',
        store=True,
        tracking=True
    )
    investigation_done_date = fields.Date(string="Date de réalisation investigation", copy=False)

    rq_close_investigation_approval = fields.Selection([
        ('yes', 'Oui - Clôturer investigation'),
        ('no', 'Non - Complément requis')
    ], string="Approbation clôture investigation (RQ)", copy=False, tracking=True)
    rq_investigation_rejection_reason = fields.Text(string="Justification retour investigation", copy=False)

    action_ids = fields.One2many('quality.action', 'nc_id', string="Actions Curatives et Correctives")
    additional_action_ids = fields.Many2many(
        'quality.action',
        'quality_action_additional_nc_rel',
        'nc_id',
        'action_id',
        string="Actions transverses rattachées"
    )
    action_responsible_ids = fields.Many2many(
        'res.users',
        'quality_nc_action_responsible_rel',
        'nc_id',
        'user_id',
        string="Responsables d'actions liées",
        compute='_compute_action_responsible_ids',
        store=True,
    )
    action_count = fields.Integer(string="Nb Actions", compute='_compute_action_counts')
    pending_action_count = fields.Integer(string="Actions en cours", compute='_compute_action_counts')
    closed_action_count = fields.Integer(string="Actions clôturées", compute='_compute_action_counts')

    closing_date = fields.Date(string="Date de clôture finale", copy=False, tracking=True)
    reopen_count = fields.Integer(string="Nombre de réouvertures", default=0, copy=False)
    reopen_reason = fields.Text(string="Dernier motif de réouverture", copy=False, tracking=True)
    cancel_reason = fields.Text(string="Motif d'annulation", copy=False, tracking=True)
    cycle_ids = fields.One2many('quality.nc.cycle', 'nc_id', string="Historique des cycles de réouverture", readonly=True)

    duplicate_of_id = fields.Many2one(
        'quality.nc',
        string="Doublon de la NC",
        tracking=True,
        copy=False,
        ondelete='restrict',
        help="Fiche de non-conformité principale dont celle-ci constitue un doublon.",
    )
    duplicate_of_ref = fields.Char(
        string="Référence NC principale",
        compute='_compute_duplicate_fields',
        store=True,
        copy=False,
    )
    is_duplicate = fields.Boolean(
        string="Est un doublon",
        compute='_compute_duplicate_fields',
        store=True,
        index=True,
        copy=False,
        help="Exclut automatiquement cette fiche doublon des indicateurs KPI et statistiques.",
    )
    duplicate_child_ids = fields.One2many(
        'quality.nc',
        'duplicate_of_id',
        string="Doublons rattachés",
        readonly=True,
    )
    duplicate_count = fields.Integer(
        string="Nb doublons",
        compute='_compute_duplicate_count',
    )
    potential_duplicate_warning = fields.Text(
        string="Alerte doublon potentiel",
        compute='_compute_potential_duplicate_warning',
        store=False,
    )
    similar_nc_ids = fields.Many2many(
        'quality.nc',
        string="Fiches potentiellement similaires",
        compute='_compute_potential_duplicate_warning',
        store=False,
    )

    is_sla_respected = fields.Integer(string="SLA Inv. Respecté", compute='_compute_kpi_flags', store=True)
    is_sla_evaluable = fields.Integer(string="SLA Inv. Clôturé", compute='_compute_kpi_flags', store=True)
    is_first_pass_closed = fields.Integer(string="Clôturée 1er coup", compute='_compute_kpi_flags', store=True)
    is_closed_nc = fields.Integer(string="NC Clôturée", compute='_compute_kpi_flags', store=True)

    can_edit_declaration = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_department = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_scope = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_declarant_user = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_severity = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_attachments = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_reply_additional_info = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_curative = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_assign_investigators = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_deadline = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_edit_investigation = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_manage_actions = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_create_curative_action = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_create_corrective_action = fields.Boolean(compute='_compute_user_permissions', store=False)

    can_submit_nc = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_submit_additional_info = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_evaluate = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_mark_duplicate = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_assign_investigation_btn = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_complete_investigation_btn = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_close_investigation = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_return_investigation = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_close_nc = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_rq_reopen_nc = fields.Boolean(compute='_compute_user_permissions', store=False)
    can_cancel_nc = fields.Boolean(compute='_compute_user_permissions', store=False)

    can_modify_current_phase = fields.Boolean(compute='_compute_user_permissions', store=False)
    current_actor_hint = fields.Char(compute='_compute_user_permissions', store=False)

    _sql_constraints = [
        ('name_unique', 'unique(name)', "La référence de la non-conformité doit être unique !")
    ]

    _SIMILARITY_STOPWORDS = frozenset({
        'les', 'des', 'une', 'dans', 'pour', 'avec', 'sur', 'par', 'que', 'qui',
        'est', 'pas', 'non', 'sans', 'sous', 'vers', 'chez', 'aux', 'son', 'ses',
        'cette', 'cet', 'ces', 'tout', 'tous', 'toute', 'toutes', 'plus', 'tres',
        'afin', 'suite', 'lors', 'entre', 'dont', 'mais', 'donc', 'elle', 'ils',
        'elles', 'nous', 'vous', 'leur', 'leurs', 'meme', 'etre', 'avoir', 'fait',
        'fiche', 'conformite',
    })

    @staticmethod
    def _extract_similarity_tokens(text):
        """Normalise un texte et extrait ses mots-clés significatifs hors mots vides."""
        if not text:
            return set()
        normalized = unicodedata.normalize('NFD', text.lower())
        ascii_text = ''.join(ch for ch in normalized if unicodedata.category(ch) != 'Mn')
        words = re.findall(r'[a-z0-9]{3,}', ascii_text)
        return {w for w in words if w not in QualityNC._SIMILARITY_STOPWORDS}

    @api.depends('duplicate_of_id', 'duplicate_of_id.name')
    def _compute_duplicate_fields(self):
        for rec in self:
            master = rec.sudo().duplicate_of_id
            rec.is_duplicate = bool(master)
            rec.duplicate_of_ref = master.name if master else False

    @api.depends('duplicate_child_ids')
    def _compute_duplicate_count(self):
        for rec in self:
            rec.duplicate_count = len(rec.sudo().duplicate_child_ids)

    def _find_similar_nc_candidates(self, limit=5):
        """Recherche en sudo() les fiches récentes potentiellement redondantes sur le même processus."""
        self.ensure_one()
        if not self.process_id or not self.title:
            return self.env['quality.nc']
        query_tokens = self._extract_similarity_tokens(self.title)
        if not query_tokens:
            return self.env['quality.nc']

        ref_date = self.date_nc or fields.Date.context_today(self)
        date_min = ref_date - timedelta(days=30)
        date_max = ref_date + timedelta(days=30)

        exclude_id = self._origin.id if isinstance(self._origin.id, int) else (self.id if isinstance(self.id, int) else False)
        domain = [
            ('process_id', '=', self.process_id.id),
            ('state', 'not in', ('draft', 'rejected', 'cancel')),
            ('is_duplicate', '=', False),
            ('date_nc', '>=', date_min),
            ('date_nc', '<=', date_max),
        ]
        if exclude_id:
            domain.append(('id', '!=', exclude_id))

        candidates = self.env['quality.nc'].sudo().search(domain, order='date_nc desc, id desc', limit=100)
        scored = []
        for cand in candidates:
            cand_tokens = self._extract_similarity_tokens(cand.title)
            if not cand_tokens:
                continue
            shared = query_tokens & cand_tokens
            if not shared:
                continue
            union_size = len(query_tokens | cand_tokens) or 1
            jaccard = len(shared) / union_size
            is_match = len(shared) >= 2 or (len(shared) == 1 and min(len(query_tokens), len(cand_tokens)) <= 2 and jaccard >= 0.34)
            if not is_match:
                continue
            day_diff = abs((ref_date - (cand.date_nc or ref_date)).days)
            scored.append((len(shared), jaccard, -day_diff, cand.id))

        scored.sort(reverse=True)
        return self.env['quality.nc'].sudo().browse([item[3] for item in scored[:limit]])

    @api.depends('title', 'process_id', 'date_nc', 'state', 'is_duplicate')
    def _compute_potential_duplicate_warning(self):
        state_labels = dict(self._fields['state'].selection)
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            if rec.is_duplicate or (rec.state or 'draft') not in ('draft', 'additional_info', 'submitted'):
                rec.potential_duplicate_warning = False
                rec.similar_nc_ids = [(5, 0, 0)]
                continue
            matches = rec._find_similar_nc_candidates(limit=5)
            if not matches:
                rec.potential_duplicate_warning = False
                rec.similar_nc_ids = [(5, 0, 0)]
                continue
            summary_items = []
            for m in matches:
                summary_items.append(
                    _("%s (du %s — %s)") % (
                        m.name,
                        rec._format_date_fr(m.date_nc),
                        state_labels.get(m.state, m.state),
                    )
                )
            refs_summary = ", ".join(summary_items)
            if is_rq:
                rec.similar_nc_ids = [(6, 0, matches.ids)]
                rec.potential_duplicate_warning = _(
                    "%d fiche(s) potentiellement similaire(s) sur ce processus : %s. "
                    "Vérifiez s'il s'agit d'un doublon à classer avant validation."
                ) % (len(matches), refs_summary)
            else:
                rec.similar_nc_ids = [(5, 0, 0)]
                rec.potential_duplicate_warning = _(
                    "%d fiche(s) potentiellement similaire(s) existe(nt) déjà sur ce processus (30 derniers jours) : %s. "
                    "S'il s'agit du même incident, évitez un doublon (annulez ce brouillon ou signalez-le). "
                    "S'il s'agit d'une nouvelle occurrence (récurrence), vous pouvez poursuivre votre déclaration."
                ) % (len(matches), refs_summary)

    @api.onchange('title', 'process_id', 'date_nc')
    def _onchange_check_potential_duplicates(self):
        self._compute_potential_duplicate_warning()

    @api.constrains('duplicate_of_id')
    def _check_duplicate_of_id(self):
        for rec in self:
            master = rec.sudo().duplicate_of_id
            if not master:
                continue
            if master.id == rec.id:
                raise ValidationError(_("Une fiche de non-conformité ne peut pas être marquée comme doublon d'elle-même."))
            if master.duplicate_of_id:
                raise ValidationError(_("Impossible de chaîner un doublon sur une autre fiche déjà classée comme doublon (%s).") % master.name)
            if master.state in ('draft', 'rejected', 'cancel'):
                raise ValidationError(_("La fiche principale (%s) doit être une non-conformité active ou clôturée.") % master.name)
            active_actions = rec._get_all_linked_actions().filtered(lambda a: a.state != 'cancel')
            if active_actions:
                raise ValidationError(_(
                    "Impossible de classer %s en doublon tant qu'elle comporte des actions actives (%s)."
                ) % (rec.name, ", ".join(active_actions.mapped('name'))))

    @api.constrains('date_nc')
    def _check_date_nc(self):
        for rec in self:
            if rec.date_nc and rec.date_nc > fields.Date.context_today(rec):
                raise ValidationError(_("La date de la non-conformité ne peut pas être postérieure à la date du jour."))

    @api.depends('user_id')
    def _compute_detected_by_employee_id(self):
        Employees = self.env['hr.employee'].sudo()
        for rec in self:
            if not rec.x_detected_by_employee_id and rec.user_id:
                emp = Employees.search([('user_id', '=', rec.user_id.id)], limit=1)
                rec.x_detected_by_employee_id = emp.id if emp else False

    @api.model
    def _get_prefilled_department_for(self, user_id, detected_employee_id=False):
        """Retourne le département issu de la fiche employé du déclarant (ou du détecteur)."""
        Employees = self.env['hr.employee'].sudo()
        if user_id:
            employee = Employees.search([('user_id', '=', user_id)], limit=1)
            if employee and employee.department_id:
                return employee.department_id
        if detected_employee_id:
            det_emp = Employees.browse(detected_employee_id)
            if det_emp.exists() and det_emp.department_id:
                return det_emp.department_id
        return self.env['hr.department']

    @api.depends('user_id')
    def _compute_department_id(self):
        for rec in self:
            rec.department_id = self._get_prefilled_department_for(
                rec.user_id.id if rec.user_id else False,
                rec.x_detected_by_employee_id.id if rec.x_detected_by_employee_id else False,
            ).id or False

    @api.onchange('user_id')
    def _onchange_user_id_hr_info(self):
        Employees = self.env['hr.employee'].sudo()
        for rec in self:
            employee = Employees.search([('user_id', '=', rec.user_id.id)], limit=1) if rec.user_id else False
            rec.x_detected_by_employee_id = employee.id if employee else False
            rec.department_id = employee.department_id.id if (employee and employee.department_id) else False

    @api.onchange('x_detected_by_employee_id')
    def _onchange_detected_by_employee_department(self):
        Employees = self.env['hr.employee'].sudo()
        for rec in self:
            decl_emp = Employees.search([('user_id', '=', rec.user_id.id)], limit=1) if rec.user_id else False
            if decl_emp and decl_emp.department_id:
                continue
            if rec.x_detected_by_employee_id and rec.x_detected_by_employee_id.department_id:
                rec.department_id = rec.x_detected_by_employee_id.department_id

    @api.depends('severity')
    def _compute_sla_days(self):
        icp = self.env['ir.config_parameter'].sudo()
        crit_days = int(icp.get_param('neurotech_quality.sla_critical_days', 5))
        maj_days = int(icp.get_param('neurotech_quality.sla_major_days', 15))
        min_days = int(icp.get_param('neurotech_quality.sla_minor_days', 30))
        for rec in self:
            if rec.severity == 'critical':
                rec.sla_days = crit_days
            elif rec.severity == 'major':
                rec.sla_days = maj_days
            elif rec.severity == 'minor':
                rec.sla_days = min_days
            else:
                rec.sla_days = 0

    @api.depends('investigation_date_assigned', 'severity', 'sla_days')
    def _compute_investigation_deadline(self):
        for rec in self:
            days = rec.sla_days or (5 if rec.severity == 'critical' else (15 if rec.severity == 'major' else 30))
            if rec.investigation_date_assigned and rec.severity:
                rec.investigation_deadline = rec.investigation_date_assigned + timedelta(days=days)
            elif not rec.investigation_deadline and rec.severity and rec.create_date:
                base_date = rec.create_date.date()
                rec.investigation_deadline = base_date + timedelta(days=days)

    def _has_investigation_report(self):
        """Retourne True si la NC comporte au moins une ligne de rapport renseignée."""
        self.ensure_one()
        return any(
            (line.description and line.description.strip()) or line.attachment_file
            for line in self.investigation_line_ids
        )

    @api.depends(
        'cause_analysis_details', 'cause_identified', 'cause_5m', 'root_causes', 'is_corrective_action_needed',
        'investigation_line_ids', 'investigation_line_ids.description', 'investigation_line_ids.attachment_file',
    )
    def _compute_is_investigation_done(self):
        for rec in self:
            has_report = rec._has_investigation_report()
            done = bool(
                rec.cause_analysis_details
                and rec.cause_identified
                and rec.cause_5m
                and rec.root_causes
                and rec.is_corrective_action_needed
                and has_report
            )
            rec.is_investigation_done = done
            if done and not rec.investigation_done_date:
                rec.investigation_done_date = fields.Date.context_today(rec)

    def _get_all_linked_actions(self):
        """Retourne l'union des actions principales et transverses liées à la NC."""
        self.ensure_one()
        return self.action_ids | self.additional_action_ids

    @api.depends('action_ids', 'action_ids.responsible_id', 'additional_action_ids', 'additional_action_ids.responsible_id')
    def _compute_action_responsible_ids(self):
        for rec in self:
            users = rec._get_all_linked_actions().mapped('responsible_id')
            rec.action_responsible_ids = [(6, 0, users.ids)]

    @api.depends('action_ids', 'action_ids.state', 'additional_action_ids', 'additional_action_ids.state')
    def _compute_action_counts(self):
        for rec in self:
            actions = rec._get_all_linked_actions()
            rec.action_count = len(actions)
            rec.pending_action_count = len(actions.filtered(lambda a: a.state not in ('closed', 'cancel')))
            rec.closed_action_count = len(actions.filtered(lambda a: a.state == 'closed'))

    @api.depends('investigation_deadline', 'state', 'sla_end_date', 'investigation_done_date')
    def _compute_sla_state(self):
        today = fields.Date.context_today(self)
        warning_days = self._get_sla_warning_days()
        for rec in self:
            if rec.is_duplicate or not rec.investigation_deadline or rec.state in ('rejected', 'cancel'):
                rec.sla_state = 'ontime'
                continue

            if rec.state in ('investigation_closed', 'closed'):
                end_date = rec.sla_end_date or rec.investigation_done_date or today
                rec.sla_state = 'respected' if end_date <= rec.investigation_deadline else 'breached'
            else:
                delta = (rec.investigation_deadline - today).days
                if delta < 0:
                    rec.sla_state = 'overdue'
                elif delta <= warning_days:
                    rec.sla_state = 'warning'
                else:
                    rec.sla_state = 'ontime'

    @api.depends('sla_state', 'state', 'reopen_count', 'is_duplicate')
    def _compute_kpi_flags(self):
        for rec in self:
            if rec.is_duplicate:
                rec.is_sla_respected = 0
                rec.is_sla_evaluable = 0
                rec.is_closed_nc = 0
                rec.is_first_pass_closed = 0
                continue
            rec.is_sla_respected = 1 if rec.sla_state == 'respected' else 0
            rec.is_sla_evaluable = 1 if rec.sla_state in ('respected', 'breached') else 0
            rec.is_closed_nc = 1 if rec.state == 'closed' else 0
            rec.is_first_pass_closed = 1 if (rec.state == 'closed' and rec.reopen_count == 0) else 0

    def _get_effective_pilot(self):
        """Retourne le pilote principal (ou le suppléant) en appliquant les délégations actives."""
        self.ensure_one()
        pilot = self.pilot_id or self.process_id.backup_pilot_id
        if not pilot:
            return self.env['res.users']
        return pilot.sudo().get_effective_quality_user()

    def _sync_investigator_security_group(self):
        inv_group = self.env.ref('neurotech_quality.group_quality_investigator', raise_if_not_found=False)
        if inv_group:
            inv_users = self.mapped('investigator_ids')
            if inv_users:
                inv_group.sudo().write({'users': [(4, uid) for uid in inv_users.ids]})

    _NC_DECLARATION_FIELDS = frozenset({
        'title', 'date_nc', 'x_detected_by_employee_id', 'department_id', 'description',
    })
    _NC_SCOPE_FIELDS = frozenset({'process_id'})
    _NC_ATTACHMENT_FIELDS = frozenset({'attachment_ids', 'message_main_attachment_id'})
    _NC_RQ_EVAL_FIELDS = frozenset({'severity', 'investigation_deadline'})
    _NC_CURATIVE_FIELDS = frozenset({'is_curative_action_needed', 'curative_action_description'})
    _NC_INVESTIGATION_WORK_FIELDS = frozenset({
        'cause_analysis_method', 'cause_analysis_details',
        'investigation_line_ids', 'investigation_text', 'investigation_attachment_ids',
        'cause_identified', 'cause_5m', 'root_causes', 'is_corrective_action_needed',
    })
    _NC_ACTION_LINK_FIELDS = frozenset({'action_ids', 'additional_action_ids'})
    _NC_SYSTEM_PROTECTED_FIELDS = frozenset({
        'name', 'state', 'action_responsible_ids', 'rejection_reason', 'additional_info_request',
        'investigation_date_assigned', 'sla_days', 'sla_state', 'sla_end_date',
        'sla_warning_sent', 'last_sla_escalation_date', 'is_investigation_done',
        'investigation_done_date', 'rq_close_investigation_approval',
        'rq_investigation_rejection_reason', 'closing_date', 'reopen_count',
        'reopen_reason', 'cancel_reason', 'duplicate_of_id', 'duplicate_of_ref', 'is_duplicate',
    })

    def _get_actor_flags(self, delegator_ids=None, is_rq=None):
        """Retourne les rôles effectifs de l'utilisateur courant sur cette fiche NC."""
        self.ensure_one()
        if delegator_ids is None:
            delegator_ids = set(self.env.user.get_active_delegator_ids())
        if is_rq is None:
            is_rq = self.env.user.is_effective_quality_manager()
        is_declarant = (not self.user_id) or (self.user_id.id in delegator_ids)
        is_rq_draft_author = bool(
            is_rq
            and (self.state or 'draft') == 'draft'
            and (not self._origin.id or (self.create_uid and self.create_uid.id in delegator_ids))
        )
        is_pilot = bool(
            (self.pilot_id and self.pilot_id.id in delegator_ids)
            or (self.process_id and self.process_id.backup_pilot_id and self.process_id.backup_pilot_id.id in delegator_ids)
        )
        is_investigator = bool(set(self.investigator_ids.ids) & delegator_ids)
        return {
            'is_rq': is_rq,
            'is_declarant': is_declarant,
            'is_rq_draft_author': is_rq_draft_author,
            'is_pilot': is_pilot,
            'is_investigator': is_investigator,
            'is_inv_actor': is_pilot or is_investigator or is_rq,
        }

    @api.depends(
        'state', 'user_id', 'x_detected_by_employee_id', 'create_uid', 'process_id', 'process_id.pilot_id',
        'process_id.backup_pilot_id', 'investigator_ids',
        'is_curative_action_needed', 'is_corrective_action_needed',
        'rq_close_investigation_approval', 'action_count',
    )
    @api.depends_context('uid')
    def _compute_user_permissions(self):
        delegator_ids = set(self.env.user.get_active_delegator_ids())
        is_rq = self.env.user.is_effective_quality_manager()
        for rec in self:
            st = rec.state or 'draft'
            roles = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            is_decl = roles['is_declarant']
            is_rq_draft = roles['is_rq_draft_author']
            is_pilot = roles['is_pilot']
            is_inv_actor = roles['is_inv_actor']

            can_decl = (st in ('draft', 'additional_info') and is_decl) or is_rq_draft
            prefilled_dept = self._get_prefilled_department_for(
                rec.user_id.id if rec.user_id else False,
                rec.x_detected_by_employee_id.id if rec.x_detected_by_employee_id else False,
            )
            can_scope = can_decl or (st in ('submitted', 'in_investigation') and is_rq)
            can_decl_user = bool(is_rq and st in ('draft', 'submitted', 'additional_info'))
            can_sev = bool(is_rq and st in ('submitted', 'in_investigation'))
            can_att = bool(
                can_decl
                or (st == 'submitted' and is_rq)
                or (st in ('in_investigation', 'investigation_closed') and is_inv_actor)
            )
            can_reply = st == 'additional_info' and is_decl
            can_cur = st == 'in_investigation' and (is_pilot or is_rq)
            can_assign_btn = st == 'in_investigation' and (is_pilot or is_rq)
            can_assign = can_assign_btn or (st == 'submitted' and is_rq)
            can_dl = bool(is_rq and st in ('submitted', 'in_investigation'))
            can_inv = st == 'in_investigation' and is_inv_actor
            can_act = st in ('in_investigation', 'investigation_closed') and is_inv_actor

            rec.can_edit_declaration = can_decl
            rec.can_edit_department = bool(can_decl and not prefilled_dept)
            rec.can_edit_scope = can_scope
            rec.can_edit_declarant_user = can_decl_user
            rec.can_edit_severity = can_sev
            rec.can_edit_attachments = can_att
            rec.can_reply_additional_info = can_reply
            rec.can_edit_curative = can_cur
            rec.can_assign_investigators = can_assign
            rec.can_edit_deadline = can_dl
            rec.can_edit_investigation = can_inv
            rec.can_manage_actions = can_act
            rec.can_create_curative_action = can_act
            rec.can_create_corrective_action = can_act and (rec.is_corrective_action_needed == 'yes')

            rec.can_submit_nc = st == 'draft' and (is_decl or is_rq_draft)
            rec.can_submit_additional_info = can_reply
            rec.can_rq_evaluate = st == 'submitted' and is_rq
            rec.can_mark_duplicate = bool(is_rq and st in ('submitted', 'additional_info', 'in_investigation'))
            rec.can_assign_investigation_btn = can_assign_btn
            rec.can_complete_investigation_btn = can_inv
            rec.can_rq_close_investigation = st == 'investigation_closed' and is_rq and rec.rq_close_investigation_approval != 'yes'
            rec.can_rq_return_investigation = st == 'investigation_closed' and is_rq
            rec.can_rq_close_nc = (
                st == 'investigation_closed'
                and is_rq
                and rec.rq_close_investigation_approval == 'yes'
            )
            rec.can_rq_reopen_nc = st == 'closed' and is_rq
            rec.can_cancel_nc = bool(
                (st == 'draft' and (is_decl or is_rq))
                or (st in ('submitted', 'additional_info', 'in_investigation', 'investigation_closed') and is_rq)
            )

            rec.can_modify_current_phase = any((
                can_decl, can_scope, can_sev, can_att, can_reply,
                can_cur, can_assign, can_dl, can_inv, can_act,
                rec.can_rq_evaluate, rec.can_mark_duplicate,
                rec.can_rq_close_investigation, rec.can_rq_return_investigation, rec.can_rq_close_nc,
            ))

            if st in ('closed', 'rejected', 'cancel'):
                rec.current_actor_hint = _("Statut final verrouillé")
            elif st in ('draft', 'additional_info'):
                rec.current_actor_hint = _("Déclarant (%s)") % (rec.user_id.name or '-')
            elif st == 'submitted':
                rec.current_actor_hint = _("Responsable Qualité (RQ)")
            elif st == 'in_investigation':
                rec.current_actor_hint = _("Pilote (%s) / Investigateurs") % (rec.pilot_id.name or '-')
            elif st == 'investigation_closed':
                rec.current_actor_hint = _("Responsable Qualité (validation / clôture) / Pilote (actions)")
            else:
                rec.current_actor_hint = ""

    def _check_nc_field_write_access(self, vals):
        """Vérifie au niveau ORM qu'un utilisateur ne modifie que les champs autorisés pour son rôle et le statut courant."""
        if self.env.su or self.env.context.get('_quality_workflow_transition'):
            return

        written_fields = set(vals.keys())
        protected = written_fields & self._NC_SYSTEM_PROTECTED_FIELDS
        if protected:
            raise AccessError(_(
                "Modification directe interdite sur le(s) champ(s) système ou le statut (%s). "
                "Veuillez utiliser les boutons d'action du workflow."
            ) % ", ".join(sorted(protected)))

        delegator_ids = set(self.env.user.get_active_delegator_ids())
        is_rq = self.env.user.is_effective_quality_manager()
        state_labels = dict(self._fields['state'].selection)

        for rec in self:
            st = rec.state
            if st in ('closed', 'rejected', 'cancel'):
                raise UserError(_(
                    "Modification impossible : la fiche %s est au statut « %s » et est verrouillée en lecture seule."
                ) % (rec.name, state_labels.get(st, st)))

            roles = rec._get_actor_flags(delegator_ids=delegator_ids, is_rq=is_rq)
            is_decl = roles['is_declarant']
            is_rq_draft = roles['is_rq_draft_author']
            is_pilot = roles['is_pilot']
            is_inv_actor = roles['is_inv_actor']

            if not (is_decl or is_inv_actor):
                raise AccessError(_(
                    "Accès refusé : vous ne pouvez pas éditer la non-conformité %s car vous n'en êtes ni le déclarant, "
                    "ni le pilote, ni l'investigateur, ni Responsable Qualité."
                ) % rec.name)

            for fname in written_fields:
                if fname in self._NC_DECLARATION_FIELDS:
                    if not ((st in ('draft', 'additional_info') and is_decl) or is_rq_draft):
                        raise AccessError(_(
                            "Le champ « %s » ne peut plus être modifié à l'étape « %s » (réservé au déclarant en Brouillon / Complément demandé)."
                        ) % (rec._fields[fname].string, state_labels.get(st, st)))
                    if fname == 'department_id':
                        target_uid = vals.get('user_id', rec.user_id.id if rec.user_id else False)
                        target_emp_id = vals.get('x_detected_by_employee_id', rec.x_detected_by_employee_id.id if rec.x_detected_by_employee_id else False)
                        prefilled_dept = self._get_prefilled_department_for(target_uid, target_emp_id)
                        if prefilled_dept and vals.get('department_id') != prefilled_dept.id:
                            raise AccessError(_(
                                "Le champ « Service ou Direction » est prérempli automatiquement d'après le déclarant et est verrouillé en lecture seule."
                            ))
                elif fname == 'additional_info_response':
                    if not (st == 'additional_info' and is_decl):
                        raise AccessError(_(
                            "La réponse aux compléments ne peut être renseignée que par le déclarant lorsque le statut est « Complément demandé »."
                        ))
                elif fname in self._NC_SCOPE_FIELDS:
                    if not ((st in ('draft', 'additional_info') and is_decl) or is_rq_draft or (st in ('submitted', 'in_investigation') and is_rq)):
                        raise AccessError(_(
                            "Le champ « %s » est verrouillé à l'étape « %s » pour votre rôle."
                        ) % (rec._fields[fname].string, state_labels.get(st, st)))
                elif fname == 'user_id':
                    if not (is_rq and st in ('draft', 'submitted', 'additional_info')):
                        raise AccessError(_("Seul le Responsable Qualité peut réattribuer le déclarant avant investigation."))
                elif fname in self._NC_RQ_EVAL_FIELDS:
                    if not (is_rq and st in ('submitted', 'in_investigation')):
                        raise AccessError(_(
                            "Le champ « %s » est réservé exclusivement au Responsable Qualité lors de l'évaluation ou de l'investigation."
                        ) % rec._fields[fname].string)
                elif fname in self._NC_CURATIVE_FIELDS:
                    if not (st == 'in_investigation' and (is_pilot or is_rq)):
                        raise AccessError(_(
                            "La réaction curative immédiate ne peut être modifiée que par le Pilote du processus (ou RQ) au statut « En investigation »."
                        ))
                elif fname == 'investigator_ids':
                    if not ((st == 'submitted' and is_rq) or (st == 'in_investigation' and (is_pilot or is_rq))):
                        raise AccessError(_(
                            "L'affectation des investigateurs est réservée au RQ (dès l'évaluation) ou au Pilote du processus (en investigation)."
                        ))
                elif fname in self._NC_INVESTIGATION_WORK_FIELDS:
                    if not (st == 'in_investigation' and is_inv_actor):
                        raise AccessError(_(
                            "Les champs d'investigation sont réservés au Pilote et aux Investigateurs désignés uniquement au statut « En investigation »."
                        ))
                elif fname in self._NC_ACTION_LINK_FIELDS:
                    if not (st in ('in_investigation', 'investigation_closed') and is_inv_actor):
                        raise AccessError(_(
                            "La gestion des actions associées n'est autorisée qu'au Pilote, aux Investigateurs ou au RQ après acceptation de la NC."
                        ))
                elif fname in self._NC_ATTACHMENT_FIELDS:
                    allowed_att = (
                        (st in ('draft', 'additional_info') and is_decl)
                        or is_rq_draft
                        or (st == 'submitted' and is_rq)
                        or (st in ('in_investigation', 'investigation_closed') and is_inv_actor)
                    )
                    if not allowed_att:
                        raise AccessError(_(
                            "Vous n'êtes pas autorisé à modifier les pièces jointes de la fiche %s à l'étape « %s »."
                        ) % (rec.name, state_labels.get(st, st)))

    def _check_can_submit(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_("La fiche %s ne peut être soumise qu'au statut « Brouillon ».") % rec.name)
            roles = rec._get_actor_flags()
            if not self.env.su and not (roles['is_declarant'] or roles['is_rq_draft_author']):
                raise AccessError(_("Seul le déclarant propriétaire (ou son délégué) peut soumettre cette NC."))

    def _check_can_submit_additional_info(self):
        for rec in self:
            if rec.state != 'additional_info':
                raise UserError(_("La fiche %s n'est pas en attente de complément.") % rec.name)
            if not self.env.su and not rec._get_actor_flags()['is_declarant']:
                raise AccessError(_("Seul le déclarant (ou son délégué) peut renvoyer les compléments demandés."))

    def _check_can_rq_evaluate(self):
        for rec in self:
            if rec.state != 'submitted':
                raise UserError(_("Cette action d'évaluation RQ n'est possible qu'au statut « Attente évaluation RQ »."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Action réservée exclusivement au Responsable Qualité (RQ)."))

    def _check_can_assign_investigation(self):
        for rec in self:
            if rec.state != 'in_investigation':
                raise UserError(_("L'affectation de l'investigation n'est possible qu'au statut « En investigation »."))
            roles = rec._get_actor_flags()
            if not self.env.su and not (roles['is_pilot'] or roles['is_rq']):
                raise AccessError(_("Seul le Pilote du processus (ou son suppléant/délégué ou le RQ) peut affecter l'investigation."))

    def _check_can_complete_investigation(self):
        for rec in self:
            if rec.state != 'in_investigation':
                raise UserError(_("La validation de l'investigation n'est possible qu'au statut « En investigation »."))
            roles = rec._get_actor_flags()
            if not self.env.su and not roles['is_inv_actor']:
                raise AccessError(_("Seuls le Pilote du processus, les Investigateurs affectés ou le RQ peuvent finaliser l'investigation."))

    def _check_can_rq_close_investigation(self):
        for rec in self:
            if rec.state != 'investigation_closed':
                raise UserError(_("La validation de clôture d'investigation par le RQ n'est possible qu'au statut « Investigation clôturée »."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Action réservée exclusivement au Responsable Qualité (RQ)."))

    def _check_can_rq_return_investigation(self):
        for rec in self:
            if rec.state != 'investigation_closed':
                raise UserError(_("Le renvoi en investigation par le RQ n'est possible qu'au statut « Investigation clôturée »."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Action réservée exclusivement au Responsable Qualité (RQ)."))

    def _check_can_rq_close_nc(self):
        for rec in self:
            if rec.state != 'investigation_closed':
                raise UserError(_("La clôture définitive de la NC n'est possible qu'au statut « Investigation clôturée »."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Seul le Responsable Qualité (RQ) peut clôturer définitivement une non-conformité."))

    def _check_can_reopen(self):
        for rec in self:
            if rec.state != 'closed':
                raise UserError(_("Seule une fiche au statut « NC clôturée » peut être rouverte."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Seul le Responsable Qualité (RQ) peut rouvrir une non-conformité clôturée."))

    def _check_can_cancel(self):
        for rec in self:
            if rec.state in ('closed', 'rejected', 'cancel'):
                raise UserError(_("Impossible d'annuler une fiche déjà clôturée, refusée ou annulée."))
            roles = rec._get_actor_flags()
            if not self.env.su:
                if rec.state == 'draft':
                    if not (roles['is_declarant'] or roles['is_rq']):
                        raise AccessError(_("Seul le déclarant (en brouillon) ou le RQ peut annuler cette fiche."))
                elif not roles['is_rq']:
                    raise AccessError(_("Après soumission, seul le Responsable Qualité (RQ) peut annuler une fiche NC."))

    def _check_can_manage_actions(self):
        for rec in self:
            if rec.state not in ('in_investigation', 'investigation_closed'):
                raise UserError(_("Une action ne peut être créée depuis une NC qu'après acceptation par le RQ et avant clôture."))
            roles = rec._get_actor_flags()
            if not self.env.su and not roles['is_inv_actor']:
                raise AccessError(_("Seuls le Pilote, les Investigateurs ou le RQ peuvent créer des actions sur cette NC."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.context.get('_quality_workflow_transition'):
            is_rq = self.env.user.is_effective_quality_manager()
            delegator_ids = set(self.env.user.get_active_delegator_ids())
            restricted_create = (
                self._NC_RQ_EVAL_FIELDS
                | self._NC_CURATIVE_FIELDS
                | self._NC_INVESTIGATION_WORK_FIELDS
                | {'investigator_ids'}
                | (self._NC_SYSTEM_PROTECTED_FIELDS - {'name', 'state'})
            )
            for vals in vals_list:
                if vals.get('state') and vals.get('state') != 'draft':
                    raise AccessError(_("Une nouvelle non-conformité doit obligatoirement être créée au statut « Brouillon »."))
                if 'department_id' in vals:
                    target_uid = vals.get('user_id') or self.env.user.id
                    target_emp_id = vals.get('x_detected_by_employee_id')
                    prefilled_dept = self._get_prefilled_department_for(target_uid, target_emp_id)
                    if prefilled_dept and vals.get('department_id') != prefilled_dept.id:
                        raise AccessError(_(
                            "Le champ « Service ou Direction » est prérempli automatiquement d'après le déclarant et est verrouillé en lecture seule."
                        ))
                if not is_rq:
                    if vals.get('user_id') and vals['user_id'] not in delegator_ids:
                        raise AccessError(_("Vous ne pouvez pas déclarer une non-conformité au nom d'un autre collaborateur."))
                    forbidden_on_create = set(vals.keys()) & restricted_create
                    if forbidden_on_create:
                        raise AccessError(_(
                            "Vous ne pouvez pas renseigner les champs d'évaluation, d'investigation ou de clôture à la création (%s)."
                        ) % ", ".join(sorted(forbidden_on_create)))
        for vals in vals_list:
            if vals.get('name', _('Nouveau')) == _('Nouveau'):
                vals['name'] = self.env['ir.sequence'].next_by_code('quality.nc.sequence') or _('Nouveau')
        records = super(QualityNC, self).create(vals_list)
        records._sync_investigator_security_group()
        records._bind_orphan_attachments('attachment_ids')
        records._bind_orphan_attachments('investigation_attachment_ids')
        return records

    def write(self, vals):
        self._check_nc_field_write_access(vals)
        res = super(QualityNC, self).write(vals)
        if 'investigator_ids' in vals:
            self._sync_investigator_security_group()
        if 'attachment_ids' in vals:
            self._bind_orphan_attachments('attachment_ids')
        if 'investigation_attachment_ids' in vals:
            self._bind_orphan_attachments('investigation_attachment_ids')
        if 'investigation_deadline' in vals and 'sla_warning_sent' not in vals:
            today = fields.Date.context_today(self)
            warning_days = self._get_sla_warning_days()
            to_reset = self.filtered(
                lambda r: r.investigation_deadline and (r.investigation_deadline - today).days > warning_days
            )
            if to_reset:
                super(QualityNC, to_reset).write({'sla_warning_sent': False, 'last_sla_escalation_date': False})
        return res

    def unlink(self):
        if not self.env.su:
            is_admin = self.env.user.has_group('neurotech_quality.group_quality_admin') or self.env.user.has_group('base.group_system')
            is_rq = self.env.user.is_effective_quality_manager()
            if not is_admin:
                for rec in self:
                    if not is_rq or rec.state not in ('draft', 'cancel'):
                        raise AccessError(_(
                            "Traçabilité inaltérable : la suppression d'une fiche NC soumise ou clôturée n'est pas autorisée (utilisez « Annuler »)."
                        ))
        return super(QualityNC, self).unlink()

    def action_submit(self):
        """Soumission de la NC par le déclarant -> passe à 'submitted'."""
        self._check_can_submit()
        for rec in self:
            if not rec.title or not rec.description or not rec.process_id:
                raise UserError(_("Veuillez renseigner le titre, le processus et la description avant de soumettre."))
            rec._mark_quality_todos_done(feedback=_("Fiche NC soumise."))
            rec.with_context(_quality_workflow_transition=True).write({'state': 'submitted'})
            rec.message_post(body=_("Fiche de non-conformité soumise pour évaluation par le Responsable Qualité."))
            rec._notify_submission()

    def action_rq_accept(self):
        """Le RQ accepte la NC -> qualification de la gravité obligatoire -> passe à 'in_investigation'."""
        self.ensure_one()
        self._check_can_rq_evaluate()
        if not self.severity:
            raise UserError(_("Vous devez obligatoirement évaluer et sélectionner la gravité (Mineure, Majeure, Critique) pour accepter la NC."))

        has_investigators = bool(self.investigator_ids)
        if has_investigators:
            self._sync_investigator_security_group()

        self._mark_quality_todos_done(feedback=_("NC évaluée et acceptée par le RQ."))
        self.with_context(_quality_workflow_transition=True).write({
            'state': 'in_investigation',
            'investigation_date_assigned': fields.Date.context_today(self),
            'sla_warning_sent': False,
            'last_sla_escalation_date': False,
        })
        self.with_context(_quality_workflow_transition=True)._compute_investigation_deadline()

        severity_label = dict(self._fields['severity'].selection).get(self.severity)
        if has_investigators:
            self.message_post(
                body=_(
                    "Non-conformité acceptée par le RQ avec la criticité : %s. "
                    "Investigation affectée aux collaborateurs : %s."
                ) % (severity_label, ", ".join(self.investigator_ids.mapped('name')))
            )
            self._notify_acceptance()
            self._notify_investigation_assignment()
        else:
            self.message_post(
                body=_("Non-conformité acceptée par le RQ avec la criticité : %s. Affectation transmise au pilote de processus.")
                % severity_label
            )
            self._notify_acceptance()

    def action_rq_request_info(self):
        """Ouvre le wizard pour demander un complément d'information."""
        self.ensure_one()
        self._check_can_rq_evaluate()
        return {
            'name': _("Demande de complément d'information"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.rejection.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
                'default_wizard_type': 'additional_info'
            }
        }

    def action_rq_reject(self):
        """Ouvre le wizard pour refuser la NC avec motif obligatoire."""
        self.ensure_one()
        self._check_can_rq_evaluate()
        return {
            'name': _("Refus de la Non-Conformité"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.rejection.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
                'default_wizard_type': 'reject'
            }
        }

    def action_submit_additional_info(self):
        """Le déclarant soumet les compléments demandés -> retour à l'évaluation RQ."""
        self._check_can_submit_additional_info()
        rq_users = self._get_rq_users()
        for rec in self:
            if not rec.additional_info_response:
                raise UserError(_("Veuillez renseigner votre réponse aux compléments demandés."))
            rec._mark_quality_todos_done(feedback=_("Compléments fournis par le déclarant."))
            rec.with_context(_quality_workflow_transition=True).write({'state': 'submitted'})
            rec.message_post(
                body=_("Complément d'information transmis par le déclarant :<br/>%s")
                % self._escape_html(rec.additional_info_response)
            )
            if rq_users:
                rec._schedule_quality_todo(
                    rq_users,
                    summary=_("Réévaluer la NC %s après complément") % rec.name,
                    note=_("Le déclarant %s a complété la fiche NC.") % rec.user_id.name,
                )
                rec._send_quality_mail('neurotech_quality.email_template_nc_submitted', to_users=rq_users)

    def action_assign_investigation(self):
        """Le pilote affecte l'investigation et recalcule l'échéance."""
        self._check_can_assign_investigation()
        inv_group = self.env.ref('neurotech_quality.group_quality_investigator', raise_if_not_found=False)
        for rec in self:
            if not rec.investigator_ids:
                raise UserError(_("Veuillez sélectionner au moins un membre ou vous-même comme responsable d'investigation."))
            if inv_group:
                inv_group.sudo().write({'users': [(4, uid) for uid in rec.investigator_ids.ids]})
            if not rec.investigation_date_assigned:
                rec.with_context(_quality_workflow_transition=True).write({
                    'investigation_date_assigned': fields.Date.context_today(rec)
                })
            rec.with_context(_quality_workflow_transition=True)._compute_investigation_deadline()
            rec._mark_quality_todos_done(feedback=_("Équipe d'investigation affectée."))
            rec.message_post(
                body=_("Investigation affectée aux collaborateurs : %s") % (", ".join(rec.investigator_ids.mapped('name')))
            )
            rec._notify_investigation_assignment()

    def action_complete_investigation(self):
        """L'investigateur ou le pilote finalise l'investigation -> passe directement à 'investigation_closed'."""
        self._check_can_complete_investigation()
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec._has_investigation_report():
                raise UserError(_("Veuillez ajouter au moins une ligne dans le rapport d'investigation (description ou pièce jointe)."))
            if not rec.cause_analysis_details or not rec.cause_analysis_details.strip():
                raise UserError(_("Veuillez renseigner obligatoirement le champ « Description cause »."))
            if not rec.cause_identified or not rec.cause_5m or not rec.root_causes or not rec.root_causes.strip():
                raise UserError(_(
                    "Veuillez cocher « Cause identifiée », sélectionner la catégorie 5M et décrire précisément les causes racines."
                ))
            if not rec.is_corrective_action_needed:
                raise UserError(_("Veuillez préciser obligatoirement si une action corrective est nécessaire (Oui/Non)."))

            rec._mark_quality_todos_done(feedback=_("Investigation finalisée par l'équipe."))
            rec.with_context(_quality_workflow_transition=True).write({
                'state': 'investigation_closed',
                'investigation_done_date': today,
                'sla_end_date': today,
                'rq_close_investigation_approval': False,
            })
            rec.message_post(body=_("Investigation clôturée et causes identifiées. En attente de validation RQ."))
            rec._notify_investigation_completed()

    def action_close_investigation_rq(self):
        """Ouvre le wizard pour que le RQ valide ou refuse la clôture de l'investigation."""
        self.ensure_one()
        self._check_can_rq_close_investigation()
        return {
            'name': _("Validation Clôture Investigation"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.close.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
            }
        }

    def action_return_to_investigation(self):
        """Ouvre l'assistant pour renvoyer le dossier en investigation avec justificatif obligatoire."""
        self.ensure_one()
        self._check_can_rq_return_investigation()
        return {
            'name': _("Renvoyer en Investigation"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.close.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
                'default_decision': 'no',
                'default_return_only': True,
            }
        }

    def action_close_nc(self):
        """Clôture finale de la NC après vérification stricte des actions associées."""
        self.ensure_one()
        self._check_can_rq_close_nc()
        linked_actions = self._get_all_linked_actions()
        pending_actions = linked_actions.filtered(lambda a: a.state not in ('closed', 'cancel'))
        if pending_actions:
            action_refs = ", ".join(pending_actions.mapped('name'))
            raise UserError(_(
                "VERROU BLOQUANT : Impossible de clôturer la non-conformité tant que toutes ses actions "
                "curatives ou correctives rattachées ne sont pas validées et clôturées par le Responsable Qualité.\n\n"
                "Actions non soldées : %s"
            ) % action_refs)

        today = fields.Date.context_today(self)
        self._mark_quality_todos_done(feedback=_("Fiche NC clôturée définitivement."))
        vals = {
            'state': 'closed',
            'closing_date': today,
        }
        if not self.sla_end_date:
            vals['sla_end_date'] = self.investigation_done_date or today
        self.with_context(_quality_workflow_transition=True).write(vals)
        self.message_post(body=_("Fiche de non-conformité clôturée définitivement."))
        self._notify_nc_closed()

    def action_reopen(self):
        """Ouvre le wizard de réouverture avec motif obligatoire et conservation d'historique."""
        self.ensure_one()
        self._check_can_reopen()
        return {
            'name': _("Réouverture de la Non-Conformité"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.reopen.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
            }
        }

    def _check_can_mark_duplicate(self):
        for rec in self:
            if rec.state not in ('submitted', 'additional_info', 'in_investigation'):
                raise UserError(_("Le classement en doublon n'est possible qu'avant la clôture de l'investigation."))
            if not self.env.su and not self.env.user.is_effective_quality_manager():
                raise AccessError(_("Action réservée exclusivement au Responsable Qualité (RQ)."))
            active_actions = rec._get_all_linked_actions().filtered(lambda a: a.state != 'cancel')
            if active_actions:
                raise UserError(_(
                    "Impossible de classer cette NC en doublon tant qu'elle comporte des actions actives (%s)."
                ) % ", ".join(active_actions.mapped('name')))

    def action_cancel(self):
        """Annulation de la NC avec motif obligatoire."""
        self.ensure_one()
        self._check_can_cancel()
        return {
            'name': _("Annulation de la Non-Conformité"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.rejection.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_nc_id': self.id,
                'default_wizard_type': 'cancel'
            }
        }

    def action_mark_duplicate(self):
        """Ouvre l'assistant permettant au RQ de classer cette fiche comme doublon d'une NC principale."""
        self.ensure_one()
        self._check_can_mark_duplicate()
        candidates = self._find_similar_nc_candidates(limit=1)
        ctx = {
            'default_nc_id': self.id,
            'default_wizard_type': 'duplicate',
        }
        if candidates:
            ctx['default_duplicate_of_id'] = candidates[0].id
            ctx['default_reason'] = _("Doublon confirmé de la fiche %s portant sur le même incident.") % candidates[0].name
        return {
            'name': _("Classer comme Doublon"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.nc.rejection.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': ctx,
        }

    def _prepare_action_open_form(self, action_type, default_description=''):
        """Prépare l'ouverture du formulaire de création d'action pré-remplie depuis la NC."""
        self.ensure_one()
        self._check_can_manage_actions()
        responsible = self._get_effective_pilot() or self.env.user
        return {
            'name': _("Nouvelle Action Curative") if action_type == 'curative' else _("Nouvelle Action Corrective"),
            'type': 'ir.actions.act_window',
            'res_model': 'quality.action',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_action_type': action_type,
                'default_origin_type': 'nc',
                'default_nc_id': self.id,
                'default_process_id': self.process_id.id,
                'default_responsible_id': responsible.id,
                'default_origin_description': default_description or _("Suite à la non-conformité %s : %s") % (self.name, self.title),
            }
        }

    def action_create_curative_action(self):
        """Crée une Action Curative immédiate directement rattachée à cette NC."""
        return self._prepare_action_open_form('curative', self.curative_action_description)

    def action_create_corrective_action(self):
        """Crée une Action Corrective (AC) directement rattachée à cette NC."""
        return self._prepare_action_open_form('corrective', self.root_causes)

    def _get_severity_label(self):
        self.ensure_one()
        return dict(self._fields['severity'].selection).get(self.severity, '') or ''

    def _get_effective_pilot_name(self):
        self.ensure_one()
        return self._get_effective_pilot().name or self.pilot_id.name or ''

    def _get_investigators_display(self):
        self.ensure_one()
        return ', '.join(self.investigator_ids.mapped('name')) or self._get_effective_pilot_name()

    def _notify_submission(self):
        rq_users = self._get_rq_users()
        for rec in self:
            manager = rec.user_id.get_manager_user() if rec.user_id else False
            if manager:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_submitted_manager',
                    to_users=manager,
                )
            if rq_users:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_submitted',
                    to_users=rq_users,
                )
                rec._schedule_quality_todo(
                    rq_users,
                    summary=_("Évaluer la NC soumise %s") % rec.name,
                    note=_("Nouvelle non-conformité déclarée par %s (%s).") % (rec.user_id.name, rec.process_id.name),
                )

    def _notify_acceptance(self):
        dir_emails = self._get_direction_emails()
        for rec in self:
            pilot = rec._get_effective_pilot()
            if rec.user_id:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_accepted_declarant',
                    to_users=rec.user_id,
                )
            if pilot:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_accepted',
                    to_users=pilot,
                )
                if not rec.investigator_ids:
                    rec._schedule_quality_todo(
                        pilot,
                        summary=_("Piloter l'investigation NC %s") % rec.name,
                        note=_("Qualifier le besoin d'action curative et affecter l'investigation."),
                        date_deadline=rec.investigation_deadline,
                    )
                elif pilot not in rec.investigator_ids:
                    rec._schedule_quality_todo(
                        pilot,
                        summary=_("Piloter l'investigation NC %s") % rec.name,
                        note=_("Qualifier le besoin d'action curative et superviser l'investigation (affectée à : %s).")
                        % ", ".join(rec.investigator_ids.mapped('name')),
                        date_deadline=rec.investigation_deadline,
                    )
            if rec.severity == 'critical' and dir_emails:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_accepted_direction',
                    to_emails=dir_emails,
                )

    def _notify_investigation_assignment(self):
        for rec in self:
            pilot = rec._get_effective_pilot()
            investigators = rec.investigator_ids or pilot
            if investigators:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_investigation_assigned',
                    to_users=investigators,
                )
                rec._schedule_quality_todo(
                    investigators,
                    summary=_("Réaliser l'investigation NC %s") % rec.name,
                    note=_("Identifier les causes racines et soumettre le rapport avant le %s.") % rec.investigation_deadline,
                    date_deadline=rec.investigation_deadline,
                )

    def _notify_investigation_completed(self):
        rq_users = self._get_rq_users()
        for rec in self:
            pilot = rec._get_effective_pilot()
            if rq_users:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_investigation_completed',
                    to_users=rq_users,
                )
                rec._schedule_quality_todo(
                    rq_users,
                    summary=_("Valider clôture investigation NC %s") % rec.name,
                    note=_("L'investigation est terminée. Confirmer ou rejeter la clôture pour stopper le SLA."),
                )
            if pilot:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_investigation_completed_pilot',
                    to_users=pilot,
                )

    def _notify_nc_closed(self):
        for rec in self:
            pilot = rec._get_effective_pilot()
            if rec.user_id:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_closed',
                    to_users=rec.user_id,
                )
            if pilot:
                rec._send_quality_mail(
                    'neurotech_quality.email_template_nc_closed_pilot',
                    to_users=pilot,
                )

    @api.model
    def _cron_check_sla_and_escalate(self):
        """Contrôle quotidien des SLA d'investigation : recalcul SLA, alerte J-X unique et escalade hiérarchique anti-doublon."""
        self.search([('state', 'not in', ('closed', 'rejected', 'cancel')), ('investigation_deadline', '!=', False)])._compute_sla_state()
        today = fields.Date.context_today(self)
        warning_days = self._get_sla_warning_days()
        rq_users = self._get_rq_users()
        ncs_in_investigation = self.search([('state', '=', 'in_investigation')])

        for nc in ncs_in_investigation:
            if not nc.investigation_deadline:
                continue
            delta = (nc.investigation_deadline - today).days
            pilot = nc._get_effective_pilot()
            investigators = nc.investigator_ids or pilot

            if 0 <= delta <= warning_days and not nc.sla_warning_sent:
                nc.message_post(
                    body=_("ALERTE SLA (J-%s) : L'échéance d'investigation arrive à expiration dans %s jour(s) (%s).")
                    % (warning_days, delta, nc.investigation_deadline)
                )
                if investigators:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_warning_j3',
                        to_users=investigators,
                    )
                if pilot and pilot not in investigators:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_warning_j3_pilot',
                        to_users=pilot,
                    )
                nc.sudo().write({'sla_warning_sent': True})

            elif delta < 0:
                if nc.last_sla_escalation_date and (today - nc.last_sla_escalation_date).days < 7:
                    continue

                managers = self.env['res.users']
                for actor in investigators:
                    mgr = actor.get_manager_user()
                    if mgr:
                        managers |= mgr
                if pilot:
                    pilot_mgr = pilot.get_manager_user()
                    if pilot_mgr:
                        managers |= pilot_mgr

                msg = _("DÉPASSEMENT SLA : L'investigation de la NC est en retard de %s jour(s) (échéance : %s).") % (
                    abs(delta), nc.investigation_deadline
                )
                if managers:
                    msg += _(" Escalade hiérarchique transmise à : %s.") % ", ".join(managers.mapped('name'))
                nc.message_post(body=msg)

                if investigators:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_overdue',
                        to_users=investigators,
                    )
                if pilot and pilot not in investigators:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_overdue_pilot',
                        to_users=pilot,
                    )
                if managers:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_overdue_escalation',
                        to_users=managers,
                    )
                if rq_users:
                    nc._send_quality_mail(
                        'neurotech_quality.email_template_nc_sla_overdue_escalation',
                        to_users=rq_users,
                    )
                nc.sudo().write({'last_sla_escalation_date': today})
