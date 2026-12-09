import re
import sys
import json
from ollama import chat
from pipeline import read_strip
from tools import (load_medicines, verdict,
                   identify_drug as _identify_drug,
                   check_expiry as _check_expiry,
                   check_alerts as _check_alerts)

MODEL = "qwen3"
MEDS = load_medicines()
STATE = {}                       # what the tools have found so far
ALERTS = "data/alerts.csv"       # which alert list to use (set by run_agent)

# ---------- the toolbox the AI can use ----------
def read_strip_fields(image_path: str) -> dict:
    """Read the batch number and expiry date from the medicine strip photo. Always call this first.

    Args:
      image_path: path of the strip photo
    """
    r = read_strip(image_path)
    STATE.update(batch=r["batch"], expiry=r["expiry"], status=r["status"])
    return {"batch": r["batch"], "expiry": r["expiry"],
            "batch_votes": r["batch_votes"], "expiry_votes": r["expiry_votes"],
            "status": r["status"]}

def identify_drug(image_path: str) -> dict:
    """Find which medicine this is by matching text on the strip against the reference list. Call after read_strip_fields succeeded.

    Args:
      image_path: path of the strip photo
    """
    name, score = _identify_drug(image_path, MEDS)
    if score < 75:
        name = None
    STATE["drug"] = name
    return {"drug": name, "match_score": score}

def check_expiry() -> dict:
    """Check whether the expiry date that was read has already passed. Call after read_strip_fields succeeded."""
    if not STATE.get("expiry"):
        return {"error": "no expiry date was read"}
    STATE["expiry_info"] = _check_expiry(STATE["expiry"])
    return STATE["expiry_info"]

def check_alerts() -> dict:
    """Look up the batch number in the regulator alert list. Call after read_strip_fields succeeded."""
    if not STATE.get("batch"):
        return {"error": "no batch number was read"}
    hits = _check_alerts(STATE["batch"], STATE.get("drug"), ALERTS)
    STATE["alert_hits"] = hits
    return {"alert_matches": len(hits), "matches": hits}

TOOLS = [read_strip_fields, identify_drug, check_expiry, check_alerts]
REGISTRY = {f.__name__: f for f in TOOLS}

SYSTEM = (
    "You are a medicine-strip screening assistant. Use the tools to screen the strip photo. "
    "Always call read_strip_fields first. If the batch or expiry could not be read, "
    "stop calling tools. Otherwise call identify_drug, check_expiry and check_alerts. "
    "You must never decide whether a medicine is genuine or fake. "
    "When you have finished calling tools, reply with the single word DONE."
)

# ---------- the agent ----------
def run_agent(image, alerts_path="data/alerts.csv"):
    global ALERTS
    ALERTS = alerts_path
    STATE.clear()
    trace = []

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Screen the medicine strip photo at: {image}"},
    ]
    for step in range(1, 9):                      # at most 8 steps
        resp = chat(model=MODEL, messages=messages, tools=TOOLS)
        messages.append(resp.message)
        if not resp.message.tool_calls:
            break
        for call in resp.message.tool_calls:
            name = call.function.name
            args = dict(call.function.arguments)
            if "image_path" in args:
                args["image_path"] = image        # always use the real photo path
            fn = REGISTRY.get(name)
            try:
                result = fn(**args) if fn else {"error": f"unknown tool {name}"}
            except Exception as e:
                result = {"error": str(e)}
            trace.append(f"step {step}: AI called {name}({args}) -> {result}")
            messages.append({"role": "tool", "tool_name": name,
                             "content": json.dumps(result, default=str)})

    # mandatory checks: code guarantees these, whatever the AI did
    if STATE.get("expiry") and "expiry_info" not in STATE:
        trace.append("(AI skipped check_expiry - ran it anyway, it is mandatory)")
        STATE["expiry_info"] = _check_expiry(STATE["expiry"])
    if STATE.get("batch") and "alert_hits" not in STATE:
        trace.append("(AI skipped check_alerts - ran it anyway, it is mandatory)")
        STATE["alert_hits"] = _check_alerts(STATE["batch"], STATE.get("drug"), ALERTS)

    # verdict: fixed rules, not the AI
    confirmed = STATE.get("status", "").startswith("ALL FIELDS READ - CONFIRMED")
    label, reasons = verdict(STATE.get("batch"), STATE.get("expiry"),
                             STATE.get("expiry_info"), STATE.get("alert_hits", []),
                             confirmed, STATE.get("drug"))

    # the AI only explains
    facts = {"verdict": label, "reasons": reasons, "batch": STATE.get("batch"),
             "expiry": STATE.get("expiry"), "drug": STATE.get("drug")}
    explain = chat(model=MODEL, messages=[
        {"role": "system", "content":
            "Explain this medicine screening result to a customer in 2 or 3 simple sentences. "
            "Use only the facts given. Never say the medicine is genuine or fake. "
            "Never change the verdict. End by saying this is a preliminary screen and to confirm "
            "with a pharmacist or lab."},
        {"role": "user", "content": json.dumps(facts, default=str)},
    ]).message.content
    explain = re.sub(r"<think>.*?</think>", "", explain, flags=re.S).strip()

    return {"verdict": label, "reasons": reasons, "explanation": explain,
            "trace": trace, "state": dict(STATE)}

if __name__ == "__main__":
    image = sys.argv[1] if len(sys.argv) > 1 else "strip1.jpg"
    alerts = sys.argv[2] if len(sys.argv) > 2 else "data/alerts.csv"
    out = run_agent(image, alerts)
    print("=== AGENT TRACE ===")
    for line in out["trace"]:
        print(line)
    print("\n=== RESULT ===")
    print("verdict:", out["verdict"])
    for line in out["reasons"]:
        print(" -", line)
    print("\nexplanation:", out["explanation"])