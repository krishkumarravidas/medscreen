# MedScreen

Preliminary medicine-strip screening. Photograph the stamped batch/expiry area of a strip and the app
reads it, checks it against official CDSCO drug alerts, and explains the result. It never claims a
medicine is genuine or fake.

**Try it in your browser:** https://krishkumarravidas.github.io/medscreen/ (a lighter version,
see [Website](#website-github-pages) below)

Everything runs locally (Qwen3 in Ollama). The only outside service is Exa web search, through MCP.

## How it works
- **Multi-agent:** an Orchestrator agent calls a Reader agent (OCR + medicine name), plain check tools,
  a RAG search over CDSCO alert PDFs, and a Researcher agent (Exa web search via MCP).
  An Explainer agent writes the message for the user.
- **Fixed code rules decide the verdict**, never the AI: `SUSPICIOUS`, `NO FLAGS FOUND`,
  `UNCONFIRMED READ`, `CANNOT_ASSESS`, `NOT A MEDICINE STRIP`.
- **Guardrails:** photo check (input), safe wording (output), trusted-site filter (web), and a RAG
  check (an alert only counts if its row names the medicine).
- **RAG:** 52 official CDSCO NSQ/spurious alert PDFs (2024 – June 2025), one chunk per alert row,
  embedded with `nomic-embed-text` into Chroma.

Full explanation, with a folder map: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)

## Folders
| Folder | What is in it |
|---|---|
| `app.py`, `screen.py` | Streamlit page, and the same screening from the command line |
| `core/` | OCR, checks and verdict rules (no AI) |
| `ai_agents/` | the tools, the four agents, the orchestrator |
| `guardrails/` | one file per guardrail |
| `rag/` | download alert PDFs, build the vector DB, retrieval |
| `mcp_servers/` | Exa MCP connection |
| `data_prep/` | builds `data/medicines.csv` from the Kaggle Indian Medicine dataset |
| `dev_tools/` | run without AI, check the install |

## Setup
```
pip install -r requirements.txt
ollama pull qwen3
ollama pull nomic-embed-text
```
Create a `.env` file (never commit it):
```
MODEL_NAME=qwen3
OLLAMA_URL=http://localhost:11434/v1
EXA_API_KEY=your-exa-key
```
Build the alert database once (the PDFs and the database are not in git):
```
python -m rag.download_alerts
python -m rag.ingest
```

## Run
```
streamlit run app.py                                         # web app
python screen.py samples/strip1.jpg                          # command line, full agents
python screen.py samples/strip1.jpg data/alerts_test.csv     # demo a flagged result
python -m dev_tools.run_without_ai samples/strip1.jpg        # no LLM
```
Run every command from this folder. A full scan takes about 2–3 minutes on a local GPU.

## Website (GitHub Pages)
Live at **https://krishkumarravidas.github.io/medscreen/**

`site/` is a static version that runs entirely in the browser: Tesseract OCR reads the photo on the
device (it isolates the violet inkjet stamp by colour first), and the same expiry and verdict rules as
`core/checks.py` give the result. It checks the hand-added or test alert list and links the 52 CDSCO
alert PDFs; it has no AI agents, RAG search or web search. `.github/workflows/pages.yml` deploys it on
every push to `main` (Settings → Pages → Source must be set to **GitHub Actions**).
```
python site/build_data.py                                    # copy data/ and the sample into site/
python -m http.server -d site 8000                           # preview at http://localhost:8000
```

## Known gaps
- CDSCO alert PDFs stop at June 2025; newer alerts are only in CDSCO's online portal, not read yet.
- `data/alerts.csv` is for hand-added alerts and is empty; real alerts come from the RAG documents.
- `data/medicines.csv` comes from a Kaggle dataset of unverified origin – used to identify names only.
- Checks batch, expiry and official alerts only; it cannot detect a well-made fake with a valid batch.
- Preliminary screen only: confirm with a pharmacist or a drug-testing lab.
