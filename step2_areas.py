"""
STEP 2: turn a city into a list of real ZIP codes, each with a map box.

Try it:
    ./venv/bin/python step2_areas.py "Tampa, FL"

Compare the count here to Step 1 - the fake "PO Box only" ZIPs are gone.
"""

import sys

from areas import areas_for_city, city_box
from zipcodes import parse_place


def main():
    if len(sys.argv) < 2:
        print('Give me a city. Example:  python step2_areas.py "Tampa, FL"')
        sys.exit(1)

    city, state = parse_place(" ".join(sys.argv[1:]))
    areas = areas_for_city(city, state)

    if not areas:
        print(f"No real (non-PO-box) ZIP codes found for '{city}, {state}'.")
        sys.exit(1)

    where = f"{city}, {state}" if state else city
    print(f"\n{where}: {len(areas)} real ZIP code(s) to search\n")
    print(f"  {'ZIP':<7} {'land':>8} {'radius':>8}   box (S, W, N, E)")
    print(f"  {'-'*7} {'-'*8} {'-'*8}   {'-'*34}")
    for a in areas:
        b = a["box"]
        land = f"{a['land_sqmi']:.1f}mi2" if a["land_sqmi"] else "?"
        print(f"  {a['zip']:<7} {land:>8} {a['radius_mi']:>5} mi   "
              f"{b['south']:.3f}, {b['west']:.3f}, {b['north']:.3f}, {b['east']:.3f}")

    big = city_box(areas)
    print(f"\nWhole-city box: S {big['south']:.3f}  W {big['west']:.3f}  "
          f"N {big['north']:.3f}  E {big['east']:.3f}")
    print("Paste that into https://www.openstreetmap.org to eyeball it.")


if __name__ == "__main__":
    main()
