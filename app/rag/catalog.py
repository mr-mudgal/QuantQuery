"""Enterprise data catalog & PDF document loader for QuantQuery RAG.

Dynamically introspects ``quantquery.db`` so any raw-database schema or
tenant changes are reflected automatically, and loads all PDFs listed in
``pdfs_metadata.json`` with their ACL/version metadata.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.documents import Document

from core.config import get_role_permissions, settings

# Enriched semantic metadata for known tables in quantquery.db.
# Any new table added directly to quantquery.db is still auto-discovered.
TABLE_SEMANTICS: Dict[str, Dict[str, Any]] = {
    "tenants": {
        "purpose": (
            "Stores enterprise tenant organizations, subscription tiers, "
            "and onboarding dates."
        ),
        "business_questions": [
            "Which enterprise tenants exist and what tier are they on?",
            "When was this tenant onboarded?",
        ],
        "joins": [
            "JOIN departments ON tenants.tenant_id = departments.tenant_id",
        ],
    },
    "departments": {
        "purpose": (
            "Stores enterprise department information, including department "
            "names, monthly USD budgets, and cost center codes."
        ),
        "business_questions": [
            "What is the monthly budget allocated to each department?",
            "Which department has the highest budget?",
            "Compare department budgets against cloud spend.",
        ],
        "joins": [
            "JOIN employees ON departments.dept_id = employees.dept_id",
            "JOIN cloud_spend ON departments.dept_id = cloud_spend.dept_id",
        ],
    },
    "employees": {
        "purpose": (
            "Stores employee and contractor records, job titles, employment "
            "types (FTE vs Contractor), hire dates, manager hierarchy, and "
            "compensation (salary_usd, NULL for contractors)."
        ),
        "business_questions": [
            "How many employees work in each department?",
            "What is the average FTE salary by department?",
            "Which employees are contractors vs FTEs?",
        ],
        "joins": [
            "JOIN departments ON employees.dept_id = departments.dept_id",
        ],
    },
    "cloud_spend": {
        "purpose": (
            "Tracks monthly cloud infrastructure and AI API expenditure "
            "across departments, providers, services, and anomaly flags."
        ),
        "business_questions": [
            "What is the total cloud spend by service or provider?",
            "Which billing records were flagged with is_anomaly = 1?",
            "Show monthly cloud burn rate trends.",
        ],
        "joins": [
            "JOIN departments ON cloud_spend.dept_id = departments.dept_id",
        ],
    },
    "query_audit_log": {
        "purpose": (
            "Audit trail of executed and blocked SQL queries per tenant "
            "and user."
        ),
        "business_questions": [
            "Which queries were blocked by ACLs?",
            "Show recent SQL audit log entries.",
        ],
        "joins": [
            "JOIN tenants ON query_audit_log.tenant_id = tenants.tenant_id",
        ],
    },
}


def _get_tenants_from_db(conn: sqlite3.Connection) -> List[str]:
    """Return all tenant_ids from ``quantquery.db`` (fallback to default)."""
    try:
        rows = conn.execute("SELECT tenant_id FROM tenants").fetchall()
        tenants = [row[0] for row in rows if row[0]]
        if tenants:
            return tenants
    except sqlite3.Error:
        pass
    return [settings.default_tenant_id]


def _introspect_db_tables(
    conn: sqlite3.Connection,
) -> Dict[str, List[Dict[str, str]]]:
    """Read live table and column definitions from ``quantquery.db``."""
    tables: Dict[str, List[Dict[str, str]]] = {}
    rows = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    for (table_name,) in rows:
        cols = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        tables[table_name] = [
            {"name": col[1], "type": (col[2] or "TEXT").upper()}
            for col in cols
        ]
    return tables


def _roles_for_table(table_name: str) -> List[str]:
    """Derive allowed roles for ``table_name`` from ``.env`` permissions."""
    role_perms = get_role_permissions()
    return sorted(
        role
        for role, perms in role_perms.items()
        if table_name in perms.get("tables", [])
    )


def _columns_for_table_and_roles(
    table_name: str, all_cols: List[str], roles: List[str]
) -> List[str]:
    """Union of columns visible across ``roles`` for ``table_name``."""
    role_perms = get_role_permissions()
    allowed = set()
    for role in roles:
        perms = role_perms.get(role, {})
        cols = perms.get("columns", {}).get(table_name, ["*"])
        if "*" in cols:
            return list(all_cols)
        allowed.update(cols)
    return [col for col in all_cols if col in allowed]


def build_catalog_document(
    table_name: str,
    columns: List[Dict[str, str]],
    tenant_id: str,
    allowed_roles: List[str],
    allowed_columns: List[str],
) -> Document:
    """Convert a live database table definition into a LangChain Document."""
    semantics = TABLE_SEMANTICS.get(table_name, {})
    purpose = semantics.get(
        "purpose",
        f"Enterprise database table '{table_name}' from quantquery.db.",
    )
    questions = semantics.get(
        "business_questions",
        [f"Query records from {table_name}."],
    )
    joins = semantics.get("joins", [])

    visible_cols = [c for c in columns if c["name"] in allowed_columns]
    columns_text = "\n".join(
        f"- {col['name']} ({col['type']})" for col in visible_cols
    )
    questions_text = "\n".join(f"- {q}" for q in questions)
    joins_text = "\n".join(f"- {j}" for j in joins) if joins else "- None"

    page_content = f"""
TABLE NAME:
{table_name}

PURPOSE / BUSINESS MEANING:
{purpose}

COLUMN SCHEMAS:
{columns_text}

BUSINESS QUESTIONS THIS TABLE CAN ANSWER:
{questions_text}

SAMPLE ANALYTICAL JOINS:
{joins_text}

TENANT CONTEXT:
This document belongs to tenant '{tenant_id}'.
All queries involving this table must preserve tenant isolation.
""".strip()

    metadata = {
        "table_name": table_name,
        "tenant_id": tenant_id,
        "allowed_roles": allowed_roles,
        "allowed_columns": allowed_columns,
        "doc_version": settings.doc_version,
        "is_active": True,
        "document_type": "enterprise_data_catalog",
    }

    return Document(page_content=page_content, metadata=metadata)


def get_enterprise_catalog_documents(
    tenant_id: Optional[str] = None,
) -> List[Document]:
    """Generate catalog documents from live ``quantquery.db`` for all tenants."""
    conn = sqlite3.connect(str(settings.quantquery_db_path))
    try:
        tenants = [tenant_id] if tenant_id else _get_tenants_from_db(conn)
        db_tables = _introspect_db_tables(conn)
    finally:
        conn.close()

    documents: List[Document] = []
    for t_id in tenants:
        for table_name, columns in db_tables.items():
            allowed_roles = _roles_for_table(table_name)
            if not allowed_roles:
                continue
            all_col_names = [c["name"] for c in columns]
            allowed_cols = _columns_for_table_and_roles(
                table_name, all_col_names, allowed_roles
            )
            if not allowed_cols:
                continue
            documents.append(
                build_catalog_document(
                    table_name=table_name,
                    columns=columns,
                    tenant_id=t_id,
                    allowed_roles=allowed_roles,
                    allowed_columns=allowed_cols,
                )
            )
    return documents


def _extract_pdf_text(pdf_path: Path) -> str:
    """Extract text from a PDF using ``pypdf`` (with graceful fallback)."""
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(pdf_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(p.strip() for p in pages if p.strip())
    except ImportError as exc:
        raise RuntimeError(
            "pypdf is required to extract text from PDFs. "
            "Install dependencies via: pip install -r requirements.txt"
        ) from exc


def load_pdf_documents() -> List[Document]:
    """Load all PDFs described in ``pdfs_metadata.json`` with ACL metadata."""
    manifest_path = settings.pdf_manifest_path
    if not manifest_path.exists():
        return []

    with manifest_path.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)

    documents: List[Document] = []
    allowed_roles_set = set(settings.allowed_roles)

    for item in manifest:
        filename = item["filename"]
        raw_path = Path(item["filepath"])
        pdf_path = (
            raw_path
            if raw_path.is_absolute()
            else (settings.pdf_dir / filename)
        )
        if not pdf_path.exists():
            continue

        text = _extract_pdf_text(pdf_path)
        if not text:
            continue

        meta = dict(item.get("metadata", {}))
        doc_roles = [
            r.strip().lower()
            for r in meta.get("allowed_roles", [])
            if isinstance(r, str) and r.strip().lower() in allowed_roles_set
        ]
        if not doc_roles:
            continue

        documents.append(
            Document(
                page_content=text,
                metadata={
                    "table_name": filename,
                    "filename": filename,
                    "tenant_id": meta.get("tenant_id", "global"),
                    "allowed_roles": doc_roles,
                    "doc_version": meta.get("doc_version", "v1"),
                    "is_active": bool(meta.get("is_active", True)),
                    "document_type": "enterprise_policy_pdf",
                },
            )
        )

    return documents


def get_all_rag_documents(
    tenant_id: Optional[str] = None,
) -> List[Document]:
    """Return both live DB catalog documents and enterprise PDF documents."""
    return get_enterprise_catalog_documents(tenant_id=tenant_id) + load_pdf_documents()
