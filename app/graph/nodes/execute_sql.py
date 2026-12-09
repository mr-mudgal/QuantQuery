from tools.db_tools import execute_read_only_query
from graph.state import QuantQueryState

def execute_sql_node(state: QuantQueryState) -> dict:
    """
    Executes the SQL query and returns the results.
    """
    if state.get("dba_approval_status", "pending") != "approved":
        return {"execution_error": "Query rejected by DBA.", "query_results": None}
    
    result = execute_read_only_query(state.get("sql_query", ""), state.get("tenant_id", ""), state.get("user_roles", []), state.get("user_id", ""))
    
    if result and "error" in result[0]:
        return {"execution_error": result[0]["error"], "query_results": None}
    
    return {"query_results": result, "execution_error": None}
