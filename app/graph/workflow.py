"""Top-level multi-agent LangGraph workflow & modular SQL Analytics subgraph."""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from graph.edges.routing import (
    route_after_execution,
    route_after_validation,
    route_from_supervisor,
)
from graph.nodes.data_science import data_science_node
from graph.nodes.dba_interrupt import dba_review_node
from graph.nodes.execute_sql import execute_sql_node
from graph.nodes.reporter import reporter_node
from graph.nodes.retrieve_schema import retrieve_schema_node
from graph.nodes.sql_generator import sql_generator_node
from graph.nodes.sql_validator import validate_sql_node
from graph.nodes.supervisor import supervisor_node
from graph.state import QuantQueryState


def build_sql_analytics_subgraph():
    """Build the modular SQL Analytics subgraph without its own checkpointer.

    Compiled without a checkpointer so the top-level graph's checkpointer
    manages state and ``interrupt()`` across the entire multi-agent workflow.
    """
    sql_builder = StateGraph(QuantQueryState)

    sql_builder.add_node("retrieve_schema", retrieve_schema_node)
    sql_builder.add_node("sql_generator", sql_generator_node)
    sql_builder.add_node("sql_validator", validate_sql_node)
    sql_builder.add_node("dba_interrupt", dba_review_node)
    sql_builder.add_node("execute_sql", execute_sql_node)

    sql_builder.add_edge(START, "retrieve_schema")
    sql_builder.add_edge("retrieve_schema", "sql_generator")
    sql_builder.add_edge("sql_generator", "sql_validator")

    sql_builder.add_conditional_edges(
        "sql_validator",
        route_after_validation,
        {
            "dba_interrupt": "dba_interrupt",
            "sql_generator": "sql_generator",
            END: END,
        },
    )

    sql_builder.add_edge("dba_interrupt", "execute_sql")

    sql_builder.add_conditional_edges(
        "execute_sql",
        route_after_execution,
        {
            "sql_generator": "sql_generator",
            END: END,
        },
    )

    return sql_builder.compile()


def build_workflow(checkpointer=None):
    """Build and compile the top-level Supervisor multi-agent workflow."""
    builder = StateGraph(QuantQueryState)

    # Top-level supervisor + specialized workers
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("sql_analytics", build_sql_analytics_subgraph())
    builder.add_node("data_science", data_science_node)
    builder.add_node("policy_rag", retrieve_schema_node)
    builder.add_node("reporter", reporter_node)

    # Entry point -> Supervisor
    builder.add_edge(START, "supervisor")

    # Supervisor -> chosen specialist or END
    builder.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "sql_analytics": "sql_analytics",
            "data_science": "data_science",
            "policy_rag": "policy_rag",
            "reporter": "reporter",
            END: END,
        },
    )

    # Workers return control to Supervisor; reporter finishes the turn
    builder.add_edge("sql_analytics", "supervisor")
    builder.add_edge("data_science", "supervisor")
    builder.add_edge("policy_rag", "supervisor")
    builder.add_edge("reporter", END)

    if checkpointer is None:
        checkpointer = InMemorySaver(
            serde=JsonPlusSerializer(
                allowed_msgpack_modules=[("graph.state", "SQLValidationResult")]
            )
        )

    return builder.compile(checkpointer=checkpointer)


graph = build_workflow()


if __name__ == "__main__":
    sample_state: QuantQueryState = {
        "question": "What is the average salary of FTE employees in each department? Also, create the bar chart for the same, where departments are in x-axis.",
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
        "messages": [],
        "next_worker": "",
        "needs_visualization": True,
        "python_code": None,
        "chart_artifact_path": None,
        "compacted_summary": None,
    }

    from langgraph.types import Command

    config = {"configurable": {"thread_id": "test_multi_agent_thread"}}
    result = graph.invoke(sample_state, config)

    while result.get("__interrupt__"):
        print("Paused for DBA review:", result["__interrupt__"])
        approved = input("Approve SQL? (y/n): ").strip().lower() == "y"
        edited_sql = input("Enter edited SQL (or press Enter to keep): ").strip()
        result = graph.invoke(
            Command(resume={"approved": approved, "edited_sql": edited_sql}),
            config,
        )

    for k, v in result.items():
        print(f"{k} == {v}")
        print("!" * 60)