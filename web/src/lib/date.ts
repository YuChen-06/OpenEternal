/**
 * Shared date formatting utilities.
 * Consolidates duplicated formatDate / formatTime helpers
 * previously scattered across ChatMessage, ConversationList,
 * EvidenceCard, and EvidenceList.
 */

const LOCALE_MAP: Record<string, string> = {
  zh: "zh-CN",
  en: "en-US",
};

function resolveLocale(locale: string): string {
  return LOCALE_MAP[locale] ?? locale;
}

/**
 * Format an ISO timestamp as a locale-aware date string.
 * Example output: "2026/05/12" (zh) or "05/12/2026" (en).
 */
export function formatDate(iso: string, locale: string): string {
  try {
    return new Date(iso).toLocaleDateString(resolveLocale(locale), {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
  } catch {
    return iso;
  }
}

/**
 * Format an ISO timestamp as a locale-aware date+time string.
 * Example output: "2026/05/12 14:30" (zh) or "05/12/2026, 2:30 PM" (en).
 */
export function formatDateTime(iso: string, locale: string): string {
  try {
    return new Date(iso).toLocaleString(resolveLocale(locale), {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

/**
 * Format an ISO timestamp as a human-readable relative time string
 * using Intl.RelativeTimeFormat (e.g. "3 minutes ago", "yesterday").
 * Falls back to a short date for entries older than 7 days.
 */
export function formatRelativeTime(iso: string, locale: string): string {
  const d = new Date(iso);
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffSec = Math.floor(diffMs / 1000);
  const diffMin = Math.floor(diffSec / 60);
  const diffH = Math.floor(diffMin / 60);
  const diffD = Math.floor(diffH / 24);

  const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });

  if (diffSec < 60) return rtf.format(-diffSec, "second");
  if (diffMin < 60) return rtf.format(-diffMin, "minute");
  if (diffH < 24) return rtf.format(-diffH, "hour");
  if (diffD < 7) return rtf.format(-diffD, "day");
  return d.toLocaleDateString(resolveLocale(locale), { month: "short", day: "numeric" });
}
