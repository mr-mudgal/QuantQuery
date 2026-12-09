from langgraph.types import interrupt
from graph.state import QuantQueryState


def dba_review_node(state: QuantQueryState) -> dict:
    """
    Interrupts the graph and returns the state to the user for approval.
    """
    decision = interrupt({"question": state["question"], "sql_query": state["sql_query"], "tables_referenced": state["validation_result"].tables_referenced})
    return {"dba_approval_status": "approved" if decision.get("approved", False) else "rejected", "sql_query": decision.get("sql_query", "")}
