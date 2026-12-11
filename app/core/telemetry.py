"""Latency, KV-Cache VRAM telemetry, and LangSmith observability for QuantQuery."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Dict, Iterator, Optional

from core.config import settings

logger = logging.getLogger("quantquery.telemetry")


def configure_langsmith() -> bool:
    """Export LangSmith tracing environment variables at application startup."""
    if not settings.langsmith_tracing:
        os.environ["LANGSMITH_TRACING"] = "false"
        return False

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    if settings.langsmith_api_key:
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    else:
        logger.warning(
            "LANGSMITH_TRACING=true but LANGSMITH_API_KEY is empty."
        )
    return True


def estimate_kv_cache_vram_gb(
    context_length: int,
    batch_size: int = 1,
    n_layers: int = 32,
    n_heads: int = 32,
    d_head: int = 128,
    gpu_budget_gb: Optional[float] = None,
) -> float:
    """Estimate active KV-Cache VRAM in GB using the FP16/BF16 formula:

    ``2 (K+V) * 2 (bytes/FP16) * n_layers * n_heads * d_head * L * b``.
    Logs a warning if active KV-Cache approaches (>= 80%) or exceeds GPU budget.
    """
    if context_length < 0 or batch_size < 0:
        raise ValueError("context_length and batch_size must be non-negative.")

    kv_bytes = (
        2
        * 2
        * n_layers
        * n_heads
        * d_head
        * context_length
        * batch_size
    )
    kv_gb = kv_bytes / (1024 ** 3)
    budget = (
        settings.gpu_vram_budget_gb
        if gpu_budget_gb is None
        else gpu_budget_gb
    )

    if budget > 0 and kv_gb >= 0.8 * budget:
        logger.warning(
            "KV-Cache VRAM %.2f GB (L=%d, b=%d) is approaching/exceeding "
            "GPU budget %.2f GB.",
            kv_gb,
            context_length,
            batch_size,
            budget,
        )

    return round(kv_gb, 4)


@dataclass
class StreamMetrics:
    request_id: str
    token_count: int = 0
    ttft_ms: Optional[float] = None
    avg_itl_ms: Optional[float] = None
    tps: float = 0.0
    total_elapsed_ms: float = 0.0
    _inter_token_deltas_ms: list[float] = field(
        default_factory=list, repr=False
    )

    def to_dict(self) -> Dict[str, Optional[float] | int | str]:
        return {
            "request_id": self.request_id,
            "token_count": self.token_count,
            "ttft_ms": self.ttft_ms,
            "avg_itl_ms": self.avg_itl_ms,
            "tps": self.tps,
            "total_elapsed_ms": self.total_elapsed_ms,
        }


def instrument_stream(
    stream_iter: Iterator[str],
    request_id: str = "unknown",
    metrics_out: Optional[StreamMetrics] = None,
) -> Iterator[str]:
    """Wrap a streaming generator to measure TTFT, ITL, and TPS per request."""
    metrics = metrics_out or StreamMetrics(request_id=request_id)
    start_time = time.perf_counter()
    last_token_time: Optional[float] = None

    try:
        for chunk in stream_iter:
            now = time.perf_counter()
            if '"type": "token"' in chunk:
                metrics.token_count += 1
                if metrics.ttft_ms is None:
                    metrics.ttft_ms = round((now - start_time) * 1000.0, 2)
                elif last_token_time is not None:
                    metrics._inter_token_deltas_ms.append(
                        (now - last_token_time) * 1000.0
                    )
                last_token_time = now
            yield chunk
    finally:
        total_s = max(time.perf_counter() - start_time, 1e-6)
        metrics.total_elapsed_ms = round(total_s * 1000.0, 2)
        if metrics._inter_token_deltas_ms:
            metrics.avg_itl_ms = round(
                sum(metrics._inter_token_deltas_ms)
                / len(metrics._inter_token_deltas_ms),
                2,
            )
        metrics.tps = round(metrics.token_count / total_s, 2)
        logger.info("Stream telemetry: %s", metrics.to_dict())
