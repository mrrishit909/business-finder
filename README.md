# Business Finder 🔎

Type a city. Get back a spreadsheet of businesses there, each tagged
**likely active / unknown / likely closed**.

For **market research** (counting and comparing), US only, using **free** data.
Small steps, one at a time.

## The steps

1. ✅ City name → every ZIP code in it — `step1_zipcodes.py`, `zipcodes.py`
2. ✅ Keep the real ZIPs, give each a map box — `step2_areas.py`, `areas.py`
3. ✅ Ask OpenStreetMap for every business in the city — `step3_fetch.py`, `businesses.py`
4. ✅ Clean into one table: name, address, ZIP, category, phone, website — `step4_clean.py`, `clean.py`
5. ✅ Active/inactive check → a confidence label per business — `step5_status.py`, `status.py`, `defunct_brands.txt`
6. ✅ One command that does steps 1-5 + writes a CSV — `run.py`
7. ✅ The website: search, background build, Table / Dashboard / Map — `web/`, `serve.py`, `pipeline.py`

## Setup

```
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

## Step 1: city → ZIP codes

```
./venv/bin/python step1_zipcodes.py "Tampa, FL"
```

First run downloads two small files - the GeoNames ZIP list and the US Census
list of real ZIP areas - and saves them into `zipcodes.db`. After that it
works offline. Each ZIP gets tagged `is_real` (1 for a real place, 0 for a
PO-box-only or otherwise fake ZIP).

## Quick start

**The website:**

```
./venv/bin/python serve.py         # opens http://127.0.0.1:8000
```

Type a city, hit Build. The build runs in the background with a progress bar
(first run for a city: a few minutes; cached after). Then you get three tabs:
**Table** (filter / sort / search / download CSV), **Dashboard** (charts:
businesses by category, active vs. closed, density per ZIP, closed list),
and **Map** (every business as a coloured dot).

**Or the command line:**

```
./venv/bin/python run.py "Tampa, FL"            # full run, writes output/tampa_fl.csv
./venv/bin/python run.py "Tampa, FL" --no-web   # skip website checks (fast)
```

First run for a city: ~15 s of data + a one-time ~3 min sweep of business
websites. Everything is cached, so later runs take ~20 s. The individual
`stepN_*.py` scripts below are for learning what each stage does.

## Step 7: the website

```
web/app.py        FastAPI routes + the background job runner
web/templates/    home, building (progress), city (the 3 tabs)
web/static/       style.css, app.js (table + Chart.js dashboard + Leaflet map)
webdata.py        all the SQL the pages need
pipeline.py       steps 1-5 as one build_city() function, shared with run.py
serve.py          starts uvicorn and opens your browser
```

Builds run on a 2-thread pool; the browser polls `/api/jobs/<id>` for progress.
Charts use Chart.js and the map uses Leaflet, both from a CDN (fine for a local
app; vendor them if you ever host this).

**Not built (real "enterprise" extras, if you ever need them):** user accounts
and login, deploying to a server, a proper database server (Postgres) instead
of SQLite, a job queue that survives restarts (Redis/Celery), and Census
population data for per-resident density.

## Step 2: real ZIPs → map boxes

```
./venv/bin/python step2_areas.py "Tampa, FL"
```

Drops the fake ZIPs and gives each real one a box (south, west, north, east),
sized from the Census land area.

## Step 3: fetch businesses from OpenStreetMap

```
./venv/bin/python step3_fetch.py "Tampa, FL"
```

One polite Overpass query for the whole-city box. The raw answer is saved
under `cache/` (git-ignored) so re-runs are instant and don't hit the free
server again. Tampa returns ~6,600 businesses. Delete the cache file to
force a fresh pull.

## Step 4: clean into a table

```
./venv/bin/python step4_clean.py "Tampa, FL"
./venv/bin/python show_businesses.py "Tampa, FL" 33602
```

Parses each blob, merges duplicates (node + building outline for one place),
splits out name / category / address / phone / website, sorts every business
into a broad `category_group`, and gives each one a ZIP - from the OSM
`addr:postcode` tag when it's believable, otherwise the nearest ZIP center.
Businesses just over the city line are kept but flagged `in_city = 0`.
`lifecycle` is set when OSM itself says the place is closed (`disused:shop`).
Result goes to `businesses.db`.

## Step 5: active / inactive

```
./venv/bin/python step5_status.py "Tampa, FL"
./venv/bin/python step5_status.py "Tampa, FL" --no-web
```

Labels each business `likely active` / `unknown` / `likely closed` and writes a
one-line reason. Clues used (free only, none is proof):

- OSM lifecycle tag (`disused:`, `was:`...) → closed
- name in `defunct_brands.txt` (e.g. "SunTrust") → closed
- website actually loads → +2 active / dead → -2
- `check_date` tag (mapper physically verified) within 3y → +2
- edited recently → +1 / untouched 7y+ → -1
- has opening hours → +1 / has phone + address → +1

Website results are cached in `cache/websites.json` (checked once per URL).
The first run checks ~2,400 URLs and takes ~3 minutes; later runs are instant.

Tampa result: ~39% likely active, ~60% unknown, ~1% likely closed. The big
"unknown" bucket is honest - most small businesses in OSM have no website and
no `check_date`, so there's just not enough to call it either way. For
market-research counts, treat "unknown" as "probably still there."

## Step 6: run.py

The whole pipeline in one command (see Quick start above). Writes
`output/<city>_<state>.csv` with one row per business: name, category,
category_group, zip, in_city, address, phone, website, brand, status,
status_reason, lat, lon, osm_last_edited, osm_type, osm_id.
Re-running is safe - it reuses caches and rewrites the CSV.

## Rebuilding

`zipcodes.db` and `businesses.db` are regenerated from downloads / the `cache/`
folder. If a step changes the database shape, delete the `.db` file and re-run
the step. `cache/` holds the raw OpenStreetMap answers and website-check
results - safe to delete, just means the next run is slow again.

## What this is NOT

- Not every business exists in OpenStreetMap — coverage is good in cities,
  thinner in rural areas.
- "Active/inactive" is a best guess from free clues, not a certified fact.
- Market research only. Not for spamming businesses with calls or email.
