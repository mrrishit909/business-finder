"""
Steps 1-5 as one reusable function.

Both run.py (the command line) and the web app call build_city(). Keeping the
orchestration in one place means they can never drift apart.
"""

import csv
import os
import sqlite3

from areas import areas_for_city, city_box
from businesses import fetch_osm
from clean import DB_PATH, clean_city
from status import assess_city
from zipcodes import parse_place

HERE = os.path.dirname(__file__)
OUT_DIR = os.path.join(HERE, "output")

CSV_COLUMNS = [
    "name", "category", "category_group", "zip", "in_city",
    "address", "phone", "website", "brand",
    "status", "status_reason",
    "lat", "lon", "osm_last_edited", "osm_type", "osm_id",
]


def slug(city, state):
    keep = "".join(c if c.isalnum() else "_" for c in city.lower())
    return f"{keep}_{state.lower()}" if state else keep


def export_csv(city, state, include_all=True):
    """Write output/<slug>.csv and return (path, row_count, status_counts)."""
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    q = "SELECT * FROM businesses WHERE city = ? AND state = ?"
    if not include_all:
        q += " AND in_city = 1"
    q += " ORDER BY zip, category_group, name"
    rows = db.execute(q, (city, state)).fetchall()
    db.close()

    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, slug(city, state) + ".csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for r in rows:
            addr = " ".join(p for p in (r["housenumber"], r["street"],
                                        r["unit"]) if p)
            w.writerow({
                "name": r["name"], "category": r["category"],
                "category_group": r["category_group"], "zip": r["zip"],
                "in_city": r["in_city"], "address": addr,
                "phone": r["phone"], "website": r["website"],
                "brand": r["brand"], "status": r["status"],
                "status_reason": r["status_reason"],
                "lat": r["lat"], "lon": r["lon"],
                "osm_last_edited": r["osm_last_edited"],
                "osm_type": r["osm_type"], "osm_id": r["osm_id"],
            })

    counts = {}
    for r in rows:
        counts[r["status"] or "unknown"] = counts.get(r["status"] or "unknown", 0) + 1
    return path, len(rows), counts


def build_city(place, check_web=True, progress=None):
    """
    Run the whole pipeline for one city. Returns a summary dict.

    progress(message, fraction_or_None) is called as the work proceeds.
    Raises ValueError if the city can't be found.
    """
    say = progress or (lambda *a, **k: None)

    city, state = parse_place(place)
    say("looking up ZIP codes", None)
    areas = areas_for_city(city, state)
    if not areas:
        raise ValueError(
            f"No US ZIP codes found for {place!r}. Try 'City, ST' with the "
            f"2-letter state."
        )

    say(f"{len(areas)} ZIP codes - fetching businesses from OpenStreetMap", None)
    raw = fetch_osm(city_box(areas))

    say("cleaning and de-duplicating", None)
    records = clean_city(city, state, raw)

    say(f"{len(records):,} businesses - checking which are still active", 0.0)
    assess_city(city, state, check_web=check_web, progress=say)

    say("writing CSV", None)
    path, n, counts = export_csv(city, state, include_all=True)

    say("done", 1.0)
    return {
        "city": city, "state": state, "slug": slug(city, state),
        "zips": len(areas), "total": len(records),
        "csv": os.path.relpath(path, HERE), "counts": counts,
    }
