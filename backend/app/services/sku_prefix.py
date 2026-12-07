"""Change the prefix on every SKU this system has issued — ESSA-00001 → TQ-00001.

What moves, in one transaction (all or nothing):

  products.sku                 ESSA-00001        → TQ-00001
  product_units.code           ESSA-00001-003    → TQ-00001-003   (piece codes)
  number_sequences (doc=sku)   prefix ESSA-      → TQ-            (new SKUs)
  shop.products.sku            the shop's copy of each warehouse item
  shop.products.warehouse_qr   E1|1|ESSA-00001|… → E1|1|TQ-00001|…
  shop.stock_movements.reference  warehouse:ESSA-00001 → warehouse:TQ-00001

What does NOT move, on purpose:
  * carton codes (ESSA-B-00001): they are not SKUs;
  * receipts that copy a SKU as it was (audit scans, price changes, stock audit
    lines): a receipt records what was seen at the time.

Tags already printed with ESSA-… keep scanning: barcode_svc.resolve and the
shop's resolve_scan retry an unknown ESSA- code under the new prefix
(see RENAMED_PREFIXES there).

Safe to run twice: the second run finds nothing left to rename.
"""
from sqlalchemy import inspect, text


def _targets(engine):
    """(schema, table, column, kind) present in this database."""
    insp = inspect(engine)
    out = []

    def has(schema, table, column):
        try:
            if not insp.has_table(table, schema=schema):
                return False
            return column in {c["name"] for c in insp.get_columns(table, schema=schema)}
        except Exception:
            return False

    for schema, table, column, kind in (
            (None, "products", "sku", "start"),
            (None, "product_units", "code", "start"),
            ("shop", "products", "sku", "start"),
            ("shop", "products", "warehouse_qr", "qr"),
            ("shop", "stock_movements", "reference", "ref")):
        if has(schema, table, column):
            out.append((schema, table, column, kind))
    return out


def _name(schema, table):
    return f'"{schema}"."{table}"' if schema else f'"{table}"'


def _where_and_set(column, kind, old, new):
    """The rows to change, and the new value, for one column."""
    c = f'"{column}"'
    n = len(old)
    if kind == "start":                 # the value starts with the prefix
        return (f"{c} LIKE :old_like AND {c} NOT LIKE :carton",
                f":new || substr({c}, {n + 1})")
    if kind == "qr":                    # the SKU is the third |-field of the payload
        return (f"{c} LIKE :qr_like",
                f"replace({c}, :qr_old, :qr_new)")
    if kind == "ref":                   # warehouse:<sku>
        return (f"{c} LIKE :ref_like",
                f"replace({c}, :ref_old, :ref_new)")
    raise ValueError(kind)


def _params(old, new):
    if any(ch in old + new for ch in "%_\\'|"):
        raise ValueError("a prefix may not contain % _ \\ ' or |")
    esc = old
    return {"old_like": esc + "%", "carton": esc + "B-%", "new": new,
            "qr_like": "%|" + esc + "%", "qr_old": "|" + old, "qr_new": "|" + new,
            "ref_like": "warehouse:" + esc + "%",
            "ref_old": "warehouse:" + old, "ref_new": "warehouse:" + new}


def plan(engine, old="ESSA-", new="TQ-"):
    """How many rows each column would change, and any clash with the new prefix."""
    p = _params(old, new)
    p["new_like"] = new + "%"
    rows, clashes = [], []
    with engine.connect() as conn:
        for schema, table, column, kind in _targets(engine):
            where, _ = _where_and_set(column, kind, old, new)
            n = conn.execute(text(f"SELECT count(*) FROM {_name(schema, table)} WHERE {where}"), p).scalar()
            rows.append((f"{schema + '.' if schema else ''}{table}.{column}", int(n or 0)))
            if kind == "start":
                taken = conn.execute(text(
                    f'SELECT count(*) FROM {_name(schema, table)} WHERE "{column}" LIKE :new_like'), p).scalar()
                if taken:
                    clashes.append((f"{schema + '.' if schema else ''}{table}.{column}", int(taken)))
    return rows, clashes


def rename(engine, old="ESSA-", new="TQ-"):
    """Rename everything in one transaction. Returns [(column, rows changed)]."""
    if not old or not new or old == new:
        raise ValueError("give two different prefixes")
    _, clashes = plan(engine, old, new)
    if clashes:
        raise RuntimeError("codes starting with %s already exist: %s" % (
            new, ", ".join(f"{c} ({n})" for c, n in clashes)))
    p = _params(old, new)
    done = []
    with engine.begin() as conn:
        for schema, table, column, kind in _targets(engine):
            where, value = _where_and_set(column, kind, old, new)
            r = conn.execute(text(
                f'UPDATE {_name(schema, table)} SET "{column}" = {value} WHERE {where}'), p)
            done.append((f"{schema + '.' if schema else ''}{table}.{column}", r.rowcount))
        # new SKUs: every SKU rule that still says the old prefix
        r = conn.execute(text("UPDATE number_sequences SET prefix = :new "
                              "WHERE doc = 'sku' AND prefix = :old"), {"new": new, "old": old})
        done.append(("number_sequences (SKU prefix)", r.rowcount))
    return done
