import json
import logging
import time

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext, plaintext2html

from . import crm_ai_prompt as prompt
from .crm_ai_provider import CrmAiError

_logger = logging.getLogger(__name__)

MESSAGE_CHAR_LIMIT = 1500


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # Model output is untrusted: keep it in plain Text/Char fields, never Html.
    ai_summary = fields.Text(string='Summary', copy=False, readonly=True)
    ai_situation = fields.Text(string='Current Situation', copy=False, readonly=True)
    ai_next_step = fields.Char(string='Recommended Next Step', copy=False, readonly=True)
    ai_risks = fields.Text(string='Risks', copy=False, readonly=True)
    ai_missing_info = fields.Text(string='Missing Information', copy=False, readonly=True)
    ai_sentiment = fields.Selection([
        ('positive', 'Positive'),
        ('neutral', 'Neutral'),
        ('negative', 'Negative'),
        ('unclear', 'Unclear'),
    ], string='Sentiment', copy=False, readonly=True)
    ai_reply_subject = fields.Char(string='Draft Subject', copy=False, readonly=True)
    ai_reply_body = fields.Text(string='Draft Reply', copy=False, readonly=True)
    ai_brief_date = fields.Datetime(string='Brief Date', copy=False, readonly=True)
    ai_brief_user_id = fields.Many2one(
        'res.users', string='Brief By', copy=False, readonly=True)
    ai_brief_model = fields.Char(string='Brief Model', copy=False, readonly=True)
    ai_brief_stale = fields.Boolean(
        string='Brief Out of Date', compute='_compute_ai_brief_stale')
    ai_is_configured = fields.Boolean(compute='_compute_ai_is_configured')

    # ------------------------------------------------------------------
    # computes
    # ------------------------------------------------------------------
    @api.depends('ai_brief_date')
    def _compute_ai_brief_stale(self):
        Message = self.env['mail.message']
        for lead in self:
            if not lead.ai_brief_date or not lead.id:
                lead.ai_brief_stale = False
                continue
            lead.ai_brief_stale = bool(Message.search_count([
                ('model', '=', 'crm.lead'),
                ('res_id', '=', lead.id),
                ('message_type', 'in', ('email', 'comment')),
                ('date', '>', lead.ai_brief_date),
            ], limit=1))

    def _compute_ai_is_configured(self):
        configured = self.env['crm.ai.provider']._is_configured()
        for lead in self:
            lead.ai_is_configured = configured

    # ------------------------------------------------------------------
    # payload
    # ------------------------------------------------------------------
    def _ai_redact(self, text):
        return prompt.redact(text)

    def _ai_clean_text(self, text, cfg, limit=None):
        text = html2plaintext(text or '').strip()
        if cfg['redact']:
            text = self._ai_redact(text)
        text = prompt.sanitize_for_prompt(text)
        return text[:limit] if limit else text

    def _ai_message_label(self, message):
        if message.subtype_id and message.subtype_id.internal:
            return 'internal note'
        if message.author_id.user_ids.filtered(lambda u: not u.share):
            return 'staff'
        return 'customer'

    def _ai_build_payload(self, cfg=None):
        """Collect the data sent to the model. Email addresses, phone numbers
        and street addresses are deliberately left out."""
        self.ensure_one()
        cfg = cfg or self.env['crm.ai.provider']._get_config()
        domain = [
            ('model', '=', 'crm.lead'),
            ('res_id', '=', self.id),
            ('message_type', 'in', ('email', 'comment')),
        ]
        if not cfg['include_notes']:
            domain.append(('subtype_id.internal', '=', False))
        messages = self.env['mail.message'].search(
            domain, order='date desc, id desc', limit=max(cfg['max_messages'], 0))
        activities = [{
            'type': act.activity_type_id.name or '',
            'summary': self._ai_clean_text(act.summary, cfg, 200),
            'due': fields.Date.to_string(act.date_deadline),
        } for act in self.activity_ids[:5]]
        data = {
            'name': self._ai_clean_text(self.name, cfg, 200),
            'type': self.type,
            'customer': self.partner_id.name or self.contact_name or '',
            'company': self.partner_name or self.partner_id.commercial_company_name or '',
            'stage': self.stage_id.name or '',
            'expected_revenue': self.expected_revenue,
            'currency': self.company_currency.name or '',
            'probability': self.probability,
            'tags': self.tag_ids.mapped('name'),
            'salesperson': self.user_id.name or '',
            'team': self.team_id.name or '',
            'description': self._ai_clean_text(self.description, cfg, 3000),
            'upcoming_activities': activities,
            'messages': [{
                'date': fields.Datetime.to_string(m.date),
                'from': self._ai_message_label(m),
                'text': self._ai_clean_text(m.body, cfg, MESSAGE_CHAR_LIMIT),
            } for m in reversed(messages)],  # oldest first
        }
        return data

    def _ai_language(self):
        self.ensure_one()
        lang = self.lang_id
        if not lang:
            code = self.partner_id.lang or self.company_id.partner_id.lang or self.env.user.lang
            lang = self.env['res.lang']._lang_get(code) if code else self.env['res.lang']
        return lang.name or 'English'

    def _ai_build_prompt(self, cfg=None):
        self.ensure_one()
        payload = self._ai_build_payload(cfg)
        system = prompt.build_system_prompt(
            self._ai_language(), self.user_id.name or self.env.user.name)
        user_content = '<lead_data>\n%s\n</lead_data>' % json.dumps(
            payload, ensure_ascii=False, indent=1, default=str)
        return system, user_content

    # ------------------------------------------------------------------
    # actions
    # ------------------------------------------------------------------
    def _ai_notify(self, message, kind='success', next_action=None):
        params = {
            'title': _('AI Brief'),
            'message': message,
            'type': kind,
            'sticky': kind == 'danger',
        }
        if next_action:
            params['next'] = next_action
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': params}

    def _ai_write_log(self, status, cfg, started, result=None, error=None):
        result = result or {}
        in_tok = result.get('input_tokens', 0)
        out_tok = result.get('output_tokens', 0)
        cost = (in_tok * cfg['price_in'] + out_tok * cfg['price_out']) / 1_000_000
        # sudo: regular users may read their logs but never write them.
        return self.env['crm.ai.log'].sudo().create({
            'lead_id': self.id,
            'user_id': self.env.user.id,
            'provider': cfg['provider'],
            'model_name': result.get('model') or cfg['model'],
            'status': status,
            'input_tokens': in_tok,
            'output_tokens': out_tok,
            'cost_estimate': cost,
            'duration_ms': int((time.monotonic() - started) * 1000),
            'error_message': error or False,
        })

    def action_ai_brief(self):
        self.ensure_one()
        # Explicit check: the writes below use sudo(), so a user must not be
        # able to brief a lead they cannot edit.
        self.check_access('write')
        if not self.active:
            raise UserError(_('Archived leads cannot be briefed.'))
        provider = self.env['crm.ai.provider']
        cfg = provider._get_config()
        started = time.monotonic()
        result = None
        try:
            system, user_content = self._ai_build_prompt(cfg)
            result = provider._generate(system, user_content, prompt.BRIEF_SCHEMA)
            try:
                brief = prompt.validate_brief(result['data'])
            except prompt.BriefValidationError as exc:
                raise CrmAiError(
                    _('The AI could not produce a brief for this lead.'), 'invalid output: %s' % exc)
        except CrmAiError as exc:
            # Do not raise: a UserError would roll back the failed log row.
            _logger.warning('AI brief failed for lead %s: %s', self.id, exc.technical)
            self._ai_write_log('failed', cfg, started, result=result, error=exc.technical)
            return self._ai_notify(exc.user_message, 'danger')
        self.sudo().write({
            'ai_summary': brief['summary'],
            'ai_situation': brief['situation'],
            'ai_next_step': brief['next_step'],
            'ai_risks': '\n'.join(brief['risks']),
            'ai_missing_info': '\n'.join(brief['missing_info']),
            'ai_sentiment': brief['sentiment'],
            'ai_reply_subject': brief['reply_subject'],
            'ai_reply_body': brief['reply_body'],
            'ai_brief_date': fields.Datetime.now(),
            'ai_brief_user_id': self.env.user.id,
            'ai_brief_model': result.get('model') or cfg['model'],
        })
        self._ai_write_log('success', cfg, started, result=result)
        return self._ai_notify(
            _('Brief ready.'), 'success',
            next_action={'type': 'ir.actions.client', 'tag': 'reload'})

    def action_ai_use_draft(self):
        """Open the standard composer with the draft. Nothing is sent here."""
        self.ensure_one()
        if not self.ai_reply_body:
            raise UserError(_('There is no draft yet. Click "AI Brief" first.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Compose Email'),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {
                'default_model': 'crm.lead',
                'default_res_ids': self.ids,
                'default_composition_mode': 'comment',
                'default_subject': self.ai_reply_subject or '',
                'default_body': plaintext2html(self.ai_reply_body),
                'default_partner_ids': self.partner_id.ids,
            },
        }
