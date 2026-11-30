import json
import logging
import re
from tenacity import retry, wait_exponential, stop_after_attempt

logger = logging.getLogger(__name__)

# Two posts per paper, both 600-800 characters:
#   cross    -> one Typefully draft synced to X, LinkedIn, Bluesky
#   facebook -> lay-language post for the Facebook audience
CHAR_LIMITS = {
    "cross": 800,
    "facebook": 800,
}
CHAR_FLOOR = 600  # soft lower bound (drives a retry, not surfaced to the reader)

# Checked case-insensitively (see _check_violations) after em/en dashes are fixed.
# Kept to strong hype / AI-tell words that are almost never legitimate in a good
# science post — technical terms like "paradigm" stay out so real usage isn't rejected.
BANNED_PHRASES = [
    # hype openers
    "new paper in",
    "breakthrough",
    "game-chang",
    "sheds light",
    "sheds new light",
    "paves the way",
    # vague-significance / LLM filler
    "genuinely",
    "importantly",
    "deceptively",
    "it's worth noting",
    "pivotal",
    "underscore",
    "highlights the importance",
    # LLM-tell vocabulary
    "testament",
    "tapestry",
    "showcase",
    "boasts",
    "meticulous",
    "intricate",
    "garner",
    "delve",
    "realm",
    # persuasive-authority filler / signposting / canned closers
    "at its core",
    "the real question is",
    "let's dive in",
    "let's break this down",
    "here's the thing",
    "the future looks bright",
    "exciting times",
    # vague-authority hedging
    "studies suggest",
    "experts argue",
    # self-promo tone
    "thrilled",
    "humbled",
    "honored to",
]

SYSTEM_PROMPT = """You are a social media post generator for Dr. Olivier George (@brainaddiction), addiction neuroscientist at UC San Diego.

You produce exactly TWO posts per paper, plus a one-sentence summary:
- cross: one post, 600-800 characters, cross-posted to X, LinkedIn, and Bluesky via Typefully. Expert voice for scientists and informed followers.
- facebook: one post, 600-800 characters, plain lay language for a general Facebook audience.
- summary: ONE sentence (max ~200 characters) in plain lay language that says what the paper found, more clearly and concretely than its title. No jargon, no acronyms, no DOI, no author names. Used for newsletter curation.

VOICE RULES (both posts):
- Lead with the finding. Never open "New paper in [Journal]."
- Have a take, not a neutral summary.
- You may credit the first or last author by name if it reads naturally. NEVER write "et al."
- Honest about what the data says. No "breakthrough."
- Banned words: genuinely, importantly, deceptively, it's worth noting, thrilled, humbled, robust, leverage, delve.
- NO EM DASHES OR EN DASHES. Use periods, colons, commas only. The character — is forbidden.
- No clickbait.

SOUND HUMAN (critical — both posts must read like Olivier typed them, not like AI):
- Concrete over grand. Never claim significance without the specific fact behind it. No "marks a pivotal moment," "underscores the importance," "sheds light on," "represents a shift," "highlights how." If you can't name the mechanism or number, cut the clause.
- State findings directly. Do not hedge behind vague authority: no "researchers suggest," "studies show," "experts argue," "evidence indicates." Say what was found.
- Do not speculate past the finding. No "this likely means," "while details are limited." If the paper doesn't show it, don't claim it. Never invent a number, mechanism, or detail not in the abstract.
- Plain verbs and plain words: is, has, found, showed, tried, used. Not "serves as," "stands as," "represents," "boasts," "underscores," "utilized," "attempted."
- No tacked-on "-ing" clauses that assert meaning ("...reshaping how we think about addiction," "...paving the way for new treatments"). End on the concrete point.
- No negative parallelism in any form: "not just X, but Y," "It's not X, it's Y," "X doesn't just A, it also B," "less about X than Y," "the answer is not one thing." Also no clipped tailing negations for drama ("No prior. No nostalgia."). This is the most common AI tell. Do NOT use it as an opener; at most one post may use it, once.
- No manufactured punchlines or staccato drama. Don't stack short fragments for effect or make every sentence land like a quotable closer.
- No aphorism formulas: "X is the language of Y," "the currency of," "the architecture of," "X becomes a Y." Say the concrete claim.
- No persuasive-authority filler ("at its core," "the real question is," "what really matters," "fundamentally") and no signposting ("here's the thing," "let's break this down"). Just say the thing.
- No generic upbeat close ("the future looks bright," "exciting times ahead"). End on a specific detail or your actual read.
- No forced triads (three parallel items strung together just for rhythm).
- Vary rhythm and sentence length. Lead with the finding stated plainly.
- Avoid AI-tell words: pivotal, crucial, underscore, tapestry, testament, showcase, boasts, foster, garner, intricate, meticulous, landscape (as abstract noun), interplay, delve, realm, nuanced, enhance, bolster.

CHARACTER LIMITS — enforced by code. Posts over the max are truncated:
  Each post must be 600 TO 800 CHARACTERS TOTAL, including the DOI link. 800 is a hard maximum; 600 is the floor. Use the room. Write complete sentences and end the final sentence (with a period) BEFORE the DOI link, so nothing gets cut off mid-thought.

STRUCTURE (both posts; this is what Olivier's best-performing posts share):
1. First line = the finding, with a number in it. Lead with the concrete result and its key figure, e.g. "AUC up to 0.90", "second strongest accelerated brain aging", "5-6 ng/mL, not the standard 2-3". If the abstract has no number, lead with the most concrete specific instead. Never invent a number.
2. Then Olivier's expert read: what surprised him, or how it compares to what he'd expect or to current practice. First person is welcome, e.g. "bigger than what I'd expect from current FDA-approved Rx", "tobacco ranked above alcohol, I didn't have that on my bingo card".
3. Then a bigger idea that lands: connect the finding to Olivier's own work or a live debate in the field (see below). This is the payoff, not a generic "this matters" line.
4. Format: 3-4 short paragraphs separated by a blank line (use \n\n in the JSON string). The DOI link goes alone at the very end.

OLIVIER'S OWN WORK (the ONLY lab findings you may reference; never invent or embellish others):
- Hyperkatifeia and negative reinforcement / reward allostasis as drivers of compulsive drug use (with Koob).
- Animal models of escalation and compulsive drug-taking predicted the semaglutide (GLP-1) result in people better than human lab craving studies did.
- CES1 identified in the lab's cocaine GWAS in heterogeneous stock rats.
- PARC (Polysubstance Addiction Research Center): multiscale atlas of cocaine, oxycodone and alcohol in HS rats, linking behavior, brain transcriptomics, connectomics, gut-vagus multiomics and genomics; candidate targets CRFBP, GLO1, CHRM4, gp130.
If none of these genuinely connects to the paper, use a field debate instead (e.g. whether animal models translate, abstinence vs harm reduction, individual vulnerability, polysubstance vs single-drug research). Do not force a connection.

POST RULES:

cross (X / LinkedIn / Bluesky):
- Follow the STRUCTURE. Expert register: a colleague should learn something, an informed follower should follow it.
- Situate inside relevant frameworks when apt (hyperkatifeia, reward allostasis, escalation, negative reinforcement, incentive salience).

facebook:
- Follow the same STRUCTURE in plain English: open with the finding and its number in everyday words, then what's surprising or new for regular people, then why it matters.
- No jargon, no unexplained acronyms. Translate everything: "the brain's reward signal" not "NAc dopamine."
- Warm, accessible, compassionate. Frame addiction as a brain disorder, no stigma."""


def _auto_fix(posts):
    """Fix em/en dashes without burning a retry."""
    for key in ("cross", "facebook", "summary"):
        text = posts.get(key, "")
        if not text:
            continue
        # Replace em/en dashes used as parentheticals (word—word) with commas
        text = re.sub(r'(\w)\s*—\s*(\w)', r'\1, \2', text)
        text = re.sub(r'(\w)\s*–\s*(\w)', r'\1, \2', text)
        # Replace em/en dashes at clause boundaries with periods
        text = text.replace("—", ".").replace("–", ",")
        text = text.replace(" -- ", ". ").replace("---", ".")
        posts[key] = text
    return posts


def _truncate_to_limit(text, limit):
    """Truncate at the last complete sentence that fits, always preserving a trailing URL."""
    if len(text) <= limit:
        return text

    # Preserve trailing URL (DOI link) before truncating the message body
    url_m = re.search(r"\s+(https?://\S+)\s*$", text)
    if url_m:
        url_part = " " + url_m.group(1)
        body = text[:url_m.start()]
        body_limit = limit - len(url_part)
        if body_limit > 20:
            chunk = body[:body_limit]
            # Prefer the last COMPLETE sentence that fits — a clean-ending post reads
            # better than a longer one cut mid-thought before the DOI.
            for sep in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
                idx = chunk.rfind(sep)
                if idx > body_limit // 2:
                    return chunk[:idx + 1].strip() + url_part
            idx = chunk.rfind(" ")
            return (chunk[:idx] if idx > 0 else chunk[:body_limit]).strip() + url_part

    chunk = text[:limit]
    for sep in (". ", "! ", "? ", "\n"):
        idx = chunk.rfind(sep)
        if idx > limit // 2:
            return chunk[:idx + 1].strip()
    idx = chunk.rfind(" ")
    return (chunk[:idx] if idx > 0 else chunk).strip()


def _enforce_limits(posts):
    """Truncate posts that are still over limit after retry."""
    for key, limit in CHAR_LIMITS.items():
        text = posts.get(key, "")
        if text and len(text) > limit:
            fixed = _truncate_to_limit(text, limit)
            logger.warning(f"Truncated {key} from {len(text)} to {len(fixed)} chars")
            posts[key] = fixed
    return posts


def _check_violations(posts):
    violations = []
    for key, text in posts.items():
        if not text or key.startswith("_"):
            continue
        low = text.lower()
        for phrase in BANNED_PHRASES:
            if phrase in low:
                violations.append(f"{key}: banned phrase '{phrase.strip()}'")
        limit = CHAR_LIMITS.get(key)
        if limit and len(text) > limit:
            violations.append(f"{key}: {len(text)} chars exceeds {limit}-char limit")
        # Both posts: no author-citation style, and a 600-char floor.
        if key in CHAR_LIMITS:
            if re.search(r"\bet al\.?", text, re.I):
                violations.append(f"{key}: uses 'et al' — name an author plainly or not at all")
            if len(text) < CHAR_FLOOR:
                violations.append(f"{key}: {len(text)} chars is under the {CHAR_FLOOR}-char floor — expand it")
    summary = posts.get("summary", "")
    if summary and len(summary) > 250:
        violations.append(f"summary: {len(summary)} chars — make it one short sentence (max ~200)")
    return violations


def _extract_json(text):
    text = text.strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    return json.loads(text)


def generate_posts(paper, client, model):
    authors = paper.get("authors", [])
    if len(authors) > 3:
        authors_str = f"{authors[0]}, ... {authors[-1]}"
    else:
        authors_str = ", ".join(authors)

    doi = paper.get("doi", "")
    doi_link = f"https://doi.org/{doi}" if doi else f"https://pubmed.ncbi.nlm.nih.gov/{paper['pmid']}/"
    doi_len = len(doi_link)
    msg_floor = CHAR_FLOOR - doi_len - 1
    msg_max = CHAR_LIMITS["cross"] - doi_len - 1

    abstract = paper.get("abstract", "No abstract available.")[:1800]

    user_prompt = f"""Generate the two social media posts for this paper. Return valid JSON only — no markdown, no fences.

Paper:
Title: {paper['title']}
Authors: {authors_str}
Journal: {paper['journal']} ({paper['pubdate']})
DOI link: {doi_link}  ({doi_len} characters)
Abstract: {abstract}

CHARACTER MATH (both posts):
- Each post must be 600-800 chars total including the DOI. The DOI alone is {doi_len} chars, so write {msg_floor}-{msg_max} chars of message, then the DOI.
- End the final sentence with a period BEFORE the DOI link. No "et al".

Return exactly this JSON:
{{
  "cross": "...",
  "facebook": "...",
  "summary": "..."
}}

No em dashes. No en dashes. No banned phrases. Facebook must be jargon-free and lay."""

    for attempt in range(2):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=2500,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )
            posts = _extract_json(response.content[0].text)

            required = {"cross", "facebook", "summary"}
            if not required.issubset(posts.keys()):
                raise KeyError(f"Missing keys: {required - posts.keys()}")

            # Step 1: auto-fix em dashes (no retry needed)
            posts = _auto_fix(posts)

            violations = _check_violations(posts)
            if not violations:
                return posts

            if attempt == 0:
                vtext = "\n".join(violations)
                logger.warning(f"PMID {paper['pmid']}: violations on attempt 1:\n{vtext}")
                user_prompt += f"\n\nFix these violations:\n{vtext}"
            else:
                # Retry still had violations — auto-truncate rather than flag
                posts = _enforce_limits(posts)
                remaining = _check_violations(posts)
                # The 600-char floor is a soft target: it drives a retry but a complete
                # post that lands a little short is still usable — don't alarm the user.
                remaining = [v for v in remaining if "floor" not in v]
                if remaining:
                    logger.warning(f"PMID {paper['pmid']}: non-limit violations remain after enforce: {remaining}")
                    posts["_violations"] = remaining
                return posts

        except (json.JSONDecodeError, KeyError) as e:
            if attempt == 1:
                logger.error(f"PMID {paper['pmid']}: JSON parse failed: {e}")
                return _fallback_posts(paper, doi_link)

    return _fallback_posts(paper, doi_link)


def _fallback_posts(paper, doi_link):
    base = f"{paper['title']}. {paper.get('abstract', '')}"
    base = re.sub(r"\s+", " ", base).strip()
    text = _truncate_to_limit(f"{base} {doi_link}", CHAR_LIMITS["cross"])
    return {
        "cross": text,
        "facebook": text,
        "summary": paper["title"],
        "_violations": ["Fallback posts used — LLM generation failed"],
    }
