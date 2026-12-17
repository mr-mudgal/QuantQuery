from core.config import settings
from langchain_core.prompts import ChatPromptTemplate
from graph.state import GeneratedSQL, QuantQueryState
from llm.provider import get_structured_model

structured_llm = get_structured_model(
    GeneratedSQL,
    model_name=settings.base_model,
    temperature=0,
    num_predict=512,
)

SQL_GENERATOR_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are an expert SQLite Text-to-SQL engineer.\n"
            "Generate a single valid SQLite query using ONLY the tables, columns, "
            "and business rules provided in the grounded schema context.\n"
            "Do not invent table or column names, and do not wrap the SQL in "
            "markdown code fences. Keep reasoning concise (1-2 sentences).\n"
            "Always return valid JSON with ALL 3 required keys: "
            '"reasoning" (string), "sql_query" (string), and "target_tables" (list of table names).\n'
            "If the user's question requires a column or concept that does not exist "
            "in the schema context, do NOT invent a column name — set sql_query to "
            '"" (empty string) and explain what is missing in reasoning.',
        ),
        (
            "human",
            "### 1. Grounded Schema & Policy Context\n"
            "{schema_context}\n\n"
            "### 2. Previous Attempt & Error Context\n"
            "{error_context}\n\n"
            "### 3. User Question\n"
            "{question}",
        ),
    ]
)

sql_generator_chain = SQL_GENERATOR_PROMPT | structured_llm


def sql_generator_node(state: QuantQueryState) -> dict:
    """Generate or self-heal a SQL query from grounded schema and error context."""
    schema_context = state.get("schema_context", "")
    retry_count = state.get("retry_count", 0)
    previous_sql = state.get("sql_query", "")

    validation_result = state.get("validation_result")
    validation_error = (
        validation_result.error_message
        if validation_result and not validation_result.is_valid
        else None
    )
    execution_error = state.get("execution_error")

    error_parts = []
    if validation_error:
        error_parts.append(f"Validation Error: {validation_error}")
    if execution_error:
        error_parts.append(f"Execution Error: {execution_error}")

    if retry_count > 0 and error_parts:
        error_context = (
            "Your previous SQL query failed. Analyze the error message(s) below "
            "and fix the broken SQL.\n"
            f"Previous SQL:\n{previous_sql}\n\n"
            + "\n".join(error_parts)
        )
    else:
        error_context = "None (initial generation attempt)."

    result: GeneratedSQL = sql_generator_chain.invoke(
        {
            "schema_context": schema_context,
            "error_context": error_context,
            "question": state["question"],
        }
    )

    return {
    "sql_query": result.sql_query,
    "retry_count": retry_count + 1,
    "execution_error": result.reasoning if not result.sql_query.strip() else None,
    }