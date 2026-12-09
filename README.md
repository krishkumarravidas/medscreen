# MedScreen

Preliminary medicine-strip screening. Photograph the stamped batch/expiry area of a strip and the app reads it, checks it, and explains the result. It never claims a medicine is genuine or fake.

## How it works
1. `pipeline.py` reads batch number and expiry with EasyOCR (several crops/zooms, needs 2 agreeing reads).
2. `tools.py` identifies the medicine (fuzzy match against `data/medicines.csv`), checks expiry, and checks the batch against `data/alerts.csv`.
3. `agent.py` lets a local LLM (Qwen3 via Ollama) call these tools. Fixed code rules decide the verdict (`SUSPICIOUS`, `NO FLAGS FOUND`, `UNCONFIRMED READ`, `CANNOT_ASSESS`); the LLM only explains it.
4. `app.py` is the Streamlit UI (camera or upload).

## Run
```
pip install -r requirements.txt
ollama pull qwen3
streamlit run app.py          # web app
python run_all.py strip1.jpg  # command line, no LLM
```
Tick "Use synthetic TEST alert list" in the app to demo a flagged result.

## Known gaps
- `data/alerts.csv` is empty (headers only); add real regulator alerts.
- `data/medicines.csv` has one row; `build_reference.py` can build a bigger list from a Kaggle dataset (set `SRC` first).
- Checks batch and expiry only; it cannot detect fakes with valid-looking batch numbers.
- Preliminary screen only: confirm with a pharmacist or lab.
