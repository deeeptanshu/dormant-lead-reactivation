# Dormant Lead Reactivation Engine

AI-powered pipeline that scans recent company news, scores reactivation urgency, and writes personalised outreach emails for dormant B2B leads — without sounding like a sales bot.

Built as both a runnable Python script and an importable n8n workflow.

## How it works

```
seed_data.json (8 dormant contacts)
        ↓
[1] Fetch News          Serper.dev Google News API — 5 articles per company
        ↓
[2] Signal Triager      Claude: classify signal type, score urgency 1-10
        ↓
[IF] urgency_score >= 7 and signal_type != "none"
        ↓
[3] Context Synthesizer Claude: connect new signal to original engagement
        ↓
[4] Email Writer        Claude: <70 word body, lowercase subject, human tone
        ↓
output/results.json  +  console preview
```

**Signal types detected:** `funding | hiring | product_launch | leadership_change`

**IF gate:** Only contacts with urgency ≥ 7 move to email generation. Low-signal contacts are logged as `skipped`, not silently dropped.

## Quick start

```bash
git clone https://github.com/deeeptanshu/dormant-lead-reactivation
cd dormant-lead-reactivation
pip install -r requirements.txt
cp .env.example .env
# add your keys to .env

python pipeline.py
```

Output is written to `output/results.json` and printed to console.

## n8n workflow

Import `n8n_workflow.json` directly into your n8n instance:

1. Open n8n → **Workflows → Import from file**
2. Select `n8n_workflow.json`
3. Set up two credentials:
   - **Serper API Key** (`httpHeaderAuth`) — from [serper.dev](https://serper.dev)
   - **OpenRouter API Key** (`httpHeaderAuth`) — from [openrouter.ai](https://openrouter.ai)
4. Click **Execute Workflow**

## Contacts (seed data)

| Contact | Title | Company | Original Engagement |
|---|---|---|---|
| Sarah Chen | VP Marketing | Notable Health | Downloaded 'ABM for Healthcare' guide |
| James Okafor | Head of RevOps | Lattice | Attended RevOps/GTM webinar |
| Priya Nair | Director of Demand Gen | Postman | Ghosted after ABM orchestration trial |
| Michael Torres | VP of Sales | Deel | Engaged with outbound automation posts |
| Anna Bergstrom | CMO | Stytch | Downloaded PLG to Enterprise playbook |
| Rahul Mehta | Director of Growth | Chargebee | Cancelled pipeline attribution call |
| Lisa Park | Senior Director, Marketing | Brex | Clicked ICP refinement cold email |
| David Nguyen | Head of GTM Strategy | Runway | Replied to financial close automation DM |

## Email writing rules

- Body ≤ 70 words
- Subject: lowercase, ≤ 6 words, references their world not ours
- Opens with the signal observation, casually
- Bridges to original interest in one sentence
- One soft ask (no calendar links)
- No "hope you're well", "circling back", "just checking in"
- No em dashes

## Environment variables

| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | LLM calls via OpenRouter |
| `SERPER_API_KEY` | Google News via Serper.dev |
| `MODEL` | Model to use (default: `anthropic/claude-sonnet-4-5`) |

## Output format

```json
{
  "contact": "Sarah Chen",
  "title": "VP Marketing",
  "company": "Notable Health",
  "status": "email_ready",
  "urgency_score": 8,
  "signal_type": "funding",
  "best_signal": "Notable Health raised $40M Series B to expand enterprise sales",
  "connection_hypothesis": "A Series B with enterprise focus means she now has budget pressure to prove ABM ROI faster than her original trial timeline allowed.",
  "email": {
    "subject": "notable health's series b",
    "body": "Saw the Series B news — congrats on the enterprise push...\n\n..."
  }
}
```

## Tech stack

- **Claude Sonnet** via OpenRouter — signal classification, context synthesis, email writing
- **Serper.dev** — Google News API for real-time company signals
- **Python + n8n** — runs standalone or as a visual workflow
