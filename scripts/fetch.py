"""Download the two public sources, once, into data/ (git-ignored)."""
import time
import urllib.request
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
SOURCES = {
    "tsuite.zip": "https://codeload.github.com/taoyds/test-suite-sql-eval/zip/refs/heads/master",
    "RelOptRulesTest.xml": "https://raw.githubusercontent.com/apache/calcite/main/core/src/test/resources/org/apache/calcite/test/RelOptRulesTest.xml",
}

if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    for name, url in SOURCES.items():
        if (DATA / name).exists():
            continue
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dataset-fetch/0.1"}), timeout=60) as r:
            (DATA / name).write_bytes(r.read())
        print("fetched", name)
        time.sleep(1)
