# Addiction Neuroscience Research Automation

Python tools for discovering recent addiction-neuroscience papers via PubMed, filtering literature with an LLM, drafting platform-specific science communication, sending an HTML digest, and curating an optional local research newsletter.

## Components

- **Daily digest:** `main.py` runs PubMed searches, relevance filtering, figure retrieval (optional), post drafting, archive storage, and optional Gmail/Typefully integrations.
- **Newsletter dashboard:** `parc_newsletter/newsletter_app.py` serves `parc_newsletter/dashboard.html` on a local-only web server, reading candidates from the digest's SQLite archive.
- **Archive:** `archive.py` creates and updates local SQLite files. `export_archive.py` exports CSV/HTML for private inspection.

## Requirements

Python 3.11+ recommended. The optional newsletter uses a local HTTP server; it is not suitable to expose directly to the internet.

```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and set your own `ANTHROPIC_API_KEY` and `ENTREZ_EMAIL` for normal runs. For email delivery also set `EMAIL_SENDER`, `EMAIL_RECIPIENT`, and `GMAIL_APP_PASSWORD`. For Typefully set `TYPEFULLY_API_KEY` and enable it. Do not commit `.env` or paste secrets in source code.

## Test the daily digest locally

The example configuration is safe by default: `DRY_RUN=true`, `ENABLE_TYPEFULLY=false`, and `ENABLE_FIGURES=false`.

```bash
python main.py
```

Generated previews appear under `output/`. The command still queries external services and needs valid API credentials. AI/API usage may incur charges.

## Start the local newsletter dashboard

```bash
python parc_newsletter/newsletter_app.py
```

On macOS, you can also double-click `parc_newsletter/Run PARC Newsletter.command`. The app uses localhost, and its archive is built by running the digest. The newsletter has optional integrations configured only through your private `.env`: `NEWSLETTER_CALENDAR_ICS`, `NEWSLETTER_PUBLICATIONS_URL`, `NEWSLETTER_MEETING_URL`, and `NEWSLETTER_LOCATION_URL`. Without these, private meeting sources remain unconfigured.

## Privacy and security

This distribution intentionally excludes all original `.env` values, research databases, history of PMID processing, logs, personal machine paths, generated newsletters, and historical emails. The source has been modified to remove embedded private calendar, meeting and document links. Review any content and copyrights before redistributing generated figures. Never commit live credentials, private links, or participant/colleague contact information. Rotate previously exposed secrets.

## Known limitations

- Requires configured API keys and internet access for real data.
- Newsletter is local-only and not a public-facing server.
- Generated summaries and relevance decisions require human verification.
- The application has not been integration-tested with live PubMed, LLM, Gmail, Basecamp, or Typefully accounts as part of this cleanup.
- Existing database and previously processed PMID state are deliberately absent. First run starts new local state.

## Contributing and license

No open-source license is included. Add a license after confirming who owns the intellectual property and whether institutional approval is required. Without a license, standard copyright restrictions apply.
