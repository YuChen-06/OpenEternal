import type { Claim } from "@/lib/types";
import { CLAIM_TYPE_COLORS } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "./ui/card";
import { FileText } from "lucide-react";
import { ConfidenceBar } from "./ConfidenceBar";

interface Props {
  claims: Claim[];
  selectedIds?: Set<string>;
  onToggleSelect?: (id: string) => void;
  onClaimClick?: (claim: Claim) => void;
}

export default function ClaimCardGrid({ claims, selectedIds, onToggleSelect, onClaimClick }: Props) {
  return (
    <div className="grid gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
      {claims.map((claim) => (
        <Card
          key={claim.id}
          role="button"
          tabIndex={0}
          className={`transition-all duration-200 cursor-pointer hover:shadow-lg hover:border-primary/30 hover:-translate-y-0.5 ${
            selectedIds?.has(claim.id) ? "border-primary/50 bg-primary/5" : "border-border"
          }`}
          onClick={() => onClaimClick?.(claim)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onClaimClick?.(claim);
            }
          }}
        >
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 min-w-0">
                {onToggleSelect && (
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0 rounded border-border accent-primary"
                    checked={selectedIds?.has(claim.id) ?? false}
                    onChange={() => onToggleSelect(claim.id)}
                    aria-label={`Select claim ${claim.id}`}
                  />
                )}
                <CardTitle className="text-sm font-medium line-clamp-1">{claim.content}</CardTitle>
              </div>
              <span className={`inline-block shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${CLAIM_TYPE_COLORS[claim.claim_type] ?? "bg-muted text-foreground"}`}>
                {claim.claim_type}
              </span>
            </div>
          </CardHeader>
          <CardContent>
            <p className="text-xs text-muted-foreground truncate">{claim.entity_key}</p>
            {claim.evidence_ids && claim.evidence_ids.length > 0 && (
              <div className="mt-1.5 inline-flex items-center gap-1 text-xs text-muted-foreground">
                <FileText className="h-3 w-3" />
                <span>{claim.evidence_ids.length}</span>
              </div>
            )}
            <div className="mt-2 flex items-center gap-2">
              <ConfidenceBar value={claim.confidence ?? 0} className="flex-1" />
              {(claim.evidence_ids?.length ?? 0) > 0 && (
                <span className="inline-flex items-center rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                  {claim.evidence_ids!.length}
                </span>
              )}
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
