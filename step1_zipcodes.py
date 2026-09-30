"""
STEP 1: type a city, get back every ZIP code in it.

Try it:
    ./venv/bin/python step1_zipcodes.py "Tampa, FL"
    ./venv/bin/python step1_zipcodes.py "Saint Petersburg, FL"

If you leave off the state you might get matches from several states, so
adding the 2-letter state is a good habit.
"""

import sys

from zipcodes import parse_place, zips_for_city


def main():
    if len(sys.argv) < 2:
        print('Give me a city. Example:  python step1_zipcodes.py "Tampa, FL"')
        sys.exit(1)

    place = " ".join(sys.argv[1:])
    city, state = parse_place(place)

    rows = zips_for_city(city, state)

    if not rows:
        where = f"{city}, {state}" if state else city
        print(f"Found no ZIP codes for '{where}'. Check the spelling?")
        sys.exit(1)

    where = f"{city}, {state}" if state else city
    print(f"\n{where} has {len(rows)} ZIP code(s):\n")
    for r in rows:
        print(f"  {r['zip']}   {r['county'] or '?'} County   "
              f"({r['lat']:.3f}, {r['lon']:.3f})")

    print(f"\nJust the numbers: {', '.join(r['zip'] for r in rows)}")


if __name__ == "__main__":
    main()
