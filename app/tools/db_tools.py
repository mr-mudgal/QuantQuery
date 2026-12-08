"""Database tools for QuantQuery.

All paths, RBAC permissions, row limits, write toggles, and audit logging
are driven by the root ``.env`` file via ``core.config.settings``.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from core.config import (
    can_role_write,
    filter_allowed_roles,
    get_role_permissions,
    get_user_context,
    settings,
)
from core.security import validate_sql_safety


def _get_db_path() -> str:
    return str(settings.quantquery_db_path)


def _introspect_tables(conn: sqlite3.Connection) -> Dict[str, List[Tuple[str, str]]]:
    """Return ``{table_name: [(col_name, col_type), ...]}`` from ``quantquery.db``."""
    cursor = conn.cursor()
    rows = cursor.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()

    schema: Dict[str, List[Tuple[str, str]]] = {}
    for (table_name,) in rows:
        cols = cursor.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        schema[table_name] = [
            (col[1], (col[2] or "TEXT").upper()) for col in cols
        ]
    return schema


# ============================================================
# 1. ROLE-BASED ACCESS CONTROL (FROM .env)
# ============================================================


def get_allowed_tables(user_roles: List[str]) -> List[str]:
    """Return sorted list of tables accessible to ``user_roles``."""
    role_permissions = get_role_permissions()
    allowed_tables = set()

    for role in filter_allowed_roles(user_roles):
        perms = role_permissions.get(role)
        if perms:
            allowed_tables.update(perms.get("tables", []))

    return sorted(allowed_tables)


def get_allowed_columns(
    table_name: str,
    user_roles: List[str],
    available_columns: List[str],
) -> List[str]:
    """Return ordered columns in ``table_name`` accessible to ``user_roles``."""
    role_permissions = get_role_permissions()
    allowed_set = set()

    for role in filter_allowed_roles(user_roles):
        perms = role_permissions.get(role)
        if not perms or table_name not in perms.get("tables", []):
            continue
        col_map = perms.get("columns", {})
        role_cols = col_map.get(table_name, ["*"])
        if "*" in role_cols:
            return list(available_columns)
        allowed_set.update(role_cols)

    return [col for col in available_columns if col in allowed_set]


# ============================================================
# 2. TOOL 1: GET SCHEMA METADATA
# ============================================================


def get_schema_metadata(
    tenant_id: Optional[str] = None,
    user_roles: Optional[List[str]] = None,
    user_id: Optional[str] = None,
) -> str:
    """Return dynamic DDL from ``quantquery.db`` scoped by tenant and RBAC."""
    if user_id and (not tenant_id or user_roles is None):
        ctx = get_user_context(user_id)
        tenant_id = tenant_id or ctx["tenant_id"]
        user_roles = ctx["roles"] if user_roles is None else user_roles

    tenant_id = tenant_id or settings.default_tenant_id
    if not tenant_id or not isinstance(tenant_id, str):
        raise ValueError("A valid tenant_id is required.")

    if user_roles is None or not isinstance(user_roles, list):
        raise ValueError("user_roles must be a list.")

    normalized_roles = filter_allowed_roles(user_roles)
    allowed_tables = get_allowed_tables(normalized_roles)

    if not allowed_tables:
        return "-- No accessible tables for the provided roles."

    conn = sqlite3.connect(_get_db_path())
    try:
        db_schema = _introspect_tables(conn)
    finally:
        conn.close()

    schema_output = [
        f"-- Tenant: {tenant_id}",
        f"-- Roles: {', '.join(normalized_roles)}",
        "-- Accessible database schema:",
    ]

    for table_name in allowed_tables:
        if table_name not in db_schema:
            continue

        col_defs = db_schema[table_name]
        available_cols = [name for name, _ in col_defs]
        type_map = dict(col_defs)

        allowed_cols = get_allowed_columns(
            table_name, normalized_roles, available_cols
        )
        if not allowed_cols:
            continue

        col_lines = [f"    {col} {type_map[col]}" for col in allowed_cols]
        ddl = (
            f"CREATE TABLE {table_name} (\n"
            + ",\n".join(col_lines)
            + "\n);\n"
        )
        schema_output.append(ddl)

    return "\n".join(schema_output)


# ============================================================
# 3. SQLITE TENANT-SCOPED CONNECTION & AUTHORIZER
# ============================================================


def create_scoped_connection(
    tenant_id: str,
    user_roles: List[str],
    allow_writes: bool = False,
) -> sqlite3.Connection:
    """Create a tenant-scoped SQLite connection with temp views and authorizer."""
    if not tenant_id or not isinstance(tenant_id, str):
        raise ValueError("A valid tenant_id is required.")

    normalized_roles = filter_allowed_roles(user_roles)
    allowed_tables = get_allowed_tables(normalized_roles)

    conn = sqlite3.connect(_get_db_path())
    conn.row_factory = sqlite3.Row

    db_schema = _introspect_tables(conn)
    safe_tenant_id = "'" + tenant_id.replace("'", "''") + "'"

    active_views: List[str] = []
    for table_name in allowed_tables:
        if table_name not in db_schema:
            continue

        available_cols = [name for name, _ in db_schema[table_name]]
        allowed_cols = get_allowed_columns(
            table_name, normalized_roles, available_cols
        )
        if not allowed_cols:
            continue

        cols_sql = ", ".join(f'"{col}"' for col in allowed_cols)
        where_sql = (
            f" WHERE tenant_id = {safe_tenant_id}"
            if "tenant_id" in available_cols
            else ""
        )
        conn.execute(
            f'CREATE TEMP VIEW "{table_name}" AS '
            f'SELECT {cols_sql} FROM main."{table_name}"{where_sql}'
        )
        active_views.append(table_name)

    writes_permitted = bool(allow_writes and can_role_write(normalized_roles))
    if not writes_permitted:
        conn.execute("PRAGMA query_only = ON")

    allowed_functions = {
        "count",
        "sum",
        "avg",
        "min",
        "max",
        "round",
        "lower",
        "upper",
        "length",
        "coalesce",
        "ifnull",
        "nullif",
        "abs",
        "strftime",
        "date",
    }

    def authorize(action, arg1, arg2, database_name, source):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_READ:
            if database_name == "temp" and arg1 in active_views:
                return sqlite3.SQLITE_OK
            if database_name == "main" and source in active_views and source == arg1:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        if action == sqlite3.SQLITE_FUNCTION:
            function_name = (arg2 or arg1 or "").lower()
            if function_name in allowed_functions:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        if writes_permitted and action in {
            sqlite3.SQLITE_INSERT,
            sqlite3.SQLITE_UPDATE,
            sqlite3.SQLITE_DELETE,
        }:
            if database_name == "main" and arg1 in active_views:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        return sqlite3.SQLITE_DENY

    conn.set_authorizer(authorize)
    return conn


# Backwards-compatible alias
def create_read_only_connection(
    tenant_id: str, user_roles: List[str]
) -> sqlite3.Connection:
    return create_scoped_connection(
        tenant_id=tenant_id, user_roles=user_roles, allow_writes=False
    )


# ============================================================
# 4. AUDIT LOGGING HELPER
# ============================================================


def _record_audit_log(
    tenant_id: str,
    user_id: str,
    executed_sql: str,
    status: str,
) -> None:
    if not settings.enable_audit_logging:
        return

    conn = None
    try:
        conn = sqlite3.connect(_get_db_path())
        conn.execute(
            """
            INSERT INTO query_audit_log (
                tenant_id,
                user_id,
                executed_sql,
                status,
                timestamp
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                user_id,
                executed_sql.strip(),
                status,
                datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            ),
        )
        conn.commit()
    except sqlite3.Error:
        pass
    finally:
        if conn:
            conn.close()


# ============================================================
# 5. TOOL 2: EXECUTE QUERY (READ-ONLY OR CONFIGURED WRITES)
# ============================================================


def execute_query(
    sql_query: str,
    tenant_id: Optional[str] = None,
    user_roles: Optional[List[str]] = None,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Execute a validated, tenant-isolated, RBAC-scoped SQL query."""
    if user_id and (not tenant_id or user_roles is None):
        ctx = get_user_context(user_id)
        tenant_id = tenant_id or ctx["tenant_id"]
        user_roles = ctx["roles"] if user_roles is None else user_roles

    effective_user_id = user_id or settings.default_user_id
    effective_tenant_id = tenant_id or settings.default_tenant_id
    if user_roles is None:
        effective_roles = get_user_context(effective_user_id)["roles"]
    else:
        effective_roles = filter_allowed_roles(user_roles)

    writes_permitted = can_role_write(effective_roles)
    conn = None

    try:
        validation_result = validate_sql_safety(
            sql_query, allow_writes=writes_permitted
        )
        if not validation_result.is_valid:
            _record_audit_log(
                effective_tenant_id,
                effective_user_id,
                sql_query,
                "BLOCKED_ACL",
            )
            return [
                {
                    "error": "SQL_VALIDATION_ERROR",
                    "message": validation_result.error_message,
                }
            ]

        conn = create_scoped_connection(
            effective_tenant_id,
            effective_roles,
            allow_writes=writes_permitted,
        )
        cursor = conn.cursor()

        cleaned_sql = sql_query.strip().rstrip(";")
        first_kw = cleaned_sql.split(None, 1)[0].upper()

        if first_kw in {"SELECT", "WITH"}:
            safe_query = (
                f"SELECT * FROM ({cleaned_sql}) AS limited_result "
                f"LIMIT {settings.max_query_rows}"
            )
            cursor.execute(safe_query)
            results = [dict(row) for row in cursor.fetchall()]
        else:
            cursor.execute(cleaned_sql)
            conn.commit()
            results = [{"rows_affected": cursor.rowcount}]

        _record_audit_log(
            effective_tenant_id,
            effective_user_id,
            sql_query,
            "SUCCESS",
        )
        return results

    except ValueError as exc:
        _record_audit_log(
            effective_tenant_id,
            effective_user_id,
            sql_query,
            "VALIDATION_ERROR",
        )
        return [{"error": "SQL_VALIDATION_ERROR", "message": str(exc)}]

    except sqlite3.Error as exc:
        _record_audit_log(
            effective_tenant_id,
            effective_user_id,
            sql_query,
            "SQL_EXECUTION_ERROR",
        )
        return [{"error": "SQL_EXECUTION_ERROR", "message": str(exc)}]

    except Exception as exc:
        _record_audit_log(
            effective_tenant_id,
            effective_user_id,
            sql_query,
            "INTERNAL_ERROR",
        )
        return [{"error": "INTERNAL_ERROR", "message": str(exc)}]

    finally:
        if conn:
            conn.close()


def execute_read_only_query(
    sql_query: str,
    tenant_id: Optional[str] = None,
    user_roles: Optional[List[str]] = None,
    user_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Backwards-compatible entry point for SQL query execution."""
    return execute_query(
        sql_query=sql_query,
        tenant_id=tenant_id,
        user_roles=user_roles,
        user_id=user_id,
    )
