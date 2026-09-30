"""
STEP 4 helper: turn raw OpenStreetMap blobs into a clean table.

The raw answer from Step 3 is messy:
  - every place is a bag of "tags" like {"shop": "bakery", "name": "Joe's"}
  - the same real business can show up twice (once as a dot, once as a
    building outline)
  - addresses are split across addr:housenumber / addr:street / addr:postcode
    and lots of places have no postcode at all
  - some places are tagged "disused:shop" - meaning they've CLOSED

This file fixes all of that and writes the result into businesses.db.

For each business we end up with:
  name, category, category_group, address, zip (+ how we got the zip),
  phone, website, brand, when it was last edited on the map, and a
  "lifecycle" flag that's set when OSM says the place is closed/gone.
"""

import json
import os
import re
import sqlite3

from areas import areas_for_city, miles_between
from zipcodes import parse_place, zip_point

# OSM sometimes has a flat-out wrong addr:postcode (a Miami ZIP on a Tampa
# shop). Only trust the tag if that ZIP's real location is within this many
# miles of where the business actually sits.
ZIP_TAG_TRUST_MILES = 15

HERE = os.path.dirname(__file__)
DB_PATH = os.path.join(HERE, "businesses.db")

CATEGORY_KEYS = ("shop", "craft", "office", "healthcare",
                 "amenity", "tourism", "leisure")

# When a tag key has one of these on the front, the place is not operating.
LIFECYCLE_PREFIXES = ("disused:", "abandoned:", "was:", "razed:",
                      "demolished:", "removed:", "construction:", "proposed:")


def _norm_name(name):
    """Lowercase, drop punctuation - so "Joe's Cafe" == "joes cafe"."""
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def category_group(key, value):
    """Sort a business into a broad bucket for market-research counting."""
    v = value
    if key == "craft":
        return "Trades & Construction"
    if key == "office":
        return "Professional & Office"
    if key == "tourism":
        return "Lodging"
    if key == "healthcare":
        return "Health & Medical"
    if key == "leisure":
        return "Fitness & Leisure"
    if key == "amenity":
        if v in ("restaurant", "cafe", "bar", "pub", "fast_food", "food_court",
                 "biergarten", "ice_cream", "nightclub"):
            return "Food & Drink"
        if v in ("bank", "bureau_de_change"):
            return "Finance"
        if v in ("pharmacy", "clinic", "doctors", "dentist", "veterinary"):
            return "Health & Medical"
        if v in ("fuel", "car_wash", "car_rental", "car_repair", "car_sharing",
                 "charging_station"):
            return "Auto & Transport"
        if v in ("cinema", "theatre", "casino", "gambling", "hookah_lounge",
                 "stripclub", "brothel"):
            return "Fitness & Leisure"
        if v in ("childcare", "kindergarten", "driving_school",
                 "language_school", "music_school"):
            return "Education"
        if v in ("coworking_space",):
            return "Professional & Office"
        return "Other Services"
    if key == "shop":
        if v in ("bakery", "butcher", "greengrocer", "deli", "confectionery",
                 "coffee", "tea", "wine", "alcohol", "beverages", "pastry",
                 "seafood", "cheese", "chocolate"):
            return "Food & Drink"
        if v in ("supermarket", "convenience", "general", "grocery", "farm"):
            return "Grocery & Convenience"
        if v in ("hairdresser", "beauty", "nails", "massage", "tattoo",
                 "barber", "hairdresser_supply", "cosmetics", "perfumery"):
            return "Personal Care"
        if v in ("car", "car_parts", "tyres", "motorcycle", "car_repair"):
            return "Auto & Transport"
        if v in ("optician", "hearing_aids", "medical_supply", "nutrition_supplements"):
            return "Health & Medical"
        return "Retail"
    return "Other"


def _extract(el):
    """One raw OSM element -> a flat dict, or None if it isn't a business."""
    tags = el.get("tags", {})

    # Find the main category tag, noticing lifecycle prefixes.
    key = value = None
    lifecycle = None
    for prefix in ("",) + LIFECYCLE_PREFIXES:
        for k in CATEGORY_KEYS:
            if prefix + k in tags:
                key, value = k, tags[prefix + k]
                lifecycle = prefix.rstrip(":") or None
                break
        if key:
            break
    if not key:
        return None
    if value in ("no", "vacant"):
        lifecycle = lifecycle or "vacant"

    # Location: nodes have lat/lon; ways/relations have a "center".
    lat = el.get("lat") or el.get("center", {}).get("lat")
    lon = el.get("lon") or el.get("center", {}).get("lon")
    if lat is None or lon is None:
        return None

    return {
        "osm_type": el.get("type"),
        "osm_id": el.get("id"),
        "name": tags.get("name") or tags.get("brand") or "",
        "category": value,
        "category_key": key,
        "category_group": category_group(key, value),
        "lat": float(lat),
        "lon": float(lon),
        "housenumber": tags.get("addr:housenumber", ""),
        "street": tags.get("addr:street", ""),
        "unit": tags.get("addr:unit", ""),
        "addr_city": tags.get("addr:city", ""),
        "zip_tag": (tags.get("addr:postcode", "") or "")[:5],
        "phone": tags.get("phone") or tags.get("contact:phone") or "",
        "website": tags.get("website") or tags.get("contact:website") or "",
        "brand": tags.get("brand", ""),
        "osm_last_edited": (el.get("timestamp") or "")[:10],
        "osm_version": el.get("version"),
        # When a mapper last physically checked the place is a strong signal.
        "check_date": (tags.get("check_date")
                       or tags.get("survey:date")
                       or tags.get("check_date:opening_hours") or "")[:10],
        "has_hours": 1 if tags.get("opening_hours") else 0,
        "lifecycle": lifecycle,
        "tags": tags,
    }


def _zip_tag_ok(rec, real_zip_set):
    """Is the OSM addr:postcode believable for where this business sits?"""
    z = rec["zip_tag"]
    if not (z and z.isdigit() and len(z) == 5):
        return False
    if z in real_zip_set:
        return True
    point = zip_point(z)
    if not point:
        return False
    return miles_between(rec["lat"], rec["lon"], point[0], point[1]) <= ZIP_TAG_TRUST_MILES


def _assign_zip(rec, areas, real_zip_set):
    """Fill rec['zip'], rec['zip_source'], rec['in_city']."""
    if _zip_tag_ok(rec, real_zip_set):
        rec["zip"] = rec["zip_tag"]
        rec["zip_source"] = "osm_tag"
    else:
        nearest = min(
            areas, key=lambda a: miles_between(rec["lat"], rec["lon"],
                                               a["lat"], a["lon"])
        )
        rec["zip"] = nearest["zip"]
        rec["zip_source"] = "nearest"
    rec["in_city"] = rec["zip"] in real_zip_set


def _dedupe(records):
    """
    Merge duplicates. Two records are the same business when they share a
    normalised name AND sit within ~60 metres of each other. Nameless places
    are matched on category + a tight location grid.
    """
    keep = []
    for rec in sorted(records, key=lambda r: -len(r["tags"])):  # richest first
        match = None
        for k in keep:
            if rec["name"] and _norm_name(rec["name"]) == _norm_name(k["name"]):
                if miles_between(rec["lat"], rec["lon"],
                                 k["lat"], k["lon"]) < 0.04:  # ~60 m
                    match = k
                    break
            elif not rec["name"] and not k["name"]:
                if (rec["category"] == k["category"]
                        and abs(rec["lat"] - k["lat"]) < 3e-4
                        and abs(rec["lon"] - k["lon"]) < 3e-4):
                    match = k
                    break
        if match:
            # Fill any blanks on the record we're keeping from this duplicate.
            for f in ("phone", "website", "street", "housenumber", "zip_tag",
                      "brand", "addr_city", "check_date"):
                if not match[f] and rec[f]:
                    match[f] = rec[f]
            match["has_hours"] = max(match["has_hours"], rec["has_hours"])
            if rec["lifecycle"] and not match["lifecycle"]:
                match["lifecycle"] = rec["lifecycle"]
        else:
            keep.append(rec)
    return keep


def _write_db(city, state, records):
    db = sqlite3.connect(DB_PATH)
    db.execute("""
        CREATE TABLE IF NOT EXISTS businesses (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            city           TEXT, state TEXT,
            osm_type       TEXT, osm_id INTEGER,
            name           TEXT,
            category       TEXT, category_key TEXT, category_group TEXT,
            lat REAL, lon REAL,
            housenumber TEXT, street TEXT, unit TEXT,
            zip TEXT, zip_source TEXT, in_city INTEGER,
            phone TEXT, website TEXT, brand TEXT,
            osm_last_edited TEXT, osm_version INTEGER,
            check_date TEXT, has_hours INTEGER,
            lifecycle TEXT,
            status TEXT, status_reason TEXT      -- filled in by Step 5
        )
    """)
    db.execute("DELETE FROM businesses WHERE city = ? AND state = ?",
               (city, state))
    db.executemany("""
        INSERT INTO businesses (
            city, state, osm_type, osm_id, name, category, category_key,
            category_group, lat, lon, housenumber, street, unit, zip,
            zip_source, in_city, phone, website, brand, osm_last_edited,
            osm_version, check_date, has_hours, lifecycle
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, [
        (city, state, r["osm_type"], r["osm_id"], r["name"], r["category"],
         r["category_key"], r["category_group"], r["lat"], r["lon"],
         r["housenumber"], r["street"], r["unit"], r["zip"], r["zip_source"],
         int(r["in_city"]), r["phone"], r["website"], r["brand"],
         r["osm_last_edited"], r["osm_version"], r["check_date"],
         r["has_hours"], r["lifecycle"])
        for r in records
    ])
    db.commit()
    db.close()


def clean_city(city, state, osm_data):
    """Full pipeline: raw OSM dict -> clean list of businesses, saved to DB."""
    areas = areas_for_city(city, state)
    real_zips = {a["zip"] for a in areas}

    records = [r for r in (_extract(el) for el in osm_data.get("elements", []))
               if r]
    for r in records:
        _assign_zip(r, areas, real_zips)

    records = _dedupe(records)
    records.sort(key=lambda r: (r["zip"], r["category_group"], r["name"].lower()))

    _write_db(city, state, records)
    return records
