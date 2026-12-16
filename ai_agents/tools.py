"""The TOOLS the agents can call (@function_tool).

Each tool reads what it needs from the shared context, calls the real (non-AI) code in
core/ or rag/, saves the result in the context and logs a line to the trace.
"""
from agents import function_tool, RunContextWrapper
from core.context import ScreenCtx
from core.ocr import read_strip
from core.checks import (load_medicines,
                         identify_drug as _identify_drug,
                         check_expiry as _check_expiry,
                         check_alerts as _check_alerts)
from rag import retrieve as rag
from guardrails.rag_batch_check import medicine_words, is_verified

MEDS = load_medicines()
MEDS_BY_NAME = dict(zip(MEDS["name"], MEDS["composition"]))

@function_tool
def read_strip_fields(ctx: RunContextWrapper[ScreenCtx]) -> dict:
    """Read the batch number and expiry date from the medicine strip photo. Always call this first."""
    c = ctx.context
    if c.status:   # already read: OCR is slow and reading again gives the same answer
        return {"batch": c.batch, "expiry": c.expiry, "status": c.status,
                "note": "Already read. Do not call read_strip_fields again."}
    r = read_strip(c.image)
    c.batch, c.expiry, c.status = r["batch"], r["expiry"], r["status"]
    c.labels_found = r["labels_found"]
    c.trace.append(f"read_strip_fields -> batch={c.batch}, expiry={c.expiry}, status={c.status}, "
                   f"B.No/EXP labels seen={c.labels_found}")
    return {"batch": c.batch, "expiry": c.expiry, "status": c.status}

@function_tool
def identify_drug(ctx: RunContextWrapper[ScreenCtx]) -> dict:
    """Find which medicine this is by matching text on the strip against the reference list."""
    c = ctx.context
    if c.drug_checked:
        return {"drug": c.drug, "match_score": c.drug_score, "note": "Already checked."}
    name, score = _identify_drug(c.image, MEDS)
    c.drug = name if score >= 85 else None
    c.drug_score = score
    c.drug_checked = True
    c.trace.append(f"identify_drug -> {c.drug} (score {score})")
    return {"drug": c.drug, "match_score": score}

@function_tool
def check_expiry(ctx: RunContextWrapper[ScreenCtx]) -> dict:
    """Check whether the expiry date that was read has already passed."""
    c = ctx.context
    if not c.expiry:
        return {"error": "no expiry date was read"}
    c.expiry_info = _check_expiry(c.expiry)
    c.trace.append(f"check_expiry -> {c.expiry_info}")
    return c.expiry_info

@function_tool
def check_alerts(ctx: RunContextWrapper[ScreenCtx]) -> dict:
    """Look up the batch number in the regulator alert list."""
    c = ctx.context
    if not c.batch:
        return {"error": "no batch number was read"}
    c.alert_hits = _check_alerts(c.batch, c.drug, c.alerts_path)
    c.trace.append(f"check_alerts -> {len(c.alert_hits)} match(es)")
    return {"alert_matches": len(c.alert_hits), "matches": c.alert_hits}

# ---------- RAG over the CDSCO alert documents ----------
def check_alert_documents(c: ScreenCtx) -> dict:
    """Retrieve from the vector DB, then apply the RAG guardrail. Plain function so the
    safety net in ai_agents/orchestrator.py can run it too."""
    if c.docs_checked:
        return {"note": "Already checked.", "verified_alert_rows": len(c.doc_hits)}
    c.docs_checked = True
    if not rag.is_ready():
        c.trace.append("search_alert_documents -> vector DB is empty: run "
                       "python -m rag.download_alerts and python -m rag.ingest")
        return {"error": "alert documents have not been ingested"}
    if not c.batch:
        return {"error": "no batch number was read"}

    # 1) exact batch search + RAG GUARDRAIL (guardrails/rag_batch_check.py): the batch must
    #    literally be in the row, and the medicine must be in the same row, before it counts
    words = medicine_words(c.drug, MEDS_BY_NAME.get(c.drug, ""))
    for hit in rag.exact_batch_hits(c.batch):
        row = {"row": hit["text"][:300], "document": hit["title"], "published": hit["published"],
               "page": hit["page"], "url": hit["url"]}
        if is_verified(hit["text"], words):
            c.doc_hits.append(row)
        else:
            c.doc_leads.append(row)      # same batch code, but could be another company's medicine

    # 2) meaning-based search: alerts for similar medicines (same ingredient), context only
    if c.drug:
        query = f"{c.drug} {MEDS_BY_NAME.get(c.drug, '')}"
        c.related_alerts = [
            {"row": s["text"][:200], "published": s["published"], "similarity": s["similarity"]}
            for s in rag.similar_alerts(query, k=5) if s["similarity"] >= 0.75]

    c.trace.append(f"search_alert_documents -> {len(c.doc_hits)} verified alert row(s), "
                   f"{len(c.doc_leads)} batch-only lead(s), {len(c.related_alerts)} related alert(s)")
    return {"verified_alert_rows": len(c.doc_hits), "batch_only_leads": len(c.doc_leads),
            "related_alerts_other_batches": len(c.related_alerts)}

@function_tool
def search_alert_documents(ctx: RunContextWrapper[ScreenCtx]) -> dict:
    """Search the official CDSCO drug-alert documents (NSQ / spurious lists) for this strip's batch and medicine. Call once, after the strip was read."""
    return check_alert_documents(ctx.context)
