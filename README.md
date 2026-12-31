# querytwin

Two database queries can look alike and still give different answers, and the gap often stays hidden until two reports disagree. querytwin takes two SQL queries and finds a tiny database, often a single row, on which their answers differ.

![Two queries, the rows that tell them apart, and both answers](demo/screenshot.png)

## Quick start

```sh
uv run querytwin demo                                   # five pairs, writes demo/index.html
uv run querytwin compare tables.sql old.sql new.sql     # files, or the SQL itself in quotes
uv run querytwin compare tables.sql old.sql new.sql --sql example.sql
```

`tables.sql` holds your `CREATE TABLE` statements. No data is needed.

```
DIFFERENT: different rows. The example has 2 rows.

customers
  id  name  country
  --  ----  -------
  0   'a'   'a'

orders
  id  customer_id  ordered_on    total
  --  -----------  ------------  -----
  0   0            '2024-01-01'  5
```

The exit code is 1 when a difference is found, 0 when none is found, and 2 on an error. `--sql` writes the example as a script you can run yourself in SQLite. `--json` prints everything.

## How it works

1. **Read the layout.** SQLite itself reads your `CREATE TABLE` statements, so keys, required columns, checks and links between tables are known.
2. **Read the queries for values.** If a query says `total > 5`, then 4, 5 and 6 are worth trying. If it says `HAVING count(*) > 10`, some tables need 11 rows.
3. **Try up to 400 small databases.** Each obeys the layout and mixes those values with empty cells, repeated values and empty tables.
4. **Doubt the difference.** The rows are shuffled and both queries are asked again. If an answer changes, it hung on luck, such as a tie under `LIMIT`, and does not count.
5. **Cut it down** until no single row can be removed.

It uses fixed rules and random tries with a fixed seed. No model is used, and nothing is sent anywhere.

## Measured results

**Can it show a difference?** Test Suite SQL Eval holds hand-written queries next to a program's guesses, written for databases of the Spider collection. Guesses often have the wrong values in them, so I also tried them with the hand-written values put in. Pairs with a different number of columns are easy, so they are left out here. Results are for the two databases kept aside.

| Difference shown | Guesses | Guesses with the right values |
|---|---|---|
| **querytwin** | 106 of 108 | 56 of 56 |
| 400 databases with the queries' values, layout rules ignored | 107 of 108 | 56 of 56 |
| 400 random databases | 49 of 108 | 14 of 56 |
| One random database | 44 of 108 | 13 of 56 |

**Does it cry wolf?** Apache Calcite, a query planner, records queries and their rewrites in its tests. The two should always agree. Results are for the half kept aside.

| Wrongly called different | |
|---|---|
| **querytwin** | 0 of 176 |
| 400 databases with the queries' values, layout rules ignored | 10 of 176 |
| 400 random databases | 8 of 176 |
| One random database | 5 of 176 |

**How to read this**

- Using the values in the queries does the finding. A simple version of that idea finds as much as querytwin does.
- Obeying the layout is what stops the false alarms. That is the gain over the simple version.
- Of the 2 guesses with no difference shown, one is a real miss: it needs four matching rows in two tables. The other pair is really the same query, written twice.
- The middle example has 1 row, and the largest has 6. The middle search takes about 0.03 seconds.

**One rewrite that looks wrong.** In the other half, used while building, querytwin called one Calcite rewrite different: the test `testFullJoinToLeftAndRightJoin`. I followed it by hand and agree. The recorded rewrite drops rows of the second table that have no partner, and one row is enough to show it. It is the fourth example on the demo page. I have not reported it to the project, and it may already be known.

### What was seen before the final score

- I had scored all the Spider pairs together, with a rough script, before this tool existed. So the two databases kept aside were not fully unseen.
- The kept-aside half was scored more than once. The first time, 184 pairs did not run because one saved layout lists a table that SQLite reserves. That was fixed. Later a test showed that ties could slip through as differences, so the shuffling was made stronger. No count changed. Last, I read the three pairs with no difference shown and saw that a number written in quotes was only tried as text. Fixing that added one pair to the first column, for querytwin (105 before) and for the simple version (106 before).

## Limits

- **"No difference found" is not a proof.** Tools such as [Cosette](https://github.com/uwdb/Cosette) and VeriEQL can prove some pairs equal.
- It runs SQLite. Other databases differ, for example on averages of whole numbers, on text comparison and on dates. A query that SQLite cannot read is refused.
- It trusts your layout. If a key is missing there, the example may be impossible in your real data. If a wrong key is there, a real difference may be hidden.
- Only the Calcite plans with common steps were turned back into SQL. In the kept-aside half 207 were left out, among them all queries with an average, and 23 more did not run in SQLite.
- Row order counts only when both queries have an `ORDER BY`. Column names are ignored.
- The idea of testing queries on many made-up databases is not new. See Zhong, Yu and Klein, "Semantic Evaluation for Text-to-SQL with Distilled Test Suites" (2020), whose query pairs are used here.

## Reproduce

```sh
uv run python scripts/fetch.py       # 1.5 MB
uv run python scripts/study.py dev && uv run python scripts/study.py test
uv run pytest
```

Sources and licences: [DATA_LICENSES.md](DATA_LICENSES.md). The code is MIT.
