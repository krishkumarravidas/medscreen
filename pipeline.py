import re
import sys
import cv2
import easyocr

MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC"
MONTH_LIST = MONTHS.split("|")
ANCHOR = re.compile(r'B\.?\s*N[O0]|MF[GD]|EXP')   # words that mark the stamped lines

def find_batch(text):
    m = re.search(r'B\.?\s*N[O0]\.?[\s:.\-]*([A-Z0-9]{5,})', text.upper())
    return m.group(1) if m else None

def find_expiry(text):
    t = text.upper()
    # 1) normal case: an EXP label right before a date
    m = re.search(rf'EXP\w*[\s:.\-]*(?:DATE)?[\s:.\-]*({MONTHS})[\s.\-/]*(\d{{4}}|\d{{2}})(?!\d)', t)
    if m:
        yr = m.group(2)
        return m.group(1), (yr if len(yr) == 4 else "20" + yr)
    m = re.search(r'EXP\w*[\s:.\-]*(?:DATE)?[\s:.\-]*(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})(?!\d)', t)
    if m:
        mon, yr = int(m.group(1)), m.group(2)
        if 1 <= mon <= 12:
            return MONTH_LIST[mon - 1], (yr if len(yr) == 4 else "20" + yr)
    # 2) fallback: the label was misread. If two different month-year dates are
    #    present (MFG and EXP), the later one is the expiry.
    found = re.findall(rf'({MONTHS})[\s.\-/]*(\d{{4}}|\d{{2}})(?!\d)', t)
    parsed = []
    for mon, yr in found:
        yr = yr if len(yr) == 4 else "20" + yr
        parsed.append((int(yr), MONTH_LIST.index(mon), mon, yr))
    if len({(p[0], p[1]) for p in parsed}) >= 2:
        best = max(parsed)
        return best[2], best[3]
    return None

def year_ok(y):
    y = int(y)
    if y < 100:
        y += 2000
    return 2020 <= y <= 2040

def up(im, f):
    return cv2.resize(im, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)

def fit(im, target_w=1800):
    s = target_w / im.shape[1]
    return cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)

reader = easyocr.Reader(['en'])

def ext(box):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return min(xs), max(xs), min(ys), max(ys)

def auto_crop(img):
    """Find the B.No / MFG / EXP lines in the whole photo and crop around them."""
    s = 1800 / img.shape[1]
    pieces = reader.readtext(fit(img))
    hits = [ext(b) for b, t, c in pieces if ANCHOR.search(t.upper())]
    if not hits:
        return None
    line_h = max(y1 - y0 for _, _, y0, y1 in hits)
    top = min(h[2] for h in hits) - line_h
    bot = max(h[3] for h in hits) + line_h
    row = [ext(b) for b, t, c in pieces if top <= (ext(b)[2] + ext(b)[3]) / 2 <= bot]
    left = min(r[0] for r in row)
    right = max(r[1] for r in row)
    H, W = img.shape[:2]
    x0, x1 = max(0, int(left / s) - 10), min(W, int(right / s) + 10)
    y0, y1 = max(0, int(top / s)), min(H, int(bot / s))
    if x1 - x0 < 50 or y1 - y0 < 20:
        return None
    return img[y0:y1, x0:x1]       # cropped from the ORIGINAL photo, same scale

def read_strip(path):
    from collections import Counter
    img = cv2.imread(path)
    crop = auto_crop(img)
    crop_src = "auto-crop"
    if crop is None:
        h, w = img.shape[:2]
        crop = img[int(h * 0.72):int(h * 0.93), 0:w]
        crop_src = "fixed fallback crop (no B.No/MFG/EXP found)"
    cv2.imwrite("last_crop.jpg", crop)

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    gray_full = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    tries = [
        ("crop color x1",    lambda: crop),
        ("crop color x1.5",  lambda: up(crop, 1.5)),
        ("crop color x3",    lambda: up(crop, 3)),
        ("crop gray x3",     lambda: up(gray, 3)),
        ("full photo",       lambda: img),
        ("full scaled",      lambda: fit(img)),
        ("full gray scaled", lambda: fit(gray_full)),
    ]

    def consensus(reads):
        # reads = list of (variant, key, value)
        if not reads:
            return None, 0, []
        counts = Counter(k for _, k, _ in reads)
        best_key, votes = counts.most_common(1)[0]
        value = next(v for _, k, v in reads if k == best_key)
        who = [n for n, k, _ in reads if k == best_key]
        return value, votes, who

    batch_reads, expiry_reads = [], []
    trace = [f"crop used: {crop_src}"]
    for name, make in tries:
        pieces = reader.readtext(make())
        full = " ".join(t for _, t, _ in pieces)
        b, e = find_batch(full), find_expiry(full)
        e_valid = bool(e) and year_ok(e[1])
        trace.append(f"{name:17} batch={b}  expiry={e}  expiry_valid={e_valid}  text={full[-90:]!r}")
        if b:
            batch_reads.append((name, b.upper().replace("O", "0"), b))
        if e_valid:
            expiry_reads.append((name, " ".join(e), e))
        _, bv, _ = consensus(batch_reads)
        _, ev, _ = consensus(expiry_reads)
        if bv >= 2 and ev >= 2:
            break

    batch, b_votes, b_who = consensus(batch_reads)
    expiry, e_votes, e_who = consensus(expiry_reads)

    if batch and expiry and b_votes >= 2 and e_votes >= 2:
        status = "ALL FIELDS READ - CONFIRMED (2+ reads agree)"
    elif batch and expiry:
        status = "READ BUT UNCONFIRMED - verify manually / retake photo"
    elif batch or expiry:
        status = "PARTIAL - retake photo"
    else:
        status = "CANNOT_ASSESS - retake photo"

    return {"batch": batch, "batch_votes": b_votes,
            "expiry": expiry, "expiry_votes": e_votes,
            "status": status, "trace": trace}

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "strip1.jpg"
    result = read_strip(path)
    print("\n--- what the pipeline tried ---")
    for line in result["trace"]:
        print(line)
    print("\n--- result ---")
    for k in ("batch", "batch_votes", "expiry", "expiry_votes", "status"):
        print(f"{k}: {result[k]}")