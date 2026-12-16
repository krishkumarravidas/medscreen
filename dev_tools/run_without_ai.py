import sys
from core.ocr import read_strip
from core.checks import (load_medicines, identify_drug, check_expiry,
                   check_alerts, verdict)

image = sys.argv[1] if len(sys.argv) > 1 else "samples/strip1.jpg"
alerts_path = sys.argv[2] if len(sys.argv) > 2 else "data/alerts.csv"

meds = load_medicines()
r = read_strip(image)
drug, score = identify_drug(image, meds)
if score < 85:
    drug = None

exp_info = check_expiry(r["expiry"]) if r["expiry"] else None
hits = check_alerts(r["batch"], drug, alerts_path) if r["batch"] else []
confirmed = r["status"].startswith("ALL FIELDS READ - CONFIRMED")

label, reasons = verdict(r["batch"], r["expiry"], exp_info, hits, confirmed, drug,
                         r["labels_found"])

print("\n=== SCREENING RESULT ===")
print("drug guess:", drug, f"(match score {score})")
print("batch:", r["batch"], "| expiry:", r["expiry"])
print("verdict:", label)
for line in reasons:
    print(" -", line)
print("Preliminary screening only. Cannot confirm a medicine is genuine.")