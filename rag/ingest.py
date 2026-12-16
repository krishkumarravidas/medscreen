"""Build the RAG vector database from the CDSCO alert PDFs.

  PDFs (data/alert_docs)  ->  text  ->  one chunk per alert row  ->  embeddings  ->  Chroma (data/chroma)

Run after rag.download_alerts, and again whenever new PDFs are downloaded:
    python -m rag.ingest
"""
import csv
import os
import re
import sys
from pypdf import PdfReader
from config import ALERT_DOCS_DIR
from rag.retrieve import embed, get_collection

sys.stdout.reconfigure(encoding="utf-8")
ROW_START = re.compile(r"(?m)^\s*(\d{1,4})\s*\.\s+(?=[A-Za-z(])")   # "12.  Gentamicin Injection ..."
MAX_CHARS = 1500     # longer pieces are cut, so one chunk = roughly one alert row
BATCH = 64           # how many chunks to embed per call

def pdf_text_with_pages(path):
    """All text of a PDF, plus where each page starts (to know a chunk's page number)."""
    text, starts = "", []
    for page in PdfReader(path).pages:
        starts.append(len(text))
        text += (page.extract_text() or "") + "\n"
    return text, starts

def page_of(offset, starts):
    return sum(1 for s in starts if s <= offset)

def chunks_for(path):
    text, starts = pdf_text_with_pages(path)
    marks = [m.start() for m in ROW_START.finditer(text)]
    if len(marks) < 3:                               # not a table of numbered rows: cut by size
        marks = list(range(0, len(text), MAX_CHARS))
    out = []
    for a, b in zip(marks, marks[1:] + [len(text)]):
        piece = " ".join(text[a:b].split())          # one line, single spaces
        for i in range(0, len(piece), MAX_CHARS):
            part = piece[i:i + MAX_CHARS]
            if len(part) > 40:
                out.append((part, page_of(a, starts)))
    return out

def main():
    with open(os.path.join(ALERT_DOCS_DIR, "index.csv"), encoding="utf-8") as f:
        docs = list(csv.DictReader(f))
    col = get_collection(reset=True)                 # rebuild from scratch each time

    ids, texts, metas = [], [], []
    for d in docs:
        path = os.path.join(ALERT_DOCS_DIR, d["file"])
        try:
            pieces = chunks_for(path)
        except Exception as e:
            print("  could not read", d["file"], "-", e)
            continue
        for n, (text, page) in enumerate(pieces):
            ids.append(f"{d['file']}#{n}")
            texts.append(text)
            metas.append({"title": d["title"], "published": d["published"],
                          "url": d["url"], "file": d["file"], "page": page})
        print(f"  {len(pieces):4} chunks  {d['file'][:70]}")

    print(f"embedding {len(texts)} chunks with Ollama...")
    for i in range(0, len(texts), BATCH):
        col.add(ids=ids[i:i + BATCH], documents=texts[i:i + BATCH],
                metadatas=metas[i:i + BATCH], embeddings=embed(texts[i:i + BATCH], "document"))
        print(f"  {min(i + BATCH, len(texts))}/{len(texts)}", end="\r")
    print(f"\nsaved {col.count()} chunks to the vector database")

if __name__ == "__main__":
    main()
