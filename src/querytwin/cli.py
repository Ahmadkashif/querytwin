"""Command line: querytwin compare, querytwin demo."""
import argparse
import json
import sys
from pathlib import Path

from .layout import LayoutError, quote
from .search import Found, Pair, QueryError, TooSlow


def given(text):
    """A file name or the SQL itself."""
    try:
        p = Path(text)
        if p.is_file():
            return p.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        pass
    if text.lower().endswith(".sql") and " " not in text:
        raise SystemExit(f"querytwin: no such file: {text}")
    return text


def literal(v):
    if v is None:
        return "NULL"
    if isinstance(v, bytes):
        return f"X'{v.hex()}'"
    return "'" + v.replace("'", "''") + "'" if isinstance(v, str) else repr(v)


def grid(names, rows, indent="  "):
    cells = [[str(n) for n in names]] + [["NULL" if v is None else repr(v) if isinstance(v, str) else str(v) for v in r] for r in rows]
    wide = [max(len(r[i]) for r in cells) for i in range(len(names))]
    lines = [indent + "  ".join(c.ljust(w) for c, w in zip(r, wide)).rstrip() for r in cells]
    return "\n".join([lines[0], indent + "  ".join("-" * w for w in wide)] + (lines[1:] or [indent + "(no rows)"]))


def as_sql(layout, pair, got):
    """The example as a script that anyone can run in SQLite."""
    out = [layout.strip().rstrip(";") + ";", ""]
    for t in pair.tables:
        for r in got.rows[t.name]:
            out.append(f"INSERT INTO {quote(t.name)} VALUES ({', '.join(map(literal, r))});")
    return "\n".join(out + ["", "-- first query", pair.sql[0] + ";", "", "-- second query", pair.sql[1] + ";", ""])


def show(pair, got):
    if not isinstance(got, Found):
        lines = [f"NO DIFFERENCE FOUND in {got.tried} small databases. This does not prove that the queries are the same."]
        if got.unsettled:
            lines.append(f"In {got.unsettled} of them an answer depended on the order the rows happened to be in, so they were not counted.")
        if got.failed:
            lines.append(f"In {got.failed} of them a query failed or ran too long.")
        return "\n".join(lines)
    n = sum(map(len, got.rows.values()))
    out = [f"DIFFERENT: {got.kind}. The example has {n} row{'' if n == 1 else 's'}.", ""]
    for t in pair.tables:
        if got.rows[t.name]:
            out += [t.name, grid([c.name for c in t.columns], got.rows[t.name]), ""]
    empty = [t.name for t in pair.tables if not got.rows[t.name]]
    if empty:
        out += ["empty: " + ", ".join(empty), ""]
    for word, names, rows in (("first", got.names[0], got.first), ("second", got.names[1], got.second)):
        out += [f"{word} answer", grid(names, rows[:20]) + (f"\n  ... {len(rows) - 20} more" if len(rows) > 20 else ""), ""]
    return "\n".join(out).rstrip()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="querytwin", description="Find a tiny database where two SQL queries give different answers.")
    sub = ap.add_subparsers(dest="do", required=True)
    c = sub.add_parser("compare", help="compare two queries")
    c.add_argument("layout", help="file with CREATE TABLE statements")
    c.add_argument("first", help="a query, or a file holding one")
    c.add_argument("second")
    c.add_argument("--tries", type=int, default=400, help="how many small databases to try (400)")
    c.add_argument("--seconds", type=float, default=10, help="stop after this long (10)")
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--sql", metavar="FILE", help="write the example as SQL")
    c.add_argument("--json", action="store_true")
    d = sub.add_parser("demo", help="compare the example queries and write demo/index.html")
    d.add_argument("--out", default="demo/index.html")
    a = ap.parse_args(argv)
    if a.do == "demo":
        from .demo import run
        return run(Path(a.out))
    try:
        layout = given(a.layout)
        pair = Pair(layout, given(a.first), given(a.second))
        got = pair.search(a.tries, a.seconds, a.seed)
    except (LayoutError, QueryError, TooSlow) as e:
        print(f"querytwin: {e}", file=sys.stderr)
        return 2
    different = isinstance(got, Found)
    if a.sql and different:
        Path(a.sql).write_text(as_sql(layout, pair, got))
    print(json.dumps({"different": different, **vars(got)}, default=str) if a.json else show(pair, got))
    return int(different)


if __name__ == "__main__":
    sys.exit(main())
