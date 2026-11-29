from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    crm_ai_provider = fields.Selection([
        ('anthropic', 'Anthropic (Claude)'),
        ('openai_compatible', 'OpenAI-compatible (OpenAI, Groq, OpenRouter, Ollama)'),
    ], string='AI Provider', config_parameter='crm_ai.provider', default='anthropic')
    crm_ai_model = fields.Char(
        string='Model', config_parameter='crm_ai.model', default='claude-haiku-5-5')
    crm_ai_api_key = fields.Char(
        string='API Key', config_parameter='crm_ai.api_key', groups='base.group_system',
        help='Stored in plain text in the database. For production, set the '
             'CRM_AI_API_KEY environment variable instead; it takes priority.')
    crm_ai_base_url = fields.Char(
        string='Base URL', config_parameter='crm_ai.base_url',
        help='For OpenAI-compatible providers, e.g. http://localhost:11434/v1 for Ollama.')
    crm_ai_max_messages = fields.Integer(
        string='Messages sent', config_parameter='crm_ai.max_messages', default=20)
    crm_ai_max_output_tokens = fields.Integer(
        string='Max output tokens', config_parameter='crm_ai.max_output_tokens', default=1200)
    crm_ai_timeout = fields.Integer(
        string='Timeout (seconds)', config_parameter='crm_ai.timeout', default=45)
    crm_ai_price_in = fields.Float(
        string='Price in (USD / 1M tokens)', config_parameter='crm_ai.price_in',
        default=0.10, digits=(12, 4))
    crm_ai_price_out = fields.Float(
        string='Price out (USD / 1M tokens)', config_parameter='crm_ai.price_out',
        default=0.50, digits=(12, 4))
    # Booleans that default to True cannot use config_parameter: unchecking
    # would delete the parameter and the default would silently re-enable it.
    crm_ai_redact = fields.Boolean(string='Redact personal data')
    crm_ai_include_notes = fields.Boolean(string='Include internal notes')

    @api.model
    def get_values(self):
        res = super().get_values()
        icp = self.env['ir.config_parameter'].sudo()
        res['crm_ai_redact'] = icp.get_param('crm_ai.redact', 'True') == 'True'
        res['crm_ai_include_notes'] = icp.get_param('crm_ai.include_notes', 'True') == 'True'
        return res

    def set_values(self):
        super().set_values()
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_param('crm_ai.redact', 'True' if self.crm_ai_redact else 'False')
        icp.set_param('crm_ai.include_notes', 'True' if self.crm_ai_include_notes else 'False')
