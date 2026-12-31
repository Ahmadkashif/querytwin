"""Measure querytwin on public query pairs. Usage: study.py dev|test

Set A: 322 pairs of a hand-written query and a program's guess (Test Suite SQL Eval, queries from Spider).
Set B: Apache Calcite rewrites, a query and its rewrite, which should always agree.
"""
import hashlib
import json
import re
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import plans
from querytwin.clues import tokens
from querytwin.layout import LayoutError
from querytwin.search import Found, Pair, QueryError, TooSlow

ROOT = Path(__file__).parent.parent
DEV_DATABASES = {"pets_1", "flight_2"}
WAYS = {
    "one plain database": (dict(use_clues=False, obey=False, settle=False), 2),
    "400 plain databases": (dict(use_clues=False, obey=False, settle=False), 400),
    "400 with the queries' values": (dict(use_clues=True, obey=False, settle=False), 400),
    "400 that obey the layout, no values": (dict(use_clues=False), 400),
    "querytwin": ({}, 400),
}


def spider_layout(s):
    kinds = {"number": "int", "time": "text", "boolean": "boolean"}
    cols, keys = [[] for _ in s["table_names_original"]], set(s["primary_keys"])
    where = {}
    for i, ((t, n), k) in enumerate(zip(s["column_names_original"], s["column_types"])):
        if t >= 0:
            where[i] = (t, n)
            cols[t].append(f'"{n}" {kinds.get(k, "text")}' + (" primary key not null" if i in keys else ""))
    for a, b in s["foreign_keys"]:
        if b in keys:
            cols[where[a][0]].append(f'foreign key ("{where[a][1]}") references "{s["table_names_original"][where[b][0]]}"("{where[b][1]}")')
    return ";\n".join(f'create table "{n}"({", ".join(c)})' for n, c in zip(s["table_names_original"], cols)) + ";"


def words(q):
    return [t.lower() if k != "text" else t for k, t in tokens(q)]


def with_gold_values(gold, guess):
    """The guess with the values of the hand-written query put in, when both use the same number of values."""
    pat = re.compile(r"'[^']*'|\"[^\"]*\"|(?<![\w.])\d+(?:\.\d+)?(?![\w.])")
    a, b = pat.findall(gold), pat.findall(guess)
    if len(a) != len(b):
        return None
    it = iter(a)
    return pat.sub(lambda _: next(it), guess)


def load(half):
    z = zipfile.ZipFile(ROOT / "data/tsuite.zip")
    get = lambda n: z.read(f"test-suite-sql-eval-master/{n}").decode()
    layouts = {d["db_id"]: spider_layout(d) for d in json.loads(get("tables.json"))}
    gold = [x.split("\t") for x in get("evaluation_examples/gold.txt").splitlines() if x.strip()]
    guess = [x.split("\t")[0] for x in get("evaluation_examples/predict.txt").splitlines() if x.strip()]
    a, seen = [], set()
    for (q, name), g in zip(gold, guess):
        name = name.strip()
        if (name in DEV_DATABASES) != (half == "dev"):
            continue
        for kind, other in (("as guessed", g), ("same values", with_gold_values(q, g))):
            if other and words(q) != words(other) and (name, q, other) not in seen:
                seen.add((name, q, other))
                a.append((kind, name, layouts[name], q, other))
    b, skipped = [], Counter()
    for name, q, other in plans.pairs(ROOT / "data/RelOptRulesTest.xml"):
        if (int(hashlib.sha256(name.encode()).hexdigest(), 16) % 2 == 0) != (half == "dev"):
            continue
        if q is None:
            skipped["plan step not covered"] += 1
        else:
            b.append(("rewrite", name, plans.LAYOUT, q, other))
    return a, b, skipped


def run(job):
    kind, name, script, q, other = job
    out = {"kind": kind, "name": name, "queries": [q, other]}
    for way, (options, tries) in WAYS.items():
        t = time.perf_counter()
        try:
            got = Pair(script, q, other, **options).search(tries=tries, seconds=8, shrink=way == "querytwin")
        except (QueryError, LayoutError, TooSlow) as e:
            return out | {"error": str(e)}
        out[way] = isinstance(got, Found)
        if way == "querytwin":
            out["seconds"] = round(time.perf_counter() - t, 3)
            out["how"] = got.kind if out[way] else f"unsettled {got.unsettled} of {got.tried}"
            if out[way]:
                out["rows"] = sum(map(len, got.rows.values()))
                out["example"] = {k: v for k, v in got.rows.items() if v}
                out["answers"] = [got.first[:5], got.second[:5]]
    return out


def main(half):
    a, b, skipped = load(half)
    with ProcessPoolExecutor(4) as pool:
        done = list(pool.map(run, a + b, chunksize=4))
    (ROOT / f"data/{half}-detail.json").write_text(json.dumps(done, indent=1))
    summary = {"half": half}
    for kind in ("as guessed", "same values", "rewrite"):
        rows = [d for d in done if d["kind"] == kind]
        ran = [d for d in rows if "error" not in d]
        hits = [d for d in ran if d["querytwin"]]
        summary[kind] = {
            "pairs": len(rows), "ran": len(ran),
            "difference shown": {w: sum(d[w] for d in ran) for w in WAYS},
            "difference shown, same number of columns": {w: sum(d[w] for d in ran if "columns" not in d["how"]) for w in WAYS},
            "ran, same number of columns": sum("columns" not in d["how"] for d in ran),
            "shown by any way": sum(any(d[w] for w in WAYS) for d in ran),
            "median rows in example": sorted(d["rows"] for d in hits)[len(hits) // 2] if hits else None,
            "largest example": max((d["rows"] for d in hits), default=None),
            "median seconds": sorted(d["seconds"] for d in ran)[len(ran) // 2] if ran else None,
        }
    summary["rewrite"]["left out"] = dict(skipped)
    (ROOT / f"study/{half}.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
