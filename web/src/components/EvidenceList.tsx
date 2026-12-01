import React from "react";
import type { Evidence } from "../lib/types";
import { SOURCE_COLORS } from "../lib/types";
import { useT, useLocale } from "@/lib/i18n";
import { formatDateTime } from "@/lib/date";
import SourceFilePath from "./SourceFilePath";
import EmptyState from "./EmptyState";
import { getBadgeClass, extractFilePath } from "@/lib/utils";

function snippet(text: string, maxLen = 160): string {
  if (text.length <= maxLen) return text;
  return text.slice(0, maxLen) + "...";
}

const EvidenceListItem = React.memo(function EvidenceListItem({ ev }: { ev: Evidence }) {
  const { locale } = useLocale();

  const filePath = ev.source ? extractFilePath(ev.source, ev.type) : null;

  return (
    <li className="rounded-lg border border-border bg-card p-4 shadow-sm">
      <div className="mb-2 flex items-center gap-2">
        <span
          className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${getBadgeClass(SOURCE_COLORS, ev.type, "bg-muted text-foreground")}`}
        >
          {ev.type}
        </span>
        <time
          className="text-xs text-muted-foreground"
          dateTime={ev.created_at}
        >
          {formatDateTime(ev.created_at, locale)}
        </time>
      </div>
      <p className="text-sm leading-relaxed text-foreground">
        {snippet(ev.content ?? "")}
      </p>

      {/* Source file path with open button */}
      {filePath && <SourceFilePath filePath={filePath} />}
    </li>
  );
});

export default function EvidenceList({ evidences }: { evidences: Evidence[] }) {
  const t = useT();

  if (!evidences || evidences.length === 0) {
    return <EmptyState title={t("evidence.list.empty")} />;
  }

  return (
    <section aria-label={t("evidence.list.title")}>
      <h3 className="mb-3 text-sm font-semibold text-muted-foreground">
        {t("evidence.list.title")}（{evidences.length}）
      </h3>
      <ul className="space-y-3">
        {evidences.map((ev) => (
          <EvidenceListItem key={ev.id} ev={ev} />
        ))}
      </ul>
    </section>
  );
}
