import React from "react";
import { useNavigate } from "react-router-dom";
import type { Evidence } from "../lib/types";
import { SOURCE_COLORS } from "../lib/types";
import { useT, useLocale } from "../lib/i18n";
import { formatDate } from "../lib/date";
import { ExternalLink } from "lucide-react";
import SourceFilePath from "./SourceFilePath";
import { ConfidenceBar } from "./ConfidenceBar";
import { getBadgeClass, extractFilePath } from "@/lib/utils";

/**
 * Parse evidence source string into a human-readable label.
 * Format examples:
 *   - `wechat:wechat:chatid123:msg456` → "wechat / chatid123"
 *   - `file:report.pdf` → "report.pdf"
 *   - `manual:note` → "note"
 *   - `web:https://...` → "https://..."
 */
function parseSourceLabel(source: string | undefined): {
  type: string;
  detail: string;
  chatId: string | null;
} | null {
  if (!source) return null;
  const parts = source.split(":");
  if (parts.length < 2) return { type: source, detail: "", chatId: null };

  const type = parts[0];
  if (type === "wechat" && parts.length >= 3) {
    const chatId = parts[2] || null;
    return {
      type: "wechat",
      detail: chatId ? `${chatId}` : parts[1],
      chatId,
    };
  }

  const detail = parts.slice(1).join(":");
  return { type, detail, chatId: null };
}

const EvidenceCardInner = React.memo(function EvidenceCard({ item }: { item: Evidence }) {
  const t = useT();
  const { locale } = useLocale();
  const navigate = useNavigate();
  const badgeClass = getBadgeClass(SOURCE_COLORS, item.type, "bg-muted text-foreground");

  const sourceInfo = parseSourceLabel(item.source);

  // Extract file path for file-type evidence
  const filePath = item.source ? extractFilePath(item.source, item.type) : null;

  return (
    <article className="rounded-lg border border-border bg-card p-4 shadow-sm hover:shadow-md transition-shadow">
      <div className="flex items-center justify-between mb-2">
        <span
          className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${badgeClass}`}
        >
          {item.type}
        </span>
        <span className="text-xs text-muted-foreground">{formatDate(item.created_at, locale)}</span>
      </div>

      <p className="text-sm text-foreground leading-relaxed line-clamp-3">{item.content}</p>

      {/* Source / Conversation info */}
      {sourceInfo && (
        <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
          <span className="shrink-0 font-medium">{t("evidence.source.label")}:</span>
          <span className="truncate">
            {sourceInfo.type === "wechat" && sourceInfo.chatId
              ? `${t("evidence.source.wechat_chat")} ${sourceInfo.chatId}`
              : sourceInfo.detail || sourceInfo.type}
          </span>
        </div>
      )}

      {/* Source file path with open button */}
      {filePath && <SourceFilePath filePath={filePath} />}

      {/* Person link */}
      {item.person_key && (
        <button
          type="button"
          onClick={() => navigate(`/person/${encodeURIComponent(item.person_key!)}`)}
          className="mt-1.5 inline-flex items-center gap-1 text-xs text-primary hover:text-primary/80 transition-colors"
          aria-label={t("evidence.view_person", { name: item.person_key! })}
        >
          <ExternalLink className="h-3 w-3" />
          {item.person_key}
        </button>
      )}

      {item.score != null && (
        <div className="mt-3 flex items-center gap-1.5">
          <span className="text-xs text-muted-foreground">{t("evidence.relevance")}</span>
          <ConfidenceBar value={item.score} className="w-24" />
        </div>
      )}
    </article>
  );
});

export default EvidenceCardInner;
