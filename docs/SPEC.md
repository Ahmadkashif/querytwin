# querytwin: spec

**User.** Someone who has two SQL queries that should give the same answer: before and after a rewrite, two dashboards with the same metric, or a query written by a tool next to one written by hand.

## Acceptance criteria

1. Given a table layout (`CREATE TABLE` statements) and two queries, it prints a small database on which the answers differ, with both answers. Anyone can replay it: `--sql` writes the example as plain SQL.
2. The example obeys the layout: primary keys, unique columns, NOT NULL, CHECK and foreign keys.
3. The example is cut down until no single row can be removed.
4. A difference that comes only from an unsettled row order (for example `LIMIT` with ties) is never reported as a difference.
5. When nothing is found it says "no difference found" and how many databases it tried. It never says the queries are the same.
6. Only reading is allowed. A query that would write, attach a file or change settings is refused, and a query that never ends is stopped.
7. Measured on public query pairs against simpler ways of making test data, with the false alarm rate on pairs known to be equal.

## Out of scope

Proving two queries equal. Database systems other than SQLite. Queries with parameters. Column names, which are ignored on purpose.
