"""
STEP 5: label every business likely active / unknown / likely closed.

Try it:
    ./venv/bin/python step5_status.py "Tampa, FL"
    ./venv/bin/python step5_status.py "Tampa, FL" --no-web   (skip website checks)

Reads businesses.db (from Step 4), checks websites, weighs the clues, and
writes a status + a one-line reason back into the database.

    ./venv/bin/python show_businesses.py "Tampa, FL" --group "Finance"
"""

import collections
import sqlite3
import sys

from clean import DB_PATH
from status import ACTIVE, CLOSED, UNKNOWN, assess_city
from zipcodes import parse_place


def main():
    if len(sys.argv) < 2:
        print('Give me a city. Example:  python step5_status.py "Tampa, FL"')
        sys.exit(1)

    check_web = "--no-web" not in sys.argv
    args = [a for a in sys.argv[1:] if a != "--no-web"]
    city, state = parse_place(args[0])

    print(f"\nAssessing {city}, {state}"
          f"{'' if check_web else ' (skipping website checks)'}...\n")
    updates = assess_city(city, state, check_web=check_web)

    counts = collections.Counter(label for label, _, _ in updates)
    total = len(updates)
    print(f"\n{total:,} businesses:")
    for label in (ACTIVE, UNKNOWN, CLOSED):
        n = counts[label]
        print(f"  {label:15}  {n:>5}  ({n / total:5.1%})")

    db = sqlite3.connect(DB_PATH)
    info = {row[0]: row[1:] for row in db.execute(
        "SELECT id, name, category, zip FROM businesses WHERE city = ? AND state = ?",
        (city, state))}
    db.close()

    print("\nExamples of 'likely closed':")
    for label, why, _id in [u for u in updates if u[0] == CLOSED][:10]:
        name, cat, z = info[_id]
        print(f"  [{z}] {name or '(unnamed)'} ({cat}) - {why}")

    print("\nSaved. Next: Step 6 wraps steps 1-5 into one command + a CSV.")


if __name__ == "__main__":
    main()
