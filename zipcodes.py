"""
STEP 1 helper: turn a city name into a list of ZIP codes.

We use a free file from GeoNames that lists every US ZIP code, which city it
belongs to, which state, and where it sits on the map (latitude/longitude).

The first time you run this, it downloads that file (about 1 MB) and saves it
into a little database called zipcodes.db. After that it never needs the
internet again.

Later steps will use the latitude/longitude to ask "what businesses are near
this spot?", so we save those now too.
"""

import functools
import io
import os
import sqlite3
import ssl
import urllib.request
import zipfile

import certifi

HERE = os.path.dirname(__file__)
DB_PATH = os.path.join(HERE, "zipcodes.db")

# GeoNames: which city + state every ZIP belongs to.
GEONAMES_URL = "https://download.geonames.org/export/zip/US.zip"
# US Census "gazetteer": the official list of ZIP areas that are REAL places,
# with an accurate center point and how many square miles of land each covers.
# PO-box-only and other fake ZIPs are simply not in this file.
CENSUS_ZCTA_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2023_Gazetteer/2023_Gaz_zcta_national.zip"
)


def _fetch(url):
    """Download a URL and hand back the raw bytes."""
    ctx = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(url, timeout=120, context=ctx).read()


def _download_and_build():
    """Fetch both source files once and pour them into zipcodes.db."""
    print("First run: downloading the US ZIP code list from GeoNames...")
    geo_raw = _fetch(GEONAMES_URL)
    with zipfile.ZipFile(io.BytesIO(geo_raw)) as z:
        geo_text = z.read("US.txt").decode("utf-8")

    print("Downloading the US Census list of real ZIP areas...")
    cen_raw = _fetch(CENSUS_ZCTA_URL)
    with zipfile.ZipFile(io.BytesIO(cen_raw)) as z:
        name = next(n for n in z.namelist() if n.endswith(".txt"))
        cen_text = z.read(name).decode("latin-1")

    # --- Census: zip -> (is real, accurate center, land square miles) ---
    census = {}
    for line in cen_text.splitlines()[1:]:  # skip the header row
        f = [c.strip() for c in line.split("\t")]
        if len(f) < 7:
            continue
        zip_code, land_sqmi, lat, lon = f[0], f[3], f[5], f[6]
        try:
            census[zip_code] = (float(land_sqmi), float(lat), float(lon))
        except ValueError:
            continue

    db = sqlite3.connect(DB_PATH)
    db.execute("""
        CREATE TABLE zipcodes (
            zip        TEXT PRIMARY KEY,   -- e.g. "33602"
            city       TEXT NOT NULL,      -- e.g. "Tampa"
            state      TEXT NOT NULL,      -- 2 letters, e.g. "FL"
            county     TEXT,               -- e.g. "Hillsborough"
            lat        REAL NOT NULL,      -- center of the ZIP area
            lon        REAL NOT NULL,
            is_real    INTEGER NOT NULL,   -- 1 = a real place, 0 = PO box / fake
            land_sqmi  REAL                -- size on land, if known
        )
    """)

    rows = []
    for line in geo_text.splitlines():
        f = line.split("\t")
        if len(f) < 12:
            continue
        zip_code, city, state_code, county = f[1], f[2], f[4], f[5]
        geo_lat, geo_lon = f[9], f[10]
        if not (zip_code and geo_lat and geo_lon):
            continue

        if zip_code in census:
            land_sqmi, lat, lon = census[zip_code]  # trust Census center
            is_real = 1
        else:
            lat, lon, land_sqmi, is_real = float(geo_lat), float(geo_lon), None, 0

        rows.append((zip_code, city, state_code, county, lat, lon, is_real, land_sqmi))

    # Same ZIP can appear twice with different neighborhood names; keep the first.
    db.executemany(
        "INSERT OR IGNORE INTO zipcodes VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows
    )
    db.execute("CREATE INDEX idx_city_state ON zipcodes (LOWER(city), state)")
    db.commit()

    total = db.execute("SELECT COUNT(*) FROM zipcodes").fetchone()[0]
    real = db.execute("SELECT COUNT(*) FROM zipcodes WHERE is_real = 1").fetchone()[0]
    db.close()
    print(f"Done. Saved {total:,} ZIP codes ({real:,} real places) "
          f"into {os.path.basename(DB_PATH)}.")


def _get_db():
    """Open the database, building it the very first time."""
    if not os.path.exists(DB_PATH):
        _download_and_build()
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def parse_place(place):
    """
    Split what the user typed into a city and a state.

    "Tampa, FL"  -> ("Tampa", "FL")
    "Tampa FL"   -> ("Tampa", "FL")
    "Tampa"      -> ("Tampa", None)
    """
    place = place.strip()
    if "," in place:
        city, _, state = place.partition(",")
        return city.strip(), state.strip().upper() or None

    parts = place.split()
    if len(parts) >= 2 and len(parts[-1]) == 2 and parts[-1].isalpha():
        return " ".join(parts[:-1]), parts[-1].upper()
    return place, None


def zips_for_city(city, state=None):
    """
    Return a list of dict rows: zip, city, state, county, lat, lon.

    State is optional but strongly recommended - lots of towns share a name
    (there are ~30 places called "Springfield").
    """
    db = _get_db()
    if state:
        cur = db.execute(
            "SELECT * FROM zipcodes WHERE LOWER(city) = LOWER(?) AND state = ? "
            "ORDER BY zip",
            (city, state),
        )
    else:
        cur = db.execute(
            "SELECT * FROM zipcodes WHERE LOWER(city) = LOWER(?) ORDER BY state, zip",
            (city,),
        )
    rows = [dict(r) for r in cur.fetchall()]
    db.close()
    return rows


@functools.lru_cache(maxsize=None)
def zip_point(zip_code):
    """Return (lat, lon) for any ZIP, or None if we've never heard of it."""
    db = _get_db()
    row = db.execute(
        "SELECT lat, lon FROM zipcodes WHERE zip = ?", (zip_code,)
    ).fetchone()
    db.close()
    return (row["lat"], row["lon"]) if row else None
