"""Download NYC restaurant inspection results and save them to db/data/inspections.parquet.

Source: NYC Department of Health and Mental Hygiene,
"DOHMH New York City Restaurant Inspection Results", NYC Open Data
https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j

Run from the repository root:
    uv run python db/fetch_inspections.py
"""

from datetime import date
from pathlib import Path

import polars as pl
import requests

API_URL = "https://data.cityofnewyork.us/resource/43nn-pn8j.json"

# Keep only the columns the product uses.
COLUMNS = [
    "camis",
    "dba",
    "boro",
    "zipcode",
    "cuisine_description",
    "inspection_date",
    "inspection_type",
    "action",
    "score",
    "grade",
    "violation_code",
    "violation_description",
    "critical_flag",
]

YEARS_BACK = 3
PAGE_SIZE = 50000
OUT_FILE = Path(__file__).parent / "data" / "inspections.parquet"


def start_date():
    """The first day of the window: today minus YEARS_BACK years, as text."""
    today = date.today()
    return f"{today.year - YEARS_BACK}-{today.month:02d}-01"


def fetch_page(offset, since):
    """Download one page of rows from the API and return it as a list of dicts."""
    params = {
        "$select": ",".join(COLUMNS),
        # The API filters on its side, so we only download the rows we need.
        "$where": f"inspection_date >= '{since}T00:00:00'",
        "$order": "camis, inspection_date",
        "$limit": PAGE_SIZE,
        "$offset": offset,
    }
    response = requests.get(API_URL, params=params, timeout=120)
    response.raise_for_status()
    return response.json()


def fetch_all(since):
    """Download every page until the API returns an empty page."""
    rows = []
    offset = 0
    while True:
        page = fetch_page(offset, since)
        print(f"  rows {offset:,} to {offset + len(page):,}")
        if len(page) == 0:
            break
        rows.extend(page)
        offset = offset + PAGE_SIZE
    return rows


def main():
    since = start_date()
    print(f"Downloading inspections since {since} ...")
    rows = fetch_all(since)
    print(f"Downloaded {len(rows):,} rows.")

    # Rows missing a field come back without that key, so fill in None for each missing column.
    for row in rows:
        for column in COLUMNS:
            if column not in row:
                row[column] = None

    # Every column arrives as text; build.py converts the types.
    schema = {}
    for column in COLUMNS:
        schema[column] = pl.String
    table = pl.DataFrame(rows, schema=schema)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    table.write_parquet(OUT_FILE)
    print(f"Saved {table.height:,} rows to {OUT_FILE}")
    print(f"Downloaded on {date.today()} — write this date in README.md.")


if __name__ == "__main__":
    main()
