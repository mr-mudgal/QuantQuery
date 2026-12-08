from typing import Any, Dict, List, Literal, Optional, TypedDict
from pydantic import BaseModel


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
