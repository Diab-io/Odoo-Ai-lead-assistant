from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import AiBriefCase


@tagged('post_install', '-at_install')
class TestSecurity(AiBriefCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other = cls.env['res.users'].create({
            'name': 'Olu Other', 'login': 'olu_other', 'email': 'olu@example.com',
            'groups_id': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('sales_team.group_sale_salesman').id])],
        })

    def test_cannot_brief_others_lead(self):
        with self.assertRaises(AccessError):
            self.lead.with_user(self.other).action_ai_brief()

    def test_own_logs_only(self):
        mine = self.lead.with_user(self.salesman)
        self._brief(lead=mine)
        logs_other = self.env['crm.ai.log'].with_user(self.other).search([])
        self.assertFalse(logs_other)
        logs_mine = self.env['crm.ai.log'].with_user(self.salesman).search([])
        self.assertEqual(len(logs_mine), 1)

    def test_all_leads_group_sees_all_logs(self):
        self._brief(lead=self.lead.with_user(self.salesman))
        self.other.groups_id = [(4, self.env.ref('sales_team.group_sale_salesman_all_leads').id)]
        self.assertEqual(len(self.env['crm.ai.log'].with_user(self.other).search([])), 1)

    def test_user_cannot_write_or_delete_logs(self):
        self._brief(lead=self.lead.with_user(self.salesman))
        log = self.env['crm.ai.log'].with_user(self.salesman).search([])
        with self.assertRaises(AccessError):
            log.write({'status': 'failed'})
        with self.assertRaises(AccessError):
            log.unlink()

    def test_api_key_hidden_from_non_admin(self):
        field = self.env['res.config.settings']._fields['crm_ai_api_key']
        self.assertEqual(field.groups, 'base.group_system')
        params = self.env['ir.config_parameter'].with_user(self.salesman)
        with self.assertRaises(AccessError):
            params.search([('key', '=', 'crm_ai.api_key')])

    def test_multi_company(self):
        company_b = self.env['res.company'].create({'name': 'Company B'})
        user_a = self.salesman
        user_a.company_ids = [(4, company_b.id)]
        lead_b = self.env['crm.lead'].with_company(company_b).create({
            'name': 'Deal B', 'company_id': company_b.id, 'user_id': user_a.id})
        self._brief(lead=lead_b.with_user(user_a).with_company(company_b))
        user_a_only = user_a.with_context(allowed_company_ids=[self.env.company.id])
        logs = self.env['crm.ai.log'].with_user(user_a_only).with_context(
            allowed_company_ids=[self.env.company.id]).search([('lead_id', '=', lead_b.id)])
        self.assertFalse(logs)
