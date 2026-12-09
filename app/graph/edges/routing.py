from langgraph.graph import END
from core.config import settings
from graph.state import QuantQueryState


def route_after_validation(state: QuantQueryState) -> str:
    if state["validation_result"].is_valid:
        return "dba_interrupt"

    if not state.get("sql_query", "").strip():
        return END

    if state.get("retry_count", 0) < settings.max_retries:
        return "sql_generator"
    
    return END

def route_after_execution(state: QuantQueryState) -> str:
    if state["dba_approval_status"] == "rejected":
        return END
    
    if not state["execution_error"]:
        return END

    if state["execution_error"] and state["retry_count"] < settings.max_retries:
        return "sql_generator"
    
    return END
