<div align="center">

# ⚡ QuantQuery

### Multi-Tenant, RBAC-Enforced Enterprise Text-to-SQL & Governance-Aware RAG

[![Status](https://img.shields.io/badge/Status-Work%20in%20Progress-amber?style=for-the-badge)]()
[![Updates](https://img.shields.io/badge/Updates-Daily%20Until%20Notified-blue?style=for-the-badge)]()
[![Built From Scratch](https://img.shields.io/badge/Built-From%20Scratch-blueviolet?style=for-the-badge)]()
[![Contributions](https://img.shields.io/badge/Feedback%20%26%20Suggestions-Welcome!-success?style=for-the-badge)]()

*My very first LLM / AI Engineer project built from scratch — exploring production-grade agentic workflows, zero-trust SQL execution, and ACL-filtered RAG.*

</div>

---

> [!NOTE]
> **🚧 Work in Progress — Updated Daily!**
> This repository is actively being built day by day until notified.
> **Open to all suggestions, architecture critiques, and PRs!** If you spot a better pattern for LangGraph orchestration, SQL sandboxing, or RAG evaluation, please open an issue or drop a suggestion.

---

## 🎯 Why QuantQuery?

Enterprise analytics assistants fail in production for three reasons:
1. **Cross-tenant data leaks** — queries accidentally expose another organization's rows.
2. **Over-privileged LLM tools** — an intern or FinOps analyst shouldn't be able to query `employees.salary_usd` or run `DROP TABLE`.
3. **Ungrounded / unsafe RAG** — retrieving archived policies (`v1` instead of `v2`) or falling for indirect prompt injections hidden inside vendor PDFs.

**QuantQuery** solves all three from the ground up using **LangGraph**, **ChromaDB**, **HyDE + Cross-Encoder Reranking**, **SQLite `set_authorizer` sandboxing**, and a **single `.env` control plane**.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    U["User Question + user_id"] --> CFG[".env Control Plane\n(Roles, Writes, Models)"]
    CFG --> RBAC["RBAC & Tenant Resolver\n(users_rbac.json + .env overrides)"]
    RBAC --> HYDE["HyDE Query Generator\n(Ollama)"]
    HYDE --> VEC["ChromaDB Vector Store\n(Live DB Catalog + PDFs)\nFiltered by tenant_id, is_active, allowed_roles"]
    VEC --> RERANK["Cross-Encoder Reranker\n+ Prompt Injection Sanitizer"]
    RERANK --> SQL["Validated SQL Execution\n(sqlparse + SQLite Temp Views\n+ set_authorizer + Audit Log)"]
    SQL --> DB[("quantquery.db\n(Multi-Tenant SQLite)")]
```

---

## ✨ Key Features

- **🎛️ Single `.env` Control Plane** — Change allowed roles, per-role table/column permissions, per-user role overrides, read/write SQL toggles (`ALLOW_DB_WRITES`), audit logging, paths, and LLM/embedding models in **one `.env` file** without touching application code.
- **🔒 Zero-Trust Multi-Tenant SQLite Sandbox** — Dynamically introspects `quantquery.db` (`PRAGMA table_info`) and exposes tenant-scoped `TEMP VIEW`s backed by `sqlite3.set_authorizer()` so raw base tables can never be accessed directly.
- **🧠 Two-Stage Governance-Aware RAG** —
  - **Stage 1:** HyDE (Hypothetical Document Embeddings) + ChromaDB metadata filtering (`tenant_id IN [tenant, "global"]`, `is_active = True`, `allowed_roles`).
  - **Stage 2:** `ms-marco-MiniLM-L-6-v2` Cross-Encoder reranking + automated prompt-injection & PII/secret sanitization (`core/security.py`).
- **📚 Unified Data Corpus** — Indexes both **live introspected database schemas** across all tenants (`tenant_acme`, `tenant_globex`, `tenant_initech`) and **enterprise PDF policies** (`finops_policy_v2.pdf`, `hr_compensation_policy.pdf`, `data_warehouse_glossary.pdf`, `vendor_security_audit.pdf`).
- **📝 Query Audit Trail** — Automatically logs `SUCCESS` and `BLOCKED_ACL` queries to `query_audit_log`.
- **🛡️ Defense-in-Depth Security** — Detects prompt overrides, system prompt extraction, destructive SQL, credit cards, API keys, JWTs, bearer tokens, and private IPs.

---

## 📁 Project Structure

```text
QuantQuery/
├── .env                          # Single source of truth for all config, RBAC & toggles
├── .env.example                  # Template environment configuration
├── requirements.txt              # Python dependencies
├── app/
│   ├── core/
│   │   ├── config.py             # Centralized .env & RBAC/user loader
│   │   └── security.py           # SQL AST validation, PII redaction & injection sanitizer
│   ├── data/
│   │   ├── quantquery.db         # Multi-tenant SQLite DB (tenants, departments, employees, cloud_spend, query_audit_log)
│   │   ├── users_rbac.json       # Persona roster across Acme, Globex, and Initech
│   │   └── pdfs/                 # Enterprise policy PDFs + pdfs_metadata.json
│   ├── graph/
│   │   └── state.py              # LangGraph QuantQueryState & Pydantic schemas
│   ├── rag/
│   │   ├── catalog.py            # Live DB schema introspection + PDF loader
│   │   ├── hyde.py               # HyDE hypothetical SQL generator (Ollama)
│   │   ├── vectorstore.py        # Persistent ChromaDB + ACL metadata filtering
│   │   └── retriever.py          # HyDE + Cross-Encoder reranker + context sanitizer
│   ├── scripts/
│   │   ├── seed_db.py            # Seeds tenants, departments, employees, cloud_spend, audit logs
│   │   ├── seed_users.py         # Seeds users_rbac.json personas
│   │   ├── seed_pdfs.py          # Generates enterprise PDFs & metadata manifest
│   │   └── seed_all.py           # Runs all seeders + relational integrity checks
│   └── tools/
│       └── db_tools.py           # Dynamic schema metadata, scoped SQLite views & query execution
└── tests/                        # Phase-by-phase test suites (in progress)
```

---

## 🚀 Quickstart

### 1. Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure `.env`
Review and customize `.env` at the project root. Everything — from `ALLOWED_ROLES` and `ROLE_PERMISSIONS_JSON` to `ALLOW_DB_WRITES` and `HYDE_MODEL` — is controlled from `.env`.

### 3. (Optional) Re-seed Synthetic Data
```bash
python app/scripts/seed_all.py
```

### 4. Index the RAG Catalog & PDFs (requires local Ollama)
```bash
ollama pull llama3.2:latest
ollama pull nomic-embed-text
PYTHONPATH=app python -c "from rag.vectorstore import index_enterprise_catalog; index_enterprise_catalog()"
```

---

## 🗺️ Roadmap (Daily Progress)

- [x] **Phase 1–2:** Multi-tenant SQLite dataset, RBAC personas, PDF corpus, SQL AST validator, and PII/prompt-injection guards
- [x] **Unified Config & Data Integrity:** Single `.env` control plane, dynamic DB introspection, and full PDF + catalog RAG alignment
- [ ] **Phase 3:** LangGraph agent nodes (schema grounding, SQL generation, self-healing retry loop, HITL `interrupt()` DBA approval gate)
- [ ] **Phase 4:** End-to-end test suite (`tests/test_phase1.py`, `tests/test_phase_2.py`, adversarial security & isolation tests)
- [ ] **Phase 5:** CLI / UI demo & evaluation harness

---

<div align="center">

**Built with curiosity and persistence as my first LLM AI Engineer project from scratch.**
*Feedback and suggestions are always welcome!* 🙌

</div>
