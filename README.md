# Orthopedic Conference Physician Scraper

Discovers orthopedic / spine conference brochure PDFs, extracts physician names, and looks up NPI numbers.  Conference URLs and domains live in one JSON file; a health-checker script keeps that file up to date automatically before every scrape.

---

## Project layout

```
conferences.json                ← single source of truth for all conference data
conferences.py                  ← shared loader  (load / save)
pdf_finder.py                   ← health-check + auto-update conferences.json
ortho_conference_scraper.py     ← main scraper  (reads conferences.json)
data_utils.py                   ← post-scrape cleaning & deduplication
requirements.txt
INSTALL.md
README.md
```

### How the pieces connect

```
conferences.json  ──▶  pdf_finder.py   (checks, fixes, discovers; writes back)
        │
        └─────────▶  ortho_conference_scraper.py   (reads; never writes)
```

Both scripts import the same `conferences.py` loader.  You never need to touch conference data inside a script — edit `conferences.json` directly, or let `pdf_finder.py` do it for you.

---

## conferences.json — the config file

This is the only place conference names, aliases, domains, and URLs live.  Every other file reads from it.

```json
[
  {
    "name": "OSET",
    "aliases": ["OSET", "Ortho Summit", "Orthopaedic Summit Evolving Techniques"],
    "domains": ["orthosummit.com", "oset.org"],
    "site_urls": ["https://orthosummit.com/"],
    "dead_site_urls": [],
    "notes": "oset.org is dead; kept in domains for Wayback CDX only.",
    "auto_log": []
  }
]
```

| Field | Purpose |
|---|---|
| `name` | Short identifier used in logs and output |
| `aliases` | All known names — fed into search-query templates |
| `domains` | Every domain ever used, live or dead — Wayback CDX needs the old ones |
| `site_urls` | Currently-live URLs that the scraper crawls |
| `dead_site_urls` | URLs that returned errors; kept so pdf_finder can re-check them later in case they come back |
| `notes` | Free-text; never parsed by code |
| `auto_log` | Timestamped history of every change pdf_finder has made — written automatically |

### Adding a conference

Add an entry to the array in `conferences.json`.  Only `name`, `aliases`, `domains`, and `site_urls` are required; the rest default to empty.  Run `pdf_finder.py` afterward to verify the URLs are healthy.

---

## Workflow

```
1.  python pdf_finder.py              ← verify & auto-fix conferences.json
2.  python ortho_conference_scraper.py   ← scrape PDFs, extract names, look up NPIs
3.  python data_utils.py              ← clean, dedupe, export
```

### Step 1 — pdf_finder.py (health check & auto-update)

Run this before every scrape.  It does several things automatically:

* **Follows redirects** — if a conference site moved within the same domain or to a new one, pdf_finder updates `site_urls` and preserves the old domain in `domains[]` so Wayback CDX keeps working.
* **Parks dead URLs** — URLs that return errors are moved to `dead_site_urls` and re-checked on every future run.  If they come back to life, they're moved back automatically.
* **Auto-discovers replacements** — when *every* `site_url` for a conference is dead and there is no redirect to follow, pdf_finder runs a DuckDuckGo search, picks the most-mentioned domain from the results, verifies it with a live GET, and writes it into `site_urls`.  Requires `duckduckgo-search` (in `requirements.txt`).
* **Writes back to conferences.json** — all changes are persisted and timestamped in each conference's `auto_log`.

Exit codes: `0` = every conference has at least one live URL; `1` = at least one conference is fully unreachable.

### Step 2 — ortho_conference_scraper.py (scrape)

Reads `conferences.json` via `conferences.py`.  For each conference × year it runs three strategies in parallel:

1. **Web search** — DuckDuckGo (always), Google CSE and Bing (if API keys are set).  Resolves landing pages to direct PDF links.
2. **Wayback Machine** — CDX API queries archived PDFs per domain.  Results are filtered to program/faculty/speaker URLs to cut noise.
3. **Direct crawl** — walks live `site_urls` up to depth 2, following links whose text matches known keywords.

PDFs are saved to disk, text is extracted (PyPDF2 → pdfplumber fallback), physician names are parsed, and NPI lookups run against the NPPES registry.

#### Output directory

```
output/
  2026-02-03_14-22-07/
    logs/
      scraper.log                     ← full DEBUG log, line-buffered
    physicians/
      orthopedic_physicians.json      ← raw results (name + NPI data)
      search_log.json                 ← per-conference per-year status
    pdfs/                             ← every PDF downloaded, saved raw
```

#### Optional search-engine keys

| Env var | What it enables |
|---|---|
| `GOOGLE_API_KEY` + `GOOGLE_CSE_ID` | Google Custom Search |
| `BING_API_KEY` | Bing Web Search |

DuckDuckGo works without any key.

### Step 3 — data_utils.py (clean & export)

Deduplicates physicians, standardises name formatting, and exports to CSV.

---

## Installation

```bash
pip install -r requirements.txt
```

`pdfplumber` (in requirements.txt) is used as a fallback when PyPDF2 returns empty text on complex PDF layouts — it is installed alongside the core dependencies.

If you want OCR support for image-based (scanned) PDFs, install the optional extras separately:

```bash
pip install pytesseract pdf2image
# also requires Tesseract binary: https://github.com/tesseract-ocr/tesseract
```

---

## Troubleshooting

**No PDFs found for a conference**
Run `pdf_finder.py` first.  If the conference shows `✗ DEAD` and auto-discovery didn't kick in, the site may block bots entirely.  Try adding the correct URL to `site_urls` in `conferences.json` manually, then re-run.

**PDFs download but zero physician names extracted**
Check `output/<timestamp>/logs/scraper.log` for lines containing `zero text – may be image-based`.  If those PDFs are scanned images, OCR is needed (`pytesseract` + `pdf2image`).  If the log shows extracted text but no names matched, look at the "first 200 chars" debug lines to see what the text actually looks like — the regex patterns may need tuning.

**DuckDuckGo rate-limit errors in the scraper**
Normal — the scraper already retries with exponential back-off and resets poisoned sessions.  If it persists across the entire run, wait a few minutes and try again.  Adding a Google or Bing key gives you a more reliable fallback.

**pdf_finder says "auto-discovery is disabled"**
`duckduckgo-search` is not installed.  Run `pip install duckduckgo-search`.

---

## Disclaimer

For legitimate research and data-collection use.  NPI numbers are public via the NPPES registry.  Conference brochures are typically public documents.  Respect each site's `robots.txt` and Terms of Service.  Built-in delays are included to avoid overloading servers.
