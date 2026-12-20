#!/usr/bin/env python3
"""Generalized publication abstract analyzer & word cloud generator.

Works with exact, unambiguous researcher identities:
  1. A local BibTeX file (--bib papers.bib, e.g. Google Scholar / DBLP export)
  2. Exact OpenAlex Author ID (--openalex-id A5077362985) or ORCID (--orcid 0000-...)
  3. Exact Semantic Scholar Author ID (--semantic-scholar-id 3209719)
  4. Exact arXiv author query (--arxiv-author 'au:"Raj Dabre"')
  5. Name lookup (--author "Jane Doe" --affiliation "...") with --list-authors
     disambiguation (refuses to guess when multiple authors match!)

Outputs inside --out-dir:
  - wordcloud_dark.png / wordcloud_light.png
  - era_evolution.png
  - keyword_analysis.json
  - papers_with_abstracts.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Generic English + scholarly boilerplate stopwords (field-agnostic)
STOPWORDS = set("""
a an the and or but if while as at by for with about against between into through during
before after above below to from up down in out on off over under again further then once
here there when where why how all any both each few more most other some such no nor not
only own same so than too very s t can will just don should now is are was were be been
being have has had having do does did doing this that these those it its they them their
theirs we our ours us i me my you your he she his her him who which what whom whose also
even still already however therefore thus moreover furthermore although though because
since unless until whether either neither paper work study article survey review propose
proposed proposes proposing present presented presents introduce introduced introduces
show shows shown showing demonstrate demonstrates demonstrated demonstrating find finds
found finding result results report reported reports evaluate evaluated evaluates
evaluating evaluation experiment experiments experimental method methods methodology
approach approaches technique techniques task tasks problem problems challenge challenges
challenging issue issues analysis analyze analyzed explore explored explores exploring
investigate investigated investigates investigating address addressed addresses addressing
improve improves improved improving improvement improvements achieve achieves achieved
achieving perform performs performed performing use used uses using utilize utilized
utilizing based via well much many several various different across within without among
upon toward towards given due high low large small better best worse worst strong
stronger strongest significant significantly effective effectively efficient efficiently
comparable superior state art sota new novel first second third existing previous current
recent widely commonly often typically especially particularly specifically instead overall
finally total number rate level levels size scale time case cases way ways set sets type
types form forms part parts role order end fact addition contrast example eg ie etc al et
vs per one two three four five six seven eight nine ten hundred thousand million billion
percent percentage available public publicly open openly release released releasing code
github url https http www org com arxiv could would may might must shall need needs needed
allow allows allowed enable enables enabled provide provides provided make makes made
take takes taken lead leads led help helps helped lack lacks lacking remain remains
remaining become becomes becoming require requires required rely relies relying suffer
suffers suffered focus focuses focused focusing aim aims aimed aiming consider considered
considers compare compared compares comparing comparison build builds built building
develop developed develops developing conduct conducted create created creating obtain
obtained obtaining observe observed observing reveal reveals revealed revealing highlight
highlights highlighted highlighting capture captures captured capturing leverage leverages
leveraging exploit exploits exploiting employ employs employing train trained training test
tested testing performance quality accuracy metric metrics score scores average increase
increases increased decrease decreases decreased reduction reduce reduces reduced gain
gains outperform outperforms outperformed outperforming surpass surpasses beat beats
data dataset datasets corpus corpora source target pair pairs sentence sentences text texts
document documents word words token tokens sample samples example examples output outputs
input inputs feature features information knowledge context content system systems model
models language languages great major key main real world simple complex general specific
standard common well-known better higher lower larger smaller multiple single various
furthermore additionally notably finally respectively namely particularly especially
despite like points point gap gaps describe describes described describing collection
setting settings scenario scenarios direction directions spanning span spans extremely
competitive comprehensive effectiveness research findings framework frameworks state-of-the-art
high-quality limited related shared baseline baselines capability capabilities empirical
natural processing resource resources widely extensively largely strongly heavily purely
non-trivial well-established long-standing rapid rapidly increasingly existing directly
specifically ultimately closely largely similarly conversely notably importantly primarily
""".split())

# Domain-agnostic font candidates across macOS / Linux / Windows
FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Avenir Next.ttc",
    "/System/Library/Fonts/Supplemental/GillSans.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf",
]

PALETTES = {
    "dark": {
        "bg_center": (21, 34, 61),
        "bg_edge": (11, 17, 32),
        "panel": "#0D1526",
        "title": "#F8FAFC",
        "subtitle": "#94A3B8",
        "rule": "#1E293B",
        "accent": "#38BDF8",
        "brand": "#60A5FA",
        "words": [
            "#60A5FA", "#38BDF8", "#2DD4BF", "#34D399", "#A78BFA", "#818CF8",
            "#F472B6", "#FB923C", "#FBBF24", "#93C5FD", "#C084FC", "#E2E8F0",
        ],
        "eras": ["#64748B", "#38BDF8", "#34D399"],
    },
    "light": {
        "bg_center": (255, 255, 255),
        "bg_edge": (241, 245, 249),
        "panel": "#FFFFFF",
        "title": "#0F172A",
        "subtitle": "#475569",
        "rule": "#CBD5E1",
        "accent": "#1D4ED8",
        "brand": "#1D4ED8",
        "words": [
            "#1D4ED8", "#0284C7", "#0D9488", "#059669", "#6D28D9", "#4F46E5",
            "#BE185D", "#C2410C", "#B45309", "#1E40AF", "#7E22CE", "#334155",
        ],
        "eras": ["#94A3B8", "#0284C7", "#059669"],
    },
}


def find_font() -> tuple[str | None, int]:
    for fp in FONT_CANDIDATES:
        if Path(fp).exists():
            idx = 2 if "Futura" in fp else 0
            try:
                ImageFont.truetype(fp, 24, index=idx)
                return fp, idx
            except Exception:
                try:
                    ImageFont.truetype(fp, 24, index=0)
                    return fp, 0
                except Exception:
                    continue
    return None, 0


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def clean_tex(s: str) -> str:
    s = re.sub(r"\{\\'([a-zA-Z])\}", lambda m: m.group(1), s or "")
    s = re.sub(r"\{\\v\{([a-zA-Z])\}\}", lambda m: m.group(1), s)
    return re.sub(r"\s+", " ", s.replace("{", "").replace("}", "")).strip()


def reconstruct_oa_abstract(inv: dict | None) -> str:
    if not inv:
        return ""
    pos_word = {}
    for w, positions in inv.items():
        for p in positions:
            pos_word[p] = w
    if not pos_word:
        return ""
    max_p = max(pos_word.keys())
    return re.sub(r"\s+", " ", " ".join(pos_word.get(i, "") for i in range(max_p + 1))).strip()


def http_get_json(url: str, mailto: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": f"ResearchKeywordCloud/1.0 (mailto:{mailto})"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def search_openalex_candidates(author: str, affiliation: str | None, mailto: str) -> list[dict]:
    data = http_get_json(f"https://api.openalex.org/authors?search={urllib.parse.quote(author)}&per-page=10", mailto)
    results = data.get("results", [])
    if affiliation:
        aff_l = affiliation.lower()
        filtered = [
            a for a in results
            if any(aff_l in (i.get("display_name") or "").lower() for i in (a.get("last_known_institutions") or []))
        ]
        if filtered:
            results = filtered
    return results


def format_candidate(a: dict) -> str:
    oid = a.get("id", "").split("/")[-1]
    name = a.get("display_name") or "?"
    orcid = (a.get("orcid") or "").replace("https://orcid.org/", "") or "none"
    works = a.get("works_count", 0)
    cites = a.get("cited_by_count", 0)
    insts = ", ".join(i.get("display_name", "") for i in (a.get("last_known_institutions") or [])[:2]) or "unknown affiliation"
    return f"  - {oid} | {name} | works={works}, citations={cites} | orcid={orcid} | {insts}"


def resolve_openalex_author(
    author: str | None,
    orcid: str | None,
    oa_id: str | None,
    affiliation: str | None,
    mailto: str,
    auto_pick: bool = False,
) -> tuple[str | None, str]:
    if oa_id:
        clean_id = oa_id.rstrip("/").split("/")[-1]
        data = http_get_json(f"https://api.openalex.org/authors/{clean_id}", mailto)
        return clean_id, data.get("display_name") or clean_id
    if orcid:
        clean_orcid = orcid.replace("https://orcid.org/", "").strip()
        data = http_get_json(f"https://api.openalex.org/authors?filter=orcid:{urllib.parse.quote(clean_orcid)}", mailto)
        results = data.get("results", [])
        if not results:
            raise SystemExit(f"No OpenAlex author found for ORCID {clean_orcid}.")
        a = results[0]
        return a["id"].split("/")[-1], a.get("display_name") or clean_orcid
    if author:
        results = search_openalex_candidates(author, affiliation, mailto)
        if not results:
            raise SystemExit(f"No OpenAlex author found for '{author}'.")
        # Refuse to silently guess when multiple plausible researchers match
        if len(results) > 1 and not auto_pick:
            print(f"Multiple OpenAlex authors matched '{author}':")
            for a in results[:8]:
                print(format_candidate(a))
            print("\nRe-run with --openalex-id <ID>, --orcid <ORCID>, --affiliation <INST>, --bib <FILE>, --arxiv-author <QUERY>, or --auto-pick.")
            raise SystemExit(2)
        a = results[0]
        return a["id"].split("/")[-1], a.get("display_name") or author
    return None, author or "Researcher"


def fetch_arxiv_by_author(query: str, max_results: int = 200) -> list[dict]:
    # Accept either raw arXiv search query (e.g. 'au:"Raj Dabre"') or plain name
    q = query.strip()
    if ":" not in q:
        q = f'au:"{q}"'
    url = f"https://export.arxiv.org/api/query?search_query={urllib.parse.quote(q)}&sortBy=submittedDate&sortOrder=descending&max_results={max_results}"
    req = urllib.request.Request(url, headers={"User-Agent": "ResearchKeywordCloud/1.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        xml_data = r.read()
    root = ET.fromstring(xml_data)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    papers = []
    for idx, en in enumerate(root.findall("a:entry", ns)):
        title_el = en.find("a:title", ns)
        summ_el = en.find("a:summary", ns)
        pub_el = en.find("a:published", ns)
        id_el = en.find("a:id", ns)
        if title_el is None or not title_el.text:
            continue
        aid = re.sub(r"v\d+$", "", id_el.text.split("/abs/")[-1]) if id_el is not None else f"ax_{idx}"
        yr = int(pub_el.text[:4]) if pub_el is not None and pub_el.text else None
        ab = re.sub(r"\s+", " ", summ_el.text).strip() if summ_el is not None and summ_el.text else ""
        papers.append({
            "key": f"arxiv_{aid}",
            "title": re.sub(r"\s+", " ", title_el.text).strip(),
            "year": yr,
            "arxiv": aid,
            "doi": f"10.48550/arXiv.{aid}",
            "abstract": ab,
            "source": "arxiv" if ab else "",
        })
    return papers


def fetch_s2_author_papers(s2_id: str) -> tuple[list[dict], str | None]:
    clean_id = s2_id.rstrip("/").split("/")[-1]
    url = f"https://api.semanticscholar.org/graph/v1/author/{urllib.parse.quote(clean_id)}?fields=name,papers.title,papers.year,papers.abstract,papers.externalIds"
    req = urllib.request.Request(url, headers={"User-Agent": "ResearchKeywordCloud/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print(f"Semantic Scholar API warning ({e}); continuing with other sources if provided.")
        return [], None
    papers = []
    for idx, wp in enumerate(data.get("papers") or []):
        ext = wp.get("externalIds") or {}
        ab = (wp.get("abstract") or "").strip()
        papers.append({
            "key": f"s2_{idx}",
            "title": (wp.get("title") or "").strip(),
            "year": wp.get("year"),
            "arxiv": ext.get("ArXiv") or "",
            "doi": ext.get("DOI") or "",
            "abstract": ab,
            "source": "semantic_scholar" if ab else "",
        })
    return papers, data.get("name")


def fetch_openalex_works(oa_id: str, mailto: str) -> list[dict]:
    works = []
    page = 1
    while True:
        url = f"https://api.openalex.org/works?filter=author.id:{oa_id}&per-page=200&page={page}&sort=publication_date:desc"
        data = http_get_json(url, mailto)
        batch = data.get("results", [])
        if not batch:
            break
        works.extend(batch)
        if len(works) >= data.get("meta", {}).get("count", 0) or page >= 5:
            break
        page += 1
        time.sleep(0.1)
    return works


def extract_field(entry: str, name: str) -> str:
    m = re.search(rf"\b{name}\s*=\s*\{{([^{{}}]*(?:\{{[^{{}}]*\}}[^{{}}]*)*)\}}", entry, re.S | re.I)
    if not m:
        m = re.search(rf'\b{name}\s*=\s*"([^"]*)"', entry, re.S | re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def parse_bib(bib_path: Path) -> list[dict]:
    txt = bib_path.read_text(encoding="utf-8", errors="ignore")
    entries = [e.strip() for e in re.split(r"\n(?=@)", txt.strip()) if e.strip().startswith("@")]
    papers = []
    for e in entries:
        mh = re.match(r"@(\w+)\s*\{\s*([^,]+),", e)
        if not mh:
            continue
        key = mh.group(2).strip()
        title = clean_tex(extract_field(e, "title"))
        yr = extract_field(e, "year")
        arxiv = extract_field(e, "arxiv").strip()
        doi = extract_field(e, "doi").strip()
        html = extract_field(e, "html").strip() or extract_field(e, "url").strip()
        abstract = clean_tex(extract_field(e, "abstract"))
        if not arxiv and "arxiv" in html.lower():
            m = re.search(r"(\d{4}\.\d{4,5})", html)
            if m:
                arxiv = m.group(1)
        if not doi and "doi.org/" in html:
            doi = html.split("doi.org/", 1)[1].strip()
        papers.append({
            "key": key,
            "title": title,
            "year": int(yr) if yr.isdigit() else None,
            "arxiv": arxiv,
            "doi": doi,
            "abstract": abstract,
            "source": "bibtex" if abstract else "",
        })
    return papers


def enrich_from_arxiv(papers: list[dict]) -> int:
    missing = [p for p in papers if not p["abstract"] and p.get("arxiv")]
    fetched = 0
    for i in range(0, len(missing), 25):
        chunk = missing[i:i+25]
        ids = ",".join(re.sub(r"v\d+$", "", p["arxiv"]) for p in chunk)
        url = f"https://export.arxiv.org/api/query?id_list={ids}&max_results=50"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ResearchKeywordCloud/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                xml_data = r.read()
            root = ET.fromstring(xml_data)
            ns = {"a": "http://www.w3.org/2005/Atom"}
            by_id = {}
            for en in root.findall("a:entry", ns):
                eid = re.sub(r"v\d+$", "", en.find("a:id", ns).text.split("/abs/")[-1])
                summ = en.find("a:summary", ns)
                if summ is not None and summ.text:
                    by_id[eid] = re.sub(r"\s+", " ", summ.text).strip()
            for p in chunk:
                aid = re.sub(r"v\d+$", "", p["arxiv"])
                if aid in by_id:
                    p["abstract"] = by_id[aid]
                    p["source"] = "arxiv"
                    fetched += 1
        except Exception as e:
            print(f"arXiv warning: {e}")
        time.sleep(0.35)
    return fetched


def gather_papers(args: argparse.Namespace) -> tuple[list[dict], str]:
    oa_id, display_name = None, args.label or args.author or "Researcher"
    oa_works: list[dict] = []
    extra_papers: list[dict] = []

    if args.openalex_id or args.orcid or args.author:
        oa_id, found_name = resolve_openalex_author(
            args.author, args.orcid, args.openalex_id, args.affiliation, args.mailto, auto_pick=args.auto_pick
        )
        if not args.label:
            display_name = found_name
        if oa_id:
            print(f"Resolved OpenAlex author: {found_name} ({oa_id})")
            oa_works = fetch_openalex_works(oa_id, args.mailto)
            print(f"Fetched {len(oa_works)} works from OpenAlex")

    if args.semantic_scholar_id:
        s2_papers, s2_name = fetch_s2_author_papers(args.semantic_scholar_id)
        if s2_name and not args.label and not oa_id:
            display_name = s2_name
        if s2_papers:
            print(f"Fetched {len(s2_papers)} works from Semantic Scholar")
            extra_papers.extend(s2_papers)

    if args.arxiv_author:
        ax_papers = fetch_arxiv_by_author(args.arxiv_author, max_results=args.max_arxiv)
        print(f"Fetched {len(ax_papers)} works from arXiv author query '{args.arxiv_author}'")
        extra_papers.extend(ax_papers)

    if args.bib:
        papers = parse_bib(Path(args.bib))
        print(f"Parsed {len(papers)} entries from {args.bib}")
    else:
        papers = []

    # Build lookup of candidate abstracts from OpenAlex + S2 + arXiv author feeds
    pool = []
    for w in oa_works:
        ab = reconstruct_oa_abstract(w.get("abstract_inverted_index"))
        pool.append({
            "title": (w.get("title") or "").strip(),
            "nt": norm(w.get("title") or ""),
            "year": w.get("publication_year"),
            "doi": (w.get("doi") or "").lower().replace("https://doi.org/", "").strip(),
            "arxiv": (w.get("doi") or "").split("arxiv.", 1)[1] if "arxiv." in (w.get("doi") or "").lower() else "",
            "abstract": ab,
            "source": "openalex" if ab else "",
        })
    for ep in extra_papers:
        pool.append({
            "title": ep["title"],
            "nt": norm(ep["title"]),
            "year": ep.get("year"),
            "doi": (ep.get("doi") or "").lower().strip(),
            "arxiv": ep.get("arxiv") or "",
            "abstract": ep.get("abstract") or "",
            "source": ep.get("source") or "",
        })

    if papers:
        # Enrich BibTeX list strictly (source of truth!) without injecting unrelated works
        matched = 0
        for p in papers:
            if p["abstract"]:
                continue
            np_t = norm(p["title"])
            pdoi = (p["doi"] or "").lower().strip()
            best_ab, best_src, best_s = "", "", 0.0
            for w in pool:
                if not w["abstract"]:
                    continue
                if pdoi and w["doi"] and pdoi == w["doi"]:
                    best_ab, best_src, best_s = w["abstract"], w["source"], 1.0
                    break
                if np_t and w["nt"]:
                    s = SequenceMatcher(None, np_t, w["nt"]).ratio()
                    if s > best_s:
                        best_s, best_ab, best_src = s, w["abstract"], w["source"]
            if best_s >= 0.84 and best_ab:
                p["abstract"] = best_ab
                p["source"] = best_src
                matched += 1
        print(f"Matched {matched} abstracts from open APIs")
        ax_n = enrich_from_arxiv(papers)
        if ax_n:
            print(f"Fetched {ax_n} additional abstracts from arXiv IDs")
    else:
        # Deduplicate merged pool by normalized title, preferring entries with abstracts
        grouped: dict[str, dict] = {}
        for idx, w in enumerate(pool):
            nt = w["nt"]
            if not nt:
                continue
            cur = grouped.get(nt)
            if cur is None or (not cur["abstract"] and w["abstract"]):
                grouped[nt] = {
                    "key": f"work_{idx}",
                    "title": w["title"],
                    "year": int(w["year"]) if isinstance(w["year"], int) else None,
                    "arxiv": w["arxiv"],
                    "doi": w["doi"],
                    "abstract": w["abstract"],
                    "source": w["source"],
                }
        papers = list(grouped.values())
        ax_n = enrich_from_arxiv(papers)
        if ax_n:
            print(f"Fetched {ax_n} additional abstracts from arXiv IDs")

    return papers, display_name


def nice_case(phrase: str) -> str:
    acronyms = {
        "llm": "LLM", "llms": "LLMs", "nmt": "NMT", "mt": "MT", "nlp": "NLP",
        "nlg": "NLG", "asr": "ASR", "vlm": "VLM", "vlms": "VLMs", "vqa": "VQA",
        "rag": "RAG", "rl": "RL", "ocr": "OCR", "ai": "AI", "ml": "ML",
        "gpu": "GPU", "cpu": "CPU", "api": "API", "dna": "DNA", "rna": "RNA",
        "mri": "MRI", "gnn": "GNN", "cnn": "CNN", "rnn": "RNN", "gan": "GAN",
        "gans": "GANs", "bert": "BERT", "gpt": "GPT", "bart": "BART", "bleu": "BLEU",
    }
    out = []
    for w in phrase.split():
        wl = w.lower()
        out.append(acronyms.get(wl, wl.capitalize()))
    return " ".join(out)


def extract_keywords(papers: list[dict], extra_stopwords: set[str], author_name: str = "", max_terms: int = 70) -> tuple[list[dict], dict[str, Counter], dict[str, int], list[str]]:
    name_tokens = {w for w in re.findall(r"[a-z]{2,}", (author_name or "").lower())}
    stop = STOPWORDS | extra_stopwords | name_tokens
    with_abs = [p for p in papers if p.get("abstract")]

    # Build 3 balanced career eras from actual publication years
    years = sorted(p["year"] for p in with_abs if p.get("year"))
    if years:
        y1 = years[len(years) // 3]
        y2 = years[(2 * len(years)) // 3]
        # Ensure distinct boundaries
        if y1 == y2:
            e_labels = [f"{years[0]}–{years[-1]}"]
            def get_era(yr): return e_labels[0]
        else:
            e_labels = [f"{years[0]}–{y1}", f"{y1+1}–{y2}", f"{y2+1}–{years[-1]}"]
            def get_era(yr):
                if yr is None: return e_labels[1]
                if yr <= y1: return e_labels[0]
                if yr <= y2: return e_labels[1]
                return e_labels[2]
    else:
        e_labels = ["All"]
        def get_era(yr): return "All"

    # Extract candidate unigrams, bigrams, and trigrams per paper (document frequency!)
    uni_df, uni_tf = Counter(), Counter()
    bi_df, bi_tf = Counter(), Counter()
    tri_df, tri_tf = Counter(), Counter()
    doc_terms: list[tuple[str, set[str]]] = []

    for p in with_abs:
        text = f"{p['title']} {p['abstract']}".lower()
        # Keep hyphenated terms intact except leading/trailing hyphens
        raw_tokens = [t.strip("-") for t in re.findall(r"[a-z][a-z0-9-]{1,}", text)]
        # Preserve phrase breaks at stopwords using sentinel None
        seq = [
            None if (t in stop or any(p in name_tokens for p in t.split("-")) or (len(t) <= 2 and t not in {"mt", "ai", "ml", "rl", "qa"}))
            else t
            for t in raw_tokens
        ]

        p_uni, p_bi, p_tri = Counter(), Counter(), Counter()
        for t in seq:
            if t:
                p_uni[t] += 1
        for i in range(len(seq) - 1):
            if seq[i] and seq[i + 1] and seq[i] != seq[i + 1]:
                p_bi[f"{seq[i]} {seq[i+1]}"] += 1
        for i in range(len(seq) - 2):
            if seq[i] and seq[i + 1] and seq[i + 2] and len({seq[i], seq[i+1], seq[i+2]}) == 3:
                p_tri[f"{seq[i]} {seq[i+1]} {seq[i+2]}"] += 1

        # Basic singular/plural fold for unigrams only when plural form has exact singular present
        for k, v in p_uni.items():
            uni_df[k] += 1
            uni_tf[k] += v
        for k, v in p_bi.items():
            bi_df[k] += 1
            bi_tf[k] += v
        for k, v in p_tri.items():
            tri_df[k] += 1
            tri_tf[k] += v

        era = get_era(p.get("year"))
        doc_terms.append((era, set(p_uni) | set(p_bi) | set(p_tri)))

    # Keep strong trigrams/bigrams first so they take priority over redundant fragments
    # Also skip noisy acronym-appended trigrams like "machine translation nmt" or "machine translation mt"
    selected: dict[str, dict] = {}
    absorbed_counts = Counter()

    def is_acronym_echo(phrase: str) -> bool:
        parts = phrase.split()
        if len(parts) < 3:
            return False
        last = parts[-1]
        if len(last) <= 4 and re.fullmatch(r"[a-z]+", last):
            initials = "".join(w[0] for w in parts[:-1])
            if last == initials or initials in last:
                return True
        return False

    for phrase, df in tri_df.most_common(60):
        if df < 3 or is_acronym_echo(phrase):
            continue
        selected[phrase] = {"term": phrase, "label": nice_case(phrase), "df": df, "tf": tri_tf[phrase], "ngram": 3}
        parts = phrase.split()
        absorbed_counts[f"{parts[0]} {parts[1]}"] += df
        absorbed_counts[f"{parts[1]} {parts[2]}"] += df
        for w in parts:
            absorbed_counts[w] += df

    # Promote top bigrams (including "machine translation") if not mostly subsumed by a trigram
    for phrase, df in bi_df.most_common(140):
        if df < 3:
            continue
        if absorbed_counts[phrase] >= df * 0.72:
            continue
        parts = phrase.split()
        # Skip reversed/echo pairs containing a generic acronym next to its parent word
        if len(parts) == 2 and any(len(p) <= 3 and p in {"mt", "nmt", "llm", "llms", "nlp", "nlg"} for p in parts):
            continue
        selected[phrase] = {"term": phrase, "label": nice_case(phrase), "df": df, "tf": bi_tf[phrase], "ngram": 2}
        for w in parts:
            absorbed_counts[w] += df

    # Add informative unigrams (stronger absorption so "Machine"/"Translation"/"Neural" don't echo phrases)
    skip_uni = {
        "model", "models", "language", "languages", "learning", "system", "systems",
        "quality", "task", "tasks", "training", "evaluation", "performance", "results",
        "data", "dataset", "datasets", "corpus", "corpora", "sentence", "sentences",
        "word", "words", "target", "source", "translation", "machine", "neural",
        "pre-trained", "pretrained", "fine-tuned", "tuned",
    }
    for w, df in uni_df.most_common(180):
        if df < 3 or w in skip_uni:
            continue
        if w.endswith("s") and w[:-1] in selected:
            continue
        if absorbed_counts[w] >= df * 0.45:
            continue
        selected[w] = {"term": w, "label": nice_case(w), "df": df, "tf": uni_tf[w], "ngram": 1}

    # Rank by document frequency (mild boost for multi-word phrases!)
    ranked = sorted(
        selected.values(),
        key=lambda x: (x["df"] * (1.12 if x["ngram"] >= 2 else 1.0), x["tf"]),
        reverse=True,
    )[:max_terms]

    # Add percentage & per-era counts
    era_counts: dict[str, Counter] = {e: Counter() for e in e_labels}
    era_totals: dict[str, int] = {e: 0 for e in e_labels}
    for era, terms in doc_terms:
        era_totals[era] += 1
        for item in ranked:
            if item["term"] in terms:
                era_counts[era][item["label"]] += 1

    n_abs = max(1, len(with_abs))
    for item in ranked:
        item["pct"] = round(100.0 * item["df"] / n_abs, 1)

    return ranked, era_counts, era_totals, e_labels


def render_wordcloud(ranked: list[dict], meta: dict, display_name: str, theme: str, out_path: Path, font_path: str | None, font_idx: int) -> None:
    pal = PALETTES[theme]
    W, H = 2400, 1400
    PAD_TOP, PAD_BOT = 148, 86
    CW, CH = W, H - PAD_TOP - PAD_BOT

    y_idx, x_idx = np.ogrid[:H, :W]
    dist = np.clip(np.sqrt(((x_idx - W * 0.5) / (W * 0.55)) ** 2 + ((y_idx - H * 0.48) / (H * 0.55)) ** 2), 0, 1)
    bg = np.zeros((H, W, 3), dtype=np.uint8)
    for c in range(3):
        bg[..., c] = (pal["bg_center"][c] * (1 - dist) + pal["bg_edge"][c] * dist).astype(np.uint8)
    img = Image.fromarray(bg)
    draw = ImageDraw.Draw(img)

    def load_f(size: int, bold: bool = True):
        if font_path:
            return ImageFont.truetype(font_path, size, index=font_idx if bold else 0)
        return ImageFont.load_default()

    f_title = load_f(44, True)
    f_sub = load_f(24, False)
    f_foot = load_f(20, False)

    title_str = f"{display_name.upper()} — RESEARCH KEYWORDS" if display_name else "RESEARCH KEYWORD LANDSCAPE"
    yr_span = f"{meta['year_min']}–{meta['year_max']}" if meta.get("year_min") else ""
    draw.text((80, 44), title_str, fill=pal["title"], font=f_title)
    draw.text(
        (80, 102),
        f"Sized by document frequency across {meta['papers_analyzed']} paper abstracts  ·  {meta['total_words']:,} words" + (f"  ·  {yr_span}" if yr_span else ""),
        fill=pal["subtitle"],
        font=f_sub,
    )
    draw.line([(80, 140), (W - 80, 140)], fill=pal["rule"], width=2)
    draw.line([(80, 140), (360, 140)], fill=pal["accent"], width=3)

    SCALE = 4
    GW, GH = CW // SCALE, CH // SCALE
    occ = np.zeros((GH, GW), dtype=np.bool_)
    rng = random.Random(42)

    dfs = [x["df"] for x in ranked]
    max_df, min_df = max(dfs), min(dfs)

    def font_size_for(df: int) -> int:
        n = (df - min_df) / max(1, (max_df - min_df))
        return int(round(24 + (n ** 0.56) * 92))

    def try_place(text: str, size: int, color: str, rotate: bool) -> bool:
        font = load_f(size, True)
        tmp = Image.new("L", (1, 1), 0)
        bbox = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad = max(6, int(size * 0.14))
        bw, bh = tw + pad * 2, th + pad * 2
        mask_img = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask_img).text((pad - bbox[0], pad - bbox[1]), text, fill=255, font=font)
        if rotate:
            mask_img = mask_img.rotate(90, expand=True)
            bw, bh = mask_img.size
        mw = max(1, (bw + SCALE - 1) // SCALE)
        mh = max(1, (bh + SCALE - 1) // SCALE)
        if mw >= GW - 4 or mh >= GH - 4:
            return False
        m_arr = np.array(mask_img.resize((mw, mh), Image.BILINEAR)) > 12
        cx, cy = GW / 2.0, GH / 2.0
        start_a = rng.uniform(0, 2 * math.pi)
        t = 0.0
        max_r = max(GW, GH) * 0.55
        while t < max_r * 3.0:
            r = t * 0.58
            x0 = int(round(cx + math.cos(t + start_a) * r * 1.48 - mw / 2.0))
            y0 = int(round(cy + math.sin(t + start_a) * r * 0.88 - mh / 2.0))
            t += 0.28
            if x0 < 10 or y0 < 4 or x0 + mw >= GW - 10 or y0 + mh >= GH - 4:
                continue
            if not np.any(occ[y0:y0+mh, x0:x0+mw] & m_arr):
                occ[y0:y0+mh, x0:x0+mw] |= m_arr
                colored = Image.new("RGBA", (bw, bh), color)
                colored.putalpha(mask_img)
                img.paste(colored, (x0 * SCALE, PAD_TOP + y0 * SCALE), colored)
                return True
        return False

    placed = 0
    for idx, item in enumerate(ranked):
        base_sz = font_size_for(item["df"])
        color = pal["words"][idx % len(pal["words"])]
        rotate = idx >= 10 and rng.random() < 0.14 and len(item["label"]) <= 18
        ok = False
        for shrink in (1.0, 0.9, 0.82, 0.74):
            if try_place(item["label"], max(18, int(round(base_sz * shrink))), color, rotate):
                placed += 1
                ok = True
                break
        if not ok and rotate:
            if try_place(item["label"], max(18, int(round(base_sz * 0.76))), color, False):
                placed += 1

    draw.line([(80, H - 72), (W - 80, H - 72)], fill=pal["rule"], width=2)
    top_summary = "  ·  ".join(f"{x['label']} ({x['df']})" for x in ranked[:6])
    draw.text((80, H - 52), f"Top concepts:  {top_summary}", fill=pal["subtitle"], font=f_foot)
    draw.text((W - 430, H - 52), "research-keyword-cloud", fill=pal["brand"], font=f_foot)

    img.save(out_path, "PNG", optimize=True)
    print(f"Saved {out_path} ({placed}/{len(ranked)} keywords placed)")


def render_evolution(ranked: list[dict], era_counts: dict[str, Counter], era_totals: dict[str, int], e_labels: list[str], display_name: str, theme: str, out_path: Path) -> None:
    if len(e_labels) < 2:
        return
    pal = PALETTES[theme]
    # Pick top 12 themes with highest total frequency or sharpest shift
    shifts = []
    for item in ranked[:32]:
        lbl = item["label"]
        pcts = [100.0 * era_counts[e][lbl] / max(1, era_totals[e]) for e in e_labels]
        shifts.append((lbl, item["df"], abs(pcts[-1] - pcts[0]), pcts))
    shifts.sort(key=lambda x: (x[2] * 0.7 + x[1] * 0.3), reverse=True)
    chosen = shifts[:12][::-1]

    fig, ax = plt.subplots(figsize=(12, 6.8), dpi=180)
    bg_hex = "#%02x%02x%02x" % pal["bg_edge"]
    fig.patch.set_facecolor(bg_hex)
    ax.set_facecolor(pal["panel"])

    y = np.arange(len(chosen))
    h = 0.72 / len(e_labels)
    for i, e in enumerate(e_labels):
        vals = [c[3][i] for c in chosen]
        offset = (i - (len(e_labels) - 1) / 2.0) * h
        ax.barh(y + offset, vals, height=h, color=pal["eras"][i % len(pal["eras"])], label=f"{e} (n={era_totals[e]})", edgecolor="none", alpha=0.92)

    ax.set_yticks(y)
    ax.set_yticklabels([c[0] for c in chosen], color=pal["title"], fontsize=10.2, fontweight="semibold")
    ax.set_xlabel("% of papers mentioning concept in title + abstract", color=pal["subtitle"], fontsize=10.2, labelpad=10)
    ax.tick_params(axis="x", colors=pal["subtitle"], labelsize=9.5)
    ax.grid(axis="x", color=pal["rule"], linestyle="--", linewidth=0.8)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(pal["rule"])

    fig.text(0.055, 0.935, f"Research Vocabulary Evolution — {display_name}", color=pal["title"], fontsize=15.5, fontweight="bold")
    fig.text(0.055, 0.895, "Share of abstracts mentioning each concept across career eras", color=pal["subtitle"], fontsize=10.2)
    ax.legend(loc="lower right", frameon=True, facecolor=bg_hex, edgecolor=pal["rule"], labelcolor=pal["title"], fontsize=9.5)

    plt.subplots_adjust(left=0.25, right=0.96, top=0.85, bottom=0.11)
    plt.savefig(out_path, facecolor=fig.get_facecolor(), dpi=180)
    plt.close(fig)
    print(f"Saved {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze publication abstracts and render keyword word clouds.")
    ap.add_argument("--bib", help="Path to local BibTeX file (e.g. Google Scholar export or papers.bib)")
    ap.add_argument("--author", help="Author name to search on OpenAlex (triggers disambiguation if ambiguous)")
    ap.add_argument("--affiliation", help="Optional affiliation hint to disambiguate common author names")
    ap.add_argument("--orcid", help="Exact ORCID ID (e.g. 0000-0002-1825-0097)")
    ap.add_argument("--openalex-id", help="Exact OpenAlex Author ID (e.g. A5077362985)")
    ap.add_argument("--semantic-scholar-id", help="Exact Semantic Scholar Author ID (e.g. 3209719)")
    ap.add_argument("--arxiv-author", help='Exact arXiv author query (e.g. au:"Raj Dabre")')
    ap.add_argument("--max-arxiv", type=int, default=200, help="Max results for --arxiv-author")
    ap.add_argument("--list-authors", action="store_true", help="List matching OpenAlex candidates and exit (for disambiguation)")
    ap.add_argument("--auto-pick", action="store_true", help="Allow picking top OpenAlex match when multiple authors share a name")
    ap.add_argument("--label", help="Custom display title on generated charts")
    ap.add_argument("--mailto", default="research-cloud@example.com", help="Polite-pool email for OpenAlex API")
    ap.add_argument("--out-dir", default="./research_cloud_out", help="Output directory")
    ap.add_argument("--theme", choices=["dark", "light", "both"], default="both")
    ap.add_argument("--max-terms", type=int, default=68)
    ap.add_argument("--extra-stopwords", default="", help="Comma-separated extra stopwords to exclude")
    args = ap.parse_args()

    if args.list_authors:
        if not args.author:
            ap.error("--list-authors requires --author")
        results = search_openalex_candidates(args.author, args.affiliation, args.mailto)
        if not results:
            print(f"No OpenAlex authors found for '{args.author}'.")
            return
        print(f"OpenAlex candidates for '{args.author}':")
        for a in results[:10]:
            print(format_candidate(a))
        return

    if not any([args.bib, args.author, args.orcid, args.openalex_id, args.semantic_scholar_id, args.arxiv_author]):
        ap.error("Provide at least one identity flag (--bib, --openalex-id, --orcid, --semantic-scholar-id, --arxiv-author, or --author)")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_path = out_dir / "papers_with_abstracts.json"

    papers, display_name = gather_papers(args)
    cache_path.write_text(json.dumps(papers, indent=2), encoding="utf-8")

    with_abs = [p for p in papers if p.get("abstract")]
    years = [p["year"] for p in with_abs if p.get("year")]
    meta = {
        "display_name": display_name,
        "total_papers": len(papers),
        "papers_analyzed": len(with_abs),
        "coverage_pct": round(100.0 * len(with_abs) / max(1, len(papers)), 1),
        "total_words": sum(len(p["abstract"].split()) for p in with_abs),
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
    }
    print(f"Abstract coverage: {meta['papers_analyzed']}/{meta['total_papers']} ({meta['coverage_pct']}%) | {meta['total_words']:,} words")
    if not with_abs:
        raise SystemExit("No abstracts found to analyze.")

    extra_sw = {w.strip().lower() for w in args.extra_stopwords.split(",") if w.strip()}
    ranked, era_counts, era_totals, e_labels = extract_keywords(papers, extra_sw, author_name=display_name, max_terms=args.max_terms)

    report = {
        "meta": meta,
        "era_labels": e_labels,
        "era_totals": era_totals,
        "keywords": ranked,
        "eras": {e: dict(c) for e, c in era_counts.items()},
        "missing_abstracts": [p["title"] for p in papers if not p.get("abstract")],
    }
    (out_dir / "keyword_analysis.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    font_path, font_idx = find_font()
    themes = ["dark", "light"] if args.theme == "both" else [args.theme]
    for th in themes:
        render_wordcloud(ranked, meta, display_name, th, out_dir / f"wordcloud_{th}.png", font_path, font_idx)
    render_evolution(ranked, era_counts, era_totals, e_labels, display_name, themes[0], out_dir / "era_evolution.png")


if __name__ == "__main__":
    main()
