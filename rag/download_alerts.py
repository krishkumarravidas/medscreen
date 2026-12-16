"""Download CDSCO drug-alert PDFs (NSQ / spurious lists) into data/alert_docs/.

These are the official monthly lists of drugs declared Not of Standard Quality (NSQ)
or spurious, published on cdsco.gov.in. Run this again to fetch new months:
files that are already downloaded are skipped.

Usage:
    python -m rag.download_alerts          # 2024 onwards
    python -m rag.download_alerts 2023     # from 2023 onwards
"""
import csv
import html
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")   # titles can contain characters Windows' console can't print

BASE = "https://cdsco.gov.in"
PAGES = [BASE + "/opencms/opencms/en/Notifications/Alerts/",
         BASE + "/opencms/opencms/en/Notifications/nsq-drugs/"]
OUT_DIR = "data/alert_docs"
FROM_YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else 2024
WANT = re.compile(r"NSQ|not of standard|spurious|drug alert", re.I)
ROW = re.compile(r"<td>([^<]+)</td>\s*<td>(\d{4}-\w{3}-\d{2})</td>\s*"
                 r"<td><a href='([^']*download_file_division\.jsp\?num_id=[^']+)'", re.S)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (medscreen research)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:80]

os.makedirs(OUT_DIR, exist_ok=True)
docs = {}
for page in PAGES:
    for title, date, link in ROW.findall(get(page).decode("utf-8", "ignore")):
        title = html.unescape(" ".join(title.split()))
        if WANT.search(title) and int(date[:4]) >= FROM_YEAR:
            docs[link] = (title, date)          # same file listed on both pages -> kept once
print(f"{len(docs)} alert documents from {FROM_YEAR} onwards")

rows = []
for link, (title, date) in sorted(docs.items(), key=lambda kv: kv[1][1]):
    name = f"{date}_{slug(title)}.pdf"
    path = os.path.join(OUT_DIR, name)
    if not os.path.exists(path):
        data = get(BASE + link)
        # the download link returns a small page with an <iframe src='...pdf'>: follow it
        m = re.search(rb"src='([^']+\.pdf)'", data, re.I)
        if m:
            real = urllib.parse.quote(html.unescape(m.group(1).decode("utf-8", "ignore")))
            data = get(BASE + real)
            time.sleep(1)
        if not data.startswith(b"%PDF"):
            print("  skipped (not a PDF):", title)
            continue
        with open(path, "wb") as f:
            f.write(data)
        print(f"  downloaded {name} ({len(data)//1024} KB)")
        time.sleep(1)                            # be polite to the government server
    rows.append({"file": name, "title": title, "published": date, "url": BASE + link})

with open(os.path.join(OUT_DIR, "index.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["file", "title", "published", "url"])
    w.writeheader()
    w.writerows(rows)
print(f"saved index of {len(rows)} files to {OUT_DIR}/index.csv")
