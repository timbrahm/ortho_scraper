"""
conferences.py  –  shared conference-config loader
───────────────────────────────────────────────────
Single source of truth.  Both ortho_conference_scraper.py and
pdf_finder.py call load() instead of keeping their own copy of the
conference list.

    from conferences import load          # read
    from conferences import load, save    # read  +  write (pdf_finder)

conferences.json lives in the same directory as this file.  Paths are
resolved relative to __file__ so everything works regardless of the
current working directory when you run a script.
"""

import json
import os
from typing import List, Dict

# ── path resolved at import time, relative to THIS file ──────────
_HERE       = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(_HERE, "conferences.json")


def load() -> List[Dict]:
    """Read and return the conference list from conferences.json."""
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def save(conferences: List[Dict]) -> None:
    """Write the conference list back to conferences.json (pretty-printed).

    Preserves every field — including 'notes' and anything else a human
    may have added by hand.
    """
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(conferences, fh, indent=2)
        fh.write("\n")   # trailing newline – plays nicely with git diffs
