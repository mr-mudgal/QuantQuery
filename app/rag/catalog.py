
import os
from typing import List, Dict, Any
from langchain_core.documents import Document


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_TENANT_ID = os.getenv(
    "ENTERPRISE_TENANT_ID",
    "tenant_001"
)

DOC_VERSION = "v1"


# ============================================================
# ENTERPRISE DATA CATALOG
# ============================================================

CATALOG_DEFINITIONS: List[Dict[str, Any]] = [

    # --------------------------------------------------------
    # 1. DEPARTMENTS
    # --------------------------------------------------------

    {
        "table_name": "departments",

        "purpose": (
            "Stores enterprise department information, "
            "including department names and allocated budget limits. "
            "Used for organizational reporting, budget monitoring, "
            "department-level cost analysis, and financial planning."
        ),

        "columns": [
            {
                "name": "dept_id",
                "type": "INTEGER",
                "meaning": (
                    "Unique identifier of a department. "
                    "Primary key within a tenant."
                )
            },
            {
                "name": "dept_name",
                "type": "TEXT",
                "meaning": (
                    "Official department name, such as Engineering, "
                    "Finance, Human Resources, or Marketing."
                )
            },
            {
                "name": "budget_limit",
                "type": "REAL",
                "meaning": (
                    "Maximum allocated budget for the department. "
                    "Used to compare allocated budgets against "
                    "actual expenditure."
                )
            },
            {
                "name": "tenant_id",
                "type": "TEXT",
                "meaning": (
                    "Identifies the organization that owns the "
                    "department record. Used for tenant isolation."
                )
            }
        ],

        "business_questions": [
            "What is the budget allocated to each department?",
            "Which department has the highest budget?",
            "What is the total budget across all departments?",
            "Compare department budgets."
        ],

        "joins": [
            (
                "JOIN employees ON "
                "departments.dept_id = employees.dept_id "
                "AND departments.tenant_id = employees.tenant_id"
            ),
            (
                "JOIN cloud_spend ON "
                "departments.dept_id = cloud_spend.dept_id "
                "AND departments.tenant_id = cloud_spend.tenant_id"
            )
        ],

        "allowed_roles": [
            "hr",
            "hr_admin",
            "finops",
            "cloud_admin",
            "executive"
        ],

        "allowed_columns": [
            "dept_id",
            "dept_name",
            "budget_limit",
            "tenant_id"
        ]
    },

    # --------------------------------------------------------
    # 2. EMPLOYEES - GENERAL INFORMATION
    # --------------------------------------------------------

    {
        "table_name": "employees",

        "purpose": (
            "Stores employee organizational information, including "
            "employee identifiers, names, department assignments, "
            "and job designations. Used for workforce reporting, "
            "headcount analysis, and organizational analytics."
        ),

        "columns": [
            {
                "name": "emp_id",
                "type": "INTEGER",
                "meaning": (
                    "Unique employee identifier. Primary key "
                    "within a tenant."
                )
            },
            {
                "name": "name",
                "type": "TEXT",
                "meaning": (
                    "Employee's full name."
                )
            },
            {
                "name": "dept_id",
                "type": "INTEGER",
                "meaning": (
                    "Department identifier associated with "
                    "the employee. References departments.dept_id."
                )
            },
            {
                "name": "role",
                "type": "TEXT",
                "meaning": (
                    "Employee's job designation, such as Software "
                    "Engineer, HR Manager, or Financial Analyst. "
                    "This is the employee's job title, not their "
                    "application access role."
                )
            },
            {
                "name": "tenant_id",
                "type": "TEXT",
                "meaning": (
                    "Identifies the organization that owns "
                    "the employee record."
                )
            }
        ],

        "business_questions": [
            "How many employees work in each department?",
            "List employees belonging to Engineering.",
            "Which department has the highest headcount?",
            "Show employee names and job designations."
        ],

        "joins": [
            (
                "JOIN departments ON "
                "employees.dept_id = departments.dept_id "
                "AND employees.tenant_id = departments.tenant_id"
            )
        ],

        "allowed_roles": [
            "hr",
            "hr_admin"
        ],

        "allowed_columns": [
            "emp_id",
            "name",
            "dept_id",
            "role",
            "tenant_id"
        ]
    },

    # --------------------------------------------------------
    # 3. EMPLOYEES - SENSITIVE SALARY INFORMATION
    # --------------------------------------------------------

    {
        "table_name": "employees",

        "purpose": (
            "Contains confidential employee compensation information. "
            "The salary attribute represents an employee's salary "
            "and supports authorized compensation analysis, payroll "
            "reporting, and workforce cost analysis."
        ),

        "columns": [
            {
                "name": "emp_id",
                "type": "INTEGER",
                "meaning": (
                    "Unique employee identifier used to associate "
                    "compensation information with an employee."
                )
            },
            {
                "name": "salary",
                "type": "REAL",
                "meaning": (
                    "Employee salary amount. Sensitive financial "
                    "information. Access is restricted to explicitly "
                    "authorized roles."
                )
            },
            {
                "name": "dept_id",
                "type": "INTEGER",
                "meaning": (
                    "Department identifier used for authorized "
                    "department-level compensation analysis."
                )
            },
            {
                "name": "tenant_id",
                "type": "TEXT",
                "meaning": (
                    "Identifies the organization that owns "
                    "the compensation record."
                )
            }
        ],

        "business_questions": [
            "What is the average salary by department?",
            "What is the total salary expenditure?",
            "Which department has the highest salary expenditure?",
            "What is the average employee compensation?"
        ],

        "joins": [
            (
                "JOIN departments ON "
                "employees.dept_id = departments.dept_id "
                "AND employees.tenant_id = departments.tenant_id"
            )
        ],

        "allowed_roles": [
            "hr_admin"
        ],

        "allowed_columns": [
            "emp_id",
            "salary",
            "dept_id",
            "tenant_id"
        ]
    },

    # --------------------------------------------------------
    # 4. CLOUD SPEND
    # --------------------------------------------------------

    {
        "table_name": "cloud_spend",

        "purpose": (
            "Tracks monthly cloud infrastructure and platform "
            "expenditure across enterprise departments. Includes "
            "cloud service names, monthly charges, and billing periods. "
            "Used for FinOps reporting, cloud cost optimization, "
            "budget monitoring, and infrastructure cost analysis."
        ),

        "columns": [
            {
                "name": "record_id",
                "type": "INTEGER",
                "meaning": (
                    "Unique identifier for an individual cloud "
                    "spending record."
                )
            },
            {
                "name": "dept_id",
                "type": "INTEGER",
                "meaning": (
                    "Department responsible for the cloud expenditure. "
                    "References departments.dept_id."
                )
            },
            {
                "name": "service_name",
                "type": "TEXT",
                "meaning": (
                    "Name of the cloud service generating the expense, "
                    "such as AWS EC2, AWS S3, Azure OpenAI, "
                    "or Google BigQuery."
                )
            },
            {
                "name": "monthly_cost_usd",
                "type": "REAL",
                "meaning": (
                    "Cloud service charge in USD for the specified "
                    "billing month. Used for cost aggregation, "
                    "trend analysis, and budget comparisons."
                )
            },
            {
                "name": "billing_month",
                "type": "TEXT",
                "meaning": (
                    "Billing period associated with the cloud expense, "
                    "stored in YYYY-MM format."
                )
            },
            {
                "name": "tenant_id",
                "type": "TEXT",
                "meaning": (
                    "Identifies the organization that owns "
                    "the cloud spending record."
                )
            }
        ],

        "business_questions": [
            "What is the total cloud spend by service?",
            "Which department spends the most on cloud infrastructure?",
            "Show monthly cloud spending trends.",
            "Which cloud services have the highest costs?",
            "Compare cloud spending against department budgets."
        ],

        "joins": [
            (
                "JOIN departments ON "
                "cloud_spend.dept_id = departments.dept_id "
                "AND cloud_spend.tenant_id = departments.tenant_id"
            )
        ],

        "allowed_roles": [
            "finops",
            "cloud_admin",
            "executive"
        ],

        "allowed_columns": [
            "record_id",
            "dept_id",
            "service_name",
            "monthly_cost_usd",
            "billing_month",
            "tenant_id"
        ]
    }
]


# ============================================================
# DOCUMENT BUILDER
# ============================================================

def build_catalog_document(
    definition: Dict[str, Any],
    tenant_id: str
) -> Document:
    """
    Converts an enterprise catalog definition into
    a LangChain Document.
    """

    table_name = definition["table_name"]

    # --------------------------------------------------------
    # Build column documentation
    # --------------------------------------------------------

    column_descriptions = []

    for column in definition["columns"]:

        column_descriptions.append(
            f"- {column['name']} ({column['type']}): "
            f"{column['meaning']}"
        )

    columns_text = "\n".join(column_descriptions)

    # --------------------------------------------------------
    # Build business questions
    # --------------------------------------------------------

    business_questions = "\n".join(
        f"- {question}"
        for question in definition["business_questions"]
    )

    # --------------------------------------------------------
    # Build analytical joins
    # --------------------------------------------------------

    joins_text = "\n".join(
        f"- {join}"
        for join in definition["joins"]
    )

    # --------------------------------------------------------
    # Build document content
    # --------------------------------------------------------

    page_content = f"""
TABLE NAME:
{table_name}

PURPOSE / BUSINESS MEANING:
{definition['purpose']}

COLUMN SCHEMAS AND SEMANTIC MEANINGS:
{columns_text}

BUSINESS QUESTIONS THIS TABLE CAN ANSWER:
{business_questions}

SAMPLE ANALYTICAL JOINS:
{joins_text}

TENANT CONTEXT:
This document belongs to tenant '{tenant_id}'.
All queries involving this table must preserve tenant isolation.

ACCESS CONTROL:
Only users whose application roles are included in the
allowed_roles metadata may retrieve this document.
Column-level permissions must also be enforced independently.
""".strip()

    # --------------------------------------------------------
    # Build document metadata
    # --------------------------------------------------------

    metadata = {
        "table_name": table_name,
        "tenant_id": tenant_id,
        "allowed_roles": definition["allowed_roles"],
        "allowed_columns": definition["allowed_columns"],
        "doc_version": DOC_VERSION,
        "is_active": True,
        "document_type": "enterprise_data_catalog"
    }

    return Document(
        page_content=page_content,
        metadata=metadata
    )


# ============================================================
# PUBLIC EXPORT FUNCTION
# ============================================================

def get_enterprise_catalog_documents() -> List[Document]:
    """
    Loads and returns enterprise catalog documents.

    Each document represents a table or business domain entity.

    Returns:
        List[Document]: LangChain documents ready for
        chunking, embedding, and vector indexing.
    """

    tenant_id = DEFAULT_TENANT_ID

    documents = []

    for definition in CATALOG_DEFINITIONS:

        document = build_catalog_document(
            definition=definition,
            tenant_id=tenant_id
        )

        documents.append(document)

    return documents
