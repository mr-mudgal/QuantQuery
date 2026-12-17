"""Flask Server-Sent Events (SSE) streaming chat endpoint for QuantQuery."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterator, Optional

from flask import Blueprint, Response, jsonify, request, send_from_directory, stream_with_context

from core.config import (
    can_role_write,
    filter_allowed_roles,
    get_user_context,
    get_users_rbac,
    settings,
)
from core.security import inspect_prompt_safety
from core.telemetry import instrument_stream
from graph.state import QuantQueryState
from graph.workflow import graph

chat_bp = Blueprint("chat", __name__)


def _sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


def _resolve_initial_state(data: Dict[str, Any]) -> QuantQueryState:
    user_context = data.get("user_context") or {}

    # Prefer trusted headers forwarded by the Node.js gateway when present.
    header_user_id = (request.headers.get("X-User-ID") or "").strip()
    header_tenant_id = (request.headers.get("X-Tenant-ID") or "").strip()
    header_roles_raw = (request.headers.get("X-User-Roles") or "").strip()
    header_roles = None
    if header_roles_raw:
        try:
            parsed = json.loads(header_roles_raw)
            header_roles = (
                parsed if isinstance(parsed, list) else [str(parsed)]
            )
        except json.JSONDecodeError:
            header_roles = [
                r.strip() for r in header_roles_raw.split(",") if r.strip()
            ]

    user_id = (
        header_user_id
        or data.get("user_id")
        or user_context.get("user_id")
        or settings.default_user_id
    )

    try:
        user_ctx = get_user_context(user_id)
    except ValueError:
        user_ctx = {
            "user_id": user_id,
            "tenant_id": (
                header_tenant_id
                or data.get("tenant_id")
                or user_context.get("tenant_id")
                or settings.default_tenant_id
            ),
            "roles": (
                header_roles
                or data.get("user_roles")
                or user_context.get("user_roles")
                or []
            ),
            "can_approve_hitl": False,
        }

    tenant_id = (
        header_tenant_id
        or data.get("tenant_id")
        or user_context.get("tenant_id")
        or user_ctx["tenant_id"]
    )
    raw_roles = (
        header_roles
        if header_roles is not None
        else data.get("user_roles")
        if data.get("user_roles") is not None
        else user_context.get("user_roles", user_ctx["roles"])
    )
    user_roles = filter_allowed_roles(raw_roles)
    if not user_roles:
        raise PermissionError("At least one valid user role is required.")

    return {
        "question": data["question"],
        "user_id": user_id,
        "user_ids": [user_id],
        "tenant_id": tenant_id,
        "user_roles": user_roles,
        "can_approve_hitl": bool(user_ctx.get("can_approve_hitl", False)),
        "allow_writes": can_role_write(user_roles),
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
        "needs_visualization": bool(data.get("needs_visualization", False)),
        "python_code": None,
        "chart_artifact_path": None,
        "compacted_summary": None,
    }


def _extract_interrupt_payload(snapshot: Any) -> Optional[Dict[str, Any]]:
    interrupts = getattr(snapshot, "interrupts", None) or ()
    if not interrupts:
        for task in getattr(snapshot, "tasks", None) or ():
            task_interrupts = getattr(task, "interrupts", None) or ()
            if task_interrupts:
                interrupts = task_interrupts
                break
    if not interrupts:
        return None

    first = interrupts[0]
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"value": value}


@chat_bp.route("/api/v1/users", methods=["GET"])
def list_users():
    """Return available RBAC user personas from quantquery.db / .env."""
    return jsonify({"users": get_users_rbac()}), 200


@chat_bp.route("/api/v1/artifacts/<path:filename>", methods=["GET"])
def get_artifact(filename: str):
    """Serve generated chart artifacts from SANDBOX_OUTPUT_DIR."""
    return send_from_directory(str(settings.sandbox_output_dir), filename)


@chat_bp.route("/api/v1/query/stream", methods=["POST"])
def query_stream():
    """Stream LangGraph tokens & node updates over SSE, handling HITL pauses."""
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    thread_id = (data.get("thread_id") or "").strip()

    if not question or not thread_id:
        return (
            jsonify({"error": "Both 'question' and 'thread_id' are required."}),
            400,
        )

    try:
        inspect_prompt_safety(question)
    except SystemError as exc:
        return jsonify({"error": f"Prompt safety check failed: {exc}"}), 400

    try:
        initial_state = _resolve_initial_state(data)
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403

    config = {"configurable": {"thread_id": thread_id}}

    def event_generator() -> Iterator[str]:
        try:
            for mode, chunk in graph.stream(
                initial_state,
                config=config,
                stream_mode=["messages", "updates"],
            ):
                if mode == "messages":
                    msg_chunk, metadata = chunk
                    node_name = metadata.get("langgraph_node")
                    content = getattr(msg_chunk, "content", "")
                    # Stream natural-language tokens from reporter (skip internal JSON nodes)
                    if content and node_name == "reporter":
                        yield _sse_event(
                            {
                                "type": "token",
                                "node": node_name,
                                "content": content,
                            }
                        )
                elif mode == "updates" and isinstance(chunk, dict):
                    for node_name, update in chunk.items():
                        if node_name == "__interrupt__":
                            continue
                        yield _sse_event(
                            {
                                "type": "node_update",
                                "node": node_name,
                                "updated_keys": (
                                    list(update.keys())
                                    if isinstance(update, dict)
                                    else []
                                ),
                            }
                        )

            snapshot = graph.get_state(config)
            interrupt_data = _extract_interrupt_payload(snapshot)
            if interrupt_data is not None:
                yield _sse_event(
                    {
                        "type": "hitl_required",
                        "thread_id": thread_id,
                        "pending_sql": interrupt_data.get("sql_query", ""),
                        "question": interrupt_data.get("question", question),
                        "tables_referenced": interrupt_data.get(
                            "tables_referenced", []
                        ),
                    }
                )
            else:
                values = getattr(snapshot, "values", {}) or {}
                yield _sse_event(
                    {
                        "type": "done",
                        "thread_id": thread_id,
                        "final_summary": values.get("final_summary"),
                        "chart_artifact_path": values.get("chart_artifact_path"),
                        "execution_error": values.get("execution_error"),
                    }
                )
        except Exception as exc:
            yield _sse_event(
                {
                    "type": "error",
                    "thread_id": thread_id,
                    "detail": str(exc),
                }
            )

    return Response(
        stream_with_context(
            instrument_stream(event_generator(), request_id=thread_id)
        ),
        status=200,
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
