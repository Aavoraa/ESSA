"""Change the SKU prefix on every item ESSA has issued, and on new ones.

    python deploy\\server\\sku_prefix.py                 # show what would change
    python deploy\\server\\sku_prefix.py --apply         # ESSA- -> TQ-
    python deploy\\server\\sku_prefix.py --from ESSA- --to TQ- --apply

Run by change_sku_prefix.bat, which loads .env and restarts ESSA afterwards.
See backend/app/services/sku_prefix.py for exactly what moves.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HOME, "backend"))


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--from", dest="old", default="ESSA-")
    a.add_argument("--to", dest="new", default="TQ-")
    a.add_argument("--apply", action="store_true")
    a = a.parse_args()

    from app.database import SessionLocal, engine
    from app.services import numbering, sku_prefix

    print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    rows, clashes = sku_prefix.plan(engine, a.old, a.new)
    print(f"\nRenaming {a.old}... to {a.new}...")
    for col, n in rows:
        print(f"  {col:34s} {n:>10,} rows")
    if not any(n for _, n in rows):
        db = SessionLocal()
        try:
            if numbering.spec(db, "sku")["prefix"] != a.new:
                numbering.upsert(db, "sku", prefix=a.new)
                db.commit()
            print(f"\nNothing to rename - already done. Next new SKU: {numbering.peek(db, 'sku')}")
        finally:
            db.close()
        return 2                        # nothing to do: the .bat stops here
    if clashes:
        print(f"\nStopped: codes starting with {a.new} already exist:")
        for col, n in clashes:
            print(f"  {col:34s} {n:>10,} rows")
        return 1
    if not a.apply:
        print("\nNothing changed. Add --apply to rename.")
        return 0

    print("\nRenaming (one transaction, may take a minute) ...")
    for col, n in sku_prefix.rename(engine, a.old, a.new):
        print(f"  {col:34s} {n:>10,} changed")

    # new SKUs: a database with no SKU rule of its own uses the built-in prefix
    db = SessionLocal()
    try:
        if numbering.spec(db, "sku")["prefix"] != a.new:
            numbering.upsert(db, "sku", prefix=a.new)
            db.commit()
        print(f"\nNext new SKU: {numbering.peek(db, 'sku')}")
    finally:
        db.close()
    print("Done. Tags already printed with the old prefix still scan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
