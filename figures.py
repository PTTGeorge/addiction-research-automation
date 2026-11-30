"""
Figure extraction — three strategies in order:
  1. NCBI PMC efetch XML + Europe PMC XML fallback
  2. Springer/Nature pages  (regex CDN URL extraction — handles lazy-loaded imgs)
  3. Generic OA article pages  (BeautifulSoup <figure> parsing)

License: PMC OA articles are confirmed CC-reusable. Publisher pages are marked
"personal digest only — verify license before public posting" so the user knows
to check before attaching to a social post.
"""

import os
import re
import time
import logging
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from xml.etree import ElementTree as ET
from tenacity import retry, wait_exponential, stop_after_attempt

logger = logging.getLogger(__name__)

IDCONV_URL  = "https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/"
PMC_EFETCH  = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
EPMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
EPMC_XML    = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}


def _sleep():
    time.sleep(0.11 if os.getenv("NCBI_API_KEY") else 0.35)


@retry(wait=wait_exponential(multiplier=1, min=2, max=15), stop=stop_after_attempt(3))
def _get(url, params=None, headers=None):
    r = requests.get(url, params=params, headers=headers or HEADERS, timeout=20)
    r.raise_for_status()
    return r


# ── PMCID resolution ──────────────────────────────────────────────────────────

def _pmcid_ncbi(pmid, email):
    try:
        r = _get(IDCONV_URL, {"tool": "addiction_digest", "email": email,
                               "ids": pmid, "format": "json"})
        _sleep()
        rec = r.json().get("records", [{}])[0]
        if rec.get("status") != "error" and rec.get("pmcid"):
            return rec["pmcid"]
    except Exception as e:
        logger.debug(f"NCBI ID conv PMID {pmid}: {e}")
    return None


def _pmcid_europepmc(pmid):
    try:
        r = _get(EPMC_SEARCH, {"query": f"EXT_ID:{pmid} AND SRC:MED",
                                "format": "json", "resultType": "core", "pageSize": 1})
        res = r.json().get("resultList", {}).get("result", [])
        if res and res[0].get("pmcid"):
            return res[0]["pmcid"]
    except Exception as e:
        logger.debug(f"Europe PMC PMID {pmid}: {e}")
    return None


# ── PMC XML figure extraction ─────────────────────────────────────────────────

def _parse_xml_figures(xml_bytes, pmcid):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    figs = []
    for fig in root.findall(".//fig"):
        parts = []
        label = fig.find("label")
        if label is not None and label.text:
            parts.append(label.text.strip())
        for p in fig.findall(".//caption//p"):
            t = "".join(p.itertext()).strip()
            if t:
                parts.append(t)
        caption = " ".join(parts).strip()
        graphic = fig.find(".//graphic")
        if graphic is None:
            continue
        href = graphic.get("{http://www.w3.org/1999/xlink}href", "")
        if href:
            figs.append({"href": href, "caption": caption, "pmcid": pmcid})
    return figs


def _resolve_pmc_url(fig):
    pmcid, href = fig["pmcid"], fig["href"]
    # href may already include the extension; strip it to avoid doubles like foo.jpg.jpg
    href_base = re.sub(r'\.(jpg|jpeg|png|gif)$', '', href, flags=re.I)
    for url in [
        f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/bin/{href_base}.jpg",
        f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/bin/{href_base}.png",
        f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/bin/{href_base}.gif",
        f"https://europepmc.org/articles/{pmcid.lower()}/bin/{href_base}.jpg",
        f"https://europepmc.org/articles/{pmcid.lower()}/bin/{href_base}.png",
    ]:
        try:
            r = requests.head(url, headers=HEADERS, timeout=8, allow_redirects=True)
            if r.status_code == 200:
                return url
        except Exception:
            continue
    return None


def _try_pmc(pmid, email, ncbi_api_key):
    pmcid = _pmcid_ncbi(pmid, email) or _pmcid_europepmc(pmid)
    if not pmcid:
        return None, []

    xml_bytes = None
    params = {"db": "pmc", "id": pmcid.replace("PMC", ""),
              "rettype": "xml", "retmode": "xml"}
    if ncbi_api_key:
        params["api_key"] = ncbi_api_key
    try:
        xml_bytes = _get(PMC_EFETCH, params).content
        _sleep()
    except Exception:
        pass
    if not xml_bytes:
        try:
            xml_bytes = _get(EPMC_XML.format(pmcid=pmcid)).content
        except Exception:
            pass
    if not xml_bytes:
        return pmcid, []

    figs = _parse_xml_figures(xml_bytes, pmcid)

    # Resolve image URLs
    resolved = []
    for fig in figs:
        url = _resolve_pmc_url(fig)
        if url:
            resolved.append({**fig, "url": url, "license": "PMC Open Access (CC)"})

    return pmcid, resolved


# ── Publisher page figure extraction ─────────────────────────────────────────

def _get_license_note(html, page_url):
    """Return a short license/credit note for the figure."""
    m = re.search(r"creativecommons\.org/licenses/([a-z\-]+)/", html, re.I)
    if m:
        return f"CC {m.group(1).upper()}"
    # Check meta dc.rights
    m = re.search(r'name="dc\.rights"\s+content="([^"]{0,120})"', html, re.I)
    if m:
        rights = m.group(1)
        if "creative commons" in rights.lower() or "cc by" in rights.lower():
            return rights[:80]
        return "Personal digest only — verify license before public posting"
    return "Personal digest only — verify license before public posting"


def _springer_figures(html, page_url):
    """
    Nature/Springer lazy-loads images — the `src` attr is often a thumbnail stub.
    The full lw1200 URLs are in the raw HTML as data attributes or srcset.
    """
    # Collect all Springer CDN figure URLs from raw HTML
    pattern = (
        r'https?://media\.springernature\.com/'
        r'(?:lw\d+|m\d+|full|lw_mw)/springer-static/image/'
        r'[^\s"\'<>]+\.(?:png|jpg|jpeg|gif)'
    )
    all_urls = list(dict.fromkeys(re.findall(pattern, html)))  # dedupe, preserve order
    # Prefer lw1200 versions; upgrade thumbnails
    full_urls = []
    seen_paths = set()
    for u in all_urls:
        normalized = re.sub(r'/(lw\d+|m\d+|full|lw_mw)/', '/lw1200/', u)
        path = re.sub(r'/lw1200/', '/', normalized)
        if path not in seen_paths:
            seen_paths.add(path)
            full_urls.append(normalized)

    # Extract captions via BS4
    soup = BeautifulSoup(html, "html.parser")
    captions = []
    for fig in soup.find_all("figure"):
        cap = fig.find("figcaption")
        text = cap.get_text(separator=" ").strip() if cap else ""
        if len(text) > 600:
            text = text[:597] + "..."
        captions.append(text)

    figs = []
    for i, url in enumerate(full_urls):
        caption = captions[i] if i < len(captions) else ""
        figs.append({"url": url, "caption": caption})
    return figs


def _generic_figures(html, page_url):
    """BeautifulSoup <figure> parsing for most static OA publishers."""
    soup = BeautifulSoup(html, "html.parser")
    figs = []
    for fig_elem in soup.find_all("figure"):
        img = fig_elem.find("img")
        if not img:
            continue
        src = (img.get("src") or img.get("data-src") or
               img.get("data-lazy-src") or img.get("data-original") or "")
        if not src or any(x in src.lower() for x in ("icon", "logo", "avatar", "spinner")):
            continue
        if src.startswith("//"):
            src = "https:" + src
        elif src.startswith("/"):
            src = urljoin(page_url, src)
        if not src.startswith("http"):
            continue

        cap_elem = (fig_elem.find("figcaption") or
                    fig_elem.find(class_=re.compile(r"caption", re.I)) or
                    fig_elem.find(attrs={"data-test": re.compile(r"caption", re.I)}))
        caption = cap_elem.get_text(separator=" ").strip() if cap_elem else ""
        if len(caption) > 600:
            caption = caption[:597] + "..."
        figs.append({"url": src, "caption": caption})
    return figs


def _try_doi_page(doi):
    if not doi:
        return []
    try:
        r = _get(f"https://doi.org/{doi}", headers=HEADERS)
        html, page_url = r.text, r.url
    except Exception as e:
        logger.debug(f"DOI page fetch failed for {doi}: {e}")
        return []

    license_note = _get_license_note(html, page_url)
    domain = urlparse(page_url).netloc

    if "springernature" in domain or "nature.com" in domain or "biomedcentral" in domain:
        figs = _springer_figures(html, page_url)
    else:
        figs = _generic_figures(html, page_url)

    # Attach license to each figure
    for fig in figs:
        fig["license"] = license_note
        fig["source_url"] = page_url

    logger.debug(f"DOI {doi}: {len(figs)} figures via {'Springer' if 'nature' in domain else 'generic'} parser")
    return figs


# ── Figure selection ──────────────────────────────────────────────────────────

def _pick_best(figures, llm_client, llm_model):
    if len(figures) == 1 or not llm_client:
        return figures[0]
    captions = "\n".join(f"{i+1}. {f['caption'][:300]}" for i, f in enumerate(figures))
    try:
        resp = llm_client.messages.create(
            model=llm_model, max_tokens=10,
            messages=[{"role": "user", "content": (
                "Which figure caption best represents the main finding of the paper?\n"
                "Return only the number (e.g. 2), nothing else.\n\n"
                f"Captions:\n{captions}"
            )}],
        )
        idx = int(resp.content[0].text.strip()) - 1
        return figures[max(0, min(idx, len(figures) - 1))]
    except Exception:
        return figures[0]


# ── Public entry point ────────────────────────────────────────────────────────

def get_oa_figure(pmid, doi=None, email=None, ncbi_api_key=None,
                  llm_client=None, llm_model=None):
    """Return {url, caption, credit} or None."""
    email = email or os.getenv("ENTREZ_EMAIL", "")

    # Strategy 1 + 2: PMC XML
    pmcid, pmc_figs = _try_pmc(pmid, email, ncbi_api_key)
    if pmc_figs:
        chosen = _pick_best(pmc_figs, llm_client, llm_model)
        return {
            "url": chosen["url"],
            "caption": chosen["caption"],
            "credit": f"PMC Open Access ({pmcid}). {chosen.get('license', '')}",
            "pmcid": pmcid,
        }

    # Strategy 3: DOI landing page
    if doi:
        doi_figs = _try_doi_page(doi)
        if doi_figs:
            chosen = _pick_best(doi_figs, llm_client, llm_model)
            src = chosen.get("source_url", f"https://doi.org/{doi}")
            return {
                "url": chosen["url"],
                "caption": chosen["caption"],
                "credit": f"{src}. {chosen.get('license', '')}",
                "pmcid": pmcid or "",
            }

    logger.info(f"PMID {pmid}: no accessible figure found")
    return None
