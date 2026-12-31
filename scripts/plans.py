"""Turn the query plans in Apache Calcite's tests back into SQL, so that a query can be compared with its rewrite.

Only the common plan steps are covered. Anything else raises Skip, and the pair is left out.
"""
import re
import xml.etree.ElementTree as ET


class Skip(Exception):
    pass


LAYOUT = """
create table dept(deptno int primary key not null, name varchar(10) not null);
create table emp(empno int primary key not null, ename varchar(20) not null, job varchar(10) not null, mgr int,
  hiredate timestamp not null, sal int not null, comm int not null, deptno int not null, slacker boolean not null);
create table empnullables(empno int primary key not null, ename varchar(20), job varchar(10), mgr int,
  hiredate timestamp, sal int, comm int, deptno int, slacker boolean);
create table emp_b(empno int primary key not null, ename varchar(20) not null, job varchar(10) not null, mgr int,
  hiredate timestamp not null, sal int not null, comm int not null, deptno int not null, slacker boolean not null, birthdate date not null);
create table deptnullables(deptno int unique, name varchar(10));
create table bonus(ename varchar(20) not null, job varchar(10) not null, sal int not null, comm int not null);
"""
WIDTH = {"DEPT": ["DEPTNO", "NAME"], "EMP": "EMPNO ENAME JOB MGR HIREDATE SAL COMM DEPTNO SLACKER".split()}
WIDTH |= {"EMPNULLABLES": WIDTH["EMP"], "EMP_B": WIDTH["EMP"] + ["BIRTHDATE"], "DEPTNULLABLES": WIDTH["DEPT"], "BONUS": ["ENAME", "JOB", "SAL", "COMM"]}


def split(text):
    """Split on commas that are not inside brackets or quotes."""
    out, depth, start, quoted = [], 0, 0, False
    for i, c in enumerate(text):
        if c == "'":
            quoted = not quoted
        elif not quoted:
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif c == "," and depth == 0:
                out.append(text[start:i].strip())
                start = i + 1
    last = text[start:].strip()
    return out + [last] if last else out


CAST = {"INTEGER": "INTEGER", "BIGINT": "INTEGER", "SMALLINT": "INTEGER", "TINYINT": "INTEGER", "DOUBLE": "REAL", "FLOAT": "REAL", "VARCHAR": "TEXT", "CHAR": "TEXT"}


def expr(e, cols):
    e = e.strip()
    if m := re.fullmatch(r"\$(\d+)", e):
        try:
            return cols[int(m[1])]
        except IndexError:
            raise Skip("column number out of range") from None
    if re.fullmatch(r"-?\d+(\.\d+)?", e):
        return e
    if m := re.fullmatch(r"(-?\d+(?:\.\d+)?):(\w+)(\(.*\))?( NOT NULL)?", e):
        return m[1]
    if m := re.fullmatch(r"'((?:[^']|'')*)'(:(VARCHAR|CHAR)(\(\d+\))?( NOT NULL)?)?", e):
        return f"'{m[1]}'"
    if e in ("true", "false"):
        return "1" if e == "true" else "0"
    if re.fullmatch(r"null:.*", e):
        return "NULL"
    if m := re.fullmatch(r"CAST\((.*)\):(\w+)(\([\d, ]+\))?( NOT NULL)?", e, re.S):
        inner = expr(m[1], cols)
        if m[2] == "BOOLEAN":
            return inner
        if m[2] not in CAST:
            raise Skip("cast " + m[2])
        return f"CAST({inner} AS {CAST[m[2]]})"
    m = re.fullmatch(r"([^()\s$'\d][^()$']*?)\((.*)\)(:[\w(), ]+)?", e, re.S)
    if not m:
        raise Skip("expression " + e[:30])
    op, args = m[1], [a for a in split(m[2])]
    if op == "SEARCH":
        return sarg(expr(args[0], cols), ", ".join(args[1:]))
    a = [expr(x, cols) for x in args]
    if op in ("AND", "OR"):
        return "(" + f" {op} ".join(a) + ")"
    if op in ("=", "<>", "<", ">", "<=", ">=", "+", "-", "*", "/", "||", "LIKE") and len(a) == 2:
        return f"({a[0]} {op} {a[1]})"
    if op == "-" and len(a) == 1:
        return f"(-{a[0]})"
    if op == "NOT":
        return f"(NOT {a[0]})"
    if op in ("IS NULL", "IS NOT NULL", "IS TRUE", "IS FALSE", "IS NOT TRUE", "IS NOT FALSE"):
        return f"({a[0]} {op})"
    if op in ("IS NOT DISTINCT FROM", "IS DISTINCT FROM"):
        return f"({a[0]} {'IS' if 'NOT' in op else 'IS NOT'} {a[1]})"
    if op == "CASE":
        body = "".join(f" WHEN {a[i]} THEN {a[i + 1]}" for i in range(0, len(a) - 1, 2))
        return f"(CASE{body} ELSE {a[-1]} END)"
    if op in ("COALESCE", "ABS", "UPPER", "LOWER", "NULLIF"):
        return f"{op}({', '.join(a)})"
    raise Skip("operator " + op)


def sarg(x, text):
    m = re.fullmatch(r"Sarg\[(.*)\](:.*)?", text, re.S)
    if not m:
        raise Skip("sarg")
    parts, items, nulls = [], [], None
    # ranges use mixed brackets such as (1..5], so split by hand
    for piece in re.split(r",\s*(?![^\[(]*\.\.[^\[(]*[\])])", m[1]) if ".." not in m[1] else re.findall(r"[\[(][^\[(]*?\.\.[^\])]*[\])]|[^,\s][^,]*", re.sub(r"; ", ", ", m[1])):
        items += [piece.strip()]
    for it in items:
        if it.startswith("NULL AS"):
            nulls = it[8:].strip()
            continue
        if "; NULL AS" in it:
            it, nulls = it.split("; NULL AS ")
        if r := re.fullmatch(r"([\[(])(.*)\.\.(.*)([\])])", it):
            low, high = r[2].strip(), r[3].strip()
            c = []
            if low not in ("-∞", ""):
                c.append(f"{x} {'>=' if r[1] == '[' else '>'} {expr(low, [])}")
            if high not in ("+∞", ""):
                c.append(f"{x} {'<=' if r[4] == ']' else '<'} {expr(high, [])}")
            parts.append("(" + " AND ".join(c or [f"{x} IS NOT NULL"]) + ")")
        else:
            parts.append(f"{x} = {expr(it, [])}")
    out = "(" + " OR ".join(parts or ["0"]) + ")"
    if nulls == "TRUE":
        return f"({x} IS NULL OR {out})"
    if nulls == "FALSE":
        return f"({x} IS NOT NULL AND {out})"
    return out


def attrs(text):
    out = {}
    for part in split(text):
        k, _, v = part.partition("=[")
        if v.endswith("]"):
            out[k] = v[:-1]
        else:
            k, _, v = part.partition("=")
            out[k] = v
    return out


def aggregate(call, cols):
    m = re.fullmatch(r"(COUNT|SUM|MIN|MAX|\$SUM0|AVG|SINGLE_VALUE|ANY_VALUE)\((DISTINCT )?(.*?)\)(?: FILTER \$(\d+))?", call)
    if not m or m[1] in ("SINGLE_VALUE", "ANY_VALUE"):
        raise Skip("aggregate " + call[:25])
    if m[1] == "AVG":
        raise Skip("AVG")  # whole-number averages are cut off in Calcite and not in SQLite
    args = [cols[int(a.strip()[1:])] for a in m[3].split(",") if a.strip()]
    if len(args) > 1:
        raise Skip("aggregate with several arguments")
    body = f"{'SUM' if m[1] == '$SUM0' else m[1]}({m[2] or ''}{args[0] if args else '*'})"
    if m[4]:
        body += f" FILTER (WHERE {cols[int(m[4])]})"
    return f"COALESCE({body}, 0)" if m[1] == "$SUM0" else body


class Plan:
    def __init__(self, text):
        self.lines = [(len(x) - len(x.lstrip()), x.strip()) for x in text.strip("\n").split("\n") if x.strip()]
        self.at = self.n = 0

    def sql(self):
        body, width = self.node()
        if self.at != len(self.lines):
            raise Skip("plan has more than one root")
        return body

    def alias(self):
        self.n += 1
        return f"t{self.n}"

    def node(self):
        """SQL for one step and everything below it. Its columns are always c0, c1, ..."""
        depth, line = self.lines[self.at]
        self.at += 1
        kids = []
        while self.at < len(self.lines) and self.lines[self.at][0] > depth:
            kids.append(self.node())
        m = re.fullmatch(r"(?:Logical|Enumerable)(\w+)(?:\((.*)\))?", line, re.S)
        if not m:
            raise Skip("step " + line[:30])
        step, a = m[1], attrs(m[2] or "")
        src = [(f"({k[0]}) AS {t}", [f"{t}.c{i}" for i in range(k[1])]) for k in kids for t in [self.alias()]]
        out = lambda es: ", ".join(f"{e} AS c{i}" for i, e in enumerate(es))
        if step == "TableScan":
            name = re.search(r"(\w+)\]\]?$", a["table"])[1]
            if name not in WIDTH or "SALES" not in a["table"]:
                raise Skip("table " + name)
            return f"SELECT {out(WIDTH[name])} FROM {name}", len(WIDTH[name])
        if step == "Project":
            es = [expr(v, src[0][1]) for k, v in a.items() if k not in ("inputs", "exprs", "variablesSet")]
            if any(k in a for k in ("inputs", "exprs", "variablesSet")):
                raise Skip("project form")
            return f"SELECT {out(es)} FROM {src[0][0]}", len(es)
        if step == "Filter":
            if set(a) != {"condition"}:
                raise Skip("filter form")
            return f"SELECT {out(src[0][1])} FROM {src[0][0]} WHERE {expr(a['condition'], src[0][1])}", len(src[0][1])
        if step == "Join":
            left, right = src
            on, kind = expr(a["condition"], left[1] + right[1]), a["joinType"]
            if kind in ("semi", "anti"):
                return f"SELECT {out(left[1])} FROM {left[0]} WHERE {'NOT ' if kind == 'anti' else ''}EXISTS (SELECT 1 FROM {right[0]} WHERE {on})", len(left[1])
            if kind not in ("inner", "left", "right", "full"):
                raise Skip("join " + kind)
            return f"SELECT {out(left[1] + right[1])} FROM {left[0]} {kind.upper()} JOIN {right[0]} ON {on}", len(left[1] + right[1])
        if step == "Aggregate":
            if "groups" in a:
                raise Skip("grouping sets")
            keys = [src[0][1][int(i)] for i in re.findall(r"\d+", a.get("group", ""))]
            es = keys + [aggregate(v, src[0][1]) for k, v in a.items() if k != "group"]
            if not es:
                raise Skip("empty aggregate")
            sql = f"SELECT {out(es)} FROM {src[0][0]}"
            return sql + (" GROUP BY " + ", ".join(keys) if keys else ""), len(es)
        if step in ("Union", "Minus", "Intersect"):
            word = {"Union": "UNION", "Minus": "EXCEPT", "Intersect": "INTERSECT"}[step] + (" ALL" if a["all"] == "true" else "")
            if step != "Union" and a["all"] == "true":
                raise Skip(word)
            sql = f"SELECT * FROM {src[0][0]}"
            for s in src[1:]:
                sql = f"SELECT * FROM ({sql}) {word} SELECT * FROM {s[0]}"
            return sql, len(src[0][1])
        if step == "Values":
            rows = [split(r.strip()[1:-1]) for r in split(a["tuples"][1:-1] if a["tuples"].startswith("[") else a["tuples"])]
            if not rows:
                raise Skip("empty values")
            return " UNION ALL ".join("SELECT " + out([expr(v, []) for v in r]) for r in rows), len(rows[0])
        if step == "Sort":
            if "fetch" in a or "offset" in a or set(k for k in a if not re.match(r"(sort|dir)\d+$", k)):
                raise Skip("limit")
            keys = [src[0][1][int(a[k][1:])] + (" DESC" if a["dir" + k[4:]].startswith("DESC") else "") for k in a if k.startswith("sort")]
            return f"SELECT {out(src[0][1])} FROM {src[0][0]}" + (" ORDER BY " + ", ".join(keys) if keys else ""), len(src[0][1])
        raise Skip("step " + step)


def pairs(path):
    """(test name, original SQL, rewritten plan as SQL), or (name, None, reason)."""
    for case in ET.parse(path).getroot().iter("TestCase"):
        got = {r.get("name"): (r.text or "") for r in case.iter("Resource")}
        name = case.get("name")
        if "sql" not in got or not got.get("planAfter", "").strip() or got["planAfter"].startswith("${"):
            continue
        try:
            if re.search(r"(?i)\bavg\b", got["sql"]):
                raise Skip("AVG")
            yield name, re.sub(r"(?i)\bsales\.", "", got["sql"].strip()), Plan(got["planAfter"]).sql()
        except (Skip, KeyError, ValueError, IndexError) as e:
            yield name, None, f"{type(e).__name__}: {e}"
