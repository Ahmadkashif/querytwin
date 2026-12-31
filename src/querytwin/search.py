"""Make small databases, run both queries, and cut down the first one that tells them apart."""
import random
import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass

from . import layout
from .clues import clues, near, ordered

START = {
    "int": [0, 1, 2, 3, 10],
    "real": [0, 1, 2, 0.5, 2.5],
    "text": ["a", "b", "c", "d", ""],
    "date": ["2024-01-01", "2024-01-02", "2024-02-29", "2023-12-31"],
    "time": ["2024-01-01 00:00:00", "2024-01-01 12:00:00", "2024-01-02 00:00:00"],
    "bool": [0, 1],
}
READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
MAX_ROWS = 50_000
SHUFFLES = 14  # how often a difference is asked again with the rows lying in another order


class QueryError(ValueError):
    pass


class TooSlow(Exception):
    pass


@dataclass
class Found:
    rows: dict  # table name -> list of rows
    first: list
    second: list
    names: tuple  # column names of each answer
    kind: str
    tried: int


@dataclass
class NotFound:
    tried: int
    unsettled: int  # databases where a query's own answer depended on row order
    failed: int = 0


def tidy(rows):
    """Rows with rounding noise removed, so 0.1+0.2 equals 0.3 and 1 equals 1.0."""
    def one(v):
        if isinstance(v, float):
            v = float(f"{v:.9g}")
            return int(v) if v.is_integer() and abs(v) < 1e15 else v
        return v
    return [tuple(one(v) for v in r) for r in rows]


class Pair:
    """Two queries over one layout."""

    def __init__(self, script, first, second, *, use_clues=True, obey=True, settle=True, step_seconds=1.0):
        self.db = layout.connect(script)
        self.tables = layout.read(self.db)
        self.sql = [first.strip().rstrip(";"), second.strip().rstrip(";")]
        self.obey, self.settle, self.step = obey, settle, step_seconds
        self.in_order = all(ordered(q) for q in self.sql)
        self.names = [None, None]
        if not obey:  # used only by the study: the same tables without their rules
            self.db = sqlite3.connect(":memory:", isolation_level=None)
            for t in self.tables:
                self.db.execute(f"create table {layout.quote(t.name)}({', '.join(layout.quote(c.name) + ' ' + DECLARE[c.kind] for c in t.columns)})")
        self.db.execute("pragma foreign_keys=off")
        self.turned = layout.mirror(self.db, self.tables)
        self.by_name, self.loose, self.sizes = {}, {"number": [], "text": []}, []
        if use_clues:
            every = {c.name for t in self.tables for c in t.columns}
            for q in self.sql:
                found, sizes = clues(q, every)
                self.sizes += sizes
                for owner, value in found:
                    for v in near(value):
                        if owner:
                            self.by_name.setdefault(owner, []).append(v)
                        self.loose["text" if isinstance(v, str) else "number"].append(v)
        self.db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READS else sqlite3.SQLITE_DENY)
        try:
            for i in (0, 1):
                self.names[i] = self.look(i)[1]
        finally:
            self.db.set_authorizer(None)

    def look(self, i, db=None):
        """Run one query on what is in the database now."""
        db = db or self.db
        end = time.monotonic() + self.step
        db.set_progress_handler(lambda: time.monotonic() > end, 20_000)
        which = ("first", "second")[i]
        try:
            cur = db.execute(self.sql[i])
            if cur.description is None:
                raise QueryError(f"the {which} query does not return rows")
            rows = cur.fetchmany(MAX_ROWS)
            return tidy(rows), [d[0] for d in cur.description]
        except (sqlite3.OperationalError, sqlite3.IntegrityError) as e:
            if "interrupted" in str(e):
                raise TooSlow(f"the {which} query was stopped after {self.step:g} seconds") from None
            raise QueryError(f"the {which} query failed: {e}") from None
        except sqlite3.Warning as e:
            raise QueryError(f"the {which} query failed: {e}") from None
        except sqlite3.DatabaseError as e:
            why = "it does something other than read" if "not authorized" in str(e) or "prohibited" in str(e) else e
            raise QueryError(f"the {which} query was refused: {why}") from None
        finally:
            db.set_progress_handler(None, 0)

    # filling the database

    def fill(self, rows):
        """Put these rows in. False if they break a rule of the layout."""
        db = self.db
        for t in self.tables:
            db.execute(f"delete from {layout.quote(t.name)}")
        try:
            for t in self.tables:
                if rows.get(t.name):
                    db.executemany(f"insert into {layout.quote(t.name)} values({','.join('?' * len(t.columns))})", rows[t.name])
        except sqlite3.IntegrityError:
            return False
        return not self.obey or not db.execute("pragma foreign_key_check").fetchone()

    def values(self, r, col, shared):
        """The few values this column may take in this database."""
        pool = list(START[col.kind])
        mine = [v for v in self.by_name.get(col.name.lower(), []) if fits(v, col.kind)]
        other = [v for v in self.loose["text" if col.kind in ("text", "date", "time") else "number"] if fits(v, col.kind)]
        few = r.choice((1, 2, 2, 3, 5))
        if shared and r.random() < 0.6 and shared.get(col.kind):
            pick = list(shared[col.kind])
        else:
            pick = r.sample(pool, min(few, len(pool)))
        if mine and r.random() < 0.9:
            pick = r.sample(mine, min(few, len(mine))) + pick[: r.randrange(2)]
        elif other and r.random() < 0.3:
            pick.append(r.choice(other))
        return pick

    def invent(self, r):
        """One random small database that obeys the layout."""
        shared = {k: r.sample(v, min(2, len(v))) for k, v in START.items()}
        nulls = r.choice((0, 0, 0.15, 0.4))
        want = {}
        rows, keep = {t.name: [] for t in self.tables}, {}
        big = r.choice(self.sizes) + r.choice((0, 1, 2)) if self.sizes and r.random() < 0.3 else None
        for t in self.tables:
            n = big if big and r.random() < 0.7 else r.choice((0, 1, 1, 2, 2, 3, 4, 6))
            cols = [self.values(r, c, shared) for c in t.columns]
            made, lean = [], r.random() < 0.4  # lean: every row links to the same parent
            for k in range(n):
                row = [None if not c.required and r.random() < nulls else r.choice(cols[i]) for i, c in enumerate(t.columns)]
                for own, parent, theirs in t.links if self.obey else ():
                    pool = made if parent == t.name.lower() else keep.get(parent, [])
                    if pool and (lean or r.random() < 0.9):
                        got = pool[0] if lean else r.choice(pool)
                        for a, b in zip(own, theirs):
                            row[a] = got[b]
                    else:
                        for a in own:
                            row[a] = None
                if self.obey:
                    row = self.settle_row(r, t, row)
                    if row is None:
                        continue
                else:
                    self.put(t, row)
                made.append(row)
            rows[t.name] = keep[t.name.lower()] = made
        return rows

    def put(self, t, row):
        self.db.execute(f"insert into {layout.quote(t.name)} values({','.join('?' * len(row))})", row)

    def settle_row(self, r, t, row):
        """Insert the row, trying again with fresh numbers where a key is already taken."""
        linked = {a for own, _, _ in t.links for a in own}
        for go in range(4):
            try:
                self.put(t, row)
                return row
            except sqlite3.IntegrityError:
                row = list(row)
                for i, c in enumerate(t.columns):
                    if i in linked or not c.required and r.random() < 0.5:
                        continue
                    if c.required or go > 1:
                        row[i] = r.randrange(1, 100) if c.kind in ("int", "real") else r.choice("abcdefgh") + r.choice("abcdefgh") if c.kind == "text" else r.choice(START[c.kind])
            except sqlite3.OperationalError:  # WITHOUT ROWID and the like
                return None
        return None

    # comparing

    def differ(self):
        """None if this database does not tell the queries apart, else (kind, first, second)."""
        a, b = self.look(0)[0], self.look(1)[0]
        if len(self.names[0]) != len(self.names[1]):
            return "a different number of columns", a, b
        bag = Counter(a) != Counter(b)
        if not bag and not (self.in_order and a != b):
            return None
        if self.settle and not all(self.steady(a, b, bag, step) for step in range(SHUFFLES)):
            return "unsettled", a, b
        if not bag:
            return "the same rows in a different order", a, b
        return ("the same rows, but a different number of copies" if set(a) == set(b) else "different rows"), a, b

    def steady(self, a, b, bag, step):
        """Ask again with the rows lying in another order. A real difference does not depend on that."""
        db = self.turned
        if step < SHUFFLES - 1:
            mix = random.Random(step)
            for t in self.tables:
                # first as SQLite keeps them but turned around, then shuffled
                lying = self.db.execute(f"select * from {layout.quote(t.name)}").fetchall()[::-1]
                if step:
                    mix.shuffle(lying)
                db.execute(f"delete from {layout.quote(t.name)}")
                if lying:
                    db.executemany(f"insert into {layout.quote(t.name)} values({','.join('?' * len(t.columns))})", lying)
        else:
            db = self.db
            db.execute("pragma reverse_unordered_selects=on")
        try:
            a2, b2 = self.look(0, db)[0], self.look(1, db)[0]
        finally:
            db.execute("pragma reverse_unordered_selects=off")
        return (Counter(a) == Counter(a2) and Counter(b) == Counter(b2)) if bag else (a == a2 and b == b2)

    def holds(self, rows):
        """Does this exact database tell the queries apart?"""
        if not self.fill(rows):
            return None
        try:
            got = self.differ()
        except (QueryError, TooSlow):
            return None
        return got if got and got[0] != "unsettled" else None

    def search(self, tries=400, seconds=10.0, seed=1, shrink=True):
        r, end = random.Random(seed), time.monotonic() + seconds
        unsettled = failed = done = 0
        for n in range(tries):
            if time.monotonic() > end:
                break
            done += 1
            self.fill({})
            if n == 0:
                rows = {t.name: [] for t in self.tables}
            else:
                rows = self.invent(r)
                if self.obey and self.db.execute("pragma foreign_key_check").fetchone():
                    continue
            try:
                got = self.differ()
            except (QueryError, TooSlow):
                failed += 1
                continue
            if got and got[0] == "unsettled":
                unsettled += 1
            elif got:
                if shrink:
                    rows = self.shrink(rows)
                    got = self.holds(rows) or got
                return Found(rows, got[1], got[2], tuple(self.names), got[0], done)
        return NotFound(done, unsettled, failed)

    def shrink(self, rows):
        """Drop rows, then make values plainer, as long as the answers still differ."""
        end = time.monotonic() + 5
        changed = True
        while changed and time.monotonic() < end:
            changed = False
            for size in (16, 8, 4, 2, 1):
                for t in reversed(self.tables):
                    i = 0
                    while i < len(rows[t.name]):
                        less = {**rows, t.name: rows[t.name][:i] + rows[t.name][i + size:]}
                        if self.holds(less):
                            rows, changed = less, True
                        else:
                            i += size
        for t in self.tables:
            for i in range(len(rows[t.name])):
                for c, col in enumerate(t.columns):
                    old = rows[t.name][i][c]
                    for new in (START[col.kind][0], START[col.kind][1]):
                        if old == new and type(old) is type(new):
                            break
                        if time.monotonic() > end:
                            return rows
                        row = list(rows[t.name][i])
                        row[c] = new
                        plain = {**rows, t.name: rows[t.name][:i] + [row] + rows[t.name][i + 1:]}
                        if self.holds(plain):
                            rows = plain
                            break
        return rows


DECLARE = {"int": "INTEGER", "real": "REAL", "text": "TEXT", "date": "DATE", "time": "TIMESTAMP", "bool": "BOOLEAN"}


def fits(value, kind):
    if isinstance(value, str):
        if kind in ("date", "time"):
            return bool(re.match(r"\d{4}-\d\d", value))
        return kind == "text"
    return kind in ("int", "real") and (kind == "real" or isinstance(value, int)) or kind == "bool" and value in (0, 1)
