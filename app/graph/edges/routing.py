"""Conditional edge routing functions for QuantQuery graphs."""

from langgraph.graph import END

from core.config import settings
from graph.state import QuantQueryState

VALID_WORKERS = {"sql_analytics", "data_science", "policy_rag", "reporter"}


def route_from_supervisor(state: QuantQueryState) -> str:
    """Route from Supervisor to the selected specialist worker or END."""
    next_worker = state.get("next_worker", "END")
    if next_worker in VALID_WORKERS:
        return next_worker
    return END


def route_after_validation(state: QuantQueryState) -> str:
    """Route to DBA review if valid, retry SQL generation, or fail-closed to END."""
    validation_result = state.get("validation_result")
    if validation_result and validation_result.is_valid:
        return "dba_interrupt"

    if not state.get("sql_query", "").strip():
        return END

    if state.get("retry_count", 0) < settings.max_retries:
        return "sql_generator"

    return END


def route_after_execution(state: QuantQueryState) -> str:
    """Route to END if rejected or succeeded, or retry SQL generation on DB error."""
    if state.get("dba_approval_status") == "rejected":
        return END

    execution_error = state.get("execution_error")
    if not execution_error:
        return END

    if state.get("retry_count", 0) < settings.max_retries:
        return "sql_generator"

    return END
