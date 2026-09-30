"""
Read helpers for the web app. All the SQL lives here so app.py stays about
HTTP, not databases.
"""

import os
import sqlite3

from clean import DB_PATH
from pipeline import slug
from zipcodes import DB_PATH as ZIP_DB

STATUSES = ("likely active", "unknown", "likely closed")


def _db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def list_cities():
    """Every city already built, newest-looking first."""
    if not os.path.exists(DB_PATH):
        return []
    db = _db()
    rows = db.execute("""
        SELECT city, state, COUNT(*) AS n,
               SUM(in_city) AS n_in_city,
               SUM(status = 'likely active') AS active,
               SUM(status = 'likely closed') AS closed
        FROM businesses GROUP BY city, state ORDER BY city, state
    """).fetchall()
    db.close()
    return [dict(r, slug=slug(r["city"], r["state"])) for r in rows]


def resolve_slug(s):
    """slug -> (city, state) or None."""
    for c in list_cities():
        if c["slug"] == s:
            return c["city"], c["state"]
    return None


def _zip_land(city, state):
    """{zip: land_sqmi} for this city's real ZIPs, from zipcodes.db."""
    db = sqlite3.connect(ZIP_DB)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT zip, land_sqmi FROM zipcodes "
        "WHERE LOWER(city) = LOWER(?) AND state = ? AND is_real = 1",
        (city, state),
    ).fetchall()
    db.close()
    return {r["zip"]: r["land_sqmi"] for r in rows}


def city_summary(city, state):
    db = _db()
    total = db.execute(
        "SELECT COUNT(*) FROM businesses WHERE city=? AND state=?",
        (city, state)).fetchone()[0]
    in_city = db.execute(
        "SELECT COUNT(*) FROM businesses WHERE city=? AND state=? AND in_city=1",
        (city, state)).fetchone()[0]
    by_status = {s: 0 for s in STATUSES}
    for r in db.execute(
        "SELECT status, COUNT(*) n FROM businesses WHERE city=? AND state=? "
        "AND in_city=1 GROUP BY status", (city, state)):
        by_status[r["status"] or "unknown"] = r["n"]
    db.close()
    return {"city": city, "state": state, "slug": slug(city, state),
            "total": total, "in_city": in_city, "by_status": by_status}


# ------------------------------------------------------------------ table
def business_page(city, state, *, q="", group="", status="", zip_="",
                  in_city_only=True, sort="name", desc=False,
                  limit=50, offset=0):
    where = ["city = ?", "state = ?"]
    args = [city, state]
    if in_city_only:
        where.append("in_city = 1")
    if q:
        where.append("(name LIKE ? OR street LIKE ?)")
        args += [f"%{q}%", f"%{q}%"]
    if group:
        where.append("category_group = ?")
        args.append(group)
    if status:
        where.append("COALESCE(status,'unknown') = ?")
        args.append(status)
    if zip_:
        where.append("zip = ?")
        args.append(zip_)

    sort_col = {"name": "name", "category": "category_group", "zip": "zip",
               "status": "status", "edited": "osm_last_edited"}.get(sort, "name")
    order = f"{sort_col} {'DESC' if desc else 'ASC'}, name ASC"
    clause = " AND ".join(where)

    db = _db()
    total = db.execute(
        f"SELECT COUNT(*) FROM businesses WHERE {clause}", args).fetchone()[0]
    rows = db.execute(
        f"SELECT name, category, category_group, zip, in_city, housenumber, "
        f"street, unit, phone, website, brand, status, status_reason, "
        f"osm_last_edited, lat, lon "
        f"FROM businesses WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        args + [limit, offset]).fetchall()
    db.close()

    out = []
    for r in rows:
        d = dict(r)
        d["address"] = " ".join(p for p in (r["housenumber"], r["street"],
                                            r["unit"]) if p)
        d["status"] = r["status"] or "unknown"
        out.append(d)
    return {"total": total, "rows": out, "limit": limit, "offset": offset}


# ------------------------------------------------------------------ dashboard
def stats(city, state):
    db = _db()
    args = (city, state)

    groups = []
    for r in db.execute("""
        SELECT category_group AS g,
               COUNT(*) AS n,
               SUM(status='likely active') AS active,
               SUM(status='likely closed') AS closed,
               SUM(COALESCE(status,'unknown')='unknown') AS unknown
        FROM businesses WHERE city=? AND state=? AND in_city=1
        GROUP BY category_group ORDER BY n DESC""", args):
        groups.append(dict(r))

    by_zip = []
    land = _zip_land(city, state)
    for r in db.execute("""
        SELECT zip, COUNT(*) AS n, SUM(status='likely active') AS active
        FROM businesses WHERE city=? AND state=? AND in_city=1
        GROUP BY zip ORDER BY n DESC""", args):
        sqmi = land.get(r["zip"])
        by_zip.append({"zip": r["zip"], "n": r["n"], "active": r["active"],
                       "per_sqmi": round(r["n"] / sqmi, 1) if sqmi else None})

    brands = [dict(r) for r in db.execute("""
        SELECT brand, COUNT(*) AS n FROM businesses
        WHERE city=? AND state=? AND in_city=1 AND brand <> ''
        GROUP BY brand ORDER BY n DESC LIMIT 15""", args)]

    closed = [dict(r) for r in db.execute("""
        SELECT name, category, zip, status_reason FROM businesses
        WHERE city=? AND state=? AND in_city=1 AND status='likely closed'
        ORDER BY category_group, name""", args)]

    stale = [dict(r) for r in db.execute("""
        SELECT name, category, zip, osm_last_edited FROM businesses
        WHERE city=? AND state=? AND in_city=1 AND name <> ''
              AND osm_last_edited <> ''
        ORDER BY osm_last_edited ASC LIMIT 15""", args)]

    db.close()
    return {"summary": city_summary(city, state), "groups": groups,
            "by_zip": by_zip, "brands": brands, "closed": closed, "stale": stale}


# ------------------------------------------------------------------ map
def map_points(city, state, in_city_only=True):
    db = _db()
    clause = "city=? AND state=?" + (" AND in_city=1" if in_city_only else "")
    rows = db.execute(
        f"SELECT name, category_group, COALESCE(status,'unknown') AS status, "
        f"zip, lat, lon FROM businesses WHERE {clause}", (city, state)
    ).fetchall()
    db.close()
    return [dict(r) for r in rows]
