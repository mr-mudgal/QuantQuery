"""Centralized configuration loader for QuantQuery.

Single source of truth:
- Base data, users, and role_permissions live in ``quantquery.db`` (and ``users_rbac.json``).
- Root ``.env`` controls all paths, LLM/RAG settings, global write toggles,
  ``ALLOWED_ROLES``, and optional per-user / per-role overrides.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = PROJECT_ROOT / ".env"


def _load_env_file(env_path: Path = ENV_FILE_PATH) -> None:
    """Load key=value pairs from ``.env`` into ``os.environ``."""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(dotenv_path=env_path, override=False)
        return
    except ImportError:
        pass

    if not env_path.exists():
        return

    with env_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if (
                len(value) >= 2
                and value[0] == value[-1]
                and value[0] in {"'", '"'}
            ):
                value = value[1:-1]
            os.environ.setdefault(key, value)


_load_env_file()


def _resolve_path(env_key: str, default_rel_path: str) -> Path:
    raw = os.getenv(env_key, default_rel_path).strip()
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (PROJECT_ROOT / candidate)


def _parse_bool(env_key: str, default: bool = False) -> bool:
    raw = os.getenv(env_key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(env_key: str, default: int) -> int:
    raw = os.getenv(env_key)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


def _parse_float(env_key: str, default: float) -> float:
    raw = os.getenv(env_key)
    if raw is None or not raw.strip():
        return default
    return float(raw.strip())


def _parse_csv(env_key: str, default: str) -> List[str]:
    raw = os.getenv(env_key, default)
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def _parse_json(env_key: str, default: Dict[str, Any]) -> Dict[str, Any]:
    raw = os.getenv(env_key)
    if not raw or not raw.strip():
        return default
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError(f"{env_key} must be a JSON object.")
    return parsed


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of configuration loaded from ``.env``."""

    project_root: Path
    quantquery_db_path: Path
    users_rbac_path: Path
    pdf_dir: Path
    pdf_manifest_path: Path
    chroma_db_path: Path
    chroma_collection_name: str

    default_tenant_id: str
    default_user_id: str
    max_query_rows: int
    max_sql_retries: int

    allow_db_writes: bool
    write_allowed_roles: List[str]
    enable_audit_logging: bool

    allowed_roles: List[str]
    role_permission_overrides: Dict[str, Dict[str, Any]]
    user_role_overrides: Dict[str, List[str]]

    ollama_base_url: str
    hyde_model: str
    hyde_temperature: float
    embedding_model: str
    reranker_model: str
    candidate_top_k: int
    final_top_k: int
    doc_version: str
    include_inactive_docs: bool
    base_model: str
    max_retries: int
    sandbox_image: str
    sandbox_output_dir: Path
    sandbox_timeout_seconds: int
    max_python_retries: int
    compaction_message_limit: int
    llm_backend: str
    cloud_model: str
    cloud_model_provider: str
    vllm_base_url: str
    vllm_model: str
    gpu_vram_budget_gb: float
    langsmith_tracing: bool
    langsmith_project: str
    langsmith_api_key: str
    postgres_uri: str


def load_settings() -> Settings:
    """Build a ``Settings`` instance from environment variables and ``.env``."""
    _load_env_file()

    allowed_roles = _parse_csv(
        "ALLOWED_ROLES",
        "finops,analyst,hr_admin,executive,dba_approver,intern",
    )

    raw_perm_overrides = _parse_json("ROLE_PERMISSIONS_OVERRIDES_JSON", {})
    normalized_perm_overrides = {
        role.strip().lower(): perms
        for role, perms in raw_perm_overrides.items()
        if isinstance(perms, dict)
    }

    raw_user_overrides = _parse_json("USER_ROLE_OVERRIDES_JSON", {})
    normalized_user_overrides = {
        uid.strip(): [r.strip().lower() for r in roles if r.strip()]
        for uid, roles in raw_user_overrides.items()
        if isinstance(roles, list)
    }

    return Settings(
        project_root=PROJECT_ROOT,
        quantquery_db_path=_resolve_path(
            "QUANTQUERY_DB_PATH", "app/data/quantquery.db"
        ),
        users_rbac_path=_resolve_path(
            "USERS_RBAC_PATH", "app/data/users_rbac.json"
        ),
        pdf_dir=_resolve_path("PDF_DIR", "app/data/pdfs"),
        pdf_manifest_path=_resolve_path(
            "PDF_MANIFEST_PATH", "app/data/pdfs/pdfs_metadata.json"
        ),
        chroma_db_path=_resolve_path("CHROMA_DB_PATH", "app/data/chroma_db"),
        chroma_collection_name=os.getenv(
            "CHROMA_COLLECTION_NAME", "enterprise_data_catalog"
        ).strip(),
        default_tenant_id=os.getenv(
            "DEFAULT_TENANT_ID", "tenant_acme"
        ).strip(),
        default_user_id=os.getenv("DEFAULT_USER_ID", "u_alice_finops").strip(),
        max_query_rows=_parse_int("MAX_QUERY_ROWS", 100),
        max_sql_retries=_parse_int("MAX_SQL_RETRIES", 3),
        allow_db_writes=_parse_bool("ALLOW_DB_WRITES", False),
        write_allowed_roles=_parse_csv("WRITE_ALLOWED_ROLES", ""),
        enable_audit_logging=_parse_bool("ENABLE_AUDIT_LOGGING", True),
        allowed_roles=allowed_roles,
        role_permission_overrides=normalized_perm_overrides,
        user_role_overrides=normalized_user_overrides,
        ollama_base_url=os.getenv(
            "OLLAMA_BASE_URL", "http://localhost:11434"
        ).strip(),
        hyde_model=os.getenv("HYDE_MODEL", "llama3.2:latest").strip(),
        hyde_temperature=_parse_float("HYDE_TEMPERATURE", 0.1),
        embedding_model=os.getenv(
            "EMBEDDING_MODEL", "nomic-embed-text"
        ).strip(),
        reranker_model=os.getenv(
            "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
        ).strip(),
        candidate_top_k=_parse_int("CANDIDATE_TOP_K", 10),
        final_top_k=_parse_int("FINAL_TOP_K", 3),
        doc_version=os.getenv("DOC_VERSION", "v2").strip(),
        include_inactive_docs=_parse_bool("INCLUDE_INACTIVE_DOCS", False),
        base_model=os.getenv("BASE_MODEL", "llama3.2:latest").strip(),
        max_retries=_parse_int("MAX_RETRIES", 3),
        sandbox_image=os.getenv(
            "SANDBOX_IMAGE", "quantquery-sandbox:latest"
        ).strip(),
        sandbox_output_dir=_resolve_path(
            "SANDBOX_OUTPUT_DIR", "app/data/artifacts"
        ),
        sandbox_timeout_seconds=_parse_int("SANDBOX_TIMEOUT_SECONDS", 15),
        max_python_retries=_parse_int("MAX_PYTHON_RETRIES", 3),
        compaction_message_limit=_parse_int("COMPACTION_MESSAGE_LIMIT", 6),
        llm_backend=os.getenv("LLM_BACKEND", "ollama").strip().lower(),
        cloud_model=os.getenv("CLOUD_MODEL", "gpt-4o").strip(),
        cloud_model_provider=os.getenv(
            "CLOUD_MODEL_PROVIDER", "openai"
        ).strip(),
        vllm_base_url=os.getenv(
            "VLLM_BASE_URL", "http://localhost:8001/v1"
        ).strip(),
        vllm_model=os.getenv(
            "VLLM_MODEL", "llama3.2:latest"
        ).strip(),
        gpu_vram_budget_gb=_parse_float("GPU_VRAM_BUDGET_GB", 16.0),
        langsmith_tracing=_parse_bool("LANGSMITH_TRACING", False),
        langsmith_project=os.getenv(
            "LANGSMITH_PROJECT", "quantquery-prod"
        ).strip(),
        langsmith_api_key=os.getenv("LANGSMITH_API_KEY", "").strip(),
        postgres_uri=os.getenv(
            "POSTGRES_URI",
            "postgresql://quantquery:quantquery@localhost:5432/quantquery",
        ).strip(),
    )


settings = load_settings()


def reload_settings() -> Settings:
    """Reload settings from ``.env`` at runtime."""
    global settings
    settings = load_settings()
    return settings


def filter_allowed_roles(roles: List[str]) -> List[str]:
    """Normalize and filter roles against ``settings.allowed_roles``."""
    allowed = set(settings.allowed_roles)
    return [
        r.strip().lower()
        for r in roles
        if isinstance(r, str) and r.strip().lower() in allowed
    ]


def _load_role_permissions_from_db() -> Dict[str, Dict[str, Any]]:
    """Read live role permissions from ``quantquery.db -> role_permissions``."""
    if not settings.quantquery_db_path.exists():
        return {}

    conn = sqlite3.connect(str(settings.quantquery_db_path))
    try:
        rows = conn.execute(
            """
            SELECT role_name, tables_json, columns_json, can_write
            FROM role_permissions
            """
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()

    permissions: Dict[str, Dict[str, Any]] = {}
    for role_name, tables_json, columns_json, can_write in rows:
        permissions[role_name.strip().lower()] = {
            "tables": json.loads(tables_json),
            "columns": json.loads(columns_json),
            "can_write": bool(can_write),
        }
    return permissions


def get_role_permissions() -> Dict[str, Dict[str, Any]]:
    """Return live role permissions from DB + ``.env`` overrides, filtered by ``ALLOWED_ROLES``."""
    merged = _load_role_permissions_from_db()
    for role, override in settings.role_permission_overrides.items():
        merged[role] = override

    allowed = set(settings.allowed_roles)
    return {
        role: perms
        for role, perms in merged.items()
        if role in allowed
    }


def _load_users_from_db() -> List[Dict[str, Any]]:
    """Read live users from ``quantquery.db -> users``."""
    if not settings.quantquery_db_path.exists():
        return []

    conn = sqlite3.connect(str(settings.quantquery_db_path))
    try:
        rows = conn.execute(
            """
            SELECT
                user_id,
                full_name,
                email,
                tenant_id,
                roles_json,
                can_approve_hitl,
                description
            FROM users
            """
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()

    return [
        {
            "user_id": row[0],
            "full_name": row[1],
            "email": row[2],
            "tenant_id": row[3],
            "roles": json.loads(row[4]),
            "can_approve_hitl": bool(row[5]),
            "description": row[6],
        }
        for row in rows
    ]


def get_users_rbac() -> List[Dict[str, Any]]:
    """Load users from ``quantquery.db`` (fallback ``users_rbac.json``) + ``.env`` overrides."""
    users = _load_users_from_db()
    if not users and settings.users_rbac_path.exists():
        with settings.users_rbac_path.open("r", encoding="utf-8") as handle:
            users = json.load(handle).get("users", [])

    resolved: List[Dict[str, Any]] = []
    for user in users:
        entry = dict(user)
        uid = entry.get("user_id", "")
        raw_roles = settings.user_role_overrides.get(uid, entry.get("roles", []))
        entry["roles"] = filter_allowed_roles(raw_roles)
        resolved.append(entry)

    return resolved


def get_user_context(user_id: Optional[str] = None) -> Dict[str, Any]:
    """Look up a user's tenant, roles, and HITL approval flag."""
    target_id = user_id or settings.default_user_id
    for user in get_users_rbac():
        if user.get("user_id") == target_id:
            return user
    raise ValueError(f"Unknown user_id '{target_id}'.")


def can_role_write(user_roles: List[str]) -> bool:
    """Return True only when ``ALLOW_DB_WRITES=true`` and a role is permitted."""
    if not settings.allow_db_writes:
        return False

    normalized = filter_allowed_roles(user_roles)
    if not normalized:
        return False

    # If WRITE_ALLOWED_ROLES is explicitly configured in .env, use it.
    if settings.write_allowed_roles:
        allowed_writers = set(settings.write_allowed_roles)
        return any(role in allowed_writers for role in normalized)

    # Otherwise derive write permission from quantquery.db -> role_permissions.
    role_perms = get_role_permissions()
    return any(
        bool(role_perms.get(role, {}).get("can_write", False))
        for role in normalized
    )
