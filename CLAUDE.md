# Project notes for Claude Code

Odoo 18 module `crm_ai_lead_assistant` (CRM AI briefs). Plan lives in the README and docs/.

Rules that must keep holding:
- Never send email or change stages automatically. The only outbound action is opening the composer.
- Model output is untrusted: store in Text/Char fields only, never Html or Markup.
- On failure, `action_ai_brief` must write a failed log row and return a danger notification; it must NOT raise (a raise rolls back the log row).
- Odoo 18 syntax: `<list>` not `<tree>`, `invisible="expr"` not `attrs`.
- All tests mock the provider (no network, no key). Run:
  `odoo-bin -d test -i crm_ai_lead_assistant --test-tags /crm_ai_lead_assistant --stop-after-init`
- Pure logic (prompt, schema, redaction, validation) lives in `models/crm_ai_prompt.py` with no Odoo imports.

Sub-agents (see `.claude/agents/`): `odoo-reviewer` (read-only review), `odoo-tester` (run/fix tests).
