"""
One-off / resumable: recreate Typefully drafts for the most recently processed
PMIDs (those in seen_pmids.json). Regenerates posts (with the paper DOI link)
and attaches the figure when available. Does NOT send the digest email.

Resumable: successful drafts are cached in typefully_drafts.json. Re-running
skips PMIDs already drafted, so it never makes duplicates and can pick up where
a rate limit left off. Typefully throttles aggressively (~5 drafts per short
window), so this paces requests and waits out 429s.

Usage: python3 rerun_typefully.py
"""

import os
import sys
import json
import time
import logging

from dotenv import load_dotenv
import anthropic

load_dotenv()

from pubmed import fetch_pubmed_details
from relevance import filter_relevant
from figures import get_oa_figure
from posts import generate_posts
import typefully

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("rerun")

CACHE_FILE = "typefully_drafts.json"
PACE_SECONDS = 15        # gap between successful drafts (stay under the burst limit)
RATE_WAIT_SECONDS = 75   # how long to wait out a 429 before retrying
MAX_RATE_WAITS = 10      # global budget of 429 waits for the whole run


def load_cache():
    try:
        return json.load(open(CACHE_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_cache(cache):
    json.dump(cache, open(CACHE_FILE, "w"), indent=2)


def make_post(paper, client, model, entrez_email, ncbi_api_key):
    """Generate the universal post (with paper link guaranteed) + figure url."""
    try:
        figure = get_oa_figure(paper["pmid"], doi=paper.get("doi"),
                               email=entrez_email, ncbi_api_key=ncbi_api_key,
                               llm_client=client, llm_model=model)
    except Exception as e:
        log.warning(f"  figure failed: {e}")
        figure = None

    posts = generate_posts(paper, client, model)
    universal = posts.get("universal", "")
    doi = paper.get("doi", "")
    link = f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{paper['pmid']}/"
    if "doi.org/" not in universal and "pubmed.ncbi" not in universal:
        universal = f"{universal} {link}".strip()
        log.warning("  link was missing from post — appended")
    return universal, (figure["url"] if figure else None)


def main():
    if not os.getenv("TYPEFULLY_API_KEY"):
        sys.exit("TYPEFULLY_API_KEY not set in .env")

    pmids = json.load(open("seen_pmids.json"))
    model = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    entrez_email = os.getenv("ENTREZ_EMAIL")
    ncbi_api_key = os.getenv("NCBI_API_KEY") or None

    cache = load_cache()
    papers = fetch_pubmed_details(pmids)
    papers = filter_relevant(papers, client, model)

    todo = [p for p in papers if str(p["pmid"]) not in cache]
    log.info(f"{len(papers)} relevant papers; {len(cache)} already drafted; {len(todo)} to do")

    rate_waits = 0
    for i, paper in enumerate(todo, 1):
        pmid = str(paper["pmid"])
        log.info(f"[{i}/{len(todo)}] PMID {pmid}: {paper['title'][:55]}...")
        universal, fig_url = make_post(paper, client, model, entrez_email, ncbi_api_key)

        url = typefully.create_draft(universal, fig_url)

        # Wait out rate limits and retry, within a global budget.
        while url is None and typefully._rate_limited and rate_waits < MAX_RATE_WAITS:
            rate_waits += 1
            log.info(f"  rate limited — waiting {RATE_WAIT_SECONDS}s ({rate_waits}/{MAX_RATE_WAITS})")
            time.sleep(RATE_WAIT_SECONDS)
            typefully.reset_rate_limit()
            url = typefully.create_draft(universal, fig_url)

        if url:
            cache[pmid] = url
            save_cache(cache)
            log.info(f"  draft: {url}  (figure: {'yes' if fig_url else 'no'}, {len(universal)} chars)")
            time.sleep(PACE_SECONDS)
        else:
            log.warning(f"  could not create draft for {pmid} (rate budget exhausted or error) — rerun to resume")
            if rate_waits >= MAX_RATE_WAITS:
                break

    # Summary
    print("\n" + "=" * 70)
    print(f"Typefully drafts: {len(cache)}/{len(papers)} relevant papers done")
    print("=" * 70)
    for p in papers:
        pmid = str(p["pmid"])
        u = cache.get(pmid, "— not yet (rerun to finish)")
        print(f"{u}\n   {p['title'][:64]}")


if __name__ == "__main__":
    main()
