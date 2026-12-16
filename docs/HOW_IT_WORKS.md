# MedScreen: how it works

MedScreen is a **preliminary screening app for medicine strips**. You photograph the stamped
batch / expiry area of a strip, and the app:

1. reads the **batch number** and **expiry date** with OCR,
2. works out **which medicine** it is,
3. checks if it is **expired**,
4. checks the batch against a **regulator alert list**,
5. **searches the web** (Exa) for official recall / "Not of Standard Quality" alerts,
6. gives a **verdict** and a short plain-English **explanation**.

It **never** says a medicine is genuine or fake. It only says whether it found warning signs.

Everything runs **locally**: the AI model is **qwen3 running in Ollama** on this PC. The only
outside service is **Exa** (web search), reached through **MCP**.

---

## 0. Folder map

```
medscreen/
├─ app.py                  Streamlit page – start here:  streamlit run app.py
├─ screen.py               same screening from the command line:  python screen.py samples/strip1.jpg
├─ config.py               settings from .env (model, Ollama URL, Exa key, RAG paths)
├─ core/                   the "hands" – no AI
│   ├─ context.py          shared memory for one scan (ScreenCtx)
│   ├─ ocr.py              reads batch / expiry from the photo (EasyOCR + voting)
│   └─ checks.py           identify drug, expiry, alert list, VERDICT RULES
├─ ai_agents/              the "brain"
│   ├─ tools.py            @function_tool tools the agents call
│   ├─ definitions.py      the 4 agents: Orchestrator, Reader, Researcher, Explainer
│   └─ orchestrator.py     runs one screening: agents → safety net → verdict → explanation
├─ guardrails/             safety checks, one file each
│   ├─ photo_check.py      INPUT: readable, big enough, sharp
│   ├─ wording_check.py    OUTPUT: no genuine/fake/safe words, verdict stated
│   ├─ web_filter.py       Exa results only from trusted sites
│   └─ rag_batch_check.py  RAG hit only counts if the row names the medicine
├─ rag/                    official CDSCO alert documents
│   ├─ download_alerts.py  python -m rag.download_alerts   (PDFs → data/alert_docs/)
│   ├─ ingest.py           python -m rag.ingest            (PDFs → chunks → embeddings → data/chroma/)
│   └─ retrieve.py         exact batch search + embedding search
├─ mcp_servers/
│   └─ exa.py              connection to Exa's MCP server (web search)
├─ data_prep/
│   └─ build_medicines.py  python -m data_prep.build_medicines "<kaggle medicines.csv>"
├─ dev_tools/
│   ├─ run_without_ai.py   python -m dev_tools.run_without_ai samples/strip1.jpg
│   └─ check_install.py    python -m dev_tools.check_install
├─ data/                   medicines.csv, alerts.csv, alerts_test.csv, alert_docs/, chroma/
├─ samples/strip1.jpg      test photo
└─ docs/HOW_IT_WORKS.md    this file
```

Always run commands from the `medscreen` folder (files like `data/medicines.csv` are found from there).
Scripts inside folders are run with `python -m folder.file` (no `.py`).

---

## 1. The big picture

```
 Photo
   │
   ▼
 [INPUT GUARDRAIL]  is it a readable, big enough, sharp photo?   ──no──► CANNOT_ASSESS
   │ yes
   ▼
 ORCHESTRATOR agent  (the "manager" – decides which tool/agent to call next)
   ├──► READER agent        → read_strip_fields (OCR)  → identify_drug
   ├──► check_expiry        (plain tool)
   ├──► check_alerts        (plain tool)
   ├──► search_alert_documents ──► RAG: CDSCO alert PDFs in a Chroma vector DB
   └──► search_recalls ──► RESEARCHER agent ──► Exa MCP server (web search)
   │
   ▼
 SAFETY NET (code)   runs any check the AI forgot
   │
   ▼
 VERDICT (fixed rules in core/checks.py, NOT the AI)
   │
   ▼
 EXPLAINER agent  writes 2–3 sentences for the customer
   │
   ▼
 [OUTPUT GUARDRAIL] no "genuine/fake/safe to take", must state the verdict  ──fail──► fixed safe message
   │
   ▼
 Streamlit app shows: verdict, reasons, explanation, web leads, cropped area, agent trace
```

**The key design idea:** the AI is used where it is useful (deciding the order of steps,
searching the web, writing a friendly explanation), but **the verdict is decided by fixed code
rules**. A language model can be wrong or make things up, so it is never trusted with the
safety decision.

---

## 2. The concepts, mapped to this project

| Concept | What it means | Where it is in MedScreen |
|---|---|---|
| **LLM** | The language model that "thinks" | qwen3, running locally in Ollama |
| **Agent** | An LLM + instructions + tools, running in a loop: think → call a tool → read the result → repeat | `ai_agents/definitions.py` (4 agents) |
| **Tool** | A normal Python function the agent is allowed to call | `ai_agents/tools.py` (`@function_tool`) |
| **Multi-agent** | Several agents, each with one job, coordinated by a main agent | Orchestrator → Reader, Researcher; plus Explainer |
| **Agent as a tool** | One agent is handed to another agent as if it were a tool | `reader.as_tool(...)`, `search_recalls` |
| **Context** | Shared memory every agent and tool can read/write during one run | `core/context.py` (`ScreenCtx`) |
| **Guardrails** | Checks that stop bad input going in or bad output coming out | `guardrails/` (one file each) |
| **MCP** | A standard way to plug outside services into an agent as tools | Exa search server, connected in `mcp_servers/exa.py` |
| **.env** | File holding settings and secret keys, kept out of git | `.env` (model name, Ollama URL, Exa key) |
| **RAG** | Retrieving documents and giving them to the LLM | CDSCO alert PDFs → Chroma (`rag/ingest.py`, `rag/retrieve.py`, `search_alert_documents`) – see section 3b |

---

## 3. File by file

### Settings and setup

#### `.env` (secret, not in git)
Holds `MODEL_NAME=qwen3`, `OLLAMA_URL=http://localhost:11434/v1` and `EXA_API_KEY`.
Keeping keys here means they are never written in the code or uploaded to GitHub.

#### `.gitignore`
Tells git which files never to commit: `venv/`, `__pycache__/`, `.env`, the temporary images
`incoming.jpg` / `last_crop.jpg`, and zip files.

#### `requirements.txt`
The list of Python packages the project needs. `pip install -r requirements.txt` installs them all.
- `easyocr`, `opencv-python` – reading text from images, image processing
- `pandas`, `rapidfuzz` – reading CSV files, fuzzy text matching
- `streamlit` – the web app
- `openai-agents` – the Agents SDK (agents, tools, guardrails, MCP)
- `python-dotenv` – reads `.env`

#### `config.py`
Loads `.env` and connects the Agents SDK to **Ollama instead of OpenAI**.
- Ollama offers an OpenAI-compatible API at `http://localhost:11434/v1`, so we create an
  `AsyncOpenAI` client pointed at it. The `api_key="ollama"` is a dummy – Ollama ignores it.
- `MODEL` is the qwen3 model object every agent uses.
- `set_tracing_disabled(True)` stops the SDK trying to send logs to OpenAI.
- `TRUSTED_DOMAINS` is the list of official websites whose search results we are allowed to show.

**No OpenAI account is used anywhere.**

#### `core/context.py`
Defines `ScreenCtx`, the **shared memory for one screening**. It holds the photo path, which
alert list to use, and everything found so far: batch, expiry, OCR status, drug, expiry result,
alert matches, web research text, verdict, reasons, and a `trace` (a log of every step, shown in
the app).

Each scan gets its own new `ScreenCtx`, so two scans never mix up their data (the old version
used one global dictionary).

---

### The "hands": code that does the real work (no AI)

#### `core/ocr.py` – reading the strip (OCR)
- `auto_crop()` – runs EasyOCR on the whole photo, looks for the words **B.No / MFG / EXP**, and
  crops the photo around those lines. If it can't find them, it falls back to a fixed crop of the
  bottom part of the photo. The crop is saved as `last_crop.jpg` so the user can see what was read.
- `read_strip()` – reads the crop **up to 7 different ways** (colour, enlarged ×1.5 and ×3,
  greyscale, full photo, …). From each read it pulls out the batch (`find_batch`) and expiry
  (`find_expiry`) using regular expressions.
- **Voting:** a value only counts as *confirmed* when **at least 2 reads agree**. This protects
  against OCR mistakes like reading `0` as `O`.
- It returns the batch, expiry, how many reads agreed, and a status:
  `ALL FIELDS READ - CONFIRMED`, `READ BUT UNCONFIRMED`, `PARTIAL`, or `CANNOT_ASSESS`.
- `find_expiry` also handles a misread "EXP" label: if two dates are on the strip (MFG and EXP),
  the later one is taken as the expiry.

#### `core/checks.py` – the checks and the verdict rules
- `load_medicines()` – loads `data/medicines.csv` (the reference list of known medicines).
- `identify_drug()` – reads all text on the photo and **fuzzy-matches** it against the medicine
  names (rapidfuzz). Returns the best name and a score out of 100.
- `check_expiry()` – a strip marked "AUG 2030" is valid until **the last day** of that month.
  Returns that date and whether it has passed.
- `check_alerts()` – looks for the batch in the alert CSV (treating `O` and `0` as the same), and
  if the drug is known, also checks the drug name matches.
- `verdict()` – **the fixed rules that decide the result:**

| Situation | Verdict |
|---|---|
| No batch, no expiry, no B.No/EXP label and no known medicine name | **NOT A MEDICINE STRIP** – photo is of something else |
| Batch or expiry could not be read | **CANNOT_ASSESS** – retake the photo |
| Batch is in the alert list, or the medicine is expired | **SUSPICIOUS** |
| Readings were not confirmed by 2+ reads | **UNCONFIRMED READ** – check by hand |
| Otherwise | **NO FLAGS FOUND** |

#### `data/`
- `medicines.csv` – 202,967 tablet/capsule medicines, cleaned from the Kaggle Indian Medicine Master Dataset by `data_prep/build_medicines.py` (Dolo-650 is the hand-checked row at the top).
- `alerts.csv` – real regulator alerts (currently **empty** – to be filled).
- `alerts_test.csv` – one **made-up** alert row (batch `DOBS4590`) used for demos and testing.

---

### The "brain": agents

#### `ai_agents/tools.py` – the tools the agents can call
Wraps the functions from `core/ocr.py` and `core/checks.py` with **`@function_tool`**, which turns a
Python function into a tool the AI can call. The SDK uses the function's **docstring** as the
tool's description, so the AI knows what it does and when to call it.

The four tools: `read_strip_fields`, `identify_drug`, `check_expiry`, `check_alerts`.

Each tool:
1. reads what it needs from the context (e.g. the photo path) – so the AI can't pass a wrong path,
2. calls the real function,
3. saves the result into the context and writes a line to the trace,
4. returns a short result to the AI.

`identify_drug` only accepts a match if the score is **85 or more** (raised from 75 once the list grew to 203k names, so smudged text can't match a wrong brand); otherwise the drug is "unknown".

#### `ai_agents/definitions.py` – the four agents
`build_agents()` creates them (it is a function because the Researcher needs the live Exa
connection, which only exists while a scan is running).

| Agent | Job | Tools it has |
|---|---|---|
| **Reader** | Read the strip, then identify the medicine | `read_strip_fields`, `identify_drug` |
| **Researcher** | Search the web for official recall / NSQ alerts; reply as `url | finding | batch mentioned` lines, or `NOTHING FOUND` | Exa's `web_search_exa` (via MCP) |
| **Orchestrator** (main agent) | Decide the order: read → check expiry → check alerts → research → reply DONE | Reader (as a tool), `check_expiry`, `check_alerts`, `search_recalls` |
| **Explainer** | Write 2–3 simple sentences for the customer, starting with "Result: <verdict>." | none |

Two multi-agent patterns are used:
- **Agent as a tool:** `reader.as_tool(...)` – the Orchestrator calls the whole Reader agent like a
  single tool.
- **Agent inside a tool:** `search_recalls` is a tool that starts the Researcher agent with
  `Runner.run(...)` and saves its answer into the context.

The input guardrail is attached to the **Orchestrator**; the output guardrail to the **Explainer**.
Every agent's instructions end with `/no_think`, which tells qwen3 to skip its long hidden
"thinking" step – much faster.

#### `guardrails/` – the safety checks
One file per guardrail. All four are plain code, not AI, because code checks can't be talked out of their rules.

1. **Input guardrail – `guardrails/photo_check.py` → `photo_guardrail`** (`@input_guardrail`)
   Before anything runs, checks the photo can be opened, is at least 300 px on its shortest side,
   and is sharp enough (Laplacian variance ≥ `MIN_SHARPNESS`; low = blurry). If not, it "trips" and
   the scan stops with CANNOT_ASSESS and a retake message.
2. **Output guardrail – `guardrails/wording_check.py` → `safe_wording_guardrail`** (`@output_guardrail`)
   Checks the Explainer's text: it must **not** contain *genuine, fake, counterfeit, authentic,
   original, safe to take, guaranteed*, and it **must** state the verdict. If it fails, the app
   shows a fixed safe message instead.
3. **Web results filter – `guardrails/web_filter.py` → `filter_research`**
   Keeps only Researcher lines whose link is on a **trusted domain** (cdsco.gov.in, who.int, …).
   Even then these are shown as *leads to check* and **never change the verdict** – a web page can
   be wrong or out of date.
4. **RAG guardrail – `guardrails/rag_batch_check.py`**
   A CDSCO alert row with the strip's batch only counts if the same row names the medicine
   (see section 3b).

`strip_think()` (in `wording_check.py`) removes any `<think>…</think>` text qwen3 might add.

#### `ai_agents/orchestrator.py` – runs one complete screening (the main agent code)
`screen(image, alerts_path)` does this, in order:

1. **Create the context** for this scan.
2. **Connect to Exa over MCP** (`MCPServerStreamableHttp`). Only the search tool is allowed
   (`tool_filter`). If there is no key or no internet, research is skipped – the app still works.
3. **Run the Orchestrator** with `Runner.run(...)` (max 12 turns). If the input guardrail trips,
   stop and return CANNOT_ASSESS with the reason.
4. **Safety net:** if the AI skipped reading the strip, checking expiry or checking alerts, the
   code does it anyway. These checks are mandatory.
5. **Verdict** from `verdict()` in `core/checks.py` – fixed rules.
6. **Filter the web research** through `filter_research`.
7. **Run the Explainer**; if the output guardrail trips or it errors, use the fixed fallback message.
8. Return everything: verdict, reasons, explanation, web leads, trace, and what was read.

`run_screening()` is a normal (non-async) wrapper so Streamlit can call it. Running the file
directly (`python screen.py samples/strip1.jpg data/alerts_test.csv`) prints the trace and result.

---

### The user interface

#### `app.py` – the Streamlit web page
- Checkbox to use the **synthetic test alert list** (for demos).
- Take a photo with the **camera** or **upload** one; it is saved as `incoming.jpg`.
- Calls `run_screening()` and shows:
  - the verdict in red (SUSPICIOUS), green (NO FLAGS FOUND) or yellow (anything else),
  - the reasons and the explanation,
  - official CDSCO alert rows matching this batch (RAG), with a link to the PDF,
  - same-batch-code rows for a different medicine (leads only),
  - alerts for similar medicines – same ingredient, other batches (context only),
  - official web results to check (if any),
  - the cropped area that was read,
  - the batch / expiry / drug that were found,
  - "What the agents did" – the full trace.
- Always ends with: *Preliminary screening only. It cannot confirm a medicine is genuine.*

Start it with `streamlit run app.py`.

---

## 3b. RAG: the official alert documents

**What RAG means here:** instead of the AI guessing whether a batch was ever flagged, the app
**retrieves** the matching rows from CDSCO's official alert documents, **augments** the
Explainer's input with those rows, and the Explainer **generates** its message from them.

```
 BUILT ONCE (offline)                                  EVERY SCAN (online)
 ────────────────────                                  ───────────────────
 cdsco.gov.in                                          Reader found drug + batch
   │ python -m rag.download_alerts                        │
   ▼                                                      ▼
 data/alert_docs/*.pdf  (52 monthly NSQ/spurious lists)  search_alert_documents tool
   │ python -m rag.ingest                                 ├─ 1) exact batch search  ──► rows containing the batch
   │  - pypdf: PDF → text                                 │        │ RAG GUARDRAIL: medicine (brand or ingredient)
   │  - split: one chunk per alert row                    │        │ must be in the same row
   │  - nomic-embed-text (Ollama): chunk → vector         │        ├─ yes → VERIFIED HIT → counts in verdict (SUSPICIOUS)
   ▼                                                      │        └─ no  → lead only, shown but not in verdict
 data/chroma/  (1,781 chunks + vectors)  ◄────────────────┤
                                                          └─ 2) meaning search (embeddings) ──► alerts for similar
                                                                   medicines (same ingredient) – context for the Explainer
```

### Files

| File | What it does |
|---|---|
| `rag/download_alerts.py` | Reads CDSCO's two alert listing pages, finds the NSQ / spurious / drug-alert PDFs from 2024 on, follows each download link to the real PDF and saves it to `data/alert_docs/`, with `index.csv` (title, publish date, link). Skips files already downloaded. |
| `rag/ingest.py` | Builds the vector database: PDF → text → **one chunk per numbered alert row** (e.g. `16. Gentamicin Injection IP (Gentacos) P24L199 12/2024 11/2026 M/s. Paksons ...`) → embedding with `nomic-embed-text` in Ollama → stored in Chroma at `data/chroma/` with the document title, date, page and link. Rebuilds from scratch each run. |
| `rag/retrieve.py` | The retrieval side. `embed()` makes vectors through Ollama's OpenAI-style API. `exact_batch_hits()` finds rows that really contain the batch. `similar_alerts()` does the embedding (meaning) search. |
| `ai_agents/tools.py` → `search_alert_documents` | The tool the Orchestrator calls. Runs both searches and the RAG guardrail, saves results in the context. |

### Why two kinds of search
- **Embeddings are good at meaning, bad at exact codes.** "Paracetamol 650 tablets" finds
  "PYRIL-650 Tablets Paracetamol Tablets IP 650 mg" (similarity 0.82) – but a batch code like
  `P24L199` has no "meaning", so the vector search can miss it or return a near-miss code.
- So the **verdict only uses the exact search**. It treats `O` and `0` as the same, allows a line
  break inside a code (PDF tables wrap: `DXT2024120` / `40`), and refuses partial codes
  (`DP214` does **not** match `DP2143`). Batch numbers shorter than 5 characters are not searched.
- The **embedding search is context only** – "there are 5 alerts for similar medicines" – and the
  Explainer is told these do **not** mean this batch is affected.

### The RAG guardrail
A row with the same batch code but a different medicine is common (batch codes are not unique
across companies). So a hit only **counts** when the medicine's brand word ("Dolo") or main
ingredient ("Paracetamol", from `medicines.csv`) is in the **same row**. Tested:

| Batch on strip (drug Dolo-650) | Result |
|---|---|
| `PCT24135` (a real Paracetamol 650 mg alert, Jan 2025, page 8) | **verified hit** → SUSPICIOUS |
| `P24L199` (a real alert, but for Gentamicin injection) | lead only – not in verdict |
| `DOBS4590` (the sample strip) | no hit; 5 similar-medicine alerts as context |

### Updating the data
```
python -m rag.download_alerts
python -m rag.ingest
```
The PDFs and `data/chroma/` are not committed to git (they are rebuilt by these two scripts);
`data/alert_docs/index.csv` is.

---

### Extra files

| File | What it is |
|---|---|
| `dev_tools/run_without_ai.py` | The same checks as the app but **without any AI** – a quick command-line test. |
| `dev_tools/check_install.py` | Checks all packages import and whether the GPU (CUDA) is available. |
| `data_prep/build_medicines.py` | Cleans the Kaggle Indian Medicine dataset into `data/medicines.csv`: tablets/capsules only, not discontinued, seen in 2+ sources, names cleaned, duplicates removed. |
| `samples/strip1.jpg` | Sample strip photo used for testing. |
| `last_crop.jpg`, `incoming.jpg` | Created on every scan; not committed. |

---

## 4. Example run (the test that was done)

`python screen.py samples/strip1.jpg data/alerts_test.csv`

```
Exa MCP connected
photo sharpness = 61                    ← input guardrail passed
read_strip_fields -> batch=DOBS4590, expiry=('AUG','2030'), CONFIRMED (2+ reads agree)
identify_drug -> Dolo-650 (score 100)
check_expiry -> expires 2030-08-31, expired: False
check_alerts -> 1 match                 ← the synthetic test row
search_recalls -> researcher finished   ← web search via Exa

verdict: SUSPICIOUS
explanation: Result: SUSPICIOUS. The batch DOBS4590 matches a test entry for Dolo-650 ...
             This is a preliminary screen ... confirm with a pharmacist or a drug-testing lab.
leads: none                              ← nothing from a trusted site, so nothing shown
```

It takes a few minutes, because qwen3 runs locally and is called by several agents.

---

## 5. Limits and next steps

- **Preliminary only** – it cannot detect a well-made fake with a valid batch and date.
- **The alert documents stop at June 2025.** Since August 2025 CDSCO publishes NSQ alerts in an
  online portal (cdscoonline.gov.in) instead of PDFs, which this project does not read yet.
- `alerts.csv` is still empty: real alerts are now checked through the RAG documents instead.
  It stays as a place for hand-added alerts.
- The RAG guardrail's ingredient match is broad: a different brand of the same ingredient with the
  exact same batch code would be flagged. That errs on the side of caution ("SUSPICIOUS", never "fake").
- `medicines.csv` comes from Kaggle data of unverified origin – good for identifying a name, not proof of anything.
- `MIN_SHARPNESS` (40) is close to the sample photo's score (61); lowering it to ~30 avoids
  rejecting slightly shaky photos.
