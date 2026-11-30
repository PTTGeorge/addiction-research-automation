import os
import sys
import logging
import logging.handlers
import smtplib
import traceback
from datetime import date
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv
import anthropic

load_dotenv()

from pubmed import search_pubmed, fetch_pubmed_details, filter_new_pmids, save_seen_pmids
from figures import get_oa_figure
from posts import generate_posts
from relevance import filter_relevant
from newswatch import run_news_watch
from archive import save_papers, save_email
from handles import build_handles_summary
from email_builder import build_html
from typefully import create_draft as typefully_create_draft


def setup_logging():
    Path("logs").mkdir(exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(
        "logs/digest.log", maxBytes=5_000_000, backupCount=3
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)


def send_email(html, subject, recipient, sender, password, dry_run=False):
    if dry_run:
        Path("output").mkdir(exist_ok=True)
        out_path = f"output/digest_preview_{date.today().isoformat()}.html"
        with open(out_path, "w") as f:
            f.write(html)
        logging.getLogger("main").info(f"DRY_RUN: saved to {out_path}")
        return out_path

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP("smtp.gmail.com", 587) as s:
        s.starttls()
        s.login(sender, password)
        s.sendmail(sender, recipient, msg.as_string())
    logging.getLogger("main").info(f"Email sent to {recipient}")
    return None


def send_error_email(error_text, recipient, sender, password):
    try:
        msg = MIMEMultipart()
        msg["Subject"] = f"[DIGEST ERROR] {date.today().isoformat()}"
        msg["From"] = sender
        msg["To"] = recipient
        msg.attach(MIMEText(f"The digest failed:\n\n{error_text}", "plain"))
        with smtplib.SMTP("smtp.gmail.com", 587) as s:
            s.starttls()
            s.login(sender, password)
            s.sendmail(sender, recipient, msg.as_string())
    except Exception as e:
        logging.getLogger("main").error(f"Could not send error email: {e}")


def main():
    setup_logging()
    log = logging.getLogger("main")

    dry_run = os.getenv("DRY_RUN", "false").lower() == "true"
    recipient = os.getenv("EMAIL_RECIPIENT", "")
    sender = os.getenv("EMAIL_SENDER", "")
    gmail_password = os.getenv("GMAIL_APP_PASSWORD", "")
    entrez_email = os.getenv("ENTREZ_EMAIL", "")
    ncbi_api_key = os.getenv("NCBI_API_KEY") or None
    retmax = int(os.getenv("RETMAX", "60"))            # PubMed candidate pool
    target_papers = int(os.getenv("TARGET_PAPERS", "40"))  # max papers in the digest
    lookback_days = int(os.getenv("LOOKBACK_DAYS", "4"))
    llm_model = os.getenv("LLM_MODEL", "claude-haiku-4-5-20251001")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    skip_empty = os.getenv("SKIP_EMPTY_DIGEST", "false").lower() == "true"
    enable_figures = os.getenv("ENABLE_FIGURES", "true").lower() == "true"
    enable_typefully = os.getenv("ENABLE_TYPEFULLY", "true").lower() == "true"
    enable_news_watch = os.getenv("ENABLE_NEWS_WATCH", "false").lower() == "true"

    if not anthropic_key:
        log.error("ANTHROPIC_API_KEY is not set")
        sys.exit(1)
    if not dry_run and not gmail_password:
        log.error("GMAIL_APP_PASSWORD is not set")
        sys.exit(1)

    llm_client = anthropic.Anthropic(api_key=anthropic_key)
    today_str = date.today().strftime("%B %d, %Y")

    try:
        log.info(
            f"Digest run started — pool={retmax}, target={target_papers}, "
            f"lookback={lookback_days}d, model={llm_model}, "
            f"figures={enable_figures}, dry_run={dry_run}"
        )

        # Field news & funding watch (independent of the paper search).
        news_html = None
        if enable_news_watch:
            news_html = run_news_watch(llm_client, llm_model)
            log.info(f"news watch: {'generated' if news_html else 'none'}")

        pmids = search_pubmed(retmax=retmax, lookback_days=lookback_days)
        new_pmids = filter_new_pmids(pmids)

        if not new_pmids:
            msg = f"No new papers found today ({today_str})."
            log.info(msg)
            if skip_empty:
                log.info("SKIP_EMPTY_DIGEST=true, exiting without email.")
                return
            html = (
                f"<html><body style='font-family:sans-serif;padding:20px'>"
                f"<p>{msg}</p>{news_html or ''}</body></html>"
            )
            send_email(
                html,
                subject=f"Daily Addiction Neuroscience Digest — {today_str} (no new papers)",
                recipient=recipient,
                sender=sender,
                password=gmail_password,
                dry_run=dry_run,
            )
            return

        papers = fetch_pubmed_details(new_pmids)
        log.info(f"Fetched details for {len(papers)} papers")

        # Remember every fetched PMID (even dropped ones) so off-topic papers
        # aren't re-evaluated on the next run.
        fetched_pmids = [p["pmid"] for p in papers]

        relevant = filter_relevant(papers, llm_client, llm_model)
        log.info(f"{len(relevant)} papers after addiction-relevance filter")

        # Prioritize peer-reviewed journals: bioRxiv preprints only fill remaining
        # slots once non-bioRxiv papers run out. Stable partition preserves recency.
        def _is_biorxiv(p):
            return "biorxiv" in p.get("journal", "").lower()
        non_preprint = [p for p in relevant if not _is_biorxiv(p)]
        preprint = [p for p in relevant if _is_biorxiv(p)]
        relevant = non_preprint + preprint
        if preprint:
            log.info(f"{len(non_preprint)} peer-reviewed, {len(preprint)} bioRxiv (used only as fill)")

        # Cap the digest at target_papers. Relevant papers beyond the cap are NOT
        # marked seen, so they carry over to the next run instead of being lost.
        papers = relevant[:target_papers]
        overflow_pmids = {p["pmid"] for p in relevant[target_papers:]}
        if overflow_pmids:
            log.info(f"Capping at {target_papers}; {len(overflow_pmids)} relevant papers carry to next run")
        # Seen = everything fetched (incl. off-topic) except the carried-over overflow.
        seen_to_save = [pid for pid in fetched_pmids if pid not in overflow_pmids]

        if not papers:
            log.info("No addiction-related papers after filtering.")
            if not dry_run:
                save_seen_pmids(seen_to_save)
            if skip_empty:
                log.info("SKIP_EMPTY_DIGEST=true, exiting without email.")
                return
            html = (
                f"<html><body style='font-family:sans-serif;padding:20px'>"
                f"<p>No new addiction-related papers found today ({today_str}).</p>"
                f"{news_html or ''}</body></html>"
            )
            send_email(
                html,
                subject=f"Daily Addiction Neuroscience Digest — {today_str} (no new papers)",
                recipient=recipient,
                sender=sender,
                password=gmail_password,
                dry_run=dry_run,
            )
            return

        for paper in papers:
            log.info(f"Processing PMID {paper['pmid']}: {paper['title'][:70]}...")

            if enable_figures:
                try:
                    paper["figure"] = get_oa_figure(
                        paper["pmid"],
                        doi=paper.get("doi"),
                        email=entrez_email,
                        ncbi_api_key=ncbi_api_key,
                        llm_client=llm_client,
                        llm_model=llm_model,
                    )
                    status = paper["figure"]["pmcid"] if paper["figure"] else "none"
                    log.info(f"  figure: {status}")
                except Exception as e:
                    log.warning(f"  figure extraction failed: {e}")
                    paper["figure"] = None
            else:
                paper["figure"] = None

            try:
                paper["posts"] = generate_posts(paper, llm_client, llm_model)
                violations = paper["posts"].get("_violations", [])
                log.info(f"  posts generated{' (with violations)' if violations else ''}")
            except Exception as e:
                log.error(f"  post generation failed: {e}")
                paper["posts"] = {"_violations": [f"Post generation error: {e}"]}

            # Create Typefully draft with text + figure (requires TYPEFULLY_API_KEY).
            # Skipped in dry runs so previews don't create real drafts, and when
            # ENABLE_TYPEFULLY is off.
            if dry_run or not enable_typefully:
                paper["typefully_url"] = None
                log.info(f"  typefully draft: skipped ({'dry run' if dry_run else 'disabled'})")
            else:
                cross_text = paper["posts"].get("cross", "")
                figure_url = paper["figure"]["url"] if paper.get("figure") else None
                paper["typefully_url"] = typefully_create_draft(cross_text, figure_url)
                if paper["typefully_url"]:
                    import time as _time; _time.sleep(2)  # stay under Typefully rate limit
                    log.info(f"  typefully draft: {paper['typefully_url']}")
                else:
                    log.info("  typefully draft: skipped (no API key or failed)")

            paper["handles"] = build_handles_summary(paper)

        html = build_html(papers, today_str, news_html=news_html)

        out_path = send_email(
            html,
            subject=f"Daily Addiction Neuroscience Digest — {today_str}",
            recipient=recipient,
            sender=sender,
            password=gmail_password,
            dry_run=dry_run,
        )

        if not dry_run:
            save_seen_pmids(seen_to_save)
            # Permanent archive for newsletter curation; never let it block the digest.
            try:
                save_papers(papers)
                save_email(html)
            except Exception as e:
                log.warning(f"Archive write failed: {e}")

        log.info(f"Done. {len(papers)} papers processed.")
        if out_path:
            print(f"\nPreview saved: {out_path}")

    except Exception:
        tb = traceback.format_exc()
        log.error(f"Fatal error:\n{tb}")
        if not dry_run and gmail_password:
            send_error_email(tb, recipient, sender, gmail_password)
        sys.exit(1)


if __name__ == "__main__":
    main()
