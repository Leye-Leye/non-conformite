{
    'name': "NEUROTECH - Non-Conformités et Actions",
    'version': '18.0.1.5.2',
    'summary': "Gestion complète du cycle des Non-Conformités, Investigations, Actions Curatives et Correctives (DOQC NEUROTECH)",
    'description': """
Module Non-Conformités et Actions (DOQC NEUROTECH)
==================================================
Conforme au Cahier des Charges et au Plan d'Action DOQC :
* Gestion complète des Non-Conformités (quality.nc) avec séquenceur NC-AAAA-NNNN.
* Circuit de qualification par le Responsable Qualité (Brouillon, Attente RQ, Complément, Refusé, En investigation).
* Gestion native des délais SLA selon criticité (5j Critique, 15j Majeure, 30j Mineure) avec alertes J-3 et escalade hiérarchique N+1.
* Investigation méthodique (5 Pourquoi, Ishikawa, Autre) avec identification obligatoire des causes racines.
* Qualification immédiate du besoin d'action curative (endiguement à chaud).
* Gestion complète des Actions (quality.action) avec séquenceur ACT-AAAA-NNNN.
* Typologies d'actions : Curative, Corrective, Préventive, Amélioration continue.
* Origines d'actions : Non-Conformités, Audits internes, Audits externes, Revues de direction, Risques & Opportunités, Propositions d'amélioration.
* Workflow d'engagement, approbation et contestation par le responsable d'action.
* VERROU BLOQUANT interdisant la clôture d'une fiche NC tant que toutes ses actions associées ne sont pas validées/clôturées par le RQ.
* Traçabilité inaltérable (audit trail) et historique des réouvertures.
* Mécanisme de délégation temporaire de rôle avec transfert de ToDo / activités.
* Tableaux de bord de pilotage qualité, graphiques et rapports PDF officiels.
    """,
    'author': "NEUROTECH",
    'website': "https://www.neurotech.sn",
    'category': 'Quality/Quality',
    'license': 'OPL-1',
    'depends': [
        'base',
        'mail',
        'hr',
    ],
    'data': [
        'security/quality_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/quality_process_data.xml',
        'data/mail_template_data.xml',
        'data/ir_cron_data.xml',
        'wizard/nc_rejection_wizard_views.xml',
        'wizard/action_refusal_wizard_views.xml',
        'wizard/nc_reopen_wizard_views.xml',
        'wizard/nc_close_wizard_views.xml',
        'wizard/quality_archive_wizard_views.xml',
        'views/quality_process_views.xml',
        'views/quality_action_views.xml',
        'views/quality_nc_views.xml',
        'views/quality_delegation_views.xml',
        'views/quality_dashboard_views.xml',
        'views/quality_admin_views.xml',
        'views/res_config_settings_views.xml',
        'views/quality_menus.xml',
        'views/webclient_templates.xml',
        'reports/quality_nc_report.xml',
        'reports/quality_action_report.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'neurotech_quality/static/src/css/neurotech_theme.css',
            'neurotech_quality/static/src/js/theme_switcher.js',
            'neurotech_quality/static/src/js/investigation_binary_field.js',
            'neurotech_quality/static/src/js/chatter_attachment_guard.js',
            'neurotech_quality/static/src/xml/investigation_binary_field.xml',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}

