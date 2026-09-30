"""
STEP 3: pull every business in a city from OpenStreetMap.

Try it:
    ./venv/bin/python step3_fetch.py "Tampa, FL"

The first run talks to OpenStreetMap's free server and saves the answer under
cache/. Run it again and it's instant (reads the saved file).

This step just FETCHES and counts. Step 4 cleans the mess into a real table.
"""

import collections
import sys

from areas import areas_for_city, city_box
from businesses import fetch_osm
from zipcodes import parse_place


def main():
    if len(sys.argv) < 2:
        print('Give me a city. Example:  python step3_fetch.py "Tampa, FL"')
        sys.exit(1)

    city, state = parse_place(" ".join(sys.argv[1:]))
    areas = areas_for_city(city, state)
    if not areas:
        print(f"No real ZIP codes for '{city}, {state}'. Run step 2 first.")
        sys.exit(1)

    box = city_box(areas)
    where = f"{city}, {state}" if state else city
    print(f"\nFetching businesses across {where} "
          f"({len(areas)} ZIPs, one big box)...\n")

    data = fetch_osm(box)
    elements = data.get("elements", [])

    # A quick look at what came back, grouped by the main tag.
    kinds = collections.Counter()
    named = 0
    for el in elements:
        tags = el.get("tags", {})
        if tags.get("name"):
            named += 1
        for key in ("shop", "office", "craft", "amenity", "tourism",
                    "leisure", "healthcare"):
            if key in tags:
                kinds[f"{key}={tags[key]}"] += 1
                break

    print(f"\n{len(elements):,} businesses found "
          f"({named:,} have a name, {len(elements) - named:,} don't).\n")
    print("Top 20 kinds:")
    for label, count in kinds.most_common(20):
        print(f"  {count:>5}  {label}")

    print(f"\n...{len(kinds)} kinds total. Next: step 4 turns this into a table.")


if __name__ == "__main__":
    main()
