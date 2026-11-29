import json
import logging
import os
import time

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

ANTHROPIC_URL = 'https://api.anthropic.com/v1/messages'
ANTHROPIC_VERSION = '2023-06-01'
DEFAULT_OPENAI_BASE = 'https://api.openai.com/v1'
RETRY_STATUSES = (429, 529)
RETRY_DELAY = 2  # seconds


class CrmAiError(Exception):
    """A failure with a message that is safe to show to the user."""

    def __init__(self, user_message, technical=None):
        super().__init__(user_message)
        self.user_message = user_message
        self.technical = technical or user_message


def _to_bool(value, default):
    if value in (None, False, ''):
        return default
    return str(value).lower() in ('true', '1', 'yes')


class CrmAiProvider(models.AbstractModel):
    _name = 'crm.ai.provider'
    _description = 'AI Provider Layer'

    # ------------------------------------------------------------------
    # configuration
    # ------------------------------------------------------------------
    @api.model
    def _get_config(self):
        icp = self.env['ir.config_parameter'].sudo()
        get = icp.get_param

        def _num(key, default, cast):
            try:
                return cast(get(key, default))
            except (TypeError, ValueError):
                return cast(default)

        return {
            'provider': get('crm_ai.provider', 'anthropic') or 'anthropic',
            'model': get('crm_ai.model', 'claude-haiku-5-5') or 'claude-haiku-5-5',
            # An environment variable wins: better for Odoo.sh and Docker.
            'api_key': os.environ.get('CRM_AI_API_KEY') or get('crm_ai.api_key', '') or '',
            'base_url': (get('crm_ai.base_url', '') or '').strip().rstrip('/'),
            'max_messages': _num('crm_ai.max_messages', 20, int),
            'include_notes': _to_bool(get('crm_ai.include_notes'), True),
            'redact': _to_bool(get('crm_ai.redact'), True),
            'max_output_tokens': _num('crm_ai.max_output_tokens', 1200, int),
            'timeout': _num('crm_ai.timeout', 45, int),
            'price_in': _num('crm_ai.price_in', 0.10, float),
            'price_out': _num('crm_ai.price_out', 0.50, float),
        }

    @api.model
    def _is_configured(self):
        cfg = self._get_config()
        if cfg['api_key']:
            return True
        # A local OpenAI-compatible server (e.g. Ollama) needs no key.
        return cfg['provider'] == 'openai_compatible' and bool(cfg['base_url'])

    # ------------------------------------------------------------------
    # public entry point
    # ------------------------------------------------------------------
    @api.model
    def _generate(self, system, user_content, schema):
        """Call the configured provider.

        Returns {'data': dict, 'input_tokens': int, 'output_tokens': int,
        'model': str, 'provider': str}. Raises CrmAiError on any failure.
        """
        cfg = self._get_config()
        if not self._is_configured():
            raise CrmAiError(
                'AI Brief is not set up yet. Ask an administrator to add an API key in Settings.',
                'no api key')
        if cfg['provider'] == 'openai_compatible':
            result = self._call_openai_compatible(cfg, system, user_content, schema)
        else:
            result = self._call_anthropic(cfg, system, user_content, schema)
        result['provider'] = cfg['provider']
        return result

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    @api.model
    def _post_json(self, url, headers, body, timeout):
        """POST with one retry on 429/529/5xx. Never retries 400/401.

        Never logs headers or response bodies (they could echo the key).
        """
        attempts = 0
        while True:
            attempts += 1
            try:
                response = requests.post(url, headers=headers, json=body, timeout=timeout)
            except requests.Timeout:
                raise CrmAiError('The AI service took too long to respond.', 'timeout')
            except requests.RequestException as exc:
                raise CrmAiError('Could not reach the AI service.', type(exc).__name__)
            status = response.status_code
            retryable = status in RETRY_STATUSES or 500 <= status < 600
            if retryable and attempts == 1:
                time.sleep(RETRY_DELAY)
                continue
            return response

    @api.model
    def _raise_for_status(self, response):
        status = response.status_code
        if status < 400:
            return
        if status in (401, 403):
            raise CrmAiError('The AI provider rejected the API key.', 'HTTP %s' % status)
        if status in RETRY_STATUSES or status >= 500:
            raise CrmAiError('The AI service is busy. Try again in a minute.', 'HTTP %s' % status)
        raise CrmAiError('The AI provider rejected the request.', 'HTTP %s' % status)

    @api.model
    def _parse_json(self, text):
        text = (text or '').strip()
        if text.startswith('```'):  # some local models wrap JSON in a code fence
            text = text.strip('`')
            if text.lower().startswith('json'):
                text = text[4:]
        try:
            return json.loads(text)
        except ValueError:
            raise CrmAiError('The AI could not produce a brief for this lead.', 'invalid json')

    # ------------------------------------------------------------------
    # Anthropic
    # ------------------------------------------------------------------
    @api.model
    def _call_anthropic(self, cfg, system, user_content, schema):
        url = cfg['base_url'] and cfg['base_url'] + '/v1/messages' or ANTHROPIC_URL
        headers = {
            'x-api-key': cfg['api_key'],
            'anthropic-version': ANTHROPIC_VERSION,
            'content-type': 'application/json',
        }
        body = {
            'model': cfg['model'],
            'max_tokens': cfg['max_output_tokens'],
            'system': system,
            'messages': [{'role': 'user', 'content': user_content}],
            'output_config': {'format': {'type': 'json_schema', 'schema': schema}},
        }
        response = self._post_json(url, headers, body, cfg['timeout'])
        self._raise_for_status(response)
        payload = response.json()
        stop_reason = payload.get('stop_reason')
        if stop_reason == 'max_tokens':
            raise CrmAiError(
                'The brief was too long. Increase the output limit in Settings.', 'max_tokens')
        if stop_reason == 'refusal':
            raise CrmAiError('The AI could not produce a brief for this lead.', 'refusal')
        content = payload.get('content') or []
        text = content and content[0].get('text') or ''
        usage = payload.get('usage') or {}
        return {
            'data': self._parse_json(text),
            'input_tokens': usage.get('input_tokens', 0),
            'output_tokens': usage.get('output_tokens', 0),
            'model': payload.get('model') or cfg['model'],
        }

    # ------------------------------------------------------------------
    # OpenAI-compatible (OpenAI, Groq, OpenRouter, Ollama...)
    # ------------------------------------------------------------------
    @api.model
    def _call_openai_compatible(self, cfg, system, user_content, schema):
        url = (cfg['base_url'] or DEFAULT_OPENAI_BASE) + '/chat/completions'
        headers = {'content-type': 'application/json'}
        if cfg['api_key']:
            headers['authorization'] = 'Bearer ' + cfg['api_key']
        body = {
            'model': cfg['model'],
            'max_tokens': cfg['max_output_tokens'],
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': user_content},
            ],
            'response_format': {
                'type': 'json_schema',
                'json_schema': {'name': 'lead_brief', 'schema': schema, 'strict': True},
            },
        }
        response = self._post_json(url, headers, body, cfg['timeout'])
        if response.status_code == 400:
            # The server may not support json_schema: fall back to json_object.
            body['response_format'] = {'type': 'json_object'}
            body['messages'][0]['content'] = system + (
                '\n\nReturn a JSON object with exactly these keys: %s.'
                % ', '.join(schema['required']))
            response = self._post_json(url, headers, body, cfg['timeout'])
        self._raise_for_status(response)
        payload = response.json()
        choices = payload.get('choices') or []
        if not choices:
            raise CrmAiError('The AI could not produce a brief for this lead.', 'no choices')
        choice = choices[0]
        if choice.get('finish_reason') == 'length':
            raise CrmAiError(
                'The brief was too long. Increase the output limit in Settings.', 'length')
        message = choice.get('message') or {}
        if message.get('refusal'):
            raise CrmAiError('The AI could not produce a brief for this lead.', 'refusal')
        usage = payload.get('usage') or {}
        return {
            'data': self._parse_json(message.get('content')),
            'input_tokens': usage.get('prompt_tokens', 0),
            'output_tokens': usage.get('completion_tokens', 0),
            'model': payload.get('model') or cfg['model'],
        }
