"""
STEP 4: clean the raw OpenStreetMap answer into a real table.

Try it:
    ./venv/bin/python step4_clean.py "Tampa, FL"

Reads the cached answer from Step 3, tidies it, removes duplicates, gives
every business a ZIP code, and saves everything into businesses.db.

To browse the result later:
    ./venv/bin/python show_businesses.py "Tampa, FL"
"""

import collections
import sys

from areas import areas_for_city, city_box
from businesses import fetch_osm
from clean import clean_city
from zipcodes import parse_place


def main():
    if len(sys.argv) < 2:
        print('Give me a city. Example:  python step4_clean.py "Tampa, FL"')
        sys.exit(1)

    city, state = parse_place(" ".join(sys.argv[1:]))
    areas = areas_for_city(city, state)
    if not areas:
        print(f"No real ZIP codes for '{city}, {state}'.")
        sys.exit(1)

    print(f"\nFetching + cleaning businesses for {city}, {state}...\n")
    raw = fetch_osm(city_box(areas))
    before = len(raw.get("elements", []))
    records = clean_city(city, state, raw)

    dropped_dupes = before - len(records)
    in_city = sum(r["in_city"] for r in records)
    closed = sum(1 for r in records if r["lifecycle"])
    tagged_zip = sum(1 for r in records if r["zip_source"] == "osm_tag")

    print(f"\nRaw map items:        {before:,}")
    print(f"Duplicates merged:    {dropped_dupes:,}")
    print(f"Clean businesses:     {len(records):,}")
    print(f"  in a {city} ZIP:    {in_city:,}  "
          f"(rest sit just over the city line)")
    print(f"  ZIP from OSM tag:   {tagged_zip:,}  "
          f"(the other {len(records) - tagged_zip:,} got the nearest ZIP)")
    print(f"  OSM says closed:    {closed:,}  (lifecycle tag like disused:shop)")

    print("\nBy category group:")
    groups = collections.Counter(r["category_group"] for r in records)
    for g, n in groups.most_common():
        print(f"  {n:>5}  {g}")

    print("\nA few examples (inside the city):")
    for r in [r for r in records if r["in_city"]][:8]:
        addr = f"{r['housenumber']} {r['street']}".strip() or "(no street)"
        print(f"  [{r['zip']}] {r['name'] or '(unnamed)'} - {r['category']} "
              f"- {addr} - {r['phone'] or 'no phone'}")

    print("\nSaved to businesses.db. Next: Step 5 tags each one active/closed.")


if __name__ == "__main__":
    main()
