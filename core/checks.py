import datetime
import cv2
import pandas as pd
import re
import os
from rapidfuzz import process, fuzz
from core.ocr import reader, fit

MONTH_NUM = {m: i + 1 for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}

def norm_batch(b):
    return b.upper().replace("O", "0")

def load_medicines(path="data/medicines.csv"):
    return pd.read_csv(path, dtype=str).fillna("")
def _n(s):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(s).lower()).split())

def identify_drug(image_path, meds):
    """Read the whole photo and fuzzy-match any text against known medicine names."""
    names = meds["name"].tolist()
    if not names:
        return None, 0
    img = cv2.imread(image_path)
    best = (None, 0)
    for _, text, conf in reader.readtext(fit(img)):
        if len(text) < 4:
            continue
        name, score, _ = process.extractOne(
            text, names, scorer=fuzz.ratio, processor=str.lower)
        if score > best[1]:
            best = (name, round(score))
    return best

def check_expiry(expiry):
    """expiry = (MONTH_NAME, 4-digit year). A medicine is valid until the end of that month."""
    m, y = MONTH_NUM[expiry[0]], int(expiry[1])
    last_day = datetime.date(y + (m == 12), (m % 12) + 1, 1) - datetime.timedelta(days=1)
    return {"expiry_date": last_day.isoformat(), "expired": last_day < datetime.date.today()}

def check_alerts(batch, drug_name, alerts_path="data/alerts.csv"):
    """Return alert rows whose batch matches (and whose drug matches, if we know the drug)."""
    alerts = pd.read_csv(alerts_path, dtype=str).fillna("")
    hits = alerts[alerts["batch"].map(norm_batch) == norm_batch(batch)]
    rows = hits.to_dict("records")
    if drug_name:
        rows = [r for r in rows
                if fuzz.partial_ratio(r["drug"].lower(), drug_name.lower()) >= 60]
    return rows

def verdict(batch, expiry, expiry_info, alert_hits, confirmed, drug, labels_found=True):
    """Fixed rules decide. Returns (label, list_of_reasons)."""
    if batch is None and expiry is None and drug is None and not labels_found:
        return "NOT A MEDICINE STRIP", [
            "No batch number, expiry date, B.No/EXP label or known medicine name was found. "
            "This does not look like a medicine strip. Photograph the side of the strip "
            "where B.No and EXP are printed."]
    if batch is None or expiry is None:
        return "CANNOT_ASSESS", ["Batch or expiry could not be read. Retake the photo."]
    flags = []
    if alert_hits:
        flags.append(f"Batch matches {len(alert_hits)} alert entry(ies): "
                     + "; ".join(f"{h['drug']} ({h['alert_month']}, {h['alert_type']})" for h in alert_hits))
    if expiry_info["expired"]:
        flags.append(f"Expired on {expiry_info['expiry_date']}.")
    if flags:
        return "SUSPICIOUS", flags
    notes = []
    if drug is None:
        notes.append("Medicine name not found in the reference list, so name was not checked.")
    if not confirmed:
        return "UNCONFIRMED READ", ["Only one read supports the batch or expiry. Verify manually."] + notes
    return "NO FLAGS FOUND", ["Not expired and not in the alert list."] + notes