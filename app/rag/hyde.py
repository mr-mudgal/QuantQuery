
from langchain.chat_models import init_chat_model
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser


# ============================================================
# CONFIGURATION
# ============================================================

MODEL_NAME = "llama3.2:latest"

OLLAMA_BASE_URL = "http://localhost:11434"

TEMPERATURE = 0.1


# ============================================================
# 1. INITIALIZE LOCAL CHAT MODEL
# ============================================================

def get_hyde_llm():
    """
    Initializes the local Ollama chat model using
    LangChain's init_chat_model interface.
    """

    return init_chat_model(
        model=MODEL_NAME,
        model_provider="ollama",
        base_url=OLLAMA_BASE_URL,
        temperature=TEMPERATURE
    )


# ============================================================
# 2. HYDE PROMPT TEMPLATE
# ============================================================

HYDE_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        """
        You are an expert database architect working on an
        enterprise Text-to-SQL and RAG system.

        Your task is to generate ONE hypothetical SQL SELECT
        query for the user's natural-language analytics question.

        The query will be used ONLY for semantic retrieval against
        an enterprise database schema catalog. It will NOT be executed.

        Rules:

        1. Return only one SQL SELECT query.
        2. Prefer these known enterprise tables and columns when relevant:

           departments:
             dept_id, dept_name, budget_limit

           employees:
             emp_id, name, dept_id, salary, role

           cloud_spend:
             record_id, dept_id, service_name,
             monthly_cost_usd, billing_month

        3. Use appropriate JOINs, aggregations, GROUP BY,
           HAVING, and ORDER BY clauses.

        4. Preserve the user's business terminology.
           Do not replace "team" with "company" or another
           entity without a reason.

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
        """
    ),
    (
        "human",
        """

        User question:
        {user_question}
        """
    )
])


# ============================================================
# 3. HYDE CHAIN USING LCEL
# ============================================================

def get_hyde_chain():

    llm = get_hyde_llm()

    # LCEL pipeline:
    # Prompt -> LLM -> String Output Parser

    hyde_chain = (
        HYDE_PROMPT
        | llm
        | StrOutputParser()
    )

    return hyde_chain


# ============================================================
# 4. TOOL: GENERATE HYPOTHETICAL SCHEMA QUERY
# ============================================================

def generate_hypothetical_schema_query(
    user_question: str
) -> str:
    """
    Generates a hypothetical SQL query from a
    natural-language enterprise analytics question.

    Args:
        user_question: User's original question.

    Returns:
        Raw hypothetical SQL string.
    """

    if not isinstance(user_question, str):
        raise TypeError("user_question must be a string.")

    if not user_question.strip():
        raise ValueError("user_question cannot be empty.")

    try:

        hyde_chain = get_hyde_chain()

        hypothetical_sql = hyde_chain.invoke({
            "user_question": user_question.strip()
        })

        hypothetical_sql = hypothetical_sql.strip()

        if not hypothetical_sql:
            raise ValueError(
                "HyDE model returned an empty response."
            )

        return hypothetical_sql

    except Exception as exc:

        raise RuntimeError(
            f"HyDE query generation failed: {exc}"
        ) from exc
