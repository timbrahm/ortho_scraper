"""
pdf_finder.py  –  Conference Site Health Checker  &  Auto-Updater
─────────────────────────────────────────────────────────────────
Run this BEFORE a scrape to make sure every URL and domain in
conferences.json is still reachable.  Where it can, it fixes
problems automatically; anything it can't fix is flagged with
clear instructions.

Usage:
    python pdf_finder.py

What it does:
  1. GETs every site_url, following redirects to the final page.
  2. DNS-resolves every domain in domains[].
  3. Prints a colour-coded report.
  4. AUTO-FIXES redirects by rewriting conferences.json:
       • same-domain redirect  →  updates the URL in site_urls.
       • cross-domain redirect →  updates site_urls to the new domain
                                  AND moves the old domain into domains[]
                                  so Wayback CDX can still find archived
                                  PDFs there.
  5. AUTO-DISCOVERS replacement sites when every site_url for a
     conference is dead and no redirect is available.  Uses
     DuckDuckGo to search, verifies candidates with a live GET,
     and writes the result straight into conferences.json.
     Requires duckduckgo-search (already in requirements.txt).
  6. Flags anything it CANNOT auto-fix with instructions on what
     to do manually.  (Dead URLs that sit alongside a healthy
     site_url are NOT flagged — they are intentional, kept solely
     so Wayback CDX can find archived PDFs on the old domain.)
  7. Exits 0 when every conference has ≥ 1 live site_url; exits 1
     if any conference is fully unreachable after all auto-fixes.
"""

import os
import sys
import time
import socket
import requests
from datetime import datetime
from typing import List, Dict, Tuple
from urllib.parse import urlparse

# ── make sure conferences.py is importable regardless of cwd ─────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conferences import load, save, CONFIG_PATH   # noqa: E402

# ─────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
TIMEOUT  = 10   # seconds per request

# ANSI colours – terminals that don't support them just show plain text
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

# Domains that are never the official conference site – filtered out
# during auto-discovery so we don't pick a Wikipedia article over the
# real site.
_GENERIC_DOMAINS = {
    "google.com", "bing.com", "wikipedia.org", "reddit.com",
    "twitter.com", "facebook.com", "linkedin.com", "youtube.com",
    "x.com", "scholar.google.com",
}


def _c(code: str, text: str) -> str:
    """Wrap *text* in ANSI *code*."""
    return f"{code}{text}{RESET}"


# ─────────────────────────────────────────────────────────────────
# CHECKS
# ─────────────────────────────────────────────────────────────────

def check_url(url: str) -> Tuple[int, str, str]:
    """
    GET *url* following redirects all the way to the final page.

    Returns (status_code, final_url, note).
      final_url – the actual URL after all redirects (raw, including any
                  trailing slash the server uses).
      note      – empty string on a clean 200 with no redirect; otherwise
                  a short human-readable explanation.

    A trailing-slash-only difference is NOT counted as a redirect.
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT,
                            allow_redirects=True)
        final = resp.url

        if resp.status_code == 200 and final.rstrip("/") == url.rstrip("/"):
            return (200, final, "")                     # healthy, no redirect
        if resp.status_code == 200:
            return (200, final, f"redirected → {final}")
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
# AUTO-CORRECTION ENGINE
# Mutates the conference list in place.  All changes are appended
# to each conference's auto_log[] with a timestamp so you have a
# permanent, human-readable history right in the JSON.
# ─────────────────────────────────────────────────────────────────

def _ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def apply_corrections(
    conferences:  List[Dict],
    live_results: Dict[str, List[Tuple[str, int, str, str]]],
    dead_results: Dict[str, List[Tuple[str, int, str, str]]],
) -> List[str]:
    """
    Walk every check result and mutate *conferences* accordingly.

    live_results  – { conf_name : [(orig_url, status, final_url, note), …] }
                    one tuple per URL that was in site_urls[]
    dead_results  – same shape, for every URL that was in dead_site_urls[]

    Returns a list of plain-text change descriptions (empty = nothing changed).
    """
    changes: List[str] = []
    ts = _ts()

    for conf in conferences:
        name = conf["name"]
        # backward-compat: older conferences.json files may lack these keys
        conf.setdefault("dead_site_urls", [])
        conf.setdefault("auto_log", [])

        # Snapshot which URLs were already dead BEFORE this run.
        # URLs we move into dead_site_urls during live-result processing
        # were NOT re-checked by dead_results — they must stay.
        previously_dead = set(conf["dead_site_urls"])

        # ── process live site_urls ──────────────────────────────────
        new_site_urls: List[str] = []

        for orig, status, final, note in live_results.get(name, []):
            if status == 200:
                orig_host  = urlparse(orig).netloc
                final_host = urlparse(final).netloc

                if final.rstrip("/") == orig.rstrip("/"):
                    # healthy, no redirect — keep as-is, no log entry
                    new_site_urls.append(orig)
                else:
                    # redirect — use the server's actual URL
                    new_site_urls.append(final)

                    if orig_host != final_host:
                        # cross-domain: preserve old host in domains[] so
                        # Wayback CDX can still find archived PDFs there
                        if orig_host not in conf["domains"]:
                            conf["domains"].append(orig_host)
                        msg = (f"{name}: {orig}\n"
                               f"          → {final}\n"
                               f"          (cross-domain redirect; {orig_host} kept in domains[])")
                    else:
                        msg = (f"{name}: {orig}\n"
                               f"          → {final}\n"
                               f"          (same-domain redirect auto-fixed)")

                    changes.append(msg)
                    conf["auto_log"].append(f"[{ts}] {msg}")
            else:
                # dead — park in dead_site_urls; do NOT add to new_site_urls
                if orig not in conf["dead_site_urls"]:
                    conf["dead_site_urls"].append(orig)
                msg = (f"{name}: {orig}\n"
                       f"          → moved to dead_site_urls ({note})")
                changes.append(msg)
                conf["auto_log"].append(f"[{ts}] {msg}")

        conf["site_urls"] = new_site_urls

        # ── re-check previously-dead URLs ───────────────────────────
        # Seed still_dead with anything we JUST moved above (not in
        # previously_dead snapshot, therefore not checked by dead_results).
        newly_dead = [u for u in conf["dead_site_urls"] if u not in previously_dead]
        still_dead = list(newly_dead)

        for orig, status, final, note in dead_results.get(name, []):
            if status == 200:
                # came back to life — move back into site_urls
                use = final if final.rstrip("/") != orig.rstrip("/") else orig

                # same cross-domain domain-preservation as above
                orig_host  = urlparse(orig).netloc
                final_host = urlparse(use).netloc
                if orig_host != final_host and orig_host not in conf["domains"]:
                    conf["domains"].append(orig_host)

                conf["site_urls"].append(use)
                if use != orig:
                    msg = (f"{name}: {orig}\n"
                           f"          → {use}\n"
                           f"          (was dead — revived, redirect followed)")
                else:
                    msg = f"{name}: {orig}  →  revived, moved back to site_urls"
                changes.append(msg)
                conf["auto_log"].append(f"[{ts}] {msg}")
                # intentionally NOT added to still_dead

            else:
                # still dead — keep it quietly; it was already logged when
                # it first died, so no new log entry
                still_dead.append(orig)

        conf["dead_site_urls"] = still_dead

    return changes


# ─────────────────────────────────────────────────────────────────
# AUTO-DISCOVERY  ── web-search for a replacement when every
# site_url for a conference is dead and there is no redirect to
# follow.  Fires after apply_corrections() so it only runs on
# conferences that are genuinely fully-dead.
# ─────────────────────────────────────────────────────────────────

def _ddg_available() -> bool:
    """Return True if duckduckgo_search is importable."""
    try:
        import duckduckgo_search   # noqa: F401
        return True
    except ImportError:
        return False


def _attempt_autodiscovery(
    conferences: List[Dict],
) -> Tuple[List[str], Dict[str, str]]:
    """
    For every conference whose site_urls[] are empty after corrections,
    attempt to locate the current live site via DuckDuckGo.

    Algorithm per conference:
      1. Build 2-3 search queries from the conference's aliases, most
         specific first.
      2. For each query, tally the domains that appear in the results.
         Generic domains (google, wikipedia, …) are ignored.
      3. Try the most-mentioned domain first: GET its root page.  If
         200 OK, accept it as the replacement.
      4. Move on to the next query only if no candidate verified.

    Side-effects  (same pattern as apply_corrections):
      • Appends discovered URL to conf["site_urls"].
      • Appends timestamped entry to conf["auto_log"].

    Returns:
        (changes, discovered)
          changes    – human-readable descriptions (for the summary)
          discovered – {conf_name: url} (for the per-conference report)
    """
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        return ([], {})                  # silently skip

    changes:    List[str]       = []
    discovered: Dict[str, str]  = {}
    ts = _ts()

    # only conferences that are fully dead after corrections
    need = [c for c in conferences if not c.get("site_urls")]
    if not need:
        return ([], {})

    for conf in need:
        name    = conf["name"]
        aliases = conf.get("aliases", [name])

        # most-specific first; quotes around the primary alias to anchor
        # the search to that exact phrase
        queries = [
            f'"{aliases[0]}" official site',
            f"{name} annual meeting website",
            f"{name} orthopedic conference",
        ]

        found_url: str | None = None

        for query in queries:
            if found_url:
                break
            try:
                time.sleep(2.0)          # DDG rate-limit courtesy
                with DDGS() as ddgs:
                    results = list(ddgs.text(query, max_results=5))

                # ── tally domains ──────────────────────────────
                domain_hits: Dict[str, List[str]] = {}
                for r in results:
                    link = r.get("link", "")
                    if not link:
                        continue
                    parsed = urlparse(link)
                    netloc = parsed.netloc.lower()
                    bare   = netloc.removeprefix("www.")
                    if bare in _GENERIC_DOMAINS:
                        continue
                    # store the root URL for this domain (scheme://netloc/)
                    domain_hits.setdefault(bare, []).append(
                        f"{parsed.scheme}://{parsed.netloc}/"
                    )

                if not domain_hits:
                    continue

                # ── verify, most-mentioned domain first ────────
                for dom in sorted(domain_hits, key=lambda d: -len(domain_hits[d])):
                    candidate = domain_hits[dom][0]   # first URL seen
                    status, final, _ = check_url(candidate)
                    if status == 200:
                        # normalise: ensure trailing slash
                        found_url = final.rstrip("/") + "/"
                        break

            except Exception:
                continue   # poison / network error – try next query

        # ── commit if verified ─────────────────────────────────
        if found_url:
            conf["site_urls"].append(found_url)
            conf.setdefault("auto_log", []).append(
                f"[{ts}] {name}: auto-discovered {found_url} via web search"
            )
            msg = (f"{name}: auto-discovered  {found_url}\n"
                   f"          (web search – verified 200 OK)")
            changes.append(msg)
            discovered[name] = found_url

    return (changes, discovered)


# ─────────────────────────────────────────────────────────────────
# REPORT
# ─────────────────────────────────────────────────────────────────

def _pad(coloured: str, width: int) -> str:
    """Pad a coloured string to *width* visible characters.
    ANSI codes are zero-width but count toward len() — strip them before
    measuring so the columns line up."""
    visible = len(coloured)
    for seq in ("\033[32m", "\033[33m", "\033[31m", "\033[1m", "\033[0m"):
        visible -= coloured.count(seq) * len(seq)
    return coloured + " " * max(0, width - visible)


PAD = 28   # visible-char column width for the status tag


def _print_live(name, results):
    """Print the site_urls section for one conference."""
    print("  site_urls  (live crawl targets):")
    if not results:
        print(f"    {_pad(_c(YELLOW, '~ none configured'), PAD)}  —")
        return
    for orig, status, final, note in results:
        if status == 200 and not note:
            print(f"    {_pad(_c(GREEN, '✓ OK'), PAD)}  {orig}")
        elif status == 200:
            print(f"    {_pad(_c(GREEN, '~ auto-fixed'), PAD)}  {orig}")
            print(f"      → {final}")
        else:
            print(f"    {_pad(_c(RED, '✗ DEAD → parked'), PAD)}  {orig}  ({note})")


def _print_dead(name, results, current_dead):
    """Print the dead_site_urls section.  *results* are the re-check
    results; *current_dead* is the list AFTER corrections (may be empty
    if everything was revived)."""
    if not results and not current_dead:
        return                          # nothing to show

    print("  dead_site_urls  (re-checked this run):")
    revived = set()
    for orig, status, final, note in results:
        if status == 200:
            use = final if final.rstrip("/") != orig.rstrip("/") else orig
            print(f"    {_pad(_c(GREEN, '✓ REVIVED'), PAD)}  {orig}")
            if use != orig:
                print(f"      → {use}")
            revived.add(orig)
        else:
            print(f"    {_pad(_c(RED, '✗ still dead'), PAD)}  {orig}  ({note})")

    # anything in current_dead that wasn't in results = newly parked this run
    newly_parked = [u for u in current_dead if u not in {o for o,_,_,_ in results}]
    if newly_parked:
        print("  newly parked  (moved from site_urls this run):")
        for url in newly_parked:
            print(f"    {_pad(_c(YELLOW, '~ parked'), PAD)}  {url}")


def _print_discovered(name, discovered_url):
    """Print the auto-discovered URL for one conference, if any."""
    if not discovered_url:
        return
    print("  auto-discovered  (web search):")
    print(f"    {_pad(_c(GREEN, '✓ found via DDG'), PAD)}  {discovered_url}")


def _print_dns(name, dns_results):
    """Print the domains DNS section."""
    print("  domains    (Wayback CDX – DNS only):")
    for domain, resolved, _ in dns_results:
        if resolved:
            print(f"    {_pad(_c(GREEN, '✓ resolves'), PAD)}  {domain}")
        else:
            print(f"    {_pad(_c(YELLOW, '~ dead (OK – Wayback only)'), PAD)}  {domain}")


# ─────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────

def main():
    conferences = load()

    print("=" * 70)
    print("  CONFERENCE SITE HEALTH CHECK  &  AUTO-UPDATER")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  config : {CONFIG_PATH}")
    print("=" * 70)

    # ── 1) run every check, collect results ─────────────────────────
    live_results: Dict[str, List[Tuple]] = {}   # site_urls checks
    dead_results: Dict[str, List[Tuple]] = {}   # dead_site_urls checks
    dns_results:  Dict[str, List[Tuple]] = {}   # domain DNS checks

    for conf in conferences:
        name = conf["name"]
        conf.setdefault("dead_site_urls", [])

        live_results[name] = []
        for url in conf["site_urls"]:
            status, final, note = check_url(url)
            live_results[name].append((url, status, final, note))

        dead_results[name] = []
        for url in conf["dead_site_urls"]:
            status, final, note = check_url(url)
            dead_results[name].append((url, status, final, note))

        dns_results[name] = []
        for domain in conf["domains"]:
            resolved, note = check_domain(domain)
            dns_results[name].append((domain, resolved, note))

        time.sleep(0.2)   # be polite

    # ── 2) apply corrections (mutates conferences in place) ─────────
    changes = apply_corrections(conferences, live_results, dead_results)

    # ── 2b) auto-discover replacements for fully-dead conferences ──
    # Runs AFTER corrections so it only fires on conferences that ended
    # up with zero live site_urls.  No-ops silently if duckduckgo-search
    # is not installed.
    discovery_changes, discovered = _attempt_autodiscovery(conferences)
    changes.extend(discovery_changes)

    # ── 3) persist if anything changed ──────────────────────────────
    if changes:
        save(conferences)

    # ── 4) per-conference report ────────────────────────────────────
    for conf in conferences:
        name = conf["name"]
        print(f"\n── {name} ─────────────────────────────────────────")
        _print_live(name, live_results.get(name, []))
        _print_dead(name, dead_results.get(name, []), conf["dead_site_urls"])
        _print_discovered(name, discovered.get(name))
        _print_dns(name, dns_results.get(name, []))

    # ── 5) summary ──────────────────────────────────────────────────
    print("\n" + "=" * 70)

    if changes:
        print(_c(BOLD + GREEN, "  AUTO-FIXES APPLIED  ·  conferences.json updated"))
        print()
        for fix in changes:
            print(f"    • {fix}")
        print()

    # ── flag only conferences with ZERO live site_urls ─────────────
    # dead_site_urls that sit alongside a healthy site_url are normal —
    # they exist solely so Wayback CDX can find archived PDFs on the
    # old domain.  Don't alarm the user about those.
    still_broken: List[str] = []
    for conf in conferences:
        if not conf.get("site_urls"):
            dead = conf.get("dead_site_urls", [])
            label = dead[0] if dead else "(no URLs configured at all)"
            still_broken.append(f"{conf['name']}  –  last known: {label}")

    if still_broken:
        print(_c(BOLD + RED, "  NEEDS MANUAL ATTENTION"))
        print("  These conferences have no reachable site_url.\n")
        for item in still_broken:
            print(f"    ✗  {item}")
        print()
        print("  To fix each one:")
        print("    1. Google the conference name to find the current site.")
        print(f"    2. Edit conferences.json  →  site_urls[]")
        print(f"       {CONFIG_PATH}")
        print("    3. Re-run pdf_finder.py to confirm green.")
        print()

        # hint if auto-discovery couldn't run
        if not _ddg_available():
            print("  💡 Auto-discovery is disabled — install duckduckgo-search to")
            print("     let pdf_finder search for replacements automatically:")
            print("       pip install duckduckgo-search")
            print()

    if not changes and not still_broken:
        print(_c(BOLD + GREEN, "  ✓ All conferences have at least one live site_url – safe to scrape."))

    print("=" * 70)

    # exit 1 only when a conference is fully unreachable
    sys.exit(1 if still_broken else 0)


if __name__ == "__main__":
    main()
