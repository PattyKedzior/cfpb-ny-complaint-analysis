"""
etl.py
------
Pulls consumer complaint data from the CFPB public API (New York state),
cleans and normalizes the records, and loads them into a local SQLite database.

Data source: Consumer Financial Protection Bureau (CFPB)
API docs:    https://cfpb.github.io/api/ccdb/api.html
"""

import requests
import pandas as pd
import sqlite3
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

#configurations

API_URL    = "https://www.consumerfinance.gov/data-research/consumer-complaints/search.json"
DB_PATH    = "complaints.db"
PAGE_SIZE  = 5000       # max records per request
MAX_PAGES  = 4          # 20,000 records total
STATE      = "NY"       # state we want to analyze

FIELDS = [
    "date_received", "product", "sub_product", "issue",
    "company", "state", "zip_code", "submitted_via",
    "company_response_to_consumer", "timely_response",
    "consumer_disputed", "complaint_id"
]


HEADERS = {
    "User-Agent": "Mozilla/5.0 (research/public-data-analysis)",
    "Accept": "application/json",
}


def fetch_page(offset: int) -> list[dict]:
    # fetch a single page of complaints
    params = {
        "size":         PAGE_SIZE,
        "frm":          offset,
        "state":        STATE,
        "sort":         "created_date_desc",
        "no_aggs":      "true",
        "field":        "all",
    }
    resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    hits = resp.json().get("hits", {}).get("hits", [])
    return [h.get("_source", {}) for h in hits]


def fetch_all() -> pd.DataFrame:
    """Fetch all pages and return a combined DataFrame."""
    all_records = []
    for page in range(MAX_PAGES):
        offset = page * PAGE_SIZE
        logger.info(f"Fetching records {offset} – {offset + PAGE_SIZE} ...")
        records = fetch_page(offset)
        if not records:
            logger.info("No more records returned.")
            break
        all_records.extend(records)
    logger.info(f"Total records fetched: {len(all_records)}")
    return pd.DataFrame(all_records)


#Clean

def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize and clean raw API data."""
    # Keep only the columns we need 
    cols = [c for c in FIELDS if c in df.columns]
    df = df[cols].copy()

    # Parse date
    df["date_received"] = pd.to_datetime(df["date_received"], errors="coerce")
    df["year"]  = df["date_received"].dt.year
    df["month"] = df["date_received"].dt.to_period("M").astype(str)

    # Normalize booleans stored as "Yes"/"No"
    for col in ["timely_response", "consumer_disputed"]:
        if col in df.columns:
            df[col] = df[col].map({"Yes": 1, "No": 0})

    # Strip whitespace from string columns
    str_cols = df.select_dtypes("object").columns
    df[str_cols] = df[str_cols].apply(lambda s: s.str.strip())

    # Drop rows missing a complaint_id or date
    df = df.dropna(subset=["complaint_id", "date_received"])
    df = df.drop_duplicates(subset=["complaint_id"])

    logger.info(f"Clean records: {len(df)}")
    return df


#Load

def load(df: pd.DataFrame, db_path: str = DB_PATH) -> None:
    """Load cleaned DataFrame into SQLite, replacing any existing data."""
    con = sqlite3.connect(db_path)
    df.to_sql("complaints", con, if_exists="replace", index=False)

    # Indexes to speed up the analytical queries
    con.execute("CREATE INDEX IF NOT EXISTS idx_product  ON complaints(product)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_company  ON complaints(company)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_month    ON complaints(month)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_year     ON complaints(year)")
    con.commit()
    con.close()
    logger.info(f"Loaded {len(df)} rows into '{db_path}' → table: complaints")


#main

if __name__ == "__main__":
    logger.info(f"Starting ETL — state={STATE}, max_records={PAGE_SIZE * MAX_PAGES}")
    raw  = fetch_all()
    clean_df = clean(raw)
    load(clean_df)
    logger.info("ETL complete.")
