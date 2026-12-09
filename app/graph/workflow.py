from graph.state import QuantQueryState
from langgraph.graph import END, START, StateGraph
from graph.nodes.execute_sql import execute_sql_node
from langgraph.checkpoint.memory import InMemorySaver
from graph.nodes.dba_interrupt import dba_review_node
from graph.nodes.sql_validator import validate_sql_node
from graph.nodes.sql_generator import sql_generator_node
from graph.nodes.retrieve_schema import retrieve_schema_node
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from graph.edges.routing import route_after_execution, route_after_validation


def build_workflow(checkpointer=None):
    """Build and compile the QuantQuery LangGraph workflow with checkpointing."""
    builder = StateGraph(QuantQueryState)

    # Register all 5 nodes
    builder.add_node("retrieve_schema", retrieve_schema_node)
    builder.add_node("sql_generator", sql_generator_node)
    builder.add_node("sql_validator", validate_sql_node)
    builder.add_node("dba_interrupt", dba_review_node)
    builder.add_node("execute_sql", execute_sql_node)

    # Linear edges
    builder.add_edge(START, "retrieve_schema")
    builder.add_edge("retrieve_schema", "sql_generator")
    builder.add_edge("sql_generator", "sql_validator")

    # Conditional edge 1: after static AST + table ACL validation
    builder.add_conditional_edges(
        "sql_validator",
        route_after_validation,
        {
            "dba_interrupt": "dba_interrupt",
            "sql_generator": "sql_generator",
            END: END,
        },
    )

    # DBA review -> SQL execution
    builder.add_edge("dba_interrupt", "execute_sql")

    # Conditional edge 2: after execution (or DBA rejection)
    builder.add_conditional_edges(
        "execute_sql",
        route_after_execution,
        {
            "sql_generator": "sql_generator",
            END: END,
        },
    )

    if checkpointer is None:
        checkpointer = InMemorySaver(
            serde=JsonPlusSerializer(
                allowed_msgpack_modules=[("graph.state", "SQLValidationResult")]
            )
        )

    return builder.compile(checkpointer=checkpointer)


graph = build_workflow()


if __name__ == "__main__":
    result = graph.invoke(QuantQueryState({
        "question": "What is the capital of Japan?",
        "user_id": "u_bob_hr",
        "user_ids": ["u_bob_hr"],
        "tenant_id": "tenant_acme",
        "user_roles": ["hr_admin"],
        "can_approve_hitl": False,
        "allow_writes": False,
        "schema_context": "",
        "sql_query": "",
        "validation_result": None,
        "execution_error": None,
        "retry_count": 0,
        "query_results": [],
        "final_summary": None,
        "dba_approval_status": None,
    }), {"configurable": {"thread_id": "test_thread"}})

    for k, v in result.items():
        print(f"{k} == {v}")
        print("!"*60)