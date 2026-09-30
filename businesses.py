"""
STEP 3 helper: ask OpenStreetMap for every business inside a map box.

OpenStreetMap is a free, crowd-made map of the world. It has a query service
called Overpass. We send it a little query that means:

    "Inside this box, give me everything tagged like a business -
     shops, offices, restaurants, hotels, gyms, clinics, workshops..."

Being polite about it:
  - We ask ONCE for the whole city, not once per ZIP. Fewer requests.
  - We save the answer to a file in cache/. Run again and we reuse the file
    instead of bothering their server.
  - If the server is busy (it's free and shared), we wait and try again.

What "a business" means to us - the OSM tags we collect:
  shop=*        every kind of store
  office=*      lawyers, insurance, real estate, IT, coworking...
  craft=*       plumbers, electricians, carpenters, bakeries...
  amenity=...   restaurants, cafes, bars, banks, pharmacies, fuel, vets...
  tourism=...   hotels, motels, guest houses, hostels
  leisure=...   gyms, sports centres, bowling, arcades
  healthcare=*  clinics, dentists, physios...
"""

import hashlib
import json
import os
import ssl
import time
import urllib.parse
import urllib.request

import certifi

HERE = os.path.dirname(__file__)
CACHE_DIR = os.path.join(HERE, "cache")

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "business-finder-learning-project/0.1"

# amenity= and leisure= hold a lot of non-business stuff (benches, parks), so we
# name only the values that are actually businesses.
AMENITY_VALUES = (
    "restaurant|cafe|bar|pub|fast_food|food_court|biergarten|ice_cream|"
    "bank|bureau_de_change|pharmacy|fuel|car_wash|car_rental|car_repair|"
    "car_sharing|charging_station|cinema|theatre|nightclub|marketplace|"
    "veterinary|clinic|doctors|dentist|childcare|kindergarten|driving_school|"
    "language_school|music_school|coworking_space|internet_cafe|studio|"
    "funeral_hall|casino|gambling|stripclub|brothel|hookah_lounge"
)
TOURISM_VALUES = "hotel|motel|guest_house|hostel|apartment|chalet|resort"
LEISURE_VALUES = (
    "fitness_centre|sports_centre|bowling_alley|dance|escape_game|"
    "amusement_arcade|adult_gaming_centre|golf_course|horse_riding|"
    "water_park|trampoline_park|climbing"
)


def build_query(box, timeout=180):
    """Write the Overpass query string for one bounding box."""
    b = f"{box['south']},{box['west']},{box['north']},{box['east']}"
    return f"""[out:json][timeout:{timeout}];
(
  nwr["shop"]({b});
  nwr["office"]({b});
  nwr["craft"]({b});
  nwr["amenity"~"^({AMENITY_VALUES})$"]({b});
  nwr["tourism"~"^({TOURISM_VALUES})$"]({b});
  nwr["leisure"~"^({LEISURE_VALUES})$"]({b});
  nwr["healthcare"]({b});
);
out tags center meta;
"""


def _cache_path(query):
    key = hashlib.sha1(query.encode()).hexdigest()[:16]
    return os.path.join(CACHE_DIR, f"osm_{key}.json")


def fetch_osm(box, use_cache=True, max_tries=4):
    """
    Return the raw Overpass answer (a dict) for one box.

    Uses cache/ if we've asked this exact question before.
    """
    query = build_query(box)
    path = _cache_path(query)

    if use_cache and os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
        print(f"  (reusing cached answer: {os.path.relpath(path, HERE)})")
        return data

    os.makedirs(CACHE_DIR, exist_ok=True)
    ctx = ssl.create_default_context(cafile=certifi.where())
    body = urllib.parse.urlencode({"data": query}).encode()

    wait = 5
    for attempt in range(1, max_tries + 1):
        try:
            req = urllib.request.Request(
                OVERPASS_URL, data=body,
                headers={"User-Agent": USER_AGENT},
            )
            print(f"  asking OpenStreetMap (try {attempt}/{max_tries})...")
            raw = urllib.request.urlopen(req, timeout=240, context=ctx).read()
            data = json.loads(raw)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if attempt == max_tries:
                raise
            print(f"  server busy ({code or e}); waiting {wait}s then retrying...")
            time.sleep(wait)
            wait *= 3
            continue

        with open(path, "w") as f:
            json.dump(data, f)
        n = len(data.get("elements", []))
        print(f"  got {n:,} map items; saved to {os.path.relpath(path, HERE)}")
        # Be a good neighbour: pause before any next call.
        time.sleep(1)
        return data

    raise RuntimeError("Overpass never answered")
