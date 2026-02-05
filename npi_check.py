from __future__ import annotations

import json
import pprint
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI


PHYSICIAN_FILE = "/Users/noahbrahm/PycharmProjects/incirqle/output/2026-02-04_01-37-13/physicians/orthopedic_physicians.json"

NPI_OUTPUT_NAME = "npi_physicians.json"
NON_NPI_OUTPUT_NAME = "non_npi_physicians.json"
NPI_OUTPUT_FILE = f"/Users/noahbrahm/PycharmProjects/incirqle/output/2026-02-04_01-37-13/physicians/{NPI_OUTPUT_NAME}"
NON_NPI_OUTPUT_FILE = f"/Users/noahbrahm/PycharmProjects/incirqle/output/2026-02-04_01-37-13/physicians/{NON_NPI_OUTPUT_NAME}"

EXCLUDE_LIST = [
    "Upload Confirmation",
    "Supported File Formats",
    "Select Only One Category",
    "Code Category Fee",
    "Education Types Description Format Cost Information",
    "Live Events",
    "Education Manager",
    "Lead Education Coordinator",
    "Promotional Materials Distribution",
    "Oblique Lumbar Interbody Fusion Cage",
    "Adult Spinal Deformity",
    "Technical Exhibition",
    "Cleveland Clinic",
    "Kauai Court",
    "Baltimore Medicine",
    "Baltimore Radiology",
    "Nass Bookstore",
    "Discussion Topics",
    "Commercial Support Information",
    "Commercial Support Statement",
    "Course Faculty",
    "Course Description",
    "Photography Policy",
    "Video Recording Prohibited",
    "Cme Certificates",
    "Take The Science Home",
    "Live Webcast",
    "Announcement Board",
    "Name Badges",
    "Cell Phone Protocol",
    "Downloading The App",
    "Push Notifications",
    "Using The App",
    "User Dashboard",
    "Event Menu",
    "Second Floor",
    "The Lounge",
    "The Learning Place",
    "Networking Break Beverage Service",
    "Join The Conversation",
    "Save The Date / Sold Out (and similar “event ops” phrases)",
    "All Faculty",
    "Open Lab",
]


def isolate_npi_physicians():
    with open(PHYSICIAN_FILE) as physicians_file:
        loaded_physicians = json.load(physicians_file)

        npi_list = []
        name_list = []
        npi_track = []
        for physician in loaded_physicians:
            if physician["npi_data"]:
                if physician["name"] in name_list or physician["npi_data"]["npi"] in npi_track:    ## If physician exists append year and conference
                    for existing_physician in npi_list:
                        if existing_physician["name"] == physician["name"] or existing_physician["npi_data"]["npi"] == physician["npi_data"]["npi"]:
                            if physician["year"] not in existing_physician["year"]:
                                existing_physician["year"].append(physician["year"])
                            if physician["conference"] not in existing_physician["conference"]:
                                existing_physician["conference"].append(physician["conference"])
                            for pdf in physician["source_pdfs"]:
                                if pdf not in existing_physician["source_pdfs"]:
                                    existing_physician["source_pdfs"].append(pdf)
                            break
                else:
                    physician["year"] = [physician["year"]]
                    physician["conference"] = [physician["conference"]]
                    npi_list.append(physician)
                    name_list.append(physician["name"])
                    npi_track.append(physician["npi_data"]["npi"])

        try:
            with open(NPI_OUTPUT_FILE, 'w', encoding='utf-8') as f:
                json.dump(npi_list, f, ensure_ascii=False, indent=4)
            print(f"Successfully dumped list to {NPI_OUTPUT_NAME}")
        except IOError as e:
            print(f"Error writing to file: {e}")

        print(len(npi_list))
    return 0

def isolate_unknown_entries():
    with open(PHYSICIAN_FILE) as physicians_file:
        loaded_physicians = json.load(physicians_file)

        non_npi_list = []
        name_list = []
        for physician in loaded_physicians:
            if not physician["npi_data"] and physician["name"] not in EXCLUDE_LIST:
                if physician["name"] in name_list:    ## If physician exists append year and conference
                    for existing_physician in non_npi_list:
                        if existing_physician["name"] == physician["name"]:
                            if physician["year"] not in existing_physician["year"]:
                                existing_physician["year"].append(physician["year"])
                            if physician["conference"] not in existing_physician["conference"]:
                                existing_physician["conference"].append(physician["conference"])
                            for pdf in physician["source_pdfs"]:
                                if pdf not in existing_physician["source_pdfs"]:
                                    existing_physician["source_pdfs"].append(pdf)
                            break
                else:
                    physician["year"] = [physician["year"]]
                    physician["conference"] = [physician["conference"]]
                    non_npi_list.append(physician)
                    name_list.append(physician["name"])

        # pprint.pprint(name_list)

        try:
            with open(NON_NPI_OUTPUT_FILE, 'w', encoding='utf-8') as f:
                json.dump(non_npi_list, f, ensure_ascii=False, indent=4)
            print(f"Successfully dumped list to {NON_NPI_OUTPUT_NAME}")
        except IOError as e:
            print(f"Error writing to file: {e}")

        print(len(non_npi_list))

        return non_npi_list

def main():
    isolate_npi_physicians()

    # isolate_unknown_entries()

    return 0


if __name__ == "__main__":
    main()