"""RAG GUARDRAIL: a CDSCO alert row that contains the strip's batch number only counts
(goes into the verdict) if the same row also names this medicine.

Batch codes are not unique across companies, so "same batch code" alone is only a lead.
"""
import re

def medicine_words(drug, composition):
    """Words that should appear in an alert row about this medicine:
    the brand word ("Dolo" from "Dolo-650") and the first ingredient ("Paracetamol")."""
    words = []
    brand = re.match(r"[A-Za-z]{3,}", drug or "")
    if brand:
        words.append(brand.group(0).lower())
    ingredient = re.match(r"[A-Za-z]{4,}", composition or "")
    if ingredient:
        words.append(ingredient.group(0).lower())
    return words

def is_verified(row_text, words):
    """True if the alert row mentions the medicine (brand or ingredient)."""
    return bool(words) and any(w in row_text.lower() for w in words)
