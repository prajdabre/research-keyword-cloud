---
name: research-keyword-cloud
description: >-
  Analyzes a researcher's publication abstracts to extract top keywords/concepts,
  compute how their research focus evolved across eras, and generate a high-resolution
  frequency-sized word cloud plus an era-evolution bar chart. Use when a user asks to
  analyze their publications, visualize research keywords, build an academic word cloud,
  or summarize how their research themes evolved over time—using exact author IDs
  (ORCID, OpenAlex, Semantic Scholar, arXiv) or a BibTeX export.
---

# Research Keyword Cloud

Builds a publication-grade keyword frequency analysis, word cloud PNG, and era-evolution
chart from any researcher's publications using open scholarly APIs (**OpenAlex**,
**arXiv**, and optionally **Semantic Scholar**) plus an optional local BibTeX file
(e.g. a Google Scholar export or `papers.bib`).

> **Google Scholar note:** Automated requests to Google Scholar frequently hit CAPTCHA /
> bot checks. Never attempt to bypass a CAPTCHA. If the user gives only a Google Scholar
> URL, ask them to either:
> 1. Export their profile as BibTeX (*Profile → Select all → Export → BibTeX*), **or**
> 2. Provide an exact open identifier (**ORCID**, **OpenAlex ID**, **Semantic Scholar ID**,
>    or **arXiv author query**) or confirm their match from `--list-authors`.

## Identity Disambiguation (Always Do This First!)

Never silently assume a bare author name uniquely identifies the user. Prefer exact
identifiers in this order:

1. **Local BibTeX export (`--bib`)** — exact list of papers from Google Scholar / DBLP / Zotero / `al-folio`.
2. **ORCID (`--orcid 0000-...`)** — globally unique researcher ID.
3. **OpenAlex Author ID (`--openalex-id A5077362985`)** — exact OpenAlex profile.
4. **Semantic Scholar Author ID (`--semantic-scholar-id 3209719`)** — exact S2 profile (best-effort; falls back gracefully on HTTP 429).
5. **arXiv author query (`--arxiv-author 'au:"First Last"'`)** — direct arXiv API feed.
6. **Name lookup (`--author "First Last"`)** — ALWAYS disambiguate first with `--list-authors`:
   ```bash
   python3 ./scripts/analyze_research.py --author "First Last" --list-authors
   ```
   Show the returned candidates (OpenAlex ID, ORCID, works count, citations, affiliation)
   and confirm the exact match with the user before generating charts. The script itself
   refuses to guess and exits with status `2` when multiple authors match unless
   `--auto-pick` is explicitly passed.

## Steps

1. **Confirm dependencies** (`pillow`, `numpy`, `matplotlib`):
   ```bash
   python3 -c "import PIL, numpy, matplotlib; print('OK')"
   ```

2. **Disambiguate the researcher's identity** (see above) and combine exact IDs whenever
   helpful for maximum abstract coverage:
   - Exact OpenAlex ID + arXiv author feed:
     ```bash
     python3 ./scripts/analyze_research.py \
       --openalex-id A5077362985 \
       --arxiv-author 'au:"Raj Dabre"' \
       --out-dir ./research_cloud_out --theme both
     ```
   - ORCID (with optional custom chart label):
     ```bash
     python3 ./scripts/analyze_research.py \
       --orcid 0000-0002-1825-0097 \
       --out-dir ./research_cloud_out --theme both
     ```
   - BibTeX export enriched by exact OpenAlex / Semantic Scholar / arXiv IDs:
     ```bash
     python3 ./scripts/analyze_research.py \
       --bib /path/to/papers.bib \
       --openalex-id A5077362985 \
       --semantic-scholar-id 3209719 \
       --out-dir ./research_cloud_out --theme both
     ```

3. **Inspect the generated outputs** inside `--out-dir`:
   - `wordcloud_dark.png` / `wordcloud_light.png` — collision-free spiral-packed word cloud sized by **document frequency** (number of papers mentioning each term).
   - `era_evolution.png` — grouped horizontal bar chart comparing top emerging vs legacy themes across three balanced time eras.
   - `keyword_analysis.json` — full ranked keyword table, per-era breakdown, and missing-abstract report.
   - `papers_with_abstracts.json` — cached fetched abstracts for fast reruns.

4. **Review & refine:**
   - Visually inspect the generated PNGs for readability, overlap, or noisy domain boilerplate.
   - Pass `--extra-stopwords word1,word2` and rerun if field-specific filler words sneak in.
   - Report the abstract coverage count (`papers_analyzed / total_papers`), which exact identity/source was used, and note transparently if Google Scholar wasn't accessed directly.

## Validation

- Confirm `--list-authors` was run and confirmed whenever only a name was supplied.
- Confirm `keyword_analysis.json` exists with `papers_analyzed > 0`.
- Confirm both PNGs exist, are non-empty, and visually readable with no overlapping text.
