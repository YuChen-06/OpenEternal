import { useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useT } from "@/lib/i18n";
import { ChevronRight, FileText, ExternalLink } from "lucide-react";

interface EvidenceTraceBadgeProps {
  evidenceIds: string[];
  /** Show a compact inline badge (default) or an expanded list. */
  compact?: boolean;
}

/**
 * Shared evidence traceability badge used in claim list, card grid, and detail modals.
 * Shows evidence count with expandable list of evidence IDs.
 */
export default function EvidenceTraceBadge({ evidenceIds, compact = true }: EvidenceTraceBadgeProps) {
  const t = useT();
  const navigate = useNavigate();
  const [expanded, setExpanded] = useState(false);

  const toggleExpand = useCallback(() => setExpanded((v) => !v), []);

  if (!evidenceIds || evidenceIds.length === 0) {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
        <FileText className="h-3 w-3" />
        {t("claims.evidence.no_evidence") ?? "No evidence"}
      </span>
    );
  }

  if (compact) {
    return (
      <div className="inline-flex flex-col gap-1">
        <button
          type="button"
          onClick={toggleExpand}
          aria-expanded={expanded}
          aria-label={t("claims.evidence.expand")}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <ChevronRight
            className={`h-3 w-3 transition-transform ${expanded ? "rotate-90" : ""}`}
          />
          <FileText className="h-3 w-3" />
          {t("claims.evidence.count", { count: evidenceIds.length })}
        </button>
        {expanded && (
          <ul className="flex flex-wrap gap-1.5 pl-4">
            {evidenceIds.map((eid) => (
              <li key={eid}>
                <button
                  type="button"
                  onClick={() => navigate(`/evidence?q=${encodeURIComponent(eid)}`)}
                  className="inline-flex items-center gap-1 rounded bg-muted px-2 py-1 font-mono text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground min-h-[44px] sm:min-h-0"
                  aria-label={t("claims.evidence.view", { id: eid })}
                >
                  {eid}
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  // Non-compact: always show the list inline
  return (
    <div>
      <p className="text-xs text-muted-foreground mb-1">
        {t("claims.evidence.count", { count: evidenceIds.length })}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {evidenceIds.map((eid) => (
          <button
            key={eid}
            type="button"
            onClick={() => navigate(`/evidence?q=${encodeURIComponent(eid)}`)}
            className="inline-flex items-center gap-1 rounded bg-muted px-2 py-1 font-mono text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground min-h-[44px] sm:min-h-0"
            aria-label={t("claims.evidence.view", { id: eid })}
          >
            {eid}
            <ExternalLink className="h-3 w-3 shrink-0" />
          </button>
        ))}
      </div>
    </div>
  );
}
