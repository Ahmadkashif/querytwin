"""Run the example pairs and write one self-contained page."""
import json
import time
from html import escape
from importlib.resources import files
from pathlib import Path

from .clues import TOKEN
from .search import Found, Pair

CSS = """
:root{--ink:#1d2433;--paper:#f4f1ea;--a:#c2410c;--b:#0f6b6b;--line:#d9d2c3;--card:#fffdf8}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 Georgia,'Times New Roman',serif}
main{max-width:1000px;margin:0 auto;padding:44px 20px 60px}h1{font-size:clamp(28px,5vw,44px);line-height:1.12;margin:0 0 12px;letter-spacing:-.01em;font-weight:600;max-width:19em}
.lead{max-width:40em;margin:0 0 36px;font-size:18px}h2{font-size:24px;margin:0 0 14px;font-weight:600}
article{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:22px;margin:0 0 26px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}.two>div{min-width:0}
pre{margin:0;padding:12px 14px;font:13px/1.55 ui-monospace,Menlo,Consolas,monospace;overflow-x:auto;border-left:4px solid;background:#f8f4ea}
.a pre{border-color:var(--a)}.b pre{border-color:var(--b)}
.who{font:600 13px/1.4 system-ui,sans-serif;margin:0 0 6px}.a .who{color:var(--a)}.b .who{color:var(--b)}
.mid{margin:18px 0;padding:14px 0 4px;border-top:1px dashed #b9af9b;border-bottom:1px dashed #b9af9b;display:flex;flex-wrap:wrap;gap:10px 28px}
.mid>p{width:100%;margin:0;font:600 13px/1.4 system-ui,sans-serif}.wrap{overflow-x:auto;max-width:100%;padding-bottom:10px}
table{border-collapse:collapse;font:13px/1.4 ui-monospace,Menlo,Consolas,monospace}caption{text-align:left;font-weight:700;padding-bottom:3px}
th,td{text-align:left;padding:3px 12px 3px 0;border-bottom:1px solid var(--line);white-space:nowrap}th{color:#6a6455;font-weight:400}
.nul{color:#8a8372;font-style:italic}.odd td{font-weight:700}.a .odd td{color:var(--a)}.b .odd td{color:var(--b)}
.why{margin:16px 0 0;max-width:44em}.same{margin:18px 0 0;font-weight:600}
.bars{font:14px/1.4 system-ui,sans-serif;margin:0}.bars div{display:grid;grid-template-columns:15em 1fr 6em;gap:12px;align-items:center;margin:0 0 8px}
.bars i{display:block;height:16px;background:#b9af9b}.bars .us i{background:var(--b)}.bars .us{font-weight:700}
small{color:#5d5849;font-size:14px}h3{font-size:18px;margin:22px 0 10px}
@media(max-width:640px){.two{grid-template-columns:1fr}article{padding:16px}.bars div{grid-template-columns:1fr 5em}.bars span{grid-column:1/-1;margin-bottom:-8px}main{padding-top:28px}}
"""


def cell(v):
    return '<span class="nul">NULL</span>' if v is None else escape(str(v)) or "''"


def table(names, rows, caption="", other=None):
    left = list(other) if other is not None else None
    body = ""
    for r in rows:
        odd = ""
        if left is not None:
            if r in left:
                left.remove(r)
            else:
                odd = ' class="odd"'
        body += f"<tr{odd}>" + "".join(f"<td>{cell(v)}</td>" for v in r) + "</tr>"
    cap = f"<caption>{escape(caption)}</caption>" if caption else ""
    head = "".join(f"<th>{escape(n)}</th>" for n in names)
    return f'<div class="wrap"><table>{cap}<tr>{head}</tr>{body or f"<tr><td class=nul colspan={len(names)}>no rows</td></tr>"}</table></div>'


def side(cls, word, sql, answer=""):
    query = f"<pre>{escape(sql)}</pre>" if sql else ""
    return f'<div class="{cls}"><p class="who">{word}</p>{query}{answer}</div>'


def block(case, pair, got):
    out = f"<article><h2>{escape(case['title'])}</h2>" + '<div class="two">' + side("a", "First query", case["first"]) + side("b", "Second query", case["second"]) + "</div>"
    if isinstance(got, Found):
        n = sum(map(len, got.rows.values()))
        out += f'<div class="mid"><p>The smallest example found: {n} row{"" if n == 1 else "s"}</p>'
        out += "".join(table([c.name for c in t.columns], got.rows[t.name], t.name) for t in pair.tables if got.rows[t.name]) + "</div>"
        out += '<div class="two">' + side("a", "First answer", "", table(got.names[0], got.first, other=got.second)) + side("b", "Second answer", "", table(got.names[1], got.second, other=got.first)) + "</div>"
    else:
        out += f'<p class="same">No difference found in {got.tried} small databases.</p>'
    return out + f'<p class="why">{escape(case["why"])}</p></article>'


def bars(rows, total):
    return '<div class="bars">' + "".join(f'<div{" class=us" if us else ""}><span>{escape(n)}</span><i style="width:{max(v / total * 100, .4):.1f}%"></i><b>{v} of {total}</b></div>' for n, v, us in rows) + "</div>"


def run(out: Path):
    data = files("querytwin") / "data"
    start, blocks = time.perf_counter(), ""
    for case in json.loads((data / "cases.json").read_text()):
        pair = Pair((data / case["layout"]).read_text(), case["first"], case["second"])
        got = pair.search()
        found = isinstance(got, Found)
        rows = sum(map(len, got.rows.values())) if found else 0
        print(f"{'DIFFERENT' if found else 'no difference found':<20} {case['title']}" + (f" ({rows} row{'' if rows == 1 else 's'})" if found else f" ({got.tried} databases)"))
        blocks += block(case, pair, got)
    res = json.loads((data / "results.json").read_text())
    names = {"one plain database": "One random database", "400 plain databases": "400 random databases", "400 with the queries' values": "400 with the queries' values", "querytwin": "querytwin"}
    g, w = res["same values"], res["rewrite"]
    find, false = g["difference shown, same number of columns"], w["difference shown"]
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>querytwin</title><style>{CSS}</style><main>
<h1>Two queries look alike. Here is the row that tells them apart.</h1>
<p class="lead">querytwin fills small databases with awkward values, asks both queries, and cuts the first disagreement down to a few rows you can check by eye.</p>
{blocks}
<article><h2>How well it works on real query pairs</h2>
<h3>Different pairs where a difference was shown</h3>{bars([(names[k], find[k], k == "querytwin") for k in names], g["ran, same number of columns"])}
<h3>Pairs that should agree, wrongly called different</h3>{bars([(names[k], false[k], k == "querytwin") for k in names], w["ran"])}
<p><small>First chart: hand-written queries against a program's guesses with the same values put in, from Spider and Test Suite SQL Eval, on two databases kept aside. Pairs with a different number of columns are left out, because those are easy. Second chart: queries and their rewrites from Apache Calcite's own tests, the half kept aside. The shop examples above are made up. The rewrite example is from Calcite's test testFullJoinToLeftAndRightJoin, cut to three columns.</small></p></article></main></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    print(f"\nwrote {out} in {time.perf_counter() - start:.1f} s")
    return 0
