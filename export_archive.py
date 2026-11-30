"""
Export archived papers for newsletter curation.

Examples:
  python3 export_archive.py                         # last 28 days
  python3 export_archive.py --days 14
  python3 export_archive.py --since 2026-10-01 --until 2026-10-28
  python3 export_archive.py --days 28 --uncurated   # skip papers already used
  python3 export_archive.py --mark-curated 42818637 42818621   # flag papers as used

Writes archive/exports/curation_<since>_to_<until>.csv (opens in Excel)
and a matching .html page you can skim in a browser.
"""

import os
import csv
import html
import argparse
import sqlite3
from datetime import date, timedelta

from archive import DB_PATH, ARCHIVE_DIR

EXPORT_DIR = os.path.join(ARCHIVE_DIR, "exports")
COLUMNS = ["digest_date", "pmid", "title", "lay_summary", "journal", "pubdate",
           "is_preprint", "first_author", "last_author", "paper_url", "figure_url",
           "cross_post", "facebook_post", "curated"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=28)
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--uncurated", action="store_true", help="only papers not yet marked curated")
    ap.add_argument("--mark-curated", nargs="+", metavar="PMID")
    args = ap.parse_args()

    if not os.path.exists(DB_PATH):
        raise SystemExit(f"No archive yet at {DB_PATH} — it fills in from the next daily run.")
    con = sqlite3.connect(DB_PATH)

    if args.mark_curated:
        with con:
            con.executemany("UPDATE papers SET curated=1 WHERE pmid=?", [(p,) for p in args.mark_curated])
        print(f"Marked {len(args.mark_curated)} papers as curated.")
        return

    until = args.until or date.today().isoformat()
    since = args.since or (date.fromisoformat(until) - timedelta(days=args.days)).isoformat()
    q = f"SELECT {', '.join(COLUMNS)} FROM papers WHERE digest_date BETWEEN ? AND ?"
    if args.uncurated:
        q += " AND curated = 0"
    q += " ORDER BY is_preprint, digest_date DESC"
    rows = con.execute(q, (since, until)).fetchall()

    os.makedirs(EXPORT_DIR, exist_ok=True)
    base = os.path.join(EXPORT_DIR, f"curation_{since}_to_{until}")
    with open(base + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)

    items = []
    for r in rows:
        d = dict(zip(COLUMNS, r))
        tag = " [bioRxiv]" if d["is_preprint"] else ""
        fig = f'<br><img src="{html.escape(d["figure_url"])}" style="max-width:320px">' if d["figure_url"] else ""
        items.append(
            f'<li style="margin-bottom:14px"><b>{html.escape(d["lay_summary"] or d["title"] or "")}</b><br>'
            f'<a href="{html.escape(d["paper_url"])}">{html.escape(d["title"] or "")}</a>'
            f' &mdash; <i>{html.escape(d["journal"] or "")}</i>{tag} &middot; digest {d["digest_date"]}'
            f' &middot; PMID {d["pmid"]}{fig}</li>'
        )
    with open(base + ".html", "w") as f:
        f.write(f"<html><body style='font-family:sans-serif;max-width:760px;margin:20px auto'>"
                f"<h2>Curation list: {since} to {until} ({len(rows)} papers)</h2>"
                f"<ol>{''.join(items)}</ol></body></html>")

    print(f"{len(rows)} papers from {since} to {until}")
    print(f"  {base}.csv")
    print(f"  {base}.html")


if __name__ == "__main__":
    main()
