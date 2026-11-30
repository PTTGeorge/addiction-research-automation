"""
Permanent archive of every paper included in a digest, for newsletter curation.

  archive/papers.db        SQLite, one row per paper (upserted by PMID)
  archive/emails/<date>.html   copy of each day's sent digest

Retrieve a window with: python3 export_archive.py --days 28
"""

import os
import json
import sqlite3
import logging
from datetime import date

logger = logging.getLogger(__name__)

ARCHIVE_DIR = "archive"
DB_PATH = os.path.join(ARCHIVE_DIR, "papers.db")
EMAIL_DIR = os.path.join(ARCHIVE_DIR, "emails")

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    pmid           TEXT PRIMARY KEY,
    digest_date    TEXT NOT NULL,   -- date the paper appeared in the digest (YYYY-MM-DD)
    title          TEXT,
    lay_summary    TEXT,            -- one-sentence plain-language summary
    authors        TEXT,            -- JSON list
    first_author   TEXT,
    last_author    TEXT,
    journal        TEXT,
    pubdate        TEXT,
    is_preprint    INTEGER,         -- 1 = bioRxiv
    doi            TEXT,
    paper_url      TEXT,
    abstract       TEXT,
    affiliation    TEXT,
    figure_url     TEXT,
    figure_caption TEXT,
    cross_post     TEXT,            -- X / LinkedIn / Bluesky post
    facebook_post  TEXT,
    curated        INTEGER DEFAULT 0  -- mark 1 once used in a newsletter
);
CREATE INDEX IF NOT EXISTS idx_papers_date ON papers(digest_date);
"""


def _connect():
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    return con


def save_papers(papers, digest_date=None):
    """Upsert digest papers. Keeps the first digest_date and any curated flag."""
    digest_date = digest_date or date.today().isoformat()
    con = _connect()
    with con:
        for p in papers:
            posts = p.get("posts", {}) or {}
            fig = p.get("figure") or {}
            doi = p.get("doi", "")
            url = f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{p['pmid']}/"
            con.execute(
                """
                INSERT INTO papers (pmid, digest_date, title, lay_summary, authors, first_author,
                    last_author, journal, pubdate, is_preprint, doi, paper_url, abstract,
                    affiliation, figure_url, figure_caption, cross_post, facebook_post)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(pmid) DO UPDATE SET
                    title=excluded.title, lay_summary=excluded.lay_summary,
                    authors=excluded.authors, first_author=excluded.first_author,
                    last_author=excluded.last_author, journal=excluded.journal,
                    pubdate=excluded.pubdate, is_preprint=excluded.is_preprint,
                    doi=excluded.doi, paper_url=excluded.paper_url, abstract=excluded.abstract,
                    affiliation=excluded.affiliation, figure_url=excluded.figure_url,
                    figure_caption=excluded.figure_caption, cross_post=excluded.cross_post,
                    facebook_post=excluded.facebook_post
                """,
                (
                    str(p["pmid"]), digest_date, p.get("title"), posts.get("summary"),
                    json.dumps(p.get("authors", [])), p.get("first_author"), p.get("last_author"),
                    p.get("journal"), p.get("pubdate"),
                    int("biorxiv" in (p.get("journal") or "").lower()),
                    doi, url, p.get("abstract"), p.get("affiliation"),
                    fig.get("url"), fig.get("caption"),
                    posts.get("cross"), posts.get("facebook"),
                ),
            )
    con.close()
    logger.info(f"Archived {len(papers)} papers to {DB_PATH}")


def save_email(html, digest_date=None):
    digest_date = digest_date or date.today().isoformat()
    os.makedirs(EMAIL_DIR, exist_ok=True)
    path = os.path.join(EMAIL_DIR, f"{digest_date}.html")
    with open(path, "w") as f:
        f.write(html)
    logger.info(f"Archived email to {path}")
    return path
