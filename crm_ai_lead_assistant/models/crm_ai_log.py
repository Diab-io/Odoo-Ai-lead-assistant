from odoo import api, fields, models


class CrmAiLog(models.Model):
    _name = 'crm.ai.log'
    _description = 'AI Brief Log'
    _order = 'id desc'

    lead_id = fields.Many2one('crm.lead', string='Lead', ondelete='cascade', index=True, required=True)
    user_id = fields.Many2one('res.users', string='User', default=lambda self: self.env.user, index=True)
    company_id = fields.Many2one(
        'res.company', related='lead_id.company_id', store=True, index=True)
    provider = fields.Selection([
        ('anthropic', 'Anthropic'),
        ('openai_compatible', 'OpenAI-compatible'),
    ], string='Provider')
    model_name = fields.Char(string='Model')
    status = fields.Selection([
        ('success', 'Success'),
        ('failed', 'Failed'),
    ], required=True, index=True)
    input_tokens = fields.Integer()
    output_tokens = fields.Integer()
    cost_estimate = fields.Float(string='Estimated cost (USD)', digits=(12, 6))
    duration_ms = fields.Integer(string='Duration (ms)')
    error_message = fields.Text()

    @api.depends('lead_id', 'status', 'create_date')
    def _compute_display_name(self):
        for log in self:
            log.display_name = '%s - %s' % (log.lead_id.display_name or '', log.status or '')
