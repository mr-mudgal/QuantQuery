import re
from core.security import validate_sql_safety
from graph.state import QuantQueryState, SQLValidationResult


def validate_sql_node(state: QuantQueryState) -> dict:
    """Validate the SQL safety and correctness."""

    if not state.get("sql_query", "").strip():
        reason = state.get("execution_error") or "Unable to generate SQL for the available schema."
        return {
            "validation_result": SQLValidationResult(
                is_valid=False,
                tables_referenced=[],
                error_message=reason,
            )
        }

    validation_result = validate_sql_safety(
        state.get("sql_query", ""),
        state.get("allow_writes", None)
    )

    if not validation_result.is_valid:
        return {"validation_result": validation_result}
    
    for table in validation_result.tables_referenced:
        pattern = rf"\b{re.escape(table)}\b"

        if not re.search(pattern, state["schema_context"], re.IGNORECASE):
            validation_result.model_copy(update={"is_valid": False, "error_message": "Tables referenced in the SQL query are not present in the schema context."})

    return {"validation_result": validation_result}