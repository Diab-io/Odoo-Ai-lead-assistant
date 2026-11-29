# Privacy note for data protection officers

**Module:** AI Lead Assistant (`crm_ai_lead_assistant`)

## What is sent, and when
Only when a user clicks **AI Brief** on a lead: the lead name, customer and company name, stage, expected revenue, probability, tags, salesperson, team, description, upcoming activity summaries and up to N (default 20) recent emails and notes, each cut to 1,500 characters. Email addresses, phone numbers and street addresses are not included.

## Redaction
With **Redact personal data** on (default), email addresses, phone numbers and card-like numbers found in free text are replaced by placeholders (`[EMAIL]`, `[PHONE]`, `[CARD]`) before the request leaves Odoo. Names in free text are not removed. Internal notes can be excluded.

## Where it goes
To the provider configured by an administrator: Anthropic, an OpenAI-compatible service, or a server you run yourself (for example Ollama), in which case no data leaves your infrastructure.

## What is stored
- On the lead: the generated brief (plain text), time, user, model.
- In the audit log: lead, user, model, status, token counts, estimated cost, duration, error text. Prompts and replies are not stored in the log.
- The API key is stored in the database in plain text unless the `CRM_AI_API_KEY` environment variable is used.

## Automated decisions
None. The module does not send messages, move stages or score customers. A person reads and sends every draft.

## Your responsibilities as controller
- Confirm a lawful basis and, for cross-border transfers (NDPA/GAID in Nigeria, GDPR in the EU), the transfer mechanism.
- Review the provider's current terms on API data retention and training.
- Restrict the Odoo settings page and server access.
