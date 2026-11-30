"""
Daily field news & funding watch — a separate section of the digest email.

Uses the Anthropic web-search server tool to scan the last 24 hours for addiction/
substance-use research news and NIH/NIDA/NIMH/NIAAA funding & policy news. The model
returns structured JSON; we build the HTML here so each item gets a source link AND a
"Share on Typefully" link. Returns None on any failure (the digest still goes out).
"""

import json
import re
import logging
import urllib.parse

logger = logging.getLogger(__name__)

GROUP_ORDER = ["News", "Press", "Funding/Policy"]

NEWS_PROMPT = """You are running a daily news watch for Olivier George, PI of an addiction neuroscience lab at UC San Diego (George Lab), which runs PARC (the Polysubstance Addiction Research Center). Scan the LAST 24 HOURS for anything new on two topics: (1) notable addiction / substance use research news — opioids, fentanyl, alcohol, nicotine, stimulants, polysubstance, addiction neuroscience findings; (2) NIH, NIDA, NIMH, and NIAAA funding and policy news — budgets, leadership, notices of funding opportunities, policy changes affecting addiction researchers.

Use web search over the last day's science media, press releases, and science-policy coverage (including NIH, NSF, DOD) relevant to PARC's topics.

Report ONLY items that are genuinely NEW in the last 24 hours. Do not pad with old or marginal items. Each item is one or two sentences written for an expert PI, with the real source URL.

Return valid JSON ONLY (no markdown, no code fences):
{
  "items": [
    {"group": "News" | "Press" | "Funding/Policy", "summary": "one or two sentences", "url": "https://..."}
  ]
}
If nothing noteworthy appeared, return {"items": []}."""


def _extract_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def _typefully_share(summary, url):
    content = f"{summary} {url}".strip()
    # Typefully's documented import parameter is ?new= (text + links).
    return f"https://typefully.com/?new={urllib.parse.quote(content, safe='')}"


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _build_html(items):
    if not items:
        return "<p>No noteworthy addiction-research news or NIH/NIDA/NIMH/NIAAA funding updates in the last 24 hours.</p>"

    by_group = {}
    for it in items:
        g = it.get("group", "News")
        if g not in GROUP_ORDER:
            g = "News"
        by_group.setdefault(g, []).append(it)

    parts = []
    for g in GROUP_ORDER:
        group_items = by_group.get(g)
        if not group_items:
            continue
        parts.append(f"<h3 style='font-size:13px;margin:12px 0 6px;color:#1a1a1a'>{_esc(g)}</h3>")
        parts.append("<ul style='margin:0 0 4px;padding-left:18px'>")
        for it in group_items:
            summary = _esc(it.get("summary", "").strip())
            url = it.get("url", "").strip()
            src = f' <a href="{_esc(url)}">source</a>' if url else ""
            share = (f' &nbsp;|&nbsp; <a href="{_esc(_typefully_share(it.get("summary",""), url))}">share on Typefully</a>'
                     if url else "")
            parts.append(f"<li style='margin-bottom:6px'>{summary}{src}{share}</li>")
        parts.append("</ul>")
    return "\n".join(parts)


def run_news_watch(client, model):
    """Return an HTML fragment of the last 24h news watch, or None on failure."""
    try:
        resp = client.messages.create(
            model=model,
            max_tokens=2500,
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 8}],
            messages=[{"role": "user", "content": NEWS_PROMPT}],
        )
        text = "".join(
            b.text for b in resp.content if getattr(b, "type", None) == "text"
        ).strip()
        data = _extract_json(text)
        items = data.get("items", []) if isinstance(data, dict) else []
        return _build_html(items)
    except Exception as e:
        logger.warning(f"News watch failed: {e}")
        return None
