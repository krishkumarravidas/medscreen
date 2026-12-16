from dataclasses import dataclass, field

@dataclass
class ScreenCtx:
    image: str                              # path of the photo being screened
    alerts_path: str = "data/alerts.csv"
    batch: str | None = None
    expiry: tuple | None = None             # e.g. ("DEC", "2027")
    status: str = ""                        # OCR confidence status from pipeline.py
    labels_found: bool = False              # OCR saw B.No / MFG / EXP words somewhere
    drug_checked: bool = False              # identify_drug has run
    drug: str | None = None
    drug_score: int = 0
    expiry_info: dict | None = None
    alert_hits: list | None = None
    research: str = ""                      # raw text from the Researcher agent
    docs_checked: bool = False              # RAG search over CDSCO alert PDFs has run
    doc_hits: list = field(default_factory=list)    # verified: batch AND medicine found in an alert row
    doc_leads: list = field(default_factory=list)   # batch found, medicine not confirmed (not in verdict)
    related_alerts: list = field(default_factory=list)  # similar medicines (same ingredient), other batches: context only
    verdict: str = ""
    reasons: list = field(default_factory=list)
    trace: list = field(default_factory=list)   # log of what happened, shown in the app