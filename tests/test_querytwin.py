import json
import sqlite3
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

import pytest

from querytwin.cli import as_sql, main
from querytwin.clues import clues, near, ordered
from querytwin.layout import LayoutError, connect, read
from querytwin.search import Found, NotFound, Pair, QueryError, TooSlow

SHOP = (files("querytwin") / "data" / "shop.sql").read_text()
T = "create table t(id integer primary key, a int, b text);"


def find(layout, a, b, **k):
    p = Pair(layout, a, b)
    return p, p.search(**k)


def replay(script):
    """Run the written example in a fresh SQLite, with its rules switched on."""
    db = sqlite3.connect(":memory:")
    db.execute("pragma foreign_keys=on")
    head, first, second = script.replace("-- second query", "-- first query").split("-- first query")
    db.executescript(head)
    assert not db.execute("pragma foreign_key_check").fetchall()
    return db.execute(first).fetchall(), db.execute(second).fetchall()


@pytest.mark.parametrize("a,b", [
    ("select id from t where a > 41733", "select id from t where a >= 41733"),
    ("select id from t where b = 'Zebra crossing'", "select id from t where b like 'Zebra crossing%'"),
    ("select count(a) from t", "select count(*) from t"),
    ("select id from t where a = '73519' and b = 'Quito'", "select id from t where 1 = 0"),
    ("select a from t", "select distinct a from t"),
    ("select a from t union select a from t", "select a from t union all select a from t"),
    ("select b from t group by b having count(*) > 11", "select b from t group by b having count(*) > 12"),
    ("select id from t where not (a = 5)", "select id from t where a is not 5"),
    ("select id from t order by id limit 7", "select id from t order by id limit 8"),
    ("select id from t order by id", "select id from t order by id desc"),
    ("select id from t where b between '2025-06-01' and '2025-06-30'", "select id from t where b >= '2025-06-01' and b < '2025-06-30'"),
])
def test_finds_a_difference_that_replays(a, b):
    p, got = find(T, a, b)
    assert isinstance(got, Found)
    x, y = replay(as_sql(T, p, got))
    assert x != y


@pytest.mark.parametrize("a,b", [
    ("select id from t where a in (1, 2)", "select id from t where a = 1 or a = 2"),
    ("select count(*) from t", "select count(id) from t"),
    ("select id from t", "select distinct id from t"),
    ("select sum(a) from t", "select total from (select sum(a) as total from t)"),
])
def test_equal_queries_are_never_called_the_same(a, b, capsys):
    _, got = find(T, a, b, tries=150)
    assert isinstance(got, NotFound) and got.tried == 150
    assert main(["compare", "create table t(id integer primary key, a int, b text)", a, b, "--tries", "50"]) == 0
    said = capsys.readouterr().out
    assert "NO DIFFERENCE FOUND in 50" in said and "does not prove" in said


def test_example_obeys_the_layout():
    # these differ only if an order points at a missing customer, which the layout forbids
    a = "select o.id from orders o where o.customer_id is not null"
    b = "select o.id from orders o join customers c on c.id = o.customer_id"
    assert isinstance(find(SHOP, a, b)[1], NotFound)
    assert isinstance(find(SHOP.replace(" REFERENCES customers(id)", ""), a, b)[1], Found)
    # and these only if a total is negative, or a required name is missing
    assert isinstance(find(SHOP, "select id from orders where total < 0", "select id from orders where 1=0")[1], NotFound)
    assert isinstance(find(SHOP, "select count(name) from customers", "select count(*) from customers")[1], NotFound)


def test_unique_columns_of_a_pair_key():
    layout = "create table m(x int not null, y int not null, z int, primary key(x, y));"
    assert isinstance(find(layout, "select x, y from m", "select distinct x, y from m")[1], NotFound)
    assert isinstance(find(layout, "select x from m", "select distinct x from m")[1], Found)


def test_no_row_of_the_example_can_be_dropped():
    p, got = find(SHOP, "SELECT SUM(o.total) FROM orders o WHERE EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.id)",
                  "SELECT SUM(o.total) FROM orders o JOIN payments p ON p.order_id = o.id")
    assert len(got.rows["payments"]) == 2 and len(got.rows["orders"]) == 1
    for name, rows in got.rows.items():
        for i in range(len(rows)):
            assert p.holds({**got.rows, name: rows[:i] + rows[i + 1:]}) is None


def test_ties_are_not_a_difference():
    # which row comes first is up to the database, so these prove nothing against each other
    _, got = find(T, "select b from t order by a limit 1", "select b from t order by a, -id limit 1")
    assert isinstance(got, NotFound) and got.unsettled > 0
    # same rows, order left open on ties
    assert isinstance(find(T, "select a, b from t order by a", "select a, b from t order by a, b")[1], NotFound)


def test_order_counts_only_when_both_ask_for_it():
    assert find(T, "select id from t order by id", "select id from t order by -id")[1].kind == "the same rows in a different order"
    assert isinstance(find(T, "select id from t order by id desc", "select id from t")[1], NotFound)


@pytest.mark.parametrize("bad", [
    "delete from t", "insert into t values(1,2,'x') returning id", "drop table t", "pragma user_version=5",
    "attach 'stolen.db' as x", "select 1; drop table t", "with x as (select 1) delete from t", "",
])
def test_refuses_anything_but_reading(bad, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(QueryError):
        Pair(T, "select 1", bad)
    assert not list(tmp_path.iterdir())


def test_layout_may_not_touch_files(tmp_path):
    with pytest.raises(LayoutError):
        connect(f"attach '{tmp_path}/x.db' as y; create table y.t(a)")
    assert not list(tmp_path.iterdir())
    with pytest.raises(LayoutError):
        read(connect("select 1"))


def test_endless_query_is_stopped():
    with pytest.raises(TooSlow):
        Pair(T, "select 1", "with recursive n(i) as (select 1 union all select i+1 from n) select count(*) from n", step_seconds=0.2)


def test_saved_layout_and_circular_links_work():
    layout = "CREATE TABLE sqlite_sequence(name,seq);\ncreate table a(id integer primary key, b_id int references b(id)); create table b(id integer primary key, a_id int references a(id));"
    p, got = find(layout, "select a.id from a join b on b.id = a.b_id", "select a.id from a")
    assert isinstance(got, Found)
    x, y = replay(as_sql(layout.split("\n")[1], p, got))
    assert x != y


def test_clues():
    found, sizes = clues("select a from t where a >= -5 and b = 'it''s' -- 99\n and \"b\" <> \"Open\" limit 3", ["a", "b"])
    assert found == [("a", -5), ("b", "it's"), ("b", "Open")] and sizes == [3]
    assert near("2024-02-29") == ["2024-02-29", "2024-02-28", "2024-03-01"]
    assert ordered("select a from t order by a") and not ordered("select * from (select a from t order by a)")


def test_command(tmp_path, capsys):
    (tmp_path / "l.sql").write_text(SHOP)
    (tmp_path / "a.sql").write_text("select id from customers;\n")
    out = tmp_path / "x.sql"
    assert main(["compare", str(tmp_path / "l.sql"), str(tmp_path / "a.sql"), "select id from customers where country <> 'FR'", "--json", "--sql", str(out)]) == 1
    assert json.loads(capsys.readouterr().out)["different"] is True
    x, y = replay(out.read_text())
    assert x != y
    assert main(["compare", str(tmp_path / "l.sql"), "select nope from customers", "select 1"]) == 2
    assert "nope" in capsys.readouterr().err


def test_demo_page_is_self_contained(tmp_path):
    out = tmp_path / "i.html"
    r = subprocess.run([sys.executable, "-m", "querytwin.cli", "demo", "--out", str(out)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.count("DIFFERENT") == 4 and r.stdout.count("no difference found") == 1
    page = out.read_text()
    assert "http" not in page and "<script" not in page


def test_views_in_the_layout():
    layout = T + "create view big as select * from t where a > 100;"
    assert isinstance(find(layout, "select id from big", "select id from t where a >= 100")[1], Found)


@pytest.mark.parametrize("seed", range(12))
def test_ties_never_slip_through(seed):
    a, b = "select b from t order by a limit 2", "select b from t order by a, -id limit 2"
    assert isinstance(find(T, a, b, seed=seed, tries=150)[1], NotFound)
    assert isinstance(find(T, "select a, b from t order by a", "select a, b from t order by a, b", seed=seed)[1], NotFound)
