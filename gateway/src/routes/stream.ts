import { Response, Router } from "express";
import { AuthenticatedRequest, authMiddleware } from "../middleware/auth";

const router = Router();

const WINDOW_MS = 60_000;
const MAX_REQUESTS_PER_WINDOW = Number(
  process.env.GATEWAY_RATE_LIMIT_PER_MIN || 20
);
const AI_SERVICE_URL = (
  process.env.AI_SERVICE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

// Per-user sliding window timestamps
const requestLog = new Map<string, number[]>();

function isRateLimited(userId: string): { limited: boolean; retryAfterSec: number } {
  const now = Date.now();
  const cutoff = now - WINDOW_MS;
  const timestamps = (requestLog.get(userId) || []).filter((ts) => ts > cutoff);

  if (timestamps.length >= MAX_REQUESTS_PER_WINDOW) {
    const oldest = timestamps[0];
    const retryAfterSec = Math.max(1, Math.ceil((oldest + WINDOW_MS - now) / 1000));
    requestLog.set(userId, timestamps);
    return { limited: true, retryAfterSec };
  }

  timestamps.push(now);
  requestLog.set(userId, timestamps);
  return { limited: false, retryAfterSec: 0 };
}

/**
 * POST /api/chat
 * Authenticates via Bearer token, enforces per-user rate limiting,
 * and pipes SSE chunks from the Python AI service without buffering.
 */
router.post(
  "/api/chat",
  authMiddleware,
  async (req: AuthenticatedRequest, res: Response): Promise<void> => {
    const authUser = req.authUser;
    if (!authUser) {
      res.status(401).json({ error: "Unauthorized" });
      return;
    }

    const rateCheck = isRateLimited(authUser.user_id);
    if (rateCheck.limited) {
      res.setHeader("Retry-After", String(rateCheck.retryAfterSec));
      res.status(429).json({
        error: `Rate limit exceeded (max ${MAX_REQUESTS_PER_WINDOW} requests/minute).`,
        retry_after_seconds: rateCheck.retryAfterSec,
      });
      return;
    }

    const { question, thread_id, needs_visualization } = req.body || {};
    if (!question || !thread_id) {
      res.status(400).json({
        error: "Both 'question' and 'thread_id' are required.",
      });
      return;
    }

    const upstreamController = new AbortController();
    req.on("close", () => upstreamController.abort());

    try {
      const upstreamRes = await fetch(`${AI_SERVICE_URL}/api/v1/query/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Tenant-ID": authUser.tenant_id,
          "X-User-ID": authUser.user_id,
          "X-User-Roles": JSON.stringify(authUser.roles),
        },
        body: JSON.stringify({
          question,
          thread_id,
          needs_visualization: Boolean(needs_visualization),
        }),
        signal: upstreamController.signal,
      });

      if (!upstreamRes.ok || !upstreamRes.body) {
        const errText = await upstreamRes.text();
        res.status(upstreamRes.status || 502).json({
          error: "Upstream AI service error",
          detail: errText,
        });
        return;
      }

      res.status(200);
      res.setHeader("Content-Type", "text/event-stream");
      res.setHeader("Cache-Control", "no-cache");
      res.setHeader("Connection", "keep-alive");
      res.flushHeaders?.();

      const reader = upstreamRes.body.getReader();
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        if (value) {
          res.write(Buffer.from(value));
        }
      }
      res.end();
    } catch (err) {
      if (!res.headersSent) {
        res.status(502).json({
          error: "Failed to connect to AI service",
          detail: err instanceof Error ? err.message : String(err),
        });
      } else {
        res.end();
      }
    }
  }
);

export default router;
