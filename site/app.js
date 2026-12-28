// MedScreen in the browser.
// The reading and verdict rules are ports of core/ocr.py and core/checks.py, so this page
// gives the same verdicts as the Python app for the same batch, expiry and alert list.

const $ = (s) => document.querySelector(s);

/* ---------------------------------------------------------------- rules (from core/) */

const MONTHS = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC";
const MONTH_LIST = MONTHS.split("|");
const ANCHOR = /B\.?\s*N[O0]|MF[GD]|EXP/;

function findBatch(text) {
  const m = text.toUpperCase().match(/B\.?\s*N[O0]\.?[\s:.\-]*([A-Z0-9]{5,})/);
  return m ? m[1] : null;
}

function findExpiry(text) {
  const t = text.toUpperCase();
  const full = (y) => (y.length === 4 ? y : "20" + y);
  let m = t.match(new RegExp(`EXP\\w*[\\s:.\\-]*(?:DATE)?[\\s:.\\-]*(${MONTHS})[\\s.\\-/]*(\\d{4}|\\d{2})(?!\\d)`));
  if (m) return [m[1], full(m[2])];
  m = t.match(/EXP\w*[\s:.\-]*(?:DATE)?[\s:.\-]*(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})(?!\d)/);
  if (m) {
    const mon = parseInt(m[1], 10);
    if (mon >= 1 && mon <= 12) return [MONTH_LIST[mon - 1], full(m[2])];
  }
  // fallback: label misread. With two different month-year dates (MFG and EXP), the later is expiry.
  const parsed = [...t.matchAll(new RegExp(`(${MONTHS})[\\s.\\-/]*(\\d{4}|\\d{2})(?!\\d)`, "g"))]
    .map(([, mon, yr]) => ({ y: +full(yr), m: MONTH_LIST.indexOf(mon), mon, yr: full(yr) }));
  if (new Set(parsed.map((p) => p.y * 12 + p.m)).size >= 2) {
    const best = parsed.reduce((a, b) => (b.y * 12 + b.m > a.y * 12 + a.m ? b : a));
    return [best.mon, best.yr];
  }
  return null;
}

const yearOk = (y) => { y = +y; if (y < 100) y += 2000; return y >= 2020 && y <= 2040; };
const normBatch = (b) => b.toUpperCase().replace(/O/g, "0");

function checkExpiry([mon, year]) {
  const m = MONTH_LIST.indexOf(mon);                         // 0-based
  const last = new Date(+year, m + 1, 0);                    // last day of that month
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const iso = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, "0")}-${String(last.getDate()).padStart(2, "0")}`;
  return { expiry_date: iso, expired: last < today };
}

// rapidfuzz-style partial_ratio: best indel similarity of the shorter string against windows of the longer
function lcs(a, b) {
  const dp = new Array(b.length + 1).fill(0);
  for (let i = 1; i <= a.length; i++) {
    let prev = 0;
    for (let j = 1; j <= b.length; j++) {
      const tmp = dp[j];
      dp[j] = a[i - 1] === b[j - 1] ? prev + 1 : Math.max(dp[j], dp[j - 1]);
      prev = tmp;
    }
  }
  return dp[b.length];
}
// Like rapidfuzz's partial_ratio, the windows include the ones that hang off either end of the
// longer string, so "TEST Dolo-650" vs "Paracetamol 650" scores 60.9 in both apps, not 53.8.
function partialRatio(a, b, swapped = false) {
  a = a.toLowerCase(); b = b.toLowerCase();
  const [s, l] = a.length <= b.length ? [a, b] : [b, a];
  if (!s.length) return l.length ? 0 : 100;
  const n = s.length, ratio = (w) => (200 * lcs(s, w)) / (n + w.length);
  let best = 0;
  for (let i = 1; i < n && best < 100; i++) best = Math.max(best, ratio(l.slice(0, i)));
  for (let i = 0; i <= l.length - n && best < 100; i++) best = Math.max(best, ratio(l.slice(i, i + n)));
  for (let i = l.length - n + 1; i < l.length && best < 100; i++) best = Math.max(best, ratio(l.slice(i)));
  if (a.length === b.length && !swapped) best = Math.max(best, partialRatio(b, a, true));
  return best;
}

function checkAlerts(batch, drug, alerts) {
  let rows = alerts.filter((r) => normBatch(r.batch) === normBatch(batch));
  if (drug) rows = rows.filter((r) => partialRatio(r.drug, drug) >= 60);
  return rows;
}

function verdict({ batch, expiry, expiryInfo, hits, confirmed, drug, labelsFound = true }) {
  if (!batch && !expiry && !drug && !labelsFound) {
    return ["NOT A MEDICINE STRIP", [
      "No batch number, expiry date, B.No/EXP label or medicine name was found. This does not look like " +
      "a medicine strip. Photograph the side of the strip where B.No and EXP are printed."]];
  }
  if (!batch || !expiry) return ["CANNOT_ASSESS", ["Batch or expiry could not be read. Retake the photo, or type them in."]];
  const flags = [];
  if (hits.length) {
    flags.push(`Batch matches ${hits.length} alert entr${hits.length === 1 ? "y" : "ies"}: ` +
      hits.map((h) => `${h.drug} (${h.alert_month}, ${h.alert_type})`).join("; "));
  }
  if (expiryInfo.expired) flags.push(`Expired on ${expiryInfo.expiry_date}.`);
  if (flags.length) return ["SUSPICIOUS", flags];
  const notes = [];
  if (!drug) notes.push("No medicine name was given, so the alert match used the batch number alone.");
  if (!confirmed) return ["UNCONFIRMED READ", ["Only one read supports the batch or expiry. Check them by eye.", ...notes]];
  return ["NO FLAGS FOUND", ["Not expired and not in the alert list checked.", ...notes]];
}

/* ---------------------------------------------------------------- data */

const data = { alerts: [], test: [], docs: [] };
const load = (f) => fetch(`data/${f}`).then((r) => (r.ok ? r.json() : []));
const ready = Promise.all([load("alerts.json"), load("alerts_test.json"), load("alert_docs.json")])
  .then(([a, t, d]) => { data.alerts = a; data.test = t; data.docs = d; renderArchive(); })
  .catch(() => { $("#archive-count").textContent = "The alert archive could not be loaded."; });

/* ---------------------------------------------------------------- OCR (Tesseract.js, on device) */

let workerPromise = null;
function getWorker(onProgress) {
  if (!workerPromise) {
    workerPromise = new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
      s.onload = res;
      s.onerror = () => rej(new Error("The text reader could not be downloaded. Check your connection, or type the values in."));
      document.head.appendChild(s);
    }).then(() => window.Tesseract.createWorker("eng", 1, {
      logger: (m) => { if (m.status === "recognizing text") onProgress.fn?.(m.progress); },
    }));
  }
  return workerPromise;
}
const progressHook = { fn: null };

// Pixel modes: "colour" as is, "grey" luminance, "ink" isolates violet/blue inkjet print
// (blue well above green), which is how most Indian strips stamp B.No / EXP.
const inkScore = (r, g, b) => (b - g) * 2.2 + (b - r) * 0.3;

function canvasFrom(img, { sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight, scale = 1, mode = "colour" } = {}) {
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(sw * scale));
  c.height = Math.max(1, Math.round(sh * scale));
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
  if (mode !== "colour") {
    const d = ctx.getImageData(0, 0, c.width, c.height), p = d.data;
    let lo = 255, hi = 0;
    for (let i = 0; i < p.length; i += 4) {
      const v = mode === "ink"
        ? 255 - Math.max(0, Math.min(255, inkScore(p[i], p[i + 1], p[i + 2])))
        : 0.299 * p[i] + 0.587 * p[i + 1] + 0.114 * p[i + 2];
      p[i] = v; lo = Math.min(lo, v); hi = Math.max(hi, v);
    }
    const k = hi > lo ? 255 / (hi - lo) : 1;                // stretch contrast
    for (let i = 0; i < p.length; i += 4) p[i] = p[i + 1] = p[i + 2] = (p[i] - lo) * k;
    ctx.putImageData(d, 0, 0);
  }
  return c;
}

// Find the stamped block by its ink colour: rows and columns dense in violet/blue pixels.
function findInkBox(img) {
  const s = 400 / img.naturalWidth;
  const c = canvasFrom(img, { scale: s });
  const { width: W, height: H } = c;
  const p = c.getContext("2d").getImageData(0, 0, W, H).data;
  const rows = new Array(H).fill(0), mask = new Uint8Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = (y * W + x) * 4, r = p[i], g = p[i + 1], b = p[i + 2];
    if (b - g > 45 && r - g > 5 && b > 90) { mask[y * W + x] = 1; rows[y]++; }
  }
  const minRow = Math.max(3, W * 0.02);
  const bands = [];
  let start = -1, gap = 0;
  for (let y = 0; y <= H; y++) {                            // bands of inky rows (small gaps allowed)
    if (y < H && rows[y] >= minRow) { if (start < 0) start = y; gap = 0; }
    else if (start >= 0 && (++gap > 6 || y === H)) {
      const end = y - gap;
      bands.push({ y0: start, y1: end, ink: rows.slice(start, end + 1).reduce((a, b) => a + b, 0) });
      start = -1; gap = 0;
    }
  }
  if (!bands.length) return null;
  // The stamp is usually 2-3 lines (B.No, MFG, EXP) with wider gaps between them than inside a line.
  // Start from the inkiest band and take in neighbouring bands that sit within about two line-heights.
  let bi = bands.reduce((a, b, i) => (b.ink > bands[a].ink ? i : a), 0);
  let best = { ...bands[bi] }, lo = bi, hi = bi;
  const lineH = Math.max(6, best.y1 - best.y0);
  const near = (b, gapPx) => gapPx <= lineH * 2 && b.ink >= bands[bi].ink * 0.2 && (b.y1 - b.y0) >= lineH * 0.4;
  while (lo > 0 && near(bands[lo - 1], best.y0 - bands[lo - 1].y1)) { lo--; best.y0 = bands[lo].y0; best.ink += bands[lo].ink; }
  while (hi < bands.length - 1 && near(bands[hi + 1], bands[hi + 1].y0 - best.y1)) { hi++; best.y1 = bands[hi].y1; best.ink += bands[hi].ink; }
  if (!best || best.y1 - best.y0 < 8 || best.ink < 150) return null;
  const cols = new Array(W).fill(0);
  for (let y = best.y0; y <= best.y1; y++) for (let x = 0; x < W; x++) cols[x] += mask[y * W + x];
  const xs = cols.map((v, x) => (v >= 2 ? x : -1)).filter((x) => x >= 0);
  const x0 = xs[0], x1 = xs[xs.length - 1];
  if (x1 - x0 < 40) return null;
  const pad = Math.max((best.y1 - best.y0) * 0.25, lo === hi ? 0 : lineH * 0.6);
  const sx = Math.max(0, (x0 - 12) / s), sy = Math.max(0, (best.y0 - pad) / s);
  return { sx, sy, sw: Math.min(img.naturalWidth, (x1 + 12) / s) - sx, sh: Math.min(img.naturalHeight, (best.y1 + pad) / s) - sy };
}

function consensus(reads) {
  if (!reads.length) return [null, 0];
  const counts = new Map();
  for (const r of reads) counts.set(r.key, (counts.get(r.key) || 0) + 1);
  const [key, votes] = [...counts.entries()].sort((a, b) => b[1] - a[1])[0];
  return [reads.find((r) => r.key === key).value, votes];
}

async function readStrip(img, onStep) {
  const worker = await getWorker(progressHook);
  const W = img.naturalWidth, H = img.naturalHeight;
  const fitScale = Math.min(2.5, 1800 / W);
  const trace = [];
  const batchReads = [], expiryReads = [];
  let labelsFound = false;
  const take = (name, text) => {
    if (ANCHOR.test(text.toUpperCase())) labelsFound = true;
    // Stamps are printed in capitals, so a lowercase "l" in a read is the digit 1 misread
    // (uppercasing it would turn it into the letter L).
    const b = findBatch(text.replace(/l/g, "1")), e = findExpiry(text);
    const eValid = !!e && yearOk(e[1]);
    trace.push(`${name}: batch=${b ?? "none"}, expiry=${e ? e.join(" ") : "none"}${e && !eValid ? " (year out of range)" : ""}`);
    if (b) batchReads.push({ key: normBatch(b), value: b });
    if (eValid) expiryReads.push({ key: e.join(" "), value: e });
  };
  const done = () => consensus(batchReads)[1] >= 2 && consensus(expiryReads)[1] >= 2;

  // 1. where is the stamp? By ink colour first; else by the B.No/MFG/EXP words (like auto_crop in core/ocr.py)
  let crop = findInkBox(img), cropSrc = crop && "ink-colour crop around the stamp";
  let firstText = null;
  if (!crop) {
    onStep(0, "Looking for the B.No and EXP lines");
    await worker.setParameters({ tessedit_pageseg_mode: "3" });
    const first = await worker.recognize(canvasFrom(img, { scale: fitScale }));
    firstText = first.data.text;
    const anchors = (first.data.lines || []).filter((l) => ANCHOR.test(l.text.toUpperCase()));
    if (anchors.length) {
      const lineH = Math.max(...anchors.map((l) => l.bbox.y1 - l.bbox.y0));
      const x0 = Math.max(0, Math.min(...anchors.map((l) => l.bbox.x0)) / fitScale - 10);
      const x1 = Math.min(W, Math.max(...anchors.map((l) => l.bbox.x1)) / fitScale + 10);
      const y0 = Math.max(0, (Math.min(...anchors.map((l) => l.bbox.y0)) - lineH) / fitScale);
      const y1 = Math.min(H, (Math.max(...anchors.map((l) => l.bbox.y1)) + lineH) / fitScale);
      if (x1 - x0 >= 50 && y1 - y0 >= 20) { crop = { sx: x0, sy: y0, sw: x1 - x0, sh: y1 - y0 }; cropSrc = "crop around the B.No / EXP words"; }
    }
  }
  if (!crop) { crop = { sx: 0, sy: H * 0.72, sw: W, sh: H * 0.21 }; cropSrc = "fixed fallback crop (stamp not found)"; }
  trace.push(`crop used: ${cropSrc}`);
  if (firstText !== null) take("full photo", firstText);

  // 2. read the crop several ways until two reads agree on both batch and expiry
  const to = (px) => Math.min(3, px / crop.sw);
  const rows = { sx: 0, sy: crop.sy, sw: W, sh: crop.sh };
  const tries = [
    ["crop, ink only", () => canvasFrom(img, { ...crop, scale: to(1400), mode: "ink" }), "6"],
    // the same lines across the whole photo width: heavy ink that prints near-black at the end
    // of a line falls outside the colour crop, and a crop edge through a second column confuses the reader
    ["stamp lines, full width, grey", () => canvasFrom(img, { ...rows, scale: Math.min(3, 1400 / W), mode: "grey" }), "6"],
    ["stamp lines, full width, colour", () => canvasFrom(img, { ...rows, scale: Math.min(3, 1600 / W) }), "6"],
    ["crop, ink only, larger", () => canvasFrom(img, { ...crop, scale: to(1800), mode: "ink" }), "6"],
    ["crop, ink only, smaller", () => canvasFrom(img, { ...crop, scale: to(1100), mode: "ink" }), "6"],
    ["crop, ink only, largest", () => canvasFrom(img, { ...crop, scale: to(2200), mode: "ink" }), "6"],
    ["crop, grey ×3", () => canvasFrom(img, { ...crop, scale: to(crop.sw * 3), mode: "grey" }), "6"],
    ["crop, colour", () => canvasFrom(img, { ...crop, scale: to(1500) }), "6"],
    ["full photo, grey", () => canvasFrom(img, { scale: fitScale, mode: "grey" }), "3"],
  ];
  const offset = firstText !== null ? 1 : 0, total = tries.length + offset;
  for (let i = 0; i < tries.length && !done(); i++) {
    onStep(i + offset, `Reading pass ${i + 1 + offset} of ${total}: ${tries[i][0]}`, total);
    await worker.setParameters({ tessedit_pageseg_mode: tries[i][2] });
    const r = await worker.recognize(tries[i][1]());
    take(tries[i][0], r.data.text);
  }

  const [batch, bVotes] = consensus(batchReads);
  const [expiry, eVotes] = consensus(expiryReads);
  return { batch, bVotes, expiry, eVotes, trace, labelsFound };
}

/* ---------------------------------------------------------------- UI */

const form = $("#strip-form");
const f = { batch: $("#batch"), month: $("#exp-month"), year: $("#exp-year"), drug: $("#drug"), test: $("#test-list") };
let lastRead = null;           // OCR result whose values are still in the boxes, untouched

for (const el of [f.batch, f.month, f.year]) {
  el.addEventListener("input", () => { lastRead = null; clearError(el); });
}

function setError(el, errEl, msg) {
  el.setAttribute("aria-invalid", "true");
  errEl.textContent = msg; errEl.hidden = false;
}
function clearError(el) {
  el.removeAttribute("aria-invalid");
  if (el === f.batch) $("#batch-err").hidden = true;
  else if (!f.month.hasAttribute("aria-invalid") && !f.year.hasAttribute("aria-invalid")) $("#exp-err").hidden = true;
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const batch = f.batch.value.trim().toUpperCase().replace(/\s+/g, "");
  const mon = f.month.value, year = f.year.value.trim();
  let firstBad = null;
  for (const el of [f.batch, f.month, f.year]) el.removeAttribute("aria-invalid");
  $("#batch-err").hidden = $("#exp-err").hidden = true;

  if (!/^[A-Z0-9]{5,}$/.test(batch)) {
    setError(f.batch, $("#batch-err"), batch ? "A batch number is at least 5 letters or digits, with no symbols." : "Type the batch number printed after B.No, or read it from a photo.");
    firstBad = f.batch;
  }
  if (!mon || !/^\d{4}$/.test(year) || +year < 2000 || +year > 2099) {
    const el = !mon ? f.month : f.year;
    setError(el, $("#exp-err"), !mon ? "Choose the expiry month." : "Type the expiry year with four digits, like 2030.");
    if (mon) f.month.removeAttribute("aria-invalid");
    firstBad = firstBad || el;
  }
  if (firstBad) { firstBad.focus(); return; }

  await ready;
  const fromPhoto = lastRead && lastRead.batch && normBatch(lastRead.batch) === normBatch(batch);
  // Website-only rule for typed input: almost every batch number has a digit, so one without
  // any is more likely a typo or a test than a real batch. Photo reads keep core/ rules.
  const typo = !fromPhoto && !/\d/.test(batch);
  showResult({
    batch, expiry: [mon, year], drug: f.drug.value.trim() || null, typo,
    confirmed: fromPhoto ? lastRead.bVotes >= 2 && lastRead.eVotes >= 2 : !typo,
    source: fromPhoto ? `photo (${lastRead.bVotes} and ${lastRead.eVotes} agreeing reads)` : "typed by you",
    trace: fromPhoto ? lastRead.trace : null,
  });
});

function showResult({ batch, expiry, drug, confirmed, source, trace, labelsFound = true, typo = false }) {
  const useTest = f.test.checked;
  const list = useTest ? data.test : data.alerts;
  const expiryInfo = expiry ? checkExpiry(expiry) : null;
  const hits = batch ? checkAlerts(batch, drug, list) : [];
  const [label, reasons] = verdict({ batch, expiry, expiryInfo, hits, confirmed, drug, labelsFound });
  const TYPO = `“${batch}” has no digits, which is unusual for a batch number. Check that you typed it exactly as printed after B.No.`;
  if (typo && label === "UNCONFIRMED READ") reasons[0] = TYPO;    // replaces "only one read" (nothing was read)
  else if (typo) reasons.push(TYPO);

  if (!useTest && batch && expiry) {
    reasons.push(`This page checked the hand-added alert list (${data.alerts.length ? data.alerts.length + " entries" : "empty for now"}). ` +
      "It did not search inside the CDSCO alert PDFs: the full app does that, or you can open them in the archive below.");
  }
  if (useTest) reasons.push("The synthetic test alert list was used. Its alert is made up, for demos only.");

  const card = $("#result");
  card.dataset.verdict = label;
  const pretty = label.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
  $("#verdict-text").textContent = pretty;
  $("#stamp-word").textContent = label.replace("_", " ");
  $("#stamp-icon").textContent = { "SUSPICIOUS": "▲", "NO FLAGS FOUND": "●", "UNCONFIRMED READ": "◐", "CANNOT_ASSESS": "■" }[label] || "✕";
  $("#result-time").textContent = new Date().toLocaleString();

  const dl = $("#read-values");
  dl.replaceChildren();
  const add = (k, v) => { const div = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd"); dt.textContent = k; dd.textContent = v; div.append(dt, dd); dl.append(div); };
  add("Batch (B.No.)", batch || "not read");
  add("Expiry", expiry ? `${expiry.join(" ")} (valid to ${expiryInfo.expiry_date})` : "not read");
  add("Medicine", drug || "not given");
  add("Read from", source);
  add("Alert list", useTest ? "synthetic test list" : "hand-added list");

  $("#reasons").replaceChildren(...reasons.map((r) => Object.assign(document.createElement("li"), { textContent: r })));
  $("#next-step").textContent = {
    "SUSPICIOUS": "Do not take this medicine. Show the strip to a pharmacist.",
    "NO FLAGS FOUND": "No warning signs in what was checked. If anything about the strip looks odd, ask a pharmacist.",
    "UNCONFIRMED READ": typo
      ? "Check the batch against the strip. If it really has no digits, no alert in the list checked matched it, but treat the result with care."
      : "Compare the values above with the strip. If they are right, press Screen this strip again to confirm.",
    "CANNOT_ASSESS": "Retake the photo closer and in better light, or type the batch and expiry into the boxes.",
    "NOT A MEDICINE STRIP": "Photograph the side of the strip where B.No and EXP are printed.",
  }[label];

  $("#trace-box").hidden = !trace;
  if (trace) $("#trace").replaceChildren(...trace.map((t) => Object.assign(document.createElement("li"), { textContent: t })));

  card.hidden = false;
  // restart the stamp animation
  const st = $("#stamp"); st.style.animation = "none"; void st.offsetWidth; st.style.animation = "";
  const h = $("#result-title");
  h.focus({ preventScroll: true });
  h.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

/* ---------- photo input ---------- */

const runBtn = $("#run"), sampleBtn = $("#use-sample"), input = $("#photo");

async function handleImage(src, alt, revoke) {
  const img = $("#preview-img");
  img.alt = alt;
  $("#preview-cap").textContent = alt;
  const photoErr = $("#photo-err");
  photoErr.hidden = true;
  try {
    await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = src; });
  } catch {
    if (revoke) URL.revokeObjectURL(src);
    img.removeAttribute("src");
    $("#preview").hidden = true;
    photoErr.textContent = "That file could not be opened as an image. Choose a JPG or PNG photo. " +
      "iPhone HEIC photos may not open in this browser: use Open the camera instead.";
    photoErr.hidden = false;
    return;
  }
  $("#preview").hidden = false;

  const prog = $("#ocr-progress"), bar = $("#ocr-bar"), lbl = $("#ocr-label");
  prog.hidden = false; bar.value = 0;
  runBtn.disabled = sampleBtn.disabled = input.disabled = camBtn.disabled = true;
  runBtn.setAttribute("aria-busy", "true");
  let step = 0, total = 5;
  progressHook.fn = (p) => { bar.value = Math.round(((step + p) / total) * 100); };
  lbl.textContent = "Downloading the text reader (first time only)…";
  try {
    const r = await readStrip(img, (i, msg, t) => { step = i; if (t) total = t; lbl.textContent = msg + "…"; });
    bar.value = 100;
    lbl.textContent = "Done reading.";
    f.batch.value = r.batch || "";
    f.month.value = r.expiry ? r.expiry[0] : "";
    f.year.value = r.expiry ? r.expiry[1] : "";
    for (const el of [f.batch, f.month, f.year]) el.removeAttribute("aria-invalid");
    $("#batch-err").hidden = $("#exp-err").hidden = true;
    lastRead = r;
    await ready;
    showResult({
      batch: r.batch, expiry: r.expiry, drug: f.drug.value.trim() || null,
      confirmed: r.bVotes >= 2 && r.eVotes >= 2,
      source: `photo (${r.bVotes} and ${r.eVotes} agreeing reads)`,
      trace: r.trace, labelsFound: r.labelsFound,
    });
  } catch (err) {
    lbl.textContent = err.message || "Reading failed. Type the values in instead.";
  } finally {
    progressHook.fn = null;
    runBtn.disabled = sampleBtn.disabled = input.disabled = camBtn.disabled = false;
    runBtn.removeAttribute("aria-busy");
    if (revoke) URL.revokeObjectURL(src);
  }
}

input.addEventListener("change", () => {
  const file = input.files && input.files[0];
  if (file) handleImage(URL.createObjectURL(file), `Your photo: ${file.name}`, true);
  input.value = "";
});

/* ---------- live camera (getUserMedia), with the phone's camera app as a fallback ---------- */

const camBtn = $("#open-camera"), dlg = $("#camera-dialog"), video = $("#camera-video");
const capture = $("#photo-capture"), camStatus = $("#camera-status"), flipBtn = $("#camera-flip");
let stream = null, facing = "environment";

function stopStream() {
  if (stream) stream.getTracks().forEach((t) => t.stop());
  stream = null; video.srcObject = null;
}

function cameraFailed(msg) {
  $("#camera-msg").textContent = msg;
  $("#camera-help").hidden = false;
  capture.focus();                       // its label shows the focus ring
}

async function startStream() {
  stopStream();
  stream = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false,
  });
  video.srcObject = stream;
  await video.play().catch(() => {});
}

camBtn.addEventListener("click", async () => {
  $("#camera-help").hidden = true;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    cameraFailed("This browser can't show a live camera here.");
    return;
  }
  camBtn.disabled = true;
  camStatus.textContent = "Starting the camera…";
  try {
    await startStream();
    dlg.showModal();
    camStatus.textContent = "";
    $("#camera-shoot").focus();
    const cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
    flipBtn.hidden = cams.length < 2;
  } catch (err) {
    stopStream();
    cameraFailed({
      NotAllowedError: "Camera permission is blocked. Allow the camera for this site in your browser's settings (the icon next to the address), then try again.",
      SecurityError: "Camera permission is blocked. Allow the camera for this site in your browser's settings, then try again.",
      NotFoundError: "No camera was found on this device.",
      OverconstrainedError: "No camera was found on this device.",
      NotReadableError: "The camera is being used by another app. Close that app, then try again.",
      AbortError: "The camera could not start. Try again.",
    }[err.name] || "The camera could not start.");
  } finally {
    camBtn.disabled = false;
  }
});

flipBtn.addEventListener("click", async () => {
  facing = facing === "environment" ? "user" : "environment";
  try { await startStream(); camStatus.textContent = facing === "user" ? "Front camera" : "Back camera"; }
  catch { camStatus.textContent = "Could not switch camera."; }
});

$("#camera-shoot").addEventListener("click", () => {
  if (!video.videoWidth) { camStatus.textContent = "The camera is not ready yet. Try again in a moment."; return; }
  const c = document.createElement("canvas");
  c.width = video.videoWidth; c.height = video.videoHeight;
  c.getContext("2d").drawImage(video, 0, 0);
  dlg.close();
  c.toBlob((blob) => {
    if (blob) handleImage(URL.createObjectURL(blob), "Your photo from the camera", true);
  }, "image/jpeg", 0.95);
});

$("#camera-cancel").addEventListener("click", () => dlg.close());
dlg.addEventListener("close", () => { stopStream(); camStatus.textContent = ""; camBtn.focus(); });

capture.addEventListener("change", () => {
  const file = capture.files && capture.files[0];
  if (file) { $("#camera-help").hidden = true; handleImage(URL.createObjectURL(file), "Your photo from the camera", true); }
  capture.value = "";
});

sampleBtn.addEventListener("click", () => {
  f.drug.value = f.drug.value || "Dolo-650";
  handleImage("sample-strip.jpg", "Sample photo: the back of a Dolo-650 strip, stamped B.No. DOBS4590, MFG SEP 2026, EXP AUG 2030", false);
});

const dz = $("#dropzone");
["dragenter", "dragover"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.add("is-over"); }));
["dragleave", "drop"].forEach((t) => dz.addEventListener(t, () => dz.classList.remove("is-over")));
dz.addEventListener("drop", (e) => {
  e.preventDefault();
  const file = [...(e.dataTransfer?.files || [])].find((x) => x.type.startsWith("image/"));
  if (file && !input.disabled) handleImage(URL.createObjectURL(file), `Your photo: ${file.name}`, true);
});

/* ---------- archive ---------- */

const MONTH_ABBR = { Jan: 0, Feb: 1, Mar: 2, Apr: 3, May: 4, Jun: 5, Jul: 6, Aug: 7, Sep: 8, Oct: 9, Nov: 10, Dec: 11 };
const docDate = (p) => { const [y, m, d] = p.split("-"); return new Date(+y, MONTH_ABBR[m] ?? 0, +d); };

function renderArchive() {
  const q = $("#archive-filter").value.trim().toLowerCase();
  const words = q.split(/\s+/).filter(Boolean);
  const docs = [...data.docs]
    .sort((a, b) => docDate(b.published) - docDate(a.published))
    .filter((d) => words.every((w) => `${d.title} ${d.published}`.toLowerCase().includes(w)));
  const ul = $("#archive-list");
  ul.replaceChildren(...docs.map((d) => {
    const li = document.createElement("li");
    const t = document.createElement("time");
    const dt = docDate(d.published);
    t.dateTime = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
    t.textContent = d.published.replace(/-/g, " ");
    const span = document.createElement("span");
    const a = document.createElement("a");
    a.href = d.url; a.textContent = d.title; a.rel = "noopener";
    span.append(a);
    const sr = document.createElement("span"); sr.className = "visually-hidden"; sr.textContent = " (PDF on cdsco.gov.in)";
    span.append(sr);
    if (/spurious/i.test(d.title)) span.append(Object.assign(document.createElement("span"), { className: "tag spurious", textContent: "spurious" }));
    if (/state/i.test(d.title)) span.append(Object.assign(document.createElement("span"), { className: "tag state", textContent: "state labs" }));
    li.append(t, span);
    return li;
  }));
  $("#archive-count").textContent = `Showing ${docs.length} of ${data.docs.length} documents`;
}
$("#archive-filter").addEventListener("input", renderArchive);
