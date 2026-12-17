<div align="center">

# ⚡ QuantQuery

### Multi-Tenant, RBAC-Enforced Enterprise Text-to-SQL & Governance-Aware Agentic RAG

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)]()
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-1C3C3C?style=for-the-badge)]()
[![ChromaDB](https://img.shields.io/badge/ChromaDB-ACL%20RAG-FF6F00?style=for-the-badge)]()
[![Flask](https://img.shields.io/badge/Flask-SSE%20%2B%20UI-000000?style=for-the-badge&logo=flask&logoColor=white)]()
[![Docker](https://img.shields.io/badge/Docker-Zero--Trust%20Sandbox-2496ED?style=for-the-badge&logo=docker&logoColor=white)]()
[![CI](https://img.shields.io/badge/GitHub%20Actions-G--Eval%20Gate-2088FF?style=for-the-badge&logo=github-actions&logoColor=white)]()

*An end-to-end enterprise AI analytics platform combining **Hierarchical LangGraph Orchestration**, **Zero-Trust SQLite & Docker Sandboxing**, **ACL-Filtered HyDE + Cross-Encoder RAG**, **Human-in-the-Loop DBA Approval**, and **Automated G-Eval CI Regression Gates**.*

</div>

---

## 🎯 The Problem & Solution

Enterprise AI analytics assistants fail in production for four reasons:
1. **Cross-tenant data leaks** — queries accidentally expose another organization's rows.
2. **Over-privileged LLM tools** — an intern or FinOps analyst shouldn't be able to query `employees.salary_usd` or run `DROP TABLE`.
3. **Ungrounded / unsafe RAG** — retrieving archived policies (`v1` instead of `v2`) or falling for indirect prompt injections hidden inside vendor PDFs.
4. **Unsafe code execution** — running LLM-generated `pandas`/`matplotlib` code with `exec()` on the host machine.

**QuantQuery** solves all four with defense-in-depth across every layer. See [ARCHITECTURE_FLOW.md](file:///Users/mr_mudgal/Documents/Projects/AI%20Engineer/QuantQuery/ARCHITECTURE_FLOW.md) for the full color-coded node-and-edge diagram.

---

## 🖥️ Web UI Preview

### 1. User Query & HITL DBA Approval Gate
*Persona `Bob Mercer (u_bob_hr)` submits an analytics query; the Supervisor routes to `sql_analytics` and pauses at `dba_interrupt` for authorized DBA review.*

![QuantQuery UI — User Query and HITL DBA Approval](docs/screenshots/ui_hitl_approval.png)

### 2. Approved Execution & Result
*Authorized DBA `Carol Lin` approves the SQL query, resuming the LangGraph workflow to completion.*

![QuantQuery UI — Approved SQL Execution](docs/screenshots/ui_approved_execution.png)

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    UI["Front-End Web UI\n(front-end/)"] --> GW["Node.js Split Gateway\n(JWT/Mock Auth + Rate Limit)"]
    GW -->|"X-Tenant-ID, X-User-ID,\nX-User-Roles"| API["Flask SSE & HITL API\n(app/main.py)"]
    API --> SUP["Supervisor Agent\n(LangGraph)"]
    SUP --> SQL["SQL Analytics Subgraph\n(HyDE RAG -> SQL Gen -> AST Validator\n-> DBA interrupt() -> SQLite Views)"]
    SUP --> RAG["Policy RAG\n(ACL-Filtered ChromaDB\n+ Cross-Encoder)"]
    SUP --> DS["Data Science Specialist\n(Docker --network none\n--read-only Sandbox)"]
    SUP --> REP["Executive Reporter\n(PII Redaction +\nContext Compaction)"]
```

---

## ✨ Key Capabilities

- **🎛️ Single `.env` + Live DB Control Plane** — Base users and RBAC permissions live in `quantquery.db` (`users`, `role_permissions`) and `users_rbac.json`, while `.env` controls overrides (`ALLOWED_ROLES`, `USER_ROLE_OVERRIDES_JSON`, `ALLOW_DB_WRITES`, `MAX_RETRIES`, `LLM_BACKEND`, and model/RAG settings).
- **🔒 Zero-Trust Multi-Tenant SQLite Sandbox** — Dynamically introspects `quantquery.db` (`PRAGMA table_info`) and exposes tenant-scoped `TEMP VIEW`s backed by `sqlite3.set_authorizer()`, `sqlparse` AST validation, and `query_audit_log` recording.
- **🧑‍⚖️ Human-in-the-Loop (HITL) DBA Gate** — Pauses SQL execution via LangGraph `interrupt()` so an authorized DBA (`can_approve_hitl: true` in the matching tenant) can inspect, edit, approve, or reject SQL via `/api/v1/admin/resume` or the Web UI.
- **🧠 Two-Stage Governance-Aware RAG** — HyDE + ChromaDB ACL pre-filtering (`tenant_id IN [tenant, "global"]`, `is_active == True`, `allowed_roles`) followed by `ms-marco-MiniLM-L-6-v2` Cross-Encoder reranking and prompt-injection sanitization.
- **🐳 Ephemeral Docker Code Sandbox** — `data_science_node` compacts `query_results` (column types + 3 sample rows) and executes generated `pandas`/`matplotlib` scripts inside `python:3.12-slim` with `--network none --read-only --memory=512m --cpus=0.5`, `USER nonroot`, and self-repair retries.
- **📡 Split Gateway, Telemetry & Model Routing** — Node.js/TypeScript gateway (`auth.ts`, `stream.ts`), centralized `init_chat_model` routing (`LLM_BACKEND=cloud | vllm | ollama`), TTFT/ITL/TPS + KV-cache VRAM telemetry, and LangSmith tracing.
- **📊 Automated G-Eval & CI Regression Gate** — 18-case Golden Dataset (`eval/golden_dataset.json`) covering SQL, Policy RAG, and adversarial/ACL boundaries across 3 tenants, gated in GitHub Actions (`.github/workflows/eval-regression.yml`).

---

## 📁 Project Structure

```text
QuantQuery/
├── .env / .env.example                 # Centralized config, RBAC overrides, write & model toggles
├── ARCHITECTURE_FLOW.md                # Color-coded Mermaid diagram & node/edge reference
├── docker/Dockerfile.sandbox           # Non-root, offline-isolated Python 3.12 analytics sandbox
├── front-end/                          # Web UI (HTML/CSS/JS) with SSE streaming & HITL DBA modal
├── gateway/                            # Node.js TypeScript Split API Gateway + docker-compose.yml
├── eval/
│   ├── golden_dataset.json             # 18 SQL, Policy RAG, and adversarial/ACL test cases
│   └── run_geval.py                    # LLM-as-a-Judge evaluator + regression gate
├── .github/workflows/
│   └── eval-regression.yml             # PR CI gate running seed_all.py + run_geval.py
└── app/
    ├── main.py                         # Flask app serving API + front-end UI
    ├── api/v1/endpoints/               # SSE streaming (/query/stream) & DBA resume (/admin/resume)
    ├── core/                           # config.py, security.py (AST + PII + injection), telemetry.py
    ├── llm/provider.py                 # Centralized init_chat_model router (cloud | vllm | ollama)
    ├── graph/                          # QuantQueryState, supervisor, SQL subgraph, data_science, reporter
    ├── rag/                            # Live DB catalog + PDF loader, HyDE, ChromaDB, Cross-Encoder
    ├── tools/                          # db_tools.py (scoped SQLite views) & sandbox_runner.py
    ├── scripts/                        # Synthetic seeders (seed_db, seed_users, seed_pdfs, seed_all)
    └── data/                           # quantquery.db, users_rbac.json, pdfs/, chroma_db/, artifacts/
```

---

## 🚀 Quickstart

### 1. Install Dependencies & Seed Data
```bash
pip install -r requirements.txt
cp .env.example .env
PYTHONPATH=app python app/scripts/seed_all.py
```

### 2. Index Vector Store (Local Ollama)
```bash
ollama pull llama3.2:latest
ollama pull nomic-embed-text
PYTHONPATH=app python -c "from rag.vectorstore import index_enterprise_catalog; index_enterprise_catalog()"
```

### 3. Launch Web UI + Flask API
```bash
PYTHONPATH=app python app/main.py
```
Open **http://127.0.0.1:8000** in your browser.

### 4. (Optional) Build Docker Sandbox & Run G-Eval
```bash
docker build -f docker/Dockerfile.sandbox -t quantquery-sandbox:latest .
PYTHONPATH=app python eval/run_geval.py
```

---
<p align="center">Thank You</p>
<pre align="center">⎬coded by⎨ ⌘‣ <a href="https://github.com/mr-mudgal" style="color: green; text-decoration: none">Mr. Mudgal</a> | <a href="https://linkedin.com/in/mr-mudgal" style="color: green; text-decoration: none">LinkedIn</a><br>Code with Intent;<br>Ship with Reliability.</pre>
