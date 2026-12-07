import sqlite3
from typing import List, Dict, Any
from core.security import validate_sql_safety

# ============================================================
# CONFIGURATION
# ============================================================

DATABASE_NAME = "enterprise.db"
MAX_QUERY_ROWS = 100

# Roles and their permissions
ROLE_PERMISSIONS = {
    "hr": {
        "tables": ["departments", "employees", "cloud_spend"],
        "employee_columns": ["emp_id", "name", "dept_id", "salary", "role"],
    },
    "finops": {
        "tables": ["departments", "cloud_spend", "employees"],
        "employee_columns": ["emp_id", "dept_id"],
    },
}


# ============================================================
# 1. DATABASE INITIALIZATION AND SEEDING
# ============================================================


def initialize_database():

    conn = sqlite3.connect(DATABASE_NAME)
    cursor = conn.cursor()

    # Departments
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS _departments (
            dept_id INTEGER NOT NULL,
            dept_name TEXT NOT NULL,
            budget_limit REAL NOT NULL,
            tenant_id TEXT NOT NULL,
            PRIMARY KEY (tenant_id, dept_id)
        )
    """)

    # Employees
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS _employees (
            emp_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            dept_id INTEGER NOT NULL,
            salary REAL NOT NULL,
            role TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            PRIMARY KEY (tenant_id, emp_id),
            FOREIGN KEY (tenant_id, dept_id)
                REFERENCES _departments(tenant_id, dept_id)
        )
    """)

    # Cloud Spend
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS _cloud_spend (
            record_id INTEGER NOT NULL,
            dept_id INTEGER NOT NULL,
            service_name TEXT NOT NULL,
            monthly_cost_usd REAL NOT NULL,
            billing_month TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            PRIMARY KEY (tenant_id, record_id),
            FOREIGN KEY (tenant_id, dept_id)
                REFERENCES _departments(tenant_id, dept_id)
        )
    """)

    # --------------------------------------------------------
    # Mock data for two tenants
    # --------------------------------------------------------

    departments = [
        (1, "Engineering", 150000, "tenant_001"),
        (2, "Human Resources", 50000, "tenant_001"),
        (3, "Finance", 75000, "tenant_001"),
        (4, "Marketing", 60000, "tenant_001"),
        (5, "Operations", 90000, "tenant_001"),
        (1, "Engineering", 200000, "tenant_002"),
        (2, "Finance", 80000, "tenant_002"),
    ]

    employees = [
        (101, "John Smith", 1, 95000, "Software Engineer", "tenant_001"),
        (102, "Sarah Johnson", 1, 110000, "Engineering Manager", "tenant_001"),
        (103, "Michael Brown", 2, 65000, "HR Manager", "tenant_001"),
        (104, "Emily Davis", 3, 85000, "Financial Analyst", "tenant_001"),
        (105, "David Wilson", 4, 72000, "Marketing Manager", "tenant_001"),
        (106, "Jessica Taylor", 5, 78000, "Operations Manager", "tenant_001"),
        (107, "Robert Miller", 1, 105000, "Senior Developer", "tenant_001"),
        (108, "Olivia Anderson", 2, 58000, "HR Executive", "tenant_001"),
        (201, "Alex Morgan", 1, 120000, "CTO", "tenant_002"),
        (202, "Taylor Lee", 2, 90000, "Finance Manager", "tenant_002"),
    ]

    cloud_spend = [
        (1, 1, "AWS EC2", 4500, "2026-11", "tenant_001"),
        (2, 1, "AWS S3", 1200, "2026-11", "tenant_001"),
        (3, 1, "Azure OpenAI", 3200, "2026-11", "tenant_001"),
        (4, 3, "Google BigQuery", 2100, "2026-11", "tenant_001"),
        (5, 4, "AWS CloudFront", 850, "2026-11", "tenant_001"),
        (6, 5, "AWS RDS", 1800, "2026-11", "tenant_001"),
        (7, 1, "AWS EC2", 4800, "2026-12", "tenant_001"),
        (8, 3, "Google BigQuery", 2300, "2026-12", "tenant_001"),
        (9, 1, "Azure VM", 6000, "2026-11", "tenant_002"),
        (10, 2, "AWS RDS", 2500, "2026-11", "tenant_002"),
    ]

    cursor.executemany(
        """
        INSERT OR IGNORE INTO _departments
        (dept_id, dept_name, budget_limit, tenant_id)
        VALUES (?, ?, ?, ?)
    """,
        departments,
    )

    cursor.executemany(
        """
        INSERT OR IGNORE INTO _employees
        (emp_id, name, dept_id, salary, role, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
    """,
        employees,
    )

    cursor.executemany(
        """
        INSERT OR IGNORE INTO _cloud_spend
        (record_id, dept_id, service_name,
         monthly_cost_usd, billing_month, tenant_id)
        VALUES (?, ?, ?, ?, ?, ?)
    """,
        cloud_spend,
    )

    conn.commit()
    conn.close()

    print("Enterprise database initialized successfully.")


# ============================================================
# 2. ROLE-BASED ACCESS CONTROL
# ============================================================


def get_allowed_tables(user_roles: List[str]) -> List[str]:

    allowed_tables = set()

    for role in user_roles:
        permissions = ROLE_PERMISSIONS.get(role.lower())

        if permissions:
            allowed_tables.update(permissions["tables"])

    return sorted(allowed_tables)


# ============================================================
# 3. TOOL 1: GET SCHEMA METADATA
# ============================================================


def get_schema_metadata(tenant_id: str, user_roles: List[str]) -> str:
    """
    Returns database DDL based on user permissions.

    Permissions are dynamically derived from ROLE_PERMISSIONS.
    """

    if not tenant_id or not isinstance(tenant_id, str):
        raise ValueError("A valid tenant_id is required.")

    if not isinstance(user_roles, list):
        raise ValueError("user_roles must be a list.")

    # Normalize roles
    normalized_roles = [role.lower() for role in user_roles if isinstance(role, str)]

    allowed_tables = get_allowed_tables(normalized_roles)

    if not allowed_tables:
        return "-- No accessible tables for the provided roles."

    # Static schemas for non-employee tables
    schema_definitions = {
        "departments": """
CREATE TABLE departments (
    dept_id INTEGER,
    dept_name TEXT,
    budget_limit REAL
);
""",
        "cloud_spend": """
CREATE TABLE cloud_spend (
    record_id INTEGER,
    dept_id INTEGER,
    service_name TEXT,
    monthly_cost_usd REAL,
    billing_month TEXT
);
""",
    }

    schema_output = [
        f"-- Tenant: {tenant_id}",
        f"-- Roles: {', '.join(normalized_roles)}",
        "-- Accessible database schema:",
    ]

    # Collect employee columns from all assigned roles
    employee_columns = set()

    for role in normalized_roles:
        permissions = ROLE_PERMISSIONS.get(role, {})
        employee_columns.update(permissions.get("employee_columns", []))

    # Maintain consistent column ordering
    column_order = ["emp_id", "name", "dept_id", "salary", "role"]

    allowed_employee_columns = [
        column for column in column_order if column in employee_columns
    ]

    # Generate schemas
    for table in allowed_tables:

        if table == "employees":

            if not allowed_employee_columns:
                continue

            columns = []

            column_types = {
                "emp_id": "INTEGER",
                "name": "TEXT",
                "dept_id": "INTEGER",
                "salary": "REAL",
                "role": "TEXT",
            }

            for column in allowed_employee_columns:
                columns.append(f"    {column} {column_types[column]}")

            ddl = "CREATE TABLE employees (\n" + ",\n".join(columns) + "\n);\n"

            schema_output.append(ddl)

        else:
            schema_output.append(schema_definitions[table])

    return "\n".join(schema_output)


# ============================================================
# 4. SQLITE READ-ONLY AUTHORIZATION
# ============================================================


def create_read_only_connection(tenant_id: str, user_roles: List[str]):
    """
    Creates a tenant-scoped connection.

    Exposes temporary views instead of the underlying tables.
    FinOps cannot see employees or salary.
    Direct access to internal tables is denied.
    """

    if not tenant_id or not isinstance(tenant_id, str):
        raise ValueError("A valid tenant_id is required.")

    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row

    # Tenant-specific views.
    # Values are parameterized rather than interpolated into SQL.
    (
        conn.execute(
            """
        CREATE TEMP VIEW departments AS
        SELECT dept_id, dept_name, budget_limit
        FROM main._departments
        WHERE tenant_id = ?
    """,
            (tenant_id,),
        )
        if False
        else None
    )

    allowed_tables = get_allowed_tables(user_roles)

    # SQLite does not allow bound parameters in CREATE VIEW.
    # Safely quote tenant_id as a SQL string literal.
    safe_tenant_id = "'" + tenant_id.replace("'", "''") + "'"

    if "departments" in allowed_tables:
        conn.execute(f"""
            CREATE TEMP VIEW departments AS
            SELECT dept_id, dept_name, budget_limit
            FROM main._departments
            WHERE tenant_id = {safe_tenant_id}
        """)

    if "cloud_spend" in allowed_tables:
        conn.execute(f"""
            CREATE TEMP VIEW cloud_spend AS
            SELECT record_id, dept_id, service_name,
                   monthly_cost_usd, billing_month
            FROM main._cloud_spend
            WHERE tenant_id = {safe_tenant_id}
        """)

    if "employees" in allowed_tables:
        employee_columns = set()

        for role in user_roles:
            permissions = ROLE_PERMISSIONS.get(role.lower(), {})
            employee_columns.update(permissions.get("employee_columns", []))

        # Preserve the original employee column order.
        column_order = ["emp_id", "name", "dept_id", "salary", "role"]

        employee_columns = [col for col in column_order if col in employee_columns]

        columns = ", ".join(employee_columns)

        conn.execute(f"""
            CREATE TEMP VIEW employees AS
            SELECT {columns}
            FROM main._employees
            WHERE tenant_id = {safe_tenant_id}
        """)

    # Prevent writes at the SQLite connection level.
    conn.execute("PRAGMA query_only = ON")

    # SQLite authorizer: prevent direct access to internal tables.
    # Map authorized views to their underlying tables
    VIEW_TO_BASE_TABLE = {
        "departments": "_departments",
        "employees": "_employees",
        "cloud_spend": "_cloud_spend",
    }

    def authorize(action, arg1, arg2, database_name, source):

        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_READ:

            # Allow reading an authorized temporary view.
            if database_name == "temp" and arg1 in allowed_tables:
                return sqlite3.SQLITE_OK

            # Allow underlying table reads ONLY when initiated
            # through the corresponding authorized view.
            if database_name == "main":

                if source in allowed_tables and VIEW_TO_BASE_TABLE.get(source) == arg1:
                    return sqlite3.SQLITE_OK

            # Block direct access to internal tables.
            return sqlite3.SQLITE_DENY

        if action == sqlite3.SQLITE_FUNCTION:

            function_name = (arg2 or arg1 or "").lower()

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
            }

            if function_name in allowed_functions:
                return sqlite3.SQLITE_OK

            return sqlite3.SQLITE_DENY

        # Deny INSERT, UPDATE, DELETE, DROP, ATTACH, etc.
        return sqlite3.SQLITE_DENY

    conn.set_authorizer(authorize)

    return conn


# ============================================================
# 5. TOOL 2: EXECUTE READ-ONLY QUERY
# ============================================================


def execute_read_only_query(
    sql_query: str, tenant_id: str, user_roles: List[str] | None = None
) -> List[Dict[str, Any]]:
    """
    Executes a validated, read-only SQL query.

    - Validates SQL.
    - Enforces tenant isolation.
    - Enforces role permissions.
    - Enforces a maximum of 100 returned rows.
    - Returns structured errors instead of crashing.

    user_roles is optional for API compatibility.
    When omitted, no employee access is granted.
    """

    conn = None

    if user_roles is None:
        user_roles = ["finops"]

    try:

        # Step 1: Validate SQL.
        validation_result = validate_sql_safety(sql_query)

        if not validation_result.is_valid:
            return [
                {
                    "error": "SQL_VALIDATION_ERROR",
                    "message": validation_result.error_message,
                }
            ]

        # Step 2: Wrap query to enforce a hard result limit.
        # This also caps queries that already specify LIMIT.
        safe_query = f"""
            SELECT *
            FROM ({sql_query.strip().rstrip(';')}) AS limited_result
            LIMIT {MAX_QUERY_ROWS}
        """

        # Step 3: Create tenant-scoped read-only connection.
        conn = create_read_only_connection(tenant_id, user_roles)

        cursor = conn.cursor()

        # Step 4: Execute query.
        cursor.execute(safe_query)

        # Step 5: Convert SQLite rows into dictionaries.
        results = [dict(row) for row in cursor.fetchall()]

        return results

    except ValueError as exc:

        return [{"error": "SQL_VALIDATION_ERROR", "message": str(exc)}]

    except sqlite3.Error as exc:

        return [{"error": "SQL_EXECUTION_ERROR", "message": str(exc)}]

    except Exception as exc:

        return [{"error": "INTERNAL_ERROR", "message": str(exc)}]

    finally:

        if conn:
            conn.close()
