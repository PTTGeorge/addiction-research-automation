"""
Relevance filter — drops papers that aren't about addiction / reward neuroscience.

The PubMed query is keyword-based, so it occasionally pulls in papers that merely
share a term (e.g. a power-transformer "partial discharge" engineering paper, or
unrelated clinical work). One batch LLM call classifies all fetched papers; only
clearly off-topic ones are removed. Borderline neuroscience is KEPT.
"""

import json
import logging
import re

logger = logging.getLogger(__name__)

SYSTEM = """You screen papers for an addiction-neuroscience daily digest run by Dr. Olivier George (UC San Diego).

KEEP a paper if it touches any of:
- substance use or addiction (alcohol, opioids, nicotine, cocaine, cannabis, stimulants, etc.)
- behavioral addiction (gambling, compulsive behavior)
- reward, reinforcement, craving, withdrawal, relapse, escalation, compulsive use
- the neural circuits/neurochemistry relevant to addiction (dopamine, NAc, striatum, VTA, prefrontal control, stress/allostasis)
- treatments, epidemiology, or risk factors for substance use disorders
- animal models or methods used in addiction research

DROP a paper only if it is CLEARLY unrelated to addiction or reward neuroscience, e.g.:
- engineering / physics / materials (power transformers, signal processing, etc.)
- unrelated medicine with no substance-use or reward angle
- unrelated basic biology with no neural-reward connection

Be inclusive: when a paper is plausibly relevant to addiction or reward neuroscience, KEEP it. Only drop the obvious mismatches."""


def _extract_json(text):
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def filter_relevant(papers, client, model):
    """Return the subset of papers relevant to addiction/reward neuroscience.

    On any error, returns all papers unchanged (fail open — never silently drop
    everything because of a parsing or API hiccup).
    """
    if not papers:
        return papers

    listing = "\n".join(
        f"{i+1}. PMID {p['pmid']} | {p['title']}\n   {p.get('abstract', '')[:300]}"
        for i, p in enumerate(papers)
    )
    user = f"""Classify each paper as KEEP or DROP for an addiction-neuroscience digest.

Papers:
{listing}

Return valid JSON only, no markdown:
{{"keep": [<list of PMID strings to keep>], "drop": [{{"pmid": "...", "reason": "short reason"}}]}}"""

    try:
        resp = client.messages.create(
            model=model, max_tokens=1000, system=SYSTEM,
            messages=[{"role": "user", "content": user}],
        )
        result = _extract_json(resp.content[0].text)
        keep = {str(p) for p in result.get("keep", [])}

        for d in result.get("drop", []):
            logger.info(f"Relevance: dropping PMID {d.get('pmid')} — {d.get('reason', '')}")

        filtered = [p for p in papers if str(p["pmid"]) in keep]
        # Guard against an over-aggressive model nuking everything on a bad day.
        if not filtered:
            logger.warning("Relevance filter kept 0 papers; keeping all as a safeguard.")
            return papers
        return filtered

    except Exception as e:
        logger.warning(f"Relevance filter failed ({e}); keeping all papers.")
        return papers
