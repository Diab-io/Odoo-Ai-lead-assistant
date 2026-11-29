from unittest.mock import patch

from odoo.tests.common import TransactionCase

PROVIDER = 'odoo.addons.crm_ai_lead_assistant.models.crm_ai_provider.CrmAiProvider'

GOOD_BRIEF = {
    'summary': 'The customer wants Odoo Inventory and POS for three outlets.',
    'situation': 'Proposal sent; the customer asked about price and instalments.',
    'next_step': 'Call the customer to discuss instalments.',
    'risks': ['Accountant worried about data migration'],
    'missing_info': ['Go-live date'],
    'sentiment': 'neutral',
    'reply_subject': 'Following up on your proposal',
    'reply_body': 'Hello,\n\nJust checking in on the proposal.\n\nBest regards',
}


def fake_result(**overrides):
    data = dict(GOOD_BRIEF, **overrides)
    return {
        'data': data, 'input_tokens': 3000, 'output_tokens': 700,
        'model': 'claude-haiku-5-5', 'provider': 'anthropic',
    }


class AiBriefCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('crm_ai.api_key', 'sk-test-key')
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Customer', 'email': 'customer@example.com'})
        cls.salesman = cls.env['res.users'].create({
            'name': 'Sam Sales', 'login': 'sam_sales', 'email': 'sam@example.com',
            'groups_id': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('sales_team.group_sale_salesman').id])],
        })
        cls.lead = cls.env['crm.lead'].create({
            'name': 'Big Deal', 'type': 'opportunity', 'partner_id': cls.partner.id,
            'expected_revenue': 12000, 'user_id': cls.salesman.id,
            'description': '<p>Call me on +234 803 123 4567 or mail a@b.com</p>',
        })

    def _post(self, lead, body, message_type='comment', subtype='mail.mt_comment', author=None):
        return self.env['mail.message'].create({
            'model': 'crm.lead', 'res_id': lead.id, 'body': body,
            'message_type': message_type,
            'subtype_id': self.env.ref(subtype).id,
            'author_id': (author or self.partner).id,
        })

    def _brief(self, lead=None, **overrides):
        lead = lead or self.lead
        with patch(PROVIDER + '._generate', return_value=fake_result(**overrides)) as gen:
            action = lead.action_ai_brief()
        return action, gen
