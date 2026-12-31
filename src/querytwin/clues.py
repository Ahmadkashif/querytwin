"""Pick out the values a query mentions. These are where two queries tend to part ways."""
import re
from datetime import date, timedelta

TOKEN = re.compile(
    r"""(?P<note>--[^\n]*|/\*.*?\*/)|(?P<text>'(?:[^']|'')*')|(?P<name>"(?:[^"]|"")*"|`[^`]*`|\[[^\]]*\]|[A-Za-z_][\w$]*)"""
    r"""|(?P<num>\d+\.\d*(?:[eE][-+]?\d+)?|\.\d+|\d+(?:[eE][-+]?\d+)?)|(?P<sign><=|>=|<>|!=|==|\|\||[^\s\w])""",
    re.S,
)
NOT_VALUES = {"limit", "offset", "top", "fetch", "first", "next"}
DAY = re.compile(r"^(\d{4})-(\d\d)-(\d\d)(.*)$", re.S)


def tokens(sql):
    for m in TOKEN.finditer(sql):
        if m.lastgroup != "note":
            yield m.lastgroup, m.group()


def clues(sql, columns):
    """Values in the query: a list of (column name or None, value), and the sizes it counts to."""
    toks, found, sizes = list(tokens(sql)), [], []
    columns = {c.lower() for c in columns}
    bare = lambda i: toks[i][1].strip('"`[]').lower()
    is_col = lambda i: 0 <= i < len(toks) and toks[i][0] == "name" and bare(i) in columns
    for i, (kind, raw) in enumerate(toks):
        if kind == "num":
            value = float(raw) if re.search(r"[.eE]", raw) else int(raw)
            if i and toks[i - 1][1] == "-" and (i < 2 or toks[i - 2][0] == "sign" and toks[i - 2][1] != ")" or toks[i - 2][1].lower() in ("then", "else", "and", "between", "select", "when")):
                value = -value
            if isinstance(value, int) and 0 < value <= 60:
                sizes.append(value)
            if i and toks[i - 1][1].lower() in NOT_VALUES:
                continue
        elif kind == "text":
            value = raw[1:-1].replace("''", "'")
        elif raw.startswith('"') and bare(i) not in columns and not (i + 1 < len(toks) and toks[i + 1][1] == ".") and i and (toks[i - 1][1] in ("=", "<", ">", "<=", ">=", "<>", "!=", "==", "(", ",") or toks[i - 1][1].lower() in ("like", "between", "and")):
            value = raw[1:-1]  # SQLite reads an unknown "name" as text
        else:
            continue
        owner = None
        for j in range(i - 1, max(-1, i - 14), -1):
            if is_col(j):
                owner = bare(j)
                break
            if toks[j][1].lower() in ("where", "select", "on", "having", "when", "or"):
                break
        if owner is None:
            for j in range(i + 1, min(len(toks), i + 5)):
                if is_col(j):
                    owner = bare(j)
                    break
        found.append((owner, value))
    return found, sizes


def near(value):
    """The value itself, then values just beside it."""
    if isinstance(value, (int, float)):
        return [value, value - 1, value + 1]
    m = DAY.match(value)
    if m:
        try:
            d = date(int(m[1]), int(m[2]), int(m[3]))
            return [value, f"{d - timedelta(1)}{m[4]}", f"{d + timedelta(1)}{m[4]}"]
        except (ValueError, OverflowError):
            pass
    if re.fullmatch(r"-?\d+(\.\d+)?", value):
        n = float(value) if "." in value else int(value)
        return [value, str(n - 1), str(n + 1), n, n - 1, n + 1]  # a number in quotes may meet a number column
    if "%" in value or "_" in value:
        plain = value.replace("%", "").replace("_", "a")
        return [plain, value.replace("%", "z").replace("_", "a"), "z" + plain, plain + "z"]
    return [value, value + "z", value.swapcase(), value + " "]


def ordered(sql):
    """Does the outermost query say in which order the rows come?"""
    depth, last = 0, []
    for _, raw in tokens(sql):
        if raw == "(":
            depth += 1
        elif raw == ")":
            depth -= 1
        elif depth == 0:
            last.append(raw.lower())
    return any(a == "order" and b == "by" for a, b in zip(last, last[1:]))
