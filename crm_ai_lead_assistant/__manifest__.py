{
    'name': 'AI Lead Assistant',
    'version': '18.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'One-click AI brief, next step, risks and a reply draft on every CRM lead',
    'description': """
AI Lead Assistant
=================
Adds an "AI Brief" button to CRM leads and opportunities. One click reads the
lead and its recent chatter, sends a redacted copy to an AI model (Anthropic or
any OpenAI-compatible endpoint, including a local Ollama server) and returns a
summary, a recommended next step, risks, missing information and a reply draft.
The module never sends email on its own.
""",
    'author': 'Odimayo David',
    'website': 'https://github.com/diab-io/odoo-ai-lead-assistant',
    'license': 'LGPL-3',
    'depends': ['crm', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/crm_lead_views.xml',
        'views/crm_ai_log_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'demo': [
        'demo/crm_ai_demo.xml',
    ],
    'images': ['static/description/icon.png'],
    'installable': True,
    'application': False,
    'auto_install': False,
}
