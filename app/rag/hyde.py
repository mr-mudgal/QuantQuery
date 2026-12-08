"""HyDE (Hypothetical Document Embeddings) query generator for QuantQuery.

Dynamically introspects ``quantquery.db`` so HyDE prompts always reflect
the live database schema without hardcoded table or column definitions.
"""

from __future__ import annotations

import sqlite3
from langchain.chat_models import init_chat_model
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from core.config import settings


def get_hyde_llm():
    """Initialize the local Ollama chat model configured in ``.env``."""
    return init_chat_model(
        model=settings.hyde_model,
        model_provider="ollama",
        base_url=settings.ollama_base_url,
        temperature=settings.hyde_temperature,
    )


def build_dynamic_schema_summary() -> str:
    """Introspect ``quantquery.db`` to build a live table/column summary."""
    if not settings.quantquery_db_path.exists():
        return "No database schema available."

    conn = sqlite3.connect(str(settings.quantquery_db_path))
    try:
        tables = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()

        lines = []
        for (table_name,) in tables:
            cols = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
            col_names = ", ".join(col[1] for col in cols)
            lines.append(f"           {table_name}:\n             {col_names}")
        return "\n\n".join(lines) if lines else "No tables found."
    finally:
        conn.close()


HYDE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
        You are an expert database architect working on an
        enterprise Text-to-SQL and RAG system.

        Your task is to generate ONE hypothetical SQL SELECT
        query for the user's natural-language analytics question.

        The query will be used ONLY for semantic retrieval against
        an enterprise database schema catalog and policy corpus.
        It will NOT be executed.

        Rules:

        1. Return only one SQL SELECT query.
        2. Prefer these live enterprise tables and columns when relevant:

{schema_summary}

        3. Use appropriate JOINs, aggregations, GROUP BY,
           HAVING, and ORDER BY clauses.

        4. Preserve the user's business terminology.

        5. Never invent specific dates or years.
           For relative periods such as last month,
           use placeholders such as:
             :previous_month
             :previous_month_start
             :current_month_start

        6. Never assume an unknown column or table exists
           when a relevant known schema column is available.

        7. Do not generate DDL, CREATE TABLE, CREATE INDEX,
           INSERT, UPDATE, DELETE, or DROP statements.

        8. Do not generate explanations, comments,
           or Markdown code fences.

        Return only the hypothetical SQL query.
        """,
        ),
        (
            "human",
            """
        User question:
        {user_question}
        """,
        ),
    ]
)


def get_hyde_chain():
    """Build the LCEL chain for HyDE SQL generation."""
    llm = get_hyde_llm()
    return HYDE_PROMPT | llm | StrOutputParser()


def generate_hypothetical_schema_query(user_question: str) -> str:
    """Generate a hypothetical SQL query from a natural-language question."""
    if not isinstance(user_question, str):
        raise TypeError("user_question must be a string.")

    if not user_question.strip():
        raise ValueError("user_question cannot be empty.")

    try:
        hyde_chain = get_hyde_chain()
        hypothetical_sql = hyde_chain.invoke(
            {
                "user_question": user_question.strip(),
                "schema_summary": build_dynamic_schema_summary(),
            }
        ).strip()

        if not hypothetical_sql:
            raise ValueError("HyDE model returned an empty response.")

        return hypothetical_sql

    except Exception as exc:
        raise RuntimeError(f"HyDE query generation failed: {exc}") from exc
