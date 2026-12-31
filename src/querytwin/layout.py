"""Read a table layout by letting SQLite itself parse the CREATE TABLE statements."""
import re
import sqlite3
from dataclasses import dataclass, field


class LayoutError(ValueError):
    pass


@dataclass
class Column:
    name: str
    kind: str  # int, real, text, date, time or bool
    required: bool
    declared: str = ""


@dataclass
class Table:
    name: str
    columns: list[Column]
    links: list[tuple[list[int], str, list[int]]] = field(default_factory=list)  # own columns, parent, its columns


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def kind_of(declared):
    d = (declared or "").upper()
    if "BOOL" in d:
        return "bool"
    if "TIMESTAMP" in d or "DATETIME" in d:
        return "time"
    if "DATE" in d:
        return "date"
    if "INT" in d or "SERIAL" in d:
        return "int"
    if re.search(r"CHAR|TEXT|CLOB|STRING|UUID", d):
        return "text"
    if re.search(r"REAL|FLOA|DOUB|DEC|NUMERIC|NUMBER|MONEY", d):
        return "real"
    return "text"


def connect(script):
    """An empty in-memory database with the layout in place."""
    db = sqlite3.connect(":memory:", isolation_level=None)

    def only_tables(action, first, second, *_):
        if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) or (action == sqlite3.SQLITE_FUNCTION and (second or "").lower() == "load_extension"):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    db.set_authorizer(only_tables)
    # SQLite lists its own book-keeping table in a saved layout, but will not let anyone create it
    script = re.sub(r"(?i)create\s+table\s+[\"'`\[]?sqlite_sequence[\"'`\]]?\s*\([^)]*\)\s*;?", "", script)
    try:
        db.executescript(script)
    except sqlite3.Error as e:
        raise LayoutError(f"could not read the table layout: {e}") from None
    db.set_authorizer(None)
    return db


def mirror(db, tables):
    """The same tables without keys or rules, so rows can lie in any order. Views are kept."""
    other = sqlite3.connect(":memory:", isolation_level=None)
    for t in tables:
        other.execute(f"create table {quote(t.name)}({', '.join(quote(c.name) + ' ' + c.declared for c in t.columns)})")
    for (view,) in db.execute("select sql from sqlite_schema where type='view' order by rowid").fetchall():
        other.execute(view)
    return other


def read(db):
    """The tables of a database, parents before children where possible."""
    tables = {}
    names = [r[0] for r in db.execute("select name from sqlite_schema where type='table' and name not like 'sqlite_%' order by rowid")]
    if not names:
        raise LayoutError("the layout has no CREATE TABLE statement")
    for n in names:
        info = db.execute(f"pragma table_info({quote(n)})").fetchall()
        tables[n.lower()] = Table(n, [Column(r[1], kind_of(r[2]), bool(r[3] or r[5]), r[2] or "") for r in info])
    for n in names:
        t = tables[n.lower()]
        here = {c.name.lower(): i for i, c in enumerate(t.columns)}
        groups = {}
        for r in db.execute(f"pragma foreign_key_list({quote(n)})"):
            groups.setdefault(r[0], []).append(r)
        for rows in groups.values():
            parent = tables.get(rows[0][2].lower())
            if parent is None:
                raise LayoutError(f"{n} points at a table that is not in the layout: {rows[0][2]}")
            there = {c.name.lower(): i for i, c in enumerate(parent.columns)}
            if rows[0][4] is None:
                key = [r[0] for r in sorted(((r[0], r[5]) for r in db.execute(f"pragma table_info({quote(parent.name)})") if r[5]), key=lambda r: r[1])]
            else:
                key = [there[r[4].lower()] for r in rows]
            t.links.append(([here[r[3].lower()] for r in rows], parent.name.lower(), key))
    order, left = [], list(tables)
    while left:
        ready = [n for n in left if all(p == n or p not in left for _, p, _ in tables[n].links)] or left[:1]
        order += ready
        left = [n for n in left if n not in ready]
    return [tables[n] for n in order]
