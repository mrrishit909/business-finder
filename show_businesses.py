"""
Browse what's in businesses.db.

    ./venv/bin/python show_businesses.py "Tampa, FL"
    ./venv/bin/python show_businesses.py "Tampa, FL" 33602
    ./venv/bin/python show_businesses.py "Tampa, FL" --group "Food & Drink"
"""

import sqlite3
import sys

from clean import DB_PATH
from zipcodes import parse_place


def main():
    if len(sys.argv) < 2:
        print('Usage: python show_businesses.py "Tampa, FL" [zip] [--group NAME]')
        sys.exit(1)

    city, state = parse_place(sys.argv[1])
    args = sys.argv[2:]

    where = ["city = ? AND state = ?"]
    params = [city, state]
    if "--group" in args:
        i = args.index("--group")
        where.append("category_group = ?")
        params.append(args[i + 1])
        del args[i:i + 2]
    if args:
        where.append("zip = ?")
        params.append(args[0])

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        f"SELECT * FROM businesses WHERE {' AND '.join(where)} "
        f"ORDER BY zip, category_group, name", params
    ).fetchall()
    db.close()

    if not rows:
        print("Nothing found. Did you run step4_clean.py for this city yet?")
        return

    for r in rows:
        addr = f"{r['housenumber']} {r['street']}".strip() or "(no address)"
        flags = []
        if r["lifecycle"]:
            flags.append(r["lifecycle"].upper())
        if not r["in_city"]:
            flags.append("outside-city")
        if r["status"]:
            flags.append(r["status"])
        tail = f"  [{', '.join(flags)}]" if flags else ""
        print(f"{r['zip']}  {r['name'] or '(unnamed)':40.40}  "
              f"{r['category']:16.16}  {addr:32.32}  "
              f"{r['phone'] or '':16}  {r['website'] or ''}{tail}")

    print(f"\n{len(rows)} businesses.")


if __name__ == "__main__":
    main()
