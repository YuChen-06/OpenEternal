import React from "react";
import type { Claim } from "../lib/types";
import { CLAIM_TYPE_COLORS } from "../lib/types";
import { useT } from "@/lib/i18n";
import { ArrowUp, ArrowDown } from "lucide-react";
import EvidenceTraceBadge from "./EvidenceTraceBadge";
import { ConfidenceBar } from "./ConfidenceBar";
import EmptyState from "./EmptyState";
import { getBadgeClass } from "@/lib/utils";


const MEMORY_LEVEL_ORDER: Record<string, number> = {
  session: 0,
  working: 1,
  long_term: 2,
};

function canPromote(level?: string): boolean {
  if (!level) return false;
  return (MEMORY_LEVEL_ORDER[level] ?? 0) < 2;
}

function canDemote(level?: string): boolean {
  if (!level) return false;
  return (MEMORY_LEVEL_ORDER[level] ?? 0) > 0;
}

interface ClaimListProps {
  claims: Claim[];
  selectedIds?: Set<string>;
  onToggleSelect?: (id: string) => void;
  onSelectAll?: (ids: string[]) => void;
  onPromote?: (claimId: string) => void;
  onDemote?: (claimId: string) => void;
  onClaimClick?: (claim: Claim) => void;
}

export default function ClaimList({ claims, selectedIds, onToggleSelect, onSelectAll, onPromote, onDemote, onClaimClick }: ClaimListProps) {
  const t = useT();

  if (!claims || claims.length === 0) {
    return <EmptyState title={t("claims.list.empty")} />;
  }

  const allIds = claims.map((c) => c.id);
  const allSelected = selectedIds && allIds.length > 0 && allIds.every((id) => selectedIds.has(id));

  return (
    <section aria-label={t("claims.list.title")}>
      <div className="mb-3 flex items-center gap-3">
        {onSelectAll && (
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-border accent-primary"
            checked={allSelected}
            onChange={() => onSelectAll(allIds)}
            aria-label={t("claims.batch.select_all")}
          />
        )}
        <h3 className="text-sm font-semibold text-muted-foreground">
          {t("claims.list.title")}（{claims.length}）
        </h3>
      </div>
      <ul className="space-y-3">
        {claims.map((claim) => (
          <ClaimListItem
            key={claim.id}
            claim={claim}
            selected={selectedIds?.has(claim.id) ?? false}
            onToggleSelect={onToggleSelect}
            onPromote={onPromote}
            onDemote={onDemote}
            onClaimClick={onClaimClick}
          />
        ))}
      </ul>
    </section>
  );
}

const ClaimListItem = React.memo(function ClaimListItem({
  claim,
  selected,
  onToggleSelect,
  onPromote,
  onDemote,
  onClaimClick,
}: {
  claim: Claim;
  selected: boolean;
  onToggleSelect?: (id: string) => void;
  onPromote?: (claimId: string) => void;
  onDemote?: (claimId: string) => void;
  onClaimClick?: (claim: Claim) => void;
}) {
  const t = useT();
  const evidenceIds = claim.evidence_ids ?? [];

  return (
    <li
      className={`rounded-lg border bg-card p-4 shadow-sm transition-colors cursor-pointer hover:shadow-md ${
        selected ? "border-primary/50 bg-primary/5" : "border-border"
      }`}
      onClick={() => onClaimClick?.(claim)}
    >
      <div className="mb-2 flex items-center gap-2">
        {onToggleSelect && (
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-border accent-primary"
            checked={selected}
            onChange={() => onToggleSelect(claim.id)}
            aria-label={t("claims.list.select_claim", { id: claim.id })}
          />
        )}
        <span
          className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${getBadgeClass(CLAIM_TYPE_COLORS, claim.claim_type, "bg-muted text-foreground")}`}
        >
          {claim.claim_type}
        </span>
        <span className="text-xs text-muted-foreground">{claim.entity_key}</span>
      </div>

      <p className="mb-2 text-sm leading-relaxed text-foreground">
        {claim.content}
      </p>

      {/* Confidence bar + Memory level */}
      <div className="flex items-center gap-2">
        <span className="text-xs text-muted-foreground">{t("claims.list.confidence")}</span>
        <ConfidenceBar value={claim.confidence ?? 0} className="flex-1" />

        {/* Memory level badge - hide for incorrect/outdated claims */}
        {claim.memory_level && claim.state !== "incorrect" && claim.state !== "outdated" && (
          <span className="ml-2 inline-block rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
            {claim.memory_level}
          </span>
        )}

        {/* Promote / Demote buttons */}
        {onPromote && canPromote(claim.memory_level) && (
          <button
            type="button"
            onClick={() => onPromote(claim.id)}
            className="ml-1 inline-flex items-center justify-center rounded min-w-[44px] min-h-[44px] text-muted-foreground hover:bg-green-100 hover:text-green-700 dark:hover:bg-green-900/30 dark:hover:text-green-400 transition-colors"
            title={t("person.memory.promote")}
            aria-label={t("person.memory.promote")}
          >
            <ArrowUp className="h-4 w-4" />
          </button>
        )}
        {onDemote && canDemote(claim.memory_level) && (
          <button
            type="button"
            onClick={() => onDemote(claim.id)}
            className="inline-flex items-center justify-center rounded min-w-[44px] min-h-[44px] text-muted-foreground hover:bg-amber-100 hover:text-amber-700 dark:hover:bg-amber-900/30 dark:hover:text-amber-400 transition-colors"
            title={t("person.memory.demote")}
            aria-label={t("person.memory.demote")}
          >
            <ArrowDown className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Evidence traceability */}
      <div className="mt-2 border-t border-border pt-2">
        <EvidenceTraceBadge evidenceIds={evidenceIds} compact />
      </div>
    </li>
  );
});
