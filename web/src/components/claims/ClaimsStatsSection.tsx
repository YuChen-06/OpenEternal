import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { CLAIM_TYPE_COLORS } from "../../lib/types";
import Spinner from "../Spinner";
import { Button } from "@/components/ui/button";
import { BarChart3, ChevronUp } from "lucide-react";

/** Derive dot colors from the full CLAIM_TYPE_COLORS by mapping each bg-xxx-100 to bg-xxx-500. */
const CLAIM_TYPE_DOT_COLORS: Record<string, string> = Object.fromEntries(
  Object.entries(CLAIM_TYPE_COLORS).map(([type, colorClass]) => {
    const dotClass = colorClass.replace(/bg-(\w+)-100/g, "bg-$1-500");
    return [type, dotClass];
  }),
);

interface ClaimsStatsSectionProps {
  showStats: boolean;
  onClose: () => void;
}

export default function ClaimsStatsSection({ showStats, onClose }: ClaimsStatsSectionProps) {
  const t = useT();

  const { data: statsData, isFetching: statsFetching } = useQuery({
    queryKey: ["claims", "stats"],
    queryFn: () => api.claimStats(),
  });

  return (
    <>
      {/* Compact stats bar */}
      {statsData && !showStats && (
        <div className="flex flex-wrap items-center gap-4 rounded-lg border border-border bg-card/50 px-4 py-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{statsData.total.toLocaleString()} total</span>
          {Object.entries(statsData.by_claim_type).length > 0 && Object.entries(statsData.by_claim_type).map(([type, n]) => (
            <span key={type} className="flex items-center gap-1">
              <span className={`inline-block h-2 w-2 rounded-full ${CLAIM_TYPE_DOT_COLORS[type] ?? "bg-muted-foreground"}`} />
              {type}: {n.toLocaleString()}
            </span>
          ))}
        </div>
      )}

      {/* Stats card */}
      {showStats && (
        <div className="rounded-lg border border-border bg-card p-5 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold">{t("claims.stats.title")}</h3>
            <Button variant="ghost" size="sm" onClick={onClose} className="h-6 w-6 p-0">
              <ChevronUp className="h-4 w-4" />
            </Button>
          </div>
          {statsFetching ? (
            <Spinner />
          ) : statsData ? (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              <div className="space-y-1">
                <p className="text-xs text-muted-foreground">{t("claims.stats.total")}</p>
                <p className="text-2xl font-bold">{statsData.total.toLocaleString()}</p>
              </div>
              {Object.entries(statsData.by_state).length > 0 && (
                <div className="space-y-1">
                  <p className="text-xs text-muted-foreground">{t("claims.stats.by_state")}</p>
                  {Object.entries(statsData.by_state).map(([state, n]) => (
                    <div key={state} className="flex items-center justify-between text-sm">
                      <span className="text-muted-foreground">{state}</span>
                      <span className="font-mono">{n.toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              )}
              {Object.entries(statsData.by_claim_type).length > 0 && (
                <div className="space-y-1">
                  <p className="text-xs text-muted-foreground">{t("claims.stats.by_type")}</p>
                  {Object.entries(statsData.by_claim_type).map(([type, n]) => (
                    <div key={type} className="flex items-center justify-between text-sm">
                      <span className="text-muted-foreground">{type}</span>
                      <span className="font-mono">{n.toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </div>
      )}
    </>
  );
}
