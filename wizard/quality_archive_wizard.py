# -*- coding: utf-8 -*-
import base64
import csv
import io
import json
import re
import zipfile
from odoo import models, fields, _


class QualityArchiveWizard(models.TransientModel):
    _name = 'quality.archive.wizard'
    _description = "Assistant d'Export & Archivage Global DOQC"

    date_from = fields.Date(string="Du")
    date_to = fields.Date(string="Au")
    process_id = fields.Many2one('quality.process', string="Processus IQM (optionnel)")
    include_attachments = fields.Boolean(string="Inclure les pièces jointes (preuves & photos)", default=True)
    include_audit_logs = fields.Boolean(string="Inclure le journal d'audit complet (Chatter)", default=True)

    file_data = fields.Binary(string="Fichier d'archive généré", readonly=True)
    file_name = fields.Char(string="Nom du fichier", readonly=True)
    summary_text = fields.Text(string="Résumé de l'export", readonly=True)

    @staticmethod
    def _to_csv_bytes(headers, rows):
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_MINIMAL)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([val if val is not False and val is not None else '' for val in row])
        return buf.getvalue().encode('utf-8-sig')

    @staticmethod
    def _safe_filename(name):
        return re.sub(r'[^A-Za-z0-9._-]+', '_', name or 'fichier')

    @staticmethod
    def _strip_html(raw_html):
        if not raw_html:
            return ''
        return re.sub(r'<[^>]+>', ' ', str(raw_html)).strip()

    def action_generate_archive(self):
        self.ensure_one()
        nc_domain = []
        act_domain = []
        if self.date_from:
            nc_domain.append(('date_nc', '>=', self.date_from))
            act_domain.append(('date_create', '>=', self.date_from))
        if self.date_to:
            nc_domain.append(('date_nc', '<=', self.date_to))
            act_domain.append(('date_create', '<=', self.date_to))
        if self.process_id:
            nc_domain.append(('process_id', '=', self.process_id.id))
            act_domain.append(('process_id', '=', self.process_id.id))

        ncs = self.env['quality.nc'].search(nc_domain, order='date_nc asc, id asc')
        actions = self.env['quality.action'].search(act_domain, order='date_create asc, id asc')
        processes = self.env['quality.process'].with_context(active_test=False).search([])
        cycles = ncs.mapped('cycle_ids')

        nc_state_map = dict(self.env['quality.nc']._fields['state'].selection)
        nc_sev_map = dict(self.env['quality.nc']._fields['severity'].selection)
        nc_sla_map = dict(self.env['quality.nc']._fields['sla_state'].selection)
        act_type_map = dict(self.env['quality.action']._fields['action_type'].selection)
        act_orig_map = dict(self.env['quality.action']._fields['origin_type'].selection)
        act_state_map = dict(self.env['quality.action']._fields['state'].selection)
        act_sla_map = dict(self.env['quality.action']._fields['sla_state'].selection)

        nc_rows = [
            [
                n.name,
                n.title,
                f"{n.process_id.code or ''} - {n.process_id.name}",
                n.pilot_id.name,
                n.user_id.name,
                n.x_detected_by_employee_id.name,
                n.department_id.name,
                str(n.date_nc or ''),
                nc_sev_map.get(n.severity, ''),
                nc_state_map.get(n.state, n.state),
                str(n.investigation_deadline or ''),
                nc_sla_map.get(n.sla_state, n.sla_state),
                n.cause_category_id.name,
                dict(self.env['quality.nc']._fields['cause_5m'].selection).get(n.cause_5m, '') if n.cause_5m else '',
                n.cause_analysis_details or '',
                n.root_causes,
                n.is_corrective_action_needed,
                str(n.closing_date or ''),
                n.reopen_count,
                n.reopen_reason,
                'Oui' if n.is_duplicate else 'Non',
                n.duplicate_of_ref or '',
            ]
            for n in ncs
        ]

        action_rows = [
            [
                a.name,
                a.title,
                act_type_map.get(a.action_type, a.action_type),
                act_orig_map.get(a.origin_type, a.origin_type),
                ", ".join(a.additional_origin_ids.mapped('name')),
                ", ".join(a._get_all_linked_ncs().mapped('name')),
                f"{a.process_id.code or ''} - {a.process_id.name}",
                a.initiator_id.name,
                a.responsible_id.name,
                str(a.date_create or ''),
                str(a.date_deadline or ''),
                str(a.date_completion or ''),
                str(a.date_closed or ''),
                act_state_map.get(a.state, a.state),
                act_sla_map.get(a.sla_state, a.sla_state),
                a.action_proposed,
                a.proof_description,
            ]
            for a in actions
        ]

        cycle_rows = [
            [
                c.nc_id.name,
                c.cycle_number,
                str(c.reopened_date or ''),
                c.reopened_by_id.name,
                c.target_state,
                c.reason,
                str(c.previous_closing_date or ''),
                c.previous_sla_state,
                c.previous_investigation_summary,
            ]
            for c in cycles
        ]

        process_rows = [
            [p.code, p.name, p.process_type, p.pilot_id.name, p.backup_pilot_id.name, p.active]
            for p in processes
        ]

        inv_line_rows = [
            [
                l.nc_id.name,
                l.description or '',
                l.user_id.name or '',
                l.attachment_filename or ('piece_jointe' if l.attachment_file else ''),
            ]
            for l in ncs.mapped('investigation_line_ids')
        ]

        audit_rows = []
        if self.include_audit_logs:
            messages = self.env['mail.message'].sudo().search([
                '|',
                '&', ('model', '=', 'quality.nc'), ('res_id', 'in', ncs.ids or [0]),
                '&', ('model', '=', 'quality.action'), ('res_id', 'in', actions.ids or [0]),
            ], order='date asc, id asc')
            for m in messages:
                audit_rows.append([
                    m.model,
                    m.res_id,
                    str(m.date or ''),
                    m.author_id.name or 'Système',
                    m.message_type,
                    self._strip_html(m.body),
                ])

        today_str = fields.Date.context_today(self).strftime('%Y%m%d')
        manifest = {
            'generated_at': fields.Datetime.now().isoformat(),
            'generated_by': self.env.user.name,
            'filters': {
                'date_from': str(self.date_from or ''),
                'date_to': str(self.date_to or ''),
                'process': self.process_id.name if self.process_id else 'Tous',
            },
            'counts': {
                'non_conformites': len(ncs),
                'actions_qualite': len(actions),
                'cycles_reouvertures': len(cycles),
                'audit_logs': len(audit_rows),
            },
        }

        zip_buffer = io.BytesIO()
        att_count = 0
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                'non_conformites.csv',
                self._to_csv_bytes(
                    [
                        'Reference', 'Titre', 'Processus', 'Pilote', 'Declarant', 'Detecte par',
                        'Service', 'Date NC', 'Criticite', 'Statut', 'Echeance SLA', 'Statut SLA',
                        'Categorie Cause', 'Categorie 5M', 'Description Cause', 'Causes Racines', 'AC Requise', 'Date Cloture',
                        'Nb Reouvertures', 'Dernier Motif Reouverture', 'Est Doublon', 'Doublon de'
                    ],
                    nc_rows,
                ),
            )
            zf.writestr(
                'actions_qualite.csv',
                self._to_csv_bytes(
                    [
                        'ID Action', 'Intitule', 'Typologie', 'Origine Principale', 'Origines Multiples',
                        'NC Liees', 'Processus', 'Initiateur', 'Responsable', 'Date Creation',
                        'Echeance', 'Date Realisation', 'Date Cloture', 'Statut', 'Statut SLA',
                        'Action Proposee', 'Compte-rendu Preuves'
                    ],
                    action_rows,
                ),
            )
            zf.writestr(
                'cycles_reouvertures.csv',
                self._to_csv_bytes(
                    [
                        'Reference NC', 'Cycle', 'Date Reouverture', 'Reouvert par',
                        'Etape Reprise', 'Motif', 'Cloture Precedente', 'SLA Precedent', 'Synthese Causes'
                    ],
                    cycle_rows,
                ),
            )
            zf.writestr(
                'processus_iqm.csv',
                self._to_csv_bytes(['Code', 'Nom', 'Categorie', 'Pilote', 'Suppleant', 'Actif'], process_rows),
            )
            zf.writestr(
                'rapport_investigation_lignes.csv',
                self._to_csv_bytes(['Reference NC', 'Description', 'Personne', 'Piece Jointe'], inv_line_rows),
            )
            if self.include_audit_logs:
                zf.writestr(
                    'audit_trail_chatter.csv',
                    self._to_csv_bytes(['Modele', 'ID Enregistrement', 'Date', 'Auteur', 'Type', 'Message'], audit_rows),
                )
            if self.include_attachments:
                seen_att_ids = set()
                for n in ncs:
                    for att in (n.attachment_ids | n.investigation_attachment_ids).sudo():
                        if att.id not in seen_att_ids and att.datas:
                            seen_att_ids.add(att.id)
                            raw = base64.b64decode(att.datas)
                            zf.writestr(f"pieces_jointes/{n.name}_{att.id}_{self._safe_filename(att.name)}", raw)
                            att_count += 1
                    for line in n.investigation_line_ids.sudo():
                        if line.attachment_file:
                            raw = base64.b64decode(line.attachment_file)
                            fname = self._safe_filename(line.attachment_filename or f"rapport_{line.id}")
                            zf.writestr(f"pieces_jointes/{n.name}_inv_{line.id}_{fname}", raw)
                            att_count += 1
                for a in actions:
                    for att in a.proof_attachment_ids.sudo():
                        if att.id not in seen_att_ids and att.datas:
                            seen_att_ids.add(att.id)
                            raw = base64.b64decode(att.datas)
                            zf.writestr(f"pieces_jointes/{a.name}_{att.id}_{self._safe_filename(att.name)}", raw)
                            att_count += 1
            manifest['counts']['pieces_jointes'] = att_count
            zf.writestr('archive_manifest.json', json.dumps(manifest, indent=2, ensure_ascii=False).encode('utf-8'))

        archive_name = f"Archive_Qualite_DOQC_{today_str}.zip"
        self.write({
            'file_data': base64.b64encode(zip_buffer.getvalue()),
            'file_name': archive_name,
            'summary_text': _(
                "Archive générée avec succès : %s\n"
                "- Non-Conformités exportées : %s\n"
                "- Actions Qualité exportées : %s\n"
                "- Cycles de réouverture : %s\n"
                "- Journaux d'audit Chatter : %s\n"
                "- Pièces jointes incluses : %s"
            ) % (archive_name, len(ncs), len(actions), len(cycles), len(audit_rows), att_count),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
