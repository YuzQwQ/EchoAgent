import type { TraceEvent } from "../types/messages";

const SECRET_FIELD =
  /(token|ticket|api[_-]?key|authorization|password|secret)/i;
const MAX_DEPTH = 5;
const MAX_ENTRIES = 40;
const MAX_NODES = 200;
const MAX_TEXT = 500;
const MAX_TOTAL_TEXT = 6000;

function redactText(value: string, secrets: readonly string[]): string {
  let text = value;
  for (const secret of secrets
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)) {
    text = text.split(secret).join("[REDACTED]");
    try {
      const encoded = encodeURIComponent(secret).replace(
        /[.*+?^${}()|[\]\\]/g,
        "\\$&",
      );
      text = text.replace(new RegExp(encoded, "gi"), "[REDACTED]");
    } catch {
      // An invalid UTF-16 setting still gets literal redaction above.
    }
  }
  return text
    .replace(
      /\b((?:proxy-)?authorization\s*:\s*)(?:Basic|Bearer)\s+[^\s"'`,;<>]+/gi,
      "$1[REDACTED]",
    )
    .replace(/\bBearer\s+[^\s"'`,;<>]+/gi, "Bearer [REDACTED]")
    .replace(
      /([?&](?:access_token|admin_token|api[_-]?key|token|ticket|password|secret)=)[^&#\s"'<>]*/gi,
      "$1[REDACTED]",
    )
    .replace(
      /(\b[\w.-]{0,64}(?:token|ticket|api[_-]?key|authorization|password|secret)["']?\s*[:=]\s*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}\]]+)/gi,
      "$1[REDACTED]",
    )
    .replace(/\b(?:sk|fc)-[\w-]{8,}/g, "[REDACTED]")
    .replace(/(https?:\/\/)[^\s/@]+:[^\s/@]+@/gi, "$1[REDACTED]@");
}

export function sanitizeTraceEvent(
  event: TraceEvent,
  secrets: readonly string[] = [],
): TraceEvent {
  let nodes = MAX_NODES;
  let remainingText = MAX_TOTAL_TEXT;
  const seen = new WeakSet<object>();
  const text = (value: string, limit = MAX_TEXT): string => {
    const safe = redactText(value, secrets);
    const length = Math.min(limit, remainingText);
    remainingText -= Math.min(safe.length, length);
    return safe.length > length ? safe.slice(0, length) + "…" : safe;
  };
  const visit = (value: unknown, key = "", depth = 0): unknown => {
    if (--nodes < 0) return "[omitted: node limit]";
    if (SECRET_FIELD.test(key)) return "[REDACTED]";
    if (typeof value === "string") {
      if (
        /^data:(image|audio)\//i.test(value) ||
        (value.length > 5000 && /^[A-Za-z0-9+/=]+$/.test(value))
      )
        return text(`[binary content: ${value.length} chars]`);
      return text(value);
    }
    if (value && typeof value === "object") {
      if (depth >= MAX_DEPTH) return "[omitted: depth limit]";
      if (seen.has(value)) return "[omitted: circular reference]";
      seen.add(value);
      if (Array.isArray(value))
        return value
          .slice(0, MAX_ENTRIES)
          .map((item) => visit(item, "", depth + 1));
      const entries: [string, unknown][] = [];
      for (const childKey in value) {
        if (!Object.hasOwn(value, childKey)) continue;
        if (entries.length >= MAX_ENTRIES || nodes <= 0) {
          entries.push(["omitted", "[omitted: entry limit]"]);
          break;
        }
        entries.push([
          text(childKey, 80),
          visit(
            (value as Record<string, unknown>)[childKey],
            childKey,
            depth + 1,
          ),
        ]);
      }
      return Object.fromEntries(entries);
    }
    if (
      typeof value === "number" ||
      typeof value === "boolean" ||
      value === null
    )
      return value;
    return "[omitted: unsupported value]";
  };
  return visit(event) as TraceEvent;
}
