#!/usr/bin/env python3
"""
Dormant Lead Reactivation Pipeline
Replicates the 10-node n8n workflow as a standalone Python runner.

Flow:
  seed_data → loop contacts → fetch news (Serper) →
  Stage 1: Signal Triager →
  IF urgency_score >= 7 →
  Stage 2: Context Synthesizer →
  Stage 3: Email Writer →
  final output (JSON + console)
"""

import json
import os
import re
import time
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")
MODEL = os.getenv("MODEL", "anthropic/claude-sonnet-4-5")

BASE_DIR = Path(__file__).parent
CONFIG_DIR = BASE_DIR / "config"
OUTPUT_DIR = BASE_DIR / "output"
OUTPUT_DIR.mkdir(exist_ok=True)


def load_json(path):
    with open(path) as f:
        return json.load(f)


def call_claude(system: str, user: str, max_tokens: int) -> str:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set")
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": MODEL,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()


def fetch_news(company: str) -> list[dict]:
    """Node 4: HTTP Request to Serper.dev Google News API."""
    if not SERPER_API_KEY:
        print(f"  [WARN] SERPER_API_KEY not set — skipping news fetch for {company}")
        return []
    resp = requests.post(
        "https://google.serper.dev/news",
        headers={
            "X-API-KEY": SERPER_API_KEY,
            "Content-Type": "application/json",
        },
        json={"q": company, "num": 5},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("news", [])


def parse_json_response(raw: str) -> dict:
    """Strip markdown fences if present and parse JSON."""
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("```").strip()
    return json.loads(cleaned)


def run_stage1(contact: dict, news: list, prompts: dict) -> dict | None:
    """Node 5+6: Signal Triager — returns parsed dict or None on failure."""
    cfg = prompts["stage1_signal_triager"]
    news_json = json.dumps(
        [{"title": n.get("title"), "snippet": n.get("snippet"), "date": n.get("date")} for n in news],
        indent=2,
    )
    user_prompt = (
        cfg["user"]
        .replace("{contact_name}", contact["contact_name"])
        .replace("{title}", contact["title"])
        .replace("{company}", contact["company"])
        .replace("{first_touch_context}", contact["first_touch_context"])
        .replace("{news_json}", news_json)
    )
    raw = call_claude(cfg["system"], user_prompt, cfg["max_tokens"])
    try:
        return parse_json_response(raw)
    except json.JSONDecodeError:
        print(f"  [ERROR] Stage 1 parse failed for {contact['contact_name']}: {raw[:200]}")
        return None


def run_stage2(contact: dict, stage1: dict, prompts: dict) -> dict | None:
    """Node 8: Context Synthesizer."""
    cfg = prompts["stage2_context_synthesizer"]
    user_prompt = (
        cfg["user"]
        .replace("{first_touch_context}", contact["first_touch_context"])
        .replace("{best_signal}", stage1["best_signal"])
        .replace("{signal_type}", stage1["signal_type"])
        .replace("{reactivation_relevance}", stage1["reactivation_relevance"])
    )
    raw = call_claude(cfg["system"], user_prompt, cfg["max_tokens"])
    try:
        return parse_json_response(raw)
    except json.JSONDecodeError:
        print(f"  [ERROR] Stage 2 parse failed for {contact['contact_name']}: {raw[:200]}")
        return None


def run_stage3(contact: dict, stage1: dict, stage2: dict, prompts: dict) -> str:
    """Node 9: Email Writer."""
    cfg = prompts["stage3_email_writer"]
    user_prompt = (
        cfg["user"]
        .replace("{contact_name}", contact["contact_name"])
        .replace("{title}", contact["title"])
        .replace("{company}", contact["company"])
        .replace("{first_touch_context}", contact["first_touch_context"])
        .replace("{best_signal}", stage1["best_signal"])
        .replace("{connection_hypothesis}", stage2["connection_hypothesis"])
    )
    return call_claude(cfg["system"], user_prompt, cfg["max_tokens"])


def process_contact(contact: dict, prompts: dict) -> dict:
    name = contact["contact_name"]
    company = contact["company"]
    print(f"\n→ {name} ({contact['title']} @ {company})")

    # Node 4: fetch news
    print("  Fetching news...")
    try:
        news = fetch_news(company)
        print(f"  {len(news)} articles found")
    except Exception as e:
        print(f"  [ERROR] News fetch failed: {e}")
        news = []

    # Node 5+6: Stage 1
    print("  Running Stage 1 (Signal Triager)...")
    stage1 = run_stage1(contact, news, prompts)
    if not stage1:
        return {"contact": name, "status": "stage1_failed"}

    urgency = stage1.get("urgency_score", 0)
    signal_type = stage1.get("signal_type", "none")
    print(f"  Signal: {signal_type} | Urgency: {urgency}/10")

    # Node 7: IF gate
    if urgency < 7 or signal_type == "none":
        print(f"  Skipped — urgency {urgency} < 7 or no signal")
        return {
            "contact": name,
            "company": company,
            "status": "skipped",
            "urgency_score": urgency,
            "signal_type": signal_type,
            "best_signal": stage1.get("best_signal"),
        }

    # Node 8: Stage 2
    print("  Running Stage 2 (Context Synthesizer)...")
    stage2 = run_stage2(contact, stage1, prompts)
    if not stage2:
        return {"contact": name, "status": "stage2_failed"}

    if stage2.get("do_not_send"):
        print("  Stage 2 flagged do_not_send=true")
        return {
            "contact": name,
            "company": company,
            "status": "do_not_send",
            "reason": stage2.get("connection_hypothesis"),
        }

    # Node 9: Stage 3
    print("  Running Stage 3 (Email Writer)...")
    email_raw = run_stage3(contact, stage1, stage2, prompts)

    # Parse subject and body from the fixed format: "SUBJECT: ...\n\nBODY:\n..."
    subject, body = "", ""
    m_subject = re.search(r"SUBJECT:\s*(.+)", email_raw)
    m_body = re.search(r"BODY:\s*(.+)", email_raw, re.DOTALL)
    if m_subject:
        subject = m_subject.group(1).strip()
    if m_body:
        body = m_body.group(1).strip()

    print(f"  Subject: {subject}")

    return {
        "contact": name,
        "title": contact["title"],
        "company": company,
        "status": "email_ready",
        "urgency_score": urgency,
        "signal_type": signal_type,
        "best_signal": stage1.get("best_signal"),
        "connection_hypothesis": stage2.get("connection_hypothesis"),
        "email": {
            "subject": subject,
            "body": body,
        },
    }


def main():
    prompts = load_json(CONFIG_DIR / "prompts.json")
    contacts = load_json(CONFIG_DIR / "seed_data.json")

    print(f"Dormant Lead Reactivation — {len(contacts)} contacts\n{'='*50}")

    results = []
    for i, contact in enumerate(contacts):
        result = process_contact(contact, prompts)
        results.append(result)
        if i < len(contacts) - 1:
            time.sleep(1)  # avoid rate limits

    # Node 10: Final output
    output_path = OUTPUT_DIR / "results.json"
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2)

    ready = [r for r in results if r["status"] == "email_ready"]
    skipped = [r for r in results if r["status"] == "skipped"]
    failed = [r for r in results if r["status"] not in ("email_ready", "skipped", "do_not_send")]

    print(f"\n{'='*50}")
    print(f"Results: {len(ready)} emails ready | {len(skipped)} skipped (low urgency) | {len(failed)} failed")
    print(f"Output: {output_path}")

    if ready:
        print("\n--- Emails ready to send ---")
        for r in ready:
            print(f"\n{r['contact']} @ {r['company']}  [urgency: {r['urgency_score']}]")
            print(f"  Subject: {r['email']['subject']}")
            print(f"  Body:\n{r['email']['body']}")


if __name__ == "__main__":
    main()
