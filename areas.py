"""
STEP 2 helper: turn each real ZIP code into a box on the map.

A "box" is four numbers - south, west, north, east - that fence off a patch of
the world. In Step 3 we hand that box to OpenStreetMap and say "give me every
business inside this fence."

Two jobs here:

1. KEEP ONLY THE REAL ZIPS. Step 1 already tagged each ZIP with is_real, using
   the US Census list of ZIP areas that are actual places. "PO Box only" and
   other fake ZIPs are dropped here.

2. SIZE EACH BOX. The Census tells us how many square miles of land a ZIP
   covers. We pretend that land is a circle and use its radius, with a floor
   and a ceiling so a huge rural ZIP or a tiny downtown one stays sensible.
"""

import math

from zipcodes import parse_place, zips_for_city

MILES_PER_DEGREE_LAT = 69.0

# How big a box is allowed to get, measured from center to edge, in miles.
MIN_RADIUS_MI = 0.6
MAX_RADIUS_MI = 6.0
# Stretch each box a hair so neighbors overlap instead of leaving cracks.
OVERLAP_PAD = 1.15


def miles_between(a_lat, a_lon, b_lat, b_lon):
    """Straight-line distance between two map points, in miles (haversine)."""
    R = 3958.8  # Earth radius in miles
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp = math.radians(b_lat - a_lat)
    dl = math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _radius_from_area(land_sqmi):
    """Radius of a circle with this much area (miles). area = pi * r^2."""
    if not land_sqmi or land_sqmi <= 0:
        return MIN_RADIUS_MI
    return math.sqrt(land_sqmi / math.pi)


def _box_around(lat, lon, radius_mi):
    """Four edges of a box centered on a point, given a radius in miles."""
    dlat = radius_mi / MILES_PER_DEGREE_LAT
    # Longitude lines bunch together as you move away from the equator.
    dlon = radius_mi / (MILES_PER_DEGREE_LAT * math.cos(math.radians(lat)))
    return {
        "south": lat - dlat,
        "north": lat + dlat,
        "west": lon - dlon,
        "east": lon + dlon,
    }


def areas_for_city(city, state=None):
    """
    Return a list of dicts, one per real ZIP:
        zip, city, state, county, lat, lon, radius_mi, box
    where box is {south, west, north, east}.
    """
    out = []
    for r in zips_for_city(city, state):
        if not r["is_real"]:
            continue

        radius = _radius_from_area(r["land_sqmi"]) * OVERLAP_PAD
        radius = max(MIN_RADIUS_MI, min(MAX_RADIUS_MI, radius))

        out.append({
            "zip": r["zip"],
            "city": r["city"],
            "state": r["state"],
            "county": r["county"],
            "lat": r["lat"],
            "lon": r["lon"],
            "land_sqmi": r["land_sqmi"],
            "radius_mi": round(radius, 2),
            "box": _box_around(r["lat"], r["lon"], radius),
        })

    out.sort(key=lambda x: x["zip"])
    return out


def city_box(areas):
    """One big box that contains every ZIP box - handy for sanity checks."""
    return {
        "south": min(a["box"]["south"] for a in areas),
        "north": max(a["box"]["north"] for a in areas),
        "west": min(a["box"]["west"] for a in areas),
        "east": max(a["box"]["east"] for a in areas),
    }
