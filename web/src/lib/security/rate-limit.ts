/**
 * Lightweight per-instance sliding-window rate limiter for API routes.
 *
 * Production note: On multi-instance serverless platforms (Vercel), in-memory
 * limits apply per warm instance only. For global strict rate limiting across
 * instances, pair with a shared Redis/Upstash store (future enhancement).
 */

const buckets = new Map<string, number[]>();

export function checkRateLimit(
  key: string,
  maxRequests: number,
  windowMs: number,
): { allowed: boolean; retryAfterSeconds: number } {
  const now = Date.now();
  const cutoff = now - windowMs;
  const existing = (buckets.get(key) ?? []).filter((ts) => ts > cutoff);

  if (existing.length >= maxRequests) {
    const oldest = existing[0];
    const retryAfterSeconds = Math.max(1, Math.ceil((oldest + windowMs - now) / 1000));
    buckets.set(key, existing);
    return { allowed: false, retryAfterSeconds };
  }

  existing.push(now);
  buckets.set(key, existing);

  // Best-effort bounded map cleanup
  if (buckets.size > 5000) {
    for (const [k, list] of buckets.entries()) {
      if (list.every((ts) => ts <= cutoff)) buckets.delete(k);
    }
  }

  return { allowed: true, retryAfterSeconds: 0 };
}
