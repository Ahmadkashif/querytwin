# Data sources

All were fetched on 2026-12-31 as single files with a generic client name (`scripts/fetch.py`). They go into `data/`, which is not part of this repo.

| Source | What is used | Licence, as quoted | Read at | In this repo |
|---|---|---|---|---|
| [Test Suite SQL Eval](https://github.com/taoyds/test-suite-sql-eval) | 322 query pairs and the table layouts | "Apache License Version 2.0, January 2004" | `LICENSE` in that repo | No. Only counts, in `study/` |
| [Spider](https://yale-lily.github.io/spider), where those queries and layouts come from | as above | "distributed under the CC BY-SA 4.0 license" | https://yale-lily.github.io/spider | No. Only counts, in `study/` |
| [Apache Calcite](https://github.com/apache/calcite), `RelOptRulesTest.xml` | queries and their recorded rewrites | "Apache License Version 2.0, January 2004" | `LICENSE` in that repo | One example, below |

`src/querytwin/data/cases.json` holds one query and its rewrite based on Calcite's test `testFullJoinToLeftAndRightJoin`. It was changed: the recorded plan was written out as SQL and the table was cut to three columns. Apache Calcite is Copyright The Apache Software Foundation, licensed under the Apache License 2.0. The full text is in `src/querytwin/data/LICENSE-APACHE-2.0`.

`scripts/plans.py` describes the layout of Calcite's test tables, written from reading `MockCatalogReaderSimple.java`.

The shop tables and the other four examples were made up for this project.
