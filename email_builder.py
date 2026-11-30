import os
import urllib.parse
from datetime import date as _date

CSS = """
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;margin:0;padding:0;background:#f9f9f7;color:#1a1a1a}
.wrap{max-width:680px;margin:0 auto;padding:20px 16px}
.eh{border-bottom:1px solid #e5e5e5;padding-bottom:16px;margin-bottom:24px}
.es{font-size:18px;font-weight:500;color:#1a1a1a}
.em{font-size:13px;color:#888;margin-top:4px}
.pc{border:1px solid #e5e5e5;border-radius:12px;background:#fff;margin-bottom:32px;overflow:hidden}
.ph{padding:16px 20px 12px;border-bottom:1px solid #d1d5db;background:#1e293b}
.pn{font-size:11px;font-weight:500;color:#94a3b8;text-transform:uppercase;letter-spacing:.04em;margin-bottom:6px}
.pt{font-size:15px;font-weight:500;color:#f1f5f9;line-height:1.4;margin-bottom:6px}
.pm{font-size:13px;color:#94a3b8;margin-bottom:2px}
.pl{font-size:12px;color:#60a5fa;text-decoration:none;display:inline-block;margin-top:6px}
.fs{padding:14px 20px;border-bottom:1px solid #e5e5e5;background:#f9f9f7}
.fi{width:100%;max-width:480px;border-radius:6px;border:1px solid #e5e5e5;display:block;margin-bottom:8px}
.fn{padding:10px;background:#f3f4f6;border-radius:6px;font-size:13px;color:#9ca3af;text-align:center;margin-bottom:8px}
.fc{font-size:12px;color:#555;line-height:1.5}
.fr{font-size:11px;color:#aaa;margin-top:3px}
.sl{font-size:11px;font-weight:500;color:#bbb;text-transform:uppercase;letter-spacing:.06em;margin-bottom:12px}
.ps{padding:16px 20px}
.ub{border:2px solid #3b82f6;border-radius:10px;padding:14px;margin-bottom:20px;background:#eff6ff}
.uh{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.ut{font-size:12px;font-weight:500;color:#1d4ed8;text-transform:uppercase;letter-spacing:.05em}
.pb{margin-bottom:20px}
.phd{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.pn2{font-size:12px;font-weight:500;color:#777;text-transform:uppercase;letter-spacing:.05em}
.tx{font-size:13px;color:#1a1a1a;line-height:1.6;padding:10px 12px;background:#f9f9f7;border-radius:6px;border:1px solid #e5e5e5;margin-bottom:8px;white-space:pre-wrap;word-break:break-word}
.tu{font-size:14px;color:#1a1a1a;line-height:1.6;padding:10px 12px;background:#fff;border-radius:6px;border:1px solid #93c5fd;margin-bottom:8px;white-space:pre-wrap;word-break:break-word}
.dls{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:4px}
.dl{display:inline-flex;align-items:center;gap:4px;font-size:12px;padding:4px 10px;border-radius:6px;border:1px solid #ddd;color:#333;text-decoration:none;background:#fff}
.dlp{background:#dbeafe;color:#1d4ed8;border-color:#93c5fd;font-weight:500}
.dn{font-size:11px;color:#aaa;font-style:italic}
.hb{font-size:12px;color:#666;padding:8px 12px;background:#fffbeb;border-radius:6px;border:1px solid #fde68a;margin-top:16px}
.hl{font-weight:500;color:#b45309}
.dv{height:1px;background:#e5e5e5;margin:16px 0}
.pdv{text-align:center;font-size:11px;color:#ccc;text-transform:uppercase;letter-spacing:.06em;margin:20px 0}
.ft{font-size:12px;color:#ccc;text-align:center;padding-bottom:16px}
.sok{display:inline-flex;align-items:center;gap:3px;font-size:11px;font-weight:500;padding:2px 8px;border-radius:4px;background:#d1fae5;color:#065f46}
.swn{display:inline-flex;align-items:center;gap:3px;font-size:11px;font-weight:500;padding:2px 8px;border-radius:4px;background:#fef3c7;color:#92400e}
.vw{background:#fef2f2;border:1px solid #fecaca;color:#dc2626;font-size:12px;padding:6px 10px;border-radius:4px;margin-bottom:12px}
.cb-ok{font-size:11px;padding:2px 7px;border-radius:4px;background:#d1fae5;color:#065f46;border:1px solid rgba(0,0,0,.08)}
.cb-warn{font-size:11px;padding:2px 7px;border-radius:4px;background:#fef3c7;color:#92400e;border:1px solid rgba(0,0,0,.08)}
.cb{font-size:11px;padding:2px 7px;border-radius:4px;background:#f3f4f6;color:#6b7280;border:1px solid rgba(0,0,0,.08)}
"""


def _e(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _q(s):
    return urllib.parse.quote(str(s), safe="")


def _char_badge(text, limit=None):
    n = len(text)
    if limit:
        cls = "cb-ok" if n <= limit else "cb-warn"
        return f'<span class="{cls}">{n}&nbsp;/&nbsp;{limit}</span>'
    return f'<span class="cb">{n}&nbsp;chars</span>'


def _dl(href, label, primary=False):
    cls = "dl dlp" if primary else "dl"
    return f'<a href="{href}" class="{cls}">{label}</a>'


def _typefully(text):
    # Typefully's documented import parameter is ?new= (text + links; no image support).
    return f"https://typefully.com/?new={_q(text)}"


def _buffer(text):
    # Opens the Buffer composer with the text pre-filled (pick the George Lab channel there).
    return f"https://buffer.com/add?text={_q(text)}"


def _paper_section(paper, idx, total):
    pmid = paper["pmid"]
    doi = paper.get("doi", "")
    paper_url = f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"

    authors = paper.get("authors", [])
    if len(authors) > 2:
        authors_disp = f"{authors[0]}, ... {authors[-1]}"
    else:
        authors_disp = ", ".join(authors) if authors else "Unknown authors"

    posts = paper.get("posts", {})
    figure = paper.get("figure")
    handles = paper.get("handles", {"x": [], "bluesky": [], "linkedin": []})

    violations = posts.get("_violations", [])

    # Figure
    if figure:
        fig_badge = (
            '<span class="sok">PMC open access</span>'
            if figure.get("pmcid")
            else '<span class="swn">Publisher page — verify license</span>'
        )
        fig_html = f"""
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <div class="sl" style="margin-bottom:0">Figure</div>
        {fig_badge}
      </div>
      <img class="fi" src="{_e(figure['url'])}" alt="Figure from paper">
      <div class="fc">{_e(figure['caption'])}</div>
      <div class="fr">{_e(figure['credit'])}</div>
      <div class="dls" style="margin-top:8px">
        {_dl(_e(figure['url']), "&#11015;&nbsp; Download figure")}
      </div>
      <div class="dn">Attach this figure by hand in Typefully and Buffer.</div>"""
    else:
        fig_html = """
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <div class="sl" style="margin-bottom:0">Figure</div>
        <span class="swn">No open-access figure available</span>
      </div>
      <div class="fn">Not in PMC OA subset. No figure can be attached to these posts.</div>"""

    # Violation banner
    viol_html = ""
    if violations:
        msgs = "<br>".join(_e(v) for v in violations)
        viol_html = f'<div class="vw">Post issues detected (review before posting):<br>{msgs}</div>'

    # Posts: one cross-platform post (X/LinkedIn/Bluesky) + one Facebook post.
    cross_post = posts.get("cross", "")
    facebook_post = posts.get("facebook", "")

    # Typefully URL: pre-created draft (with image) or fallback intent URL
    tf_url = paper.get("typefully_url") or _typefully(cross_post)
    tf_note = (
        "Draft pre-loaded with text + figure. Opens directly in Typefully editor."
        if paper.get("typefully_url")
        else "Opens a new Typefully draft with this text and the paper link. Attach the figure by hand."
    )

    # Handles block
    hx = " ".join(handles.get("x", []))
    hb = " ".join(handles.get("bluesky", []))
    hl = " ".join(handles.get("linkedin", []))
    handles_html = ""
    if hx or hb or hl:
        parts = []
        if hx:
            parts.append(f"X: {_e(hx)}")
        if hb:
            parts.append(f"Bluesky: {_e(hb)}")
        if hl:
            parts.append(f"LinkedIn: {_e(hl)}")
        handles_html = f"""
    <div class="hb">
      <span class="hl">Suggested handles (verify before posting):</span><br>
      {" &nbsp;|&nbsp; ".join(parts)}
      <br><span style="font-size:11px;font-style:italic;color:#aaa">Handles marked ? are unverified. Do not post without confirming.</span>
    </div>"""

    return f"""
  <div class="pc">
    <div class="ph">
      <div class="pn">Paper {idx} of {total}</div>
      <div class="pt">{_e(paper['title'])}</div>
      {('<div class="pm" style="color:#e2e8f0;font-style:italic;margin-bottom:6px">' + _e(posts.get("summary")) + '</div>') if posts.get("summary") else ''}
      <div class="pm">{_e(authors_disp)}</div>
      <div class="pm">{_e(paper['journal'])} &nbsp;|&nbsp; {_e(paper['pubdate'])}</div>
      <a class="pl" href="{paper_url}">PMID {_e(pmid)}{(' &nbsp;|&nbsp; doi:' + _e(doi)) if doi else ''}</a>
    </div>

    <div class="fs">{fig_html}
    </div>

    <div class="ps">
      <div class="sl">Posts for this paper</div>
      {viol_html}

      <div class="ub">
        <div class="uh">
          <div class="ut">&#9889; Cross-post &mdash; X, LinkedIn &amp; Bluesky via Typefully</div>
          {_char_badge(cross_post, 800)}
        </div>
        <div class="tu">{_e(cross_post)}</div>
        <div class="dls">
          {_dl(tf_url, "&#9654;&nbsp; Open in Typefully", primary=True)}
        </div>
        <div class="dn">{_e(tf_note)}</div>
      </div>

      <div class="pb">
        <div class="phd">
          <span class="pn2">Facebook (lay audience)</span>
          {_char_badge(facebook_post, 800)}
        </div>
        <div class="tx">{_e(facebook_post)}</div>
        <div class="dls">
          {_dl(_buffer(facebook_post), "&#9654;&nbsp; Open in Buffer (George Lab page)", primary=True)}
        </div>
        <div class="dn">Opens the Buffer composer with this text. Choose the George Lab channel and attach the figure. If the text doesn't fill in, copy it from above.</div>
      </div>

      {handles_html}
    </div>
  </div>"""


def _news_section(news_html):
    if not news_html:
        return ""
    return f"""
  <div class="pc">
    <div class="ph">
      <div class="pn">Field news &amp; funding watch</div>
      <div class="pt">Last 24 hours &mdash; addiction research, NIH/NIDA/NIMH/NIAAA funding &amp; policy</div>
    </div>
    <div class="ps" style="font-size:13px;line-height:1.6;color:#1a1a1a">
      {news_html}
    </div>
  </div>"""


def build_html(papers, today=None, news_html=None):
    if today is None:
        today = _date.today().strftime("%B %d, %Y")
    total = len(papers)
    body = "\n".join(_paper_section(p, i + 1, total) for i, p in enumerate(papers))
    news = _news_section(news_html)

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Daily Addiction Neuroscience Digest &mdash; {today}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
  <div class="eh">
    <div class="es">Daily Addiction Neuroscience Digest &mdash; {today}</div>
    <div class="em">To: {os.getenv("EMAIL_RECIPIENT", "(recipient not configured)")} &nbsp;|&nbsp; {total} new paper{"s" if total != 1 else ""} today</div>
  </div>
  {news}
  {body}
  <div class="ft">Addiction Neuroscience Digest &nbsp;|&nbsp; {total} paper{"s" if total != 1 else ""} &nbsp;|&nbsp; {today}</div>
</div>
</body>
</html>"""
