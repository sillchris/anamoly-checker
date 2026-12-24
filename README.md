# Anomaly Checker

[![CI](https://github.com/sillchris/anamoly-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/sillchris/anamoly-checker/actions/workflows/ci.yml)

Audit analytics tooling that flags suspicious transactions in an accounts-payable ledger. It runs four checks an auditor would run by hand (duplicate payments, round-number payments, per-vendor statistical outliers, and Benford's Law deviations), stores the ledger in PostgreSQL, serves the results through a REST API, shows them in a small web UI, and lets AI agents query them through an MCP server.

![UI screenshot](docs/screenshot.png)

## Why this project

Most fraud and error review starts the same way: someone scans a ledger for payments that look off. This project turns that scan into tested, repeatable code. It is also a test of engineering fundamentals: typed Python, SQL, a REST API, a TypeScript front end, containers, and CI.

To measure whether the checks work, the repo includes a generator that builds a synthetic ledger with **known, planted anomalies** and an answer key, so each rule's recall can be checked instead of guessed.

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript<br/>table and chart"] -->|HTTP JSON| API[FastAPI]
    CSV[Ledger CSV] -->|POST /upload| API
    API --> Rules["Rules<br/>duplicates, round numbers,<br/>outliers, Benford"]
    API --> DB[(PostgreSQL)]
    Agent["AI agent"] -->|MCP| MCPS["MCP server"]
    MCPS --> Rules
    MCPS --> DB
```

- **Rules** (`backend/app/rules/`) are pure functions: data in, flags out. They know nothing about the database or the web, which keeps them easy to test.
- **Combiner** (`backend/app/anomalies.py`) adapts each rule's different output into one common shape.
- **Ingest** (`backend/app/ingest.py`) validates uploaded CSV text before anything is stored.
- **API** (`backend/app/api/routes.py`) is a thin layer over the database and the rules.
- **Front end** (`frontend/`) is a Vite + React + TypeScript page with a sortable table and a chart.
- **MCP server** (`backend/app/mcp_server.py`) exposes the same checks as read-only tools for AI agents.

## The checks

| Rule | What it catches | Notes |
|---|---|---|
| Duplicates | Same vendor, amount, and date appearing more than once | Vendor names are normalized (case and whitespace). Hash-based, O(n); a naive O(n²) version is kept for comparison and tested to agree. |
| Round numbers | Amounts that are exact multiples of 1,000, 500, or 100 (minimum 500) | A weak signal alone; most useful combined with other rules. |
| Outliers | Amounts outside a vendor's own IQR fences (Q1 − 1.5 × IQR, Q3 + 1.5 × IQR) | Per-vendor baselines; vendors with fewer than 5 transactions are skipped. The multiplier is configurable. Quartiles use the inclusive method, to match PostgreSQL. |
| Benford's Law | Leading-digit distribution that deviates from the expected pattern | A dataset-level signal, not a per-transaction flag. Reports chi-square and MAD (Nigrini's thresholds). Needs at least 100 amounts. |

## What the checks find

The sample ledger has 1,990 transactions across 17 vendors, with 180 anomalous rows planted: 8 duplicates, 12 round-number payments, 10 outliers, and 150 payments from one vendor clustered just under a 5,000 approval limit.

| Check | Result on the sample ledger |
|---|---|
| Duplicates | 8 of 8 planted duplicates found, no false positives |
| Round numbers | 12 of 12 planted payments found, no false positives |
| Outliers | 10 of 10 planted outliers found, among 42 flagged. The other 32 are natural tail values: amounts are right-skewed, so a 1.5 × IQR fence flags legitimate large payments. |
| Benford (whole ledger) | "Acceptable" without the suspicious vendor (MAD 0.0115); "marginal" and flagged with it (MAD 0.0143) |

The suspicious vendor's payments are individually unremarkable, so the outlier rule does not catch them. The digit pattern does. That is the case for running several different checks.

The outlier rule is implemented twice, in Python (`backend/app/rules/outliers.py`) and in SQL (`backend/sql/queries.sql`), and both flag the same 42 rows on the sample ledger. They first disagreed on 3 borderline rows, which turned out to be a difference in quartile method between the two languages, and aligning that fixed it.

## Quick start

### Option 1: Docker (one command)

Requirements: Docker.

```bash
cp .env.example .env          # optional; defaults work for local development
docker compose up --build     # starts the database, API, and web UI
```

Then, in a second terminal, load the sample ledger through the upload endpoint:

```bash
curl -F "file=@data/sample_ledger.csv" http://localhost:8000/upload
```

Open the UI at http://localhost:5173. The API is at http://localhost:8000, with interactive docs at `/docs`.

#### Changing the API URL

The front end is a static site, and Vite bakes the API address into it **at build time**, so it is not read when the page loads. The address must be one the *browser* can reach, which is why it is `http://localhost:8000` for local use and not the container name.

To point the UI at a different API, such as a deployed one, change the build argument in `docker-compose.yaml` and rebuild:

```yaml
web:
  build:
    context: ./frontend
    args:
      VITE_API_URL: https://api.example.com
```

```bash
docker compose up --build web
```

Without Docker, set `VITE_API_URL` in `frontend/.env.local` and restart `npm run dev` (Vite reads env files only at startup). The API must also allow the UI's address: the allowed origins are set in `backend/app/main.py` and currently cover only `http://localhost:5173` and `http://127.0.0.1:5173`.

### Option 2: Run each part locally

Requirements: Docker (for the database), Python 3.11+, Node 20.19+ or 22.12+.

```bash
# 1. Database (from the repo root)
cp .env.example .env          # optional; defaults work for local development
docker compose up -d db

# 2. Backend
python3 -m venv .venv
source .venv/bin/activate
cd backend
pip install -e ".[dev]"
python -m app.db              # loads data/sample_ledger.csv into Postgres
uvicorn app.main:app --reload # API at http://localhost:8000, docs at /docs

# 3. Front end (in a second terminal)
cd frontend
npm install
npm run dev                   # UI at http://localhost:5173
```

If you changed the database credentials in `.env`, set `DATABASE_URL` to match, for example `postgresql://USER:PASSWORD@localhost:5432/DB`.

### Regenerating the sample data

The output is deterministic:

```bash
cd backend
python scripts/generate_ledger.py
```

This writes `data/sample_ledger.csv` and `data/planted_anomalies.csv` (the answer key).

## AI agent access (MCP)

The checks are also available to AI agents through an [MCP](https://modelcontextprotocol.io) server (`backend/app/mcp_server.py`). It exposes five read-only tools:

| Tool | What it answers |
|---|---|
| `list_vendors` | Which vendors exist, and how many transactions each has |
| `find_outliers` | Payments unusually large or small for their vendor |
| `find_duplicates` | Payments that repeat an earlier payment |
| `find_round_numbers` | Payments that are exact round amounts |
| `run_benford_test` | Whether leading digits follow Benford's Law, for the ledger or one vendor |

Try it in the MCP Inspector (from `backend/`, database running):

```bash
pip install -e ".[dev,mcp]"
npx @modelcontextprotocol/inspector python -m app.mcp_server
```

Tool descriptions are written for the model: each says what the tool catches, what every argument means, what comes back, and where it can mislead. The server needs `mcp` 1.x (`mcp[cli]>=1.2,<2`); version 2 renamed the server class.

### Agent evaluation

`backend/evals/` runs a local LLM against the server and scores it on 13 questions. Expected answers are derived from `data/planted_anomalies.csv`, not typed by hand. A question passes only if the answer matches and the agent actually called a relevant tool, so a lucky guess does not count. Questions cover counts, lookups, date filters, a multi-step Benford drill-down, and two traps (a vendor with nothing wrong, and a vendor that does not exist).

```bash
ollama pull llama3.2
python -m evals.run_agent --model llama3.2     # from backend/, database running
```

| Run | Model | Passed | Time |
|---|---|---|---|
| 1 | Qwen3 4B | 7/13 | about 35 min |
| 2 | Llama 3.2 3B | 9/13 | about 2.5 min |
| 3 | Llama 3.2 3B, after tool-output changes | 11/13 | about 1 min |
| 4 | Llama 3.2 3B, after clearer date arguments | 12/13 | about 1 min |

What the runs showed:

- **A reasoning-first model is a poor fit for an agent loop on 8 GB.** Qwen3 spent its token budget planning in plain text and often never reached a tool call. A non-reasoning model was about 10x faster and scored higher.
- **Tool output design mattered more than prompting.** The model miscounted 17 vendors (fixed by returning a total) and invented a tool when asked which vendor was behind a ledger-wide Benford flag (fixed by returning the worst vendors in the same call).
- **Ambiguous argument descriptions cause wrong calls.** "Inclusive bounds" led the model to set an end date for "on or after July 1". Spelling out what leaving a bound out means fixed it.
- **Remaining failure:** given an unknown vendor, the model reads the error and then types its next call as text instead of making it.

Limits: runs 3 and 4 followed changes made after seeing failures on these same 13 questions, so those scores are optimistic for new questions. Each configuration was run once. Grading is regex-based and can be fooled by a lucky wording, so the raw answers are saved in `backend/evals/results/`.

## API

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness check |
| `GET /transactions` | List transactions. Filters: `vendor`, `start`, `end`, `limit` |
| `GET /anomalies` | Flagged transactions, one entry per rule that flagged them. Filters: `rule` (repeatable), `vendor`, `start`, `end`, `limit` |
| `GET /anomalies/benford` | Benford's Law test on all amounts, or one vendor's (`?vendor=`) |
| `POST /upload` | Upload a ledger CSV (`id, vendor, amount, posted`) |

Interactive documentation is generated at `/docs`. Amounts are returned as strings so money never passes through floating point.

Uploads are validated in full before anything is stored. If any row is bad, nothing is inserted and the response lists up to 10 problems with line numbers (for example `line 7: amount must be a number`). Rows whose id already exists are skipped, not overwritten, and counted in the response.

## Project structure

```
.
├── .github/workflows/ci.yml     # lint, type check, test, and build both halves
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app and CORS
│   │   ├── models.py            # Transaction dataclass
│   │   ├── db.py                # Postgres access and CSV loading
│   │   ├── ingest.py            # CSV parsing and validation
│   │   ├── anomalies.py         # combines the rules into one shape
│   │   ├── mcp_server.py        # MCP tools for AI agents
│   │   ├── api/routes.py        # endpoints
│   │   └── rules/               # duplicates, round_numbers, outliers, benford
│   ├── evals/                   # agent eval: questions, runner, saved results
│   ├── scripts/generate_ledger.py
│   ├── sql/                     # schema.sql, queries.sql
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/                     # api.ts, App.tsx, components/
│   └── Dockerfile               # builds the site, serves it with nginx
├── data/                        # sample ledger and answer key
├── docs/                        # screenshot
└── docker-compose.yaml          # database, API, and web UI
```

## Development

Backend, from `backend/` with the virtual environment active:

```bash
pip install -e ".[dev,mcp]"   # the mcp extra adds the MCP server (its tests skip without it)
pytest                # tests
ruff check .          # lint
ruff format --check . # formatting
mypy app              # strict type checking
```

Front end, from `frontend/`:

```bash
npm run lint
npm run build         # runs the TypeScript compiler
```

CI runs all of the above on every push and pull request. The API tests stub the database layer, so CI needs no database.

To run the SQL version of the outlier rule against the running database, from the repo root:

```bash
docker compose exec -T db psql -U anomaly -d anomaly < backend/sql/queries.sql
```

## Design decisions

- **Exact money arithmetic.** Amounts are `Decimal` in Python and `NUMERIC(12,2)` in Postgres, never floats, and the API sends them as strings.
- **Pure rules, thin edges.** Rules take plain data and return plain results. The database, API, and tests all use the same functions.
- **Rules run on the full ledger.** Filters in `/anomalies` narrow the flagged results after detection. Filtering first would shift each vendor's baseline and split duplicate pairs.
- **Duplicates reported once.** The later transaction of each pair is flagged and points at the earliest copy, so the original is not flagged as its own duplicate.
- **Test-first rules.** Each rule has tests covering its boundaries, such as the minimum group size and zero-spread vendors.
- **Parameterized SQL only.** Query values are never built into SQL strings.
- **All-or-nothing uploads.** A bad row rejects the whole file, so the database is never left half-loaded.
- **Runtime-only images.** The API image installs just the runtime dependencies, and the front end image ships only the built static files.

## Known limitations

- **Skewed data and the 1.5 multiplier.** Payment amounts are right-skewed, so the standard 1.5 × IQR fence flags extra legitimate payments (32 of 42 on the sample ledger). A higher multiplier or an IQR on log amounts would reduce this.
- **Zero-spread vendors.** A vendor that always charges exactly the same amount is flagged the first time it charges one cent more. That may be useful or too sensitive, depending on the data.
- **Benford needs breadth.** It is reliable on large, wide-ranging populations, and not on one vendor's narrow price range. Run per vendor, it flags most vendors on the sample ledger. It also does not apply to fixed-price or assigned-number data.
- **Quartile method must match across implementations.** Python's `statistics.quantiles` defaults to the exclusive method, while PostgreSQL's `PERCENTILE_CONT` interpolates like the inclusive method. The Python rule uses `method="inclusive"` so the two agree. With the default, three borderline rows on the sample ledger were flagged by SQL but not by Python.
- **Upload ids come from the CSV.** Rows whose id already exists are skipped, so uploading a different ledger that reuses ids will skip those rows (the response reports the count). Database-assigned ids with an upload batch column would be sturdier.
- **API address is fixed at build time.** The front end needs a rebuild to point at a different API (see "Changing the API URL"), and the API's CORS list must include the UI's address.
- **Small API limits.** `/anomalies` returns at most 1,000 rows per request, the vendor filter matches the stored name exactly, and there is no authentication.
- **The MCP server is local and read-only.** It runs over stdio for one client at a time, has no authentication, and reads the ledger directly from the database. The agent eval uses small local models, so its scores say little about larger or hosted models.
- **Local use only so far.** The default database credentials, open database port, and localhost CORS settings are for development. A real deployment needs secrets management, a restricted database, and HTTPS.

## Roadmap

- Deploy to a cloud platform
- Per-rule counts from a summary endpoint, instead of counting in the browser
- Held-out eval questions, an LLM-based grader, and a comparison against a hosted model