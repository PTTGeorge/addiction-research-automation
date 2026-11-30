import json
import os
import logging

logger = logging.getLogger(__name__)

# Verified journal handles only — do not add unconfirmed entries
JOURNAL_HANDLES = {
    "Nature Neuroscience": {"x": "@NatureNeuro", "bluesky": None, "linkedin": "Nature Neuroscience"},
    "Neuron": {"x": "@NeuronCellPress", "bluesky": None, "linkedin": "Neuron / Cell Press"},
    "Cell": {"x": "@CellCellPress", "bluesky": None, "linkedin": "Cell Press"},
    "Science": {"x": "@ScienceMagazine", "bluesky": "@science.org", "linkedin": "Science"},
    "Nature Communications": {"x": "@NatureComms", "bluesky": None, "linkedin": "Nature Communications"},
    "Nature Reviews Neuroscience": {"x": "@NatRevNeuro", "bluesky": None, "linkedin": None},
    "Nature Human Behaviour": {"x": "@NatureHumBehav", "bluesky": None, "linkedin": None},
    "PLOS ONE": {"x": "@PLOSONE", "bluesky": None, "linkedin": "PLOS"},
    "eLife": {"x": "@eLife", "bluesky": "@elifesciences.org", "linkedin": "eLife"},
    "JAMA": {"x": "@JAMA_current", "bluesky": None, "linkedin": "JAMA"},
    "JAMA Psychiatry": {"x": "@JAMAPsychiatry", "bluesky": None, "linkedin": "JAMA Psychiatry"},
    "The Lancet Psychiatry": {"x": "@LancetPsych", "bluesky": None, "linkedin": "The Lancet"},
    "Biological Psychiatry": {"x": "@BiolPsychiatry", "bluesky": None, "linkedin": None},
    "Neuropsychopharmacology": {"x": "@NPPjournals", "bluesky": None, "linkedin": None},
    "Molecular Psychiatry": {"x": "@MolPsychiatry", "bluesky": None, "linkedin": None},
    "Science Advances": {"x": "@ScienceAdvances", "bluesky": None, "linkedin": None},
    "Journal of Neuroscience": {"x": "@JNeurosci", "bluesky": None, "linkedin": None},
    "Addiction Biology": {"x": "@AddictionBiol", "bluesky": None, "linkedin": None},
}

# Verified institution handles only
INSTITUTION_HANDLES = {
    "UC San Diego": {"x": "@UCSanDiego", "bluesky": "@ucsd.edu", "linkedin": "UC San Diego"},
    "University of California San Diego": {"x": "@UCSanDiego", "bluesky": "@ucsd.edu", "linkedin": "UC San Diego"},
    "UCSD": {"x": "@UCSanDiego", "bluesky": "@ucsd.edu", "linkedin": "UC San Diego"},
    "Harvard": {"x": "@Harvard", "bluesky": None, "linkedin": "Harvard University"},
    "Harvard University": {"x": "@Harvard", "bluesky": None, "linkedin": "Harvard University"},
    "Stanford": {"x": "@Stanford", "bluesky": None, "linkedin": "Stanford University"},
    "Stanford University": {"x": "@Stanford", "bluesky": None, "linkedin": "Stanford University"},
    "MIT": {"x": "@MIT", "bluesky": "@mit.edu", "linkedin": "MIT"},
    "Massachusetts Institute of Technology": {"x": "@MIT", "bluesky": "@mit.edu", "linkedin": "MIT"},
    "NIH": {"x": "@NIH", "bluesky": None, "linkedin": "National Institutes of Health"},
    "National Institutes of Health": {"x": "@NIH", "bluesky": None, "linkedin": "National Institutes of Health"},
    "NIDA": {"x": "@NIDAnews", "bluesky": None, "linkedin": "National Institute on Drug Abuse"},
    "National Institute on Drug Abuse": {"x": "@NIDAnews", "bluesky": None, "linkedin": "NIDA"},
    "Johns Hopkins": {"x": "@JohnsHopkins", "bluesky": None, "linkedin": "Johns Hopkins University"},
    "Johns Hopkins University": {"x": "@JohnsHopkins", "bluesky": None, "linkedin": "Johns Hopkins University"},
    "Columbia University": {"x": "@Columbia", "bluesky": None, "linkedin": "Columbia University"},
    "Yale": {"x": "@Yale", "bluesky": None, "linkedin": "Yale University"},
    "Yale University": {"x": "@Yale", "bluesky": None, "linkedin": "Yale University"},
    "Mount Sinai": {"x": "@IcahnMountSinai", "bluesky": None, "linkedin": "Icahn School of Medicine at Mount Sinai"},
    "Icahn School of Medicine": {"x": "@IcahnMountSinai", "bluesky": None, "linkedin": "Icahn School of Medicine at Mount Sinai"},
    "University of Pittsburgh": {"x": "@PittTweet", "bluesky": None, "linkedin": "University of Pittsburgh"},
    "University of Michigan": {"x": "@UMich", "bluesky": None, "linkedin": "University of Michigan"},
    "Northwestern University": {"x": "@Northwestern", "bluesky": None, "linkedin": "Northwestern University"},
    "University of Pennsylvania": {"x": "@Penn", "bluesky": None, "linkedin": "University of Pennsylvania"},
    "Rockefeller University": {"x": "@RockefellerUniv", "bluesky": None, "linkedin": "Rockefeller University"},
}


def get_journal_handles(journal_name):
    if not journal_name:
        return None
    jl = journal_name.lower()
    for key, handles in JOURNAL_HANDLES.items():
        if key.lower() in jl or jl in key.lower():
            return handles
    return None


def get_institution_handles(affiliation):
    if not affiliation:
        return None
    aff_lower = affiliation.lower()
    for key, handles in INSTITUTION_HANDLES.items():
        if key.lower() in aff_lower:
            return handles
    return None


def get_author_handles(author_name, author_handles_file="author_handles.json"):
    if not author_name or not os.path.exists(author_handles_file):
        return None
    try:
        with open(author_handles_file) as f:
            lookup = json.load(f)
        return lookup.get(author_name)
    except Exception as e:
        logger.debug(f"author_handles lookup failed: {e}")
        return None


def build_handles_summary(paper, author_handles_file="author_handles.json"):
    """Return {x: [...], bluesky: [...], linkedin: [...]} for the paper."""
    result = {"x": [], "bluesky": [], "linkedin": []}

    # Senior (last) author first
    author_handle = get_author_handles(paper.get("last_author", ""), author_handles_file)
    if author_handle:
        for p in result:
            h = author_handle.get(p)
            if h:
                result[p].append(h)

    # Institution (from first author affiliation)
    inst = get_institution_handles(paper.get("affiliation", ""))
    if inst:
        for p in result:
            h = inst.get(p)
            if h:
                result[p].append(h)

    # Journal last
    journal = get_journal_handles(paper.get("journal", ""))
    if journal:
        for p in result:
            h = journal.get(p)
            if h:
                result[p].append(h)

    return result
