"""
THE WHOLE THING in one command.

    ./venv/bin/python run.py "Tampa, FL"
    ./venv/bin/python run.py "Tampa, FL" --no-web     (skip website checks, fast)

Runs steps 1-5 and writes  output/<city>_<state>.csv.
(The actual work lives in pipeline.py, shared with the web app.)
"""

import sys

from pipeline import build_city


def main():
    args = sys.argv[1:]
    if not args:
        print('Give me a city. Example:  python run.py "Tampa, FL"')
        sys.exit(1)

    check_web = "--no-web" not in args
    place = next(a for a in args if not a.startswith("--"))

    def show(msg, frac):
        bar = "" if frac is None else f" [{frac:5.0%}]"
        print(f"  {msg}{bar}")

    print(f"\n=== Business Finder: {place} ===\n")
    try:
        result = build_city(place, check_web=check_web, progress=show)
    except ValueError as e:
        print(f"\n{e}")
        sys.exit(1)

    print(f"\nDone. {result['total']:,} businesses -> {result['csv']}")
    for label in ("likely active", "unknown", "likely closed"):
        print(f"  {label:15} {result['counts'].get(label, 0):>6}")


if __name__ == "__main__":
    main()
