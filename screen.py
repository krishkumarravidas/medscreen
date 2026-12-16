"""Screen a strip photo from the command line (same as the app, printed as text).

Usage:
    python screen.py samples/strip1.jpg
    python screen.py samples/strip1.jpg data/alerts_test.csv     # with the synthetic test alert
"""
import sys
from ai_agents.orchestrator import run_screening

sys.stdout.reconfigure(encoding="utf-8")

image = sys.argv[1] if len(sys.argv) > 1 else "samples/strip1.jpg"
alerts = sys.argv[2] if len(sys.argv) > 2 else "data/alerts.csv"
out = run_screening(image, alerts)

print("=== TRACE ===")
for line in out["trace"]:
    print(line)
print("\n=== RESULT ===")
print("verdict:", out["verdict"])
for r in out["reasons"]:
    print(" -", r)
print("\nCDSCO alert rows for this batch (RAG, verified):")
for h in out["doc_hits"]:
    print(f"  [{h['published']} p{h['page']}] {h['row'][:150]}")
print("batch-only leads:", len(out["doc_leads"]),
      "| related alerts (similar medicines):", len(out["related_alerts"]))
print("\nweb leads:", out["research_leads"] or "none")
print("\nexplanation:", out["explanation"])
