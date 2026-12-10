"""Business Reporter & Context Compaction node for QuantQuery."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from core.config import settings
from core.security import redact_sensitive_data, sanitize_retrieved_context
from graph.state import QuantQueryState

MODEL_NAME = getattr(settings, "base_model", settings.hyde_model)

llm = init_chat_model(
    model=MODEL_NAME,
    model_provider="ollama",
    base_url=settings.ollama_base_url,
    temperature=0.1,
)

REPORTER_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are an Executive Business & FinOps Reporter.\n"
            "Synthesize the grounded database results, policy/schema citations, and any "
            "generated chart artifact into a concise, accurate executive briefing.\n\n"
            "RULES:\n"
            "1. Ground every number strictly in the provided query results or policy context.\n"
            "2. Include explicit source citations (e.g., [Source: employees], "
            "[Source: finops_policy_v2.pdf]).\n"
            "3. If a chart artifact path is provided, reference it clearly.\n"
            "4. If an execution or validation error occurred, explain it transparently "
            "without fabricating numbers.",
        ),
        (
            "human",
            "### 1. Grounded Schema & Policy Context\n"
            "{schema_context}\n\n"
            "### 2. Executed SQL & Results Preview\n"
            "SQL: {sql_query}\n"
            "Execution Error: {execution_error}\n"
            "Results ({row_count} total rows):\n{results_preview}\n\n"
            "### 3. Visualization Artifact\n"
            "{chart_info}\n\n"
            "### 4. Prior Context Summary\n"
            "{compacted_summary}\n\n"
            "### 5. User Question\n"
            "{question}",
        ),
    ]
)

reporter_chain = REPORTER_PROMPT | llm | StrOutputParser()


def _compact_results_preview(rows: List[Dict[str, Any]], max_rows: int = 15) -> str:
    if not rows:
        return "No rows returned."
    preview = rows[:max_rows]
    suffix = (
        f"\n... ({len(rows) - max_rows} additional rows omitted)"
        if len(rows) > max_rows
        else ""
    )
    return json.dumps(preview, indent=2, default=str) + suffix


def _build_compacted_summary(
    existing_summary: str,
    messages: List[BaseMessage],
    question: str,
    final_summary: str,
    row_count: int,
) -> str:
    """Compress prior turns and large results into a compact running summary."""
    turn_snippets = []
    for msg in messages[-settings.compaction_message_limit :]:
        content = str(getattr(msg, "content", "")).strip()
        if content:
            role = getattr(msg, "type", "message")
            turn_snippets.append(f"- {role}: {content[:200]}")

    parts = []
    if existing_summary:
        parts.append(f"Previous summary:\n{existing_summary}")
    if turn_snippets:
        parts.append("Recent turns:\n" + "\n".join(turn_snippets))
    parts.append(
        f"Latest Q&A ({row_count} rows): Q='{question}' -> {final_summary[:300]}"
    )
    return redact_sensitive_data("\n\n".join(parts))


def reporter_node(state: QuantQueryState) -> dict:
    """Synthesize final executive briefing, redact PII/secrets, and compact context."""
    query_results = state.get("query_results") or []
    messages = state.get("messages") or []
    existing_summary = state.get("compacted_summary") or ""
    chart_path = state.get("chart_artifact_path")

    safe_schema_context = sanitize_retrieved_context(
        (state.get("schema_context") or "None")[:3000]
    )
    results_preview = _compact_results_preview(query_results)
    chart_info = (
        f"Chart saved at: {chart_path}"
        if chart_path
        else "No chart generated."
    )

    raw_briefing = reporter_chain.invoke(
        {
            "schema_context": safe_schema_context,
            "sql_query": state.get("sql_query") or "None",
            "execution_error": state.get("execution_error") or "None",
            "row_count": len(query_results),
            "results_preview": results_preview,
            "chart_info": chart_info,
            "compacted_summary": existing_summary or "None",
            "question": state["question"],
        }
    )

    # Output guardrail: redact sensitive patterns before saving to state.
    final_summary = redact_sensitive_data(raw_briefing.strip())

    updates: dict = {
        "final_summary": final_summary,
        "messages": [AIMessage(content=final_summary)],
    }

    # Context compaction when message history grows or query_results is large.
    if (
        len(messages) > settings.compaction_message_limit
        or len(query_results) > 20
    ):
        updates["compacted_summary"] = _build_compacted_summary(
            existing_summary=existing_summary,
            messages=messages,
            question=state["question"],
            final_summary=final_summary,
            row_count=len(query_results),
        )

    return updates
