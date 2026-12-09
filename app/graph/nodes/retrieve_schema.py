from graph.state import QuantQueryState
from rag.retriever import get_grounded_schema_context


def retrieve_schema_node(state: QuantQueryState):
    schema_context = get_grounded_schema_context(state["question"], state["tenant_id"], state["user_roles"], state["user_id"])
    return {"schema_context": schema_context}
