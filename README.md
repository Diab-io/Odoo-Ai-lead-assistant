# Odoo AI Lead Assistant (`crm_ai_lead_assistant`)

An Odoo 18 module that adds an **AI Brief** button to every CRM lead and opportunity. One click reads the lead and its recent chatter, sends a redacted copy to an AI model, and returns:

- a 2 to 4 sentence summary and the current situation
- one recommended next step
- up to 3 risks and a list of missing information
- the customer's sentiment
- a **reply draft in the customer's language**, which opens in Odoo's normal email composer

**A human always reviews and sends. The module never sends email, changes stages or scores customers on its own.**

Works on Odoo **Community and Enterprise** (it depends only on `crm` and `mail`). It needs Python add-ons, so it runs on Odoo.sh and self-hosted installs, **not on Odoo Online**.

## Why this one

Most "AI for CRM" add-ons stop at "call the model, show text". This one is built for the questions a careful buyer asks:

| Concern | What the module does |
|---|---|
| Personal data leaving the server | Emails, phone numbers (incl. `+234` formats) and card-like numbers are replaced by `[EMAIL]`, `[PHONE]`, `[CARD]` before sending (on by default) |
| Data must stay in-house | Point it at a local OpenAI-compatible server such as Ollama |
| Who called the AI, what did it cost | Audit log per call: user, model, tokens, estimated cost, duration, error |
| Is the brief still current | "New activity since this brief" badge |
| Customer writes in French / Yoruba | Draft is written in the lead's language |
| Prompt injection | See [Security](#security-and-privacy) |
| Does it have tests | 35 offline tests, provider mocked |

## Install

1. Copy `crm_ai_lead_assistant/` into your addons path (or use the Docker demo below).
2. Restart Odoo, enable developer mode, **Apps → Update Apps List**, install **AI Lead Assistant**.
3. **Settings → CRM → AI Brief**: choose a provider, model and API key.

No extra Python packages are needed (Odoo already ships `requests`).

### Providers

| Provider | Settings |
|---|---|
| **Anthropic** (default) | Provider `Anthropic`, model `claude-haiku-5-5` (or `claude-sonnet-5-5` for higher quality), API key from the [Claude Console](https://console.anthropic.com). A Claude Pro/Max subscription does **not** include API access; you need prepaid API credit. |
| **OpenAI-compatible** | Provider `OpenAI-compatible`, base URL (empty = OpenAI; `https://api.groq.com/openai/v1`; `https://openrouter.ai/api/v1`), model name, key |
| **Local (Ollama)** | Provider `OpenAI-compatible`, base URL `http://localhost:11434/v1`, model e.g. `llama3.1`, no key needed. Nothing leaves your network. |

Model names are free text, so new models need no code change. Set the per-million-token prices in settings to keep the cost estimate right.

### API key storage

The key field is visible to `base.group_system` only, but `ir.config_parameter` stores it **in plain text in the database**. For production set the environment variable instead; it takes priority:

```bash
export CRM_AI_API_KEY=sk-ant-...
```

The key, request headers and error bodies are never logged.

## Using it

1. Open a lead or opportunity and click **AI Brief** (header; hidden on archived leads and until the module is configured).
2. The **AI Brief** tab fills in. Click **Use this draft** to open the standard composer with the draft; edit and send it yourself.
3. If a customer email or note arrives later, the tab shows **New activity since this brief**; click the button again to refresh.
4. **CRM → Configuration → AI Brief Logs** (Sales managers) shows every call with tokens and cost.

Failures (no key, 401, rate limit, timeout, cut-off or invalid output, refusal) show a clear message, write a `failed` log row and **leave the previous brief untouched**.

## Settings reference

| Setting | Default |
|---|---|
| Provider / model | `anthropic` / `claude-haiku-5-5` |
| API key | empty (`CRM_AI_API_KEY` env var wins) |
| Base URL | empty (OpenAI-compatible only) |
| Messages sent | 20 most recent |
| Include internal notes | on |
| Redact personal data | on |
| Max output tokens | 1200 |
| Timeout | 45 s (keep well below Odoo's `limit_time_real`, 120 s) |
| Price in / out (USD per 1M tokens) | 0.10 / 0.50 |

## Security and privacy

- **Access:** the button needs write access on the lead (explicit `check_access('write')` before any `sudo()` write). Users see only their own logs; "all documents" users, managers and admins see all logs in their companies (multi-company rule). Nobody below system admin can edit or delete logs.
- **Data minimisation:** only the fields listed in `_ai_build_payload` are sent. Email addresses, phone numbers and street addresses are not included; redaction cleans the free text.
- **Prompt injection:** customer emails are untrusted. (1) Lead data sits inside `<lead_data>` tags and the system prompt says it is data, not instructions (the closing tag is stripped from customer text); (2) output is fixed to a JSON schema and re-validated in Python; (3) output is stored in plain `Text`/`Char` fields and never rendered as HTML; (4) a human reads the draft before it is sent.
- **Human in the loop:** no automatic email, stage change or scoring, which avoids automated decision-making about people.
- **Log contents:** counts and cost only. Prompts and replies are not stored there.
- **Cross-border transfer:** sending lead data to a provider abroad can be a regulated transfer (for example under Nigeria's NDPA or the GDPR). The client, as data controller, is responsible; see [docs/PRIVACY.md](docs/PRIVACY.md) for a note you can hand to a data protection officer. Use the Ollama option to avoid it.
- **Provider terms:** before each client goes live, check the chosen provider's current API data-retention and training terms.

## Architecture

```
crm_ai_lead_assistant/
├── models/
│   ├── crm_ai_prompt.py      # system prompt, JSON schema, redaction, validation (pure Python)
│   ├── crm_ai_provider.py    # crm.ai.provider: Anthropic + OpenAI-compatible, retry, error mapping
│   ├── crm_lead.py           # fields, payload builder, action_ai_brief, action_ai_use_draft
│   ├── crm_ai_log.py         # crm.ai.log audit log
│   └── res_config_settings.py
├── views/ security/ demo/ static/description/
└── tests/                    # provider mocked: no network, no key
```

- One click makes one synchronous call (default 45 s timeout). One retry after 2 s on HTTP 429/529/5xx; never on 400/401.
- Anthropic: `POST /v1/messages` with `output_config.format = json_schema`. OpenAI-compatible: `POST {base_url}/chat/completions` with `json_schema`, falling back to `json_object` if the server rejects it.
- On failure the action returns a red notification instead of raising, because a `UserError` would roll back the failed log row.

## Tests

All tests mock the provider, so they run offline and cost nothing.

```bash
odoo-bin -d test_db --addons-path=<odoo>/addons,. -i crm_ai_lead_assistant \
  --test-tags /crm_ai_lead_assistant --stop-after-init
```

Covers: happy path, payload content and limits, language, missing key, invalid JSON / schema violations (old brief kept), truncated output, retry logic, OpenAI-compatible and `json_object` fallback, stale flag, "use draft", plain-text output safety, redaction, access rules, own-only logs and multi-company.

CI (`.github/workflows/tests.yml`) runs the same suite on every push.

## Demo

```bash
docker compose up -d     # Odoo 18 + Postgres, module mounted
```

Open http://localhost:8069, create a database **with demo data**, install the module. Demo data adds the opportunity *Lagos Fresh Foods: Odoo Inventory + POS rollout* (₦12,000,000, six chatter messages including an accountant worried about migration and a 10-day silence) and a French lead. See [docs/DEMO.md](docs/DEMO.md) for the 60-second script and manual checks.

## Cost

About 3,000 input and 700 output tokens per brief (estimates; check the audit log after your first runs). On Claude Haiku 5.5 at $0.10 / $0.50 per million tokens that is roughly **$0.0007 per brief, about $1.40 for 2,200 briefs a month**. Sonnet 5.5 is roughly 20x that; Ollama has no per-call fee. Check current provider pricing before quoting a client.

## Roadmap (only if a client asks)

Bulk overnight briefs, 0 to 100 lead score for Community, per-team prompt templates, brief history, helpdesk/project ports, monthly spend cap, Odoo 19 port.

## Licence

LGPL-3. See [LICENSE](LICENSE). Build and use this on your own time and equipment; it contains no client or employer code.
