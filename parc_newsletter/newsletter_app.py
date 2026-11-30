#!/usr/bin/env python3
"""
PARC newsletter dashboard (local), v2: builds the issue automatically.

Run:   double-click "Run PARC Newsletter.command", or  python3 newsletter_app.py
Test:  python3 newsletter_app.py --selftest   (prints what it would build; writes nothing here)

Sources, read fresh every time the dashboard opens or "Rebuild" is clicked:
  1. PARC calendar (Basecamp .ics feed): the next three PARC Meetings on or after the issue
     date (format, speaker, title), the Steering Committee before the first one.
     Journal Club = second Thursday of the month on or after the issue date.
  2. PARC website publications page: entries added to the site in the last 30 days.
  3. Digest database ../archive/papers.db (opened READ-ONLY): "Editorial selection",
     the top 5 papers per drug category from the past two weeks, using the standing rules
     (no preprints, PARC-relevant only, variety of drugs incl. polysubstance, journal reputation first).
You only remove what you don't want (untick), then click "Create HTML". Files are written here as
  parc_newsletter_YYYY-MM-DD_vN.html (paste into Emma) and ..._preview_vN.html; nothing is overwritten.
News items and conference deadlines are kept in dashboard_state.json and can be edited in the page.
Standard library only (Python 3.8+).
"""

import html
import json
import os
import re
import sqlite3
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

try:
    from zoneinfo import ZoneInfo
    PACIFIC = ZoneInfo("America/Los_Angeles")
except Exception:  # Python < 3.9
    PACIFIC = None

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(os.path.dirname(HERE), "archive", "papers.db")
STATE_PATH = os.path.join(HERE, "dashboard_state.json")
UI_PATH = os.path.join(HERE, "dashboard.html")
PORTS = range(8787, 8800)   # first free port is used; 8765 is taken by another app on this Mac
APP_ID = "parc-newsletter-dashboard"
FIRST_ISSUE = date(2026, 10, 1)
PER_CATEGORY = 10       # candidates kept per category (top 5 included, 5 alternates)
INCLUDE_PER_CATEGORY = 5
MIN_SCORE_TO_PROPOSE = 45   # weaker papers are shown as alternates only
HIGHLIGHT_DAYS = 14
PUBLICATION_DAYS = 30
CALENDAR_ICS = os.getenv("NEWSLETTER_CALENDAR_ICS", "")
PUBLICATIONS_URL = os.getenv("NEWSLETTER_PUBLICATIONS_URL", "")
UA = {"User-Agent": "ResearchNewsletter/1.0 (local research tool)"}


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

# --------------------------------------------------------------------------- categories
CATEGORIES = [
    ("polysubstance", "Polysubstance use", "#f2eff8", "#9a8cc0"),
    ("opioids", "Opioids", "#eaf1f8", "#7ea5cb"),
    ("stimulants", "Stimulants", "#fcf0e7", "#dea06a"),
    ("depressants", "Depressants", "#ebf4ee", "#86b592"),
    ("psychedelics", "Psychedelics and hallucinogens", "#f7edf5", "#bf8cb8"),
    ("cannabinoids", "Cannabinoids", "#f0f4e6", "#a3b872"),
    ("nicotine", "Nicotine and tobacco", "#f6f1e9", "#b9a47c"),
    ("designer", "Designer drugs", "#e8f4f4", "#78b6b6"),
]

SUBSTANCE_TERMS = {
    "designer": r"nitazene|cathinone|novel psychoactive|new psychoactive|designer drug|\bNPS\b|xylazine|medetomidine|bromazolam|mephedrone|\bMDPV\b|alpha-PVP|α-PVP|flualprazolam",
    "opioids": r"opioid|opiate|fentanyl|heroin|morphine|oxycodone|hydrocodone|buprenorphine|methadone|kratom|mitragyn|carfentanil|tramadol|\bOUD\b|naloxone",
    "stimulants": r"cocaine|amphetamine|methamphetamine|psychostimulant|stimulant|methylphenidate|\bcrack\b",
    "depressants": r"alcohol|ethanol|drinking|drinker|binge|benzodiazepine|sedative|barbiturate|phenobarbital|diazepam|alprazolam|\bGHB\b|\bAUD\b|hypnotic",
    "psychedelics": r"psychedelic|hallucinogen|psilocybin|psilocin|\bLSD\b|lysergic|\bDMT\b|dimethyltryptamine|mescaline|ibogaine|ketamine|esketamine|\bMDMA\b|tryptamine|5-MeO",
    "cannabinoids": r"cannabi|tetrahydrocannabinol|\bTHC\b|Δ9|\bCBD\b|marijuana|marihuana|\bCUD\b",
    "nicotine": r"nicotine|tobacco|smok|cigarette|vaping|vape|e-cig|cigar\b|snus",
}
# Mechanism phrases that mention a drug class without being about that drug
MECHANISM_STRIP = r"(kappa|mu|delta|κ|μ|δ)[ -]?opioid receptors?|opioid receptors?|opioid peptides?|endogenous opioids?|endocannabinoids?|cannabinoid receptors?|nicotinic|non-?alcoholic|alcohol-free|low-alcohol"
POLY_TERMS = r"polysubstance|poly-?drug|co-?use|co-?involvement|co-?occurring (substance|drug)|simultaneous use|concurrent use|mixtures? of|in combination with"

ADDICTION_TERMS = r"self-administ|use disorder|addict|dependen|withdraw|relapse|reinstat|craving|seeking|reward|overdose|intake|drinking|compulsiv|place preference|abstinen|incubation|reinforc|intoxicat|tolerance|binge|escalat|sensitiz|sensitis"
BIOLOGY_TERMS = r"\brats?\b|\bmice\b|\bmouse\b|neuron|circuit|dopamin|striat|accumbens|amygdala|prefrontal|tegmental|habenula|hippocamp|transcriptom|genetic|\bGWAS\b|polygenic|epigen|microbio|\bgut\b|liver|single-cell|imaging|\bfMRI\b|\bPET\b|receptor|synap|brain|neural|cortex|cortical|molecular|proteom|pharmacolog|electrophysiolog|photometry|chemogenetic|optogenetic"
SERVICES_TERMS = r"qualitative|interview|stigma|policy|legalis|legaliz|implementation|cost-effectiveness|economic evaluation|protocol for|perspectives|experiences|barriers|medicaid|navigation|prevalence|availability of|national profile|survey"
OFFTOPIC_TERMS = r"carcinoma|tumou?r|non-small cell|stem cell|obsessive|\bOCD\b|internet addiction|social media|gambling|gaming|smartphone|short video|food addiction|NSSI"

# --------------------------------------------------------------------------- journal reputation
TIERS = {
    1: ["nature", "science", "cell", "neuron", "nature neuroscience", "nature medicine", "lancet",
        "new england journal of medicine", "jama", "jama psychiatry", "lancet psychiatry",
        "nature reviews neuroscience", "nature reviews drug discovery", "molecular psychiatry",
        "biological psychiatry", "american journal of psychiatry", "nature mental health",
        "nature human behaviour", "science translational medicine", "nature genetics"],
    2: ["nature communications", "science advances",
        "proceedings of the national academy of sciences of the united states of america",
        "neuropsychopharmacology", "addiction", "journal of neuroscience", "elife", "cell reports",
        "current biology", "translational psychiatry", "addiction biology", "jama network open",
        "jama internal medicine", "lancet public health", "brain", "alcohol, clinical & experimental research",
        "alcohol: clinical & experimental research", "alcoholism, clinical and experimental research",
        "biological psychiatry. cognitive neuroscience and neuroimaging", "nature metabolism",
        "gastroenterology", "hepatology", "journal of hepatology", "gut", "cell metabolism",
        "jama pediatrics", "american journal of public health", "psychological medicine"],
    3: ["drug and alcohol dependence", "psychopharmacology", "neuropharmacology",
        "international journal on drug policy", "nicotine & tobacco research", "alcohol and alcoholism",
        "progress in neuro-psychopharmacology & biological psychiatry", "european neuropsychopharmacology",
        "journal of psychopharmacology", "eneuro", "addictive behaviors", "drug and alcohol review",
        "alcohol", "behavioural brain research", "british journal of pharmacology",
        "biological psychiatry global open science", "journal of substance use and addiction treatment",
        "experimental and clinical psychopharmacology", "pharmacology, biochemistry, and behavior",
        "european journal of neuroscience", "psychology of addictive behaviors", "tobacco control",
        "journal of studies on alcohol and drugs", "behavioural pharmacology", "neurobiology of disease",
        "molecular neurobiology", "genes, brain, and behavior", "journal of neurochemistry",
        "journal of psychoactive drugs", "substance use & addiction journal", "biology of sex differences"],
}
LOW_PATTERNS = [r"^plos one$", r"^frontiers in ", r"^cureus", r"^heliyon", r"^scientific reports$"]
TIER_POINTS = {1: 40, 2: 30, 3: 20, 4: 10, 5: 0}
TIER_LABEL = {1: "Top journal", 2: "High impact", 3: "Field journal", 4: "Other", 5: "Lower priority"}


def norm_journal(j):
    j = (j or "").lower().strip()
    j = re.sub(r"\s*\(.*?\)\s*", " ", j)          # drop "(Abingdon, England)"
    j = j.split(" : ")[0]                          # drop subtitles
    j = re.sub(r"^the ", "", j).strip(" .")
    return re.sub(r"\s+", " ", j)


def journal_tier(j):
    n = norm_journal(j)
    for t, names in TIERS.items():
        if n in names:
            return t
    if any(re.search(p, n) for p in LOW_PATTERNS):
        return 5
    return 4


# --------------------------------------------------------------------------- classification
def substances_in(text):
    text = re.sub(MECHANISM_STRIP, " ", text or "", flags=re.I)
    found = {}
    for key, pat in SUBSTANCE_TERMS.items():
        n = len(re.findall(pat, text, flags=re.I))
        if n:
            found[key] = n
    return found


def classify(title, abstract):
    """Return (category_key, reason) or (None, reason)."""
    t_sub = substances_in(title)
    a_sub = substances_in(abstract)
    if "designer" in t_sub or a_sub.get("designer", 0) >= 2:
        return "designer", "novel psychoactive substance"
    if re.search(POLY_TERMS, title or "", flags=re.I) and (t_sub or a_sub):
        return "polysubstance", "co-use in title"
    if len(t_sub) >= 2:
        return "polysubstance", "several drug classes in title"
    if re.search(r"polysubstance|poly-?drug", abstract or "", flags=re.I):
        return "polysubstance", "polysubstance in abstract"
    if len(t_sub) == 1:
        return next(iter(t_sub)), "title"
    strong = {k: v for k, v in a_sub.items() if v >= 2}
    if len(strong) >= 2:
        top = sorted(strong.values(), reverse=True)
        if top[1] >= 0.5 * top[0]:
            return "polysubstance", "several drug classes in abstract"
    if strong:
        return max(strong, key=strong.get), "abstract"
    return None, "no substance of abuse"


def score_paper(p):
    title, abstract, journal, doi = p["title"] or "", p["abstract"] or "", p["journal"] or "", p["doi"] or ""
    both = title + " " + abstract
    if p["is_preprint"] or re.search(r"rxiv|preprint", journal + " " + doi, flags=re.I):
        return None
    if re.search(OFFTOPIC_TERMS, title, flags=re.I):
        return None
    cat, why = classify(title, abstract)
    if not cat:
        return None
    addiction = bool(re.search(ADDICTION_TERMS, both, flags=re.I))
    biology_hits = len(set(m.lower() for m in re.findall(BIOLOGY_TERMS, both, flags=re.I)))
    if not addiction and biology_hits < 2:
        return None  # mentions a drug but is not about addiction or its biology
    tier = journal_tier(journal)
    score = TIER_POINTS[tier]
    score += 15 if substances_in(title) else 5
    score += 10 if addiction else 0
    score += min(biology_hits, 5) * 3
    if re.search(BIOLOGY_TERMS, title, flags=re.I):
        score += 8   # PARC is a neurobiology center: favor mechanistic papers
    if cat == "polysubstance":
        score += 10
    if re.search(SERVICES_TERMS, title, flags=re.I):
        score -= 10
    if "/d4158" in doi:  # Nature news features
        score -= 25
    return {"category": cat, "reason": why, "tier": tier, "tier_label": TIER_LABEL[tier], "score": score}


def db_connect():
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError("Database not found at " + DB_PATH)
    return sqlite3.connect("file:" + urllib.parse.quote(DB_PATH) + "?mode=ro", uri=True)


def get_candidates(since, until):
    con = db_connect()
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT pmid, digest_date, title, lay_summary, first_author, journal, is_preprint, doi, "
        "paper_url, abstract FROM papers WHERE digest_date BETWEEN ? AND ?", (since, until)).fetchall()
    con.close()
    by_cat = {k: [] for k, *_ in CATEGORIES}
    for r in rows:
        p = dict(r)
        s = score_paper(p)
        if not s:
            continue
        by_cat[s["category"]].append({
            "pmid": p["pmid"], "title": p["title"], "journal": p["journal"], "doi": p["doi"],
            "url": "https://doi.org/" + p["doi"] if p["doi"] else (p["paper_url"] or ""),
            "first_author": p["first_author"], "digest_date": p["digest_date"],
            "lay_summary": p["lay_summary"], "score": s["score"], "tier": s["tier"],
            "tier_label": s["tier_label"]})
    cats = []
    for key, name, bg, ac in CATEGORIES:
        items = sorted(by_cat[key], key=lambda x: (-x["score"], x["tier"], x["digest_date"]))[:PER_CATEGORY]
        cats.append({"key": key, "name": name, "items": items})
    return {"papers_in_window": len(rows), "categories": cats}


# --------------------------------------------------------------------------- PubMed
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"


def pubmed_summary(pmids):
    pmids = [str(p).strip() for p in pmids if str(p).strip()]
    out = {}
    for i in range(0, len(pmids), 150):
        data = json.loads(fetch(EUTILS + "?db=pubmed&retmode=json&id=" + ",".join(pmids[i:i + 150])))
        for pid in data.get("result", {}).get("uids", []):
            d = data["result"][pid]
            doi = next((a.get("value", "") for a in d.get("articleids", []) if a.get("idtype") == "doi"), "")
            out[pid] = {"journal": d.get("source", ""), "doi": doi, "pubdate": d.get("pubdate", ""),
                        "sortfirstauthor": d.get("sortfirstauthor", "")}
    return out


def month_label(pub):
    """'2026 Sep' or '2026 Sep 12' -> 'September 2026'."""
    m = re.match(r"(\d{4})\s+([A-Za-z]{3})", pub or "")
    if m:
        try:
            return datetime.strptime(m.group(2), "%b").strftime("%B") + " " + m.group(1)
        except ValueError:
            return m.group(1)
    return (pub or "")[:4]


def surname(sortfirstauthor, fallback_full_name):
    parts = (sortfirstauthor or "").split(" ")
    if len(parts) > 1:
        return " ".join(parts[:-1])
    return (fallback_full_name or "").split(" ")[-1]


# --------------------------------------------------------------------------- calendar
def ics_events(text):
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold continuation lines
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, flags=re.S):
        ev = {}
        for line in block.strip().splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            ev[k.split(";")[0]] = v.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";")
        events.append(ev)
    return events


def ics_local(value):
    """Return (local date, local HH:MM or '') from an ICS DTSTART value."""
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date(), ""
    dt = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(PACIFIC) if PACIFIC else dt - timedelta(hours=7)
    return dt.date(), dt.strftime("%H:%M")


def parse_meeting(summary, description):
    """'PARC Meeting (PI presentation) — Fisch & Whisenant: FAIR data' -> dict."""
    fmt = "pi" if "(PI presentation)" in summary else "trainee" if "(trainee" in summary else ""
    rest = re.split(r"\s+[—–-]\s+", summary, maxsplit=1)
    rest = rest[1].strip() if len(rest) > 1 else ""
    speaker = title = ""
    if re.search(r"\bTBC\b|\bTBD\b", rest, flags=re.I):
        rest = ""
    if ":" in rest:
        speaker, title = [x.strip() for x in rest.split(":", 1)]
    elif rest:
        if fmt == "trainee":
            speaker = "Trainee presentations"
            title = rest
        else:
            speaker = rest
    m = re.search(r"'([^']{8,})'", description or "")  # quoted talk title in the description
    if m and not title:
        title = m.group(1).rstrip(".")
    title = re.sub(r"^DOPA$", "DOPA (Dialogues on Psychiatry and Addiction)", title)
    title = title[:1].upper() + title[1:]
    return {"format": fmt, "speaker": speaker, "title": title}


def calendar_meetings(issue):
    events = ics_events(fetch(CALENDAR_ICS)) if CALENDAR_ICS else []
    meetings, steering = [], {}
    for ev in events:
        s = ev.get("SUMMARY", "")
        if "DTSTART" not in ev:
            continue
        d, _ = ics_local(ev["DTSTART"])
        if d < issue:
            continue
        if s.startswith("PARC Meeting"):
            m = parse_meeting(s, ev.get("DESCRIPTION", ""))
            m["date"] = d.isoformat()
            m["source"] = ev.get("URL", "")
            meetings.append(m)
        elif s.startswith("PARC Steering Committee"):
            steering[d.isoformat()] = ev.get("URL", "")
    meetings.sort(key=lambda m: m["date"])
    meetings = meetings[:3]
    while len(meetings) < 3:
        meetings.append({"date": "", "format": "", "speaker": "", "title": ""})
    first = meetings[0].get("date")
    steering_date = first if first and first in steering else (min(steering) if steering else "")
    return meetings, steering_date


# --------------------------------------------------------------------------- website publications
def website_publications(issue, days=PUBLICATION_DAYS):
    page = fetch(PUBLICATIONS_URL) if PUBLICATIONS_URL else ""
    since = (issue - timedelta(days=days)).isoformat()
    until = (issue - timedelta(days=1)).isoformat()
    out = []
    for li in re.findall(r'<li class="pub"(.*?)</li>', page, flags=re.S):
        added = re.search(r'data-added="(\d{4}-\d{2}-\d{2})"', li)
        if not added or not (since <= added.group(1) <= until):
            continue
        txt = lambda pat: html.unescape(re.sub(r"<[^>]+>", "", (re.search(pat, li, flags=re.S) or [None, ""])[1])).strip()
        title = txt(r'<span class="pub-title"[^>]*>(.*?)</span>')
        meta = re.search(r'<span class="pub-meta"[^>]*>(.*?)<em', li, flags=re.S)
        authors = html.unescape(re.sub(r"<[^>]+>", "", meta.group(1))).strip().rstrip(".") if meta else ""
        journal = txt(r"<em[^>]*>(.*?)</em>")
        pmid = (re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", li) or [None, ""])[1]
        doi = (re.search(r'href="https://doi\.org/([^"]+)"', li) or [None, ""])[1]
        sitedate = (re.search(r"</em>\.\s*(\d{4}\s+[A-Za-z]{3})", li) or [None, ""])[1]
        out.append({"pmid": pmid, "title": title, "authors": authors, "journal": journal,
                    "doi": html.unescape(doi), "month": month_label(sitedate), "added": added.group(1)})
    out.sort(key=lambda p: p["added"], reverse=True)
    return out


# --------------------------------------------------------------------------- dates and state
def next_issue(today=None):
    today = today or date.today()
    d = (today - FIRST_ISSUE).days
    if d <= 0:
        return FIRST_ISSUE
    return FIRST_ISSUE + timedelta(days=((d + 13) // 14) * 14)


def second_thursday_on_or_after(d):
    y, m = d.year, d.month
    for _ in range(3):
        first = date(y, m, 1)
        st = first + timedelta(days=(3 - first.weekday()) % 7 + 7)
        if st >= d:
            return st
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return None


ZOOM = os.getenv("NEWSLETTER_MEETING_URL", "")
MAP = os.getenv("NEWSLETTER_LOCATION_URL", "")

DEFAULT_SAVED = {
    "news": [],
    "conferences": [],
    "issues": {},
}


def load_saved():
    saved = json.loads(json.dumps(DEFAULT_SAVED))
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH) as f:
                old = json.load(f)
            for k in DEFAULT_SAVED:
                if k in old:
                    saved[k] = old[k]
        except Exception:
            pass
    return saved


def save_saved(saved):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(saved, f, indent=1, ensure_ascii=False)
    os.replace(tmp, STATE_PATH)


def build_issue(issue_iso=None):
    """Assemble everything for one issue from the three sources. Returns (issue, notes)."""
    issue = date.fromisoformat(issue_iso) if issue_iso else next_issue()
    saved = load_saved()
    per = saved["issues"].get(issue.isoformat(), {})
    notes, sources = [], {}

    try:
        meetings, steering = calendar_meetings(issue)
        sources["calendar"] = "%d upcoming PARC Meetings read from the PARC calendar" % sum(1 for m in meetings if m["date"])
    except Exception as e:
        meetings, steering = [{"date": "", "format": "", "speaker": "", "title": ""} for _ in range(3)], ""
        sources["calendar"] = "Could not read the PARC calendar (%s); meetings show TO CONFIRM" % e
    for i, ov in enumerate(per.get("meeting_overrides", [])[:3]):
        if ov:
            meetings[i].update({k: v for k, v in ov.items() if k in ("date", "format", "speaker", "title")})

    try:
        pubs = website_publications(issue)
        sources["website"] = "%d publications added to the PARC website in the last %d days" % (len(pubs), PUBLICATION_DAYS)
    except Exception as e:
        pubs = []
        sources["website"] = "Could not read the PARC website (%s)" % e

    since = (issue - timedelta(days=HIGHLIGHT_DAYS)).isoformat()
    until = (issue - timedelta(days=1)).isoformat()
    try:
        cands = get_candidates(since, until)
        n = sum(1 for c in cands["categories"] for r, it in enumerate(c["items"]) if r < INCLUDE_PER_CATEGORY and it["score"] >= MIN_SCORE_TO_PROPOSE)
        sources["database"] = "%d papers in the digest database for %s to %s; %d proposed" % (cands["papers_in_window"], since, until, n)
    except Exception as e:
        cands = {"papers_in_window": 0, "categories": [{"key": k, "name": nm, "items": []} for k, nm, *_ in CATEGORIES]}
        sources["database"] = "Could not read the database (%s)" % e

    # PubMed: journal abbreviations, first-author surnames, DOIs (best effort)
    ids = [it["pmid"] for c in cands["categories"] for it in c["items"]] + [p["pmid"] for p in pubs if p["pmid"]]
    try:
        pm = pubmed_summary(ids)
    except Exception as e:
        pm = {}
        notes.append("PubMed lookup failed (%s); journal names come from the database." % e)
    for c in cands["categories"]:
        for it in c["items"]:
            s = pm.get(it["pmid"], {})
            it["journal_iso"] = s.get("journal") or it["journal"]
            it["first_last"] = surname(s.get("sortfirstauthor"), it["first_author"])
            if s.get("doi"):
                it["url"] = "https://doi.org/" + s["doi"]
    for p in pubs:
        s = pm.get(p["pmid"], {})
        if not p["month"] and s.get("pubdate"):
            p["month"] = month_label(s["pubdate"])
        if not p["doi"] and s.get("doi"):
            p["doi"] = s["doi"]

    removed = set(per.get("removed", []))
    for c in cands["categories"]:
        for rank, it in enumerate(c["items"]):
            it["proposed"] = rank < INCLUDE_PER_CATEGORY and it["score"] >= MIN_SCORE_TO_PROPOSE
            it["included"] = it["proposed"] and it["pmid"] not in removed or (not it["proposed"] and it["pmid"] in set(per.get("added", [])))
    for p in pubs:
        p["included"] = p["pmid"] not in removed

    for n in saved["news"]:
        if n.get("until") and n["until"] < issue.isoformat():
            n["include"] = False

    return {
        "issue_date": issue.isoformat(),
        "sources": sources, "notes": notes,
        "meetings": meetings, "steering_date": steering,
        "meeting_overrides": per.get("meeting_overrides", []),
        "journal_club_date": second_thursday_on_or_after(issue).isoformat(),
        "news": saved["news"], "conferences": saved["conferences"],
        "publications": pubs, "candidates": cands,
    }


def highlights_from(b):
    out = []
    for c in b["candidates"]["categories"]:
        out.append((c["key"], [{"url": it["url"], "title": it["title"], "first_last": it["first_last"],
                                "journal": it["journal_iso"]} for it in c["items"] if it.get("included")]))
    return out


def render_issue(b):
    st = dict(b)
    st["publications"] = [p for p in b["publications"] if p.get("included")]
    return render(st, highlights_from(b))


# --------------------------------------------------------------------------- HTML rendering
SANS = "'Work Sans',Helvetica,Arial,sans-serif"
SERIF = "'DM Serif Display',Georgia,'Times New Roman',serif"
TC = '<span style="font-weight:600;color:#b3261e;">TO CONFIRM</span>'
LINK = 'style="color:#006a8c;"'


def esc(s):
    return html.escape(s or "", quote=False)


def esc_title(s):
    s = html.escape(s or "", quote=False)
    for tag in ("i", "sup", "sub", "b"):
        s = s.replace("&lt;%s&gt;" % tag, "<%s>" % tag).replace("&lt;/%s&gt;" % tag, "</%s>" % tag)
    return s


def attr(url):
    return html.escape(url or "", quote=True)


def long_date(iso):
    d = date.fromisoformat(iso)
    return d.strftime("%A, %B ") + str(d.day) + d.strftime(", %Y")


def issue_label(iso):
    d = date.fromisoformat(iso)
    return d.strftime("%B ") + str(d.day) + d.strftime(", %Y")


def short_date(iso):
    d = date.fromisoformat(iso)
    return d.strftime("%b ") + str(d.day) + d.strftime(", %Y")


def body_row(text, pad="0 40px 8px 40px"):
    return f'<tr><td style="padding:{pad};font-family:{SANS};font-size:16px;line-height:25px;font-weight:300;color:#201e1d;">{text}</td></tr>'


def muted_row(text):
    return f'<tr><td style="padding:0 40px 12px 40px;font-family:{SANS};font-size:16px;line-height:25px;font-weight:300;color:#201e1d;color:#6b6663;font-size:14px;">{text}</td></tr>'


def heading_row(text):
    return f'<tr><td style="padding:36px 40px 10px 40px;font-family:{SERIF};font-size:26px;line-height:32px;font-weight:400;color:#201e1d;">{text}</td></tr>'


def sublabel_row(text):
    return f'<tr><td style="padding:14px 40px 4px 40px;font-family:{SANS};font-size:12px;line-height:18px;font-weight:600;color:#006a8c;letter-spacing:1.5px;text-transform:uppercase;">{text}</td></tr>'


def card(label, lines):
    inner = f'<span style="font-size:12px;font-weight:600;letter-spacing:1.5px;text-transform:uppercase;color:#006a8c;">{label}</span><br/>' + "<br/>".join(lines)
    return (f'<tr><td style="padding:0 40px 14px 40px;"><table border="0" cellpadding="0" cellspacing="0" role="presentation" '
            f'style="background-color:#f6f6f6;border-left:4px solid #0088b0;" width="100%"><tbody><tr><td style="padding:16px 22px;'
            f'font-family:{SANS};font-size:16px;line-height:25px;font-weight:300;color:#201e1d;">{inner}</td></tr></tbody></table></td></tr>')


def item_row(url, title, meta):
    return (f'<tr><td style="padding:0 40px 14px 40px;font-family:{SANS};font-size:15px;line-height:23px;font-weight:300;color:#201e1d;">'
            f'<a href="{attr(url)}" style="color:#201e1d;font-weight:400;text-decoration:underline;text-decoration-color:#0088b0;">{title}</a>'
            f'<br/><span style="font-size:13px;color:#6b6663;">{meta}</span></td></tr>')


LOC_LINE = f'Location: <a href="{attr(MAP)}" {LINK}>Meeting location</a>' if MAP else "Location: To be announced"
ZOOM_LINE = f'Online: <a href="{attr(ZOOM)}" {LINK}>Join link</a>' if ZOOM else "Online link: To be announced"
FORMATS = {"pi": "PARC Meeting (PI presentation)", "trainee": "PARC Meeting (trainee + discussion)"}


def render(state, highlights):
    """highlights: list of (category_key, [paper dicts with url,title,first_last,journal])"""
    issue = state["issue_date"]
    rows = []
    rows.append(f'<tr><td style="padding:28px 40px 20px 40px;border-bottom:3px solid #0088b0;"><span style="font-family:{SERIF};font-size:34px;line-height:38px;color:#201e1d;letter-spacing:1px;">PARC</span><br/><span style="font-family:{SANS};font-size:12px;line-height:18px;font-weight:400;color:#6b6663;letter-spacing:1.5px;text-transform:uppercase;">Polysubstance Addiction Research Center</span></td></tr>')
    rows.append(f'<tr><td style="padding:34px 40px 4px 40px;font-family:{SANS};font-size:12px;line-height:18px;font-weight:600;color:#006a8c;letter-spacing:1.5px;text-transform:uppercase;">PARC Newsletter · {issue_label(issue)}</td></tr>')
    rows.append(f'<tr><td style="padding:0 40px 8px 40px;font-family:{SERIF};font-size:38px;line-height:44px;font-weight:400;color:#201e1d;">News, meetings, and recent research</td></tr>')
    rows.append(body_row("Have a meeting, news item, event, or publication to highlight? Contact the newsletter editor."))
    rows.append(body_row("Please feel free to forward this newsletter to trainees, colleagues, or anyone who may be interested.<br/><br/>Anyone with an interest in the biological mechanisms underlying addiction is welcome to attend the PARC Meetings (with the exception of the Steering Committee meetings). It&#8217;s a great opportunity to hear about new science and mingle with colleagues.<br/><br/>You can subscribe or unsubscribe at the bottom of the newsletter."))

    rows.append(heading_row("News and upcoming meetings"))
    news = [n for n in state["news"] if n.get("include") and (n.get("text") or n.get("lead"))]
    if news:
        rows.append(sublabel_row("News"))
        for n in news:
            t = ""
            if n.get("lead"):
                t += f'<span style="font-weight:600;">{esc(n["lead"])}</span> '
            t += esc(n.get("text", ""))
            if n.get("url"):
                t += f' <a href="{attr(n["url"])}" {LINK}>{esc(n.get("link_label") or "Read more")}</a>.'
            rows.append(body_row(t, "0 40px 12px 40px"))

    rows.append(sublabel_row("Upcoming PARC meetings"))
    for m in state["meetings"][:3]:
        label = FORMATS.get(m.get("format"), f"PARC Meeting ({TC})")
        lines = []
        if m.get("date"):
            lines.append(f'<span style="font-weight:600;">{long_date(m["date"])}, 12:00 to 1:00 pm</span>')
        else:
            lines.append(f'<span style="font-weight:600;">Date: {TC} (Wednesday, 12:00 to 1:00 pm)</span>')
        if m.get("format") not in FORMATS:
            lines.append(f"Format: PI presentation or trainee + discussion ({TC})")
        lines.append("Speaker: " + (esc(m["speaker"]) if m.get("speaker") else TC))
        lines.append("Title: " + (esc(m["title"]) if m.get("title") else TC))
        lines += [LOC_LINE, ZOOM_LINE, "Open to everyone."]
        rows.append(card(label, lines))
    jc = state.get("journal_club_date")
    jc_line = f'<span style="font-weight:600;">{long_date(jc)}, 4:00 to 5:00 pm</span>' if jc else f'<span style="font-weight:600;">Date: {TC}</span>'
    rows.append(card("Journal club", [jc_line, "Neural Circuitry of Reward &amp; Addiction",
                     "Papers: See the journal club organizer",
                     "Location: To be announced", "Open to everyone."]))

    rows.append(heading_row("PARC Steering Committee meetings"))
    rows.append(f'<tr><td style="padding:0 40px 12px 40px;font-family:{SANS};font-size:14px;line-height:25px;font-weight:300;color:#6b6663;">Held from 11:30 am to 12:00 pm before each PARC Meeting. Open to PARC PIs and senior staff only.</td></tr>')
    sd = state.get("steering_date")
    sd_line = f'<span style="font-weight:600;">{long_date(sd)}, 11:30 am to 12:00 pm</span>' if sd else f'<span style="font-weight:600;">Date: {TC} (11:30 am to 12:00 pm)</span>'
    rows.append(card("PARC Steering Committee Meeting", [sd_line, "Held before the PARC Meeting", LOC_LINE, ZOOM_LINE, "Open to PARC PIs and senior staff only."]))
    if CALENDAR_ICS:
        rows.append(body_row('Calendar feed configured. Contact the newsletter administrator for subscription instructions.',
                             "0 40px 12px 40px"))

    rows.append(heading_row("Conference deadlines"))
    rows.append(muted_row("Conference deadlines in the next 30 days, from the PARC conference calendar."))
    confs = sorted([c for c in state.get("conferences", []) if c.get("name") and c.get("date")], key=lambda c: c["date"])
    if confs:
        for c in confs:
            rows.append(item_row(c.get("url") or "https://www.drugaddictionresearch.org", esc(c["name"]),
                                 f'{esc(c.get("type") or "Deadline")} · {short_date(c["date"])}'))
    else:
        rows.append(muted_row("No conference deadlines in the next 30 days."))

    rows.append(heading_row("Recent publications by PARC members"))
    rows.append(muted_row("From the PARC publications list."))
    pubs = [p for p in state.get("publications", []) if p.get("title")]
    if pubs:
        for p in pubs:
            url = "https://doi.org/" + p["doi"] if p.get("doi") else f'https://pubmed.ncbi.nlm.nih.gov/{p.get("pmid", "")}/'
            meta = f'{esc(p.get("authors", "").rstrip("."))}. <i>{esc(p.get("journal", ""))}</i>, {esc(p.get("month", ""))}.'
            if p.get("pmid"):
                meta += f' PMID {esc(p["pmid"])}.'
            rows.append(item_row(url, esc_title(p["title"]), meta))
    else:
        rows.append(muted_row("No new publications by PARC members in this period."))

    rows.append(heading_row("Addiction research highlights"))
    rows.append(muted_row("Editorial selection of addiction-relevant papers from the past two weeks."))
    colors = {k: (name, bg, ac) for k, name, bg, ac in CATEGORIES}
    for key, papers in highlights:
        if not papers:
            continue
        name, bg, ac = colors[key]
        r = (f'<tr><td style="padding:0 40px 16px 40px;"><table border="0" cellpadding="0" cellspacing="0" role="presentation" style="background-color:{bg};border-left:4px solid {ac};" width="100%"><tbody>'
             f'<tr><td style="padding:14px 22px 8px 22px;font-family:{SANS};font-size:12px;line-height:18px;font-weight:600;color:#006a8c;letter-spacing:1.5px;text-transform:uppercase;">{name}</td></tr>')
        for p in papers:
            r += (f'<tr><td style="padding:0 22px 6px 22px;font-family:{SANS};font-size:15px;line-height:23px;font-weight:300;color:#201e1d;">'
                  f'<a href="{attr(p["url"])}" style="color:#201e1d;font-weight:400;text-decoration:underline;text-decoration-color:#0088b0;">{esc_title(p["title"])}</a>'
                  f'<br/><span style="font-size:13px;color:#6b6663;">{esc(p["first_last"])} et al., <i>{esc(p["journal"])}</i></span></td></tr>')
        r += '<tr><td style="font-size:0;line-height:0;height:8px;">&nbsp;</td></tr></tbody></table></td></tr>'
        rows.append(r)

    rows.append('<tr><td style="padding:26px 40px 0 40px;"><div style="border-top:1px solid #e3e0de;font-size:0;line-height:0;"> </div></td></tr>')
    rows.append(f'<tr><td style="padding:0 40px 12px 40px;font-family:{SANS};font-size:16px;line-height:25px;font-weight:300;color:#201e1d;padding-top:20px;"><span style="font-weight:600;">Know someone who should be on this list?</span> They can <a href="[% signup_url %]" {LINK}>subscribe here</a>.</td></tr>')
    rows.append(f'<tr><td style="padding:0 40px 12px 40px;font-family:{SANS};font-size:16px;line-height:25px;font-weight:300;color:#6b6663;padding-bottom:30px;">Questions or items for the next issue? Contact the PARC Administrative Core.</td></tr>')
    rows.append(f'<tr><td style="padding:22px 40px 30px 40px;background-color:#f6f6f6;font-family:{SANS};font-size:12px;line-height:19px;font-weight:300;color:#6b6663;">Polysubstance Addiction Research Center, UC San Diego<br/><a href="https://www.drugaddictionresearch.org" {LINK}>drugaddictionresearch.org</a><br/><br/>You are receiving this email because you are a member of the PARC mailing list.<br/><a href="[% unsub_url %]" {LINK}>Opt out of our mailings here.</a> | <a href="[% manage_url %]" {LINK}>Manage preferences</a> | <a href="[% webview_url %]" {LINK}>View in browser</a><br/><br/>[% account_rsvp_address_1 %] [% account_rsvp_address_2 %]<br/>[% account_rsvp_city %] [% account_rsvp_state %] [% account_rsvp_province %] [% account_rsvp_zip_code %]</td></tr>')

    head = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><meta content="width=device-width, initial-scale=1" name="viewport"/>'
            f'<title>PARC Newsletter | {issue_label(issue)}</title><link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display&amp;family=Work+Sans:wght@300;400;600&amp;display=swap" rel="stylesheet"/>'
            '<style type="text/css">a {color: #006a8c} @media only screen and (max-width: 620px) {.wrap {width: 100% !important}}</style></head>'
            '<body style="margin:0;padding:0;background-color:#ffffff;"><div style="display:none;max-height:0;overflow:hidden;opacity:0;">Next PARC meetings, recent publications from PARC members, and addiction research highlights.</div>'
            '<table border="0" cellpadding="0" cellspacing="0" role="presentation" style="background-color:#ffffff;" width="100%"><tbody><tr><td align="center" style="padding:0;">'
            '<table border="0" cellpadding="0" cellspacing="0" class="wrap" role="presentation" style="width:600px;max-width:600px;background-color:#ffffff;" width="600"><tbody>\n')
    return head + "\n".join(rows) + "\n</tbody></table></td></tr></tbody></table></body></html>\n"


def preview_of(h):
    for t in ("signup_url", "unsub_url", "manage_url", "webview_url"):
        h = h.replace("[% " + t + " %]", "https://www.drugaddictionresearch.org")
    return h.replace("[% account_rsvp_address_1 %] [% account_rsvp_address_2 %]<br/>[% account_rsvp_city %] [% account_rsvp_state %] [% account_rsvp_province %] [% account_rsvp_zip_code %]",
                     "(mailing address from the Emma account settings)")


def check_html(h):
    problems = []
    for a, b in (("<tr", "</tr>"), ("<td", "</td>"), ("<table", "</table>")):
        if h.count(a) != h.count(b):
            problems.append(f"unbalanced {a}")
    for t in ("signup_url", "unsub_url", "manage_url", "webview_url", "account_rsvp_city"):
        if h.count(t) != 1:
            problems.append(f"merge tag {t} appears {h.count(t)} times")
    if "—" in h:
        problems.append("contains an em dash")
    for u in re.findall(r'href="([^"]+)"', h):
        if not (u.startswith("https://") or u.startswith("mailto:") or u.startswith("[%")):
            problems.append("non-https link: " + u)
    return problems


def next_version_paths(issue):
    """Next free version for this issue date (highest existing vN + 1); never overwrites."""
    pat = re.compile(r"parc_newsletter_%s_(?:preview_)?v(\d+)\.html$" % re.escape(issue))
    nums = [int(m.group(1)) for f in os.listdir(HERE) for m in [pat.match(f)] if m]
    v = max(nums) + 1 if nums else 1
    return (os.path.join(HERE, f"parc_newsletter_{issue}_v{v}.html"),
            os.path.join(HERE, f"parc_newsletter_{issue}_preview_v{v}.html"))


def remember_choices(b):
    """Keep removals, additions, meeting edits, news and conference deadlines between sessions."""
    saved = load_saved()
    removed, added = [], []
    for c in b["candidates"]["categories"]:
        for it in c["items"]:
            if it.get("proposed") and not it.get("included"):
                removed.append(it["pmid"])
            if not it.get("proposed") and it.get("included"):
                added.append(it["pmid"])
    removed += [p["pmid"] for p in b["publications"] if not p.get("included")]
    saved["issues"][b["issue_date"]] = {"removed": removed, "added": added,
                                        "meeting_overrides": b.get("meeting_overrides", [])}
    saved["news"] = b["news"]
    saved["conferences"] = b["conferences"]
    save_saved(saved)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, data, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path == "/":
                with open(UI_PATH, "rb") as f:
                    self._send(f.read(), "text/html; charset=utf-8")
            elif u.path == "/api/ping":
                self._json({"app": APP_ID})
            elif u.path == "/api/build":
                self._json(build_issue(q.get("issue", [None])[0]))
            elif u.path.startswith("/files/"):
                name = os.path.basename(u.path)
                path = os.path.join(HERE, name)
                if not (name.startswith("parc_newsletter_") and name.endswith(".html") and os.path.exists(path)):
                    return self._json({"error": "not found"}, 404)
                with open(path, "rb") as f:
                    self._send(f.read(), "text/html; charset=utf-8")
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        try:
            b = self._body()["build"]
            if self.path == "/api/preview":
                remember_choices(b)
                self._send(preview_of(render_issue(b)).encode(), "text/html; charset=utf-8")
            elif self.path == "/api/generate":
                remember_choices(b)
                h = render_issue(b)
                main_path, prev_path = next_version_paths(b["issue_date"])
                with open(main_path, "x") as f:
                    f.write(h)
                with open(prev_path, "x") as f:
                    f.write(preview_of(h))
                self._json({"ok": True, "paste_ready": os.path.basename(main_path),
                            "preview": os.path.basename(prev_path), "folder": HERE,
                            "problems": check_html(h), "html": h})
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)


def selftest():
    issue = sys.argv[sys.argv.index("--selftest") + 1] if len(sys.argv) > sys.argv.index("--selftest") + 1 else None
    b = build_issue(issue)
    print("Issue", b["issue_date"])
    for k, v in b["sources"].items():
        print(" ", k + ":", v)
    for n in b["notes"]:
        print("  note:", n)
    print("\nMeetings:")
    for m in b["meetings"]:
        print("  ", m)
    print("  Steering:", b["steering_date"], " Journal club:", b["journal_club_date"])
    print("\nWebsite publications:")
    for p in b["publications"]:
        print("  ", p["added"], p["pmid"], p["month"], "|", p["journal"], "|", p["title"][:80])
    for c in b["candidates"]["categories"]:
        print("\n==", c["name"])
        for it in c["items"]:
            print("  %s %3d T%d %s | %s, %s | %s" % ("x" if it["included"] else " ", it["score"], it["tier"], it["pmid"],
                                               it["first_last"], it["journal_iso"], it["title"][:70]))
    h = render_issue(b)
    print("\nHTML check:", check_html(h) or "ok")
    with open("/tmp/parc_selftest.html", "w") as f:
        f.write(preview_of(h))
    print("Wrote /tmp/parc_selftest.html")


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.load(r).get("app") == APP_ID
    except Exception:
        return False


def main():
    if "--selftest" in sys.argv:
        return selftest()
    for port in PORTS:
        if already_running(port):
            url = f"http://127.0.0.1:{port}/"
            print("Dashboard already running at", url)
            webbrowser.open(url)
            return
    srv = None
    for port in PORTS:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if srv is None:
        sys.exit("No free port between %d and %d." % (PORTS[0], PORTS[-1]))
    url = f"http://127.0.0.1:{port}/"
    print("PARC newsletter dashboard running at", url, "(close this window to stop)")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
