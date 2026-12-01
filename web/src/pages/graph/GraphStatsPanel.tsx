import type React from "react";
import { useT } from "@/lib/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { RELATION_COLORS } from "./graph-constants";
import type { GraphStatsResult } from "@/lib/types";

export function StatRow({ label, value, total }: { label: string; value: React.ReactNode; total?: number }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-muted-foreground">{label}</span>
      <Badge variant="secondary">
        {value}
        {total != null && String(value) !== String(total) && (
          <span className="text-muted-foreground ml-1 text-[10px]">/ {total}</span>
        )}
      </Badge>
    </div>
  );
}

interface GraphStatsPanelProps {
  graphStatsData: GraphStatsResult;
}

export function GraphStatsPanel({ graphStatsData }: GraphStatsPanelProps) {
  const t = useT();

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">{t("graph.stats.title")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {/* Total Claims */}
        <StatRow label={t("graph.stats.total_claims")} value={graphStatsData.total_claims} />
        {/* Total Relations */}
        <StatRow label={t("graph.stats.total_relations")} value={graphStatsData.total_relations} />
        {/* Orphan Claims */}
        {graphStatsData.orphan_claims > 0 && (
          <StatRow label={t("graph.stats.orphan_claims")} value={graphStatsData.orphan_claims} />
        )}
        {graphStatsData.avg_confidence != null && (
          <StatRow label={t("graph.stats.avg_confidence")} value={`${(graphStatsData.avg_confidence * 100).toFixed(0)}%`} />
        )}
        {/* Top 5 Most-Connected Entities */}
        {graphStatsData.top_connected && graphStatsData.top_connected.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              {t("graph.stats.top_connected")}
            </p>
            <div className="space-y-1">
              {graphStatsData.top_connected.slice(0, 5).map((ent, i) => (
                <div key={i} className="flex items-center justify-between text-xs">
                  <span className="truncate" title={ent.entity_key}>{ent.entity_key}</span>
                  <Badge variant="outline" className="text-xs shrink-0 ml-1">{ent.count} {t("graph.stats.relations_suffix")}</Badge>
                </div>
              ))}
            </div>
          </div>
        )}
        {/* Top Entities by Claim Count */}
        {graphStatsData.top_entities && graphStatsData.top_entities.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              {t("graph.stats.top_entities")}
            </p>
            <div className="space-y-1">
              {graphStatsData.top_entities.slice(0, 5).map((ent, i) => (
                <div key={i} className="flex items-center justify-between text-xs">
                  <span className="truncate" title={ent.entity_key}>{ent.entity_key}</span>
                  <Badge variant="outline" className="text-xs shrink-0 ml-1">{ent.claim_count}</Badge>
                </div>
              ))}
            </div>
          </div>
        )}
        {/* Relation Type Distribution */}
        {graphStatsData.by_type && Object.keys(graphStatsData.by_type).length > 0 && (
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">
              {t("graph.stats.relation_types")}
            </p>
            <div className="space-y-1.5">
              {Object.entries(graphStatsData.by_type).map(([type, count]) => {
                const total = graphStatsData.total_relations || 1;
                const pct = Math.round((count / total) * 100);
                return (
                  <div key={type} className="space-y-0.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-1.5">
                        <span
                          className="inline-block h-2 w-2 rounded-full shrink-0"
                          style={{ backgroundColor: RELATION_COLORS[type] ?? "#6b7280" }}
                        />
                        {type}
                      </span>
                      <Badge variant="outline" className="text-xs">{count}</Badge>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${pct}%`,
                          backgroundColor: RELATION_COLORS[type] ?? "#6b7280",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
