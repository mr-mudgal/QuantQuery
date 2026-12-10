"""Ephemeral zero-trust Docker sandbox runner for LLM-generated Python code."""

from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List

from core.config import settings


def run_python_in_sandbox(
    code: str,
    input_rows: List[Dict[str, Any]],
    output_dir: str,
) -> Dict[str, Any]:
    """Execute Python code in an isolated, read-only, network-disabled container.

    Args:
        code: Python script that reads ``/sandbox_io/data.json`` and writes
            ``/sandbox_io/chart.png``.
        input_rows: Structured rows serialized to ``data.json``.
        output_dir: Base host directory where per-run artifacts are stored.

    Returns:
        ``{"success": True, "chart_path": ...}`` on success, or
        ``{"success": False, "error": ...}`` on failure.
    """
    if not isinstance(code, str) or not code.strip():
        return {"success": False, "error": "Python code must be a non-empty string."}

    base_out = Path(output_dir).resolve()
    run_dir = base_out / f"run_{uuid.uuid4().hex[:10]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    # Ensure non-root container UID 10001 can write chart.png into mounted run_dir.
    run_dir.chmod(0o777)

    data_file = run_dir / "data.json"
    script_file = run_dir / "script.py"
    chart_file = run_dir / "chart.png"

    data_file.write_text(json.dumps(input_rows, default=str), encoding="utf-8")
    script_file.write_text(code, encoding="utf-8")

    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "--memory=512m",
        "--cpus=0.5",
        "-v",
        f"{run_dir}:/sandbox_io:rw",
        settings.sandbox_image,
        "python",
        "/sandbox_io/script.py",
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.sandbox_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": (
                f"Sandbox execution timed out after "
                f"{settings.sandbox_timeout_seconds}s."
            ),
        }
    except FileNotFoundError:
        return {
            "success": False,
            "error": "Docker CLI not found. Ensure Docker is installed and running.",
        }
    except Exception as exc:
        return {"success": False, "error": f"Sandbox runner error: {exc}"}

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
        return {"success": False, "error": err}

    if not chart_file.exists() or chart_file.stat().st_size == 0:
        return {
            "success": False,
            "error": "Script completed without producing a non-empty /sandbox_io/chart.png.",
        }

    return {
        "success": True,
        "chart_path": str(chart_file),
        "stdout": proc.stdout.strip(),
    }
