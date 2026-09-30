"""
STEP 5 helper: decide if each business is likely active, likely closed, or
we just don't know.

Free clues only. None of them is proof, so we add up evidence and land on one
of three labels:

    likely closed   - strong reason to think it's gone
    unknown         - not enough to say either way
    likely active   - several signs it's a going concern

The clues:
  1. OSM lifecycle tag  - "disused:shop", "was:amenity"... OSM says it's gone.
  2. Defunct brand name - matches defunct_brands.txt (e.g. "SunTrust").
  3. Website check      - does the business's website actually load?
  4. check_date tag     - when a mapper last physically verified the place.
  5. Freshness / detail - edited recently, has hours, has phone + address.

Website checks hit the network. We only check each unique web address once and
cache the answer in cache/websites.json, so re-runs are fast. Pass --no-web to
skip website checks entirely.
"""

import concurrent.futures
import json
import os
import re
import sqlite3
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime

import certifi

from clean import DB_PATH, _norm_name
from zipcodes import parse_place

HERE = os.path.dirname(__file__)
BRANDS_FILE = os.path.join(HERE, "defunct_brands.txt")
WEB_CACHE = os.path.join(HERE, "cache", "websites.json")

DEAD_LIFECYCLES = {"disused", "abandoned", "was", "razed", "demolished",
                   "removed", "vacant"}
NOT_OPEN_YET = {"construction", "proposed"}

CLOSED, UNKNOWN, ACTIVE = "likely closed", "unknown", "likely active"


# --------------------------------------------------------------------------
# defunct brand list
# --------------------------------------------------------------------------
def _load_brands():
    out = []
    with open(BRANDS_FILE) as f:
        for line in f:
            line = line.split("#")[0].strip()
            if line:
                out.append(_norm_name(line))
    return out


DEFUNCT_BRANDS = _load_brands()


def _matches_defunct_brand(name):
    n = _norm_name(name)
    return any(n == b or n.startswith(b + " ") for b in DEFUNCT_BRANDS)


# --------------------------------------------------------------------------
# website check
# --------------------------------------------------------------------------
def _load_web_cache():
    try:
        with open(WEB_CACHE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _tidy_url(raw):
    """
    OSM website values are messy: "bubbas33.com", "www.x.com", "HTTP://x.com",
    "mailto:...", "x.com; y.com". Return a usable http(s) URL, or "" if it
    isn't a web address at all.
    """
    if not raw:
        return ""
    u = raw.strip().split(";")[0].split()[0].split(",")[0].strip()
    low = u.lower()
    if low.startswith(("mailto:", "tel:", "fax:", "ftp:")):
        return ""
    if not low.startswith(("http://", "https://")):
        u = "https://" + u
    # must have something that looks like a domain
    try:
        host = urllib.parse.urlparse(u).netloc
    except ValueError:
        return ""
    return u if "." in host else ""


def _check_one(url):
    """True = loads, False = broken/gone, None = can't tell. Never raises."""
    try:
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # a bad cert != a closed shop
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 (business-finder)"}
        )
        resp = urllib.request.urlopen(req, timeout=6, context=ctx)
        return resp.status < 400
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 405, 429):
            return True          # server is alive, just picky
        if e.code in (404, 410):
            return False         # page is gone
        return None              # 5xx etc - inconclusive
    except Exception:
        return False             # DNS fail, refused, timeout, bad URL...


def check_websites(raw_urls, workers=32, progress=None):
    """
    Take the raw OSM website strings, check each unique real URL once (with a
    disk cache), and return {raw_string: True/False/None}.

    progress, if given, is called as progress(message, fraction 0..1).
    """
    cache = _load_web_cache()
    raw_to_url = {raw: _tidy_url(raw) for raw in raw_urls}
    wanted = {u for u in raw_to_url.values() if u}
    todo = sorted(wanted - cache.keys())

    if todo:
        cached_n = len(wanted) - len(todo)
        print(f"  checking {len(todo)} website(s) ({cached_n} already cached)...")
        today = date.today().isoformat()
        os.makedirs(os.path.dirname(WEB_CACHE), exist_ok=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(_check_one, u): u for u in todo}
            done = 0
            for fut in concurrent.futures.as_completed(futures):
                cache[futures[fut]] = {"ok": fut.result(), "checked": today}
                done += 1
                if done % 50 == 0 or done == len(todo):
                    if progress:
                        progress(f"checking websites {done}/{len(todo)}",
                                 done / len(todo))
                    if done % 200 == 0:
                        print(f"    ...{done}/{len(todo)}")
                        with open(WEB_CACHE, "w") as f:  # checkpoint
                            json.dump(cache, f)
        with open(WEB_CACHE, "w") as f:
            json.dump(cache, f)
    elif progress:
        progress("websites already checked (cached)", 1.0)

    return {raw: (cache[u]["ok"] if u and u in cache else None)
            for raw, u in raw_to_url.items()}


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def _years_ago(datestr):
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            d = datetime.strptime(datestr, fmt).date()
            return (date.today() - d).days / 365.25
        except (ValueError, TypeError):
            continue
    return None


def assess(row, web_ok):
    """row is a sqlite Row; web_ok is True/False/None/'(no site)'. -> (label, why)."""
    name = row["name"] or ""

    if row["lifecycle"] in DEAD_LIFECYCLES:
        return CLOSED, f"OSM tags it '{row['lifecycle']}'"
    if row["lifecycle"] in NOT_OPEN_YET:
        return CLOSED, f"not open yet ({row['lifecycle']})"
    if _matches_defunct_brand(name):
        return CLOSED, f"'{name}' is a brand that has closed its US stores"

    score = 0
    reasons = []

    if web_ok is True:
        score += 2
        reasons.append("website loads")
    elif web_ok is False:
        score -= 2
        reasons.append("website is dead")

    checked = _years_ago(row["check_date"]) if row["check_date"] else None
    if checked is not None and checked <= 3:
        score += 2
        reasons.append(f"mapper verified it {checked:.0f}y ago")

    edited = _years_ago(row["osm_last_edited"]) if row["osm_last_edited"] else None
    if edited is not None:
        if edited <= 2:
            score += 1
            reasons.append("map entry edited recently")
        elif edited >= 7:
            score -= 1
            reasons.append(f"map entry untouched for {edited:.0f}y")

    if row["has_hours"]:
        score += 1
        reasons.append("has opening hours")
    if row["phone"] and (row["street"] or row["housenumber"]):
        score += 1
        reasons.append("has phone + address")

    if score >= 2:
        return ACTIVE, "; ".join(reasons)
    if score <= -2:
        return CLOSED, "; ".join(reasons)
    return UNKNOWN, "; ".join(reasons) or "not much to go on"


# --------------------------------------------------------------------------
# run it over a city
# --------------------------------------------------------------------------
def assess_city(city, state, check_web=True, progress=None):
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT * FROM businesses WHERE city = ? AND state = ?", (city, state)
    ).fetchall()

    web_ok = {}
    if check_web:
        urls = {r["website"] for r in rows if r["website"]}
        web_ok = check_websites(urls, progress=progress)

    updates = []
    for r in rows:
        label, why = assess(r, web_ok.get(r["website"], "(no site)"))
        updates.append((label, why, r["id"]))

    db.executemany(
        "UPDATE businesses SET status = ?, status_reason = ? WHERE id = ?",
        updates,
    )
    db.commit()
    db.close()
    return updates
