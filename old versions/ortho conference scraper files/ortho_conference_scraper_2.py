"""
Orthopedic Conference Brochure Scraper v2
─────────────────────────────────────────
Multi-strategy PDF discovery pipeline:
  1. Web search  — DuckDuckGo (default, no key), Google CSE, Bing (optional)
  2. Wayback Machine — CDX API queries for archived PDFs per domain/year (free)
  3. Direct crawl — walks known conference site URLs looking for PDFs

Logs every attempt per conference + year to both console and a timestamped
log file.  Prints a summary table at the end showing status per year.
"""

import logging
import os
import re
import io
import json
import time
import requests
from datetime import datetime
from urllib.parse import urljoin, urlparse
from typing import List, Dict, Set
from bs4 import BeautifulSoup
import PyPDF2


# ─────────────────────────────────────────────────────────────────
# LOGGING SETUP
# ─────────────────────────────────────────────────────────────────

# ── run-scoped output tree ──────────────────────────────────────
# output/
#   2026-02-02_14-30-45/          ← one folder per invocation
#     logs/
#       scraper.log
#     physicians/
#       orthopedic_physicians.json
#       search_log.json

RUN_TIMESTAMP  = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
OUTPUT_BASE    = "output"
RUN_DIR        = os.path.join(OUTPUT_BASE, RUN_TIMESTAMP)
LOG_DIR        = os.path.join(RUN_DIR, "logs")
PHYSICIANS_DIR = os.path.join(RUN_DIR, "physicians")

for _d in (LOG_DIR, PHYSICIANS_DIR):
    os.makedirs(_d, exist_ok=True)

LOG_FILE = os.path.join(LOG_DIR, "scraper.log")

logger = logging.getLogger("OrthoScraper")
logger.setLevel(logging.DEBUG)

# Console handler ── INFO and above, concise format
_console_handler = logging.StreamHandler()
_console_handler.setLevel(logging.INFO)
_console_handler.setFormatter(logging.Formatter("%(levelname)-8s %(message)s"))

# File handler ── DEBUG and above, full timestamps
_file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file_handler.setLevel(logging.DEBUG)
_file_handler.setFormatter(
    logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
)

logger.addHandler(_console_handler)
logger.addHandler(_file_handler)


# ─────────────────────────────────────────────────────────────────
# CONFERENCE CONFIGURATION
# Each entry: display name, search aliases, known domains (for
# Wayback CDX queries), and live site URLs to crawl.
# ─────────────────────────────────────────────────────────────────

CONFERENCES: List[Dict] = [
    {
        "name": "OSET",
        # Rebranded from "Orthopaedic Summit East" → "Ortho Summit" / OSET.
        # oset.org is dead; kept in domains so Wayback CDX can still find
        # PDFs that were archived there before the domain changed.
        "aliases": ["OSET", "Ortho Summit", "Orthopaedic Summit Evolving Techniques",
                    "Orthopaedic Summit"],
        "domains": ["orthosummit.com", "oset.org"],          # oset.org → Wayback only
        "site_urls": ["https://orthosummit.com/"],
    },
    {
        "name": "AAOS",
        "aliases": ["AAOS", "American Academy of Orthopaedic Surgeons", "AAOS Annual Meeting"],
        "domains": ["aaos.org"],
        "site_urls": ["https://www.aaos.org/annual/"],       # /education/meetings/ was stale
    },
    {
        "name": "NASS",
        "aliases": ["NASS", "North American Spine Society", "NASS Annual Meeting"],
        "domains": ["spine.org", "nass.org"],
        "site_urls": ["https://www.spine.org/meetings/"],
    },
    {
        "name": "ISASS",
        "aliases": ["ISASS", "International Society for the Advancement of Spine Surgery",
                    "ISASS Annual Conference"],
        "domains": ["isass.org"],
        "site_urls": ["https://isass.org/"],                 # no www – site doesn't use it
    },
    {
        "name": "SRS",
        "aliases": ["SRS", "Scoliosis Research Society", "SRS Annual Meeting"],
        "domains": ["srs.org"],
        "site_urls": ["https://www.srs.org/Meetings-Conferences/Annual-Meeting"],
    },
    {
        "name": "AOSSM",
        # Live site is sportsmed.org, NOT aossm.org.  aossm.org kept for Wayback.
        "aliases": ["AOSSM", "American Orthopaedic Society for Sports Medicine",
                    "AOSSM Annual Meeting"],
        "domains": ["sportsmed.org", "aossm.org"],          # aossm.org → Wayback only
        "site_urls": ["https://www.sportsmed.org/"],
    },
]

# Year range to search
YEARS: List[int] = list(range(2000, datetime.now().year + 1))

# ─────────────────────────────────────────────────────────────────
# SEARCH QUERY TEMPLATES
# {name} = conference alias, {year} = year
# Some are broad ("orthopedic conference") to catch things not
# filed under a specific organisation's site.
# ─────────────────────────────────────────────────────────────────

QUERY_TEMPLATES: List[str] = [
    "{name} {year} brochure",
    "{name} {year} program PDF",
    "{name} {year} attendee list",
    "{name} {year} faculty speakers PDF",
    "{name} {year} presenter list",
    "{name} {year} conference brochure filetype:pdf",
    "orthopedic spine conference {year} brochure PDF {name}",
]


# ─────────────────────────────────────────────────────────────────
# SEARCH ENGINE WRAPPER  (DuckDuckGo + optional Google / Bing)
# ─────────────────────────────────────────────────────────────────

class SearchEngine:
    """
    Unified search interface.  DuckDuckGo is always tried (no key).
    Google CSE and Bing fire only when the relevant env-vars are set.

    Env vars (all optional):
        GOOGLE_API_KEY, GOOGLE_CSE_ID   ── Google Custom Search
        BING_API_KEY                    ── Bing Web Search
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        self.google_api_key = os.getenv("GOOGLE_API_KEY")
        self.google_cse_id  = os.getenv("GOOGLE_CSE_ID")
        self.bing_api_key   = os.getenv("BING_API_KEY")
        self._ddgs          = None   # lazy-init; single session reused for entire run

        # Check once at startup whether optional engines are available
        if self.google_api_key and self.google_cse_id:
            logger.info("Google Custom Search API is configured.")
        if self.bing_api_key:
            logger.info("Bing Web Search API is configured.")

    # ── public ────────────────────────────────────────────────────
    def search(self, query: str) -> List[str]:
        """Return a deduplicated list of URLs (PDF preferred) across all engines."""
        urls: Set[str] = set()

        urls.update(self._duckduckgo(query))
        urls.update(self._google(query))
        urls.update(self._bing(query))

        return list(urls)

    # ── DuckDuckGo ────────────────────────────────────────────────
    def _get_ddgs(self):
        """Lazy-init the DDGS session once; reused for the whole run so
        cookies / session state accumulate and DDG doesn't rate-limit."""
        if self._ddgs is None:
            try:
                from duckduckgo_search import DDGS
                self._ddgs = DDGS()
                logger.debug("    [DDG] session created (will be reused for entire run)")
            except ImportError:
                logger.warning("duckduckgo-search not installed – skipping DDG. "
                               "Run:  pip install duckduckgo-search")
        return self._ddgs

    def _duckduckgo(self, query: str) -> List[str]:
        ddgs = self._get_ddgs()
        if ddgs is None:
            return []

        MAX_RETRIES  = 3
        BACKOFF_SECS = 3.0   # base; doubles each retry: 3 → 6 → 12

        for attempt in range(MAX_RETRIES):
            # Sleep BEFORE the request.  First attempt gets a gentle base
            # delay; retries ramp up with exponential backoff.
            wait = 2.0 if attempt == 0 else BACKOFF_SECS * (2 ** (attempt - 1))
            logger.debug(f"    [DDG] sleeping {wait:.1f}s before query (attempt {attempt + 1})")
            time.sleep(wait)

            try:
                results = list(ddgs.text(query, max_results=8))
                urls: List[str] = []
                for result in results:
                    link = result.get("link", "")
                    if link:
                        urls.append(link)
                        if link.lower().endswith(".pdf"):
                            logger.debug(f"    [DDG] direct PDF: {link}")
                logger.debug(f"    [DDG] '{query}' → {len(urls)} result(s)")
                return urls                          # ← success, done

            except Exception as exc:
                err_str = str(exc)
                if "Ratelimit" in err_str or "202" in err_str or "429" in err_str:
                    if attempt < MAX_RETRIES - 1:
                        next_wait = BACKOFF_SECS * (2 ** attempt)
                        logger.debug(f"    [DDG] rate-limited – will retry "
                                     f"({attempt + 2}/{MAX_RETRIES}) after {next_wait:.0f}s")
                    else:
                        logger.debug(f"    [DDG] rate-limited – gave up after {MAX_RETRIES} attempts")
                else:
                    logger.debug(f"    [DDG] non-retryable error: {exc}")
                    return []                        # ← bail on anything other than rate-limit

        return []                                    # ← exhausted all retries

    # ── Google Custom Search ──────────────────────────────────────
    def _google(self, query: str) -> List[str]:
        if not (self.google_api_key and self.google_cse_id):
            return []
        try:
            resp = self.session.get(
                "https://www.googleapis.com/customsearch/v1",
                params={
                    "key": self.google_api_key,
                    "cx": self.google_cse_id,
                    "q": query,
                    "num": 10,
                    "fileType": "pdf",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return [item["link"] for item in resp.json().get("items", [])]
        except Exception as exc:
            logger.debug(f"    [Google] error: {exc}")
        return []

    # ── Bing ──────────────────────────────────────────────────────
    def _bing(self, query: str) -> List[str]:
        if not self.bing_api_key:
            return []
        try:
            resp = self.session.get(
                "https://api.bing.microsoft.com/v7.0/search",
                headers={"Ocp-Apim-Subscription-Key": self.bing_api_key},
                params={"q": f"{query} filetype:pdf", "count": 10, "mkt": "en-US"},
                timeout=10,
            )
            if resp.status_code == 200:
                return [
                    p["url"] for p in resp.json().get("webPages", {}).get("value", [])
                    if p.get("url", "").lower().endswith(".pdf")
                ]
        except Exception as exc:
            logger.debug(f"    [Bing] error: {exc}")
        return []


# ─────────────────────────────────────────────────────────────────
# WAYBACK MACHINE  (archive.org CDX API)
# Free, no key.  Finds PDFs that may have been removed from live sites.
# CDX docs: https://web.archive.org/web/20230101000000*/cdx
# ─────────────────────────────────────────────────────────────────

class WaybackSearcher:
    CDX_URL = "http://web.archive.org/cdx/search/cdx"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

    def search(self, domain: str, year: int, limit: int = 50) -> List[str]:
        """
        Return original PDF URLs archived under *domain* during *year*.
        """
        params = {
            "url": f"{domain}/*",
            "output": "json",
            "fl": "original",
            "filter": r"original:.*\.pdf",
            "from": f"{year}0101",
            "to":   f"{year}1231",
            "limit": limit,
            "collapse": "urlkey",      # dedupe by canonical key
        }
        try:
            resp = self.session.get(self.CDX_URL, params=params, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                # First row is the header ["original"], rest are values
                if len(data) > 1:
                    return [row[0] for row in data[1:]]
        except Exception as exc:
            logger.debug(f"    [Wayback] {domain} {year} error: {exc}")
        return []


# ─────────────────────────────────────────────────────────────────
# SITE CRAWLER  ── walks a live URL up to max_depth looking for PDFs
# ─────────────────────────────────────────────────────────────────

class SiteCrawler:
    LINK_KEYWORDS = {"brochure", "program", "attendee", "faculty", "speaker", "presenter"}

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

    def crawl(self, base_url: str, max_depth: int = 2) -> Set[str]:
        visited: Set[str] = set()
        queue: List[tuple] = [(base_url, 0)]
        pdf_urls: Set[str] = set()
        base_domain = urlparse(base_url).netloc

        while queue:
            url, depth = queue.pop(0)
            if url in visited or depth > max_depth:
                continue
            visited.add(url)

            try:
                time.sleep(0.8)
                resp = self.session.get(url, timeout=10)
                if resp.status_code != 200:
                    continue

                # Whole response is a PDF
                if "application/pdf" in resp.headers.get("Content-Type", ""):
                    pdf_urls.add(url)
                    logger.debug(f"    [Crawl] PDF (content-type): {url}")
                    continue

                soup = BeautifulSoup(resp.content, "html.parser")
                for tag in soup.find_all("a", href=True):
                    href = tag["href"]
                    full = urljoin(url, href)

                    if href.lower().endswith(".pdf"):
                        pdf_urls.add(full)
                        logger.debug(f"    [Crawl] PDF link: {full}")
                    elif depth < max_depth and urlparse(full).netloc == base_domain:
                        if any(kw in href.lower() for kw in self.LINK_KEYWORDS):
                            queue.append((full, depth + 1))
            except Exception as exc:
                logger.debug(f"    [Crawl] {url} error: {exc}")

        return pdf_urls


# ─────────────────────────────────────────────────────────────────
# PDF HELPER  ── extract PDF links from an HTML page that a search
# engine returned (many results are landing pages, not direct PDFs)
# ─────────────────────────────────────────────────────────────────

def extract_pdf_links_from_page(url: str, session: requests.Session) -> List[str]:
    """Fetch *url*; if HTML, scrape it for .pdf hrefs. Returns list."""
    if url.lower().endswith(".pdf"):
        return [url]
    try:
        resp = session.get(url, timeout=10)
        if resp.status_code != 200:
            return []
        if "text/html" not in resp.headers.get("Content-Type", ""):
            return []
        soup = BeautifulSoup(resp.content, "html.parser")
        pdfs = set()
        for tag in soup.find_all("a", href=True):
            href = tag["href"]
            if href.lower().endswith(".pdf"):
                pdfs.add(urljoin(url, href))
        return list(pdfs)
    except Exception:
        return []


# ─────────────────────────────────────────────────────────────────
# PDF TEXT EXTRACTION  &  PHYSICIAN NAME PARSING
# ─────────────────────────────────────────────────────────────────

def download_and_extract_text(pdf_url: str, session: requests.Session) -> str:
    try:
        resp = session.get(pdf_url, timeout=30)
        if resp.status_code == 200:
            reader = PyPDF2.PdfReader(io.BytesIO(resp.content))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        logger.debug(f"    [PDF] extract error for {pdf_url}: {exc}")
    return ""


def extract_physician_names(text: str) -> List[str]:
    """Pull likely physician names from raw PDF text."""
    found: List[str] = []

    # Pattern A – Dr. First Last  (optional MD/DO)
    found.extend(re.findall(
        r"(?:Dr\.|Doctor)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\s*,?\s*(?:MD|DO|M\.D\.|D\.O\.)?",
        text
    ))
    # Pattern B – First Last, MD / DO
    found.extend(re.findall(
        r"([A-Z][a-z]+\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s*,\s*(?:MD|DO|M\.D\.|D\.O\.)",
        text
    ))
    # Pattern C – Last, First MD/DO
    for last, first in re.findall(
        r"([A-Z][a-z]+),\s+([A-Z][a-z]+(?:\s+[A-Z]\.)?)\s*,?\s*(?:MD|DO|M\.D\.|D\.O\.)",
        text
    ):
        found.append(f"{first} {last}")

    # Dedupe preserving order
    seen: Set[str] = set()
    unique: List[str] = []
    for name in found:
        clean = re.sub(r"\s+", " ", name.strip())
        if clean and clean not in seen:
            seen.add(clean)
            unique.append(clean)
    return unique


# ─────────────────────────────────────────────────────────────────
# NPI LOOKUP  (NPPES Registry – free, no key)
# ─────────────────────────────────────────────────────────────────

def lookup_npi(physician_name: str, session: requests.Session,
               specialty: str = "orthopaedic surgery") -> List[Dict]:
    parts = physician_name.split()
    if len(parts) < 2:
        return []
    try:
        resp = session.get(
            "https://npiregistry.cms.hhs.gov/api/",
            params={
                "version": "2.1",
                "first_name": parts[0],
                "last_name": parts[-1],
                "taxonomy_description": specialty,
                "limit": 10,
            },
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            return [
                {
                    "npi": r.get("number"),
                    "name": f"{r['basic']['first_name']} {r['basic']['last_name']}",
                    "credential": r["basic"].get("credential", ""),
                    "taxonomies": [t["desc"] for t in r.get("taxonomies", [])],
                    "addresses": r.get("addresses", []),
                }
                for r in data.get("results", [])
            ]
    except Exception as exc:
        logger.debug(f"    [NPI] {physician_name}: {exc}")
    return []


# ─────────────────────────────────────────────────────────────────
# MAIN ORCHESTRATOR
# ─────────────────────────────────────────────────────────────────

class ConferenceScraper:
    def __init__(self):
        self.search_engine = SearchEngine()
        self.wayback       = WaybackSearcher()
        self.crawler       = SiteCrawler()
        self.session       = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })

        # ── per-run tracking ──────────────────────────────────────
        # {conf_name: {year: {"pdfs": set, "physicians": list, "status": str}}}
        self.log_table: Dict[str, Dict[int, Dict]] = {}
        self.all_physicians: List[Dict] = []

    # ── entry point ───────────────────────────────────────────────
    def run(self):
        logger.info("=" * 70)
        logger.info("ORTHOPEDIC CONFERENCE SCRAPER  –  starting")
        logger.info(f"Conferences : {[c['name'] for c in CONFERENCES]}")
        logger.info(f"Year range  : {YEARS[0]} – {YEARS[-1]}")
        logger.info(f"Output dir  : {RUN_DIR}")
        logger.info(f"Log file    : {LOG_FILE}")
        logger.info("=" * 70)

        for conf in CONFERENCES:
            self.log_table[conf["name"]] = {}

            for year in YEARS:
                logger.info("")
                logger.info(f"── {conf['name']}  ·  {year} ──────────────────────")
                self.log_table[conf["name"]][year] = {
                    "pdfs": set(), "pdf_urls": [], "physicians": [], "status": "searching"
                }

                # ── Strategy 1: web search ──────────────────────
                logger.info(f"  [1/3] Running web searches …")
                search_hits: Set[str] = set()
                for alias in conf["aliases"]:
                    for tpl in QUERY_TEMPLATES:
                        query = tpl.format(name=alias, year=year)
                        logger.debug(f"    query: {query}")
                        urls = self.search_engine.search(query)
                        search_hits.update(urls)
                        time.sleep(0.3)   # gentle throttle between queries

                # Many search results are HTML landing pages – dig for PDFs
                logger.debug(f"    resolving {len(search_hits)} search results for PDF links …")
                resolved_pdfs: Set[str] = set()
                for url in search_hits:
                    resolved_pdfs.update(extract_pdf_links_from_page(url, self.session))
                    time.sleep(0.2)
                logger.info(f"      → {len(resolved_pdfs)} PDF(s) from web search")

                # ── Strategy 2: Wayback Machine ─────────────────
                logger.info(f"  [2/3] Querying Wayback Machine …")
                wayback_pdfs: Set[str] = set()
                for domain in conf["domains"]:
                    found = self.wayback.search(domain, year)
                    wayback_pdfs.update(found)
                    logger.debug(f"    [Wayback] {domain}/{year} → {len(found)} PDFs")
                logger.info(f"      → {len(wayback_pdfs)} PDF(s) from Wayback")

                # ── Strategy 3: direct site crawl ───────────────
                logger.info(f"  [3/3] Crawling live conference sites …")
                crawl_pdfs: Set[str] = set()
                for site_url in conf["site_urls"]:
                    crawl_pdfs.update(self.crawler.crawl(site_url, max_depth=2))
                logger.info(f"      → {len(crawl_pdfs)} PDF(s) from site crawl")

                # ── merge & log ─────────────────────────────────
                all_pdfs = resolved_pdfs | wayback_pdfs | crawl_pdfs
                self.log_table[conf["name"]][year]["pdfs"]     = all_pdfs
                self.log_table[conf["name"]][year]["pdf_urls"] = sorted(all_pdfs)

                if not all_pdfs:
                    self.log_table[conf["name"]][year]["status"] = "no results"
                    logger.warning(f"  ✗ {conf['name']} {year} – no PDFs found across any strategy")
                    continue

                logger.info(f"  ✓ {conf['name']} {year} – {len(all_pdfs)} unique PDF(s) total")

                # ── extract physicians from every PDF found ─────
                physicians_this_round: List[str] = []
                for pdf_url in all_pdfs:
                    logger.debug(f"    downloading: {pdf_url}")
                    text = download_and_extract_text(pdf_url, self.session)
                    if text:
                        names = extract_physician_names(text)
                        physicians_this_round.extend(names)
                        if names:
                            logger.debug(f"    → {len(names)} physician(s) from {pdf_url}")
                    time.sleep(0.3)

                # dedupe names found in this conference+year
                seen_names: Set[str] = set()
                unique_physicians: List[str] = []
                for n in physicians_this_round:
                    if n not in seen_names:
                        seen_names.add(n)
                        unique_physicians.append(n)

                self.log_table[conf["name"]][year]["physicians"] = unique_physicians

                if unique_physicians:
                    logger.info(f"  → {len(unique_physicians)} physician(s) extracted")
                    self.log_table[conf["name"]][year]["status"] = "success"
                else:
                    logger.info(f"  → PDFs downloaded but no physician names matched")
                    self.log_table[conf["name"]][year]["status"] = "pdfs only"

                # ── NPI lookups ──────────────────────────────────
                logger.info(f"  Looking up NPIs …")
                for name in unique_physicians:
                    npi_results = lookup_npi(name, self.session)
                    time.sleep(0.5)   # NPPES rate limit
                    if npi_results:
                        for npi in npi_results:
                            self.all_physicians.append({
                                "name": name,
                                "conference": conf["name"],
                                "year": year,
                                "source_pdfs": list(all_pdfs),
                                "npi_data": npi,
                                "extracted_date": datetime.now().isoformat(),
                            })
                            logger.info(f"    ✓ {name}  →  NPI {npi['npi']}")
                    else:
                        self.all_physicians.append({
                            "name": name,
                            "conference": conf["name"],
                            "year": year,
                            "source_pdfs": list(all_pdfs),
                            "npi_data": None,
                            "extracted_date": datetime.now().isoformat(),
                        })
                        logger.debug(f"    ✗ {name}  –  no NPI match")

        # ── finished all conferences ──────────────────────────────
        self._print_summary()
        self._save_results()

    # ── summary table ─────────────────────────────────────────────
    def _print_summary(self):
        logger.info("")
        logger.info("=" * 70)
        logger.info("SEARCH SUMMARY")
        logger.info("=" * 70)

        # Header
        header = f"{'Conference':<14}" + "".join(f"{y:>7}" for y in YEARS)
        logger.info(header)
        logger.info("-" * len(header))

        # Legend
        legend = {
            "success":   "✓",     # PDFs + physicians
            "pdfs only": "~",     # PDFs but no names parsed
            "no results":"✗",     # nothing found
            "searching": "…",     # shouldn't appear in final
        }

        for conf_name, years_data in self.log_table.items():
            row = f"{conf_name:<14}"
            for y in YEARS:
                entry = years_data.get(y, {})
                status = entry.get("status", "—")
                pdfs   = len(entry.get("pdfs", set()))
                symbol = legend.get(status, "?")

                # Show symbol + PDF count when there are hits
                if pdfs > 0:
                    cell = f"{symbol}{pdfs:>2}"    # e.g. "✓3" or "~1"
                else:
                    cell = f"  {symbol}"
                row += f"{cell:>7}"
            logger.info(row)

        logger.info("-" * len(header))
        logger.info("Legend:  ✓ = PDFs + physicians found   "
                    "~ = PDFs found, no names parsed   "
                    "✗ = nothing found")
        logger.info(f"         Number beside symbol = PDF count for that cell")
        logger.info("")
        logger.info(f"Total unique physicians collected : {len(self.all_physicians)}")
        logger.info(f"Output directory                  : {RUN_DIR}")
        logger.info(f"Full log saved to                 : {LOG_FILE}")
        logger.info("=" * 70)

    # ── persist ───────────────────────────────────────────────────
    def _save_results(self):
        # 1) raw physician records
        physicians_path = os.path.join(PHYSICIANS_DIR, "orthopedic_physicians.json")
        with open(physicians_path, "w") as fh:
            json.dump(self.all_physicians, fh, indent=2)
        logger.info(f"Saved {physicians_path}")

        # 2) structured search log (serialise sets → sorted lists)
        serialisable = {}
        for conf, years in self.log_table.items():
            serialisable[conf] = {}
            for y, entry in years.items():
                serialisable[conf][str(y)] = {
                    "status":     entry["status"],
                    "pdf_urls":   sorted(entry.get("pdfs", set())),
                    "physicians": entry.get("physicians", []),
                }
        search_log_path = os.path.join(PHYSICIANS_DIR, "search_log.json")
        with open(search_log_path, "w") as fh:
            json.dump(serialisable, fh, indent=2)
        logger.info(f"Saved {search_log_path}")


# ─────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    scraper = ConferenceScraper()
    scraper.run()
