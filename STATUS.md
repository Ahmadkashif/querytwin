# Status: done

- **Tests:** `47 passed` (`uv run pytest`)
- **Demo:** `uv run querytwin demo`, about 0.2 s, offline

| Criterion | Evidence |
|---|---|
| 1. Shows a small database that anyone can replay | `test_finds_a_difference_that_replays` runs the written SQL in a fresh SQLite, 11 kinds of difference |
| 2. Obeys the layout | `test_example_obeys_the_layout`, `test_unique_columns_of_a_pair_key` |
| 3. No row can be removed | `test_no_row_of_the_example_can_be_dropped` |
| 4. Ties are not a difference | `test_ties_are_not_a_difference`, `test_ties_never_slip_through` (12 seeds) |
| 5. Never says "the same" | `test_equal_queries_are_never_called_the_same` |
| 6. Reads only, stops endless queries | `test_refuses_anything_but_reading`, `test_layout_may_not_touch_files`, `test_endless_query_is_stopped` |
| 7. Measured against simpler ways | `study/dev.json`, `study/test.json`, README |

## Known gaps

- SQLite only. Finding no difference is not a proof.
- One real miss is known among the kept-aside pairs.
- The kept-aside half was scored more than once. The README says why.
