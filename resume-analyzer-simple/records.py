"""
records.py - keeps a history of every analysis in ONE file: records.csv

Why: the app only holds one analysis at a time, so a search box has nothing to
search. By saving each analysis to records.csv, the Saved Records page can
search ALL candidates from ALL past analyses.
"""
import os

import pandas as pd

RECORDS_FILE = "records.csv"


def save_records(table, job_title, analyzed_at):
    """Add the new candidates (a pandas table) to the end of records.csv."""
    new_rows = table.copy()
    new_rows.insert(0, "Job", job_title)
    new_rows.insert(1, "Analyzed at", analyzed_at)

    if os.path.exists(RECORDS_FILE):
        new_rows = pd.concat([load_records(), new_rows], ignore_index=True)
    new_rows.to_csv(RECORDS_FILE, index=False)


def load_records():
    """Read records.csv. Returns an empty table if there is no file yet."""
    if not os.path.exists(RECORDS_FILE):
        return pd.DataFrame()
    return pd.read_csv(RECORDS_FILE)


def delete_records():
    """Delete the history."""
    if os.path.exists(RECORDS_FILE):
        os.remove(RECORDS_FILE)
