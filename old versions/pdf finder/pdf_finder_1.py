"""
pdf finder.py  –  Conference Site Health Checker
─────────────────────────────────────────────────
Run this BEFORE a scrape to make sure every URL and domain in the
CONFERENCES config is still reachable.  Catches exactly the kind of
problem that happens when a conference rebrand moves oset.org →
orthosummit.com and nobody notices until 200 queries return nothing.

Usage:
    python pdf finder.py

It will:
  1. HEAD-check every site_url  (the live-crawl targets).
  2. Resolve every domain in domains[]  (DNS only – no HTTP request).
  3. Print a colour-coded summary table.
  4. Exit with code 1 if anything is broken so you can gate on it in CI.

─────────────────────────────────────────────────
Maintenance workflow
─────────────────────────────────────────────────
A conference moves its site?
  1. Run this script.  You'll see the 404 / DNS-fail immediately.
  2. Google the conference name to find the new URL.
  3. Update site_urls[] in CONFERENCES (in ortho_conference_scraper.py).
  4. If the OLD domain had archived PDFs, add it to domains[] so the
     Wayback CDX query still picks up historical material.
  5. Run this script again to confirm green.
  6. Run the scraper.
"""

import requests
import socket
import sys
import time
from datetime import datetime
from typing import List, Dict, Tuple

# ─────────────────────────────────────────────────────────────────
# CONFERENCES – must stay in sync with ortho_conference_scraper.py
# Copy-paste the block here rather than importing, so this file is
# self-contained and runnable without the scraper's dependencies.
# ─────────────────────────────────────────────────────────────────

CONFERENCES: List[Dict] = [
    {
        "name": "OSET",
        "aliases": ["OSET", "Ortho Summit", "Orthopaedic Summit Evolving Techniques",
                    "Orthopaedic Summit"],
        "domains": ["orthosummit.com", "oset.org"],
        "site_urls": ["https://orthosummit.com/"],
    },
    {
        "name": "AAOS",
        "aliases": ["AAOS", "American Academy of Orthopaedic Surgeons", "AAOS Annual Meeting"],
        "domains": ["aaos.org"],
        "site_urls": ["https://www.aaos.org/annual/"],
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
        "site_urls": ["https://isass.org/"],
    },
    {
        "name": "SRS",
        "aliases": ["SRS", "Scoliosis Research Society", "SRS Annual Meeting"],
        "domains": ["srs.org"],
        "site_urls": ["https://www.srs.org/Meetings-Conferences/Annual-Meeting"],
    },
    {
        "name": "AOSSM",
        "aliases": ["AOSSM", "American Orthopaedic Society for Sports Medicine",
                    "AOSSM Annual Meeting"],
        "domains": ["sportsmed.org", "aossm.org"],
        "site_urls": ["https://www.sportsmed.org/"],
    },
]

# ─────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
TIMEOUT  = 10   # seconds per request


# ─────────────────────────────────────────────────────────────────
# CHECKS
# ─────────────────────────────────────────────────────────────────

def check_url(url: str) -> Tuple[int, str, str]:
    """
    GET *url* following redirects.
    Returns (status_code, final_url, note).
      note is empty on success, or a human-readable explanation on failure.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True)
        final = resp.url.rstrip("/")
        original = url.rstrip("/")

        if resp.status_code == 200 and final == original:
            return (200, final, "")
        if resp.status_code == 200 and final != original:
            return (200, final, f"redirected → {final}")
        # non-200 but reachable
        return (resp.status_code, final, f"HTTP {resp.status_code}")

    except requests.exceptions.SSLError:
        return (0, url, "SSL error")
    except requests.exceptions.ConnectionError:
        return (0, url, "connection refused / DNS fail")
    except requests.exceptions.Timeout:
        return (0, url, "timed out")
    except Exception as exc:
        return (0, url, str(exc))


def check_domain(domain: str) -> Tuple[bool, str]:
    """
    DNS-only check – resolves *domain* to at least one IP.
    Returns (resolved, note).
    """
    try:
        socket.getaddrinfo(domain, 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
        return (True, "")
    except socket.gaierror:
        return (False, "DNS does not resolve")


# ─────────────────────────────────────────────────────────────────
# REPORT FORMATTING
# ─────────────────────────────────────────────────────────────────

# ANSI colours – ignored gracefully on terminals that don't support them
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
RESET  = "\033[0m"


def colour(code: str, text: str) -> str:
    return f"{code}{text}{RESET}"


# ─────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────

def main():
    print("=" * 70)
    print("  CONFERENCE SITE HEALTH CHECK")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)

    any_failure = False

    for conf in CONFERENCES:
        name = conf["name"]
        print(f"\n── {name} ─────────────────────────────────────────")

        # ── 1) site_urls (the live-crawl targets) ─────────────────
        print("  site_urls  (live crawl targets):")
        for url in conf["site_urls"]:
            status, final, note = check_url(url)
            if status == 200 and not note:
                tag = colour(GREEN, "✓ OK")
            elif status == 200 and note:
                tag = colour(YELLOW, f"~ REDIRECT")
                any_failure = True          # redirect is worth investigating
            else:
                tag = colour(RED, "✗ DEAD")
                any_failure = True

            detail = f"  {note}" if note else ""
            print(f"    {tag:30s}  {url}{detail}")

        # ── 2) domains (Wayback CDX targets – DNS check only) ─────
        print("  domains    (Wayback CDX targets – DNS only):")
        for domain in conf["domains"]:
            resolved, note = check_domain(domain)
            if resolved:
                tag = colour(GREEN, "✓ resolves")
            else:
                # A dead domain in domains[] is FINE – it just means
                # Wayback is the only way to reach old PDFs there.
                # Flag it as info, not an error.
                tag = colour(YELLOW, "~ dead domain")
            detail = f"  ({note})" if note else ""
            print(f"    {tag:30s}  {domain}{detail}")

        time.sleep(0.2)   # be polite – one request per URL, small pause

    # ── summary ─────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    if any_failure:
        print(colour(RED, "  RESULT: one or more site_urls need attention."))
        print("  Check the ✗ / ~ entries above, then update CONFERENCES in")
        print("  ortho_conference_scraper.py  (and the copy here).")
    else:
        print(colour(GREEN, "  RESULT: all site_urls healthy – safe to scrape."))
    print("=" * 70)

    # Exit 1 if anything is broken – useful if you ever run this in CI
    sys.exit(1 if any_failure else 0)


if __name__ == "__main__":
    main()
