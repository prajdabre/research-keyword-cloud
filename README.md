# research-keyword-cloud

An **Antigravity** plugin & skill that analyzes any researcher's publication abstracts and generates:
- High-resolution **word cloud PNGs** (dark & light modes) sized by **document frequency**
- An **era-evolution bar chart** showing how research themes shifted across career eras
- A structured **keyword JSON report** (`keyword_analysis.json`) and cached abstracts (`papers_with_abstracts.json`)

Built with **strict author disambiguation** so common names never silently mix up researchers. Works with **OpenAlex**, **ORCID**, **Semantic Scholar**, **arXiv**, and **BibTeX exports** (including Google Scholar exports: *Profile → Select all → Export → BibTeX*).

> No API keys required, and no Google Scholar scraping or CAPTCHA bypassing.

## Install in Antigravity

### Option 1: Install as a plugin (recommended)
Clone this repository into your global or workspace plugins directory:
```bash
# Global (all workspaces)
git clone https://github.com/prajdabre/research-keyword-cloud ~/.gemini/config/plugins/research-keyword-cloud

# Or per-workspace
git clone https://github.com/prajdabre/research-keyword-cloud .agents/plugins/research-keyword-cloud
```

### Option 2: Install just the skill
```bash
git clone https://github.com/prajdabre/research-keyword-cloud /tmp/rkc
cp -r /tmp/rkc/skills/research-keyword-cloud ~/.gemini/config/skills/
```

### Option 3: Paste into Antigravity chat
Share `https://github.com/prajdabre/research-keyword-cloud` with your Antigravity agent and ask it to install the skill and analyze your papers using your **ORCID**, **OpenAlex ID**, **arXiv author query**, or a **BibTeX export**.

## Requirements

```bash
pip install -r requirements.txt
```
(`pillow`, `numpy`, `matplotlib` on Python 3.9+.)

## Standalone CLI Usage

```bash
# 1. Disambiguate a common name first (prints IDs, ORCIDs, work counts, affiliations)
python3 skills/research-keyword-cloud/scripts/analyze_research.py \
  --author "Wei Wang" --list-authors

# 2. Run with an exact OpenAlex ID (+ optional arXiv author feed)
python3 skills/research-keyword-cloud/scripts/analyze_research.py \
  --openalex-id A1234567890 \
  --arxiv-author 'au:"Jane Doe"' \
  --theme both --out-dir ./out

# 3. Or run with an ORCID directly
python3 skills/research-keyword-cloud/scripts/analyze_research.py \
  --orcid 0000-0002-1825-0097 \
  --theme both --out-dir ./out

# 4. Or use a Google Scholar / DBLP / Zotero BibTeX export as the source of truth
python3 skills/research-keyword-cloud/scripts/analyze_research.py \
  --bib /path/to/papers.bib \
  --openalex-id A1234567890 \
  --theme both --out-dir ./out
```

> If you pass only `--author "Common Name"` and multiple OpenAlex authors match, the script refuses to guess, prints the matching candidates with IDs/ORCIDs/affiliations, and exits with code `2` unless `--auto-pick` is passed explicitly.

## Outputs
- `wordcloud_dark.png` & `wordcloud_light.png`
- `era_evolution.png`
- `keyword_analysis.json`
- `papers_with_abstracts.json`

## License
[MIT](./LICENSE)
