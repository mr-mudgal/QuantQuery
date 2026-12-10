"""Data Science specialist node with compacted schema summary & Docker sandbox."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from core.config import settings
from graph.state import QuantQueryState
from tools.sandbox_runner import run_python_in_sandbox

MODEL_NAME = getattr(settings, "base_model", settings.hyde_model)

llm = init_chat_model(
    model=MODEL_NAME,
    model_provider="ollama",
    base_url=settings.ollama_base_url,
    temperature=0,
)

DATA_SCIENCE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a senior Python Data Scientist.\n"
            "Write a standalone Python 3.12 script using ONLY pandas, numpy, and matplotlib "
            "to analyze the dataset and generate a clean, publication-ready chart.\n\n"
            "STRICT RULES:\n"
            "1. Read the input data from '/sandbox_io/data.json' using json or pandas.read_json.\n"
            "2. Use matplotlib.use('Agg') BEFORE importing pyplot. Never call plt.show().\n"
            "3. Save the final figure to '/sandbox_io/chart.png' with dpi=150 and bbox_inches='tight'.\n"
            "4. Print a concise 2-3 line summary of key computed metrics to stdout.\n"
            "5. Return ONLY raw Python code with no markdown fences or explanations.",
        ),
        (
            "human",
            "### 1. Compacted Dataset Profile\n"
            "{dataset_profile}\n\n"
            "### 2. Previous Sandbox Error (if any)\n"
            "{error_context}\n\n"
            "### 3. User Request\n"
            "{question}",
        ),
    ]
)

data_science_chain = DATA_SCIENCE_PROMPT | llm | StrOutputParser()


def summarize_query_results(rows: List[Dict[str, Any]]) -> str:
    """Compact query_results to column types and first 3 sample rows."""
    if not rows:
        return "Row count: 0\nColumns: none"

    sample_rows = rows[:3]
    col_types: Dict[str, str] = {}
    for row in sample_rows:
        for key, val in row.items():
            if key not in col_types or col_types[key] == "NoneType":
                col_types[key] = type(val).__name__

    cols_desc = ", ".join(f"{col} ({dtype})" for col, dtype in col_types.items())
    return (
        f"Total rows: {len(rows)}\n"
        f"Columns & types: {cols_desc}\n"
        f"First {len(sample_rows)} sample rows:\n"
        f"{json.dumps(sample_rows, indent=2, default=str)}"
    )


def _strip_code_fences(raw_code: str) -> str:
    cleaned = raw_code.strip()
    match = re.match(r"^```(?:python)?\s*\n(.*?)\n```$", cleaned, re.DOTALL)
    return match.group(1).strip() if match else cleaned


def data_science_node(state: QuantQueryState) -> dict:
    """Generate Python analytics/visualization code and execute it in Docker sandbox."""
    query_results = state.get("query_results") or []
    if not query_results:
        return {
            "execution_error": "No query_results available for data science analysis.",
            "chart_artifact_path": None,
        }

    dataset_profile = summarize_query_results(query_results)
    max_attempts = max(1, settings.max_python_retries)
    error_context = "None (initial attempt)."
    last_code = ""
    last_error = ""

    for attempt in range(1, max_attempts + 1):
        raw_code = data_science_chain.invoke(
            {
                "dataset_profile": dataset_profile,
                "error_context": error_context,
                "question": state["question"],
            }
        )
        code = _strip_code_fences(raw_code)
        last_code = code

        sandbox_res = run_python_in_sandbox(
            code=code,
            input_rows=query_results,
            output_dir=str(settings.sandbox_output_dir),
        )

        if sandbox_res.get("success"):
            chart_path = sandbox_res["chart_path"]
            return {
                "python_code": code,
                "chart_artifact_path": chart_path,
                "execution_error": None,
                "messages": [
                    AIMessage(
                        content=(
                            f"[data_science] Generated chart at {chart_path} "
                            f"(attempt {attempt}/{max_attempts})."
                        )
                    )
                ],
            }

        last_error = sandbox_res.get("error", "Unknown sandbox error.")
        error_context = (
            f"Attempt {attempt} failed with stderr:\n{last_error}\n\n"
            f"Broken code:\n{code}\n\n"
            "Fix the Python script so it runs cleanly and writes /sandbox_io/chart.png."
        )

    return {
        "python_code": last_code,
        "chart_artifact_path": None,
        "execution_error": f"Data science sandbox failed after {max_attempts} attempts: {last_error}",
        "messages": [
            AIMessage(
                content=f"[data_science] Failed after {max_attempts} attempts: {last_error}"
            )
        ],
    }
