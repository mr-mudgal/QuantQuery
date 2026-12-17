from langgraph.types import interrupt
from graph.state import QuantQueryState


def dba_review_node(state: QuantQueryState) -> dict:
    """
    Interrupts the graph and returns the state to the user for approval.
    """
    decision = interrupt({"question": state["question"], "sql_query": state["sql_query"], "tables_referenced": state["validation_result"].tables_referenced})
    updates = {
        "dba_approval_status": "approved" if decision.get("approved", False) else "rejected",
    }
    edited_sql = (decision.get("edited_sql") or "").strip()
    if edited_sql:
        updates["sql_query"] = edited_sql
    return updates
