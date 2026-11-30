import os
import json
import time
import logging
from datetime import datetime, timedelta
from Bio import Entrez
from tenacity import retry, wait_exponential, stop_after_attempt

logger = logging.getLogger(__name__)

PUBMED_QUERY = """( (
"Substance-Related Disorders"[MeSH] OR "Behavior, Addictive"[MeSH] OR "Substance Withdrawal Syndrome"[MeSH]
OR "Alcoholism"[MeSH] OR "Tobacco Use Disorder"[MeSH] OR "Opioid-Related Disorders"[MeSH]
OR "Cocaine-Related Disorders"[MeSH] OR "Amphetamine-Related Disorders"[MeSH]
OR addiction OR "drug dependence" OR "substance use disorder" OR "substance use" OR "drug addiction" OR "alcohol addiction"
OR "nicotine dependence" OR "opioid dependence" OR "drug withdrawal" OR "alcohol withdrawal" OR "nicotine withdrawal"
OR "drug relapse" OR "drug-seeking" OR abstinence OR craving OR reinforcement OR reward
OR compulsion OR "motivated behavior" OR "habit formation"
OR polysubstance OR "polysubstance use" OR polydrug OR "poly-drug" OR "poly drug use"
OR alcohol OR ethanol OR nicotine OR tobacco OR cigarette OR vaping OR "e-cigarette"
OR opioid OR opioids OR heroin OR fentanyl OR morphine OR oxycodone OR hydrocodone OR buprenorphine OR methadone OR naloxone OR naltrexone
OR cocaine OR methamphetamine OR amphetamine OR stimulant OR "psychostimulant"
OR cannabis OR cannabinoid OR marijuana OR THC OR tetrahydrocannabinol
OR ketamine OR MDMA OR ecstasy OR benzodiazepine OR barbiturate
OR hallucinogen OR psychedelic OR psilocybin OR LSD OR inhalant OR kratom OR GHB OR "nitrous oxide"
OR escalation OR "escalation of intake" OR "escalation of drug intake" OR motivation
OR compulsive OR compulsivity OR "addiction severity" OR "individual differences" OR vulnerability OR resilience
)
AND
(
"Neurobiology"[MeSH] OR "Neurons"[MeSH] OR "Brain"[MeSH] OR "Neural Pathways"[MeSH] OR "Synapses"[MeSH]
OR "Receptors, Neurotransmitter"[MeSH] OR "Neurotransmitter Agents"[MeSH]
OR "Proteomics"[MeSH] OR "Metabolomics"[MeSH] OR "Transcriptome"[MeSH] OR "Epigenomics"[MeSH] OR "Genomics"[MeSH]
OR "Microbiota"[MeSH] OR "Magnetic Resonance Imaging"[MeSH] OR "Positron-Emission Tomography"[MeSH]
OR "Diffusion Tensor Imaging"[MeSH] OR "Electroencephalography"[MeSH] OR "Neuronal Plasticity"[MeSH]
OR neuroplasticity[All Fields] OR neuroinflammation[All Fields]
OR "Behavior, Animal"[MeSH] OR "Animals"[MeSH] OR "Rats"[MeSH] OR "Mice"[MeSH] OR "Models, Animal"[MeSH]
OR "In Vitro Techniques"[MeSH] OR "Translational Research, Biomedical"[MeSH]
OR biology OR neurobiology OR neuroscience OR brain OR neuron OR neuronal OR circuit OR circuitry OR synaptic
OR receptor OR agonist OR antagonist OR neurotransmitter OR dopamine OR serotonin OR glutamate OR GABA
OR neuropeptide OR "stress response" OR "HPA axis" OR imaging OR MRI OR fMRI OR PET OR DTI OR EEG
OR electrophysiology OR calcium OR optogenetics OR chemogenetics OR proteomic OR metabolomic OR transcriptomic
OR epigenomic OR microbiome OR connectome OR "network analysis" OR "systems biology" OR "machine learning"
OR "computational modeling" OR "neural dynamics" OR glia OR astrocyte OR microglia OR neuroimmune
OR "synaptic plasticity" OR neurocircuit OR "stress neurobiology" OR "animal model" OR "translational model"
OR "human study" OR "clinical cohort"
OR genetic OR genetics OR gene OR "gene expression" OR heritability OR heritable
OR GWAS OR "genome-wide association" OR polygenic OR "polygenic risk" OR SNP OR "single nucleotide polymorphism"
OR allele OR "genetic variant" OR "copy number variation" OR "quantitative trait"
OR "Genetic Predisposition to Disease"[MeSH] OR "Genome-Wide Association Study"[MeSH] OR "Polymorphism, Single Nucleotide"[MeSH]
OR microbiome OR "gut microbiome" OR "gut-brain axis" OR "gut-brain" OR "Gastrointestinal Microbiome"[MeSH]
OR multiomic OR multiomics OR "multi-omics" OR "multi-omic" OR "single-cell" OR "single cell"
OR "RNA sequencing" OR "RNA-seq" OR "scRNA-seq" OR "single-cell RNA sequencing" OR "spatial transcriptomics"
OR proteome OR metabolome OR lipidomics OR lipidome OR "DNA methylation" OR methylation OR chromatin OR histone
OR "Single-Cell Analysis"[MeSH] OR "Single-Cell Gene Expression Analysis"[MeSH]
OR behavior OR behaviour OR behavioral OR behavioural OR "self-administration" OR "conditioned place preference"
OR "operant conditioning" OR reinstatement OR extinction OR "reward learning" OR "decision-making" OR impulsivity
OR "nucleus accumbens" OR "Nucleus Accumbens"[MeSH] OR "cell-type-specific" OR "cell type specific"
OR "single-nucleus" OR "single-nucleus RNA sequencing" OR "snRNA-seq" OR "single-cell atlas"
OR connectomics OR "functional connectivity" OR "brain network" OR "brain-wide" OR "whole-brain imaging" OR "resting-state"
OR vagus OR vagal OR "vagus nerve" OR "Vagus Nerve"[MeSH] OR enteric OR "intestinal barrier" OR "gut barrier"
OR immunometabolic OR immunometabolism OR "whole-genome sequencing" OR "whole genome sequencing"
OR CRF OR "corticotropin-releasing factor" OR "corticotropin releasing factor" OR CRFBP OR GLO1 OR CHRM4 OR gp130
OR "heterogeneous stock"
)
AND
(
"Nature Neuroscience"[Journal] OR "Annual Review of Neuroscience"[Journal] OR "The Lancet Psychiatry"[Journal]
OR "Neuron"[Journal] OR "Nature Reviews Neuroscience"[Journal] OR "Science"[Journal] OR "Cell"[Journal]
OR "Nature Communications"[Journal] OR "Science Advances"[Journal] OR "Neuropsychopharmacology"[Journal]
OR "J Neurosci"[Journal] OR "eNeuro"[Journal] OR "Psychopharmacology (Berl)"[Journal] OR "Addiction Biology"[Journal]
OR "Addiction Neuroscience"[Journal] OR "Biological Psychiatry"[Journal] OR "Cell Reports"[Journal] OR "JAMA"[Journal]
OR "JAMA Psychiatry"[Journal] OR "Am J Psychiatry"[Journal] OR "Alcohol Clin Exp Res"[Journal]
OR "Drug Alcohol Depend"[Journal] OR "J Stud Alcohol Drugs"[Journal] OR "Alcohol Alcohol"[Journal]
OR "Addiction"[Journal] OR "Alcohol"[Journal] OR "Journal of Psychoactive Drugs"[Journal]
OR "Addictive Behaviors"[Journal] OR "Molecular Psychiatry"[Journal] OR "Translational Psychiatry"[Journal]
OR "Neuropharmacology"[Journal] OR "JAMA Intern Med"[Journal] OR "Addict Neurosci"[Journal] OR "Br J Pharmacol"[Journal]
OR "Sci Rep"[Journal] OR "Biol Psychiatry Glob Open Sci"[Journal] OR "Eur J Neurosci"[Journal]
OR "JAMA Netw Open"[Journal] OR "PLOS ONE"[Journal] OR "bioRxiv"[Journal] OR "Front Pharmacol"[Journal]
OR "Prog Neuropsychopharmacol Biol Psychiatry"[Journal] OR "Front Psychiatry"[Journal]
OR "Nicotine Tob Res"[Journal] OR "Physiol Behav"[Journal] OR "eLife"[Journal] OR "Nature Human Behaviour"[Journal]
OR "Nature Mental Health"[Journal] OR "Brain"[Journal] OR "Human Brain Mapping"[Journal] OR "Cereb Cortex"[Journal]
OR "Behavioural Brain Research"[Journal] OR "Behavioural Pharmacology"[Journal] OR "Neurobiology of Stress"[Journal]
OR "J Clin Invest"[Journal]
OR "Nature"[Journal] OR "Proc Natl Acad Sci U S A"[Journal] OR "Sci Transl Med"[Journal] OR "Curr Biol"[Journal]
OR "Nat Genet"[Journal] OR "Nat Rev Genet"[Journal] OR "Nat Methods"[Journal] OR "Nat Biotechnol"[Journal]
OR "Genome Biol"[Journal] OR "Genome Res"[Journal] OR "Cell Genom"[Journal] OR "Am J Hum Genet"[Journal]
OR "Neuroimage"[Journal] OR "Biol Psychiatry Cogn Neurosci Neuroimaging"[Journal]
OR "Brain Behav Immun"[Journal] OR "Nat Microbiol"[Journal] OR "Cell Host Microbe"[Journal]
OR "Microbiome"[Journal] OR "Gut Microbes"[Journal] OR "Gut"[Journal] OR "Cell Metab"[Journal]
OR "Psychoneuroendocrinology"[Journal]
OR "J Subst Use Addict Treat"[Journal] OR "Exp Clin Psychopharmacol"[Journal] OR "Pharmacol Biochem Behav"[Journal]
OR "Am J Drug Alcohol Abuse"[Journal] OR "Int J Drug Policy"[Journal] OR "Drug Alcohol Rev"[Journal]
) )"""


def _ncbi_sleep():
    time.sleep(0.11 if os.getenv("NCBI_API_KEY") else 0.34)


def _configure_entrez():
    Entrez.email = os.getenv("ENTREZ_EMAIL", "")
    api_key = os.getenv("NCBI_API_KEY")
    if api_key:
        Entrez.api_key = api_key


@retry(wait=wait_exponential(multiplier=1, min=1, max=10), stop=stop_after_attempt(3))
def search_pubmed(query=None, retmax=None, lookback_days=None):
    _configure_entrez()
    if query is None:
        query = PUBMED_QUERY
    if retmax is None:
        retmax = int(os.getenv("RETMAX", "20"))
    if lookback_days is None:
        lookback_days = int(os.getenv("LOOKBACK_DAYS", "2"))

    today = datetime.now()
    mindate = (today - timedelta(days=lookback_days)).strftime("%Y/%m/%d")
    maxdate = today.strftime("%Y/%m/%d")

    handle = Entrez.esearch(
        db="pubmed",
        term=query,
        sort="date",
        retmax=retmax,
        retmode="xml",
        mindate=mindate,
        maxdate=maxdate,
        datetype="edat",
    )
    result = Entrez.read(handle)
    handle.close()
    _ncbi_sleep()
    ids = result.get("IdList", [])
    logger.info(f"PubMed search returned {len(ids)} PMIDs (lookback={lookback_days}d)")
    return ids


@retry(wait=wait_exponential(multiplier=1, min=1, max=10), stop=stop_after_attempt(3))
def fetch_pubmed_details(id_list):
    if not id_list:
        return []
    _configure_entrez()
    handle = Entrez.efetch(db="pubmed", id=",".join(id_list), retmode="xml")
    records = Entrez.read(handle)
    handle.close()
    _ncbi_sleep()
    papers = [_parse_paper(r) for r in records.get("PubmedArticle", [])]
    return papers


def _parse_paper(record):
    citation = record["MedlineCitation"]
    article = citation["Article"]
    pmid = str(citation["PMID"])

    title = str(article.get("ArticleTitle", "No title"))

    authors = []
    for a in article.get("AuthorList", []):
        last = a.get("LastName", "")
        fore = a.get("ForeName", "")
        if last:
            authors.append(f"{fore} {last}".strip())

    journal_info = article.get("Journal", {})
    journal = str(journal_info.get("Title", "") or journal_info.get("ISOAbbreviation", ""))

    pub_date = journal_info.get("JournalIssue", {}).get("PubDate", {})
    year = str(pub_date.get("Year", ""))
    month = str(pub_date.get("Month", ""))
    day = str(pub_date.get("Day", ""))
    pubdate = " ".join(filter(None, [month, day, year])) or year or "Unknown date"

    abstract_obj = article.get("Abstract", {})
    abstract_texts = abstract_obj.get("AbstractText", [])
    if isinstance(abstract_texts, list):
        abstract = " ".join(str(t) for t in abstract_texts)
    else:
        abstract = str(abstract_texts)

    doi = ""
    for id_obj in record.get("PubmedData", {}).get("ArticleIdList", []):
        if str(getattr(id_obj, "attributes", {}).get("IdType", "")) == "doi":
            doi = str(id_obj)
            break

    affiliation = ""
    try:
        affiliation = str(
            article["AuthorList"][0].get("AffiliationInfo", [{}])[0].get("Affiliation", "")
        )
    except (KeyError, IndexError):
        pass

    return {
        "pmid": pmid,
        "doi": doi,
        "title": title,
        "authors": authors,
        "first_author": authors[0] if authors else "",
        "last_author": authors[-1] if len(authors) > 1 else (authors[0] if authors else ""),
        "journal": journal,
        "pubdate": pubdate,
        "abstract": abstract.strip() or "No abstract available.",
        "affiliation": affiliation,
    }


def load_seen_pmids(seen_file="seen_pmids.json"):
    if os.path.exists(seen_file):
        with open(seen_file) as f:
            return set(json.load(f))
    return set()


def save_seen_pmids(new_pmids, seen_file="seen_pmids.json"):
    existing = load_seen_pmids(seen_file)
    updated = list(existing | set(new_pmids))
    with open(seen_file, "w") as f:
        json.dump(updated, f, indent=2)
    logger.info(f"Saved {len(new_pmids)} new PMIDs to {seen_file} ({len(updated)} total)")


def filter_new_pmids(id_list, seen_file="seen_pmids.json"):
    seen = load_seen_pmids(seen_file)
    new = [p for p in id_list if p not in seen]
    logger.info(f"{len(new)} new PMIDs after filtering {len(seen)} already seen")
    return new
