"""Flask Human-in-the-Loop (HITL) DBA approval & resume endpoint."""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from langgraph.types import Command

from core.config import get_user_context
from graph.workflow import graph

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/api/v1/admin/resume", methods=["POST"])
def resume_dba_interrupt():
    """Verify DBA approver RBAC/tenant and resume a paused LangGraph thread."""
    data = request.get_json(silent=True) or {}
    thread_id = (data.get("thread_id") or "").strip()
    approver_id = (data.get("approver_id") or "").strip()
    approved = bool(data.get("approved", False))
    edited_sql = (data.get("edited_sql") or "").strip()

    if not thread_id or not approver_id:
        return (
            jsonify({"error": "Both 'thread_id' and 'approver_id' are required."}),
            400,
        )

    try:
        approver = get_user_context(approver_id)
    except ValueError:
        return (
            jsonify({"error": f"Unknown approver_id '{approver_id}'."}),
            404,
        )

    if not approver.get("can_approve_hitl", False):
        return (
            jsonify(
                {
                    "error": (
                        f"User '{approver_id}' is not authorized to approve "
                        "HITL DBA gates."
                    )
                }
            ),
            403,
        )

    config = {"configurable": {"thread_id": thread_id}}
    snapshot = graph.get_state(config)
    state_values = getattr(snapshot, "values", None) or {}
    if not state_values:
        return (
            jsonify(
                {
                    "error": (
                        f"No paused workflow state found for thread_id '{thread_id}'."
                    )
                }
            ),
            404,
        )

    thread_tenant = state_values.get("tenant_id")
    if thread_tenant and approver.get("tenant_id") != thread_tenant:
        return (
            jsonify(
                {
                    "error": (
                        f"Tenant isolation violation: approver '{approver_id}' "
                        f"belongs to '{approver.get('tenant_id')}', "
                        f"not '{thread_tenant}'."
                    )
                }
            ),
            403,
        )

    final_state = graph.invoke(
        Command(resume={"approved": approved, "edited_sql": edited_sql}),
        config=config,
    )

    return (
        jsonify(
            {
                "thread_id": thread_id,
                "approver_id": approver_id,
                "dba_approval_status": final_state.get("dba_approval_status"),
                "sql_query": final_state.get("sql_query"),
                "execution_error": final_state.get("execution_error"),
                "final_summary": final_state.get("final_summary"),
                "chart_artifact_path": final_state.get("chart_artifact_path"),
            }
        ),
        200,
    )
