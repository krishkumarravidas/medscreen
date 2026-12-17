"""Copy the repo's small data files into site/data as JSON, and the sample photo into site/.

Run from the repo root:  python site/build_data.py
The GitHub Pages workflow runs this before every deploy, so the site never drifts from data/.
"""
import csv
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data"
OUT.mkdir(parents=True, exist_ok=True)


def rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def dump(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote site/data/{name} ({len(data)} rows)")


dump("alerts.json", rows(ROOT / "data" / "alerts.csv"))
dump("alerts_test.json", rows(ROOT / "data" / "alerts_test.csv"))

docs = rows(ROOT / "data" / "alert_docs" / "index.csv")
for d in docs:
    t = d["title"]
    try:                                              # undo UTF-8 read as Latin-1 ("â€“" -> "–")
        t = t.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    d["title"] = " ".join(t.split())                  # some titles contain line breaks
dump("alert_docs.json", docs)

shutil.copy(ROOT / "samples" / "strip1.jpg", ROOT / "site" / "sample-strip.jpg")
print("copied samples/strip1.jpg -> site/sample-strip.jpg")
