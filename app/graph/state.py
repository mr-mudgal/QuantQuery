import operator
from pydantic import BaseModel
from langchain_core.messages import BaseMessage
from typing import Any, Dict, List, Literal, Optional, TypedDict, Annotated


class SQLValidationResult(BaseModel):
    is_valid: bool
    tables_referenced: List[str]
    error_message: Optional[str] = None


class GeneratedSQL(BaseModel):
    reasoning: str
    sql_query: str
    target_tables: List[str]


class QuantQueryState(TypedDict):
    question: str
    user_id: str
    user_ids: List[str]
    tenant_id: str
    user_roles: List[str]
    can_approve_hitl: bool
    allow_writes: bool
    schema_context: str
    sql_query: str
    validation_result: Optional[SQLValidationResult]
    execution_error: Optional[str]
    retry_count: int
    query_results: List[Dict[str, Any]]
    final_summary: Optional[str]
    dba_approval_status: Optional[Literal["pending", "approved", "rejected"]]
    messages: Annotated[List[BaseMessage], operator.add]
    next_worker: str
    needs_visualization: bool
    python_code: Optional[str]
    chart_artifact_path: Optional[str]
    compacted_summary: Optional[str]


class RouteDecision(BaseModel):
    next_worker: Literal["sql_analytics", "data_science", "policy_rag", "reporter", "END"]
    reasoning: str